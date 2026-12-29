"""The weight of the claims about descriptors (#758): the keys, the rows and the score."""
import os
import sqlite3
import tempfile
import unittest
from unittest import mock

from tests.reputation_system.test_offchain_reputation import (
    IMPORT_ERROR, _Signer, _proof, _score,
)

if IMPORT_ERROR is None:
    from protos import celaut_pb2
    from src.database.migrate import INDEXES, TABLES
    from src.database.sql_connection import SQLConnection
    from src.reputation_system import claim_weighing as cw
    from src.reputation_system import offchain_credit, successions
    from src.utils import descriptor_claims as dc
    from src.reputation_system.contracts.ergo import opinion_types
    from src.reputation_system import offchain_proof
    from tests.reputation_system.claim_objects import descriptor, key, pair

if IMPORT_ERROR is None:
    REMOTE, LOCAL, OTHER = key("remote"), key("local"), key("other")
PEER = "ab" * 32
ERG = 10 ** 9
KINDS = ("equal", "remote_subset", "local_subset")


if IMPORT_ERROR is None:
    NAMES = {REMOTE: "remote", LOCAL: "local", OTHER: "other"}


def _claim(type_name, first, second, amount=40, positive=True):
    return celaut_pb2.ReputationOpinion(
        type=opinion_types.descriptor_of(type_name), object=pair(NAMES[first], NAMES[second]),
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

    def test_a_synonym_and_a_subset_of_one_pair_give_one_row_for_each_claim(self):
        # #848, #793: one publisher, one voice on each claim.
        rows = self.rows([_claim("descriptor-synonym", REMOTE, LOCAL, 40),
                          _claim("descriptor-subset", LOCAL, REMOTE, 20)])
        self.assertEqual(sorted(r["subject_id"] for r in rows), sorted(_keys()))
        by_kind = {cw.key_target(r["subject_id"])[2]: r["verdict"] for r in rows}
        self.assertAlmostEqual(by_kind["local_subset"], 60 / 110)
        self.assertAlmostEqual(by_kind["equal"], 40 / 90)
        self.assertAlmostEqual(by_kind["remote_subset"], 40 / 90)

    def test_a_synonym_and_a_subset_against_it_are_netted_on_their_claim(self):
        rows = self.rows([_claim("descriptor-synonym", REMOTE, LOCAL, 20),
                          _claim("descriptor-subset", REMOTE, LOCAL, 20, positive=False)])
        self.assertEqual(sorted(r["subject_id"] for r in rows),
                         sorted(_keys(kinds=("equal", "local_subset"))))

    def test_a_pair_with_no_local_formal_gives_no_row(self):
        self.assertEqual(self.rows([_claim("descriptor-subset", REMOTE, OTHER)]), [])


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class TwoPublishersTests(unittest.TestCase):
    """Two publishers with a different order of the bibliography (#791)."""

    def proof(self, publisher, swap):
        """A kept proof with a subset claim whose two descriptors name leaves. ``swap``
        puts the two leaves in the bibliography in the other order."""
        kept = _proof(publisher, [_score(PEER, 40),
                                  _claim("descriptor-subset", REMOTE, LOCAL)])
        leaves = [descriptor(b) for b in ("one", "two")]
        size = len(kept.bibliography)
        kept.bibliography.extend(leaves[::-1] if swap else leaves)
        refs = (size + 1, size) if swap else (size, size + 1)
        first, second = (celaut_pb2.Descriptor(parts=[
            celaut_pb2.Descriptor.Part(text=text), celaut_pb2.Descriptor.Part(ref=ref)])
            for text, ref in zip((b"first=", b"second="), refs))
        kept.opinions[1].object = celaut_pb2.DescriptorPair(
            first=first, second=second).SerializeToString()
        return kept

    def test_two_publishers_give_weight_to_the_same_claim(self):
        publishers = [_Signer(), _Signer()]
        proofs = [self.proof(p, swap) for p, swap in zip(publishers, (False, True))]
        found = [offchain_proof.claim_opinions(p) for p in proofs]
        self.assertEqual(len(found[0]), 1)
        self.assertEqual(found[0], found[1])
        first, second = found[0][0].first, found[0][0].second
        rows = cw.offchain_rows(
            proofs, {PEER: 0.5, publishers[0].peer_id: 0.8, publishers[1].peer_id: 0.8},
            50.0, {second})
        self.assertEqual({r["subject_id"] for r in rows},
                         {cw.target_key((first, second, "remote_subset"))})
        self.assertEqual(sorted(r["publisher"] for r in rows),
                         sorted(p.peer_id for p in publishers))


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class SuccessionTests(unittest.TestCase):
    """The new key replaces the old one: the claims of the old key do not count (#894)."""

    def setUp(self):
        self.old, self.new = _Signer(), _Signer()

    def scores(self, proofs, mapping):
        sql = mock.Mock()
        sql.get_onchain_claim_opinions.return_value = []
        with mock.patch.object(offchain_proof, "local_formal_ids", return_value={LOCAL}), \
                mock.patch.object(successions, "successors", return_value=mapping), \
                mock.patch.object(offchain_credit, "prior", return_value=1.0), \
                mock.patch.object(offchain_credit, "subject_voice_cap", return_value=0.0), \
                mock.patch.object(cw, "apply") as apply:
            cw.weigh(proofs, {PEER: 0.5, self.old.peer_id: 0.8, self.new.peer_id: 0.6},
                     50.0, sql)
        return apply.call_args.args[0]

    def proof(self, publisher, positive=True):
        return _proof(publisher, [_score(PEER, 40),
                                  _claim("descriptor-subset", LOCAL, REMOTE,
                                         positive=positive)])

    def test_a_claim_of_an_old_key_does_not_count(self):
        proofs = [self.proof(self.old)]
        claim = cw.target_key((REMOTE, LOCAL, "local_subset"))
        self.assertIn(claim, self.scores(proofs, {}))
        self.assertEqual(self.scores(proofs, {self.old.peer_id: self.new.peer_id}), {})

    def test_only_the_new_key_has_a_voice_on_the_claim(self):
        old, new = self.proof(self.old), self.proof(self.new, positive=False)
        after = self.scores([old, new], {self.old.peer_id: self.new.peer_id})
        self.assertEqual(after, self.scores([new], {}))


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


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class ApplyTests(unittest.TestCase):
    KEY = cw.target_key((REMOTE, LOCAL, "equal"))

    def setUp(self):
        handle, self.path = tempfile.mkstemp(prefix="nodo-weighing-", suffix=".db")
        os.close(handle)
        self.connection = sqlite3.connect(self.path, check_same_thread=False)
        self.connection.row_factory = sqlite3.Row
        cursor = self.connection.cursor()
        for name in ("descriptor_claim", "descriptor_claim_basis", "descriptor_claim_source"):
            cursor.execute(TABLES[name])
        for index in INDEXES:
            if "descriptor_claim" in index:
                cursor.execute(index)
        self.connection.commit()
        self.sql = SQLConnection()
        patch = mock.patch.object(type(self.sql), "_connection", self.connection)
        patch.start()
        self.addCleanup(patch.stop)
        self.addCleanup(os.unlink, self.path)
        self.addCleanup(self.connection.close)
        dc._WAITING.clear()
        dc._BUILT.clear()
        self.addCleanup(dc._WAITING.clear)
        self.addCleanup(dc._BUILT.clear)

    def apply(self, score, key=None):
        return cw.apply({} if score is None else {key or self.KEY: score}, 0.5, 0.25, self.sql)

    def claim(self, kind="equal"):
        return self.sql.get_descriptor_claim(REMOTE, LOCAL, kind)

    def test_a_claim_below_the_threshold_is_not_added(self):
        self.assertEqual(self.apply(0.49), {"added": 0, "removed": 0})
        self.assertIsNone(self.claim())

    def test_a_claim_that_reaches_the_threshold_enters_with_its_score(self):
        self.assertEqual(self.apply(0.5), {"added": 1, "removed": 0})
        claim = self.claim()
        self.assertEqual((claim["trust"], claim["reputation"]), ("reputation", 0.5))
        sources = self.sql.get_descriptor_claim_sources(REMOTE, LOCAL, "equal")
        self.assertEqual([s["source"] for s in sources], ["opinion"])

    def test_a_score_in_the_band_keeps_a_claim_and_does_not_add_one(self):
        self.apply(0.6)
        self.assertEqual(self.apply(0.3), {"added": 0, "removed": 0})
        self.assertEqual(self.claim()["reputation"], 0.3)
        other = cw.target_key((REMOTE, LOCAL, "local_subset"))
        self.assertEqual(self.apply(0.3, other), {"added": 0, "removed": 1})
        self.assertIsNone(self.claim("local_subset"))
        self.assertIsNone(self.claim())

    def test_a_claim_leaves_below_the_lower_threshold(self):
        self.apply(0.6)
        self.assertEqual(self.apply(0.24), {"added": 0, "removed": 1})
        self.assertIsNone(self.claim())

    def test_negative_opinions_remove_the_source_and_a_missing_score_too(self):
        self.apply(0.6)
        self.apply(-0.4)
        self.assertIsNone(self.claim())
        self.apply(0.6)
        self.apply(None)
        self.assertIsNone(self.claim())

    def test_a_root_source_stays_after_negative_opinions(self):
        dc.add_claim(REMOTE, LOCAL, "equal", dc.OPERATOR, note="studied", sql=self.sql)
        self.apply(0.6)
        self.assertEqual(self.claim()["trust"], "root")
        self.apply(-0.9)
        claim = self.claim()
        self.assertEqual(claim["trust"], "root")
        sources = self.sql.get_descriptor_claim_sources(REMOTE, LOCAL, "equal")
        self.assertEqual([s["source"] for s in sources], ["operator"])

    def test_a_removal_starts_the_cascade(self):
        self.apply(0.6)
        derived = (OTHER, LOCAL, "equal")
        self.assertTrue(self.sql.insert_descriptor_claim(*derived, dc.DERIVED))
        self.assertTrue(self.sql.put_descriptor_claim_source(*derived, dc.DERIVATION))
        self.assertTrue(self.sql.put_descriptor_claim_basis(
            derived, (REMOTE, LOCAL, "equal"), "p"))
        self.apply(0.0)
        self.assertEqual(self.sql.list_descriptor_claims(), [])
        self.assertEqual(self.sql.list_descriptor_claim_basis(), [])

    def test_a_claim_that_would_merge_two_local_formals_is_refused(self):
        dc.add_claim(REMOTE, OTHER, "equal", dc.OPERATOR, sql=self.sql)
        with mock.patch("src.reputation_system.claim_weighing.LOGGER") as log:
            self.assertEqual(self.apply(0.9), {"added": 0, "removed": 0})
        log.assert_called_once()
        self.assertIsNone(self.claim())


if __name__ == "__main__":
    unittest.main()
