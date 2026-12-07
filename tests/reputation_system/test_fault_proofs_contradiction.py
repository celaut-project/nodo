"""``statement_contradicts_receipt`` proves a fault only from what the descriptor names (#704).

Only a start amount, a session total and a session that is below its checkpoint count.
A session is judged only when the pages show all its charges up to its last receipt.
"""
import unittest

from tests.reputation_system.test_offchain_reputation import (
    IMPORT_ERROR, NOW, _Signer, _chain, _evidence, _page,
)

if IMPORT_ERROR is None:
    from src.identity import execution_receipt as er
    from src.identity.node_identity import _cached_keypair
    from src.reputation_system import fault_proofs
    from src.reputation_system.reasons import Reason

REF = "ab" * 32
SESSION = bytes(range(16))
ACCOUNT = "c"


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class ContradictionTests(unittest.TestCase):

    def setUp(self):
        self.node = _Signer()
        self.token = er.EXECUTION_REF_PREFIX + REF
        self.name = er.execution_name_by_ref(REF, self.node.peer_id)
        # The module of the receipts keeps the first key of the process, so each node
        # signs with its own key here.
        self.sign = er.key_signer(_cached_keypair(self.node.mnemonic)[1])
        self.cause = {"execution_name": self.name, "session": SESSION.hex()}

    def rows(self, start=100, charges=(10, 5), anchor=None, start_detail=None):
        """Movements: the start, the opening charge, more charges, and an optional anchor."""
        rows = [(start, "start", {"execution_name": self.name, **(start_detail or {})}),
                (-charges[0], "tunnel", {**self.cause, "open": True})]
        rows += [(-mu, "tunnel", {**self.cause, "bytes": "1"}) for mu in charges[1:]]
        if anchor is not None:
            rows.append((0, "tunnel", {**self.cause, "close": True, **anchor}))
        return _chain(ACCOUNT, rows)

    def page(self, movements, ts=NOW, head=None):
        return _page(self.node, ACCOUNT, movements, ts=ts, instance_ref=REF, head=head)

    def checkpoint(self, mu, final, ts=NOW - 100, plane=er.PLANE_TUNNEL):
        chain = er.ReceiptChain(
            self.token, plane,
            er.COVERAGE_CLIENT_TUNNEL if plane == er.PLANE_TUNNEL else er.COVERAGE_TAP,
            port=80, signer=self.sign, peer_id=self.node.peer_id,
            session=SESSION, clock=lambda: ts)
        chain.record(er.DIRECTION_IN, b"ping")
        return chain.checkpoint(mu_charged=mu, final=final)

    def start_receipt(self, mu):
        return er.start_receipt(
            self.token, er.as_hash("11" * 32), {}, mu, signer=self.sign,
            peer_id=self.node.peer_id, ts=NOW - 900).signed

    def check(self, pages, receipts):
        return fault_proofs.check(_evidence(
            Reason.STATEMENT_CONTRADICTS_RECEIPT, self.node.peer_id, pages, receipts))

    def test_a_close_that_does_not_match_the_rows_is_a_fault(self):
        proven = self.check([self.page(self.rows())], [self.checkpoint(99, True)])
        self.assertIsNotNone(proven)
        self.assertIn("session_total", proven.problem)

    def test_a_close_that_matches_the_rows_is_no_fault(self):
        self.assertIsNone(self.check([self.page(self.rows())], [self.checkpoint(15, True)]))

    def test_a_checkpoint_above_the_rows_is_a_fault(self):
        proven = self.check([self.page(self.rows())], [self.checkpoint(99, False)])
        self.assertIn("session_below_checkpoint", proven.problem)

    def test_a_start_amount_that_differs_is_a_fault(self):
        proven = self.check([self.page(self.rows())], [self.start_receipt(90)])
        self.assertIn("start_amount", proven.problem)

    def test_an_old_page_and_a_later_checkpoint_are_no_fault(self):
        # The node charged more after the page: the checkpoint is later than the page.
        page = self.page(self.rows(), ts=NOW - 200)
        self.assertIsNone(self.check([page], [self.checkpoint(30, False, ts=NOW - 100)]))
        self.assertIsNone(self.check([page], [self.checkpoint(30, True, ts=NOW - 100)]))

    def test_pages_with_a_gap_are_no_fault(self):
        rows = self.rows(charges=(10, 5, 5))  # seqs 1 to 4
        gap = [self.page(rows[:2]), self.page(rows[3:])]
        whole = [self.page(rows[:2]), self.page(rows[2:])]
        receipts = [self.checkpoint(99, True)]
        self.assertIsNone(self.check(gap, receipts))
        self.assertIsNotNone(self.check(whole, receipts))

    def test_a_session_with_no_opening_charge_is_no_fault(self):
        rows = self.rows(charges=(10, 5, 5))
        self.assertIsNone(self.check([self.page(rows[:1] + rows[2:])],
                                     [self.checkpoint(99, True)]))

    def test_an_observe_checkpoint_gives_no_fault(self):
        receipts = [self.start_receipt(90), self.checkpoint(1, False, plane=er.PLANE_OBSERVE)]
        self.assertIsNone(self.check([self.page(self.rows())], receipts))

    def test_the_findings_about_anchors_and_digests_are_no_proof(self):
        close = self.checkpoint(15, True)
        digest = er.receipt_digest(close)
        for anchor in ({"receipt_digest": "00" * 32, "mu_charged": "15"},
                       {"receipt_digest": digest, "mu_charged": "14"}):
            self.assertIsNone(self.check([self.page(self.rows(anchor=anchor))], [close]))
        # No anchor, and the account went on long after the close.
        self.assertIsNone(self.check([self.page(self.rows(), ts=NOW)], [
            self.checkpoint(15, True, ts=NOW - 500)]))
        # A start row that holds the digest of another receipt, with the right amount.
        start = self.start_receipt(100)
        rows = self.rows(start_detail={"receipt_digest": "00" * 32})
        self.assertIsNone(self.check([self.page(rows)], [start]))


    def test_a_key_counts_when_it_is_present_whatever_its_value(self):
        # The formal says "the value has the key close" (or open): presence, not truth.
        # A value of "", "0" or "1" gives the same reading.
        for key in ("close", "open"):
            for value in ("", "0", "1"):
                rows = [(100, "start", {"execution_name": self.name}),
                        (-10, "tunnel", {**self.cause, "open": True}),
                        (-5, "tunnel", {**self.cause, "bytes": "1", key: value})]
                page = self.page(_chain(ACCOUNT, rows))
                readings = {mu: self.check([page], [self.checkpoint(mu, True)]) is not None
                            for mu in (10, 15)}
                if key == "close":
                    # the second row closes: the charges are 10, a receipt of 15 lies
                    self.assertEqual(readings, {10: False, 15: True}, (key, value))
                else:
                    # the second row is a charge too: the charges are 15, a receipt of 10 lies
                    self.assertEqual(readings, {10: True, 15: False}, (key, value))


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class ReasonFileTests(unittest.TestCase):

    def test_each_provable_reason_has_a_file_that_it_reads_back(self):
        for reason in fault_proofs.PROVABLE:
            descriptor = fault_proofs.reason_descriptor(reason)
            self.assertTrue(descriptor.formal, reason)
            self.assertEqual(fault_proofs.reason_of(descriptor), reason)


if __name__ == "__main__":
    unittest.main()
