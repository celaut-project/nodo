import io
import json
import os
import sqlite3
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

IMPORT_ERROR = None
try:
    from protos import celaut_pb2 as celaut
    from tests.bibliography_helper import stored_instance
    from src.commands import instances as instances_cmd
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc
    celaut = None  # type: ignore[assignment]
    instances_cmd = None  # type: ignore[assignment]


def _serialized_instance() -> bytes:
    instance = celaut.Instance()
    slot = celaut.Instance.Uri_Slot()
    slot.internal_port = 5000
    slot.uri.append(celaut.Uri(ip="127.0.0.1", port=5000))
    instance.uri_slot.append(slot)
    return stored_instance(instance)


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class CommandsInstancesCloudHypervisorTests(unittest.TestCase):
    def _build_db(self, db_path: str) -> None:
        conn = sqlite3.connect(db_path)
        try:
            cur = conn.cursor()
            cur.execute(
                """
                CREATE TABLE local_instances (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL UNIQUE,
                    ip TEXT,
                    father_id TEXT,
                    balance_mu TEXT,
                    mem_limit INTEGER,
                    disk_space INTEGER,
                    serialized_instance BLOB,
                    service_id TEXT,
                    virtualizer TEXT DEFAULT NULL,
                    killed_at DATETIME DEFAULT NULL,
                    death_reason TEXT DEFAULT NULL
                )
                """
            )
            cur.execute("CREATE TABLE clients (id TEXT PRIMARY KEY)")
            cur.execute(
                """
                CREATE TABLE delegated_instances (
                    token_delegation TEXT PRIMARY KEY,
                    id TEXT,
                    peer_id TEXT,
                    father_id TEXT,
                    serialized_instance BLOB,
                    service_id TEXT,
                    killed_at DATETIME DEFAULT NULL,
                    death_reason TEXT DEFAULT NULL
                )
                """
            )
            cur.execute("INSERT INTO clients (id) VALUES (?)", ("client-1",))
            cur.execute(
                """
                INSERT INTO local_instances
                (id, name, ip, father_id, balance_mu, mem_limit, disk_space,
                 serialized_instance, service_id, virtualizer)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "vm-ch",
                    "steady-falcon",
                    "192.168.200.10",
                    "client-1",
                    "1000",
                    128 * 1024 * 1024,
                    512 * 1024 * 1024,
                    _serialized_instance(),
                    "svc-ch",
                    "ch",
                ),
            )
            cur.execute(
                """
                INSERT INTO local_instances
                (id, name, ip, father_id, balance_mu, mem_limit, disk_space,
                 serialized_instance, service_id, virtualizer)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "vm-qemu",
                    "amber-kite",
                    "192.168.200.11",
                    "client-1",
                    "950",
                    96 * 1024 * 1024,
                    512 * 1024 * 1024,
                    _serialized_instance(),
                    "svc-qemu",
                    "qemu",
                ),
            )
            cur.execute(
                """
                INSERT INTO local_instances
                (id, name, ip, father_id, balance_mu, mem_limit, disk_space,
                 serialized_instance, service_id, virtualizer)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "vm-docker",
                    "brisk-orbit",
                    "172.17.0.2",
                    "client-1",
                    "900",
                    64 * 1024 * 1024,
                    256 * 1024 * 1024,
                    _serialized_instance(),
                    "svc-docker",
                    "docker",
                ),
            )
            conn.commit()
        finally:
            conn.close()

    def test_instances_plain_shows_virtualizer(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = os.path.join(tmpdir, "instances.sqlite")
            self._build_db(db_path)
            with patch.object(instances_cmd, "DATABASE_FILE", db_path), patch.object(
                instances_cmd, "METADATA", tmpdir
            ), patch.object(
                instances_cmd,
                "_prune_stale_instances",
                return_value=None,
            ), patch.object(
                instances_cmd,
                "get_vm_runtime_snapshot",
                return_value={
                    "pid": 1234,
                    "uptime_s": 42,
                    "mem_rss_bytes": 8 * 1024 * 1024,
                    "cgroup_memory_max_raw": str(128 * 1024 * 1024),
                    "cgroup_memory_max_bytes": 128 * 1024 * 1024,
                    "cgroup_memory_current_bytes": 12 * 1024 * 1024,
                },
            ):
                out = io.StringIO()
                with redirect_stdout(out):
                    instances_cmd.list_instances(groupable=False)

        rendered = out.getvalue()
        self.assertIn("Name: steady-falcon", rendered)
        self.assertIn("Virtualizer: ch", rendered)
        self.assertIn("Virtualizer: docker", rendered)
        self.assertNotIn("VM PID:", rendered)
        # The addresses come from the stored ServiceInstance.
        self.assertEqual(rendered.count("127.0.0.1:5000  (#5000)"), 3)

    def test_instances_show_the_suspension_and_the_revives(self):
        # A crash loop has to be visible (F6 of the review of #595).
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = os.path.join(tmpdir, "instances.sqlite")
            self._build_db(db_path)
            conn = sqlite3.connect(db_path)
            for column in ("suspended_at DATETIME", "suspended_reason TEXT",
                           "revive_count INTEGER NOT NULL DEFAULT 0", "last_revive_reason TEXT",
                           "last_revived_at DATETIME"):
                conn.execute(f"ALTER TABLE local_instances ADD COLUMN {column}")
            conn.execute("ALTER TABLE delegated_instances ADD COLUMN balance_mu TEXT")
            conn.execute(
                "UPDATE local_instances SET suspended_at = '2026-10-30 10:00:00', "
                "suspended_reason = 'process_lost', revive_count = 3, "
                "last_revive_reason = 'guest_panic', last_revived_at = '2026-10-30 09:59:00' "
                "WHERE id = 'vm-ch'")
            conn.commit()
            conn.close()
            with patch.object(instances_cmd, "DATABASE_FILE", db_path), patch.object(
                instances_cmd, "METADATA", tmpdir
            ), patch.object(instances_cmd, "_prune_stale_instances", return_value=None), \
                    patch.object(instances_cmd, "get_vm_runtime_snapshot", return_value={}):
                out = io.StringIO()
                with redirect_stdout(out):
                    instances_cmd.list_instances(groupable=False)
                as_json = io.StringIO()
                with redirect_stdout(as_json):
                    instances_cmd.list_instances(as_json=True)

        rendered = out.getvalue()
        self.assertIn("State: suspended (process_lost)", rendered)
        self.assertIn("Revives: 3 (last: guest_panic, 2026-10-30 09:59:00 UTC)", rendered)
        self.assertIn("Revives: 0", rendered)
        document = json.loads(as_json.getvalue())
        self.assertNotIn("error", document)
        row = next(r for r in document["instances"] if r["id"] == "vm-ch")
        self.assertEqual((row["revive_count"], row["last_revive_reason"], row["suspended_reason"]),
                         (3, "guest_panic", "process_lost"))
        self.assertEqual(row["uris"], [{"ip": "127.0.0.1", "port": 5000, "internal_port": 5000}])

    def test_instances_groupable_shows_runtime_for_every_microvm_backend(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = os.path.join(tmpdir, "instances.sqlite")
            self._build_db(db_path)

            def _snapshot(vmachine_id):
                if vmachine_id in ("vm-ch", "vm-qemu"):
                    return {
                        "pid": 1234,
                        "uptime_s": 65,
                        "mem_rss_bytes": 9 * 1024 * 1024,
                        "cgroup_memory_max_raw": str(50 * 1000 * 1000),
                        "cgroup_memory_max_bytes": 50 * 1000 * 1000,
                        "cgroup_memory_current_bytes": 11 * 1024 * 1024,
                    }
                return {
                    "pid": None,
                    "uptime_s": None,
                    "mem_rss_bytes": None,
                    "cgroup_memory_max_raw": None,
                    "cgroup_memory_max_bytes": None,
                    "cgroup_memory_current_bytes": None,
                }

            with patch.object(instances_cmd, "DATABASE_FILE", db_path), patch.object(
                instances_cmd, "METADATA", tmpdir
            ), patch.object(
                instances_cmd,
                "_prune_stale_instances",
                return_value=None,
            ), patch.object(
                instances_cmd,
                "get_vm_runtime_snapshot",
                side_effect=_snapshot,
            ):
                out = io.StringIO()
                with redirect_stdout(out):
                    instances_cmd.list_instances(groupable=True)

        rendered = out.getvalue()
        self.assertIn("Virtualizer: ch", rendered)
        self.assertIn("VM PID: 1234", rendered)
        self.assertIn("VM Uptime: 1m 5s", rendered)
        self.assertIn("VM Memory (RSS): 9.00 MB", rendered)
        self.assertIn("VM Memory limit (cgroup): 47.68 MB", rendered)
        self.assertIn("VM Memory current (cgroup): 11.00 MB", rendered)
        # A QEMU guest has a hypervisor process and a cgroup on this host too, so
        # its runtime figures are as readable as CH's. They used to be hidden by a
        # `virtualizer == "ch"` string test.
        self.assertIn("Virtualizer: qemu", rendered)
        self.assertEqual(rendered.count("VM PID: 1234"), 2)
        # A backend with nothing running locally has no such figures to show.
        self.assertIn("Virtualizer: docker", rendered)
        self.assertNotIn("VM PID: N/A", rendered)

    def test_list_instances_prunes_stale_instances_before_rendering(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = os.path.join(tmpdir, "instances.sqlite")
            self._build_db(db_path)

            with patch.object(instances_cmd, "DATABASE_FILE", db_path), patch.object(
                instances_cmd, "can_admin_network", return_value=True
            ), patch.object(
                instances_cmd,
                "_instance_is_stale",
                side_effect=lambda instance_id: instance_id in ("vm-ch", "vm-qemu"),
            ), patch(
                "src.manager.manager.stop_instance",
                side_effect=Exception("cleanup failed"),
            ), patch(
                "src.virtualizers.interface.kill",
                return_value=True,
            ):
                out = io.StringIO()
                with redirect_stdout(out):
                    instances_cmd.list_instances(groupable=False)

        rendered = out.getvalue()
        # Both are pruned. The sweep used to filter the candidate list down to
        # rows whose `virtualizer` column read "ch", so a dead QEMU instance was
        # listed as running for good.
        self.assertNotIn("ID: vm-ch", rendered)
        self.assertNotIn("ID: vm-qemu", rendered)
        self.assertIn("ID: vm-docker", rendered)

    def test_listing_without_network_admin_leaves_stale_instances_to_the_daemon(self):
        # Stopping a guest deletes its tap and firewall rules. A caller that
        # cannot do that used to purge the row anyway and leak the rest.
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = os.path.join(tmpdir, "instances.sqlite")
            self._build_db(db_path)

            with patch.object(instances_cmd, "DATABASE_FILE", db_path), patch.object(
                instances_cmd, "can_admin_network", return_value=False
            ), patch.object(
                instances_cmd, "_instance_is_stale", return_value=True
            ), patch(
                "src.manager.manager.stop_instance"
            ) as stop_instance, patch(
                "src.virtualizers.interface.kill"
            ) as vm_kill:
                with redirect_stdout(io.StringIO()):
                    instances_cmd.list_instances(groupable=False)

        stop_instance.assert_not_called()
        vm_kill.assert_not_called()

    def _stale_with_socket_stat(self, stat_error):
        state = {"pid": 4242, "control_socket": "/run/nodo/ch/ch-vm.sock"}
        with patch(
            "src.virtualizers.microvm.runtime_state.load_runtime_state",
            return_value=state,
        ), patch(
            "src.virtualizers.microvm.runtime_state.recorded_process_name",
            return_value="nodo-ch-vm",
        ), patch(
            "src.virtualizers.microvm.process.pid_alive",
            return_value=True,
        ), patch.object(instances_cmd.os, "stat", side_effect=stat_error):
            return instances_cmd._instance_is_stale("vm-ch")

    def test_live_guest_with_unreadable_control_socket_is_not_stale(self):
        # `/run/nodo/ch` is root-only: run without sudo, `os.path.exists` read
        # every live guest's socket as missing and `nodo instances` pruned them.
        self.assertFalse(self._stale_with_socket_stat(PermissionError()))

    def test_guest_with_missing_control_socket_is_stale(self):
        self.assertTrue(self._stale_with_socket_stat(FileNotFoundError()))


if __name__ == "__main__":
    unittest.main()
