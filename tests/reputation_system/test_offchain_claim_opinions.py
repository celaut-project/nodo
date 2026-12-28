"""Opinions about a pair of descriptor ids in an off-chain proof (#758): the types, the
reader of the object and the read in ``receive``."""
import unittest
from unittest.mock import patch

from tests.reputation_system.test_offchain_reputation import (
    IMPORT_ERROR, _Db, _Signer, _proof, _score,
)

if IMPORT_ERROR is None:
    from protos import celaut_pb2
    from src.reputation_system import offchain_indexer, offchain_proof
    from src.utils import formal_parts
    from src.reputation_system.contracts.ergo import opinion_types
    from src.utils import descriptor_claims as dc, descriptor_file
    from tests.reputation_system.claim_objects import descriptor, key, pair

    A, B, C = key("a"), key("b"), key("c")
    NAMES = {A: "a", B: "b", C: "c"}


def _claim(type_name, first, second, amount=1, positive=True, content=b""):
    return celaut_pb2.ReputationOpinion(
        type=opinion_types.descriptor_of(type_name), object=pair(NAMES[first], NAMES[second]),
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

    def test_the_object_gives_the_two_local_hashes_in_its_order(self):
        self.assertEqual(offchain_proof.claim_object(pair("a", "b"), []), (A, B))
        self.assertEqual(offchain_proof.claim_object(pair("b", "a"), []), (B, A))

    def test_the_object_must_follow_the_rule(self):
        def read(first, second, bibliography=()):
            data = celaut_pb2.DescriptorPair(first=first, second=second).SerializeToString()
            return offchain_proof.claim_object(data, list(bibliography))

        good = descriptor("a")
        ref = celaut_pb2.Descriptor(parts=[celaut_pb2.Descriptor.Part(ref=0)])
        self.assertIsNone(read(good, good))                          # equal by structure
        self.assertIsNone(read(good, celaut_pb2.Descriptor()))       # no part
        self.assertIsNone(read(good, ref))                           # a ref out of range
        self.assertIsNotNone(read(good, ref, [descriptor("b")]))
        self.assertIsNone(offchain_proof.claim_object(b"\xff\xfe", []))
        self.assertIsNone(offchain_proof.claim_object(b"", []))


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class SignedClaimTests(_Db, unittest.TestCase):
    """A claim with descriptors of the catalogue, written and read as a ``Signed`` (#791)."""

    def setUp(self):
        _Db.setUp(self)
        self.publisher = _Signer()
        dc._WAITING.clear()
        self.addCleanup(dc._WAITING.clear)

    def load(self, name):
        return descriptor_file.load_message(f"protocols/address/{name}.descriptor")

    def hash_of(self, name):
        return descriptor_file.file_hash(f"protocols/address/{name}.descriptor")

    def signed(self, type_name, first, second, content=b""):
        opinion = celaut_pb2.ReputationOpinion(
            type=opinion_types.descriptor_of(type_name),
            object=celaut_pb2.DescriptorPair(first=first, second=second).SerializeToString(),
            content=content, amount=1, positive=True)
        kept = _proof(self.publisher, [opinion])
        return offchain_proof.read(kept.signed.SerializeToString(), verify=True)

    def test_a_reader_with_no_catalogue_reads_the_claim_from_the_signed(self):
        # http2 names other descriptors: the writer must give them entries.
        kept = self.signed("descriptor-subset", self.load("tcp"), self.load("http2"))
        opinion = kept.opinions[0]
        with patch.object(descriptor_file, "catalog_view",
                          side_effect=AssertionError("the reader read the catalogue")):
            found = offchain_proof.claim_object(opinion.object, kept.bibliography)
        self.assertEqual(found, (self.hash_of("tcp"), self.hash_of("http2")))

    def test_a_derivation_in_a_signed_is_read_with_the_bibliography_of_the_signed(self):
        view = descriptor_file.catalog_view()

        def on(name):
            """``on=`` and a reference to the file of the protocol ``name``."""
            index = view.index_of(descriptor_file.file_id(
                f"protocols/address/{name}.descriptor"))
            return celaut_pb2.Descriptor(parts=[
                celaut_pb2.Descriptor.Part(text=b"on="), celaut_pb2.Descriptor.Part(ref=index)])

        content = celaut_pb2.DescriptorDerivation(pairs=[celaut_pb2.DescriptorPair(
            first=self.load("tcp"), second=self.load("udp"))]).SerializeToString()
        kept = self.signed("descriptor-synonym", on("tcp"), on("udp"), content)
        opinion = kept.opinions[0]
        claim = celaut_pb2.DescriptorPair.FromString(opinion.object)
        local = {offchain_proof.claim_object(opinion.object, kept.bibliography)[1]}
        self.assertEqual(dc.verify_derivation(
            claim, opinion.content, kept.bibliography, local, sql=self.sql), dc.WAITING)
        dc.add_claim(self.hash_of("tcp"), self.hash_of("udp"), dc.EQUAL, dc.OPERATOR,
                     sql=self.sql)
        self.assertEqual(dc.waiting_claims(), [])
        self.assertEqual(len(self.sql.list_descriptor_claims()), 1 + 3)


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
        self.assertEqual(list(self.sql.get_offchain_proofs()), [])
        note.assert_called_once()
        self.assertEqual([(c.first, c.second) for c in note.call_args[0][1]], [(A, B)])

    def test_receive_reads_the_claims_of_a_peer_and_keeps_the_proof(self):
        self.add_peer(self.publisher.peer_id)
        result, note = self._receive([_claim("descriptor-subset", A, B)], {B})
        self.assertIsNone(result)
        self.assertEqual(len(list(self.sql.get_offchain_proofs())), 1)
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
        self.assertEqual(len(list(self.sql.get_offchain_proofs())), 1)

    def _derivation(self, times=1):
        """A signed synonym with a derivation from the pair tcp = udp, and the set of the
        local descriptors: the second one of the object."""
        view = descriptor_file.catalog_view()

        def load(name):
            return descriptor_file.load_message(f"protocols/address/{name}.descriptor")

        def on(name):
            index = view.index_of(descriptor_file.file_id(
                f"protocols/address/{name}.descriptor"))
            return celaut_pb2.Descriptor(parts=[
                celaut_pb2.Descriptor.Part(text=b"on="), celaut_pb2.Descriptor.Part(ref=index)])

        content = celaut_pb2.DescriptorDerivation(pairs=[celaut_pb2.DescriptorPair(
            first=load("tcp"), second=load("udp"))]).SerializeToString()
        opinion = celaut_pb2.ReputationOpinion(
            type=opinion_types.descriptor_of("descriptor-synonym"),
            object=celaut_pb2.DescriptorPair(
                first=on("tcp"), second=on("udp")).SerializeToString(),
            content=content, amount=1, positive=True)
        proof = self._signed([opinion] * times)
        kept = offchain_proof.read(proof.signed.SerializeToString())
        local = {offchain_proof.claim_object(kept.opinions[0].object, kept.bibliography)[1]}
        return proof, local

    def _accept_the_pair(self):
        def hash_of(name):
            return descriptor_file.file_hash(f"protocols/address/{name}.descriptor")

        dc.add_claim(hash_of("tcp"), hash_of("udp"), dc.EQUAL, dc.OPERATOR, sql=self.sql)

    def _clear_the_verifier(self):
        for kept in (dc._WAITING, dc._BUILT):
            kept.clear()
            self.addCleanup(kept.clear)

    def test_a_received_derivation_is_verified(self):
        self._clear_the_verifier()
        proof, local = self._derivation()
        self._accept_the_pair()
        with patch.object(offchain_proof, "local_formal_ids", return_value=local):
            self.assertIsNone(offchain_proof.receive(proof.signed.SerializeToString()))
        self.assertEqual(
            sorted(row["source"] for row in self.sql.list_descriptor_claim_sources()),
            ["derivation", "derivation", "derivation", "operator"])

    def test_the_bibliography_of_a_proof_is_checked_one_time(self):
        self._clear_the_verifier()
        proof, local = self._derivation(times=3)
        kept = offchain_proof.read(proof.signed.SerializeToString())
        claims = offchain_proof.claim_opinions(kept)
        self.assertEqual(len(claims), 3)
        with patch.object(offchain_proof, "local_formal_ids", return_value=local), \
                patch.object(formal_parts, "validate", wraps=formal_parts.validate) as check, \
                patch.object(dc, "verify_derivation", wraps=dc.verify_derivation) as verify:
            offchain_proof.note_claims(kept, claims)
        self.assertEqual((verify.call_count, check.call_count), (3, 1))
        self.assertEqual(len(dc.waiting_claims()), 1)

    def test_the_scores_verify_the_kept_derivations_after_a_restart(self):
        self._clear_the_verifier()
        self.add_peer(self.publisher.peer_id)
        proof, local = self._derivation()
        with patch.object(offchain_proof, "local_formal_ids", return_value=local), \
                patch("src.reputation_system.onchain_indexer.local_scores", return_value={}):
            self.assertIsNone(offchain_proof.receive(proof.signed.SerializeToString()))
            self.assertEqual(len(dc.waiting_claims()), 1)
            dc._WAITING.clear()                             # the node starts again
            offchain_indexer.refresh()
            self.assertEqual(len(dc.waiting_claims()), 1)
        self._accept_the_pair()
        self.assertEqual(len(self.sql.list_descriptor_claims()), 1 + 3)


if __name__ == "__main__":
    unittest.main()
