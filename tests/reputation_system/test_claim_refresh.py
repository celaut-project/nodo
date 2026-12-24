"""The weight of descriptor claims on the tick of the off-chain indexer (#758)."""
import unittest
from unittest.mock import patch

from tests.reputation_system.test_offchain_reputation import (
    IMPORT_ERROR, NOW, _Db, _Signer, _proof, _score,
)

if IMPORT_ERROR is None:
    from protos import celaut_pb2
    from src.reputation_system import offchain_indexer, offchain_proof, onchain_credit
    from src.reputation_system.contracts.ergo import opinion_types
    from src.utils import descriptor_claims as dc
    from tests.reputation_system.claim_objects import key, pair

if IMPORT_ERROR is None:
    REMOTE, LOCAL = key("remote"), key("local")
    NAMES = {REMOTE: "remote", LOCAL: "local"}
PEER = "ab" * 32
ERG = 10 ** 9


def _subset(first, second, amount):
    return celaut_pb2.ReputationOpinion(
        type=opinion_types.descriptor_of("descriptor-subset"),
        object=pair(NAMES[first], NAMES[second]), amount=amount, positive=True)


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class ClaimRefreshTests(_Db, unittest.TestCase):

    def setUp(self):
        _Db.setUp(self)
        self.me = _Signer()
        self.me.__enter__()
        self.addCleanup(self.me.__exit__)
        self.publisher = _Signer()
        self.add_peer(self.publisher.peer_id)
        dc._WAITING.clear()
        dc._BUILT.clear()
        self.addCleanup(dc._WAITING.clear)
        self.addCleanup(dc._BUILT.clear)
        self.addCleanup(dc.forget_cached_claims)

    def keep(self, opinions):
        self.me.__exit__()
        try:
            kept = _proof(self.publisher, opinions, NOW)
        finally:
            self.me.__enter__()
        self.sql.store_offchain_proof(self.publisher.peer_id, NOW,
                                      kept.signed.SerializeToString())

    def refresh(self):
        scores = {PEER: 0.5, self.publisher.peer_id: 1.0}
        with patch("src.reputation_system.onchain_indexer.local_scores", return_value=scores), \
                patch.object(offchain_proof, "local_formal_ids", return_value={LOCAL}), \
                patch.object(offchain_proof, "max_proof_age_seconds", return_value=0), \
                patch.object(onchain_credit, "half_credit", return_value=2.0):
            return offchain_indexer.refresh()

    def stored_claims(self):
        return self.sql.list_descriptor_claims()

    def on_chain(self, burned=2 * ERG):
        key = f"descriptor-subset|{LOCAL},{REMOTE}"
        self.sql.replace_onchain_claim_opinions("ergo", [(key, "p1", 1.0, burned, 1.0)])

    def test_a_claim_below_the_threshold_is_not_added(self):
        self.keep([_subset(LOCAL, REMOTE, 1000), _score(PEER, 40)])
        self.refresh()
        self.assertEqual(self.stored_claims(), [])

    def test_the_on_chain_weight_is_joined_with_the_off_chain_one(self):
        self.keep([_subset(LOCAL, REMOTE, 1000), _score(PEER, 40)])
        self.on_chain()
        self.refresh()
        claims = self.stored_claims()
        self.assertEqual([(c["remote_id"], c["local_id"], c["kind"], c["trust"])
                          for c in claims], [(REMOTE, LOCAL, "local_subset", "reputation")])
        self.assertGreater(claims[0]["reputation"], 0.5)

    def test_an_on_chain_claim_with_no_burn_adds_nothing(self):
        self.on_chain(burned=0)
        self.refresh()
        self.assertEqual(self.stored_claims(), [])

    def test_the_claim_stays_while_the_stored_rows_stay_and_goes_with_them(self):
        self.on_chain()
        self.refresh()
        self.assertEqual(len(self.stored_claims()), 1)
        self.refresh()   # an explorer that is down leaves the same rows
        self.assertEqual(len(self.stored_claims()), 1)
        self.sql.replace_onchain_claim_opinions("ergo", [])
        self.refresh()
        self.assertEqual(self.stored_claims(), [])

    def test_a_root_claim_stays_when_the_opinions_go(self):
        dc.add_claim(REMOTE, LOCAL, "local_subset", dc.OPERATOR, sql=self.sql)
        self.on_chain()
        self.refresh()
        self.sql.replace_onchain_claim_opinions("ergo", [])
        self.refresh()
        self.assertEqual([c["trust"] for c in self.stored_claims()], ["root"])

    def test_a_failure_of_the_weight_does_not_stop_the_scores_of_the_peers(self):
        self.keep([_score(PEER, 40)])
        with patch("src.reputation_system.claim_weighing.weigh", side_effect=RuntimeError("x")):
            self.assertEqual(self.refresh(), 1)
        self.assertEqual(len(self.sql.get_offchain_opinions()), 1)

    def test_the_tick_clears_the_cache_of_the_claims(self):
        dc.add_claim(REMOTE, LOCAL, "equal", dc.OPERATOR, sql=self.sql)
        self.assertEqual(list(dc.cached_claims()), [REMOTE])
        self.sql.delete_descriptor_claim(REMOTE, LOCAL, "equal")
        self.assertEqual(list(dc.cached_claims()), [REMOTE])
        with patch.object(offchain_indexer, "pull_tick", return_value=True), \
                patch.object(offchain_indexer, "push_tick"), \
                patch.object(offchain_indexer, "refresh"):
            offchain_indexer.tick()
        self.assertEqual(dc.cached_claims(), {})


if __name__ == "__main__":
    unittest.main()
