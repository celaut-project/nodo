"""#730, part 3: the first succession stays, a second one is recorded as a conflict, and a
succession that came after the cut-off is not applied."""
import unittest
from unittest.mock import patch

IMPORT_ERROR = None
try:
    from tests.test_succession import _Database, _ed, _hex, skip_if_missing
    from src.identity import succession as succession_mod
    from src.reputation_system import successions
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc
    skip_if_missing = unittest.skipIf(True, f"Missing runtime dependencies: {import_exc}")
    _Database = unittest.TestCase


def _config(**values):
    def get(key, default=None):
        name = key.split(".", 1)[-1]
        return values.get(name, default)
    return patch.object(successions.env_manager, "get", side_effect=get)


@skip_if_missing
class ConflictTests(_Database):
    def put(self, old="a", new="b", sequence=1, seen_at=100):
        return self.sc.put_succession(old, new, sequence, 0, b"o", b"n", seen_at)

    def test_a_second_successor_is_recorded_with_both_keys_and_the_first_stays(self):
        self.put()
        self.assertEqual(self.put(new="c", sequence=7, seen_at=200), "conflict")
        self.assertTrue(self.sc.record_succession_conflict("a", "c", 7, seen_at=200))
        [record] = self.sc.get_succession_conflicts()
        self.assertEqual((record["old_id"], record["new_id"], record["held_new_id"],
                          record["sequence"], record["seen_at"]), ("a", "c", "b", 7, 200))
        self.assertEqual(self.sc.get_succession("a")["new_id"], "b")

    def test_the_first_sight_of_a_conflict_is_kept(self):
        self.put()
        self.sc.record_succession_conflict("a", "c", 1, seen_at=200)
        self.assertFalse(self.sc.record_succession_conflict("a", "c", 9, seen_at=900))
        [record] = self.sc.get_succession_conflicts("a")
        self.assertEqual((record["sequence"], record["seen_at"]), (1, 200))

    def test_it_is_not_a_conflict_to_name_the_held_successor_or_a_key_with_none_held(self):
        self.put()
        self.assertFalse(self.sc.record_succession_conflict("a", "b", 2))
        self.assertFalse(self.sc.record_succession_conflict("z", "y", 1))
        self.assertEqual(self.sc.count_succession_conflicts(), 0)

    def test_receive_refuses_and_records_the_second_successor(self):
        old = _ed()
        self.add_peer(_hex(old))
        first, second = _ed(), _ed()
        self.assertIsNone(successions.receive(succession_mod.make(old, first)))
        self.assertEqual(successions.receive(succession_mod.make(old, second, sequence=3)),
                         "this node holds another succession of that identity")
        [record] = self.sc.get_succession_conflicts()
        self.assertEqual((record["old_id"], record["new_id"], record["held_new_id"]),
                         (_hex(old), _hex(second), _hex(first)))
        self.assertEqual(self.sc.get_succession(_hex(old))["new_id"], _hex(first))

    def test_the_same_succession_again_is_not_a_conflict(self):
        old, new = _ed(), _ed()
        self.add_peer(_hex(old))
        made = succession_mod.make(old, new)
        self.assertIsNone(successions.receive(made))
        self.assertIsNone(successions.receive(made))
        self.assertEqual(self.sc.count_succession_conflicts(), 0)

    def test_the_records_are_bounded_like_the_successions(self):
        old = _ed()
        self.add_peer(_hex(old))
        self.assertIsNone(successions.receive(succession_mod.make(old, _ed())))
        with _config(MAX_STORED_SUCCESSIONS=1):
            for _ in range(3):
                successions.receive(succession_mod.make(old, _ed()))
        self.assertEqual(self.sc.count_succession_conflicts(), 1)

    def test_a_conflict_does_not_change_what_the_reader_applies(self):
        self.put()
        self.sc.record_succession_conflict("a", "c", 1)
        self.assertEqual(successions.successors(), {"a": "b"})


@skip_if_missing
class CutoffTests(_Database):
    def setUp(self):
        super().setUp()
        self.sc.put_succession("early", "e2", 1, 0, b"o", b"n", 100)
        self.sc.put_succession("late", "l2", 1, 0, b"o", b"n", 500)

    def test_with_no_cutoff_every_succession_is_applied(self):
        self.assertEqual(successions.successors(), {"early": "e2", "late": "l2"})

    def test_a_succession_first_seen_at_or_after_the_cutoff_is_not_applied(self):
        with _config(SUCCESSION_CUTOFF=500):
            self.assertEqual(successions.successors(), {"early": "e2"})
        with _config(SUCCESSION_CUTOFF=501):
            self.assertEqual(successions.successors(), {"early": "e2", "late": "l2"})

    def test_it_is_still_kept_and_served(self):
        with _config(SUCCESSION_CUTOFF=100):
            self.assertEqual(successions.successors(), {})
        self.assertEqual(self.sc.count_successions(), 2)

    def test_a_later_update_does_not_move_it_across_the_cutoff(self):
        self.sc.put_succession("late", "l2", 5, 0, b"o", b"n", 9999)
        with _config(SUCCESSION_CUTOFF=501):
            self.assertIn("late", successions.successors())
        with _config(SUCCESSION_CUTOFF=500):
            self.assertNotIn("late", successions.successors())

    def test_not_before_is_not_a_time_that_this_node_decides_by(self):
        self.sc.put_succession("odd", "o2", 1, 4_000_000_000, b"o", b"n", 100)
        with _config(SUCCESSION_CUTOFF=200):
            self.assertIn("odd", successions.successors())

    def test_a_bad_value_is_no_cutoff(self):
        for value in ("x", None, -5, ""):
            with self.subTest(value), _config(SUCCESSION_CUTOFF=value):
                self.assertEqual(successions.cutoff(), 0)


if __name__ == "__main__":
    unittest.main()
