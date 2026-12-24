"""What "the same fault" is for a received fault, its tombstone, and the size of the own
proof (#704).

A third party cuts the pages of an evidence as it likes. A received fault must be scored
once for any cut of the pages, for every reason in ``fault_proofs.PROVABLE``, and it must
stay scored once after its evidence is deleted. The own proof must stay under the size
that peers accept, and keep all the scores.
"""
import unittest
from unittest.mock import patch

from tests.reputation_system.test_offchain_reputation import (
    IMPORT_ERROR, NOW, _Db, _Signer, _chain, _evidence, _page, _quote, _tick,
)
from tests.reputation_system import test_fault_proofs_contradiction as contradiction

if IMPORT_ERROR is None:
    from protos import celaut_pb2
    from src.reputation_system import fault_proofs, offchain_proof
    from src.reputation_system.reasons import Reason
    from src.utils import dead_instances

SCORE = "src.reputation_system.interface.update_peer_reputation"


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class SameFaultTests(_Db, unittest.TestCase):
    """For each reason: two cuts of the pages of one fault are one fault."""

    def setUp(self):
        _Db.setUp(self)
        self.me = _Signer()
        self.me.__enter__()
        self.addCleanup(self.me.__exit__)
        self.acc = _Signer()
        self.add_peer(self.acc.peer_id)
        self.known = {self.acc.peer_id}

    def page(self, movements, **kw):
        return _page(self.acc, "c", movements, **kw)

    def two_cuts(self):
        """``{reason: (evidence of the first cut, evidence of the second cut)}``."""
        accused, out = self.acc.peer_id, {}

        def ev(reason, pages, receipts=()):
            return _evidence(reason, accused, pages, receipts)

        # maintenance_overcharged: every period charges 60 against a bound of 20.
        m = _chain("c", [(1000, "start", _quote(init=10))] + [(-60, "maintenance", _tick())] * 8)
        start = self.page(m[:1], head=m[-1])
        a = self.page(m[1:5], head=m[-1], ts=NOW + 10)
        b = self.page(m[3:8], head=m[-1], ts=NOW + 20)
        out[Reason.MAINTENANCE_OVERCHARGED] = (
            ev(Reason.MAINTENANCE_OVERCHARGED, [start, a]),
            ev(Reason.MAINTENANCE_OVERCHARGED, [start, b]))

        # killed_with_mu: a stop that keeps MU after the father is gone.
        k = _chain("c", [(100, "start", None), (-80, "refund", {"lost": "father_gone"}),
                         (0, "stop", {"reason": "process_lost", "leftover": 80})])
        out[Reason.KILLED_WITH_MU] = (
            ev(Reason.KILLED_WITH_MU, [self.page(k)]),
            ev(Reason.KILLED_WITH_MU, [self.page(k[1:], head=k[-1], ts=NOW + 5)]))

        # instance_hibernated_unannounced, instance_stopped_unannounced.
        for reason, last in (
                (Reason.INSTANCE_HIBERNATED_UNANNOUNCED, (-2, "maintenance", _tick(mem=0))),
                (Reason.INSTANCE_STOPPED_UNANNOUNCED,
                 (0, "stop", {"reason": dead_instances.ACTIVITY_WINDOW}))):
            c = _chain("c", [(1000, "start", _quote(on_close="refuse")),
                             (-10, "maintenance", _tick()), last])
            out[reason] = (
                ev(reason, [self.page(c)]),
                ev(reason, [self.page(c[:1], head=c[-1]), self.page(c[1:], ts=NOW + 5)]))

        # statement_inconsistent: a head that went back, to two different heads.
        h = _chain("c", [(100, "start", None), (-10, "build", None), (-5, "maintenance", _tick())])
        first = self.page(h)
        out[Reason.STATEMENT_INCONSISTENT] = (
            ev(Reason.STATEMENT_INCONSISTENT, [first, self.page(h[:2], ts=NOW + 60)]),
            ev(Reason.STATEMENT_INCONSISTENT, [first, self.page(h[:1], ts=NOW + 60)]))

        # statement_contradicts_receipt: the close says 99, the rows say 20 (tunnel charges).
        case = contradiction.ContradictionTests("test_a_close_that_does_not_match_the_rows_is_a_fault")
        case.node = self.acc
        case.token = contradiction.er.EXECUTION_REF_PREFIX + contradiction.REF
        case.name = contradiction.er.execution_name_by_ref(contradiction.REF, self.acc.peer_id)
        case.sign = contradiction.er.key_signer(
            contradiction._cached_keypair(self.acc.mnemonic)[1])
        case.cause = {"execution_name": case.name, "session": contradiction.SESSION.hex()}
        rows = case.rows(charges=(10, 5, 5))
        close = case.checkpoint(99, True)
        out[Reason.STATEMENT_CONTRADICTS_RECEIPT] = (
            ev(Reason.STATEMENT_CONTRADICTS_RECEIPT,
               [case.page(rows[:3], head=rows[2])], [close]),
            ev(Reason.STATEMENT_CONTRADICTS_RECEIPT, [case.page(rows)], [close]))
        return out

    def test_every_reason_has_a_pair_of_cuts(self):
        self.assertEqual(set(self.two_cuts()), set(fault_proofs.PROVABLE))

    def test_two_cuts_of_one_fault_are_scored_once_for_every_reason(self):
        for reason, (first, second) in self.two_cuts().items():
            with self.subTest(reason=reason), patch(SCORE) as score:
                self.assertIsNotNone(fault_proofs.check(first))
                self.assertIsNotNone(fault_proofs.check(second))
                self.assertTrue(offchain_proof.apply_evidence(first, self.me.peer_id, self.known))
                self.assertFalse(offchain_proof.apply_evidence(second, self.me.peer_id, self.known))
                self.assertEqual(score.call_count, 1)

    def own(self, proven, evidence=None):
        """The own path scores the fault ``proven`` at its movement, with ``evidence``."""
        from src.manager import statement_check
        statement_check.penalise_once(
            proven.accused, "c", proven.reason, "x", seq=proven.seq,
            amount=-proven.penalty, evidence=evidence)

    def window_fault(self, per_account=False, evidence=None):
        """The own path scores a fault of a window: a refused read, the clock."""
        from src.manager import statement_check
        statement_check.penalise_once(
            self.acc.peer_id, "c", Reason.STATEMENT_INCONSISTENT, "no valid statement: refused",
            seq=0, window=statement_check.FAULT_WINDOW_SECONDS, per_account=per_account,
            evidence=evidence, refusal=True)

    def real_window_fault(self, evidence=None):
        """The own path scores a conflict of a descendant (it has a window, and it is a
        proof of an inconsistency, not a refusal), with evidence or with none."""
        from src.manager import statement_check
        statement_check.penalise_once(
            self.acc.peer_id, "c", Reason.STATEMENT_INCONSISTENT, "head conflict",
            seq=0, window=statement_check.FAULT_WINDOW_SECONDS, evidence=evidence)

    def clear(self):
        for table in ("statement_faults", "fault_evidence", "fault_tombstones"):
            self.connection.execute(f"DELETE FROM {table}")
        self.connection.commit()

    def test_a_window_fault_that_is_not_a_refusal_counts_once_in_both_orders(self):
        first, second = self.two_cuts()[Reason.STATEMENT_INCONSISTENT]
        for own_evidence in (None, second):
            self.clear()
            with self.subTest(order="received first", evidence=own_evidence is not None), \
                    patch(SCORE) as score:
                self.assertTrue(offchain_proof.apply_evidence(first, self.me.peer_id, self.known))
                self.real_window_fault(own_evidence)
                self.assertEqual(score.call_count, 1)
            self.clear()
            with self.subTest(order="own first", evidence=own_evidence is not None), \
                    patch(SCORE) as score:
                self.real_window_fault(own_evidence)
                offchain_proof.apply_evidence(first, self.me.peer_id, self.known)
                self.assertEqual(score.call_count, 1)

    def test_a_refusal_with_evidence_or_none_counts_on_its_own_in_both_orders(self):
        first, second = self.two_cuts()[Reason.STATEMENT_INCONSISTENT]
        for own_evidence in (None, second):
            self.clear()
            with self.subTest(order="received first", evidence=own_evidence is not None), \
                    patch(SCORE) as score:
                offchain_proof.apply_evidence(first, self.me.peer_id, self.known)
                self.window_fault()
                self.assertEqual(score.call_count, 2)

    def test_a_received_fault_then_a_fault_of_a_window_scores_both(self):
        first, _ = self.two_cuts()[Reason.STATEMENT_INCONSISTENT]
        with patch(SCORE) as score:
            self.assertTrue(offchain_proof.apply_evidence(first, self.me.peer_id, self.known))
            self.window_fault()
            self.assertEqual(score.call_count, 2)

    def test_a_fault_of_a_window_then_a_received_fault_scores_both(self):
        first, _ = self.two_cuts()[Reason.STATEMENT_INCONSISTENT]
        with patch(SCORE) as score:
            self.window_fault()
            self.assertTrue(offchain_proof.apply_evidence(first, self.me.peer_id, self.known))
            self.assertEqual(score.call_count, 2)

    def test_the_overcharge_of_a_window_counts_once_in_both_orders(self):
        from src.manager import statement_check
        first, _ = self.two_cuts()[Reason.MAINTENANCE_OVERCHARGED]
        proven = fault_proofs.check(first)

        def own():
            statement_check.penalise_once(
                proven.accused, "c", proven.reason, "x", seq=proven.seq,
                window=statement_check.FAULT_WINDOW_SECONDS, per_account=True,
                amount=-proven.penalty)

        with patch(SCORE) as score:
            self.assertTrue(offchain_proof.apply_evidence(first, self.me.peer_id, self.known))
            own()
            self.assertEqual(score.call_count, 1)
        for table in ("statement_faults", "fault_evidence", "fault_tombstones"):
            self.connection.execute(f"DELETE FROM {table}")
        self.connection.commit()
        with patch(SCORE) as score:
            own()
            offchain_proof.apply_evidence(first, self.me.peer_id, self.known)
            self.assertEqual(score.call_count, 1)

    def test_the_account_of_the_cuts_is_c(self):
        from src.database import ledger
        for reason, (first, _second) in self.two_cuts().items():
            with self.subTest(reason=reason):
                self.assertEqual(fault_proofs.check(first).account_ref,
                                 ledger.account_ref("c"))

    def test_a_received_fault_then_the_own_path_with_no_evidence_counts_once(self):
        for reason, (first, _second) in self.two_cuts().items():
            with self.subTest(reason=reason), patch(SCORE) as score:
                proven = fault_proofs.check(first)
                self.assertTrue(offchain_proof.apply_evidence(first, self.me.peer_id, self.known))
                self.own(proven)
                self.assertEqual(score.call_count, 1)

    def test_a_received_fault_then_the_own_path_with_evidence_counts_once(self):
        for reason, (first, _second) in self.two_cuts().items():
            with self.subTest(reason=reason), patch(SCORE) as score:
                proven = fault_proofs.check(first)
                self.assertTrue(offchain_proof.apply_evidence(first, self.me.peer_id, self.known))
                self.own(proven, first)
                self.assertEqual(score.call_count, 1)

    def test_the_tombstone_alone_blocks_the_own_path_with_no_evidence(self):
        for reason, (first, _second) in self.two_cuts().items():
            with self.subTest(reason=reason), patch(SCORE) as score:
                proven = fault_proofs.check(first)
                self.assertTrue(offchain_proof.apply_evidence(first, self.me.peer_id, self.known))
                self.connection.execute("UPDATE fault_evidence SET ts = 1")
                self.sql.prune_fault_evidence(90)
                self.own(proven)
                self.assertEqual(score.call_count, 1)

    def test_the_own_path_with_no_evidence_then_the_received_fault_counts_once(self):
        for reason, (first, _second) in self.two_cuts().items():
            with self.subTest(reason=reason), patch(SCORE) as score:
                proven = fault_proofs.check(first)
                self.own(proven)
                self.assertFalse(offchain_proof.apply_evidence(first, self.me.peer_id, self.known))
                self.assertEqual(score.call_count, 1)
            self.connection.execute("DELETE FROM statement_faults")

    def test_the_own_path_still_scores_a_fault_that_nobody_proved(self):
        for reason, (first, _second) in self.two_cuts().items():
            with self.subTest(reason=reason), patch(SCORE) as score:
                self.own(fault_proofs.check(first))
                self.assertEqual(score.call_count, 1)
            self.connection.execute("DELETE FROM statement_faults")

    def test_a_received_fault_blocks_a_different_fault_of_the_account_on_the_own_path(self):
        # The design: the key of an account-level reason has no seq.
        first, second = self.two_cuts()[Reason.STATEMENT_INCONSISTENT]
        one, other = fault_proofs.check(first), fault_proofs.check(second)
        self.assertNotEqual(one.seq, other.seq)
        with patch(SCORE) as score:
            self.assertTrue(offchain_proof.apply_evidence(first, self.me.peer_id, self.known))
            self.own(other, second)
            self.own(other)
            self.assertEqual(score.call_count, 1)

    def test_two_different_faults_of_the_account_count_once_when_received(self):
        for reason in fault_proofs.ACCOUNT_LEVEL:
            first, second = self.two_cuts()[reason]
            with self.subTest(reason=reason), patch(SCORE) as score:
                self.assertTrue(offchain_proof.apply_evidence(first, self.me.peer_id, self.known))
                self.assertFalse(offchain_proof.apply_evidence(second, self.me.peer_id, self.known))
                self.assertEqual(score.call_count, 1)

    def test_a_reason_with_only_its_name_is_not_known(self):
        for reason, (first, _second) in self.two_cuts().items():
            with self.subTest(reason=reason):
                named = celaut_pb2.FaultEvidence()
                named.CopyFrom(first)
                named.reason.CopyFrom(celaut_pb2.Descriptor(
                    parts=[celaut_pb2.Descriptor.Part(text=reason.encode())]))
                self.assertEqual(fault_proofs.reason_of(named.reason), "")
                self.assertIsNone(fault_proofs.check(named))
                self.assertEqual(fault_proofs.reason_of(first.reason), reason)

    def test_the_cuts_of_the_account_level_reasons_do_differ_in_seq(self):
        # This is why the seq is no part of their key.
        differs = [reason for reason, (a, b) in self.two_cuts().items()
                   if fault_proofs.check(a).seq != fault_proofs.check(b).seq]
        self.assertTrue(set(differs) <= fault_proofs.ACCOUNT_LEVEL)
        self.assertTrue(differs)

    def test_a_fault_is_not_scored_again_after_its_evidence_is_deleted(self):
        for reason, (first, _second) in self.two_cuts().items():
            with self.subTest(reason=reason), patch(SCORE) as score:
                self.assertTrue(offchain_proof.apply_evidence(first, self.me.peer_id, self.known))
                self.connection.execute("UPDATE fault_evidence SET ts = 1")
                self.assertEqual(self.sql.prune_fault_evidence(90), 1)
                self.assertFalse(offchain_proof.apply_evidence(first, self.me.peer_id, self.known))
                self.assertEqual(score.call_count, 1)

    def test_a_pruned_tombstone_does_not_open_a_fault_whose_evidence_is_kept(self):
        # FAULT_EVIDENCE_RETENTION_DAYS 0 keeps the evidence for ever, and the tombstone
        # retention is then shorter than the evidence.
        for reason, (first, second) in self.two_cuts().items():
            with self.subTest(reason=reason), patch(SCORE) as score:
                self.assertTrue(offchain_proof.apply_evidence(first, self.me.peer_id, self.known))
                self.connection.execute("UPDATE fault_tombstones SET ts = 1")
                self.assertEqual(self.sql.prune_fault_tombstones(365), 1)
                self.assertFalse(offchain_proof.apply_evidence(first, self.me.peer_id, self.known))
                self.assertFalse(offchain_proof.apply_evidence(second, self.me.peer_id, self.known))
                self.assertEqual(score.call_count, 1)
                self.assertEqual(
                    self.connection.execute("SELECT COUNT(*) FROM fault_tombstones").fetchone()[0], 1)
                self.connection.execute("DELETE FROM fault_evidence")
                self.connection.execute("DELETE FROM fault_tombstones")

    def test_the_tombstone_is_deleted_only_by_its_own_retention(self):
        first = self.two_cuts()[Reason.KILLED_WITH_MU][0]
        with patch(SCORE) as score:
            offchain_proof.apply_evidence(first, self.me.peer_id, self.known)
            self.connection.execute("UPDATE fault_evidence SET ts = 1")
            self.connection.execute("UPDATE fault_tombstones SET ts = 1")
            self.assertEqual(self.sql.prune_fault_evidence(90), 1)
            self.assertEqual(self.sql.prune_fault_tombstones(365), 1)
            self.assertTrue(offchain_proof.apply_evidence(first, self.me.peer_id, self.known))
            self.assertEqual(score.call_count, 2)

    def test_a_fault_found_here_first_is_not_scored_again_for_any_cut(self):
        for reason, (first, second) in self.two_cuts().items():
            proven = fault_proofs.check(first)
            with self.subTest(reason=reason), patch(SCORE) as score:
                if reason == Reason.MAINTENANCE_OVERCHARGED:
                    # The own path scores an overcharge once in a window, for the account.
                    self.sql.record_statement_fault(
                        proven.accused, proven.account_ref, reason, proven.seq + 100,
                        window=86400, any_seq=True)
                else:
                    # The own path scores a movement: a row with period 0. For the
                    # reasons of the account, the seq may be any seq.
                    self.sql.record_statement_fault(
                        proven.accused, proven.account_ref, reason,
                        proven.seq + (100 if reason in fault_proofs.ACCOUNT_LEVEL else 0))
                self.assertFalse(offchain_proof.apply_evidence(first, self.me.peer_id, self.known))
                self.assertFalse(offchain_proof.apply_evidence(second, self.me.peer_id, self.known))
                self.assertEqual(score.call_count, 0)

    def test_a_fault_of_a_window_is_not_the_same_fault_as_a_proven_one(self):
        from src.manager import statement_check
        # A refused read or a clock fault (marked as a refusal, no movement) is another fault: a
        # proven fault of the account is scored once, and then not again.
        for reason in (Reason.STATEMENT_INCONSISTENT, Reason.STATEMENT_CONTRADICTS_RECEIPT):
            first, second = self.two_cuts()[reason]
            proven = fault_proofs.check(first)
            with self.subTest(reason=reason), patch(SCORE) as score:
                self.sql.record_statement_fault(
                    proven.accused, proven.account_ref, reason,
                    0, window=3600, refusal=True)
                self.assertTrue(offchain_proof.apply_evidence(first, self.me.peer_id, self.known))
                self.assertFalse(offchain_proof.apply_evidence(second, self.me.peer_id, self.known))
                self.assertEqual(score.call_count, 1)
            self.connection.execute("DELETE FROM statement_faults")
            self.connection.execute("DELETE FROM fault_evidence")
            self.connection.execute("DELETE FROM fault_tombstones")

    def test_a_fault_that_a_peer_sent_first_is_not_scored_again_by_the_own_path(self):
        from src.manager import statement_check
        first = self.two_cuts()[Reason.MAINTENANCE_OVERCHARGED][0]
        with patch(SCORE) as score:
            offchain_proof.apply_evidence(first, self.me.peer_id, self.known)
            self.assertFalse(statement_check.keep_evidence(first, "own"))
            self.assertEqual(score.call_count, 1)

    def test_the_own_path_may_score_its_own_fault_again(self):
        # ``record_statement_fault`` decides when (a window): the evidence does not stop it.
        from src.manager import statement_check
        first = self.two_cuts()[Reason.MAINTENANCE_OVERCHARGED][0]
        self.assertTrue(statement_check.keep_evidence(first, "own"))
        self.assertTrue(statement_check.keep_evidence(first, "own"))
        self.assertFalse(offchain_proof.apply_evidence(first, self.me.peer_id, self.known))


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class OwnPathCutTests(_Db, unittest.TestCase):
    """A page with two hibernations holds two faults. A peer that proved the first one
    does not hide the second one from the own path."""

    def setUp(self):
        _Db.setUp(self)
        self.me = _Signer()
        self.me.__enter__()
        self.addCleanup(self.me.__exit__)
        self.acc = _Signer()
        self.add_peer(self.acc.peer_id)
        self.known = {self.acc.peer_id}
        self.chain = _chain("c", [
            (1000, "start", _quote(on_close="refuse")), (-10, "maintenance", _tick()),
            (-2, "maintenance", _tick(mem=0)), (-10, "maintenance", _tick()),
            (-2, "maintenance", _tick(mem=0)), (-1, "maintenance", _tick())])

    def test_both_orders_score_each_fault_once(self):
        from src.manager import statement_check
        reason = Reason.INSTANCE_HIBERNATED_UNANNOUNCED
        full = _evidence(reason, self.acc.peer_id, [_page(self.acc, "c", self.chain)])
        part = _evidence(reason, self.acc.peer_id, [_page(self.acc, "c", self.chain[:3])])
        for peer_first in (True, False):
            self.connection.execute("DELETE FROM fault_evidence")
            self.connection.execute("DELETE FROM fault_tombstones")
            self.connection.execute("DELETE FROM statement_faults")
            with patch(SCORE, return_value=True) as score:
                def own():
                    for seq in (3, 5):
                        statement_check.penalise_once(
                            self.acc.peer_id, "c", reason, "x", seq=seq, amount=-1, evidence=full)
                if peer_first:
                    offchain_proof.apply_evidence(part, self.me.peer_id, self.known)
                    own()
                else:
                    own()
                    offchain_proof.apply_evidence(part, self.me.peer_id, self.known)
                self.assertEqual(score.call_count, 2, f"peer_first={peer_first}")


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class OwnProofSizeTests(_Db, unittest.TestCase):

    def setUp(self):
        _Db.setUp(self)
        self.me = _Signer()
        self.me.__enter__()
        self.addCleanup(self.me.__exit__)

    def test_many_faults_stay_under_the_size_that_peers_accept_and_keep_the_scores(self):
        # The proof holds the bibliography of its reports: the reason, and each signed page
        # of the evidence, with their documents. A report is about 2.5 MB, so the test
        # uses a few of them, and the limits are set from the measured sizes.
        peers = [_Signer() for _ in range(5)]
        for peer in peers:
            self.add_peer(peer.peer_id)
        killed = _chain("c", [(100, "start", None), (-80, "refund", {"lost": "father_gone"}),
                              (0, "stop", {"reason": "process_lost", "leftover": 80})])
        faults = 6
        for n in range(faults):
            accused = _Signer()
            evidence = _evidence(Reason.KILLED_WITH_MU, accused.peer_id,
                                 [_page(accused, f"acc{n}", killed)])
            self.assertTrue(self.sql.record_fault_evidence(
                accused.peer_id, Reason.KILLED_WITH_MU, f"ref{n}", 3,
                fault_proofs.digest(evidence), evidence.SerializeToString(), "received"))
            self.connection.execute("UPDATE fault_evidence SET ts = ? WHERE account_ref = ?",
                                    (1000 + n, f"ref{n}"))
        with patch("src.reputation_system.interface.compute_reputation", return_value=7):
            with patch.object(offchain_proof, "max_fault_reports", return_value=0):
                scores_only = offchain_proof.build_own_proof().signed.ByteSize()
            with patch.object(offchain_proof, "max_fault_reports", return_value=1):
                with_one = offchain_proof.build_own_proof().signed.ByteSize()
            with patch.object(offchain_proof, "max_fault_reports", return_value=2):
                with_two = offchain_proof.build_own_proof().signed.ByteSize()
        # The first report brings the bibliography of its reason. The next ones bring their pages.
        one_report = with_one - scores_only
        next_report = with_two - with_one
        self.assertGreater(next_report, 0)
        # Scan many limits, with steps smaller than one report, so that a wrong envelope
        # size shows in at least one of them.
        for limit in range(scores_only, with_two + (faults - 2) * next_report,
                           max(1, next_report // 7)):
            with self.subTest(limit=limit):
                self._check_limit(limit, peers)
        self._check_limit(with_two + next_report // 2, peers, strict=True, faults=faults)

    def _check_limit(self, limit, peers, strict=False, faults=0):
        with patch.object(offchain_proof, "max_proof_bytes", return_value=limit), \
                patch.object(offchain_proof, "max_fault_reports", return_value=64), \
                patch("src.reputation_system.interface.compute_reputation", return_value=7), \
                patch.object(offchain_proof.log, "LOGGER") as logger:
            kept = offchain_proof.build_own_proof()
        self.assertLessEqual(kept.signed.ByteSize(), limit)
        is_fault = lambda o: kept.type_name(o) == offchain_proof.FAULT_TYPE
        scores = [o for o in kept.opinions if not is_fault(o)]
        self.assertEqual(len(scores), len(peers))
        if not strict:
            return
        reports = [o for o in kept.opinions if is_fault(o)]
        self.assertTrue(0 < len(reports) < faults)
        left_out = [m for m in logger.call_args_list if "left out" in str(m)]
        self.assertEqual(len(left_out), 1)
        # Newest first: the kept reports are the newest, and the oldest is out.
        newest = {bytes.fromhex(r["accused"]) for r in self.sql.get_fault_evidence(len(reports))}
        self.assertEqual({o.object for o in reports}, newest)

    def test_a_proof_with_few_faults_leaves_none_out(self):
        with patch("src.reputation_system.interface.compute_reputation", return_value=7), \
                patch.object(offchain_proof.log, "LOGGER") as logger:
            offchain_proof.build_own_proof()
        self.assertEqual([m for m in logger.call_args_list if "left out" in str(m)], [])


if __name__ == "__main__":
    unittest.main()
