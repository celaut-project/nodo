"""The bibliography of a receipt, a statement and a FaultEvidence: the rule of the reader.

The writer chooses the entries and the order of ``Signed.Body.bibliography`` (REASON 2.9).
Each descriptor in the body holds a formal that is a list of parts, and a ``ref`` part is
an index into this bibliography. So the reader needs the bibliography to compare the
context with the schema that it knows. ``signed.open_signed`` refuses a body whose
bibliography is missing or wrong: a reference without an entry, a cycle, or a formal that
is not in normal form. A body with the complete bibliography opens.

The bibliography is in the signed bytes. So the signature, the digest of a receipt
(``execution_receipt.receipt_digest``, that the ledger keeps in the cause of a movement)
and the digest of a FaultEvidence (``fault_proofs.digest``) are over the bibliography that
the writer put in the body. A copy whose bibliography was removed after the signature does
not verify. A copy that the signer signed again with a wrong bibliography verifies, but the
reader refuses it. In both cases the reader gets the result that it gets for each body that
does not open: a problem of the receipt, no statement, no proven fault. Nothing raises, and
nothing is accepted.
"""
import hashlib
import time
import unittest

from tests.config_bootstrap import load_example_config

load_example_config()

from cryptography.hazmat.primitives.asymmetric import ed25519  # noqa: E402
from protos import celaut_pb2  # noqa: E402
from src.identity import execution_receipt as er  # noqa: E402
from src.identity import node_identity  # noqa: E402
from src.identity import receipt_statement as rs  # noqa: E402
from src.identity import signed as signed_mod  # noqa: E402
from src.identity import statement_signature  # noqa: E402
from src.reputation_system import fault_proofs  # noqa: E402
from src.reputation_system.reasons import Reason  # noqa: E402
from tests.reputation_system.test_offchain_reputation import (  # noqa: E402
    _Signer, _chain, _evidence, _page,
)
from tests.test_receipt_statement import Row  # noqa: E402


def _bibliography_of(signed: celaut_pb2.Signed) -> list:
    """The complete bibliography that the writer put in the body of ``signed``."""
    return list(celaut_pb2.Signed.Body.FromString(signed.body).bibliography)


def _short(signed: celaut_pb2.Signed) -> list:
    """The bibliography of ``signed`` without its last entry. The last entry is the root of
    the graph, so a reference of the body points to a missing entry."""
    return _bibliography_of(signed)[:-1]


def _signed_with(signed: celaut_pb2.Signed, key: ed25519.Ed25519PrivateKey,
                 bibliography) -> celaut_pb2.Signed:
    """``signed`` with ``bibliography`` in its body, signed again by ``key``."""
    body = celaut_pb2.Signed.Body.FromString(signed.body)
    del body.bibliography[:]
    body.bibliography.extend(bibliography)
    data = body.SerializeToString()
    return celaut_pb2.Signed(body=data, signature=key.sign(data))


def _bibliography_removed(signed: celaut_pb2.Signed) -> celaut_pb2.Signed:
    """``signed`` with no bibliography in its body and the same signature: a copy that a
    party removed the bibliography from after the signature."""
    body = celaut_pb2.Signed.Body.FromString(signed.body)
    del body.bibliography[:]
    return celaut_pb2.Signed(body=body.SerializeToString(), signature=signed.signature)


def _entries(signed: celaut_pb2.Signed) -> int:
    return len(celaut_pb2.Signed.Body.FromString(signed.body).bibliography)


def _wrong_versions(signed: celaut_pb2.Signed, key) -> dict:
    """Copies of ``signed`` that the signer signed again with a bibliography that is wrong."""
    return {"empty": _signed_with(signed, key, []),
            "short": _signed_with(signed, key, _short(signed))}


class ReceiptBibliography(unittest.TestCase):

    def setUp(self):
        self.key = ed25519.Ed25519PrivateKey.generate()
        self.peer_id = self.key.public_key().public_bytes_raw().hex()
        self.token = "token-of-the-instance"
        self.sign = er.key_signer(self.key)

    def receipts(self):
        start = er.start_receipt(
            self.token, celaut_pb2.Hash(type=b"\x12", value=b"\x01" * 32),
            {"A": b"1"}, 500, signer=self.sign, peer_id=self.peer_id).signed
        found = {er.START_TYPE: start}
        for plane, coverage, mode, kind in (
                (er.PLANE_TUNNEL, er.COVERAGE_CLIENT_TUNNEL, "", er.TUNNEL_TYPE),
                (er.PLANE_OBSERVE, er.COVERAGE_COUNTERS, "conntrack", er.OBSERVE_TYPE)):
            stream = er.ReceiptChain(self.token, plane, coverage, port=80, signer=self.sign,
                                     peer_id=self.peer_id, session=bytes.fromhex("ab" * 16),
                                     capture_mode=mode)
            stream.record(er.DIRECTION_IN, b"ping")
            stream.record(er.DIRECTION_OUT, b"pong")
            found[kind] = stream.checkpoint(mu_charged=15, final=True)
        return found

    def test_a_receipt_with_the_complete_bibliography_is_valid_and_a_wrong_one_is_not(self):
        for kind, receipt in self.receipts().items():
            with self.subTest(kind=kind):
                self.assertGreater(_entries(receipt), 0)
                self.assertEqual(er.problems(receipt, peer_id=self.peer_id), [])
                for name, wrong in _wrong_versions(receipt, self.key).items():
                    with self.subTest(kind=kind, bibliography=name):
                        self.assertNotEqual(er.problems(wrong, peer_id=self.peer_id), [])

    def test_the_digest_of_a_receipt_needs_its_whole_bibliography(self):
        for kind, receipt in self.receipts().items():
            removed = _bibliography_removed(receipt)
            with self.subTest(kind=kind):
                self.assertEqual(er.receipt_digest(receipt),
                                 hashlib.blake2b(receipt.body, digest_size=32).hexdigest())
                self.assertNotEqual(er.receipt_digest(removed), er.receipt_digest(receipt))
                # The context has references. With no bibliography they are out of range,
                # so the reader does not take the body as a receipt.
                self.assertEqual(
                    er.problems(removed, peer_id=self.peer_id),
                    ["not a Signed StartReceipt, TunnelCheckpoint or ObserveCheckpoint"])

    def test_a_close_anchored_by_its_digest_agrees_only_with_its_whole_bibliography(self):
        close = self.receipts()[er.TUNNEL_TYPE]
        name = er.execution_name(self.token, self.peer_id)
        now = int(time.time())

        def rows(signed):
            return [Row(1, now, -15, "tunnel", {"execution_name": name, "session": "ab" * 16,
                                              "open": True}),
                    Row(2, now, 0, "tunnel", {"execution_name": name, "session": "ab" * 16,
                                            "close": True, "mu_charged": "15",
                                            "receipt_digest": er.receipt_digest(signed)})]
        self.assertEqual(rs.check([close], rows(close), peer_id=self.peer_id)["findings"], [])
        removed = _bibliography_removed(close)
        self.assertNotEqual(
            rs.check([removed], rows(close), peer_id=self.peer_id)["findings"], [])


class StatementBibliography(unittest.TestCase):

    def setUp(self):
        self.peer = _Signer()
        self.key = node_identity._cached_keypair(self.peer.mnemonic)[1]
        self.page = _page(self.peer, "c", _chain("c", [(100, "start", None),
                                                       (-10, "build", None)]))
        self.signed = statement_signature.signed_of(self.page)

    def assert_is_page(self, opened):
        """``opened`` is the page. Its descriptors hold references of the body, so the
        test does not compare them with the descriptors of the page in catalog form."""
        self.assertIsNotNone(opened)
        self.assertEqual(opened.account_ref, self.page.account_ref)
        self.assertEqual((opened.from_seq, opened.to_seq, opened.head_seq),
                         (self.page.from_seq, self.page.to_seq, self.page.head_seq))
        self.assertEqual(len(opened.movements), len(self.page.movements))

    def test_a_page_with_the_complete_bibliography_opens(self):
        self.assertGreater(_entries(self.signed), 0)
        self.assert_is_page(statement_signature.open_statement(self.signed, self.peer.peer_id))
        again = _signed_with(self.signed, self.key, _bibliography_of(self.signed))
        self.assert_is_page(statement_signature.open_statement(again, self.peer.peer_id))

    def test_a_page_with_a_missing_or_wrong_bibliography_is_refused(self):
        for name, wrong in _wrong_versions(self.signed, self.key).items():
            with self.subTest(bibliography=name):
                # The signer signed the wrong body, so only the reader of the
                # bibliography refuses it.
                self.assertIsNone(statement_signature.open_statement(
                    wrong, self.peer.peer_id))
                self.assertFalse(statement_signature.verify(wrong, self.peer.peer_id))

    def test_a_page_whose_bibliography_was_removed_after_the_signature_does_not_open(self):
        removed = _bibliography_removed(self.signed)
        self.assertIsNone(statement_signature.open_statement(removed, self.peer.peer_id))
        self.assertFalse(statement_signature.verify(removed, self.peer.peer_id))


class FaultEvidenceBibliography(unittest.TestCase):

    def setUp(self):
        self.peer = _Signer()
        self.key = node_identity._cached_keypair(self.peer.mnemonic)[1]
        movements = _chain("c", [(100, "start", None), (-10, "build", None)])
        movements[1].balance_after.n = "95"  # 100 - 10 is not 95
        page = _page(self.peer, "c", movements)
        self.evidence = _evidence(Reason.STATEMENT_INCONSISTENT, self.peer.peer_id, [page])
        self.signed = self.evidence.evidence[0]

    def with_page(self, signed):
        evidence = celaut_pb2.FaultEvidence()
        evidence.CopyFrom(self.evidence)
        del evidence.evidence[:]
        evidence.evidence.append(signed)
        return evidence

    def test_the_complete_bibliography_proves_the_fault(self):
        self.assertGreater(_entries(self.signed), 0)
        proven = fault_proofs.check(self.evidence)
        self.assertIsNotNone(proven)
        self.assertEqual(proven.reason, Reason.STATEMENT_INCONSISTENT)
        self.assertEqual(proven.accused, self.peer.peer_id)
        self.assertEqual(fault_proofs.digest(self.evidence),
                         fault_proofs.digest(celaut_pb2.FaultEvidence.FromString(
                             self.evidence.SerializeToString())))

    def test_evidence_with_a_missing_or_wrong_bibliography_proves_nothing(self):
        for name, wrong in _wrong_versions(self.signed, self.key).items():
            with self.subTest(bibliography=name):
                evidence = self.with_page(wrong)
                self.assertIsNone(fault_proofs.check(evidence))
                self.assertNotEqual(fault_proofs.digest(evidence),
                                    fault_proofs.digest(self.evidence))

    def test_evidence_whose_bibliography_was_removed_proves_nothing(self):
        removed = self.with_page(_bibliography_removed(self.signed))
        self.assertIsNone(fault_proofs.check(removed))
        self.assertNotEqual(fault_proofs.digest(removed), fault_proofs.digest(self.evidence))


if __name__ == "__main__":
    unittest.main()
