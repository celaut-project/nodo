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
    """The keys have the size of their scheme: 32 bytes is Ed25519, 2592 is ML-DSA-87."""

    ED_EARLY, ED_LATE = "11" * 32, "22" * 32
    ML_LATE = "33" * 2592

    def setUp(self):
        super().setUp()
        self.sc.put_succession(self.ED_EARLY, "e2", 1, 0, b"o", b"n", 100)
        self.sc.put_succession(self.ED_LATE, "l2", 1, 0, b"o", b"n", 500)
        self.sc.put_succession(self.ML_LATE, "m2", 1, 0, b"o", b"n", 500)

    def applied(self, cutoff=None):
        with _config(SUCCESSION_CUTOFF=cutoff):
            return set(successions.successors())

    def test_with_no_cutoff_every_succession_is_applied(self):
        self.assertEqual(self.applied(), {self.ED_EARLY, self.ED_LATE, self.ML_LATE})
        self.assertEqual(self.applied({}), {self.ED_EARLY, self.ED_LATE, self.ML_LATE})

    def test_a_succession_first_seen_at_or_after_the_cutoff_of_its_scheme_is_not_applied(self):
        self.assertEqual(self.applied({"ed25519": 500}), {self.ED_EARLY, self.ML_LATE})
        self.assertEqual(self.applied({"ed25519": 501}),
                         {self.ED_EARLY, self.ED_LATE, self.ML_LATE})

    def test_the_cutoff_of_one_scheme_does_not_cut_another(self):
        self.assertEqual(self.applied({"ml-dsa-87": 100}), {self.ED_EARLY, self.ED_LATE})
        self.assertEqual(self.applied({"ed25519": 1, "ml-dsa-87": 100}), set())

    def test_the_scheme_is_the_one_of_the_old_key_not_of_the_new_one(self):
        self.sc.put_succession("44" * 32, "55" * 2592, 1, 0, b"o", b"n", 900)
        self.assertNotIn("44" * 32, self.applied({"ed25519": 800}))
        self.assertIn("44" * 32, self.applied({"ml-dsa-87": 800}))

    def test_it_is_still_kept_and_served(self):
        self.applied({"ed25519": 1, "ml-dsa-87": 1})
        self.assertEqual(self.sc.count_successions(), 3)

    def test_a_later_update_does_not_move_it_across_the_cutoff(self):
        self.sc.put_succession(self.ED_LATE, "l2", 5, 0, b"o", b"n", 9999)
        self.assertIn(self.ED_LATE, self.applied({"ed25519": 501}))
        self.assertNotIn(self.ED_LATE, self.applied({"ed25519": 500}))

    def test_a_not_before_in_the_future_delays_it_and_one_in_the_past_changes_nothing(self):
        self.sc.put_succession("66" * 32, "o2", 1, 4_000_000_000, b"o", b"n", 100)
        self.sc.put_succession("77" * 32, "o3", 1, 1, b"o", b"n", 100)
        self.assertNotIn("66" * 32, successions.successors(now=3_999_999_999))
        self.assertIn("66" * 32, successions.successors(now=4_000_000_000))
        self.assertIn("77" * 32, successions.successors(now=100))
        self.assertNotIn("77" * 32, successions.successors(now=99))

    def test_a_bad_entry_is_ignored_and_the_good_ones_stay(self):
        for bad in ("x", 5, ["ed25519"]):
            with self.subTest(bad):
                self.assertEqual(self.applied(bad), {self.ED_EARLY, self.ED_LATE, self.ML_LATE})
        with _config(SUCCESSION_CUTOFF={"rsa": 1, "ed25519": "x", "ml-dsa-87": -3}):
            self.assertEqual(successions.cutoffs(), {})
        with _config(SUCCESSION_CUTOFF={"rsa": 1, "ed25519": "600"}):
            self.assertEqual(successions.cutoffs(), {"ed25519": 600})


@skip_if_missing
class AppliesFromTests(unittest.TestCase):
    def test_it_is_the_later_of_the_first_sight_and_the_not_before(self):
        self.assertEqual(successions.applies_from(100, 0), 100)
        self.assertEqual(successions.applies_from(100, 50), 100)
        self.assertEqual(successions.applies_from(100, 400), 400)


@skip_if_missing
class VoidEvidenceTests(_Database):
    """Evidence of a fault of a key that arrives after its cut-off or its succession."""

    ED, ML = "11" * 32, "33" * 2592

    def void(self, key, now, cutoff=None):
        with _config(SUCCESSION_CUTOFF=cutoff):
            return successions.evidence_is_void(key, now=now)

    def test_a_key_with_no_succession_and_no_cutoff_has_no_void_evidence(self):
        self.assertFalse(self.void(self.ED, 10**10))

    def test_after_the_cutoff_of_its_scheme_the_evidence_is_void(self):
        self.assertFalse(self.void(self.ED, 999, {"ed25519": 1000}))
        self.assertTrue(self.void(self.ED, 1000, {"ed25519": 1000}))
        self.assertTrue(self.void(self.ED, 5000, {"ed25519": 1000}))

    def test_the_cutoff_of_another_scheme_does_not_void_it(self):
        self.assertFalse(self.void(self.ML, 5000, {"ed25519": 1000}))
        self.assertTrue(self.void(self.ML, 5000, {"ml-dsa-87": 1000}))

    def test_after_the_succession_of_the_key_the_evidence_is_void_with_no_cutoff(self):
        self.sc.put_succession(self.ED, "n", 1, 0, b"o", b"n", 100)
        self.assertFalse(self.void(self.ED, 99))
        self.assertTrue(self.void(self.ED, 100))
        self.assertTrue(self.void(self.ED, 10**10))

    def test_the_not_before_of_the_succession_delays_it_and_cannot_bring_it_forward(self):
        self.sc.put_succession(self.ED, "n", 1, 500, b"o", b"n", 100)
        self.assertFalse(self.void(self.ED, 499))
        self.assertTrue(self.void(self.ED, 500))
        self.sc.put_succession(self.ML, "n", 1, 0, b"o", b"n", 700)
        self.assertFalse(self.void(self.ML, 699))

    def test_a_succession_that_is_cut_off_still_voids_the_new_evidence(self):
        self.sc.put_succession(self.ED, "n", 1, 0, b"o", b"n", 2000)
        self.assertNotIn(self.ED, self.applied_now({"ed25519": 1000}))
        self.assertTrue(self.void(self.ED, 3000, {"ed25519": 1000}))

    def applied_now(self, cutoff):
        with _config(SUCCESSION_CUTOFF=cutoff):
            return set(successions.successors())

    def test_it_never_raises(self):
        with patch.object(self.sc, "get_succession_times", side_effect=RuntimeError("x")):
            self.assertFalse(successions.evidence_is_void(self.ED, now=1))


@skip_if_missing
class ReceivedEvidenceTests(_Database):
    """``apply_evidence`` does not look at, store or score evidence that is void."""

    def run_apply(self, void):
        from types import SimpleNamespace
        from protos import celaut_pb2 as celaut
        from src.reputation_system import offchain_proof
        proven = SimpleNamespace(accused="aa" * 32, reason="statement_inconsistent",
                                 account_ref="r", seq=1, key_seq=1, penalty=5, problem="p")
        with patch.object(offchain_proof.fault_proofs, "check", return_value=proven), \
                patch.object(offchain_proof.fault_proofs, "reason_descriptor",
                             return_value=celaut.Descriptor()), \
                patch.object(offchain_proof.fault_proofs, "digest", return_value="d"), \
                patch.object(successions, "evidence_is_void", return_value=void), \
                patch.object(self.sc, "record_fault_evidence", return_value=True) as record, \
                patch("src.reputation_system.interface.update_peer_reputation",
                      return_value=True) as score:
            done = offchain_proof.apply_evidence(
                celaut.FaultEvidence(), me="bb" * 32, known={"aa" * 32})
        return done, record.called, score.called

    def test_void_evidence_is_not_kept_and_not_scored(self):
        self.assertEqual(self.run_apply(True), (False, False, False))

    def test_evidence_that_is_not_void_is_scored_as_before(self):
        self.assertEqual(self.run_apply(False), (True, True, True))


if __name__ == "__main__":
    unittest.main()
