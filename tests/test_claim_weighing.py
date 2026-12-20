"""The weight of the claims about descriptors (#758): the keys, the rows and the score."""
import unittest

from tests.reputation_system.test_offchain_reputation import (
    IMPORT_ERROR, _Signer, _proof, _score,
)

if IMPORT_ERROR is None:
    from protos import celaut_pb2
    from src.reputation_system import claim_weighing as cw
    from src.reputation_system.contracts.ergo import opinion_types

HASH = "0" * 64
REMOTE = f"{HASH}:{'a' * 64}"
LOCAL = f"{HASH}:{'b' * 64}"
OTHER = f"{HASH}:{'c' * 64}"
PEER = "ab" * 32
ERG = 10 ** 9
KINDS = ("equal", "remote_subset", "local_subset")


def _claim(type_name, first, second, amount=40, positive=True):
    return celaut_pb2.ReputationOpinion(
        type=opinion_types.descriptor_of(type_name), object=f"{first},{second}".encode(),
        amount=amount, positive=positive)


def _keys(remote=REMOTE, local=LOCAL, kinds=KINDS):
    return {cw.target_key((remote, local, kind)) for kind in kinds}


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class TargetTests(unittest.TestCase):
    def test_a_synonym_supports_the_three_kinds(self):
        found = cw.targets("descriptor-synonym", REMOTE, LOCAL, {LOCAL})
        self.assertEqual(found, [(REMOTE, LOCAL, kind) for kind in KINDS])

    def test_a_subset_supports_the_kind_of_its_direction(self):
        self.assertEqual(cw.targets("descriptor-subset", LOCAL, REMOTE, {LOCAL}),
                         [(REMOTE, LOCAL, "local_subset")])
        self.assertEqual(cw.targets("descriptor-subset", REMOTE, LOCAL, {LOCAL}),
                         [(REMOTE, LOCAL, "remote_subset")])

    def test_a_pair_needs_exactly_one_local_formal(self):
        self.assertEqual(cw.targets("descriptor-synonym", REMOTE, LOCAL, set()), [])
        self.assertEqual(cw.targets("descriptor-synonym", REMOTE, LOCAL, {REMOTE, LOCAL}), [])

    def test_the_key_goes_both_ways(self):
        target = (REMOTE, LOCAL, "equal")
        self.assertEqual(cw.key_target(cw.target_key(target)), target)


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class OffchainRowsTests(unittest.TestCase):
    def setUp(self):
        self.publisher = _Signer()
        self.local_scores = {PEER: 0.5, self.publisher.peer_id: 0.8}

    def rows(self, opinions):
        proof = _proof(self.publisher, opinions)
        return cw.offchain_rows([proof], self.local_scores, 50.0, {LOCAL})

    def test_a_synonym_gives_a_row_for_each_kind_with_the_voice_of_the_publisher(self):
        rows = self.rows([_claim("descriptor-synonym", REMOTE, LOCAL), _score(PEER, 40)])
        self.assertEqual({r["subject_id"] for r in rows}, _keys())
        for row in rows:
            self.assertEqual(row["publisher"], self.publisher.peer_id)
            self.assertAlmostEqual(row["verdict"], 40 / 90)
            self.assertAlmostEqual(row["weight"], 0.8)

    def test_a_publisher_that_agrees_about_no_peer_has_no_voice(self):
        rows = self.rows([_claim("descriptor-subset", LOCAL, REMOTE)])
        self.assertEqual([r["weight"] for r in rows], [0.0])

    def test_the_amounts_of_one_pair_are_netted(self):
        rows = self.rows([_claim("descriptor-subset", LOCAL, REMOTE, 60),
                          _claim("descriptor-subset", LOCAL, REMOTE, 20, positive=False)])
        self.assertAlmostEqual(rows[0]["verdict"], 40 / 90)
        self.assertEqual(self.rows([_claim("descriptor-subset", LOCAL, REMOTE, 20),
                                    _claim("descriptor-subset", LOCAL, REMOTE, 20, False)]), [])

    def test_a_pair_with_no_local_formal_gives_no_row(self):
        self.assertEqual(self.rows([_claim("descriptor-subset", REMOTE, OTHER)]), [])


def _score_of(offchain=(), onchain=(), half=2.0):
    return cw.scores(offchain, onchain, prior=1.0, voice_cap=5.0, half=half,
                     publisher_cap=5.0)


def _on(key, proof="p1", verdict=1.0, burned=2 * ERG, credibility=1.0):
    return {"subject_id": key, "proof_id": proof, "verdict": verdict,
            "burned_nanoerg": burned, "credibility": credibility}


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class ScoreTests(unittest.TestCase):
    KEY = cw.target_key((REMOTE, LOCAL, "equal"))

    def test_the_off_chain_score_is_the_standing_of_the_rows(self):
        rows = [{"subject_id": self.KEY, "publisher": "p", "verdict": 0.5, "weight": 1.0}]
        self.assertAlmostEqual(_score_of(rows)[self.KEY], 0.5 * 1.0 / (1.0 + 1.0))

    def test_the_on_chain_score_uses_the_burn_and_the_credibility(self):
        self.assertAlmostEqual(_score_of(onchain=[_on(self.KEY)])[self.KEY], 2 / (2 + 2.0))
        self.assertAlmostEqual(
            _score_of(onchain=[_on(self.KEY, credibility=0.5)])[self.KEY], 1 / (1 + 2.0))
        self.assertEqual(_score_of(onchain=[_on(self.KEY, burned=0)])[self.KEY], 0.0)
        self.assertEqual(_score_of(onchain=[_on(self.KEY, credibility=0.0)])[self.KEY], 0.0)

    def test_the_two_weights_add_and_the_sum_is_bounded(self):
        rows = [{"subject_id": self.KEY, "publisher": "p", "verdict": 0.5, "weight": 1.0}]
        joined = _score_of(rows, [_on(self.KEY)])[self.KEY]
        self.assertAlmostEqual(joined, 0.25 + 0.5)
        big = [_on(self.KEY, proof=f"p{n}", burned=5 * ERG) for n in range(5)]
        strong = [{"subject_id": self.KEY, "publisher": "p", "verdict": 1.0, "weight": 5.0}]
        self.assertLessEqual(_score_of(strong, big)[self.KEY], 1.0)

    def test_a_negative_opinion_lowers_the_score(self):
        rows = [{"subject_id": self.KEY, "publisher": "p", "verdict": 0.5, "weight": 1.0}]
        joined = _score_of(rows, [_on(self.KEY, verdict=-1.0)])[self.KEY]
        self.assertAlmostEqual(joined, 0.25 - 0.5)

    def test_the_own_proof_of_the_node_is_not_counted(self):
        score = cw.scores([], [_on(self.KEY, proof="mine")], 1.0, 5.0, 2.0, 5.0, ["mine"])
        self.assertEqual(score, {})

    def test_the_rows_of_the_ledger_follow_the_pair_to_its_claims(self):
        stored = _on(f"descriptor-subset|{LOCAL},{REMOTE}")
        rows = cw.onchain_rows([stored, _on(f"descriptor-subset|{REMOTE},{OTHER}")], {LOCAL})
        self.assertEqual([r["subject_id"] for r in rows],
                         [cw.target_key((REMOTE, LOCAL, "local_subset"))])
        self.assertEqual(rows[0]["proof_id"], "p1")


if __name__ == "__main__":
    unittest.main()
