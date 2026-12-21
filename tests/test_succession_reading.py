"""What a reader does with the successions that it holds (#730, part 2): ``canonical(id)``,
the factor on the weight, and the off-chain standing that uses both."""
import unittest
from unittest import mock

IMPORT_ERROR = None
try:
    from tests.config_bootstrap import load_example_config
    load_example_config()
    from src.reputation_system import offchain_credit, successions
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc


def row(subject, publisher, verdict=0.5, weight=0.8):
    return {"subject_id": subject, "publisher": publisher, "verdict": verdict, "weight": weight}


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class CanonicalTests(unittest.TestCase):
    def test_an_id_with_no_successor_stands_for_itself(self):
        self.assertEqual(successions.canonical("a", {}), "a")
        self.assertEqual(successions.canonical("z", {"a": "b"}), "z")

    def test_it_follows_a_chain_to_the_last_key(self):
        chain = {"a": "b", "b": "c"}
        self.assertEqual([successions.canonical(i, chain) for i in "abc"], ["c", "c", "c"])

    def test_a_cycle_joins_nothing_and_does_not_depend_on_where_it_starts(self):
        cycle = {"a": "b", "b": "c", "c": "a"}
        self.assertEqual([successions.canonical(i, cycle) for i in "abc"], ["a", "b", "c"])
        self.assertEqual(successions.canonical("a", {"a": "a"}), "a")

    def test_the_mapping_is_not_changed(self):
        chain = {"a": "b", "b": "c"}
        successions.canonical("a", chain)
        self.assertEqual(chain, {"a": "b", "b": "c"})


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class MergeRowsTests(unittest.TestCase):
    def test_without_successions_the_rows_are_the_same(self):
        rows = [row("s", "p")]
        self.assertEqual(successions.merge_rows(rows, {}), rows)

    def test_a_row_about_an_old_key_goes_to_the_new_key_with_half_the_weight(self):
        [merged] = successions.merge_rows([row("old", "p")], {"old": "new"}, factor=0.5)
        self.assertEqual((merged["subject_id"], merged["publisher"]), ("new", "p"))
        self.assertAlmostEqual(merged["weight"], 0.4)
        self.assertEqual(merged["verdict"], 0.5)

    def test_a_row_of_an_old_publisher_goes_to_the_new_one_with_half_the_weight(self):
        [merged] = successions.merge_rows([row("s", "old", -0.3)], {"old": "new"}, factor=0.5)
        self.assertEqual((merged["subject_id"], merged["publisher"]), ("s", "new"))
        self.assertAlmostEqual(merged["weight"], 0.4)
        self.assertEqual(merged["verdict"], -0.3)

    def test_a_row_with_no_old_key_keeps_its_weight_and_the_input_is_not_changed(self):
        rows = [row("s", "p"), row("old", "p")]
        merged = successions.merge_rows(rows, {"old": "new"}, factor=0.5)
        self.assertEqual(merged[0], rows[0])
        self.assertEqual(rows[1]["subject_id"], "old")

    def test_the_factor_is_the_same_for_a_good_and_a_bad_verdict(self):
        good, bad = successions.merge_rows(
            [row("old", "p", 0.6), row("old", "q", -0.6)], {"old": "new"}, factor=0.5)
        self.assertAlmostEqual(good["weight"], bad["weight"])

    def test_the_factor_in_the_config_must_be_in_zero_to_one(self):
        for value, expected in ((0.25, 0.25), (0, 0.0), (1, 1.0), (2, 0.5), (-1, 0.5), ("x", 0.5)):
            with self.subTest(value), mock.patch.object(
                    successions.env_manager, "get", return_value=value):
                self.assertEqual(successions.weight_factor(), expected)


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class StandingTests(unittest.TestCase):
    def setUp(self):
        offchain_credit.forget_cached_standings()
        self.addCleanup(offchain_credit.forget_cached_standings)

    def _standing(self, rows, mapping):
        sql = mock.Mock()
        sql.get_offchain_opinions.return_value = rows
        with mock.patch("src.database.sql_connection.SQLConnection", return_value=sql), \
                mock.patch.object(successions, "successors", return_value=mapping), \
                mock.patch.object(successions, "weight_factor", return_value=0.5):
            return offchain_credit.standing_by_peer()

    def test_the_opinions_of_the_old_key_count_for_the_new_key_at_half_weight(self):
        before = self._standing([row("new", "p", 0.5, 0.8)], {})
        offchain_credit.forget_cached_standings()
        after = self._standing([row("new", "p", 0.5, 0.8), row("old", "q", 0.5, 0.8)],
                               {"old": "new"})
        self.assertGreater(after["new"], before["new"])
        prior = offchain_credit.prior()
        self.assertAlmostEqual(after["new"], (0.8 * 0.5 + 0.4 * 0.5) / (0.8 + 0.4 + prior))

    def test_the_old_key_gets_the_standing_of_the_new_key(self):
        value = self._standing([row("old", "q", 0.5, 0.8)], {"old": "new"})
        self.assertAlmostEqual(value["old"], value["new"])

    def test_an_opinion_of_the_old_key_about_the_new_key_is_not_a_voice(self):
        value = self._standing([row("new", "old", 0.9, 0.9)], {"old": "new"})
        self.assertNotIn("new", value)

    def test_a_node_does_not_vouch_for_its_own_new_key_with_a_voice_it_made_up(self):
        # A third key s speaks of old, and old speaks of s: after the merge s is a subject
        # of new, and new is a publisher of s. Both stay, with half weight each.
        value = self._standing([row("s", "old", 0.5, 0.8), row("old", "s", 0.5, 0.8)],
                               {"old": "new"})
        self.assertIn("s", value)
        self.assertIn("new", value)

    def test_a_cycle_moves_nothing(self):
        rows = [row("a", "p", 0.5, 0.8)]
        self.assertEqual(
            self._standing(rows, {"a": "b", "b": "a"}),
            {"a": 0.5 * 0.8 / (0.8 + offchain_credit.prior())})


if __name__ == "__main__":
    unittest.main()
