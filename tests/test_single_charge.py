"""The father pays once for one StartService request, whatever it tries (#904).

A guest that possibly ran ends the request, and its charge stays. A charge that stays with
no guest is replaced by the charge of the next candidate. The starts are those of
``tests/test_failed_start_stops.py``.
"""
import unittest
from unittest.mock import patch

from tests import test_failed_start_stops as failed
from tests import test_offer_one_start as base

from src.gateway import nothing_ran  # noqa: E402
from src.gateway.launcher import failed_start  # noqa: E402

launcher, local, delegation = base.launcher, base.local, failed.delegation
LOCAL_MU = failed.INITIAL
PEER_MU = 2 * failed.INITIAL


class _NothingRan(failed._NoAnswer):
    def trailing_metadata(self):
        return ((nothing_ran.TRAILER, nothing_ran.VALUE),)


class _Charged(failed._Delegated):
    def setUp(self):
        super().setUp()
        self.peer_mu = PEER_MU
        self.patch(launcher, "_client_charge_mu", side_effect=lambda peer, *a, **k: (
            LOCAL_MU if peer == "local" else self.peer_mu))
        self.patch(delegation.orphan_starts, "stop_orphan", return_value=False)
        self.asked = delegation.BeeClient.start_service
        self.outcome = nothing_ran.StartOutcome()

    def start(self, *candidates):
        names = {"local": "local", "peer": self.peer.signer.peer_id,
                 "other": self.other.signer.peer_id}
        with self.candidates(*[names[c] for c in candidates]):
            return self.launch(initial_mu=LOCAL_MU, outcome=self.outcome)

    def fails(self, *candidates):
        with self.assertRaises(Exception) as raised:
            self.start(*candidates)
        return raised.exception

    def assert_charged(self, amount_mu):
        self.assertEqual(self.funds(), base.FUNDS - amount_mu)
        self.assertEqual(self.outcome.nothing_ran(), not amount_mu)


class TheGuestRan(_Charged):
    """The local charge stays, and no other candidate is tried."""

    def assert_only_local(self, broken, error):
        with broken:
            raised = self.fails("local", "peer")
        self.assertIsInstance(raised, failed_start.InstanceStillRuns)
        self.assertIn(error, str(raised))
        self.asked.assert_not_called()
        self.assert_charged(LOCAL_MU)

    def test_a_failure_in_the_uri_slots(self):
        self.assert_only_local(self.fail_the_slots(), "no address")

    def test_a_failure_after_the_local_start_returns(self):
        self.assert_only_local(patch.object(
            launcher.demand_history, "record_admission",
            side_effect=RuntimeError("late")), "late")

    def test_a_launch_that_fails_after_the_instance_is_on_record(self):
        def execute(register_instance, **kwargs):
            self.execute(register_instance, **kwargs)
            raise RuntimeError("guest is gone")

        local.execute.side_effect = execute
        self.assert_only_local(patch.object(launcher.demand_history, "record_admission"),
                               "guest is gone")
        self.assertEqual(self.alive(), [])

    def test_a_guest_that_cannot_be_recorded(self):
        self.assert_only_local(patch.object(
            local.sc, "add_local_instance", side_effect=RuntimeError("no disk")), "no disk")

    def test_a_failure_after_the_peer_start_returns(self):
        with patch.object(launcher.demand_history, "record_admission",
                          side_effect=RuntimeError("late")):
            self.fails("peer", "other", "local")
        self.assertEqual(self.asked.call_count, 1)
        local.execute.assert_not_called()
        self.assert_charged(PEER_MU)


class NoGuestAndTheChargeStays(_Charged):
    """A local launch that fails before the guest runs keeps its charge."""

    def setUp(self):
        super().setUp()
        local.execute.side_effect = RuntimeError("no boot")

    def test_with_no_other_candidate(self):
        self.fails("local")
        self.assert_charged(LOCAL_MU)

    def test_a_peer_that_starts_it_replaces_the_charge(self):
        self.start("local", "peer")
        self.assert_charged(PEER_MU)

    def test_a_peer_that_ran_nothing_leaves_the_local_charge(self):
        with patch.object(self.peer, "start", side_effect=_NothingRan("refused")):
            self.fails("local", "peer")
        self.assertEqual(self.asked.call_count, 1)
        self.assert_charged(LOCAL_MU)

    def test_two_peers_that_ran_nothing_leave_the_local_charge(self):
        with patch.object(self.peer, "start", side_effect=_NothingRan("refused")), \
                patch.object(self.other, "start", side_effect=_NothingRan("refused")):
            self.fails("local", "peer", "other")
        self.assertEqual(self.asked.call_count, 2)
        self.assert_charged(LOCAL_MU)

    def test_a_peer_that_refuses_and_then_one_that_starts_it(self):
        with patch.object(self.peer, "start", side_effect=_NothingRan("refused")):
            self.start("local", "peer", "other")
        self.assert_charged(PEER_MU)

    def test_a_peer_that_may_have_run_it_replaces_the_charge(self):
        with patch.object(self.peer, "start", side_effect=failed._NoAnswer("late answer")):
            self.fails("local", "peer", "other")
        self.assertEqual(self.asked.call_count, 1)
        self.assert_charged(PEER_MU)

    def test_a_father_that_cannot_pay_the_next_candidate_pays_the_local_one(self):
        self.peer_mu = base.FUNDS + 1
        self.fails("local", "peer")
        self.asked.assert_not_called()
        self.assert_charged(LOCAL_MU)

    def test_a_next_candidate_that_does_not_fit_pays_the_local_one(self):
        launcher._funding_failure.side_effect = lambda peer, **_: (
            None if peer == "local" else "too small")
        self.fails("local", "peer")
        self.asked.assert_not_called()
        self.assert_charged(LOCAL_MU)

    def test_a_charge_that_cannot_go_back_gets_no_second_one(self):
        from src.manager import manager
        with patch.object(manager, "_give_back", return_value=False):
            raised = self.fails("local", "peer")
        self.assertIsInstance(raised, failed_start.InstanceStillRuns)
        self.asked.assert_not_called()
        self.assert_charged(LOCAL_MU)


class NoGuestAndTheChargeGoesBack(_Charged):
    def test_peers_that_ran_nothing_charge_nothing(self):
        with patch.object(self.peer, "start", side_effect=_NothingRan("refused")), \
                patch.object(self.other, "start", side_effect=_NothingRan("refused")):
            self.fails("peer", "other")
        self.assert_charged(0)

    def test_a_local_build_that_fails_and_then_a_peer(self):
        with patch.object(local, "build", side_effect=RuntimeError("no build")):
            self.start("local", "peer")
        self.assert_charged(PEER_MU)

    def test_a_peer_that_ran_nothing_and_then_local(self):
        with patch.object(self.peer, "start", side_effect=_NothingRan("refused")):
            self.start("peer", "local")
        self.assert_charged(LOCAL_MU)

    def test_a_peer_that_ran_nothing_and_then_a_local_guest_that_ran(self):
        with patch.object(self.peer, "start", side_effect=_NothingRan("refused")), \
                self.fail_the_slots():
            self.fails("peer", "local", "other")
        self.assertEqual(self.asked.call_count, 1)
        self.assert_charged(LOCAL_MU)


if __name__ == "__main__":
    unittest.main()
