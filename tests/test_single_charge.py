"""The father pays once for one StartService request, whatever it tries (#904).

A guest that possibly ran ends the request, and its charge stays. A charge that stays with
no guest is replaced by the charge of the next candidate. The starts are those of
``tests/test_failed_start_stops.py``.
"""
import inspect
import json
import unittest
from unittest.mock import patch

from tests import test_failed_start_stops as failed
from tests import test_offer_one_start as base

from src.database import ledger  # noqa: E402
from src.gateway import nothing_ran  # noqa: E402
from src.gateway.launcher import failed_start  # noqa: E402
from src.manager import manager, statement_check  # noqa: E402
from src.virtualizers.ch import execute as ch_execute  # noqa: E402
from src.virtualizers.qemu import execute as qemu_execute  # noqa: E402

launcher, local, delegation = base.launcher, base.local, failed.delegation
LOCAL_MU = failed.INITIAL
PEER_MU = 2 * failed.INITIAL
CHEAP_MU = failed.INITIAL // 2
REFERENCE = "ab" * 32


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

    reference = REFERENCE

    def start(self, *candidates):
        names = {"local": "local", "peer": self.peer.signer.peer_id,
                 "other": self.other.signer.peer_id}
        with self.candidates(*[names[c] for c in candidates]):
            return self.launch(initial_mu=LOCAL_MU, outcome=self.outcome,
                               start_ref=self.reference)

    def fails(self, *candidates):
        with self.assertRaises(Exception) as raised:
            self.start(*candidates)
        return raised.exception

    def movements(self):
        """The movements of the father, as a statement check reads them."""
        rows = self.sc._execute(
            "SELECT * FROM balance_movements WHERE account_id = ? ORDER BY seq",
            (base.FATHER,)).fetchall()
        return [statement_check.Row(r["seq"], r["ts"], int(r["amount_mu"]),
                                    int(r["balance_after_mu"]), r["kind"],
                                    r["instance_ref"] or "",
                                    json.loads(r["detail"] or "{}")) for r in rows]

    def open_charges(self):
        """The amounts of the ``child_start`` rows that are not given back."""
        rows = self.movements()
        back = {int(r.detail["refunds_seq"]) for r in rows if "refunds_seq" in r.detail}
        return [-r.amount for r in rows
                if r.kind == ledger.CHILD_START and r.seq not in back]

    def assert_statement_is_clean(self):
        """The check that a father node makes of its account, at each length of it."""
        rows = [r for r in self.movements()
                if r.kind in (ledger.CHILD_START, ledger.REFUND, ledger.CHILD_BOUND)]
        children = {r.ref: None for r in rows if r.kind == ledger.CHILD_BOUND}
        for end in range(1, len(rows) + 1):
            # A read can stop between two transactions, not inside one.
            if end < len(rows) and rows[end - 1].kind == ledger.REFUND:
                continue
            found = statement_check.account_faults(
                rows[:end], children, (), (), now=10 ** 10, ours=lambda _: True)
            self.assertEqual(found.faults, [])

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

    def test_a_peer_refund_that_fails_gets_no_second_charge(self):
        local.execute.side_effect = None
        with patch.object(manager, "_give_back", return_value=False), \
                patch.object(self.peer, "start", side_effect=_NothingRan("refused")):
            self.start("peer", "other")
        self.assert_charged(PEER_MU)
        self.assertEqual(self.open_charges(), [PEER_MU])


class TheKeptChargeIsNeverReleased(_Charged):
    """The father spends all that it has while a candidate is tried."""

    def setUp(self):
        super().setUp()
        local.execute.side_effect = RuntimeError("no boot")
        self.spent = 0

    def spend_all(self):
        free = self.funds()
        self.assertTrue(manager.spend_mu(
            id=base.FATHER, amount_mu=free, kind=ledger.RESOURCE_CHANGE))
        self.spent += free

    def refuses_after_a_spend(self, peer_mu):
        self.peer_mu = peer_mu

        def start(*_, **__):
            self.spend_all()
            raise _NothingRan("refused")

        with patch.object(self.peer, "start", side_effect=start):
            self.fails("local", "peer")
        self.assertEqual(base.FUNDS - self.funds() - self.spent, LOCAL_MU)
        self.assertEqual(self.open_charges(), [LOCAL_MU])
        self.assertFalse(self.outcome.nothing_ran())

    def test_with_a_cheaper_candidate(self):
        self.refuses_after_a_spend(CHEAP_MU)

    def test_with_a_candidate_of_the_same_price(self):
        self.refuses_after_a_spend(LOCAL_MU)

    def test_with_a_dearer_candidate(self):
        self.refuses_after_a_spend(PEER_MU)

    def test_a_spend_right_after_the_refund_of_the_peer(self):
        for peer_mu in (CHEAP_MU, LOCAL_MU, PEER_MU):
            with self.subTest(peer_mu=peer_mu):
                self.peer_mu = peer_mu
                before = self.funds()
                self.outcome = nothing_ran.StartOutcome()
                with patch.object(self.peer, "start", side_effect=_NothingRan("refused")):
                    self.fails("local", "peer")
                self.assertEqual(before - self.funds(), LOCAL_MU)


class TheRowsOfAReplacedCharge(_Charged):
    def setUp(self):
        super().setUp()
        local.execute.side_effect = RuntimeError("no boot")

    def test_a_candidate_that_starts_it_at_each_price(self):
        for peer_mu in (CHEAP_MU, LOCAL_MU, PEER_MU):
            with self.subTest(peer_mu=peer_mu):
                self.peer_mu = peer_mu
                self.reference = f"{peer_mu:064x}"  # Each request has its own.
                before = self.funds()
                self.start("local", "peer")
                self.assertEqual(before - self.funds(), peer_mu)
                self.assert_statement_is_clean()

    def test_a_dearer_candidate_that_ran_nothing(self):
        with patch.object(self.peer, "start", side_effect=_NothingRan("refused")):
            self.fails("local", "peer")
        self.assertEqual(self.open_charges(), [LOCAL_MU])
        self.assert_statement_is_clean()

    def test_the_child_is_bound_to_the_row_that_stays(self):
        for peer_mu in (CHEAP_MU, LOCAL_MU, PEER_MU):
            with self.subTest(peer_mu=peer_mu):
                self.peer_mu = peer_mu
                self.start("local", "peer")
                rows = self.movements()
                bound = [r for r in rows if r.kind == ledger.CHILD_BOUND][-1]
                charge = rows[int(bound.detail["starts_seq"]) - 1]
                self.assertEqual((charge.kind, -charge.amount), (ledger.CHILD_START, peer_mu))
                self.assertNotIn(charge.seq, [int(r.detail["refunds_seq"]) for r in rows
                                              if "refunds_seq" in r.detail])

    def test_a_node_that_stops_during_an_attempt_leaves_one_charge(self):
        for peer_mu, stays in ((CHEAP_MU, LOCAL_MU), (LOCAL_MU, LOCAL_MU), (PEER_MU, PEER_MU)):
            with self.subTest(peer_mu=peer_mu):
                self.peer_mu = peer_mu
                before = self.funds()
                # Not an Exception: no handler runs, as when the process stops.
                with patch.object(self.peer, "start", side_effect=SystemExit), \
                        self.assertRaises(SystemExit):
                    self.start("local", "peer")
                self.assertEqual(before - self.funds(), stays)

    def test_a_replacement_that_fails_keeps_the_earlier_charge(self):
        self.peer_mu = CHEAP_MU
        with patch.object(manager.sc, "replace_charge", side_effect=RuntimeError("locked")):
            self.start("local", "peer")
        self.assertEqual(self.open_charges(), [LOCAL_MU])


class TheBackendSaysThatTheGuestRuns(_Charged):
    def test_a_launch_that_fails_before_the_guest_is_on_record(self):
        def execute(register_instance, on_guest, **_):
            on_guest()
            raise RuntimeError("no booting state")

        local.execute.side_effect = execute
        self.fails("local", "peer")
        self.asked.assert_not_called()
        self.assert_charged(LOCAL_MU)

    def test_each_backend_says_it_right_after_the_process_starts(self):
        for module in (ch_execute, qemu_execute):
            with self.subTest(module=module.__name__):
                source = inspect.getsource(module.execute)
                popen = source.index("subprocess.Popen(")
                said = source.index("on_guest()", popen)
                self.assertLess(said, source.index("save_booting_state(", popen))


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
