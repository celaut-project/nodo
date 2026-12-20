"""The tick of the on-chain indexer for claims about descriptor ids (#758).

A real SQLite file on the real schema. The reader of the explorer is replaced.
"""
import os
import sqlite3
import tempfile
import unittest
from unittest import mock

from tests.config_bootstrap import load_example_config

load_example_config()

from src.database.migrate import INDEXES, TABLES  # noqa: E402
from src.database.sql_connection import SQLConnection  # noqa: E402
from src.reputation_system import onchain_credit, onchain_indexer  # noqa: E402
from src.reputation_system.contracts.ergo.opinions import ClaimBox  # noqa: E402
from src.reputation_system.opinions import Opinion  # noqa: E402

FIRST = "11" * 32 + ":" + "aa" * 32
SECOND = "11" * 32 + ":" + "bb" * 32
KEY = f"descriptor-subset|{FIRST},{SECOND}"
ERG = 10 ** 9


def claim(proof="p1", amount=2, assigned=4, positive=True, burned=2 * ERG, box="b"):
    opinion = Opinion(ledger="ergo", proof_id=proof, owner="00", amount=amount,
                      assigned_amount=assigned, positive=positive, published_at=1,
                      box_id=box, burned_nanoerg=burned)
    return ClaimBox("descriptor-subset", FIRST, SECOND, opinion)


class ClaimIndexerTests(unittest.TestCase):
    def setUp(self):
        handle, self.path = tempfile.mkstemp(suffix=".db")
        os.close(handle)
        self.connection = sqlite3.connect(self.path, check_same_thread=False)
        self.connection.row_factory = sqlite3.Row
        self.connection.cursor().execute(TABLES["onchain_opinions"])
        self.connection.commit()
        self.sql = SQLConnection()
        self._patch = mock.patch.object(type(self.sql), "_connection", self.connection)
        self._patch.start()

    def tearDown(self):
        self._patch.stop()
        self.connection.close()
        os.unlink(self.path)

    def run_refresh(self, reader):
        with mock.patch("src.reputation_system.interface._claim_readers",
                        return_value={"ergo": reader}):
            return onchain_indexer.refresh_claims()

    def test_a_claim_is_stored_with_the_burn_and_the_stored_credibility(self):
        self.sql.replace_onchain_opinions("ergo", "peer-a", [("p1", 1.0, 2 * ERG, 0.5)])
        self.assertEqual(self.run_refresh(lambda: [claim()]), 1)
        rows = self.sql.get_onchain_claim_opinions()
        self.assertEqual(len(rows), 1)
        self.assertEqual(
            (rows[0]["subject_id"], rows[0]["proof_id"], rows[0]["verdict"],
             rows[0]["burned_nanoerg"], rows[0]["credibility"]),
            (KEY, "p1", 0.5, 2 * ERG, 0.5))

    def test_a_proof_with_no_stored_credibility_weighs_nothing(self):
        self.run_refresh(lambda: [claim()])
        weights = onchain_credit.claim_weights(self.sql.get_onchain_claim_opinions())
        self.assertEqual(weights, {KEY: 0.0})

    def test_the_weight_is_the_contribution_of_the_proof(self):
        self.sql.replace_onchain_opinions("ergo", "peer-a", [("p1", 1.0, 2 * ERG, 0.5)])
        self.run_refresh(lambda: [claim()])
        weights = onchain_credit.claim_weights(self.sql.get_onchain_claim_opinions())
        # |0.5| * 2 ERG = 1 ERG, times credibility 0.5.
        self.assertAlmostEqual(weights[KEY], 0.5)

    def test_a_negative_opinion_gives_a_negative_weight(self):
        self.sql.replace_onchain_opinions("ergo", "peer-a", [("p1", 1.0, 2 * ERG, 1.0)])
        self.run_refresh(lambda: [claim(positive=False)])
        weights = onchain_credit.claim_weights(self.sql.get_onchain_claim_opinions())
        self.assertAlmostEqual(weights[KEY], -1.0)

    def test_the_boxes_of_one_proof_count_once(self):
        self.run_refresh(lambda: [claim(box="b1", amount=1), claim(box="b2", amount=1)])
        rows = self.sql.get_onchain_claim_opinions()
        self.assertEqual([(r["proof_id"], r["verdict"]) for r in rows], [("p1", 0.5)])

    def test_the_proofs_of_this_node_are_not_counted_in_the_weight(self):
        self.sql.replace_onchain_opinions("ergo", "peer-a", [("p1", 1.0, 2 * ERG, 1.0)])
        self.run_refresh(lambda: [claim()])
        rows = self.sql.get_onchain_claim_opinions()
        self.assertEqual(onchain_credit.claim_weights(rows, excluded_proof_ids=["p1"]), {})

    def test_an_unreachable_explorer_keeps_the_stored_claims(self):
        self.run_refresh(lambda: [claim()])

        def down():
            raise RuntimeError("explorer down")

        self.assertEqual(self.run_refresh(down), 0)
        self.assertEqual(len(self.sql.get_onchain_claim_opinions()), 1)

    def test_a_withdrawn_claim_leaves_no_row(self):
        self.run_refresh(lambda: [claim()])
        self.run_refresh(lambda: [])
        self.assertEqual(self.sql.get_onchain_claim_opinions(), [])

    def test_the_tick_reads_the_claims_after_the_peers(self):
        calls = []
        with mock.patch.object(onchain_indexer, "_last_refresh", None), \
             mock.patch.object(onchain_indexer, "refresh", lambda: calls.append("peers") or 0), \
             mock.patch.object(onchain_indexer, "refresh_claims",
                               lambda: calls.append("claims") or 0), \
             mock.patch("src.reputation_system.onchain_credit.forget_cached_standings"):
            onchain_indexer.tick()
        self.assertEqual(calls, ["peers", "claims"])

    def test_a_failure_in_the_claims_does_not_raise_from_the_tick(self):
        def boom():
            raise RuntimeError("x")

        with mock.patch.object(onchain_indexer, "_last_refresh", None), \
             mock.patch.object(onchain_indexer, "refresh", lambda: 0), \
             mock.patch.object(onchain_indexer, "refresh_claims", boom), \
             mock.patch("src.reputation_system.onchain_credit.forget_cached_standings"):
            onchain_indexer.tick()


if __name__ == "__main__":
    unittest.main()
