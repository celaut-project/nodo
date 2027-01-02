"""Setting CPU or RAM to 0 hibernates an instance, and giving both back wakes it (issue #498).

A hibernated instance is a suspended one with the reason `hibernated`: its VM is stopped,
its disk and row are kept, nothing but a resize brings it back, and it pays for its disk.
"""

import sqlite3
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

IMPORT_ERROR = None
try:
    from tests.config_bootstrap import load_example_config
    load_example_config()
    from src.gateway.client_gate import Caller
    from protos import celaut_pb2
    from src.utils import quantities
    from tests.bibliography_helper import with_bibliography
    from protos import registry_pb2
    from src.database.migrate import create_tables
    from src.database.sql_connection import SQLConnection
    from src.gateway import gateway
    from src.manager import hibernation, maintain
    from src.utils import dead_instances
    from src.utils.shared_filesystems import ShareRef
    from src.virtualizers.microvm.errors import ShareStateUnreadable
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc
    SQLConnection = None  # type: ignore[assignment]


def _sysreq(**fields):
    return registry_pb2.Sysresources(**fields)


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class HibernationTestCase(unittest.TestCase):
    def setUp(self):
        self.sc = SQLConnection()
        self._original_connection = SQLConnection._connection
        connection = sqlite3.connect(":memory:", check_same_thread=False)
        connection.row_factory = sqlite3.Row
        create_tables(connection.cursor())
        connection.commit()
        SQLConnection._connection = connection
        self.sc.add_local_instance(
            father_id="father", container_ip="192.168.200.7", container_id="a",
            name="web", balance_mu=100, serialized_instance=b"", service_id="svc",
            virtualizer="ch", mem_limit=1000, disk_space=500, cpu_period=100, cpu_quota=50,
            envs="{}",
        )

    def tearDown(self):
        SQLConnection._connection.close()
        SQLConnection._connection = self._original_connection


class PlanTests(HibernationTestCase):
    # The contract: only the field hibernated changes the state. A value of a
    # resource never hibernates or wakes the instance.
    def test_hibernated_true_on_a_running_instance_hibernates_it(self):
        self.assertEqual(hibernation.plan("a", _sysreq(), True), hibernation.HIBERNATE)
        self.assertEqual(
            hibernation.plan("a", _sysreq(mem_limit=10, cpu_quota=50), True), hibernation.HIBERNATE)

    def test_zero_cpu_or_zero_ram_does_not_hibernate_it(self):
        self.assertEqual(hibernation.plan("a", _sysreq(mem_limit=0)), hibernation.RESIZE)
        self.assertEqual(hibernation.plan("a", _sysreq(cpu_quota=0)), hibernation.RESIZE)

    def test_a_field_that_is_not_set_keeps_the_value_of_the_row(self):
        self.assertEqual(hibernation.plan("a", _sysreq(mem_limit=2000)), hibernation.RESIZE)
        self.assertEqual(hibernation.plan("a", _sysreq()), hibernation.RESIZE)
        self.assertEqual(hibernation.plan("a", _sysreq(), False), hibernation.RESIZE)

    def test_hibernated_false_on_a_hibernated_instance_wakes_it(self):
        self.sc.hibernate_local_instance("a")
        request = _sysreq(mem_limit=1000, cpu_period=100, cpu_quota=50)
        self.assertEqual(hibernation.plan("a", request, False), hibernation.WAKE)

    def test_values_without_hibernated_false_do_not_wake_it(self):
        self.sc.hibernate_local_instance("a")
        self.assertEqual(
            hibernation.plan("a", _sysreq(mem_limit=1000, cpu_period=100, cpu_quota=50)),
            hibernation.STAY)
        self.assertEqual(hibernation.plan("a", _sysreq(), True), hibernation.STAY)


class RowTests(HibernationTestCase):
    def test_hibernating_keeps_the_row_and_the_disk_and_zeroes_cpu_and_ram(self):
        self.assertTrue(self.sc.hibernate_local_instance("a"))
        row = self.sc.get_sys_req(id="a")
        self.assertEqual(
            (row["mem_limit"], row["cpu_period"], row["cpu_quota"], row["disk_space"]),
            (0, 0, 0, 500))
        self.assertTrue(self.sc.internal_instance_exists("a"))
        self.assertTrue(self.sc.is_local_instance_hibernated("a"))
        self.assertEqual(self.sc.get_running_internal_containers_ids(), [])

    def test_hibernating_twice_changes_nothing(self):
        self.assertTrue(self.sc.hibernate_local_instance("a"))
        self.assertFalse(self.sc.hibernate_local_instance("a"))

    def test_one_suspended_for_lack_of_mu_becomes_hibernated_so_a_top_up_does_not_start_it(self):
        self.sc.suspend_local_instance("a", dead_instances.OUT_OF_BALANCE)
        self.assertTrue(self.sc.hibernate_local_instance("a"))
        self.assertTrue(self.sc.is_local_instance_hibernated("a"))

    def test_a_plain_suspension_is_not_a_hibernation(self):
        self.sc.suspend_local_instance("a")
        self.assertFalse(self.sc.is_local_instance_hibernated("a"))

    def test_a_hibernated_instance_holds_only_its_disk_on_the_host(self):
        self.sc.hibernate_local_instance("a")
        (held,) = self.sc.get_committed_resources()
        self.assertEqual((held["mem_limit"], held["cpu_quota"], held["disk_space"]), (0, 0, 500))


class HibernateTests(HibernationTestCase):
    def test_it_stops_the_vm_and_keeps_the_disk(self):
        with mock.patch.object(hibernation, "revivable", return_value=True), \
                mock.patch.object(hibernation, "kill") as kill:
            self.assertTrue(hibernation.hibernate_instance("a"))
        kill.assert_called_once_with(vmachine_id="a", archive=False, keep_disk=True)
        self.assertTrue(self.sc.is_local_instance_hibernated("a"))

    def test_a_vm_that_does_not_stop_leaves_the_row_as_it_was(self):
        with mock.patch.object(hibernation, "revivable", return_value=True), \
                mock.patch.object(hibernation, "kill", side_effect=RuntimeError("stuck")):
            with self.assertRaises(RuntimeError):
                hibernation.hibernate_instance("a")
        self.assertFalse(self.sc.is_local_instance_suspended("a"))
        self.assertEqual(self.sc.get_sys_req(id="a")["mem_limit"], 1000)

    def test_one_already_hibernated_is_left_alone(self):
        self.sc.hibernate_local_instance("a")
        with mock.patch.object(hibernation, "kill") as kill:
            self.assertTrue(hibernation.hibernate_instance("a"))
        kill.assert_not_called()

    def test_an_instance_that_cannot_be_started_again_is_refused(self):
        with mock.patch.object(hibernation, "revivable", return_value=False):
            with self.assertRaises(hibernation.HibernationRefused):
                hibernation.check_can_hibernate("a")

    def test_an_instance_with_a_shared_filesystem_can_hibernate(self):
        # Issue #690: its share stays while it sleeps.
        with mock.patch.object(hibernation, "revivable", return_value=True):
            hibernation.check_can_hibernate("a")

    def test_an_instance_that_is_gone_is_not_hibernated(self):
        self.assertFalse(hibernation.hibernate_instance("missing"))


class WakeTests(HibernationTestCase):
    REQUEST = dict(mem_limit=1000, cpu_period=100, cpu_quota=50)

    def setUp(self):
        super().setUp()
        self.sc.hibernate_local_instance("a")

    def _wake(self, revive, **patches):
        with mock.patch.object(hibernation, "_revive_locked", side_effect=revive) as revive_mock, \
                mock.patch("src.manager.modify_resources.could_ve_this_extra_memory",
                           return_value=patches.get("fits", True)):
            woke = hibernation.wake_instance("a", _sysreq(**self.REQUEST))
        return woke, revive_mock

    def test_it_starts_the_guest_on_its_own_disk_with_the_resources_asked(self):
        woke, revive = self._wake(lambda token: self.sc.resume_local_instance(token))
        self.assertTrue(woke)
        revive.assert_called_once_with("a")
        self.assertFalse(self.sc.is_local_instance_suspended("a"))
        row = self.sc.get_sys_req(id="a")
        self.assertEqual((row["mem_limit"], row["cpu_quota"]), (1000, 50))

    def test_a_wake_that_does_not_fit_the_pool_leaves_it_hibernated(self):
        woke, revive = self._wake(lambda token: True, fits=False)
        self.assertFalse(woke)
        revive.assert_not_called()
        self.assertTrue(self.sc.is_local_instance_hibernated("a"))
        self.assertEqual(self.sc.get_sys_req(id="a")["mem_limit"], 0)

    def test_a_guest_that_does_not_start_leaves_it_hibernated_with_its_row_zeroed(self):
        def fail(token):
            raise RuntimeError("no room")
        woke, _ = self._wake(fail)
        self.assertFalse(woke)
        self.assertTrue(self.sc.is_local_instance_hibernated("a"))
        row = self.sc.get_sys_req(id="a")
        self.assertEqual((row["mem_limit"], row["cpu_period"], row["cpu_quota"]), (0, 0, 0))

    def test_a_running_instance_is_not_woken(self):
        self.sc.resume_local_instance("a")
        self.assertFalse(hibernation.wake_instance("a", _sysreq(**self.REQUEST)))

    def test_a_guest_whose_share_ended_is_refused_and_stays_hibernated(self):
        # Issue #690, promise share-lifetime: the node does not make the share again.
        with mock.patch("src.virtualizers.microvm.shares.ended_shares", return_value=["s"]), \
                mock.patch.object(hibernation, "_revive_locked") as revive:
            with self.assertRaises(hibernation.HibernationRefused) as raised:
                hibernation.wake_instance("a", _sysreq(**self.REQUEST))
        self.assertIn("share", str(raised.exception))
        revive.assert_not_called()
        self.assertTrue(self.sc.is_local_instance_hibernated("a"))
        self.assertEqual(self.sc.get_sys_req(id="a")["mem_limit"], 0)


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class WakeWithAnUnreadableShareTests(HibernationTestCase):
    """A share that cannot be read did not end (#966): the wake fails, and no more."""

    def setUp(self):
        super().setUp()
        from src.virtualizers.microvm import paths, shares, virtiofs

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name) / "shared_fs"
        ref = ShareRef(share_id="a" * 64, name="data", env="", discriminator="",
                       path="/data", readonly=False)
        mount = virtiofs.mount_for(ref, str(base), exported=False)
        self.state = virtiofs.share_state_path(str(base), ref.share_id)
        self.state.parent.mkdir(parents=True)
        self.state.write_text("{")
        self.failures = []

        def revive(token):
            try:
                shares.restore_shares(shares=[mount._asdict()], vmachine_id=token,
                                      log_prefix="")
            except Exception as e:
                self.failures.append(e)
                raise

        for target, name, effect in (
            (hibernation, "_revive_locked", {"side_effect": revive}),
            (shares, "shared_fs_base_dir", {"return_value": base}),
            (shares.launch_spec, "spec_shares", {"return_value": [mount._asdict()]}),
            (paths, "runtime_vm_dir", {"return_value": Path(tmp.name)}),
            (paths, "control_socket_dir", {"return_value": Path(tmp.name) / "socks"}),
        ):
            patch = mock.patch.object(target, name, **effect)
            patch.start()
            self.addCleanup(patch.stop)
        fits = mock.patch("src.manager.modify_resources.could_ve_this_extra_memory",
                          return_value=True)
        fits.start()
        self.addCleanup(fits.stop)

    def _assert_tried_and_still_hibernated(self):
        self.assertEqual([type(e) for e in self.failures], [ShareStateUnreadable])
        self.assertTrue(self.sc.is_local_instance_hibernated("a"))
        self.assertEqual(self.sc.get_sys_req(id="a")["mem_limit"], 0)
        self.assertEqual(self.state.read_text(), "{")

    def test_a_wake_by_resources_is_not_refused_as_ended(self):
        self.sc.hibernate_local_instance("a")
        self.assertFalse(hibernation.wake_instance("a", _sysreq(**WakeTests.REQUEST)))
        self._assert_tried_and_still_hibernated()

    def test_a_wake_by_a_request(self):
        self.sc.hibernate_local_instance("a")
        self.assertFalse(hibernation.wake_saved_instance("a"))
        self._assert_tried_and_still_hibernated()

    def test_a_wake_by_the_activity_window(self):
        self.sc.hibernate_local_instance("a", reason=dead_instances.HIBERNATED_BY_WINDOW)
        self.assertEqual(hibernation.wake_window_instances(), 0)
        self._assert_tried_and_still_hibernated()


class RunningTickPriceTests(HibernationTestCase):
    def test_the_price_of_the_next_tick_of_a_running_instance_is_not_kept_state(self):
        with mock.patch.object(maintain, "compute_maintenance_cost", return_value=7) as price:
            maintain.tick_price_mu("a")
        self.assertIs(price.call_args.kwargs.get("kept_state", False), False)


class TickTests(HibernationTestCase):
    def setUp(self):
        super().setUp()
        self.sc.hibernate_local_instance("a")
        maintain._local_charged_at.clear()
        self.addCleanup(maintain._local_charged_at.clear)

    def test_a_top_up_does_not_revive_a_hibernated_instance(self):
        rows = self.sc.get_suspended_local_instances()
        self.assertEqual(rows[0]["suspended_reason"], dead_instances.HIBERNATED)
        with mock.patch.object(maintain.sc, "get_suspended_local_instances", return_value=rows), \
                mock.patch.object(maintain, "_can_pay_a_tick", return_value=True), \
                mock.patch.object(maintain, "system_scarcity", return_value={}), \
                mock.patch.object(maintain, "revive_instance") as revive:
            self.assertEqual(maintain.revive_suspended_instances(now=1000.0), 0)
        revive.assert_not_called()

    def test_the_grace_period_does_not_delete_a_hibernated_instance(self):
        # No balance and a grace long gone: anything but a hibernated instance would go.
        rows = [dict(self.sc.get_suspended_local_instances()[0],
                     suspended_for_s=10 ** 9, balance_mu=0)]
        with mock.patch.object(maintain.sc, "get_suspended_local_instances", return_value=rows), \
                mock.patch.object(maintain, "stop_instance") as stop:
            self.assertEqual(maintain.reap_expired_suspensions(), 0)
        stop.assert_not_called()

    def test_it_is_charged_for_its_disk_and_nothing_else(self):
        rows = self.sc.get_kept_state_local_instances()
        seen = {}

        def price(system_resources, **kwargs):
            seen["resources"] = system_resources
            return 7

        with mock.patch.object(maintain, "compute_maintenance_cost", side_effect=price), \
                mock.patch.object(maintain, "spend_mu", return_value=True) as spend:
            charged = maintain._charge_hibernated(rows, scarcity={})
        self.assertEqual(charged, 7)
        resources = seen["resources"]
        self.assertEqual((resources.mem_limit, resources.cpu_quota, resources.disk_space), (0, 0, 500))
        self.assertEqual(spend.call_args.kwargs["amount_mu"], 7)

    def test_its_disk_is_priced_at_the_rate_kept_state(self):
        rows = self.sc.get_kept_state_local_instances()
        with mock.patch.object(maintain, "compute_maintenance_cost", return_value=7) as price, \
                mock.patch.object(maintain, "spend_mu", return_value=True):
            maintain._charge_hibernated(rows, scarcity={})
        self.assertIs(price.call_args.kwargs["kept_state"], True)

    def test_the_price_of_the_next_tick_is_the_one_that_is_charged(self):
        # `tick_price_mu` says what a hibernated instance must hold to pay its next tick
        # (`_can_pay_a_tick`, the `stop` row). It must use the rate kept-state, as the charge does.
        with mock.patch.object(maintain, "compute_maintenance_cost", return_value=7) as price:
            maintain.tick_price_mu("a")
        self.assertIs(price.call_args.kwargs["kept_state"], True)

    def _charge(self, pays: bool, grace: int = 7 * 24 * 3600):
        rows = self.sc.get_kept_state_local_instances()
        with mock.patch.object(maintain, "compute_maintenance_cost", return_value=7), \
                mock.patch.object(maintain, "spend_mu", return_value=pays), \
                mock.patch.object(maintain.dead_instances, "suspended_grace_seconds", return_value=grace), \
                mock.patch.object(maintain, "stop_instance") as stop:
            maintain._charge_hibernated(rows, scarcity={})
        return stop

    def test_one_that_cannot_pay_keeps_its_disk_and_its_grace_period_starts(self):
        stop = self._charge(pays=False)
        stop.assert_not_called()
        self.assertTrue(self.sc.is_local_instance_hibernated("a"))
        (row,) = self.sc.get_kept_state_local_instances()
        self.assertEqual(row["suspended_reason"], dead_instances.HIBERNATED_OUT_OF_BALANCE)

    def test_with_no_grace_it_is_stopped_with_its_disk(self):
        stop = self._charge(pays=False, grace=0)
        stop.assert_called_once_with(token="a", reason=dead_instances.OUT_OF_BALANCE)

    def test_a_top_up_that_lets_it_pay_ends_the_grace(self):
        self._charge(pays=False)
        self._charge(pays=True)
        (row,) = self.sc.get_kept_state_local_instances()
        self.assertEqual(row["suspended_reason"], dead_instances.HIBERNATED)

    def test_the_grace_clock_starts_when_it_cannot_pay_not_when_it_hibernated(self):
        self.sc._execute("UPDATE local_instances SET suspended_at = '2000-01-01 00:00:00' WHERE id = 'a'")
        self._charge(pays=False)
        (row,) = self.sc.get_suspended_local_instances()
        self.assertLess(row["suspended_for_s"], 60)

    def test_when_the_grace_ends_unpaid_it_is_deleted_with_its_disk(self):
        self._charge(pays=False)
        rows = [dict(self.sc.get_suspended_local_instances()[0], suspended_for_s=10 ** 9, balance_mu=0)]
        with mock.patch.object(maintain.sc, "get_suspended_local_instances", return_value=rows), \
                mock.patch.object(maintain, "stop_instance", return_value=0) as stop:
            self.assertEqual(maintain.reap_expired_suspensions(), 1)
        stop.assert_called_once_with(token="a", reason=dead_instances.OUT_OF_BALANCE)

    def test_a_top_up_does_not_revive_one_that_was_out_of_balance_either(self):
        self._charge(pays=False)
        rows = self.sc.get_suspended_local_instances()
        with mock.patch.object(maintain.sc, "get_suspended_local_instances", return_value=rows), \
                mock.patch.object(maintain, "_can_pay_a_tick", return_value=True), \
                mock.patch.object(maintain, "system_scarcity", return_value={}), \
                mock.patch.object(maintain, "revive_instance") as revive:
            self.assertEqual(maintain.revive_suspended_instances(now=1000.0), 0)
        revive.assert_not_called()

    def test_one_that_is_out_of_balance_does_not_wake_until_it_pays(self):
        """#1001: a request with hibernated = false woke it with no payment."""
        self._charge(pays=False)
        request = _sysreq(mem_limit=1000, cpu_period=100, cpu_quota=50)
        with mock.patch.object(hibernation, "_revive_locked", return_value=True) as revive, \
                mock.patch("src.virtualizers.microvm.network.firewalld_refusal", return_value=None), \
                mock.patch("src.manager.modify_resources.could_ve_this_extra_memory",
                           return_value=True):
            with self.assertRaisesRegex(hibernation.HibernationRefused, "no balance"):
                hibernation.wake_instance("a", request)
            revive.assert_not_called()
            self.assertEqual(self.sc.get_sys_req(id="a")["mem_limit"], 0)
            self.assertTrue(self.sc.is_local_instance_hibernated("a"))
            self._charge(pays=True)
            self.assertTrue(hibernation.wake_instance("a", request))



class ResourcesOfAHibernatedInstanceTests(HibernationTestCase):
    """#1001: the resources of a request for a hibernated instance are the ones that it gets
    when it wakes."""

    def setUp(self):
        super().setUp()
        self.sc.hibernate_local_instance("a")
        self.refunded = []
        container = celaut_pb2.Service.Container()
        quantities.set_container(container.resources, at_most=_sysreq(
            mem_limit=4000, disk_space=500, cpu_period=100_000, cpu_quota=200_000))
        self.outline = SimpleNamespace(container=container, bibliography=[])
        for patcher in (
                mock.patch.object(hibernation, "read_service_outline",
                                  side_effect=lambda service_hash: self.outline),
                mock.patch.object(hibernation, "_revive_locked",
                                  side_effect=self.sc.resume_local_instance),
                mock.patch("src.virtualizers.microvm.shares.ended_shares", return_value=[]),
                mock.patch("src.virtualizers.microvm.network.firewalld_refusal", return_value=None),
                mock.patch("src.utils.host_limits.ceiling_shortfalls", return_value=[]),
                mock.patch("src.manager.modify_resources.could_ve_this_extra_memory",
                           return_value=True)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def _ask(self, hibernated=None, resources=None, **fields):
        request = celaut_pb2.ModifyServiceSystemResourcesInput(
            service_token="a",
            resources=resources or quantities.resource_quantities(_sysreq(**fields)))
        if hibernated is not None:
            request.hibernated = hibernated

        def charge(**kwargs):
            kwargs["refund_function_container"].append(lambda: self.refunded.append(True))
            return True

        context = mock.Mock(peer=lambda: "ipv4:10.0.0.9:5555")
        with mock.patch.object(gateway, "parse_with_client",
                               return_value=(with_bibliography(request), Caller("", ""))), \
                mock.patch.object(gateway, "spend_mu", side_effect=charge):
            return list(gateway.Gateway.ModifyServiceSystemResources(
                mock.Mock(), iter(()), context))

    def _held(self):
        row = self.sc.get_sys_req(id="a")
        return row["mem_limit"], row["cpu_period"], row["cpu_quota"]

    NEW = dict(mem_limit=3000, cpu_period=100_000, cpu_quota=150_000)

    def test_a_change_with_no_wake_is_what_a_wake_by_a_request_gives(self):
        self._ask(**self.NEW)
        self.assertTrue(self.sc.is_local_instance_hibernated("a"))
        self.assertEqual(self._held(), (0, 0, 0))
        self.assertTrue(hibernation.wake_saved_instance("a"))
        self.assertEqual(self._held(), (3000, 100_000, 150_000))
        self.assertEqual(self.refunded, [])

    def test_a_change_with_hibernated_true_is_kept_too(self):
        self._ask(hibernated=True, **self.NEW)
        self.assertTrue(hibernation.wake_saved_instance("a"))
        self.assertEqual(self._held(), (3000, 100_000, 150_000))

    def test_a_change_of_an_instance_that_the_window_hibernated(self):
        self.sc.resume_local_instance("a")
        self.sc.hibernate_local_instance("a", reason=dead_instances.HIBERNATED_BY_WINDOW)
        self._ask(**self.NEW)
        with mock.patch.object(hibernation, "is_closed", return_value=False):
            self.assertEqual(hibernation.wake_window_instances(), 1)
        self.assertEqual(self._held(), (3000, 100_000, 150_000))

    def test_a_wake_with_an_empty_list_gives_the_changed_values(self):
        self._ask(**self.NEW)
        self._ask(hibernated=False)
        self.assertFalse(self.sc.is_local_instance_hibernated("a"))
        self.assertEqual(self._held(), (3000, 100_000, 150_000))

    def test_a_wake_with_only_the_memory_keeps_the_saved_cpu(self):
        self._ask(hibernated=False, mem_limit=2000)
        self.assertFalse(self.sc.is_local_instance_hibernated("a"))
        self.assertEqual(self._held(), (2000, 100, 50))

    def test_a_change_of_only_the_memory_keeps_the_saved_cpu(self):
        self._ask(mem_limit=2000)
        self.assertEqual(self.sc.get_saved_resources("a"),
                         {"mem_limit": 2000, "cpu_period": 100, "cpu_quota": 50})

    def test_a_value_above_the_at_most_is_refused_and_refunded(self):
        for fields in (dict(mem_limit=4001), dict(cpu_period=100_000, cpu_quota=200_100)):
            with self.subTest(**fields):
                self.refunded.clear()
                with self.assertRaisesRegex(Exception, "at_most"):
                    self._ask(**fields)
                self.assertEqual(self.refunded, [True])
        self.assertEqual(self.sc.get_saved_resources("a"),
                         {"mem_limit": 1000, "cpu_period": 100, "cpu_quota": 50})

    def test_the_at_most_itself_is_accepted(self):
        self._ask(mem_limit=4000, cpu_period=100_000, cpu_quota=200_000)
        self.assertEqual(self.sc.get_saved_resources("a")["mem_limit"], 4000)

    def test_a_service_that_the_node_cannot_read_is_refused_and_refunded(self):
        self.outline = None
        with self.assertRaisesRegex(Exception, "cannot read the service"):
            self._ask(mem_limit=2000)
        self.assertEqual(self.refunded, [True])

    def test_a_value_of_zero_is_refused_and_refunded(self):
        with self.assertRaisesRegex(Exception, "no CPU or no memory"):
            self._ask(resources=[quantities.resource("memory", 0)])
        self.assertEqual(self.refunded, [True])
        self.assertEqual(self.sc.get_saved_resources("a")["mem_limit"], 1000)

    def test_a_row_with_no_saved_values_does_not_wake_with_a_part_of_them(self):
        self.sc._execute("UPDATE local_instances SET saved_mem_limit = NULL, "
                         "saved_cpu_period = NULL, saved_cpu_quota = NULL WHERE id = 'a'")
        with self.assertRaisesRegex(Exception, "cannot wake"):
            self._ask(hibernated=False, mem_limit=2000)
        self.assertEqual(self.refunded, [True])
        self.assertTrue(self.sc.is_local_instance_hibernated("a"))

    def test_with_no_balance_a_change_keeps_the_reason_and_the_wake_waits_for_the_payment(self):
        self.sc.mark_hibernated_unpaid("a")
        self._ask(**self.NEW)
        self.assertTrue(self.sc.is_local_instance_hibernated_unpaid("a"))
        self.assertFalse(hibernation.wake_saved_instance("a"))
        self.assertEqual(self.refunded, [])
        with self.assertRaisesRegex(Exception, "no balance"):
            self._ask(hibernated=False, **self.NEW)
        self.assertEqual(self.refunded, [True])
        self.assertTrue(self.sc.is_local_instance_hibernated_unpaid("a"))
        self.assertEqual(self._held(), (0, 0, 0))
        # A tick charged the disk again.
        self.sc.clear_hibernated_unpaid("a")
        self._ask(hibernated=False)
        self.assertEqual(self._held(), (3000, 100_000, 150_000))


class GatewayTests(HibernationTestCase):
    """`ModifyServiceSystemResources` with a token, and what it does with each plan."""

    def _call(self, request, *, client_id="", peer_ip="10.0.0.9", spend=True):
        payload = (request, client_id)
        context = mock.Mock(peer=lambda: f"ipv4:{peer_ip}:5555")
        with mock.patch.object(gateway, "parse_with_client", return_value=payload), \
                mock.patch.object(gateway, "spend_mu", return_value=spend) as charge, \
                mock.patch.object(gateway, "get_internal_service_id_by_uri", return_value=None):
            replies = list(gateway.Gateway.ModifyServiceSystemResources(mock.Mock(), iter(()), context))
        return replies, charge

    def test_a_token_names_the_instance_whatever_the_address(self):
        request = celaut_pb2.ModifyServiceSystemResourcesInput(service_token="a")
        with mock.patch.object(gateway, "hotplug", return_value=True) as hotplug:
            _, charge = self._call(request)
        hotplug.assert_called_once()
        self.assertEqual(hotplug.call_args.kwargs["vmachine_id"], "a")
        self.assertEqual(charge.call_args.kwargs["id"], "a")

    def test_a_token_of_a_child_of_a_client_needs_that_client(self):
        request = celaut_pb2.ModifyServiceSystemResourcesInput(service_token="a")
        with mock.patch.object(gateway, "require_father", side_effect=gateway.ClientRequired("no")):
            with self.assertRaises(gateway.ClientRequired):
                self._call(request)

    def test_an_unknown_token_is_refused_and_nothing_is_charged(self):
        request = celaut_pb2.ModifyServiceSystemResourcesInput(service_token="nobody")
        with self.assertRaises(Exception) as raised:
            _, charge = self._call(request)
        self.assertIn("no local instance", str(raised.exception))

    def test_hibernating_answers_before_the_vm_is_stopped(self):
        request = celaut_pb2.ModifyServiceSystemResourcesInput(
            service_token="a", hibernated=True)
        order = []
        with mock.patch.object(hibernation, "check_can_hibernate"), \
                mock.patch.object(hibernation, "hibernate_instance",
                                  side_effect=lambda token, reason=None: order.append("stopped")):
            context = mock.Mock(peer=lambda: "ipv4:10.0.0.9:5555")
            with mock.patch.object(gateway, "parse_with_client", return_value=(request, Caller("", ""))), \
                    mock.patch.object(gateway, "spend_mu", return_value=True):
                for reply in gateway.Gateway.ModifyServiceSystemResources(mock.Mock(), iter(()), context):
                    order.append("answered")
        # The answer goes in many chunks: its bibliography holds documents.
        self.assertEqual(order[0], "answered")
        self.assertEqual(order.index("stopped"), len(order) - 1)

    def test_a_refused_hibernation_refunds_the_call_and_stops_nothing(self):
        request = celaut_pb2.ModifyServiceSystemResourcesInput(
            service_token="a", hibernated=True)
        refunded = []

        def charge(**kwargs):
            kwargs["refund_function_container"].append(lambda: refunded.append(True))
            return True

        context = mock.Mock(peer=lambda: "ipv4:10.0.0.9:5555")
        with mock.patch.object(hibernation, "check_can_hibernate",
                               side_effect=hibernation.HibernationRefused("shared filesystem")), \
                mock.patch.object(hibernation, "hibernate_instance") as hibernate, \
                mock.patch.object(gateway, "parse_with_client", return_value=(request, Caller("", ""))), \
                mock.patch.object(gateway, "spend_mu", side_effect=charge):
            with self.assertRaises(Exception):
                list(gateway.Gateway.ModifyServiceSystemResources(mock.Mock(), iter(()), context))
        self.assertEqual(refunded, [True])
        hibernate.assert_not_called()

    def test_a_wake_that_fails_refunds_the_call(self):
        self.sc.hibernate_local_instance("a")
        request = with_bibliography(celaut_pb2.ModifyServiceSystemResourcesInput(
            service_token="a", resources=quantities.resource_quantities(_sysreq(mem_limit=1000, cpu_period=100, cpu_quota=50)), hibernated=False))
        refunded = []

        def charge(**kwargs):
            kwargs["refund_function_container"].append(lambda: refunded.append(True))
            return True

        context = mock.Mock(peer=lambda: "ipv4:10.0.0.9:5555")
        with mock.patch.object(hibernation, "wake_instance", return_value=False), \
                mock.patch.object(gateway, "parse_with_client", return_value=(request, Caller("", ""))), \
                mock.patch.object(gateway, "spend_mu", side_effect=charge):
            with self.assertRaises(Exception):
                list(gateway.Gateway.ModifyServiceSystemResources(mock.Mock(), iter(()), context))
        self.assertEqual(refunded, [True])


if __name__ == "__main__":
    unittest.main()
