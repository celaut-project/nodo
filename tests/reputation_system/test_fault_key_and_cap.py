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

    def test_evidence_from_before_the_tombstones_is_backfilled(self):
        from src.database import migrate
        first = self.two_cuts()[Reason.KILLED_WITH_MU][0]
        with patch(SCORE) as score:
            offchain_proof.apply_evidence(first, self.me.peer_id, self.known)
            self.connection.execute("DELETE FROM fault_tombstones")
            migrate.backfill_fault_tombstones(self.connection.cursor())
            self.assertEqual(
                self.connection.execute("SELECT COUNT(*) FROM fault_tombstones").fetchone()[0], 1)
            self.connection.execute("UPDATE fault_evidence SET ts = 1")
            self.assertEqual(self.sql.prune_fault_evidence(90), 1)
            self.assertFalse(offchain_proof.apply_evidence(first, self.me.peer_id, self.known))
            self.assertEqual(score.call_count, 1)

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
        # A refused read or a clock fault (period > 0, no movement) is another fault: a
        # proven fault of the account is scored once, and then not again.
        for reason in (Reason.STATEMENT_INCONSISTENT, Reason.STATEMENT_CONTRADICTS_RECEIPT):
            first, second = self.two_cuts()[reason]
            proven = fault_proofs.check(first)
            with self.subTest(reason=reason), patch(SCORE) as score:
                self.sql.record_statement_fault(
                    proven.accused, proven.account_ref, reason, 0, window=3600)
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
class OwnProofSizeTests(_Db, unittest.TestCase):

    def setUp(self):
        _Db.setUp(self)
        self.me = _Signer()
        self.me.__enter__()
        self.addCleanup(self.me.__exit__)

    def test_many_faults_stay_under_the_size_that_peers_accept_and_keep_the_scores(self):
        peers = [_Signer() for _ in range(5)]
        for peer in peers:
            self.add_peer(peer.peer_id)
        killed = _chain("c", [(100, "start", None), (-80, "refund", {"lost": "father_gone"}),
                              (0, "stop", {"reason": "process_lost", "leftover": 80})])
        for n in range(40):
            accused = _Signer()
            evidence = _evidence(Reason.KILLED_WITH_MU, accused.peer_id,
                                 [_page(accused, f"acc{n}", killed)])
            self.assertTrue(self.sql.record_fault_evidence(
                accused.peer_id, Reason.KILLED_WITH_MU, f"ref{n}", 3,
                fault_proofs.digest(evidence), evidence.SerializeToString(), "received"))
            self.connection.execute("UPDATE fault_evidence SET ts = ? WHERE account_ref = ?",
                                    (1000 + n, f"ref{n}"))
        # Scan many limits, with steps smaller than one report, so that a wrong envelope
        # size shows in at least one of them.
        for limit in range(12000, 60000, 211):
            with self.subTest(limit=limit):
                self._check_limit(limit, peers)
        self._check_limit(60000, peers, strict=True)

    def _check_limit(self, limit, peers, strict=False):
        with patch.object(offchain_proof, "max_proof_bytes", return_value=limit), \
                patch.object(offchain_proof, "max_fault_reports", return_value=64), \
                patch("src.reputation_system.interface.compute_reputation", return_value=7), \
                patch.object(offchain_proof.log, "LOGGER") as logger:
            kept = offchain_proof.build_own_proof()
        self.assertLessEqual(kept.signed.ByteSize(), limit)
        scores = [o for o in kept.opinions if o.type.tags != offchain_proof.fault_type().tags]
        self.assertEqual(len(scores), len(peers))
        if not strict:
            return
        scores = [o for o in kept.opinions if o.type.tags != offchain_proof.fault_type().tags]
        faults = [o for o in kept.opinions if o.type.tags == offchain_proof.fault_type().tags]
        self.assertEqual(len(scores), len(peers))
        self.assertTrue(0 < len(faults) < 40)
        left_out = [m for m in logger.call_args_list if "left out" in str(m)]
        self.assertEqual(len(left_out), 1)
        # Newest first: the kept reports are the 40 - len(faults) newest... the oldest is out.
        newest = {bytes.fromhex(r["accused"]) for r in self.sql.get_fault_evidence(len(faults))}
        self.assertEqual({o.object for o in faults}, newest)

    def test_a_proof_with_few_faults_leaves_none_out(self):
        with patch("src.reputation_system.interface.compute_reputation", return_value=7), \
                patch.object(offchain_proof.log, "LOGGER") as logger:
            offchain_proof.build_own_proof()
        self.assertEqual([m for m in logger.call_args_list if "left out" in str(m)], [])


if __name__ == "__main__":
    unittest.main()
