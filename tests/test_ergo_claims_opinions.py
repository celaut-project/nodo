"""The on-chain claims about a pair of descriptors (#758, #791).

R5 of the box of a claim holds the digest of the ``Signed`` that holds the opinion. The
node reads the claims of the ``Signed`` that it keeps. A real database in memory, and the
reader of the explorer is replaced.
"""
import hashlib
import unittest
from unittest import mock

from tests.reputation_system.test_offchain_reputation import (
    IMPORT_ERROR, NOW, _Db, _Signer, _proof, _score,
)

if IMPORT_ERROR is None:
    from protos import celaut_pb2
    from src.reputation_system import offchain_proof
    from src.reputation_system.contracts.ergo import claim_box, opinion_types
    from src.reputation_system.contracts.ergo import opinions as ergo_opinions
    from src.reputation_system.contracts.ergo.utils import ProofStanding
    from tests.reputation_system.claim_objects import key, pair
    from tests.reputation_system.ergo_boxes import R6_FALSE_FALSE, R6_OBJECT_DIGEST, proof_box

    A, B = key("a"), key("b")
    SYNONYM, SUBSET = opinion_types.DESCRIPTOR_SYNONYM, opinion_types.DESCRIPTOR_SUBSET


def _claim(type_name, first="a", second="b"):
    return celaut_pb2.ReputationOpinion(
        type=opinion_types.descriptor_of(type_name), object=pair(first, second),
        amount=1, positive=True)


def _box(type_name, digest, r6=None, **kwargs):
    return proof_box(r4=opinion_types.r4_of(type_name), r5=digest,
                     r6=r6 or R6_OBJECT_DIGEST, **kwargs)


class _Chain:
    def __init__(self, api_url):
        self.api_url = api_url

    def standing(self, token_id):
        return ProofStanding(10, 0, 0)

    def block_time(self, block_id):
        return NOW


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class _Base(_Db, unittest.TestCase):
    def setUp(self):
        _Db.setUp(self)
        self.publisher = _Signer()

    def signed(self, opinions, ts=None):
        return _proof(self.publisher, opinions, ts or NOW).signed

    def keep(self, signed, ts=None):
        self.sql.store_offchain_proof(self.publisher.peer_id, ts or NOW,
                                      signed.SerializeToString())


class DigestTests(_Base):
    def test_the_digest_is_of_the_signed_with_its_two_fields(self):
        signed = self.signed([_claim(SUBSET)])
        data = celaut_pb2.Signed(body=signed.body, signature=signed.signature)
        self.assertEqual(
            claim_box.signed_digest(signed),
            hashlib.blake2b(data.SerializeToString(), digest_size=32).digest())
        # A field that this node does not know does not change the digest.
        longer = celaut_pb2.Signed.FromString(signed.SerializeToString() + b"\xa0\x06\x01")
        self.assertEqual(claim_box.signed_digest(longer), claim_box.signed_digest(signed))

    def test_the_object_of_the_writer_is_the_digest(self):
        signed = self.signed([_claim(SYNONYM), _score("ab" * 32, 1)])
        found = claim_box.proof_object(signed, SYNONYM)
        self.assertEqual(found, {"type": SYNONYM,
                                 "value": claim_box.signed_digest(signed).hex()})
        self.assertEqual(opinion_types.object_to_bytes(SYNONYM, found["value"]),
                         claim_box.signed_digest(signed))
        with self.assertRaises(ValueError):
            opinion_types.object_to_bytes(SYNONYM, "ab" * 31)

    def test_the_writer_refuses_a_signed_with_no_one_claim_of_the_type(self):
        one = self.signed([_claim(SUBSET)])
        two = self.signed([_claim(SUBSET), _claim(SUBSET, "b", "a")])
        for signed, type_name in ((one, SYNONYM), (two, SUBSET),
                                  (one, opinion_types.PLAIN_TEXT)):
            with self.assertRaises(ValueError):
                claim_box.proof_object(signed, type_name)
        changed = celaut_pb2.Signed(body=one.body, signature=two.signature)
        with self.assertRaises(ValueError):
            claim_box.proof_object(changed, SUBSET)


class ClaimsOpinionsTests(_Base):
    def read(self, boxes, local=None):
        self.searches = []

        def search(api_url, registers):
            self.searches.append(registers)
            return iter(boxes)

        with mock.patch.object(ergo_opinions, "_opinion_boxes", side_effect=search), \
                mock.patch.object(ergo_opinions, "_Chain", _Chain), \
                mock.patch.object(ergo_opinions, "explorer_api_url", return_value="x"):
            return ergo_opinions.claims_opinions({A} if local is None else local)

    def test_a_box_of_a_kept_signed_gives_the_claim(self):
        signed = self.signed([_claim(SUBSET)])
        self.keep(signed)
        digest = claim_box.signed_digest(signed)
        box = _box(SUBSET, digest, amount=4, r8="0100")
        found = self.read([box, box])
        self.assertEqual(self.searches,
                         [{"R4": opinion_types.r4_of(name).hex()}
                          for name in sorted(opinion_types.PAIR_OBJECT_TYPES)])
        self.assertEqual([(c.type_name, c.first, c.second) for c in found], [(SUBSET, A, B)])
        # The weight and the polarity are the ones of the box, not of the Signed.
        self.assertEqual((found[0].opinion.amount, found[0].opinion.positive), (4, False))

    def test_a_box_that_does_not_fit_is_left_out(self):
        signed = self.signed([_claim(SUBSET)])
        self.keep(signed)
        digest = claim_box.signed_digest(signed)
        self.assertEqual(self.read([
            _box(SUBSET, bytes(32), box_id="1"),
            _box(SYNONYM, digest, box_id="2"),
            _box(SUBSET, digest, r6=R6_FALSE_FALSE, box_id="3"),
            _box(SUBSET, digest, ergo_tree="00", box_id="4"),
            _box(SUBSET, digest, r9=b"x", box_id="5"),              # a content
            _box(SUBSET, digest, r6="3d55000101", box_id="6"),      # content mode id
        ]), [])

    def test_the_ids_of_a_synonym_are_sorted(self):
        low, high = sorted((("a", A), ("b", B)), key=lambda item: item[1])
        signed = self.signed([_claim(SYNONYM, high[0], low[0])])
        self.keep(signed)
        found = self.read([_box(SYNONYM, claim_box.signed_digest(signed))])
        self.assertEqual([(c.first, c.second) for c in found], [(low[1], high[1])])

    def test_one_proof_counts_one_time_for_a_claim(self):
        from src.reputation_system import claim_weighing, onchain_credit, onchain_indexer

        low, high = sorted((A, B))
        keys = [onchain_indexer.claim_key(SYNONYM, low, high),
                onchain_indexer.claim_key(SYNONYM, high, low),
                onchain_indexer.claim_key(SUBSET, low, high)]
        self.assertEqual(keys[0], keys[1])
        # The refresh gives one row for each key and proof.
        rows = [{"subject_id": k, "proof_id": "p", "verdict": 0.3,
                 "burned_nanoerg": 100 * 10 ** 9, "credibility": 1.0} for k in set(keys)]
        weights = onchain_credit.claim_weights(
            claim_weighing.onchain_rows(rows, {high}), cap=5.0)
        # The synonym and the subset support the claim "local_subset" or "remote_subset".
        self.assertEqual(len(weights), 3)
        self.assertEqual(set(weights.values()), {5.0})

    def test_a_signed_that_a_newer_one_replaced_gives_nothing(self):
        old = self.signed([_claim(SUBSET)])
        self.keep(old)
        self.keep(self.signed([_score("ab" * 32, 1)], NOW + 1), NOW + 1)
        self.assertEqual(self.read([_box(SUBSET, claim_box.signed_digest(old))]), [])

    def test_a_claim_with_no_local_descriptor_is_left_out(self):
        signed = self.signed([_claim(SUBSET)])
        self.keep(signed)
        box = _box(SUBSET, claim_box.signed_digest(signed))
        self.assertEqual(self.read([box], local={"0" * 64}), [])


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class ClaimReaderEntryTests(unittest.TestCase):
    def test_the_claim_reader_is_apart_from_the_reader_by_node(self):
        from src.reputation_system.envs import LEDGER
        from src.reputation_system.interface import _claim_readers, _opinion_readers

        self.assertIs(_claim_readers()[LEDGER], ergo_opinions.claims_opinions)
        self.assertIsNot(_opinion_readers()[LEDGER], ergo_opinions.claims_opinions)


if __name__ == "__main__":
    unittest.main()
