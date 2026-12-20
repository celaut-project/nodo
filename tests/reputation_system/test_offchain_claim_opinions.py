"""Opinions about a pair of descriptor ids in an off-chain proof (#758): the types, the
reader of the object and the read in ``receive``."""
import unittest
from unittest.mock import patch

from tests.reputation_system.test_offchain_reputation import (
    IMPORT_ERROR, _Db, _Signer, _proof, _score,
)

if IMPORT_ERROR is None:
    from protos import celaut_pb2
    from src.reputation_system import offchain_proof
    from src.reputation_system.contracts.ergo import opinion_types

HASH = "0" * 64
A = f"{HASH}:{'a' * 64}"
B = f"{HASH}:{'b' * 64}"
C = f"{HASH}:{'c' * 64}"


def _claim(type_name, first, second, amount=1, positive=True, content=b""):
    return celaut_pb2.ReputationOpinion(
        type=opinion_types.descriptor_of(type_name), object=f"{first},{second}".encode(),
        amount=amount, positive=positive, content=content)


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class TypeTests(unittest.TestCase):

    def test_the_types_have_an_r4_and_a_pair_object(self):
        for name in (opinion_types.DESCRIPTOR_SYNONYM, opinion_types.DESCRIPTOR_SUBSET):
            self.assertEqual(opinion_types.type_of(opinion_types.r4_of(name)), name)
            self.assertIn(name, opinion_types.PAIR_OBJECT_TYPES)

    def test_type_name_of_knows_the_two_types(self):
        for name in (offchain_proof.SYNONYM_TYPE, offchain_proof.SUBSET_TYPE):
            self.assertEqual(offchain_proof.type_name_of(opinion_types.descriptor_of(name)), name)
        self.assertEqual(offchain_proof.type_name_of(offchain_proof.node_type()),
                         offchain_proof.NODE_TYPE)


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class ObjectTests(unittest.TestCase):

    def test_a_synonym_has_the_ids_sorted(self):
        self.assertEqual(offchain_proof.claim_object(f"{A},{B}".encode(), "descriptor-synonym"), (A, B))
        self.assertIsNone(offchain_proof.claim_object(f"{B},{A}".encode(), "descriptor-synonym"))

    def test_a_subset_keeps_the_order_of_the_object(self):
        self.assertEqual(offchain_proof.claim_object(f"{B},{A}".encode(), "descriptor-subset"), (B, A))

    def test_the_object_must_be_exact(self):
        read = lambda raw: offchain_proof.claim_object(raw, "descriptor-subset")
        self.assertIsNone(read(A.encode()))
        self.assertIsNone(read(f"{A},{A}".encode()))
        self.assertIsNone(read(f"{A},{B},{C}".encode()))
        self.assertIsNone(read(f"{A},{B}\n".encode()))
        self.assertIsNone(read(f"{A}, {B}".encode()))
        self.assertIsNone(read(f"{A},{B.upper()}".encode()))
        self.assertIsNone(read(f"{A},{'1' * 64}:{'b' * 64}".encode()))
        self.assertIsNone(read(b"\xff,\xfe"))
        self.assertIsNone(read(b""))


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class ReaderTests(unittest.TestCase):

    def setUp(self):
        self.publisher = _Signer()

    def test_claim_opinions_read_the_two_types_and_skip_the_rest(self):
        kept = _proof(self.publisher, [
            _claim("descriptor-synonym", A, B, 3, content=b"from=x"),
            _claim("descriptor-subset", C, A, 2, positive=False),
            _claim("descriptor-subset", B, A, 0),
            _claim("descriptor-synonym", B, A),
            _score("ab" * 32, 5)])
        found = offchain_proof.claim_opinions(kept)
        self.assertEqual(found, [
            offchain_proof.ClaimOpinion("descriptor-synonym", A, B, True, 3, b"from=x"),
            offchain_proof.ClaimOpinion("descriptor-subset", C, A, False, 2, b"")])
        self.assertEqual(offchain_proof.scores(kept), {"ab" * 32: (5, True)})

    def test_an_opinion_with_no_local_formal_is_dropped(self):
        kept = _proof(self.publisher, [
            _claim("descriptor-synonym", A, B), _claim("descriptor-subset", C, B)])
        self.assertEqual([(c.first, c.second) for c in
                          offchain_proof.local_claim_opinions(kept, {A})], [(A, B)])
        self.assertEqual([(c.first, c.second) for c in
                          offchain_proof.local_claim_opinions(kept, {B})], [(A, B), (C, B)])
        self.assertEqual(offchain_proof.local_claim_opinions(kept, {"x"}), [])

    def test_the_catalogue_is_read_only_when_the_proof_has_a_claim(self):
        kept = _proof(self.publisher, [_score("ab" * 32, 5)])
        with patch.object(offchain_proof, "local_formal_ids") as read:
            self.assertEqual(offchain_proof.local_claim_opinions(kept), [])
        read.assert_not_called()

    def test_local_formal_ids_has_the_id_of_a_formal_of_the_catalogue(self):
        from src.utils import descriptor_file
        self.assertIn(descriptor_file.file_id("opinion_types/celaut-node.descriptor"),
                      offchain_proof.local_formal_ids())


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class ReceiveClaimTests(_Db, unittest.TestCase):

    def setUp(self):
        _Db.setUp(self)
        self.me = _Signer()
        self.me.__enter__()
        self.addCleanup(self.me.__exit__)
        self.publisher = _Signer()

    def _signed(self, opinions):
        self.me.__exit__()
        try:
            return _proof(self.publisher, opinions)
        finally:
            self.me.__enter__()

    def _receive(self, opinions, local):
        proof = self._signed(opinions)
        with patch.object(offchain_proof, "local_formal_ids", return_value=local), \
                patch.object(offchain_proof, "note_claims") as note:
            result = offchain_proof.receive(proof.signed.SerializeToString())
        return result, note

    def test_receive_reads_the_claims_when_the_publisher_is_not_a_peer(self):
        result, note = self._receive([_claim("descriptor-synonym", A, B)], {A})
        self.assertIsNone(result)
        self.assertEqual(self.sql.get_offchain_proofs(), [])
        note.assert_called_once()
        self.assertEqual([(c.first, c.second) for c in note.call_args[0][1]], [(A, B)])

    def test_receive_reads_the_claims_of_a_peer_and_keeps_the_proof(self):
        self.add_peer(self.publisher.peer_id)
        result, note = self._receive([_claim("descriptor-subset", A, B)], {B})
        self.assertIsNone(result)
        self.assertEqual(len(self.sql.get_offchain_proofs()), 1)
        note.assert_called_once()

    def test_receive_drops_a_claim_with_no_local_formal(self):
        _, note = self._receive([_claim("descriptor-synonym", A, B)], {C})
        note.assert_not_called()

    def test_a_claim_that_fails_does_not_refuse_the_proof(self):
        self.add_peer(self.publisher.peer_id)
        proof = self._signed([_claim("descriptor-synonym", A, B)])
        with patch.object(offchain_proof, "local_formal_ids", return_value={A}), \
                patch.object(offchain_proof, "note_claims", side_effect=RuntimeError("x")):
            self.assertIsNone(offchain_proof.receive(proof.signed.SerializeToString()))
        self.assertEqual(len(self.sql.get_offchain_proofs()), 1)


if __name__ == "__main__":
    unittest.main()
