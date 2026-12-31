"""A child that a peer started, that this node could not keep, and that the peer did not
stop at the first request, is asked for again (#992).

The start goes through ``launch_service`` and ``delegate_execution`` with a real SQLite
file, and the sweep through the check of our account on the peer. The peer is simulated.
"""
import unittest
from unittest.mock import patch

import grpc

from tests import test_failed_start_stops as stops
from tests import test_statement_review3 as account

from protos import celaut_pb2  # noqa: E402
from src.database import ledger  # noqa: E402
from src.gateway.launcher import failed_start  # noqa: E402
from src.manager import maintain  # noqa: E402

delegation = stops.delegation
PEER, CLIENT, TOKEN = account.PEER, account.CLIENT, account.TOKEN


class TheStartThatFails(stops._Delegated):
    """What the failed start leaves in the attempt."""

    def fail(self, stop_error=None, where="add_delegated_instance"):
        self.stop.side_effect = stop_error
        with patch.object(delegation.SQLConnection, where, side_effect=RuntimeError("no disk")), \
                self.candidates_of_one_peer(), \
                self.assertRaises(failed_start.InstanceStillRuns):
            self.launch(initial_mu=stops.INITIAL)
        attempt, = self.rows("start_attempts")
        return attempt

    def test_a_failed_stop_takes_the_token_off_the_attempt_and_the_charge_stays(self):
        attempt = self.fail(RuntimeError("peer is down"))
        self.assertIsNone(attempt["ref"])
        self.assertEqual(attempt["consumed"], 0)
        self.assertEqual(self.funds(), stops.base.FUNDS - stops.INITIAL)
        self.assertEqual(self.sc.peers_with_unsettled_starts(0), [self.peer.signer.peer_id])

    def test_a_stop_that_succeeds_keeps_the_token_on_the_attempt(self):
        attempt = self.fail()
        token, = self.figures
        self.assertEqual(attempt["ref"], ledger.instance_ref(token))
        self.assertEqual(self.sc.peers_with_unsettled_starts(0), [])
        self.assertEqual(self.funds(), stops.base.FUNDS - stops.INITIAL)

    def test_an_error_of_the_database_does_not_hide_the_failure_of_the_start(self):
        with patch.object(delegation.SQLConnection, "unbind_start_attempt",
                          side_effect=RuntimeError("locked")) as unbind:
            self.fail(RuntimeError("peer is down"))
        unbind.assert_called_once()

    def test_a_child_with_a_row_is_left_to_the_tick(self):
        """The failure is after the row: the tick manages the instance."""
        self.stop.side_effect = RuntimeError("peer is down")
        signed = patch.object(delegation, "_check_start", return_value=(1, None, ({}, b"")))
        with signed, patch.object(delegation, "_keep_signed_start",
                                  side_effect=RuntimeError("late")), \
                self.candidates_of_one_peer(), \
                self.assertRaises(failed_start.InstanceStillRuns):
            self.launch(initial_mu=stops.INITIAL)
        self.assertEqual(len(self.alive("delegated_instances")), 1)
        attempt, = self.rows("start_attempts")
        self.assertIsNotNone(attempt["ref"])


class TheNextCheckOfOurAccount(account._Node):
    """The attempt of a start whose child could not be stopped, and our account on the peer."""

    def setUp(self):
        super().setUp()
        self.peer.add(100_000, ledger.CREDIT)
        self.reference = self.attempt(1000)
        self.asked, self.stopped = [], []

    def charge(self):
        """The peer charges the start, and this node gets the token of the child."""
        start = self.start_child(self.reference, 1000, TOKEN)
        return start["seq"]

    def sweep(self, answer=None, stop_error=None):
        def ask_again(peer_id, client_id, reference, timeout):
            self.asked.append(reference)
            if answer is not None:
                raise answer
            return celaut_pb2.ServiceInstance(token=TOKEN)

        def stop(channel, token, client_id=""):
            if stop_error is not None:
                raise stop_error
            self.stopped.append(token)
            # A peer that has no such instance now answers the same, with a refund of 0.
            return celaut_pb2.Refund(amount=celaut_pb2.Amount(n="0"))

        orphans = maintain.orphan_starts
        with patch.object(orphans, "ask_again", side_effect=ask_again), \
                patch.object(orphans, "peer_channel"), \
                patch.object(orphans.BeeClient, "stop_service", side_effect=stop):
            self.check()
            maintain.join_peer_stops(30)

    def row(self):
        row, = self.sc._execute("SELECT * FROM start_attempts").fetchall()
        return dict(row)

    def test_the_child_is_asked_for_by_its_reference_and_stopped(self):
        self.charge()
        self.sc.unbind_start_attempt(PEER, self.reference)
        self.sweep()
        self.assertEqual((self.asked, self.stopped), ([self.reference], [TOKEN]))
        self.assertEqual(self.row()["consumed"], 1)
        self.assertEqual(self.score_count, 0, self.reasons())
        self.sweep()
        self.assertEqual(len(self.asked), 1)
        self.assertEqual(self.sc.peers_with_unsettled_starts(0), [])

    def test_a_check_during_the_start_does_not_hide_the_child(self):
        """The check read the ``child_bound`` while the start had the token, and closed the
        attempt. Then the start failed, and the stop too."""
        self.charge()
        self.sweep()
        self.assertEqual((self.row()["consumed"], self.asked), (1, []))
        self.sc.unbind_start_attempt(PEER, self.reference)
        self.assertEqual(self.sc.peers_with_unsettled_starts(0), [PEER])
        self.sweep()
        self.assertEqual(self.stopped, [TOKEN])
        self.assertEqual(self.score_count, 0, self.reasons())

    def test_it_is_asked_for_until_the_peer_stops_it(self):
        self.charge()
        self.sc.unbind_start_attempt(PEER, self.reference)
        for _ in range(2):
            self.sweep(stop_error=RuntimeError("peer is down"))
        self.assertEqual(self.sc.orphan_starts(PEER), [self.reference])
        self.sweep()
        self.assertEqual((len(self.asked), self.stopped), (3, [TOKEN]))
        self.assertEqual(self.sc.orphan_starts(PEER), [])
        self.assertEqual(self.score_count, 0, self.reasons())

    def test_the_refund_of_the_stopped_child_is_no_fault(self):
        seq = self.charge()
        self.sc.unbind_start_attempt(PEER, self.reference)
        self.sweep()
        self.peer.add(400, ledger.REFUND, text=account.detail(refunds_seq=seq))
        self.sweep()
        self.assertEqual(self.score_count, 0, self.reasons())
        self.assertEqual(len(self.asked), 1)

    def test_a_peer_that_says_that_the_start_failed_is_not_asked_again(self):
        self.charge()
        self.sc.unbind_start_attempt(PEER, self.reference)
        for _ in range(2):
            self.sweep(answer=account.coded(grpc.StatusCode.FAILED_PRECONDITION))
        self.assertEqual((len(self.asked), self.stopped), (1, []))
        self.assertEqual(self.sc.peers_with_unsettled_starts(0), [])
        self.assertEqual(self.score_count, 0, self.reasons())

    def test_a_child_that_was_stopped_is_not_stopped_again(self):
        self.charge()
        self.sweep()
        self.assertEqual((self.asked, self.stopped), ([], []))
        self.assertEqual(self.score_count, 0, self.reasons())


if __name__ == "__main__":
    unittest.main()
