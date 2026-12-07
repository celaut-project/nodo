"""Guards of ``apply_evidence`` and the integer text of a page (#704).

- The accused of an opinion cannot be skipped by accident (a missing object).
- A fault is recorded and scored as one step: a score that raises or returns False leaves no record.
- A page number is an integer as the formal says (see test_integer_text.py).
"""
import unittest
from unittest.mock import patch

from tests.reputation_system.test_offchain_reputation import (
    IMPORT_ERROR, _Db, _Signer, _chain, _evidence, _page,
)

if IMPORT_ERROR is None:
    from protos import celaut_pb2
    from src.reputation_system import fault_proofs, offchain_proof
    from src.reputation_system.reasons import Reason

SCORE = "src.reputation_system.interface.update_peer_reputation"


def _killed_with_mu(accused):
    rows = _chain("c", [(100, "start", None), (-80, "refund", {"lost": "father_gone"}),
                        (0, "stop", {"reason": "process_lost", "leftover": 80})])
    return _evidence(Reason.KILLED_WITH_MU, accused.peer_id, [_page(accused, "c", rows)])


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class AccusedGuardTests(_Db, unittest.TestCase):

    def setUp(self):
        _Db.setUp(self)
        self.me = _Signer()
        self.me.__enter__()
        self.addCleanup(self.me.__exit__)
        self.acc = _Signer()
        self.add_peer(self.acc.peer_id)
        self.known = {self.acc.peer_id}
        self.evidence = _killed_with_mu(self.acc)

    def test_an_accused_that_is_none_or_empty_scores_nothing(self):
        for accused in (None, "", b"", 0):
            with self.subTest(accused=accused), patch(SCORE) as score:
                self.assertFalse(offchain_proof.apply_evidence(
                    self.evidence, self.me.peer_id, self.known, accused=accused))
                score.assert_not_called()

    def test_another_accused_scores_nothing(self):
        with patch(SCORE) as score:
            self.assertFalse(offchain_proof.apply_evidence(
                self.evidence, self.me.peer_id, self.known, accused=_Signer().peer_id))
            score.assert_not_called()

    def test_the_accused_of_the_opinion_scores_once_in_any_case_of_letters(self):
        with patch(SCORE) as score:
            self.assertTrue(offchain_proof.apply_evidence(
                self.evidence, self.me.peer_id, self.known, accused=self.acc.peer_id.upper()))
            self.assertEqual(score.call_count, 1)

    def test_an_opinion_with_no_object_scores_nothing(self):
        opinion = celaut_pb2.ReputationOpinion(content=self.evidence.SerializeToString())
        with patch(SCORE) as score:
            self.assertFalse(offchain_proof.apply_fault_report(
                opinion, self.me.peer_id, self.known))
            score.assert_not_called()

    def test_no_accused_given_uses_the_one_that_the_evidence_proves(self):
        with patch(SCORE) as score:
            self.assertTrue(offchain_proof.apply_evidence(
                self.evidence, self.me.peer_id, self.known))
            self.assertEqual(score.call_count, 1)


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class RecordAndScoreTests(_Db, unittest.TestCase):

    def setUp(self):
        _Db.setUp(self)
        self.me = _Signer()
        self.me.__enter__()
        self.addCleanup(self.me.__exit__)
        self.acc = _Signer()
        self.add_peer(self.acc.peer_id)
        self.known = {self.acc.peer_id}
        self.evidence = _killed_with_mu(self.acc)

    def count(self, table):
        return self.connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]

    def test_a_score_that_raises_leaves_no_record(self):
        with patch(SCORE, side_effect=RuntimeError("database is locked")):
            with self.assertRaises(RuntimeError):
                offchain_proof.apply_evidence(self.evidence, self.me.peer_id, self.known)

        self.assertEqual(self.count("fault_evidence"), 0)
        self.assertEqual(self.count("fault_tombstones"), 0)

    def test_the_same_fault_is_scored_when_it_comes_again_after_a_failure(self):
        with patch(SCORE, side_effect=RuntimeError("database is locked")):
            with self.assertRaises(RuntimeError):
                offchain_proof.apply_evidence(self.evidence, self.me.peer_id, self.known)

        with patch(SCORE) as score:
            self.assertTrue(offchain_proof.apply_evidence(
                self.evidence, self.me.peer_id, self.known))
            self.assertFalse(offchain_proof.apply_evidence(
                self.evidence, self.me.peer_id, self.known))
            self.assertEqual(score.call_count, 1)

    def test_a_fault_that_scored_stays_recorded(self):
        with patch(SCORE):
            offchain_proof.apply_evidence(self.evidence, self.me.peer_id, self.known)

        self.assertEqual(self.count("fault_evidence"), 1)
        self.assertEqual(self.count("fault_tombstones"), 1)

    def test_a_fault_report_whose_score_raises_gives_false_and_leaves_no_record(self):
        opinion = celaut_pb2.ReputationOpinion(
            object=bytes.fromhex(self.acc.peer_id),
            content=self.evidence.SerializeToString())
        with patch(SCORE, side_effect=RuntimeError("boom")):
            self.assertFalse(
                offchain_proof.apply_fault_report(opinion, self.me.peer_id, self.known))
        self.assertEqual(self.count("fault_evidence"), 0)
        self.assertEqual(self.count("fault_tombstones"), 0)

    def test_a_score_that_returns_false_leaves_no_record(self):
        # This is how the score fails in the node: it logs the error and returns False.
        with patch(SCORE, return_value=False):
            self.assertFalse(offchain_proof.apply_evidence(
                self.evidence, self.me.peer_id, self.known))
        self.assertEqual(self.count("fault_evidence"), 0)
        self.assertEqual(self.count("fault_tombstones"), 0)
        with patch(SCORE, return_value=True) as score:
            self.assertTrue(offchain_proof.apply_evidence(
                self.evidence, self.me.peer_id, self.known))
            self.assertFalse(offchain_proof.apply_evidence(
                self.evidence, self.me.peer_id, self.known))
            self.assertEqual(score.call_count, 1)

    def test_a_database_error_in_the_real_score_leaves_no_record(self):
        from src.database.sql_connection import SQLConnection
        real = SQLConnection._execute2
        def failing(conn, sql, *a, **k):
            if "reputation" in str(sql).lower():
                raise RuntimeError("database is locked")
            return real(conn, sql, *a, **k)
        with patch.object(SQLConnection, "_execute2", failing):
            self.assertFalse(offchain_proof.apply_evidence(
                self.evidence, self.me.peer_id, self.known))
        self.assertEqual(self.count("fault_evidence"), 0)
        self.assertEqual(self.count("fault_tombstones"), 0)
        with patch(SCORE, return_value=True):
            self.assertTrue(offchain_proof.apply_evidence(
                self.evidence, self.me.peer_id, self.known))

    def test_a_score_that_returns_none_leaves_no_record_and_is_not_true(self):
        # None means that nothing was scored (the peer is gone). A real fault is not lost.
        with patch(SCORE, return_value=None):
            self.assertFalse(offchain_proof.apply_evidence(
                self.evidence, self.me.peer_id, self.known))
        self.assertEqual(self.count("fault_evidence"), 0)
        self.assertEqual(self.count("fault_tombstones"), 0)
        with patch(SCORE, return_value=True) as score:
            self.assertTrue(offchain_proof.apply_evidence(
                self.evidence, self.me.peer_id, self.known))
            self.assertEqual(score.call_count, 1)


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class IntegerTextTests(unittest.TestCase):

    def page_with(self, amount_text):
        acc = _Signer()
        rows = _chain("c", [(100, "start", None), (-10, "build", None)])
        rows[1].amount.n = amount_text
        return acc, _page(acc, "c", rows)

    def unreadable(self, text):
        _acc, page = self.page_with(text)
        return fault_proofs._numbers_unreadable(page)

    def test_ascii_digits_with_no_leading_zero_and_one_minus_are_readable(self):
        for text in ("0", "-10", "10", "9" * 40, "9" * 41, "9" * 5000):
            with self.subTest(text=text[:20]):
                self.assertFalse(self.unreadable(text))

    def test_everything_else_is_unreadable(self):
        for text in ("", " 5", "5 ", "1_0", "٣", "١٢", "5\n", "--5", "+", "1e3", "+5",
                     "-0", "007", "00", "0x10", "９", "５", "9" * 5000 + "x"):
            with self.subTest(text=text[:20]):
                self.assertTrue(self.unreadable(text))

    def test_a_valid_text_of_5000_digits_gives_no_fault_and_no_error(self):
        acc, page = self.page_with("9" * 5000)
        evidence = _evidence(Reason.STATEMENT_INCONSISTENT, acc.peer_id, [page])

        # The amount does not add up with the balance of the page: that is a fault of
        # the chain, and the long text does not stop the check.
        self.assertIsNotNone(fault_proofs.check(evidence))

    def test_a_non_ascii_digit_gives_no_fault_for_one_page_and_for_two(self):
        acc, page = self.page_with("١٠")
        _acc2, other = self.page_with("-10")
        for pages in ([page], [page, other]):
            with self.subTest(pages=len(pages)):
                self.assertIsNone(fault_proofs.check(
                    _evidence(Reason.STATEMENT_INCONSISTENT, acc.peer_id, pages)))


if __name__ == "__main__":
    unittest.main()
