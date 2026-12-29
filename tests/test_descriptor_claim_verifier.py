"""The verifier of the derivation of descriptor claims (#758)."""
import os
import sqlite3
import tempfile
import unittest
from collections import OrderedDict
from unittest import mock

IMPORT_ERROR = None
try:
    from tests.config_bootstrap import load_example_config
    load_example_config()
    from protos import celaut_pb2
    from src.database.migrate import TABLES, INDEXES
    from src.database.sql_connection import SQLConnection
    from src.utils import descriptor_claims as dc
    from src.utils import formal_parts
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc

NAMES = ("descriptor_claim", "descriptor_claim_basis", "descriptor_claim_source")


def _descriptor(*parts):
    """A descriptor from text (bytes) and references (int)."""
    d = celaut_pb2.Descriptor()
    for part in parts:
        if isinstance(part, int):
            d.parts.add().ref = part
        else:
            d.parts.add().text = part
    return d


def _id(descriptor, bibliography):
    return formal_parts.local_hash(descriptor, bibliography)


def _pair(first, second):
    return celaut_pb2.DescriptorPair(first=first, second=second)


def _derivation(*pairs):
    """The content of a synonym: ``pairs`` of ``(old descriptor, new descriptor)``."""
    return celaut_pb2.DescriptorDerivation(
        pairs=[_pair(old, new) for old, new in pairs]).SerializeToString()


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class VerifierTests(unittest.TestCase):
    def setUp(self):
        handle, self.path = tempfile.mkstemp(prefix="nodo-verifier-", suffix=".db")
        os.close(handle)
        self.connection = sqlite3.connect(self.path, check_same_thread=False)
        self.connection.row_factory = sqlite3.Row
        cursor = self.connection.cursor()
        for name in NAMES:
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
        self.addCleanup(dc._WAITING.clear)

        # Two leaves, and two descriptors that name them. B is A with the leaf one replaced.
        self.one, self.two = _descriptor(b"leaf one"), _descriptor(b"leaf two")
        self.bibliography = [self.one, self.two]
        self.first = _descriptor(b"name=", 0)   # the remote descriptor
        self.second = _descriptor(b"name=", 1)  # the local descriptor
        self.l1 = _id(self.one, self.bibliography)
        self.l2 = _id(self.two, self.bibliography)
        self.a = _id(self.first, self.bibliography)
        self.b = _id(self.second, self.bibliography)
        self.local = {self.b}

    def content(self):
        return _derivation((self.one, self.two))

    def verify(self, content=None, pair=None, bibliography=None, **kw):
        content = self.content() if content is None else content
        return dc.verify_derivation(
            _pair(self.first, self.second) if pair is None else pair, content,
            self.bibliography if bibliography is None else bibliography,
            self.local, sql=self.sql, **kw)

    def accept_pair(self, source=dc.OPERATOR):
        dc.add_claim(self.l1, self.l2, dc.EQUAL, source, sql=self.sql)

    def test_a_derived_claim_is_accepted_with_its_basis_and_source(self):
        self.accept_pair()
        self.assertEqual(self.verify(), dc.VERIFIED)
        for kind in dc.KINDS:
            claim = self.sql.get_descriptor_claim(self.a, self.b, kind)
            self.assertEqual(claim["trust"], dc.DERIVED)
            sources = self.sql.get_descriptor_claim_sources(self.a, self.b, kind)
            self.assertEqual([s["source"] for s in sources], [dc.DERIVATION])
        basis = self.sql.list_descriptor_claim_basis()
        self.assertEqual(len(basis), 3)
        self.assertEqual({(r["pair_remote_id"], r["pair_local_id"], r["pair_kind"])
                          for r in basis}, {(self.l1, self.l2, dc.EQUAL)})

    def test_a_claim_with_a_pair_that_is_not_accepted_waits_and_then_passes(self):
        self.assertEqual(self.verify(), dc.WAITING)
        self.assertEqual(dc.waiting_claims(), [(self.a, self.b)])
        self.assertEqual(self.sql.list_descriptor_claims(), [])
        self.accept_pair()    # the new claim makes the waiting claim pass
        self.assertEqual(dc.waiting_claims(), [])
        self.assertEqual(len(self.sql.list_descriptor_claims()), 1 + 3)

    def test_a_chain_of_waiting_claims_passes_in_one_retry(self):
        # The pair of the claim is a derived claim that waits for a root claim.
        three = _descriptor(b"leaf three")
        bibliography = self.bibliography + [three]
        top_a, top_b = _descriptor(b"top=", 2), _descriptor(b"top=", 0)
        a_id, b_id = _id(top_a, bibliography), _id(top_b, bibliography)
        l3 = _id(three, bibliography)
        # top_b is top_a with the leaf three replaced by the leaf one.
        self.assertEqual(dc.verify_derivation(
            _pair(top_a, top_b), _derivation((three, self.one)), bibliography, {b_id},
            sql=self.sql), dc.WAITING)
        self.assertEqual(self.verify(), dc.WAITING)
        dc.add_claim(l3, self.l1, dc.EQUAL, dc.OPERATOR, sql=self.sql)
        self.accept_pair()
        self.assertEqual(dc.waiting_claims(), [])
        self.assertIsNotNone(self.sql.get_descriptor_claim(a_id, b_id, dc.EQUAL))
        self.assertIsNotNone(self.sql.get_descriptor_claim(self.a, self.b, dc.EQUAL))

    def test_a_changed_byte_is_refused(self):
        self.accept_pair()
        bad = _descriptor(b"name!", 1)
        self.local = {_id(bad, self.bibliography)}
        self.assertEqual(self.verify(pair=_pair(self.first, bad)), dc.REFUSED)
        self.assertEqual(self.sql.get_descriptor_claim(
            self.a, next(iter(self.local)), dc.EQUAL), None)

    def test_a_replacement_that_misses_a_place_is_refused(self):
        self.accept_pair()
        self.assertEqual(self.verify(_derivation((self.two, self.one))), dc.REFUSED)

    def test_an_old_descriptor_is_found_by_structure_and_not_by_its_index(self):
        self.accept_pair()
        # The same leaf one two times in the bibliography: the pair names the second entry.
        bibliography = self.bibliography + [_descriptor(b"leaf one")]
        self.assertEqual(self.verify(
            pair=_pair(_descriptor(b"name=", 2), self.second), bibliography=bibliography),
            dc.VERIFIED)

    def test_the_content_must_follow_the_rule(self):
        self.accept_pair()
        self.assertEqual(self.verify(b""), dc.NO_DERIVATION)
        for content in (
                b"\xff",                                             # not the message
                _derivation((_descriptor(), self.two)),             # a descriptor with no part
                _derivation((_descriptor(b"a", b"b"), self.two)),   # not in normal form
                _derivation((_descriptor(7), self.two)),            # a ref out of range
                _derivation((self.one, self.two), (self.one, self.one))):  # one old, two pairs
            self.assertEqual(self.verify(content), dc.REFUSED, content)
        self.assertEqual(self.verify(bibliography=[_descriptor(b"x", 0), self.two]),
                         dc.REFUSED)                                # a cycle

    def test_a_pair_that_replaces_nothing_is_refused(self):
        self.accept_pair()
        three = _descriptor(b"leaf three")
        for unused in ((three, self.one), (three, three)):  # a pair of equal ones too
            self.assertEqual(self.verify(_derivation((self.one, self.two), unused)),
                             dc.REFUSED, unused)
        self.assertEqual(dc.waiting_claims(), [])
        self.assertIsNone(self.sql.get_descriptor_claim(self.a, self.b, dc.EQUAL))

    def test_a_pair_for_a_nested_reference_is_refused(self):
        self.accept_pair()
        three = _descriptor(b"leaf three")
        # The leaf one is in the entry 2 only, and not a direct reference of the first one.
        bibliography = self.bibliography + [_descriptor(b"mid=", 0), three]
        first, second = _descriptor(2, b" ", 3), _descriptor(2, b" ", 1)
        self.local = {_id(second, bibliography)}
        self.assertEqual(self.verify(
            _derivation((three, self.two), (self.one, self.two)),
            pair=_pair(first, second), bibliography=bibliography), dc.REFUSED)
        self.assertEqual(dc.waiting_claims(), [])

    def test_the_replacement_is_one_pass(self):
        swap = _derivation((self.one, self.two), (self.two, self.one))
        read = dc.read_derivation(
            _pair(_descriptor(0, b" ", 1), _descriptor(1, b" ", 0)), swap, self.bibliography)
        self.assertEqual(read[2], tuple(sorted([(self.l1, self.l2), (self.l2, self.l1)])))

    def test_two_local_formals_or_none_are_refused(self):
        self.accept_pair()
        self.local = {self.a, self.b}
        self.assertEqual(self.verify(), dc.REFUSED)
        self.local = set()
        self.assertEqual(self.verify(), dc.REFUSED)

    def test_a_derivation_cannot_merge_two_local_formals(self):
        self.accept_pair()
        other = "1" * 64
        self.assertTrue(self.sql.insert_descriptor_claim(self.a, other, dc.EQUAL, "root"))
        self.assertEqual(self.verify(), dc.REFUSED)
        self.assertIsNone(self.sql.get_descriptor_claim(self.a, self.b, dc.EQUAL))

    def test_a_second_source_keeps_the_grade_of_the_strongest(self):
        self.accept_pair()
        self.assertEqual(self.verify(), dc.VERIFIED)
        dc.add_claim(self.a, self.b, dc.EQUAL, dc.OPERATOR, sql=self.sql)
        self.assertEqual(self.sql.get_descriptor_claim(self.a, self.b, dc.EQUAL)["trust"],
                         dc.ROOT)

    def test_a_failed_basis_write_removes_the_derived_claims(self):
        self.accept_pair()
        with mock.patch.object(type(self.sql), "put_descriptor_claim_basis",
                               return_value=False):
            self.assertEqual(self.verify(), dc.REFUSED)
        for kind in dc.KINDS:
            self.assertIsNone(self.sql.get_descriptor_claim(self.a, self.b, kind))
        self.assertEqual([r for r in self.sql.list_descriptor_claim_sources()
                          if r["source"] == dc.DERIVATION], [])
        self.assertEqual(self.sql.list_descriptor_claim_basis(), [])

    def test_waiting_list_is_bounded(self):
        # The pair of each claim is not accepted, so both claims wait.
        with mock.patch.object(dc, "MAX_WAITING", 1):
            self.assertEqual(self.verify(), dc.WAITING)
            self.assertEqual(self.verify(_derivation((self.two, self.one)),
                                         pair=_pair(self.second, self.first)), dc.WAITING)
            self.assertEqual(list(dc._WAITING), [(self.b, self.a, ((self.l2, self.l1),))])

    def test_waiting_list_has_a_bound_of_pairs(self):
        with mock.patch.object(dc, "MAX_KEPT_PAIRS", 1):
            self.assertEqual(self.verify(), dc.WAITING)
            self.assertEqual(self.verify(_derivation((self.two, self.one)),
                                         pair=_pair(self.second, self.first)), dc.WAITING)
            self.assertEqual(list(dc._WAITING), [(self.b, self.a, ((self.l2, self.l1),))])

    def test_a_very_large_entry_does_not_empty_the_list(self):
        kept = OrderedDict((name, (None, None, ("pair",) * size, None)) for name, size in
                           (("a", 1), ("big", 9), ("b", 1)))
        with mock.patch.object(dc, "MAX_KEPT_PAIRS", 2):
            dc._trim(kept)
            self.assertEqual(list(kept), ["a", "big", "b"])

            # Only one such entry stays, and the sum of the others has its limit.
            kept["big2"] = (None, None, ("pair",) * 9, None)
            kept["c"] = (None, None, ("pair",), None)
            dc._trim(kept)
            self.assertEqual(list(kept), ["b", "big2", "c"])

    def test_the_newest_waiting_claim_stays_over_the_bound(self):
        with mock.patch.object(dc, "MAX_KEPT_PAIRS", 0):
            self.assertEqual(self.verify(), dc.WAITING)
            self.assertEqual(len(dc._WAITING), 1)


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class DerivedReputationTests(unittest.TestCase):
    """A derived claim counts the weakest claim of its basis."""

    setUp = VerifierTests.setUp

    def _derive(self):
        return dc.verify_derivation(
            _pair(self.first, self.second), _derivation((self.one, self.two)),
            self.bibliography, {self.b, self.l2}, self.sql)

    def _leaf(self, score, kind=dc.EQUAL):
        dc.add_claim(self.l1, self.l2, kind, dc.OPINION, reputation=score, sql=self.sql)

    def _derived(self):
        return [self.sql.get_descriptor_claim(self.a, self.b, kind)["reputation"]
                for kind in dc.KINDS]

    def test_the_weakest_claim_of_the_basis(self):
        self._leaf(0.8, dc.REMOTE_SUBSET)
        self._leaf(0.6, dc.LOCAL_SUBSET)
        self.assertEqual(self._derive(), dc.VERIFIED)
        self.assertEqual(self._derived(), [0.6] * 3)

    def test_it_follows_the_score_of_the_basis(self):
        self._leaf(0.8)
        self._derive()
        self.assertEqual(self._derived(), [0.8] * 3)
        self._leaf(0.6)
        self.assertEqual(self._derived(), [0.6] * 3)

    def test_a_root_basis_counts_one(self):
        dc.add_claim(self.l1, self.l2, dc.EQUAL, dc.OPERATOR, sql=self.sql)
        self._derive()
        self.assertEqual(self._derived(), [1.0] * 3)

    def test_a_claim_that_loses_its_direct_source_is_scored_again(self):
        self._leaf(0.6)
        self._derive()
        dc.add_claim(self.a, self.b, dc.EQUAL, dc.OPINION, reputation=0.9, sql=self.sql)
        row = self.sql.get_descriptor_claim(self.a, self.b, dc.EQUAL)
        self.assertEqual((row["trust"], row["reputation"]), (dc.REPUTATION, 0.9))
        row = dc.remove_source(self.a, self.b, dc.EQUAL, dc.OPINION, self.sql)
        self.assertEqual((row["trust"], row["reputation"]), (dc.DERIVED, 0.6))

    def test_a_basis_that_keeps_another_source_scores_its_dependents_again(self):
        self._leaf(0.6)
        dc.add_claim(self.l1, self.l2, dc.EQUAL, dc.OPERATOR, sql=self.sql)
        self._derive()
        self.assertEqual(self._derived(), [1.0] * 3)
        dc.remove_source(self.l1, self.l2, dc.EQUAL, dc.OPERATOR, self.sql)
        self.assertEqual(self._derived(), [0.6] * 3)

    def test_a_chain_keeps_the_reputation_of_its_weakest_claim(self):
        self._leaf(0.8)
        self._derive()
        # C is D with A replaced by B: its basis is the derived claim of A and B.
        third, fourth = _descriptor(b"over=", 2), _descriptor(b"over=", 3)
        bibliography = [self.one, self.two, self.first, self.second]
        local = _id(fourth, bibliography)
        self.assertEqual(dc.verify_derivation(
            _pair(third, fourth), _derivation((self.first, self.second)), bibliography,
            {local, self.b}, self.sql), dc.VERIFIED)
        row = self.sql.get_descriptor_claim(_id(third, bibliography), local, dc.EQUAL)
        self.assertEqual(row["reputation"], 0.8)

    def test_a_cycle_of_derivations_is_refused(self):
        # B is A with the leaf one replaced by the leaf two. D is C with A replaced by B.
        self._leaf(0.8)
        self.assertEqual(self._derive(), dc.VERIFIED)
        third, fourth = _descriptor(b"over=", 2), _descriptor(b"over=", 3)
        bibliography = [self.one, self.two, self.first, self.second]
        c, d = _id(third, bibliography), _id(fourth, bibliography)
        local = {self.l2, self.b, d}
        self.assertEqual(dc.verify_derivation(
            _pair(third, fourth), _derivation((self.first, self.second)), bibliography,
            local, self.sql), dc.VERIFIED)
        # The pair (C, D) replaces nothing in A: it would close a cycle.
        self.assertEqual(dc.verify_derivation(
            _pair(self.first, self.second),
            _derivation((self.one, self.two), (third, fourth)), bibliography,
            local, self.sql), dc.REFUSED)
        self.assertEqual(self._derived(), [0.8] * 3)
        for kind in dc.KINDS:
            self.assertEqual(
                self.sql.get_descriptor_claim(c, d, kind)["reputation"], 0.8)

    def test_a_stored_score_is_calculated_again(self):
        self._leaf(0.8)
        self._derive()
        for kind in dc.KINDS:
            self.sql.update_descriptor_claim(self.a, self.b, kind, dc.DERIVED, 0.4)
        # Each refresh of the claims ends with this call, also when nothing changed.
        dc.retry_waiting(self.sql)
        self.assertEqual(self._derived(), [0.8] * 3)


if __name__ == "__main__":
    unittest.main()
