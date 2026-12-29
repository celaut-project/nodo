"""One bridge, one subnet, one allocator: the host network every microVM shares.

This is the clearest reason the family layer exists rather than each backend
carrying its own copy. Host networking is a single resource. There is one bridge,
one guest subnet, one IP/MAC allocator that reads every VM's runtime state to
avoid handing the same address out twice, and one FORWARD chain the per-VM policy
is written into. Two backends allocating from stores they cannot see each other's
entries in would collide, and the collision would look like a guest that boots
and cannot be reached.

The guest-facing model, unchanged: a tap per VM enslaved to a host bridge, an
address derived from the ``vmachine_id`` rather than served by DHCP, and
guest-to-guest traffic routed through the host so the allow-list on the forward
hook actually sees it (see :func:`ensure_guest_l2_isolation`).

Configuration still lives under ``virtualizers.ch.*``. Those keys are a
user-visible surface -- they are in every installed node's ``config.yaml`` and in
the installer -- so renaming them is a separate change from moving the code that
reads them. See ``docs/BACKENDS.md``.
"""
import hashlib
import ipaddress
import os
import shutil
import threading
import time
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from protos import celaut_pb2 as celaut
from src.database.sql_connection import SQLConnection
from src.utils import logger as log
from src.utils import descriptor_file, network_domain
from src.utils.config import ConfigManager
from src.utils.firewall import firewalld_conflict, policy as fw_policy
from src.utils.firewall.errors import FirewallUnavailable
from src.utils.privileges import can_admin_network
from src.virtualizers.firewall import (
    TransportProtocol,
    allow_all_egress as vm_allow_all_egress,
    allow_connection_to_instance as vm_allow_connection_to_instance,
    allow_host_connection as vm_allow_host_connection,
    block_all as vm_block_all,
)
from src.virtualizers.microvm import firewall as vm_firewall, serial
from src.virtualizers.microvm.errors import HostFailure, MicroVMError
from src.virtualizers.microvm.host import ensure_command_available, run, write_sysctl
from src.virtualizers.microvm.runtime_state import list_runtime_states

env_manager = ConfigManager()
sc = SQLConnection()

NETWORK_MODE = env_manager.get("virtualizers.ch.NETWORK_MODE", "tap_bridge")
NETWORK_BRIDGE_NAME = env_manager.get("virtualizers.ch.NETWORK_BRIDGE_NAME", "nodo-br-ch")
NETWORK_SUBNET = env_manager.get("virtualizers.ch.NETWORK_SUBNET", "192.168.200.0/24")
NETWORK_GATEWAY_IP = env_manager.get("virtualizers.ch.NETWORK_GATEWAY_IP", "192.168.200.1")
GUEST_NET_DEVICE = env_manager.get("virtualizers.ch.GUEST_NET_DEVICE", "auto")


def ip_network() -> ipaddress.IPv4Network:
    try:
        network = ipaddress.ip_network(NETWORK_SUBNET, strict=False)
    except ValueError as e:
        raise MicroVMError(f"Invalid NETWORK_SUBNET: {NETWORK_SUBNET}") from e

    if network.version != 4:
        raise MicroVMError("Only IPv4 subnets are supported for microVM networking.")
    if network.num_addresses < 4:
        raise MicroVMError(f"NETWORK_SUBNET too small for VM allocation: {NETWORK_SUBNET}")
    return network


# Allocation and registration are far apart: a launch picks its address, then spends
# seconds copying the rootfs and writing the firewall before any runtime state or
# row records it. Without something spanning that gap two concurrent launches see
# the same free slot (#607). The lock makes pick-and-reserve atomic; the reservation
# is what the next pick sees, until the launch has recorded the address or failed.
_allocation_lock = threading.RLock()
_reservations: Dict[str, str] = {}


def release_ip(vmachine_id: str) -> None:
    """Drop this id's in-memory reservation, a no-op if it holds none.

    Called when the launch is over: by then the runtime state records the address, or
    the launch failed and the address has to be free again.
    """
    with _allocation_lock:
        _reservations.pop(vmachine_id, None)


def used_ips() -> set[str]:
    """Every guest address this node has already committed.

    Both sources are needed and neither subsumes the other: the runtime states
    cover VMs the node has launched (including a foreign-backend one, and one
    still booting with no database row yet), and the database covers rows whose
    state file a teardown already removed. A third, in-memory one covers a launch
    that has picked its address and not recorded it yet.
    """
    with _allocation_lock:
        used: set[str] = set(_reservations.values())

    for state in list_runtime_states().values():
        ip = state.get("ip")
        if isinstance(ip, str) and ip:
            used.add(ip)

    for vmachine_id in sc.get_all_internal_containers_ids():
        ip = sc.get_internal_ip(id=vmachine_id)
        if ip:
            used.add(ip)

    return used


def _probe_held_ips() -> set[str]:
    """Addresses the reachability probe holds on the bridge, see #493.

    The probe draws from the same subnet, and a namespace a dead process leaked
    keeps answering ARP for its address: a guest given that address boots and is
    never reached. Best-effort, because the allocator must not fail on a host
    where the namespaces cannot be read.
    """
    try:
        from src.utils.firewall.reachability import probe_held_addresses

        return probe_held_addresses()
    except Exception as e:
        log.LOGGER(f"Could not read the addresses held by reachability probes: {e}")
        return set()


def reserved_ip(vmachine_id: str) -> Optional[str]:
    """The address this id already holds, or None if it holds none.

    An instance that is suspended or waiting to be revived keeps its row (and so its
    address) while its VM is gone: that row, or a runtime state a crashed VM left
    behind, is the reservation. :func:`used_ips` counts it against every *other* id,
    and this is how the owner gets it back, so a revived instance comes up on exactly
    the address it had instead of probing past its own reservation.
    """
    with _allocation_lock:
        pending = _reservations.get(vmachine_id)
    if pending:
        return pending
    state = list_runtime_states().get(vmachine_id) or {}
    ip = state.get("ip")
    if isinstance(ip, str) and ip:
        return ip
    return sc.get_internal_ip(id=vmachine_id) or None


def deterministic_ip_and_mac(vmachine_id: str) -> Tuple[str, str]:
    """An address and MAC for this VM, derived from its id rather than served.

    No DHCP, so the address is stable for the life of the VM and the firewall can
    be written against it before the guest exists. Derived from the id and then
    probed against :func:`used_ips`, so two VMs never share one. An id that already
    holds an address (see :func:`reserved_ip`) gets that address back, whatever the
    probe would now pick: it is its own reservation, and a revived instance has to
    come back on the address its clients and its firewall rules know. Addresses held
    by a reachability probe's namespace are skipped too: the node has no record of
    them, but they answer on the bridge all the same.

    The MAC, like the tap name (:func:`create_tap`), is a pure function of the id, so
    nothing needs reserving for them: two ids only share one by a hash collision.

    The address is reserved in memory before this returns, under a process-wide lock,
    so a concurrent launch cannot be handed it (#607). The caller must call
    :func:`release_ip` once the launch has recorded it or has failed.
    """
    with _allocation_lock:
        return _allocate_ip_and_mac(vmachine_id)


def _allocate_ip_and_mac(vmachine_id: str) -> Tuple[str, str]:
    network = ip_network()
    gateway_ip = ipaddress.ip_address(NETWORK_GATEWAY_IP)
    if gateway_ip not in network:
        raise MicroVMError(
            f"NETWORK_GATEWAY_IP {NETWORK_GATEWAY_IP} does not belong to subnet {NETWORK_SUBNET}"
        )

    hosts = network.num_addresses - 2
    if hosts <= 1:
        raise MicroVMError(f"No usable host addresses in subnet {NETWORK_SUBNET}")

    digest = hashlib.sha256(vmachine_id.encode("utf-8")).digest()
    mac = f"02:{digest[0]:02x}:{digest[1]:02x}:{digest[2]:02x}:{digest[3]:02x}:{digest[4]:02x}"

    held = reserved_ip(vmachine_id)
    if held:
        try:
            held_address = ipaddress.ip_address(held)
        except ValueError:
            held_address = None
        if held_address is not None and held_address in network and held_address != gateway_ip:
            _reservations[vmachine_id] = held
            return held, mac

    used = used_ips() | _probe_held_ips()
    seed = int.from_bytes(digest[:8], "big")

    selected_ip: Optional[str] = None
    for offset in range(hosts):
        host_index = ((seed + offset) % hosts) + 1
        candidate = ipaddress.ip_address(int(network.network_address) + host_index)
        candidate_str = str(candidate)
        if candidate == gateway_ip:
            continue
        if candidate_str in used:
            continue
        selected_ip = candidate_str
        break

    if not selected_ip:
        raise HostFailure(f"No available IPs in subnet {NETWORK_SUBNET}")

    _reservations[vmachine_id] = selected_ip
    return selected_ip, mac


def ensure_guest_bridge() -> ipaddress.IPv4Network:
    """Create the guest bridge with its gateway address, idempotently. Root only.

    Split out of :func:`preflight` because the bridge is needed before any
    instance runs: it is the only vantage point from which the gateway port can be
    probed the way a guest reaches it (``src.utils.firewall.reachability``), and
    creating it lazily on the first launch meant that at every moment the node
    actually had to decide something about that port -- assigning it, verifying it
    at startup -- the bridge did not exist and nothing could be proven.

    Only the link, its address and its state. Forwarding, masquerading and guest
    isolation stay in :func:`preflight`: they are about carrying guest traffic,
    which is the virtualizer's business and not the gateway's.
    """
    network = ip_network()

    link = run(["ip", "link", "show", NETWORK_BRIDGE_NAME], check=False)
    if link.returncode != 0:
        run(["ip", "link", "add", NETWORK_BRIDGE_NAME, "type", "bridge"])

    # A bridge with no MAC of its own takes the MAC of one of its ports, and each
    # change removes all its neighbour entries, the permanent ones too: a new guest
    # would remove the ARP protection of the older ones (see create_tap). The set
    # removes them as well, so it is done only when the MAC is not this one.
    gateway = ipaddress.ip_address(NETWORK_GATEWAY_IP)
    mac = "02:00:" + ":".join(f"{byte:02x}" for byte in gateway.packed)
    if mac not in (link.stdout or ""):
        run(["ip", "link", "set", "dev", NETWORK_BRIDGE_NAME, "address", mac])

    addr_show = run(["ip", "-4", "addr", "show", "dev", NETWORK_BRIDGE_NAME], check=False)
    expected_cidr = f"{NETWORK_GATEWAY_IP}/{network.prefixlen}"
    if expected_cidr not in (addr_show.stdout or ""):
        run(["ip", "addr", "add", expected_cidr, "dev", NETWORK_BRIDGE_NAME])

    run(["ip", "link", "set", NETWORK_BRIDGE_NAME, "up"])
    return network


def firewalld_refusal() -> Optional[str]:
    """Why this host starts no instance because of firewalld (#941), or None.

    Asked before each start, a revive and a wake. It writes the reason to the log and
    to the operator notice that ``nodo info`` shows, and removes the notice when the
    reason is gone. None for a process that cannot change the firewall: it cannot
    start a guest, and it cannot tell which backend the node uses.
    """
    if not can_admin_network():
        return None
    try:
        backend = vm_firewall.backend()
    except FirewallUnavailable:
        return None  # No backend at all: the preflight fails with that.
    reason = firewalld_conflict.refusal(backend)
    try:
        if reason is None:
            ConfigManager().clear_firewalld_refusal_notice()
        else:
            log.LOGGER(f"[FW] {reason}")
            ConfigManager().emit_firewalld_refusal_notice(
                "nodo does not start instances: firewalld and the iptables backend", reason)
    except Exception as e:
        log.LOGGER(f"[FW] Could not settle the firewalld notice: {e}")
    return reason


def preflight() -> ipaddress.IPv4Network:
    """Everything the host must be doing before a guest can be given a tap.

    It does not depend on the service, so its failure is the node's own (#923).
    """
    try:
        return _preflight()
    except Exception as e:
        raise HostFailure(str(e)) from e


def _preflight() -> ipaddress.IPv4Network:
    if NETWORK_MODE != "tap_bridge":
        raise MicroVMError(
            f"Unsupported NETWORK_MODE '{NETWORK_MODE}'. This phase supports only 'tap_bridge'."
        )

    for command in ("ip", "bridge", "sysctl", "debugfs", "ping"):
        ensure_command_available(command)

    # Either netfilter front-end will do; the backend picks whichever this host
    # actually speaks, so demanding iptables specifically would fail an
    # nftables-only host that works perfectly well.
    if not any(shutil.which(command) for command in ("nft", "iptables")):
        raise MicroVMError(
            "No netfilter tool found in PATH: install nftables (preferred) or iptables."
        )

    reason = firewalld_refusal()
    if reason:
        raise MicroVMError(reason)

    network = ensure_guest_bridge()

    write_sysctl("net.ipv4.ip_forward", "1")
    ensure_guest_l2_isolation()
    # Not fatal, on purpose. This is the one thing nodo writes into a table it does
    # not own, and a host that refuses it -- or an operator who turned it off -- has
    # a node that still boots guests. What must not happen is booting them while
    # claiming the network is fine: 'nodo doctor' settles that with a real packet.
    _ensure_forward_compat()
    _report_firewalld_zone()
    ensure_masquerade(network)
    ensure_guest_ipv6_drop()
    disable_ipv6(NETWORK_BRIDGE_NAME)

    return network


#: firewalld's verdict from the last preflight in this process, for the launch path:
#: a guest granted network tag '*' on a host that will reject its egress gets that
#: said in the log next to the grant, instead of a success line. None until read.
FIREWALLD_VERDICT = None


def _report_firewalld_zone() -> None:
    """Tell the operator when firewalld will reject what nodo allows on the bridge.

    ``_ensure_forward_compat`` cannot help here: firewalld's own ``inet firewalld
    filter_FORWARD`` rejects forwarded traffic by zone and by policy, after nodo's
    accepts. Two paths break, each with its own missing piece: guest to guest
    (the bridge needs a zone that forwards) and guest to the Internet (it needs a
    policy from that zone to the uplink's). This raises the operator notice the
    gateway port uses, so it reaches ``nodo info``, ``nodo status``, the TUI and the
    installer without root. It is read from firewalld's configuration (``nodo
    doctor`` sends the real packets and is the authority); see
    ``src/utils/firewall/firewalld_bridge.py``.

    Never raises and never fatal: it is advice about the host, not a requirement.
    """
    global FIREWALLD_VERDICT
    try:
        from src.utils.firewall import firewalld_bridge as fwd

        manager = ConfigManager()
        verdict = fwd.assess(NETWORK_BRIDGE_NAME)
        FIREWALLD_VERDICT = verdict
        if not verdict.blocked:
            # Fixed or not running: nothing to say. A stale notice goes only when
            # the answer is conclusive -- an unreadable one proves nothing.
            if not verdict.running or verdict.conclusive:
                manager.clear_forward_notice()
            for note in verdict.notes:
                log.LOGGER(f"[FW] firewalld: {note}")
            return

        for problem in verdict.problems(NETWORK_BRIDGE_NAME):
            log.LOGGER(f"[FW] firewalld ({fwd.FIREWALLD_CHAIN}) rejects {problem}")
        ports = []
        for read in (manager.gateway_port_or_none, manager.get_plaintext_gateway_port):
            try:
                port = read()
            except Exception:
                continue
            if isinstance(port, int) and port > 0 and port not in ports:
                ports.append(port)
        commands = fwd.setup_commands(NETWORK_BRIDGE_NAME, ports)
        manager.emit_forward_notice(
            fwd.notice_title(NETWORK_BRIDGE_NAME, verdict),
            fwd.notice_body(NETWORK_BRIDGE_NAME, commands, verdict),
            command=fwd.one_line(commands),
        )
    except Exception as e:
        log.LOGGER(f"[FW] Could not evaluate firewalld for the guest bridge: {e}")


def _egress_blocked_by_firewalld() -> bool:
    verdict = FIREWALLD_VERDICT
    return bool(verdict is not None and verdict.running and verdict.egress is False)


def _ensure_forward_compat() -> None:
    """Ask for the guest paths back from whatever else filters this host's FORWARD.

    See ``src/utils/firewall/compat.py`` for what this does and, just as important,
    what it cannot reach -- firewalld's own table is out of its range, and saying so
    is better than a rule that looks like it should have worked.
    """
    from src.virtualizers.firewall import ensure_forward_compat

    try:
        state = ensure_forward_compat(NETWORK_BRIDGE_NAME)
    except Exception as e:
        log.LOGGER(f"[FW] Could not evaluate the forward compatibility rules: {e}")
        return
    if state.error:
        log.LOGGER(f"[FW] {state.detail} {state.error}")


def ensure_guest_l2_isolation() -> None:
    """Route guest-to-guest traffic through the host, where the policy lives.

    ``block_all`` and every ``allow`` nodo writes sit on the *forward* hook, which
    only sees packets the host routes. Two guests on this bridge share one L2
    domain: they ARP each other directly and their frames are switched tap to
    tap, never reaching that hook. So the allow-list is a no-op for the one class
    of destination that matters most -- the other instances on this node.

    Isolating the ports (see :func:`create_tap`) alone only breaks things: the
    neighbour stops answering ARP, so a service cannot reach its own dependency
    either. Proxy ARP is the other half. The host answers on the neighbour's
    behalf, the guest hands it the frame, and the host routes it -- which is
    exactly what puts the packet in front of the forward chain. ``proxy_arp_pvlan``
    is the variant that replies on the interface the request arrived on; plain
    ``proxy_arp`` stays silent in that case, which is the case we have. And
    redirects have to go: otherwise the host helpfully tells the guest to talk to
    the neighbour directly, which isolation has just made impossible.

    Failing here is deliberate. A half-applied setup is the worst outcome: either
    guests reach each other unfiltered while the rules claim otherwise, or
    dependencies break with no ARP answer and no route.
    """
    for key, value in (
        (f"net.ipv4.conf.{NETWORK_BRIDGE_NAME}.proxy_arp", "1"),
        (f"net.ipv4.conf.{NETWORK_BRIDGE_NAME}.proxy_arp_pvlan", "1"),
        (f"net.ipv4.conf.{NETWORK_BRIDGE_NAME}.send_redirects", "0"),
    ):
        write_sysctl(key, value)


def ensure_masquerade(network: ipaddress.IPv4Network) -> None:
    """Source-NAT the guest subnet on its way off this host.

    Shared by every VM in NETWORK_SUBNET, so it is never part of a single
    instance's teardown: removing it would cut connectivity for the others.
    """
    from src.virtualizers.microvm.firewall import backend

    rule = fw_policy.masquerade_rule(network.with_prefixlen)
    try:
        if backend().ensure(rule):
            log.LOGGER(f"[FW] Masquerading {network.with_prefixlen} on egress.")
    except Exception as e:
        raise MicroVMError(f"Could not ensure the guest subnet masquerade: {e}") from e


def ensure_guest_ipv6_drop() -> None:
    """Drop all IPv6 that a guest sends through the host. Global, like the masquerade.

    Fatal when it cannot be written, because without it a guest that sets its own
    IPv6 address leaves the host outside every nodo rule, also on a hidden node.
    A kernel without IPv6 has nothing to drop, so that case is skipped.
    """
    from src.virtualizers.microvm.firewall import backend

    if not os.path.isdir("/proc/sys/net/ipv6"):
        return
    rule = fw_policy.guest_ipv6_drop_rule(NETWORK_BRIDGE_NAME)
    try:
        if backend().ensure(rule):
            log.LOGGER(f"[FW] Dropping guest IPv6 from {NETWORK_BRIDGE_NAME}.")
    except Exception as e:
        raise MicroVMError(f"Could not ensure the guest IPv6 drop: {e}") from e


def disable_ipv6(interface: str) -> None:
    """Do not let the host read IPv6 on the guest bridge or on a tap (#939).

    nodo gives a guest IPv4 only, and it knows a guest by its IPv4 address. A guest
    that sets an IPv6 address could reach the host without that identity. With IPv6
    off on an interface, the kernel drops each IPv6 packet that arrives there.
    """
    if os.path.isdir("/proc/sys/net/ipv6"):
        write_sysctl(f"net.ipv6.conf.{interface}.disable_ipv6", "1")


def create_tap(vmachine_id: str, vm_ip: str, mac: str) -> str:
    """Make the tap of a guest. The guest can use only ``mac`` and ``vm_ip`` on it.

    Each other check of nodo identifies a guest by its address, so this one comes
    first (#939):

    * the bridge port is locked: it accepts only frames from the static FDB entry,
      which is ``mac``;
    * an nft or iptables rule drops IPv4 from ``mac`` with a different address;
    * the neighbour entry of ``vm_ip`` is permanent, so the ARP of a different
      guest cannot change where the host sends the packets for this one;
    * the host takes nothing on the tap itself. The bridge gives it the frames to a
      link-local group address there, past the port lock (see
      ``policy.tap_drop_rule``): no IP, no IPv6 and no ARP answer on the tap.

    The state is in the kernel, so it stays while the node restarts. It raises, and
    removes the tap, when the host cannot do one of these (a port lock needs Linux
    5.18 or later).
    """
    from src.virtualizers.microvm.firewall import backend

    tap_suffix = hashlib.sha1(vmachine_id.encode("utf-8")).hexdigest()[:10]
    tap_name = f"tap{tap_suffix}"

    # Check if TAP already exists and delete it to avoid conflicts
    if run(["ip", "link", "show", "dev", tap_name], check=False).returncode == 0:
        run(["ip", "link", "del", tap_name], check=False)

    # Owned by the user the hypervisor runs as, which is this process's: a tap with
    # no owner can be opened by any local user (/dev/net/tun is 0666), and one owned
    # by somebody else makes the hypervisor's TUNSETIFF fail with EPERM. Brought UP
    # below, before the hypervisor starts, because a hypervisor without
    # CAP_NET_ADMIN cannot bring it up itself (SIOCSIFFLAGS). Both are measured in
    # docs/proposals/rootless-nodo.md.
    run(["ip", "tuntap", "add", "dev", tap_name, "mode", "tap", "user", str(os.geteuid())])
    try:
        run(["ip", "link", "set", tap_name, "master", NETWORK_BRIDGE_NAME])
        # An isolated bridge port can only exchange frames with the bridge itself,
        # never with another isolated port, so a guest reaches its neighbours through
        # the host -- and through the firewall. See ensure_guest_l2_isolation for the
        # proxy-ARP half this depends on.
        run(["ip", "link", "set", "dev", tap_name, "type", "bridge_slave",
             "isolated", "on", "learning", "off", "locked", "on"])
        run(["bridge", "fdb", "replace", mac, "dev", tap_name, "master", "static"])
        run(["ip", "neigh", "replace", vm_ip, "lladdr", mac,
             "dev", NETWORK_BRIDGE_NAME, "nud", "permanent"])
        backend().ensure(fw_policy.source_check_rule(vmachine_id, vm_ip, mac, NETWORK_BRIDGE_NAME))
        backend().ensure(fw_policy.tap_drop_rule(vmachine_id, tap_name))
        disable_ipv6(tap_name)
        # 8 is "answer no ARP request". The IP rule does not see ARP.
        write_sysctl(f"net.ipv4.conf.{tap_name}.arp_ignore", "8")
        run(["ip", "link", "set", tap_name, "up"])
    except Exception:
        delete_tap(tap_name, vm_ip)
        raise

    return tap_name


def release_neighbor(vm_ip: str) -> None:
    """Remove the permanent neighbour entry that :func:`create_tap` made."""
    run(["ip", "neigh", "del", vm_ip, "dev", NETWORK_BRIDGE_NAME], check=False)


def delete_tap(tap_name: str, vm_ip: str) -> None:
    run(["ip", "link", "del", tap_name], check=False)
    release_neighbor(vm_ip)


def add_dnat_rule(
    vmachine_id: str, protocol: str, external_port: int, vm_ip: str, internal_port: int
) -> None:
    """Publish a guest port on the host.

    PREROUTING does the translation; the FORWARD pair lets the translated packet
    and its replies past the guest policy. OUTPUT is not involved because it only
    sees traffic the host itself originates.

    Nothing is returned: the rules carry this VM's comment prefix, so teardown
    deletes them by prefix instead of replaying the arguments that created them.
    """
    from src.virtualizers.microvm.firewall import backend

    active = backend()
    for rule in fw_policy.port_forward_rules(
        vmachine_id=vmachine_id,
        vm_ip=vm_ip,
        protocol=protocol,
        external_port=external_port,
        internal_port=internal_port,
        bridge=NETWORK_BRIDGE_NAME,
    ):
        try:
            active.ensure(rule)
        except Exception as e:
            raise MicroVMError(
                f"Could not publish {protocol} port {external_port} for {vmachine_id}: {e}"
            ) from e


def replay_legacy_cleanup_rules(
    commands: List[List[str]], log_prefix: str = ""
) -> None:
    """Replay the removal commands stored by pre-nftables versions of nodo.

    Kept for runtime state written before rules were deleted by comment. New
    instances persist an empty list and are torn down by comment prefix instead,
    so for anything this version launched the list is empty and this is a no-op.

    ``log_prefix`` turns each attempt into a log line, which teardown wants and
    the launcher's own failure path does not -- there the exception being handled
    is the thing worth reading.
    """
    for command in commands:
        try:
            run(command, check=False)
            if log_prefix:
                log.LOGGER(f"{log_prefix} cleanup DNAT rule attempted: {command}")
        except Exception as e:
            if log_prefix:
                log.LOGGER(f"{log_prefix} error cleaning DNAT rule {command}: {e}")


def log_host_network_probe(log_prefix: str, vm_ip: str, tap_name: Optional[str]) -> None:
    probes: List[Tuple[str, List[str]]] = [
        ("bridge_addr", ["ip", "-4", "addr", "show", "dev", NETWORK_BRIDGE_NAME]),
        ("route_to_vm", ["ip", "-4", "route", "get", vm_ip]),
        ("neigh_vm", ["ip", "-4", "neigh", "show", vm_ip]),
    ]
    if tap_name:
        probes.append(("tap_link", ["ip", "link", "show", tap_name]))

    for label, command in probes:
        result = run(command, check=False)
        stdout = (result.stdout or "").strip() or "<empty>"
        stderr = (result.stderr or "").strip() or "<empty>"
        log.LOGGER(
            f"{log_prefix} host network probe {label}: rc={result.returncode}, "
            f"stdout={stdout}, stderr={stderr}"
        )


def ready_timeout_seconds(raw_timeout) -> float:
    """Validate a configured readiness timeout.

    Taken as an argument because the two hypervisors need different windows for
    the same guest: a KVM boot answers in a second, and the same image under TCG
    emulation takes an order of magnitude longer. Both must be positive numbers,
    and a typo has to fail here rather than turn into an immediate timeout that
    reads as a broken guest.
    """
    try:
        timeout = float(raw_timeout)
    except (TypeError, ValueError) as e:
        raise MicroVMError(
            f"Invalid GUEST_NETWORK_READY_TIMEOUT_S value: {raw_timeout!r}"
        ) from e

    if timeout <= 0:
        raise MicroVMError(
            f"GUEST_NETWORK_READY_TIMEOUT_S must be > 0. Got: {raw_timeout!r}"
        )
    return timeout


def wait_guest_network_ready(
    log_prefix: str,
    vm_ip: str,
    timeout_s: float,
    serial_log_path: Optional[Path],
    check_host: Optional[Callable[[], None]] = None,
) -> None:
    """Block until the guest answers on the network, or say why it never will.

    Only a ping answer counts. The neighbour entry of the guest is permanent from
    the start (see :func:`create_tap`), so it says nothing about the guest.

    The serial log is polled alongside the ping because a guest whose initramfs
    gave up will never answer, and waiting out the whole timeout for it reports a
    timeout instead of the reason (see ``serial.detect_initramfs_fatal``).
    ``check_host`` raises if a process the guest needs on this host stopped.
    """
    deadline = time.monotonic() + timeout_s
    attempt = 0
    last_ping_stdout = "<empty>"
    last_ping_stderr = "<empty>"
    last_ping_rc: Optional[int] = None

    while time.monotonic() < deadline:
        attempt += 1
        initramfs_fatal = serial.detect_initramfs_fatal(serial_log_path=serial_log_path)
        if initramfs_fatal:
            raise MicroVMError(
                f"Guest initramfs boot error before network ready: {initramfs_fatal}"
            )
        # After the serial log: a guest that gave up stops its daemons too.
        if check_host:
            check_host()

        ping_result = run(["ping", "-4", "-c", "1", "-W", "1", vm_ip], check=False)

        last_ping_rc = ping_result.returncode
        last_ping_stdout = (ping_result.stdout or "").strip() or "<empty>"
        last_ping_stderr = (ping_result.stderr or "").strip() or "<empty>"

        log.LOGGER(
            f"{log_prefix} guest network readiness attempt={attempt}, "
            f"ping_rc={ping_result.returncode}"
        )
        if ping_result.returncode == 0:
            log.LOGGER(
                f"{log_prefix} guest network readiness passed after {attempt} attempt(s)"
            )
            return

        time.sleep(0.5)

    initramfs_fatal = serial.detect_initramfs_fatal(serial_log_path=serial_log_path)
    if initramfs_fatal:
        raise MicroVMError(
            f"Guest initramfs boot error before network ready: {initramfs_fatal}"
        )

    # No output, only an error: ping did not send. The cause is on this host.
    if last_ping_rc and last_ping_stdout == "<empty>" and last_ping_stderr != "<empty>":
        raise MicroVMError(
            f"ping cannot run on this host (exit code {last_ping_rc}): {last_ping_stderr}. "
            f"The node cannot tell if the guest {vm_ip} is ready."
        )

    raise MicroVMError(
        f"Guest network did not become ready within {timeout_s:.1f}s for {vm_ip}. "
        f"last_ping_rc={last_ping_rc}, last_ping_stdout={last_ping_stdout}, "
        f"last_ping_stderr={last_ping_stderr}. "
        "Check guest serial log for initramfs network bootstrap errors and verify "
        "custom initramfs/rootfs entrypoint."
    )


def guest_ip_cmdline_token(vm_ip: str, netmask: str) -> str:
    """The kernel ``ip=`` autoconfiguration token for a guest on this bridge.

    Shared because the addressing is: same bridge, same gateway, same netmask,
    whichever hypervisor boots the guest. What differs is the ``console=`` beside
    it, which is architecture-determined and stays with the backend that builds
    the cmdline.
    """
    guest_dev = str(GUEST_NET_DEVICE).strip() if GUEST_NET_DEVICE is not None else ""
    if not guest_dev or guest_dev.lower() in {"auto", "none"}:
        # Leave the kernel interface field empty so it selects the first usable NIC.
        return f"ip={vm_ip}::{NETWORK_GATEWAY_IP}:{netmask}:::off"
    return f"ip={vm_ip}::{NETWORK_GATEWAY_IP}:{netmask}::{guest_dev}:off"


# Name resolution is deliberately not nodo's business.
#
# This module used to resolve every network tag that looked like a domain and write
# the answers into the guest's own /etc/hosts, plus an /etc/resolv.conf naming the
# bridge address as the guest's nameserver. Both are gone, because both were wrong
# in the same way: the node reached into a filesystem it does not own to install a
# glibc-specific convention that the service could neither declare, refuse, nor
# receive in a format of its choosing -- which is precisely what
# `Container.ConfigDeclaration` exists to avoid.
#
# What the node owes a guest is the DATA, and it already delivers it the declared
# way: `ConfigurationFile.network_resolution` (tags -> peer Instances, each with its
# uri_slot and protocol stack) inside `__config__`, at the path and format the
# service declared. That is strictly richer than a hosts file -- it carries ports,
# protocols and env-filtered peers, and it is not frozen at launch the way a
# resolved A record is.
#
# Name resolution on top of that is a service's job, and the ecosystem already does
# it: a service reads `network_resolution` from its own `__config__` and serves DNS
# from it for whatever inside the guest wants `getaddrinfo`. The injected
# resolv.conf actively broke that -- it pointed the guest at the bridge address,
# where nodo listens for gRPC and nothing answers on 53, instead of leaving the
# guest's own resolver reachable.
#
# A `Network` in the spec is "a logical communication domain": the formal of the domain
# gives its kind. Only the kind `host-name` is a name of DNS.


def configure_guest_firewall_policy(
    log_prefix: str,
    vmachine_id: str,
    vm_ip: str,
    network_resolution: List[celaut.ConfigurationFile.NetworkResolution],
    uses_gateway: bool = True,
) -> None:
    if not vm_block_all(vmachine_id=vmachine_id, source_ip=vm_ip):
        raise MicroVMError(
            f"Failed to apply default deny firewall policy for VM {vmachine_id} ({vm_ip})."
        )

    # NETWORK_GATEWAY_IP is one of this host's own addresses, so this allow goes on
    # the *input* hook. Written as an ordinary egress allow -- which is what it was
    # -- it landed in FORWARD, which a packet addressed to the host never traverses:
    # the rule could not match anything, while the log announced it as granted
    # access. See `policy.allow_host_connection_rule`.
    #
    # The gateway is the only service of the node's own that a guest is given access
    # to. There is no rule for port 53: nodo does not serve DNS, and a guest that wants
    # name resolution gets it from a service (see the note above), reached through the
    # ordinary peer-instance allows or inside its own container.
    #
    # Both of the gateway's ports are opened: the plaintext one is what this guest's
    # __config__ names (a service speaks plain gRPC), and the TLS one is reachable too,
    # so a service that wants to pin the node's certificate can (issue #257).
    #
    # A service with an empty node_protocol declared that it does not use the
    # gateway (#648): neither port is opened for it.
    #
    # Both are read here rather than at import: they are assigned by the daemon, which
    # may well happen after this module was first loaded.
    for gateway_port in dict.fromkeys(
        port
        for port in (
            env_manager.get_plaintext_gateway_port(),
            env_manager.get_gateway_port(),
        )
        if port and uses_gateway
    ):
        if not vm_allow_host_connection(
            vmachine_id=vmachine_id,
            host_ip=NETWORK_GATEWAY_IP,
            port=gateway_port,
            protocol=TransportProtocol.TCP,
            source_ip=vm_ip,
        ):
            raise MicroVMError(
                f"Failed to allow gateway access for VM {vmachine_id}: "
                f"{vm_ip} -> {NETWORK_GATEWAY_IP}:{gateway_port}/tcp"
            )
        log.LOGGER(
            f"{log_prefix} firewall allow gateway: "
            f"{vm_ip} -> {NETWORK_GATEWAY_IP}:{gateway_port}/tcp"
        )

    # The domain all-addresses (local name "*") => open-internet egress. Allow-all is
    # inserted at the head of FORWARD so it takes precedence over the default-deny
    # block_all rule. The node knows the domain by its formal, not by a tag.
    if any(network_domain.is_all_addresses(net_res.network, descriptor_file.bibliography_of(net_res))
           for net_res in network_resolution):
        if not vm_allow_all_egress(vmachine_id=vmachine_id, source_ip=vm_ip):
            raise MicroVMError(
                f"Failed to apply allow-all egress (network tag '*') for VM {vmachine_id} ({vm_ip})."
            )
        log.LOGGER(f"{log_prefix} firewall allow-all egress (network tag '*')")
        if _egress_blocked_by_firewalld():
            # nodo's accept is in place, and firewalld will still reject the packet
            # after it (#639): say so where the grant is logged, not "allowed".
            log.LOGGER(
                f"{log_prefix} firewall warning: network tag '*' is granted in nodo's "
                "table, but firewalld has no policy from the guest bridge's zone to the "
                "uplink, so inet firewalld filter_FORWARD will reject this guest's "
                "Internet traffic. See 'nodo info' or run 'sudo nodo doctor'."
            )

    # Every peer instance, not the first one that works. A resolution is the set of
    # peers the service was told it may reach, and `ConfigurationFile.network_resolution`
    # hands the guest all of them -- so stopping at the first (which this did) opened one
    # peer and silently dropped the rest, leaving the guest a list of addresses its own
    # firewall would refuse. Which peers are reachable has to be the same question inside
    # the guest and at the nftables rule, or the config file is a promise the node does
    # not keep.
    #
    # Nothing noticed while a resolution was at most one instance: `resolve_domain` packs
    # every A record into one Instance's uris, and `allow_connection_to_instance` does walk
    # every uri of the instance it is handed. A `pow:` network resolves to one instance per
    # endpoint (they are separate peers, reached separately, and worth separate rules), which
    # is what made the difference visible.
    for net_res in network_resolution:
        bibliography = descriptor_file.bibliography_of(net_res)
        tag = network_domain.name_of(net_res.network, bibliography) or "<unnamed>"
        if not net_res.peer_instances:
            # Nothing to allow, so nothing failed: '*' is handled above as a rule of
            # its own and resolves to no peer at all, which used to be logged as a
            # rule that "could not be applied" on every start (#639).
            if not network_domain.is_all_addresses(net_res.network, bibliography):
                log.LOGGER(
                    f"{log_prefix} firewall: network tag '{tag}' resolved to no peer "
                    "instance, so there is nothing to allow for it"
                )
            continue
        applied = 0
        for instance in net_res.peer_instances:
            if vm_allow_connection_to_instance(
                vmachine_id=vmachine_id,
                instance=instance,
                source_ip=vm_ip,
                bibliography=bibliography,
            ):
                applied += 1

        if applied:
            log.LOGGER(
                f"{log_prefix} firewall allow network tag '{tag}': "
                f"{applied} of {len(net_res.peer_instances)} peer instance(s)"
            )
        else:
            log.LOGGER(
                f"{log_prefix} firewall warning: no egress rule could be applied for network tag '{tag}'"
            )
