"""The disk of an instance, shares included, is at_init.disk_space (#970)."""

import errno
import fcntl
import os
import sqlite3
import tempfile
import unittest
from unittest import mock

IMPORT_ERROR = None
try:
    from tests.config_bootstrap import load_example_config
    load_example_config()
    from protos import registry_pb2
    from src.database.migrate import create_tables
    from src.database.sql_connection import SQLConnection
    from src.manager import maintain
    from src.utils import dead_instances, policies, quantities, shared_filesystems
    from src.utils.shared_filesystems import SharedDir
    from src.virtualizers.microvm import share_mount_helper
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class ShareSizeTests(unittest.TestCase):
    def test_a_share_of_its_own_has_a_size(self):
        with self.assertRaises(ValueError):
            policies.parse_share_value(b"role=shared")
        policies.parse_share_value(b"role=shared\nsize=10")

    def test_a_guest_directory_has_no_size(self):
        with self.assertRaises(ValueError):
            policies.parse_share_value(b"role=guest\nsize=10")

    def test_a_size_is_a_positive_number_with_no_sign_and_no_leading_zero(self):
        for bad in (b"0", b"010", b"+1", b"-1", b"1.5", b""):
            with self.subTest(size=bad), self.assertRaises(ValueError):
                policies.parse_share_value(b"role=shared\nsize=" + bad)

    def test_the_network_share_of_another_size_is_another_share(self):
        ids = {shared_filesystems.network_share_id(b"n", b"t", "d", size=size)
               for size in (10, 20)}
        self.assertEqual(len(ids), 2)


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class ImageAndShareSplitTests(unittest.TestCase):
    def _shares(self, *sizes):
        return [SharedDir(path=f"/s{i}", shared=True, guest=False, access="rw", size=size) for i, size in enumerate(sizes)]

    def test_the_shares_take_their_sizes_from_at_init(self):
        self.assertEqual(shared_filesystems.declared_share_bytes(self._shares(10, 20)), 30)

    def test_shares_that_leave_nothing_for_the_image_are_refused(self):
        shared_filesystems.require_room_for_the_image(self._shares(10), 11)
        with self.assertRaises(ValueError):
            shared_filesystems.require_room_for_the_image(self._shares(10), 10)

    def test_the_disk_of_a_service_with_shares_has_its_own_descriptor(self):
        resources = registry_pb2.Sysresources(disk_space=100)
        plain = [q.SerializeToString() for q in quantities.resource_quantities(resources)]
        shared = [q.SerializeToString() for q in quantities.resource_quantities(resources, True)]
        self.assertNotEqual(plain, shared)


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class FixedDiskChargeTests(unittest.TestCase):
    def setUp(self):
        self.sc = SQLConnection()
        original = SQLConnection._connection
        connection = sqlite3.connect(":memory:", check_same_thread=False)
        connection.row_factory = sqlite3.Row
        create_tables(connection.cursor())
        connection.commit()
        SQLConnection._connection = connection
        self.addCleanup(setattr, SQLConnection, "_connection", original)
        self.addCleanup(connection.close)
        self.addCleanup(maintain._local_charged_at.clear)
        maintain._local_charged_at.clear()
        self.sc.add_local_instance(
            father_id="father", container_ip="192.168.200.7", container_id="a",
            name="web", balance_mu=100, serialized_instance=b"", service_id="svc",
            virtualizer="ch", mem_limit=1000, disk_space=500, cpu_period=100, cpu_quota=50,
            envs="{}",
        )

    def _charged_disk(self):
        seen = []

        def price(system_resources, **kwargs):
            seen.append((system_resources.mem_limit, system_resources.disk_space,
                         kwargs.get("kept_state")))
            return 7

        with mock.patch.object(maintain, "compute_maintenance_cost", side_effect=price), \
                mock.patch.object(maintain, "spend_mu", return_value=True):
            maintain._charge_hibernated(self.sc.get_kept_state_local_instances(), scarcity={})
        return seen

    def test_a_suspended_instance_pays_its_disk_as_a_hibernated_one(self):
        self.sc.suspend_local_instance("a", dead_instances.GUEST_PANIC)
        self.assertEqual(self._charged_disk(), [(0, 500, True)])

    def test_a_suspension_that_is_a_fault_of_the_node_costs_nothing(self):
        self.sc.suspend_local_instance("a", dead_instances.PROCESS_LOST, node_fault=True)
        self.assertEqual(self._charged_disk(), [])

    def test_a_fault_found_later_stops_the_charge_and_a_revive_forgets_it(self):
        self.sc.suspend_local_instance("a", dead_instances.PROCESS_LOST)
        self.sc.mark_suspension_node_fault("a")
        self.assertEqual(self._charged_disk(), [])
        self.sc.resume_local_instance("a")
        self.sc.suspend_local_instance("a", dead_instances.PROCESS_LOST)
        self.assertEqual(self._charged_disk(), [(0, 500, True)])

    def test_a_suspended_one_that_cannot_pay_is_out_of_balance(self):
        self.sc.suspend_local_instance("a", dead_instances.GUEST_PANIC)
        with mock.patch.object(maintain, "compute_maintenance_cost", return_value=7), \
                mock.patch.object(maintain, "spend_mu", return_value=False), \
                mock.patch.object(maintain.dead_instances, "suspended_grace_seconds",
                                  return_value=60):
            maintain._charge_hibernated(self.sc.get_kept_state_local_instances(), scarcity={})
        (row,) = self.sc.get_suspended_local_instances()
        self.assertEqual(row["suspended_reason"], dead_instances.OUT_OF_BALANCE)


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class ShareMountHelperTests(unittest.TestCase):
    def test_the_search_for_a_loop_device_holds_a_lock(self):
        # Two mounts of the node do not compete for one device (#1011). Another program
        # of the host takes no lock, so a device that is busy is tried again.
        control, image, calls = 100, 7, []
        set_fd = iter([OSError(errno.EBUSY, "busy"), 0])

        def ioctl(fd, request, argument=0):
            name = {share_mount_helper._LOOP_CTL_GET_FREE: "get_free",
                    share_mount_helper._LOOP_SET_FD: "set_fd",
                    share_mount_helper._LOOP_SET_STATUS64: "set_status"}[request]
            calls.append(name)
            if name == "set_fd":
                result = next(set_fd)
                if isinstance(result, OSError):
                    raise result
            return 0

        def close(fd):
            if fd == control:
                calls.append("unlock")

        with mock.patch.object(share_mount_helper.os, "open",
                               side_effect=[control, 101, 102]), \
                mock.patch.object(share_mount_helper.os, "close", side_effect=close), \
                mock.patch.object(share_mount_helper.fcntl, "ioctl", side_effect=ioctl), \
                mock.patch.object(share_mount_helper.fcntl, "flock",
                                  side_effect=lambda fd, how: calls.append((fd, how))):
            self.assertEqual(share_mount_helper._attach_loop(image), ("/dev/loop0", 102))
        self.assertEqual(calls, [(control, fcntl.LOCK_EX), "get_free", "set_fd",
                                 "get_free", "set_fd", "set_status", "unlock"])

    def test_only_a_share_id_is_mounted(self):
        for bad in ("..", "a" * 63, "../" + "a" * 61):
            with self.subTest(share=bad), self.assertRaises(SystemExit):
                share_mount_helper.main(["--base", os.getcwd(), "mount", bad])

    def test_a_base_with_a_link_in_it_is_refused(self):
        with self.assertRaises(SystemExit):
            share_mount_helper.main(["--base", "relative/path", "check"])

    def test_the_installed_copy_takes_no_base_when_its_path_has_a_link(self):
        # /usr/local is a symbolic link on some hosts (#1013).
        with tempfile.TemporaryDirectory() as tmp:
            os.mkdir(os.path.join(tmp, "real"))
            os.symlink("real", os.path.join(tmp, "local"))
            installed = os.path.join(tmp, "local", "share-mount")
            with open(installed, "w", encoding="utf-8"):
                pass
            for run_as in (installed, os.path.join(tmp, "real", "share-mount")):
                with self.subTest(run_as=run_as), \
                        mock.patch.object(share_mount_helper, "INSTALLED_PATH", installed), \
                        mock.patch.object(share_mount_helper, "__file__", run_as), \
                        mock.patch.object(share_mount_helper, "_recorded_base",
                                          return_value="/recorded"), \
                        mock.patch.object(share_mount_helper, "_open_path") as opened, \
                        self.assertRaisesRegex(SystemExit, "usage"):
                    share_mount_helper.main(["--base", tmp, "check"])
                opened.assert_not_called()


if __name__ == "__main__":
    unittest.main()
