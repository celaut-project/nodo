"""A stop whose VM does not stop is kept and tried again; it is not a loss (#949)."""
import sqlite3
import time
import unittest
from unittest import mock

IMPORT_ERROR = None
try:
    from tests.config_bootstrap import load_example_config
    load_example_config()
    from src.commands import instances
    from src.core_services import benchmark, low_demand
    from src.database.migrate import create_tables
    from src.database.sql_connection import SQLConnection
    from src.gateway.iterables import start_service_iterable
    from src.gateway.launcher import failed_start
    from src.manager import hibernation, maintain, manager, stopping
    from src.utils import dead_instances
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class _Instance(unittest.TestCase):
    """One local instance "a" with 100 MU, whose VM stops only when ``self.stops``."""

    def setUp(self):
        original = SQLConnection._connection
        connection = sqlite3.connect(":memory:", check_same_thread=False)
        connection.row_factory = sqlite3.Row
        create_tables(connection.cursor())
        connection.commit()
        SQLConnection._connection = connection
        self.addCleanup(setattr, SQLConnection, "_connection", original)
        self.addCleanup(connection.close)
        self.sc = SQLConnection()
        for instance_id, balance in (("father", 0), ("a", 100)):
            self.sc.add_local_instance(
                father_id="father", container_ip=f"192.168.200.{len(instance_id) + 1}",
                container_id=instance_id, name=instance_id, balance_mu=balance,
                serialized_instance=b"", service_id="svc", virtualizer="ch",
                mem_limit=1000, disk_space=500, cpu_period=100, cpu_quota=50, envs="{}")
        self.stops = False
        for target, name, value in (
                (manager, "kill", lambda **_: self.stops),
                (manager.dead_instances, "write_death_record", mock.MagicMock()),
                (manager, "_death_record", lambda *_: {}),
                (manager, "IOBigData", mock.MagicMock()),
                (manager, "forget_instance_lock", mock.MagicMock())):
            patcher = mock.patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def balance(self, instance_id):
        return int(self.sc.get_instance_balance(instance_id))

    def tick(self):
        stopping.finish_due_stops(now=time.time() + 1)

    def check_ends_later(self, reason, father_gets):
        """The row keeps the stop; the tick ends it with its reason once the VM stops."""
        pending = self.sc.get_local_stopping("a")
        self.assertEqual(pending["reason"], reason)
        self.assertLessEqual(pending["until"], time.time())
        self.assertEqual(self.balance("a"), 100)
        self.tick()
        self.assertTrue(self.sc.internal_instance_exists("a"))
        self.stops = True
        self.tick()
        self.assertFalse(self.sc.internal_instance_exists("a"))
        self.assertEqual(self.balance("father"), father_gets)
        dead, = self.sc.get_dead_local_instances()
        self.assertEqual(dead["death_reason"], reason)


class EveryCaller(_Instance):
    def test_a_failed_start_keeps_no_credit(self):
        self.assertFalse(failed_start._stop("a"))
        self.check_ends_later(dead_instances.LAUNCH_FAILED, 0)

    def test_preemption(self):
        with mock.patch.object(low_demand._state, "running_token", "a"):
            low_demand._stop_running_fallback()
        self.check_ends_later(dead_instances.LOW_DEMAND_PREEMPTED, 100)

    def test_benchmark(self):
        benchmark.stop(mock.Mock(token="a"))
        self.check_ends_later(dead_instances.BENCHMARK_DONE, 100)

    def test_an_abandoned_call(self):
        iterable = start_service_iterable.StartServiceIterable.__new__(
            start_service_iterable.StartServiceIterable)
        iterable.service_hash = "svc"
        iterable.configuration = iterable.client_id = iterable.metadata = None
        iterable.recursion_guard_token = iterable.recursion_guard_hops = None
        iterable._outcome = mock.Mock()
        iterable.context = mock.Mock()
        iterable.context.is_active.return_value = False
        module = start_service_iterable
        with mock.patch.object(module, "read_service_outline", return_value=mock.Mock()), \
                mock.patch.object(module, "CONFIGURATION_REQUIRED", False), \
                mock.patch.object(module, "read_metadata_from_disk", return_value=mock.Mock()), \
                mock.patch.object(module, "get_service_hex_main_hash", return_value="svc"), \
                mock.patch.object(module, "launch_service", return_value=mock.Mock(token="a")), \
                mock.patch.object(module, "get_only_the_ip_from_context", return_value=""), \
                self.assertRaises(Exception) as raised:
            iterable._launch(None)
        self.assertIn("could not confirm", str(raised.exception))
        self.check_ends_later(dead_instances.CALL_ABANDONED, 100)

    def test_a_burn_takes_no_debt_on_until_its_stop_works(self):
        self.assertIsNone(manager.stop_instance("a", dead_instances.BURNALL, credit=False))
        self.check_ends_later(dead_instances.BURNALL, 100)

    def test_the_death_of_the_vm_ends_the_stop_and_is_not_a_loss(self):
        manager.stop_instance("a", dead_instances.FATHER_STOP)
        self.stops = True
        self.assertEqual(manager.handle_internal_failure("a", dead_instances.PROCESS_LOST), 100)
        dead, = self.sc.get_dead_local_instances()
        self.assertEqual(dead["death_reason"], dead_instances.FATHER_STOP)

    def test_another_stop_does_not_give_the_credit_back(self):
        failed_start._stop("a")
        self.stops = True
        manager.stop_instance("a", dead_instances.PROCESS_LOST)
        self.assertEqual(self.balance("father"), 0)

    def test_a_pending_stop_is_not_revived_nor_hibernated(self):
        self.sc.suspend_local_instance("a")
        manager.stop_instance("a", dead_instances.FATHER_STOP)
        self.assertFalse(manager.revive_instance("a"))
        with self.assertRaises(hibernation.HibernationRefused):
            hibernation.check_can_hibernate("a")

    def test_a_suspension_that_fails_does_not_stop_the_instance(self):
        with mock.patch.object(manager, "revivable", return_value=True):
            self.assertIs(manager.handle_internal_failure("a", dead_instances.GUEST_PANIC), False)
        self.assertIsNone(self.sc.get_local_stopping("a"))
        self.assertTrue(self.sc.internal_instance_exists("a"))

    def test_a_hibernation_after_a_notice_is_tried_again(self):
        self.sc.begin_local_stopping("a", time.time(), stopping.HIBERNATE, "hibernated")
        with mock.patch.object(hibernation, "kill", return_value=False), \
                mock.patch.object(hibernation, "revivable", return_value=True):
            self.tick()
        self.assertTrue(self.sc.internal_instance_exists("a"))
        self.assertEqual(self.sc.get_local_stopping("a")["kind"], stopping.HIBERNATE)


class StopServiceAnswer(_Instance):
    def test_a_stop_that_is_pending_is_an_error_and_stays_pending(self):
        """A Refund says that the instance is stopped (#980)."""
        with self.assertRaisesRegex(RuntimeError, "can still run"):
            stopping.request_stop("a")
        self.assertEqual(self.sc.get_local_stopping("a")["reason"], dead_instances.FATHER_STOP)

    def test_a_stop_that_nothing_will_end_is_an_error(self):
        with mock.patch.object(self.sc.__class__, "set_local_stop_pending",
                               side_effect=sqlite3.OperationalError("locked")), \
                self.assertRaisesRegex(RuntimeError, "can still run"):
            stopping.request_stop("a")


class TheListing(_Instance):
    def prune(self, guest_runs):
        cursor = SQLConnection._connection
        with mock.patch.object(instances, "can_admin_network", return_value=True), \
                mock.patch.object(instances.sqlite3, "connect",
                                  return_value=mock.Mock(wraps=cursor, close=lambda: None)), \
                mock.patch.object(instances, "_instance_is_stale",
                                  side_effect=lambda token: token == "a"), \
                mock.patch.object(instances, "_guest_runs", return_value=guest_runs, create=True), \
                mock.patch.object(manager, "revivable", return_value=False):
            instances._prune_stale_instances()

    def test_a_guest_that_still_runs_keeps_its_row(self):
        self.prune(guest_runs=True)
        self.assertTrue(self.sc.internal_instance_exists("a"))

    def test_also_when_the_teardown_raises(self):
        with mock.patch.object(manager, "kill", side_effect=RuntimeError("no")), \
                mock.patch("src.virtualizers.interface.kill", return_value=False):
            self.prune(guest_runs=True)
        self.assertTrue(self.sc.internal_instance_exists("a"))


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class TheReadinessWait(unittest.TestCase):
    def test_the_serial_log_is_read_before_the_daemons(self):
        from src.virtualizers.microvm import network
        from src.virtualizers.microvm.errors import MicroVMError

        def check_host():
            raise MicroVMError("virtiofsd stopped")

        with mock.patch.object(network.serial, "detect_initramfs_fatal", return_value="no init"), \
                self.assertRaisesRegex(MicroVMError, "no init"):
            network.wait_guest_network_ready(
                log_prefix="", vm_ip="192.168.200.7", timeout_s=30, serial_log_path=None,
                check_host=check_host)


if __name__ == "__main__":
    unittest.main()
