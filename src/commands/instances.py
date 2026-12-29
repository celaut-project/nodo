import sqlite3
import os
from src.commands import closing_display
from src.utils import dead_instances
from src.utils.config import ConfigManager
from protos import celaut_pb2 as celaut
from protos import registry_pb2
from src.utils.logger import ssformat
from src.utils.monetary import format_mu
from src.utils.privileges import can_admin_network
try:
    from src.virtualizers.microvm.observability import get_vm_runtime_snapshot
except Exception:  # pragma: no cover - defensive fallback for minimal environments
    def get_vm_runtime_snapshot(vmachine_id: str):
        _ = vmachine_id
        return {
            "pid": None,
            "alive": False,
            "uptime_s": None,
            "mem_rss_bytes": None,
            "cgroup_memory_max_raw": None,
            "cgroup_memory_max_bytes": None,
            "cgroup_memory_current_bytes": None,
            "log_paths": {},
        }

env_manager = ConfigManager()
DATABASE_FILE = env_manager.get("DATABASE_FILE")
METADATA = env_manager.get("METADATA_REGISTRY")
DEFAULT_VIRTUALIZER = env_manager.get("virtualizers.DEFAULT_VIRTUALIZER", "ch")

def _closing_cell(on_close, closes_at, closed_early: bool) -> str:
    """The closing terms of an instance, for the text listing (#344). "-" with none."""
    text = closing_display.instance_closing_text(on_close, closes_at)
    if text != "-" and closed_early:
        text += "  [closed before the close that was announced]"
    return text


def _addresses(serialized_instance) -> tuple:
    """``(text, uris)`` of a stored ``ServiceInstance``: the "ip" cell of the table and the
    "uris" of the JSON output."""
    if not serialized_instance:
        return "N/A", []
    try:
        instance = celaut.ServiceInstance.FromString(serialized_instance).instance
        uris = [
            {"ip": _uri.ip, "port": _uri.port, "internal_port": _exp.internal_port}
            for _exp in instance.uri_slot for _uri in _exp.uri
        ]
    except Exception:
        return "Error Parsing Instance", []
    text = "".join(f"\n  • {u['ip']}:{u['port']}  (#{u['internal_port']})" for u in uris)
    return text.strip() or "N/A", uris


def _int_or_none(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _direct_kill_local_instance(instance_id: str, reason: str) -> None:
    """Mark a local instance as dead without the manager. Keep its row."""
    conn = sqlite3.connect(DATABASE_FILE)
    try:
        conn.execute(
            "UPDATE local_instances SET killed_at = CURRENT_TIMESTAMP, death_reason = ? "
            "WHERE id = ? AND killed_at IS NULL",
            (reason, instance_id),
        )
        conn.commit()
    finally:
        conn.close()

from src.commands._catalogue import column_exists


def _has_runtime_snapshot(virtualizer) -> bool:
    """Does this instance's backend have a local process to snapshot at all?

    The PID, uptime, RSS and cgroup figures below are read off a hypervisor
    process and a cgroup on this host, so they exist for the microVM family and
    for nothing else -- a backend running the guest somewhere else has no such
    process to report. Asked of the registry rather than compared against the
    string ``"ch"``, which is what hid every QEMU instance's runtime column.
    """
    from src.virtualizers.registry import MICROVM, family_of

    try:
        return family_of(virtualizer or DEFAULT_VIRTUALIZER).name == MICROVM
    except Exception:
        return False

def _instance_is_stale(instance_id: str) -> bool:
    """Is this row's guest gone, judged by what the launcher actually recorded?

    Matched against the recorded process name and the recorded control socket, so
    the same three checks answer for any backend that wrote them. This used to
    read CH's socket key with CH's process matcher, and to skip every instance
    whose ``virtualizer`` column was not ``ch`` -- so a dead QEMU guest stayed
    listed as running forever.
    """
    try:
        from src.virtualizers.microvm.process import control_socket_missing, pid_alive
        from src.virtualizers.microvm.runtime_state import (
            load_runtime_state,
            recorded_process_name,
        )

        state = load_runtime_state(instance_id)
        if not state:
            return True
        pid = int(state.get("pid") or 0)
        if pid <= 0 or not pid_alive(pid=pid, process_name=recorded_process_name(state)):
            return True
        control_socket = str(state.get("control_socket") or "").strip()
        return bool(control_socket) and control_socket_missing(control_socket)
    except Exception:
        return False

def _guest_runs(instance_id: str) -> bool:
    """Whether the hypervisor of this instance still runs: a teardown that could not stop
    it keeps its runtime state, and its row must then stay live (#949)."""
    try:
        from src.virtualizers.microvm.process import pid_alive
        from src.virtualizers.microvm.runtime_state import (
            load_runtime_state,
            recorded_process_name,
        )

        state = load_runtime_state(instance_id) or {}
        pid = int(state.get("pid") or 0)
        return pid > 0 and pid_alive(pid=pid, process_name=recorded_process_name(state))
    except Exception:
        return True


def _prune_stale_instances() -> None:
    # Stopping a guest deletes its tap and its firewall rules, which needs root or
    # ``CAP_NET_ADMIN`` (``nodo kill`` asks the daemon when it has neither). Done
    # here without them it purges the row and the refund while the guest, its tap
    # and its rules stay behind. The daemon's maintenance tick prunes the same
    # guests with the rights to finish the job, so a listing leaves them to it.
    if not can_admin_network():
        return

    conn = sqlite3.connect(DATABASE_FILE)
    try:
        cursor = conn.cursor()
        # A suspended instance has no VM on purpose (issue #594): reading that as a lost
        # guest would delete the disk that suspending it kept.
        where = "killed_at IS NULL"
        if column_exists(conn, "local_instances", "suspended_at"):
            where += " AND suspended_at IS NULL"
        cursor.execute(f"SELECT id FROM local_instances WHERE {where}")
        candidates = [row[0] for row in cursor.fetchall()]
    except sqlite3.Error:
        return
    finally:
        conn.close()

    for instance_id in candidates:
        if not _instance_is_stale(instance_id):
            continue
        try:
            from src.manager.manager import handle_internal_failure

            # Revived if it can be (issue #594), so a listing never deletes the disk of
            # an instance the daemon is about to bring back.
            if handle_internal_failure(token=instance_id, reason=dead_instances.PROCESS_LOST) is None \
                    and not _guest_runs(instance_id):
                _direct_kill_local_instance(instance_id, dead_instances.PROCESS_LOST)
        except Exception:
            # `stop_instance` is the normal teardown; this is the fallback for a
            # row it could not act on. Routed through the interface so the kill
            # belongs to whichever backend launched the guest.
            try:
                from src.virtualizers.interface import kill as vm_kill

                vm_kill(vmachine_id=instance_id)
            except Exception:
                pass
            if not _guest_runs(instance_id):
                _direct_kill_local_instance(instance_id, dead_instances.PROCESS_LOST)

def _live_usage(instance_id: str) -> dict:
    """Cumulative counters the TUI turns into CPU% and network rates.

    Read from the same places `nodo tui` and `nodo observe` read: the instance's
    cgroup (`cpu.stat`, `memory.current`) and its tap interface's byte counters.
    Cumulative rather than rates, because a rate needs two readings and this is
    one: a caller wanting CPU% reads twice and divides the `cpu_usage_usec`
    delta by the elapsed microseconds. A figure that cannot be read is None,
    never 0 -- an idle instance and one we cannot see into are different claims.
    """
    usage = {"cpu_usage_usec": None, "memory_current_bytes": None,
             "net_rx_bytes": None, "net_tx_bytes": None}
    base = env_manager.get("virtualizers.ch.CGROUPS_BASE_DIR", "/sys/fs/cgroup")
    cgroup = os.path.join(str(base), "nodo-ch", instance_id)
    try:
        with open(os.path.join(cgroup, "cpu.stat")) as f:
            for line in f:
                key, _, value = line.partition(" ")
                if key == "usage_usec":
                    usage["cpu_usage_usec"] = int(value)
    except (OSError, ValueError):
        pass
    try:
        with open(os.path.join(cgroup, "memory.current")) as f:
            usage["memory_current_bytes"] = int(f.read().strip())
    except (OSError, ValueError):
        pass
    try:
        from src.commands.observe import tap_ifname_for_instance

        tap = tap_ifname_for_instance(instance_id)
        for counter, key in (("rx_bytes", "net_rx_bytes"), ("tx_bytes", "net_tx_bytes")):
            with open(f"/sys/class/net/{tap}/statistics/{counter}") as f:
                usage[key] = int(f.read().strip())
    except (OSError, ValueError, ImportError):
        pass
    return usage


def _read_dead_instances(search: str = "") -> list:
    """The dead instances, local and delegated, the newest death first."""
    records = []
    conn = sqlite3.connect(DATABASE_FILE)
    conn.row_factory = sqlite3.Row
    try:
        for location, query in (
            ("local",
             "SELECT id, name, father_id, service_id, virtualizer, balance_mu, "
             "launched_at, killed_at, death_reason FROM local_instances "
             "WHERE killed_at IS NOT NULL"),
            ("delegated",
             "SELECT id, peer_id, father_id, service_id, balance_mu, "
             "launched_at, killed_at, death_reason FROM delegated_instances "
             "WHERE killed_at IS NOT NULL"),
        ):
            try:
                for row in conn.execute(query):
                    record = dict(row)
                    record["location"] = location
                    record["logs"] = (
                        sorted(dead_instances.list_logs(record["id"]))
                        if location == "local" else []
                    )
                    records.append(record)
            except sqlite3.Error:
                continue
    finally:
        conn.close()
    records.sort(key=lambda r: r.get("killed_at") or "", reverse=True)
    if search:
        needle = search.lower()
        records = [r for r in records if needle in " ".join(str(v).lower() for v in r.values())]
    return records


def _print_dead_instances(records: list) -> None:
    for record in records:
        print(f"ID: {record['id']}")
        print(f"Name: {record.get('name') or 'N/A'}")
        print(f"Location: {record['location']}")
        print(f"Service: {record.get('service_id') or 'N/A'}")
        print(f"Parent ID: {record.get('father_id') or 'N/A'}")
        print(f"Launched at: {record.get('launched_at') or 'N/A'}")
        print(f"Killed at: {record.get('killed_at')}")
        print(f"Death reason: {record.get('death_reason') or 'N/A'}")
        if record["logs"]:
            print(f"Logs: {', '.join(record['logs'])} (nodo logs {record['id']})")
        print()


def list_dead_instances(search: str = "", as_json: bool = False) -> bool:
    """``nodo instances --dead [<search>] [--json]``: the instances that died."""
    records = _read_dead_instances(search)
    if as_json:
        from src.commands._catalogue import emit_json
        emit_json({"dead_instances": records})
        return True
    if not records:
        print("No dead instances found.")
        return True
    _print_dead_instances(records)
    return True


def list_instances(groupable: bool = False, search: str = "", as_json: bool = False,
                   dead: bool = False, include_dead: bool = False):
    """``nodo instances [<search>] [--grouped] [--dead | --all] [--json]``.

    ``--dead`` lists only the dead instances. ``--all`` lists the live ones and then
    the dead ones. Without them, only the live instances are listed.

    ``--json`` prints one object, ``{"instances": [...]}``, each record carrying the
    raw values (``balance_mu``, byte counts, URIs, live usage counters) beside the
    display strings the printed form uses. Returns whether the listing was read.
    """
    if dead:
        return list_dead_instances(search=search, as_json=as_json)
    _prune_stale_instances()

    conn = sqlite3.connect(DATABASE_FILE)
    cursor = conn.cursor()

    instances = []
    # The tunnels each instance is reached through (`nodo tunnels --instance <id>`
    # has the full records); read once, not once per row.
    running_tunnels = []
    if as_json:
        try:
            from src.utils import tunnel_registry

            running_tunnels = tunnel_registry.list_tunnels()
        except Exception:
            running_tunnels = []

    def tunnel_ids(*references) -> list:
        from src.utils.tunnel_registry import reaches

        return [record["id"] for record in running_tunnels if reaches(record, references)]

    try:
        cursor.execute("SELECT id FROM local_instances WHERE killed_at IS NULL;")
        internal_ids = {row[0] for row in cursor.fetchall()}
        cursor.execute("SELECT id FROM clients;")
        client_ids = {row[0] for row in cursor.fetchall()}

        def get_tag(service_id: str) -> str:
            if not service_id: return "Unknown Service ID"
            metadata = registry_pb2.Metadata()
            try:
                metadata_path = os.path.join(METADATA, service_id)
                with open(metadata_path, "rb") as f:
                    metadata.ParseFromString(f.read())
                name = metadata.hashtag.tag[0] if metadata.hashtag.tag else service_id
                return name or service_id
            except FileNotFoundError:
                return service_id
            except Exception:
                return f"{service_id} (Metadata Error)"
            
        def bytes_to_readable(bytes_value):
            if bytes_value is None:
                return "N/A"
            # Define units and their thresholds (using 1024-based units)
            units = [(1024**3, "GB"), (1024**2, "MB"), (1024, "KB"), (1, "bytes")]
            
            # Find the appropriate unit
            for threshold, unit in units:
                if bytes_value >= threshold:
                    value = bytes_value / threshold
                    # Return formatted string (2 decimal places unless it's bytes)
                    return f"{value:.2f} {unit}" if unit != "bytes" else f"{int(value)} {unit}"

            return "0 bytes"  # Fallback for zero bytes

        def cgroup_limit_to_readable(limit_raw, limit_bytes):
            if str(limit_raw or "").strip() == "max":
                return "max"
            return bytes_to_readable(limit_bytes)

        def seconds_to_readable(seconds_value):
            if seconds_value is None:
                return "N/A"
            try:
                total_seconds = int(seconds_value)
            except (TypeError, ValueError):
                return "N/A"
            if total_seconds < 0:
                total_seconds = 0
            days, rem = divmod(total_seconds, 86400)
            hours, rem = divmod(rem, 3600)
            minutes, seconds = divmod(rem, 60)
            parts = []
            if days:
                parts.append(f"{days}d")
            if hours:
                parts.append(f"{hours}h")
            if minutes:
                parts.append(f"{minutes}m")
            parts.append(f"{seconds}s")
            return " ".join(parts)

        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='local_instances';")
        if cursor.fetchone():
            # This reads the file directly, so it can run before the daemon has added a
            # column a newer release introduced: a missing one reads as not suspended.
            def optional_column(column, missing="NULL"):
                return column if column_exists(conn, "local_instances", column) else missing

            cursor.execute(
                "SELECT id, name, father_id, balance_mu, serialized_instance, service_id, mem_limit, disk_space, virtualizer, "
                f"{optional_column('suspended_at')}, {optional_column('suspended_reason')}, "
                f"{optional_column('revive_count', '0')}, {optional_column('last_revive_reason')}, "
                f"{optional_column('last_revived_at')}, {optional_column('launch_on_close')}, "
                f"{optional_column('launch_closes_at')} FROM local_instances WHERE killed_at IS NULL"
            )
            # Keep the addresses of each instance, not the instance, which can be big.
            rows = [(*row[:4], _addresses(row[4]), *row[5:]) for row in cursor]
            for (id_, name, father_id, balance_mu, (ip, uris), service, mem_limit, disk_space, virtualizer,
                 suspended_at, suspended_reason, revive_count, last_revive_reason, last_revived_at,
                 launch_on_close, launch_closes_at) in rows:
                parent_type = (
                    'internal_service' if father_id in internal_ids else
                    'client' if father_id in client_ids else
                    'unknown'
                )
                runtime_virtualizer = str(virtualizer).strip() if virtualizer else DEFAULT_VIRTUALIZER
                try:
                    balance_value = f"{format_mu(int(balance_mu))}"
                except (ValueError, TypeError):
                    balance_value = "Invalid balance"

                vm_pid = "N/A"
                vm_uptime = "N/A"
                vm_mem_rss = "N/A"
                vm_mem_limit_cgroup = "N/A"
                vm_mem_current_cgroup = "N/A"
                # A suspended instance has no VM, so there is no process to read.
                if groupable and not suspended_at and _has_runtime_snapshot(runtime_virtualizer) and id_:
                    snapshot = get_vm_runtime_snapshot(vmachine_id=id_)
                    vm_pid = str(snapshot.get("pid")) if snapshot.get("pid") is not None else "N/A"
                    vm_uptime = seconds_to_readable(snapshot.get("uptime_s"))
                    vm_mem_rss = bytes_to_readable(snapshot.get("mem_rss_bytes"))
                    vm_mem_limit_cgroup = cgroup_limit_to_readable(
                        snapshot.get("cgroup_memory_max_raw"),
                        snapshot.get("cgroup_memory_max_bytes"),
                    )
                    vm_mem_current_cgroup = bytes_to_readable(snapshot.get("cgroup_memory_current_bytes"))

                instances.append({
                    'id': id_ or 'N/A',
                    'name': name or 'N/A',
                    'external_token': 'N/A',
                    'service': get_tag(service),
                    'ip': ip,
                    'parent_id': father_id or 'None',
                    'parent_type': parent_type,
                    'balance': balance_value,
                    'state': closing_display.state_label(suspended_at, suspended_reason),
                    # What this node told the client about closing time at launch (#344).
                    'closing': _closing_cell(
                        launch_on_close, launch_closes_at,
                        closing_display.broken_commitment(
                            suspended_at, suspended_reason, launch_closes_at)),
                    # A crash loop shows here (issue #594): how many times the VM was
                    # started again on its own disk, and the last time why and when.
                    'revives': (
                        f"{int(revive_count)} (last: {last_revive_reason or 'unknown'}, {last_revived_at} UTC)"
                        if revive_count else '0'
                    ),
                    'location': 'local',
                    'virtualizer': runtime_virtualizer,
                    'mem_limit': bytes_to_readable(mem_limit),
                    'disk_space': bytes_to_readable(disk_space),
                    'vm_pid': vm_pid,
                    'vm_uptime': vm_uptime,
                    'vm_mem_rss': vm_mem_rss,
                    'vm_mem_limit_cgroup': vm_mem_limit_cgroup,
                    'vm_mem_current_cgroup': vm_mem_current_cgroup,
                    **({
                        'service_id': service,
                        'balance_mu': _int_or_none(balance_mu),
                        'suspended_at': suspended_at,
                        'suspended_reason': suspended_reason,
                        'on_close': launch_on_close,
                        'closes_at': _int_or_none(launch_closes_at),
                        'closed_before_announced': closing_display.broken_commitment(
                            suspended_at, suspended_reason, launch_closes_at),
                        'revive_count': _int_or_none(revive_count) or 0,
                        'last_revive_reason': last_revive_reason,
                        'last_revived_at': last_revived_at,
                        'mem_limit_bytes': mem_limit,
                        'disk_space_bytes': disk_space,
                        'uris': uris,
                        'runtime': get_vm_runtime_snapshot(vmachine_id=id_)
                        if not suspended_at and _has_runtime_snapshot(runtime_virtualizer) and id_ else None,
                        'usage': _live_usage(id_) if id_ and not suspended_at else None,
                        'tunnels': tunnel_ids(id_, name),
                    } if as_json else {}),
                })

        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='delegated_instances';")
        if cursor.fetchone():
            delegated_suspended = (
                "suspended_at" if column_exists(conn, "delegated_instances", "suspended_at") else "NULL"
            )
            def optional_delegated(column):
                return column if column_exists(conn, "delegated_instances", column) else "NULL"

            cursor.execute(
                "SELECT token_delegation, id, peer_id, father_id, serialized_instance, service_id, "
                f"balance_mu, {delegated_suspended}, {optional_delegated('quote_on_close')}, "
                f"{optional_delegated('quote_closes_at')} FROM delegated_instances WHERE killed_at IS NULL"
            )
            rows = [(*row[:4], _addresses(row[4]), *row[5:]) for row in cursor]
            for (external_token, id, peer_id, father_id, (ip, uris), service, balance_mu, suspended_at,
                 quote_on_close, quote_closes_at) in rows:
                parent_type = 'client' if father_id in client_ids else 'unknown'

                # The deposit this node holds for the instance, in our MU -- the same
                # figure the local rows above show, and the one its father gets back
                # when it stops. Asking the peer instead would show the balance of
                # this node's own account there, on the peer's scale, once per row and
                # over the network.
                try:
                    balance_value = f"{format_mu(int(balance_mu))}"
                except (TypeError, ValueError):
                    balance_value = "N/A"
                
                instances.append({
                    'id': id or 'N/A',
                    'external_token': external_token,
                    'service': get_tag(service),
                    'ip': ip,
                    'parent_id': father_id or 'N/A',
                    'parent_type': parent_type,
                    'balance': balance_value,
                    # The peer has it suspended (issue #594): this node charges nothing for it.
                    'state': 'suspended on the peer' if suspended_at else 'running',
                    # What the peer quoted about closing time (#344).
                    'closing': _closing_cell(quote_on_close, quote_closes_at, False),
                    'location': peer_id or 'Unknown Peer',
                    'virtualizer': 'delegated',
                    'mem_limit': 'N/A',
                    'disk_space': 'N/A',
                    'vm_pid': 'N/A',
                    'vm_uptime': 'N/A',
                    'vm_mem_rss': 'N/A',
                    'vm_mem_limit_cgroup': 'N/A',
                    'vm_mem_current_cgroup': 'N/A',
                    **({
                        'service_id': service,
                        'balance_mu': _int_or_none(balance_mu),
                        'suspended_at': suspended_at,
                        'on_close': quote_on_close,
                        'closes_at': _int_or_none(quote_closes_at),
                        'uris': uris,
                    } if as_json else {}),
                })

    except sqlite3.Error as e:
        if as_json:
            from src.commands._catalogue import emit_error
            conn.close()
            return emit_error(True, f"An error occurred while retrieving instances: {e}")
        print(f"An error occurred while retrieving instances: {e}")
    except Exception as e:
        if as_json:
            from src.commands._catalogue import emit_error
            conn.close()
            return emit_error(True, f"An unexpected error occurred: {e}")
        print(f"An unexpected error occurred: {e}")
    finally:
        conn.close()

    if search:
        filtered_instances = []
        search_lower = search.lower()
        for inst in instances:
            combined_data = " ".join(str(v).lower() for v in inst.values())
            if search_lower in combined_data:
                filtered_instances.append(inst)
        instances = filtered_instances

    if as_json:
        from src.commands._catalogue import emit_json
        payload = {"instances": instances}
        if include_dead:
            payload["dead_instances"] = _read_dead_instances(search)
        emit_json(payload)
        return True

    if not instances:
        if search:
            print(f"No service instances found matching '{search}'.")
        else:
            print("No service instances found.")
        return True

    def format_instance(inst, prefix="", include_runtime=False):
        color = '\033[37m' if inst.get('location', 'local') != 'local' else ''
        reset = '\033[0m' if color else ''

        def format_line(label, value):
            lines = str(value).splitlines()
            first_line = lines[0] if lines else ""
            first = f"{prefix}{label}: {first_line}"
            rest = [f"{prefix}    {line}" for line in lines[1:]]
            return [first] + rest

        fields = [
            ("ID", "id"),
            ("Name", "name"),
            ("Service", "service"),
            ("External token", "external_token"),
            ("API", "ip"),
            ("Parent ID", "parent_id"),
            ("Parent Type", "parent_type"),
            ("Balance", "balance"),
            ("State", "state"),
            ("Closing", "closing"),
            ("Revives", "revives"),
            ("Location", "location"),
            ("Virtualizer", "virtualizer"),
            ("Memory limit", "mem_limit"),
            ("Disk limit", "disk_space"),
        ]
        if include_runtime and _has_runtime_snapshot(inst.get("virtualizer")):
            fields.extend(
                [
                    ("VM PID", "vm_pid"),
                    ("VM Uptime", "vm_uptime"),
                    ("VM Memory (RSS)", "vm_mem_rss"),
                    ("VM Memory limit (cgroup)", "vm_mem_limit_cgroup"),
                    ("VM Memory current (cgroup)", "vm_mem_current_cgroup"),
                ]
            )
        output_lines = []
        for label, key in fields:
            # Only a local instance is ever revived here.
            if key == "revives" and key not in inst:
                continue
            # A row with no closing terms (the database is older, or nothing was kept).
            if key == "closing" and inst.get(key) in (None, "-"):
                continue
            output_lines.extend(format_line(label, inst.get(key, 'N/A')))

        for line in output_lines:
            print(f"{color}{line}{reset}")

    if groupable:
        inst_map = {inst['id']: inst for inst in instances if inst.get('id') != 'N/A'}
        children = {inst_id: [] for inst_id in inst_map.keys()}
        roots = []
        processed_ids = set()

        for inst_id, inst in inst_map.items():
            pid = inst.get('parent_id')
            if pid != 'None' and pid != 'N/A' and pid in inst_map:
                if pid not in children:
                    children[pid] = []
                children[pid].append(inst_id)
                processed_ids.add(inst_id)

        for inst_id in inst_map.keys():
            if inst_id not in processed_ids:
                pid = inst_map[inst_id].get('parent_id')
                if pid == 'None' or pid == 'N/A' or pid not in inst_map:
                    roots.append(inst_id)

        printed_nodes = set()
        def print_tree(node_id, prefix=""):
            if node_id in printed_nodes: return
            printed_nodes.add(node_id)

            if node_id not in inst_map: return

            format_instance(inst_map[node_id], prefix, include_runtime=True)
            node_children = children.get(node_id, [])
            if node_children:
                print(f"{prefix}Dependencies:")
                print()
                for i, cid in enumerate(node_children):
                    print_tree(cid, prefix + "    ")
                    if i < len(node_children) - 1:
                        print()

        for i, rid in enumerate(roots):
            print_tree(rid)
            if i < len(roots) - 1:
                print("\n" + "-" * 40 + "\n")

    else:
        for i, inst in enumerate(instances):
            format_instance(inst, include_runtime=False)
            if i < len(instances) - 1:
                print("-" * 40 + "\n")
    return True
