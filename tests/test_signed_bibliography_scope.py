"""The bibliography of a receipt, a statement and a FaultEvidence: the rule of the Peer.

The writer selects the entries of ``Signed.Body.bibliography`` (REASON 2.9). nodo writes
the descriptors that the formals name and leaves out the documents: the message names
them by their ids (``signed.signed_bibliography``), as a signed ``Peer`` does (#702). A
reader does not read the bibliography, so it accepts a body with the complete
bibliography and a body with no bibliography (``signed.open_signed``).

The bibliography is in the signed bytes. So the signature, the digest of a receipt
(``execution_receipt.receipt_digest``, that the ledger keeps in the cause of a movement)
and the digest of a FaultEvidence (``fault_proofs.digest``) are over the bibliography that
the writer put in the body. A reader must have all of it to calculate them. A copy whose
bibliography was removed after the signature does not verify, and the reader gets the
result that it gets for each body that does not verify: a problem of the receipt, no
statement, no proven fault. Nothing raises, and nothing is accepted.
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
from src.utils import descriptor_file  # noqa: E402
from tests.reputation_system.test_offchain_reputation import (  # noqa: E402
    _Signer, _chain, _evidence, _page,
)
from tests.test_receipt_statement import Row  # noqa: E402


def _complete_bibliography(signed: celaut_pb2.Signed, cls) -> list:
    """Each descriptor that the formals of the body name, with the documents: the formals
    of ``signed.body_for`` (context, scheme, each ``Descriptor`` in the content)."""
    body = celaut_pb2.Signed.Body.FromString(signed.body)
    formals = [bytes(body.context.formal), bytes(body.scheme.formal)]
    formals.extend(bytes(d.formal) for d in signed_mod.descriptors_in(
        cls.FromString(body.content)) if d.formal)
    return descriptor_file.bibliography_messages(formals, documents=True, strict=False)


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

    def test_each_receipt_with_the_complete_or_no_bibliography_is_valid(self):
        for kind, receipt in self.receipts().items():
            cls = er._CLASSES[kind]
            complete = _signed_with(receipt, self.key, _complete_bibliography(receipt, cls))
            empty = _signed_with(receipt, self.key, [])
            with self.subTest(kind=kind):
                self.assertGreater(_entries(complete), _entries(receipt))
                self.assertEqual(_entries(empty), 0)
                self.assertEqual(er.problems(receipt, peer_id=self.peer_id), [])
                self.assertEqual(er.problems(complete, peer_id=self.peer_id), [])
                self.assertEqual(er.problems(empty, peer_id=self.peer_id), [])

    def test_the_digest_of_a_receipt_needs_its_whole_bibliography(self):
        for kind, receipt in self.receipts().items():
            complete = _signed_with(receipt, self.key,
                                    _complete_bibliography(receipt, er._CLASSES[kind]))
            removed = _bibliography_removed(complete)
            with self.subTest(kind=kind):
                self.assertEqual(er.receipt_digest(complete),
                                 hashlib.blake2b(complete.body, digest_size=32).hexdigest())
                self.assertNotEqual(er.receipt_digest(removed), er.receipt_digest(complete))
                self.assertEqual(er.problems(removed, peer_id=self.peer_id),
                                 ["the signature does not verify"])

    def test_a_close_anchored_by_its_digest_agrees_only_with_its_whole_bibliography(self):
        close = self.receipts()[er.TUNNEL_TYPE]
        name = er.execution_name(self.token, self.peer_id)
        now = int(time.time())
        for bibliography in ([], _complete_bibliography(close, celaut_pb2.TunnelCheckpoint)):
            signed = _signed_with(close, self.key, bibliography)
            rows = [Row(1, now, -15, "tunnel", {"execution_name": name, "session": "ab" * 16,
                                              "open": True}),
                    Row(2, now, 0, "tunnel", {"execution_name": name, "session": "ab" * 16,
                                            "close": True, "mu_charged": "15",
                                            "receipt_digest": er.receipt_digest(signed)})]
            with self.subTest(entries=len(bibliography)):
                self.assertEqual(rs.check([signed], rows, peer_id=self.peer_id)["findings"],
                                 [])
                if bibliography:
                    report = rs.check([_bibliography_removed(signed)], rows,
                                      peer_id=self.peer_id)
                    self.assertNotEqual(report["findings"], [])


class StatementBibliography(unittest.TestCase):

    def setUp(self):
        self.peer = _Signer()
        self.key = node_identity._cached_keypair(self.peer.mnemonic)[1]
        self.page = _page(self.peer, "c", _chain("c", [(100, "start", None),
                                                       (-10, "build", None)]))
        self.signed = statement_signature.signed_of(self.page)

    def test_a_page_with_the_complete_or_no_bibliography_opens(self):
        complete = _signed_with(self.signed, self.key, _complete_bibliography(
            self.signed, celaut_pb2.BalanceStatement))
        empty = _signed_with(self.signed, self.key, [])
        self.assertGreater(_entries(complete), _entries(self.signed))
        for signed in (self.signed, complete, empty):
            with self.subTest(entries=_entries(signed)):
                self.assertEqual(statement_signature.open_statement(signed, self.peer.peer_id),
                                 self.page)

    def test_a_page_whose_bibliography_was_removed_does_not_open(self):
        complete = _signed_with(self.signed, self.key, _complete_bibliography(
            self.signed, celaut_pb2.BalanceStatement))
        for signed in (self.signed, complete):
            with self.subTest(entries=_entries(signed)):
                removed = _bibliography_removed(signed)
                self.assertIsNone(statement_signature.open_statement(
                    removed, self.peer.peer_id))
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

    def test_the_complete_or_no_bibliography_proves_the_fault(self):
        complete = self.with_page(_signed_with(self.signed, self.key, _complete_bibliography(
            self.signed, celaut_pb2.BalanceStatement)))
        empty = self.with_page(_signed_with(self.signed, self.key, []))
        for evidence in (self.evidence, complete, empty):
            with self.subTest(entries=_entries(evidence.evidence[0])):
                proven = fault_proofs.check(evidence)
                self.assertIsNotNone(proven)
                self.assertEqual(proven.reason, Reason.STATEMENT_INCONSISTENT)
                self.assertEqual(proven.accused, self.peer.peer_id)
        self.assertEqual(fault_proofs.digest(complete),
                         fault_proofs.digest(celaut_pb2.FaultEvidence.FromString(
                             complete.SerializeToString())))

    def test_evidence_whose_bibliography_was_removed_proves_nothing(self):
        complete = self.with_page(_signed_with(self.signed, self.key, _complete_bibliography(
            self.signed, celaut_pb2.BalanceStatement)))
        for evidence in (self.evidence, complete):
            with self.subTest(entries=_entries(evidence.evidence[0])):
                removed = self.with_page(_bibliography_removed(evidence.evidence[0]))
                self.assertIsNone(fault_proofs.check(removed))
                self.assertNotEqual(fault_proofs.digest(removed), fault_proofs.digest(evidence))


if __name__ == "__main__":
    unittest.main()
