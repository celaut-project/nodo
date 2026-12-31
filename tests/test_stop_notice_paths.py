"""Each path that stops the VM of an instance gives a notice first (#972).

The ledger, the marks, ``stop_instance``, ``suspend_instance`` and ``hibernate_instance`` are
real, on a SQLite database in memory. Only the virtualizer, the console and the prices are
simulated. The father ``p`` and the instance ``a`` run on this node.
"""
import contextlib
import unittest
from unittest import mock

from tests import test_stop_notice as base

skip = base.skip
if base.IMPORT_ERROR is None:
    from src.commands import burnall
    from src.core_services import benchmark, low_demand
    from src.gateway.launcher import failed_start
    from src.manager import hibernation, maintain, manager, stopping
    from src.utils import dead_instances, notice, terms

TICK_MU = 150  # More than the 100 MU of `a`, less than the 1000 MU of `p`.
FOREVER = 10 ** 12


class _Paths(base.StoppingTestCase):
    def setUp(self):
        super().setUp()
        self.add("p", "client", 1000)
        self.sc._execute("UPDATE local_instances SET father_id = 'p' WHERE id = 'a'")
        self.kills = []
        self.vm_stops = True
        self.suspended_grace = 3600

        def kill(vmachine_id, archive=True, keep_disk=False):
            self.kills.append(vmachine_id)
            return self.vm_stops

        self.penalise = mock.Mock()
        self.vm_maintain = mock.Mock()
        for target, name, value in (
                (manager, "kill", kill), (hibernation, "kill", kill),
                (hibernation, "revivable", lambda token: True),
                (manager, "IOBigData", mock.MagicMock()),
                (manager, "_death_record", lambda *a: {}),
                (manager.dead_instances, "write_death_record", lambda *a: None),
                (maintain, "vm_maintain", self.vm_maintain),
                (maintain, "_penalise_instance_once", self.penalise),
                (maintain, "system_scarcity", mock.MagicMock()),
                (maintain, "compute_maintenance_cost", lambda **_: TICK_MU),
                (maintain, "vm_janitor_cleanup_orphans", mock.Mock()),
                (maintain.price_history, "record", mock.Mock()),
                (maintain.demand_history, "record_tick", mock.Mock()),
                (maintain, "enforce_suspension_caps", mock.Mock()),
                (dead_instances, "suspended_grace_seconds", lambda: self.suspended_grace)):
            patcher = mock.patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        maintain._local_charged_at.clear()

    def add(self, token, father, balance):
        number = len(self.sc.get_all_internal_containers_ids()) + 7
        self.sc.add_local_instance(
            father_id=father, container_ip=f"192.168.200.{number}", container_id=token,
            name=token, balance_mu=balance, serialized_instance=b"", service_id="svc",
            virtualizer="ch", mem_limit=1000, disk_space=500, cpu_period=100, cpu_quota=50,
            envs="{}")

    def row(self, token="a"):
        return dict(self.sc._execute(
            "SELECT * FROM local_instances WHERE id = ?", (token,)).fetchone())

    def mark(self, token="a"):
        return self.sc.get_local_stopping(token)

    def verbs(self):
        return [verb for verb, _ in self.sent]

    def pay(self, amount, token="a"):
        self.sc._execute("UPDATE local_instances SET balance_mu = CAST(? AS TEXT) WHERE id = ?",
                         (int(self.row(token)["balance_mu"]) + amount, token))

    def balance(self, token="a"):
        return int(self.row(token)["balance_mu"])

    def no_setting(self):
        return mock.patch.object(stopping.notice, "has_device", return_value=False)

    def no_wait(self):
        return mock.patch.object(stopping.notice, "stop_grace_seconds", return_value=0)

    def assert_running(self, token="a"):
        row = self.row(token)
        self.assertIsNone(row["killed_at"])
        self.assertIsNone(row["suspended_at"])
        self.assertNotIn(token, self.kills)

    def assert_no_mark(self, token="a"):
        row = self.row(token)
        self.assertEqual([row[c] for c in ("stopping_until", "stopping_kind", "stopping_reason")],
                         [None] * 3)

    def assert_dead(self, reason, token="a"):
        row = self.row(token)
        self.assertIsNotNone(row["killed_at"])
        self.assertEqual(row["death_reason"], reason)
        self.assertEqual(self.kills.count(token), 1)
        rows = self.sc._execute(
            "SELECT kind FROM balance_movements WHERE account_id = ? AND kind = 'stop'",
            (token,)).fetchall()
        self.assertEqual(len(rows), 1)


@skip
class OutOfBalanceWithGrace(_Paths):
    """The instance is suspended, after ``HIBERNATE``."""

    def assert_suspended(self):
        row = self.row()
        self.assertIsNone(row["killed_at"])
        self.assertIsNotNone(row["suspended_at"])
        self.assertEqual(row["suspended_reason"], dead_instances.OUT_OF_BALANCE)
        self.assert_no_mark()

    def test_the_tick_writes_the_line_and_returns(self):
        with mock.patch.object(stopping.time, "sleep") as sleep:
            maintain.maintain_vmachines()
            self.assertEqual(stopping.finish_due_stops(), 0)
        sleep.assert_not_called()
        self.assertEqual(self.verbs(), ["HIBERNATE"])
        self.assert_running()
        self.assertEqual(self.mark()["kind"], stopping.SUSPEND)
        self.assertEqual(self.mark()["reason"], dead_instances.OUT_OF_BALANCE)

    def test_it_is_suspended_at_the_limit_and_the_mark_goes(self):
        maintain.maintain_vmachines()
        until = self.mark()["until"]
        self.assertEqual(stopping.finish_due_stops(now=until - 1), 0)
        self.assert_running()
        self.assertEqual(stopping.finish_due_stops(now=until), 1)
        self.assert_suspended()
        maintain.enforce_suspension_caps.assert_called_once_with("p")
        self.assertEqual(stopping.finish_due_stops(now=FOREVER), 0)
        self.assertEqual(self.kills, ["a"])

    def test_a_second_tick_writes_nothing_and_charges_nothing(self):
        maintain.maintain_vmachines()
        until = self.mark()["until"]
        for _ in range(3):
            maintain.maintain_vmachines()
        self.assertEqual(self.verbs(), ["HIBERNATE"])
        self.assertEqual(self.mark()["until"], until)
        self.assertEqual(self.balance(), 100)
        self.assert_running()

    def test_a_top_up_during_the_notice_does_not_cancel_it_and_starts_it_again(self):
        maintain.maintain_vmachines()
        self.pay(1000)
        stopping.finish_due_stops(now=FOREVER)
        self.assert_suspended()
        with mock.patch.object(maintain, "_can_pay_a_tick", return_value=True), \
                mock.patch.object(maintain, "revive_instance", return_value=True) as revive:
            self.assertEqual(maintain.revive_suspended_instances(), 1)
        revive.assert_called_once_with("a")

    def test_a_vm_that_ends_before_the_limit_is_not_a_loss(self):
        maintain.maintain_vmachines()
        self.vm_maintain.side_effect = lambda vmachine_id, debug_mode, remove_and_penalize: (
            remove_and_penalize(vmachine_id=vmachine_id, reason=dead_instances.GUEST_PANIC)
            if vmachine_id == "a" else None)
        maintain.maintain_vmachines()
        self.assert_suspended()
        self.penalise.assert_not_called()

    def test_a_restart_of_the_node_during_the_notice(self):
        """The mark is in the database: the first pass of the new process ends it."""
        maintain.maintain_vmachines()
        maintain._local_charged_at.clear()
        maintain.maintain_vmachines()
        self.assertEqual(self.verbs(), ["HIBERNATE"])
        self.assertEqual(stopping.finish_due_stops(now=FOREVER), 1)
        self.assert_suspended()

    def test_a_vm_that_does_not_stop_keeps_the_mark_and_the_tick_tries_again(self):
        maintain.maintain_vmachines()
        self.vm_stops = False
        stopping.finish_due_stops(now=FOREVER)
        self.assertEqual(self.mark()["kind"], stopping.SUSPEND)
        self.assertIsNone(self.row()["suspended_at"])
        maintain.maintain_vmachines()
        self.assertEqual(self.verbs(), ["HIBERNATE"])
        self.vm_stops = True
        stopping.finish_due_stops(now=FOREVER)
        self.assert_suspended()

    def test_stop_service_during_the_notice_writes_stop_and_stops(self):
        maintain.maintain_vmachines()
        clock = base._Clock(1000.0)
        with clock.patched():
            self.assertEqual(stopping.request_stop("a"), 100)
        self.assertEqual(clock.now, 1015.0)
        self.assertEqual(self.sent[1:], [("STOP", 1015)])
        self.assert_dead(dead_instances.FATHER_STOP)
        self.assertEqual(self.balance("p"), 1000 - TICK_MU + 100)

    def test_a_hibernation_of_the_father_replaces_it(self):
        """A top-up must not start an instance that its father hibernated."""
        maintain.maintain_vmachines()
        self.assertTrue(stopping.request_hibernation("a"))
        self.assertEqual(self.verbs(), ["HIBERNATE", "HIBERNATE"])
        self.assertEqual(self.mark()["kind"], stopping.HIBERNATE)
        stopping.finish_due_stops(now=FOREVER)
        self.assertEqual(self.row()["suspended_reason"], dead_instances.HIBERNATED)
        self.assert_no_mark()

    def test_a_tick_that_read_the_mark_before_a_stop_leaves_the_stop(self):
        maintain.maintain_vmachines()
        old = self.mark()
        stopping.begin_notice("a", stopping.STOP, dead_instances.FATHER_STOP)
        stopping.finish_stop("a", old)
        self.assert_running()
        self.assertEqual(self.mark()["kind"], stopping.STOP)

    def test_a_stop_that_is_out_is_not_changed(self):
        stopping.begin_notice("a", stopping.STOP, dead_instances.ACTIVITY_WINDOW)
        maintain.maintain_vmachines()
        self.assertEqual(self.verbs(), ["STOP"])
        stopping.finish_due_stops(now=FOREVER)
        self.assert_dead(dead_instances.ACTIVITY_WINDOW)

    def test_with_no_setting_it_is_suspended_at_once(self):
        with self.no_setting():
            maintain.maintain_vmachines()
        self.assertEqual(self.sent, [])
        self.assert_suspended()
        maintain.enforce_suspension_caps.assert_called_once_with("p")

    def test_with_a_wait_of_zero_the_line_comes_and_it_is_suspended_at_once(self):
        with self.no_wait():
            maintain.maintain_vmachines()
        self.assertEqual(self.verbs(), ["HIBERNATE"])
        self.assert_suspended()


@skip
class OutOfBalanceWithNoGrace(_Paths):
    def setUp(self):
        super().setUp()
        self.suspended_grace = 0

    def test_it_stops_at_the_limit(self):
        maintain.maintain_vmachines()
        maintain.maintain_vmachines()
        self.assertEqual(self.verbs(), ["STOP"])
        self.assert_running()
        father = self.balance("p")
        stopping.finish_due_stops(now=FOREVER)
        stopping.finish_due_stops(now=FOREVER)
        self.assert_dead(dead_instances.OUT_OF_BALANCE)
        self.assertEqual(self.balance("p"), father + 100)

    def test_a_top_up_during_the_notice_goes_back_to_the_father(self):
        maintain.maintain_vmachines()
        self.pay(1000)
        father = self.balance("p")
        stopping.finish_due_stops(now=FOREVER)
        self.assert_dead(dead_instances.OUT_OF_BALANCE)
        self.assertEqual(self.balance("p"), father + 1100)

    def test_a_restart_of_the_node_during_the_notice(self):
        maintain.maintain_vmachines()
        maintain._local_charged_at.clear()
        maintain.maintain_vmachines()
        stopping.finish_due_stops(now=FOREVER)
        self.assertEqual(self.verbs(), ["STOP"])
        self.assert_dead(dead_instances.OUT_OF_BALANCE)

    def test_a_vm_that_does_not_stop_is_tried_again(self):
        maintain.maintain_vmachines()
        self.vm_stops = False
        stopping.finish_due_stops(now=FOREVER)
        self.assertIsNone(self.row()["killed_at"])
        self.kills.clear()
        self.vm_stops = True
        maintain.maintain_vmachines()
        stopping.finish_due_stops(now=FOREVER)
        self.assertEqual(self.verbs(), ["STOP"])
        self.assert_dead(dead_instances.OUT_OF_BALANCE)

    def test_with_no_setting_it_stops_at_once(self):
        with self.no_setting():
            maintain.maintain_vmachines()
        self.assertEqual(self.sent, [])
        self.assert_dead(dead_instances.OUT_OF_BALANCE)

    def test_with_a_wait_of_zero_the_line_comes_and_it_stops_at_once(self):
        with self.no_wait():
            maintain.maintain_vmachines()
        self.assertEqual(self.verbs(), ["STOP"])
        self.assert_dead(dead_instances.OUT_OF_BALANCE)


@skip
class AHibernationThatFails(_Paths):
    def fail(self):
        return mock.patch.object(self.sc.__class__, "hibernate_local_instance",
                                 side_effect=OSError("no space left"))

    def end(self, ask):
        ask()
        with self.fail():
            stopping.finish_due_stops(now=FOREVER)
        self.assertEqual(self.verbs(), ["HIBERNATE", "STOP"])
        self.assertIsNone(self.row()["killed_at"])
        self.kills.clear()
        stopping.finish_due_stops(now=FOREVER)

    def test_one_that_the_father_asked_for(self):
        self.end(lambda: stopping.request_hibernation("a"))
        self.assert_dead(dead_instances.HIBERNATION_FAILED)

    def test_one_that_the_window_caused(self):
        self.end(lambda: stopping.begin_notice(
            "a", stopping.HIBERNATE, dead_instances.HIBERNATED_BY_WINDOW))
        self.assert_dead(dead_instances.ACTIVITY_WINDOW)

    def test_with_no_vm_left_it_stops_with_no_line(self):
        stopping.request_hibernation("a")
        with self.fail(), mock.patch.object(stopping, "vm_has_ended", return_value=True):
            stopping.finish_due_stops()
        self.assertEqual(self.verbs(), ["HIBERNATE"])
        self.assertEqual(self.row()["death_reason"], dead_instances.HIBERNATION_FAILED)

    def test_with_a_wait_of_zero_it_stops_at_once(self):
        with self.no_wait(), self.fail():
            self.assertFalse(stopping.request_hibernation("a"))
        self.assertEqual(self.verbs(), ["HIBERNATE", "STOP"])
        self.assertEqual(self.row()["death_reason"], dead_instances.HIBERNATION_FAILED)

    def test_a_vm_that_does_not_stop_is_not_a_failure(self):
        stopping.request_hibernation("a")
        self.vm_stops = False
        stopping.finish_due_stops(now=FOREVER)
        self.assertEqual(self.mark()["kind"], stopping.HIBERNATE)
        self.vm_stops = True
        stopping.finish_due_stops(now=FOREVER)
        self.assertEqual(self.row()["suspended_reason"], dead_instances.HIBERNATED)

    def test_with_a_wait_of_zero_a_hibernation_works_at_once(self):
        with self.no_wait():
            self.assertTrue(stopping.request_hibernation("a"))
        self.assertEqual(self.verbs(), ["HIBERNATE"])
        self.assertEqual(self.row()["suspended_reason"], dead_instances.HIBERNATED)
        self.assert_no_mark()


@skip
class TheOtherCallers(_Paths):
    def preempt(self):
        low_demand._state.running_token = "a"
        self.addCleanup(setattr, low_demand._state, "running_token", None)
        with mock.patch.object(stopping.time, "sleep") as sleep:
            low_demand._stop_running_fallback()
        sleep.assert_not_called()

    def test_low_demand_does_not_wait_and_the_tick_ends_the_stop(self):
        self.preempt()
        self.assertEqual(self.verbs(), ["STOP"])
        self.assert_running()
        self.preempt()
        self.assertEqual(self.verbs(), ["STOP"])
        stopping.finish_due_stops(now=FOREVER)
        self.assert_dead(dead_instances.LOW_DEMAND_PREEMPTED)

    def test_low_demand_with_no_setting_stops_at_once(self):
        with self.no_setting():
            self.preempt()
        self.assertEqual(self.sent, [])
        self.assert_dead(dead_instances.LOW_DEMAND_PREEMPTED)

    def waits(self, stop):
        """Run ``stop`` and check that the line comes first and the kill at its limit."""
        clock = base._Clock(1000.0, on_sleep=lambda now: self.assertEqual(self.kills, []))
        with clock.patched():
            result = stop()
        self.assertEqual(self.sent, [("STOP", 1015)])
        self.assertEqual(clock.now, 1015.0)
        return result

    def test_the_benchmark_waits(self):
        self.waits(lambda: benchmark.stop(mock.Mock(token="a")))
        self.assert_dead(dead_instances.BENCHMARK_DONE)

    def test_a_failed_start_waits_and_credits_nobody(self):
        self.assertTrue(self.waits(lambda: failed_start._stop("a")))
        self.assert_dead(dead_instances.LAUNCH_FAILED)
        self.assertEqual(self.balance("p"), 1000)

    def test_a_failed_start_that_the_tick_ends_credits_nobody(self):
        def tick(now):
            if now >= 1010:
                stopping.finish_due_stops(now=FOREVER)

        with base._Clock(1000.0, on_sleep=tick).patched():
            self.assertTrue(failed_start._stop("a"))
        self.assert_dead(dead_instances.LAUNCH_FAILED)
        self.assertEqual(self.balance("p"), 1000)

    def test_a_failed_start_after_a_restart_credits_nobody(self):
        stopping.begin_notice("a", stopping.STOP_UNCREDITED, dead_instances.LAUNCH_FAILED)
        stopping.finish_due_stops(now=FOREVER)
        self.assert_dead(dead_instances.LAUNCH_FAILED)
        self.assertEqual(self.balance("p"), 1000)

    def test_a_failed_start_during_another_stop_credits_nobody(self):
        until = stopping.begin_notice("a", stopping.STOP, dead_instances.ACTIVITY_WINDOW)
        self.assertEqual(stopping.begin_notice(
            "a", stopping.STOP_UNCREDITED, dead_instances.LAUNCH_FAILED), until)
        self.assertEqual(self.verbs(), ["STOP"])
        stopping.finish_due_stops(now=FOREVER)
        self.assert_dead(dead_instances.ACTIVITY_WINDOW)
        self.assertEqual(self.balance("p"), 1000)

    def test_a_failed_start_with_no_setting_stops_at_once(self):
        with self.no_setting(), mock.patch.object(stopping.time, "sleep") as sleep:
            self.assertTrue(failed_start._stop("a"))
        sleep.assert_not_called()
        self.assertEqual(self.sent, [])
        self.assert_dead(dead_instances.LAUNCH_FAILED)
        self.assertEqual(self.balance("p"), 1000)

    def test_a_start_that_nobody_received_waits_and_credits_the_father(self):
        from src.gateway.iterables import start_service_iterable as module
        iterable = module.StartServiceIterable.__new__(module.StartServiceIterable)
        iterable.service_hash, iterable.client_id, iterable.configuration = "svc", "p", None
        iterable.metadata = mock.Mock()
        iterable.recursion_guard_token = iterable.recursion_guard_hops = None
        iterable.context = mock.Mock(is_active=mock.Mock(return_value=False))
        with mock.patch.object(module, "CONFIGURATION_REQUIRED", False), \
                mock.patch.object(module.StartServiceIterable, "outcome", mock.Mock()), \
                mock.patch.object(module, "read_service_outline"), \
                mock.patch.object(module, "get_service_hex_main_hash", return_value="svc"), \
                mock.patch.object(module, "get_only_the_ip_from_context"), \
                mock.patch.object(module, "launch_service", return_value=mock.Mock(token="a")):
            with self.assertRaisesRegex(Exception, "The instance is stopped"):
                self.waits(lambda: iterable._launch(None))
        self.assert_dead(dead_instances.CALL_ABANDONED)
        self.assertEqual(self.balance("p"), 1100)

    def test_stop_service_with_a_wait_of_zero_writes_the_line_and_stops_at_once(self):
        with self.no_wait(), base._Clock(1000.0).patched() as clock:
            self.assertEqual(stopping.request_stop("a"), 100)
        self.assertEqual(clock.now, 1000.0)
        self.assertEqual(self.sent, [("STOP", 1000)])
        self.assert_dead(dead_instances.FATHER_STOP)


@skip
class Burnall(_Paths):
    def setUp(self):
        super().setUp()
        self.events = []
        deliver = stopping.notice.deliver
        deliver.side_effect = lambda token, verb, deadline: (
            self.events.append((verb, token)), self.sent.append((verb, int(deadline)))) and True
        real = manager.kill
        patcher = mock.patch.object(manager, "kill", side_effect=lambda vmachine_id, **kw: (
            self.events.append(("kill", vmachine_id)), real(vmachine_id, **kw))[1])
        patcher.start()
        self.addCleanup(patcher.stop)
        self.credits = {}

    def burn(self, on_sleep=None):
        printed = []
        with mock.patch.object(burnall, "can_admin_network", return_value=True), \
                mock.patch.object(burnall, "credit_father", side_effect=lambda father_id, amount_mu:
                                  self.credits.update({father_id: amount_mu}) or True), \
                mock.patch("builtins.print",
                           side_effect=lambda *a, **k: printed.append(" ".join(map(str, a)))), \
                base._Clock(1000.0, on_sleep=on_sleep).patched() as clock:
            burnall.burnall(argv=["--yes"])
        return "\n".join(printed), clock.now

    def test_all_the_lines_come_before_the_first_stop_with_one_wait(self):
        text, now = self.burn()
        self.assertEqual(self.events,
                         [("STOP", "p"), ("STOP", "a"), ("kill", "p"), ("kill", "a")])
        self.assertEqual(now, 1015.0)
        self.assertIn("Stopped 2 of 2", text)
        self.assertEqual(self.credits, {"client": 1100})
        self.assert_dead(dead_instances.BURNALL)

    def test_a_stop_that_the_tick_ended_first_is_not_a_failure(self):
        def tick(now):
            if now >= 1010 and self.mark("a"):
                stopping.finish_stop("a", self.mark("a"))

        text, _ = self.burn(on_sleep=tick)
        self.assertIn("Stopped 2 of 2", text)
        self.assertNotIn("failed", text)
        # The tick gave the 100 MU of `a` to `p`, and the burn gives all of it to the client.
        self.assertEqual(self.credits, {"client": 1100})

    def test_the_child_of_a_father_that_the_tick_ended_is_owed_to_the_client(self):
        def tick(now):
            if now >= 1010 and self.mark("p"):
                stopping.finish_stop("p", self.mark("p"))

        text, _ = self.burn(on_sleep=tick)
        self.assertIn("Stopped 2 of 2", text)
        self.assertEqual(self.credits, {"client": 100})

    def test_an_instance_that_starts_during_the_wait_is_stopped_too(self):
        def start(now):
            if not self.sc.internal_instance_exists(id="new"):
                self.add("new", "p", 7)

        with mock.patch.object(burnall, "MAX_EXTRA_ROUNDS", 1):
            text, _ = self.burn(on_sleep=lambda now: start(now) if now < 1015 else None)
        self.assertIn("Stopped 3 of 3", text)
        self.assertEqual(self.events[-2:], [("STOP", "new"), ("kill", "new")])
        self.assertEqual(self.credits, {"client": 1107})
        self.assert_dead(dead_instances.BURNALL, "new")

    def test_an_instance_of_a_failed_start_gives_nothing_back(self):
        with base._Clock(1000.0).patched():
            stopping.begin_notice("a", stopping.STOP_UNCREDITED, dead_instances.LAUNCH_FAILED)
        self.burn()
        self.assertEqual(self.credits, {"client": 1000})

    def test_with_no_setting_it_does_not_wait(self):
        with self.no_setting():
            _, now = self.burn()
        self.assertEqual(now, 1000.0)
        self.assertEqual(self.events, [("kill", "p"), ("kill", "a")])


@skip
class TheOffer(unittest.TestCase):
    def promises(self, seconds):
        from src.utils.cost_functions import delegated_price
        with mock.patch.object(notice, "stop_grace_seconds", return_value=seconds), \
                mock.patch.object(delegated_price, "own_build_mu", return_value=1), \
                mock.patch.object(delegated_price, "billable_shapes", return_value=(None, None)), \
                mock.patch.object(delegated_price, "charge_at_launch_price", return_value=1):
            own = delegated_price.own_price(None, None, None, children_mu=0, launch_bp={"cpu": 1})
            return [terms.find(found, terms.STOP_NOTICE)
                    for found in (terms.node_terms(None)["promises"], own.promises)]

    def test_an_offer_and_the_price_of_a_delegation_have_the_promise(self):
        for policy in self.promises(15):
            self.assertEqual(bytes(policy.value), b"15")

    def test_with_a_wait_of_zero_there_is_no_promise(self):
        self.assertEqual(self.promises(0), [None, None])


if __name__ == "__main__":
    unittest.main()
