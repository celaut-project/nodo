"""The cascade of the basis of descriptor claims (#758): rules on a real SQLite file."""
import os
import sqlite3
import tempfile
import unittest
from unittest import mock

IMPORT_ERROR = None
try:
    from tests.config_bootstrap import load_example_config
    load_example_config()
    from src.database.migrate import TABLES, INDEXES
    from src.database.sql_connection import SQLConnection
    from protos import celaut_pb2
    from src.utils import descriptor_claims as dc
    from src.utils import formal_parts
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc

REMOTE = "a" * 64
LOCAL = "b" * 64
OTHER = "c" * 64
THIRD = "d" * 64


def _descriptor(*parts):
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


NAMES = ("descriptor_claim", "descriptor_claim_basis", "descriptor_claim_source")


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class CascadeTests(unittest.TestCase):
    def setUp(self):
        handle, self.path = tempfile.mkstemp(prefix="nodo-cascade-", suffix=".db")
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
        dc._BUILT.clear()
        self.addCleanup(dc._WAITING.clear)
        self.addCleanup(dc._BUILT.clear)

    def basis(self, claim, pair, proof="p"):
        self.assertTrue(self.sql.put_descriptor_claim_basis(claim, pair, proof))


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class BasisSqlTests(CascadeTests):
    def test_the_claims_that_need_a_claim_are_found(self):
        base = (REMOTE, LOCAL, "equal")
        self.basis((OTHER, LOCAL, "equal"), base)
        self.basis((OTHER, LOCAL, "local_subset"), base)
        self.basis((THIRD, LOCAL, "equal"), (OTHER, LOCAL, "equal"))
        found = self.sql.get_descriptor_claims_needing(*base)
        self.assertEqual([(r["remote_id"], r["local_id"], r["kind"]) for r in found],
                         [(OTHER, LOCAL, "equal"), (OTHER, LOCAL, "local_subset")])
        self.assertEqual(self.sql.get_descriptor_claims_needing(THIRD, LOCAL, "equal"), [])

    def test_the_basis_rows_of_one_claim_are_removed_alone(self):
        base = (REMOTE, LOCAL, "equal")
        self.basis((OTHER, LOCAL, "equal"), base)
        self.basis((THIRD, LOCAL, "equal"), base)
        self.assertTrue(self.sql.delete_descriptor_claim_basis(OTHER, LOCAL, "equal"))
        left = self.sql.list_descriptor_claim_basis()
        self.assertEqual([r["claim_remote_id"] for r in left], [THIRD])


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class CascadeOfDerivationTests(CascadeTests):
    def setUp(self):
        super().setUp()
        # B is A with the leaf one replaced by the leaf two.
        leaf_one, leaf_two = _descriptor(b"leaf one"), _descriptor(b"leaf two")
        self.bibliography = [leaf_one, leaf_two]
        first, second = _descriptor(b"name=", 0), _descriptor(b"name=", 1)
        self.pair = _pair(first, second)
        self.content = _derivation((leaf_one, leaf_two))
        self.l1 = _id(leaf_one, self.bibliography)
        self.l2 = _id(leaf_two, self.bibliography)
        self.a = _id(first, self.bibliography)
        self.b = _id(second, self.bibliography)

    def derive(self):
        return dc.verify_derivation(self.pair, self.content, self.bibliography,
                                    {self.b}, sql=self.sql)

    def derived(self):
        return [r for r in self.sql.list_descriptor_claims() if r["remote_id"] == self.a]

    def test_removing_a_base_removes_the_derived_claims(self):
        dc.add_claim(self.l1, self.l2, dc.EQUAL, dc.OPERATOR, sql=self.sql)
        self.assertEqual(self.derive(), dc.VERIFIED)
        self.assertEqual(len(self.derived()), 3)
        self.assertTrue(dc.remove_claim(self.l1, self.l2, dc.EQUAL, self.sql))
        self.assertEqual(self.sql.list_descriptor_claims(), [])
        self.assertEqual(self.sql.list_descriptor_claim_basis(), [])
        self.assertEqual(self.sql.list_descriptor_claim_sources(), [])
        # The derivation waits for a new base.
        self.assertEqual(dc.waiting_claims(), [(self.a, self.b)])

    def test_the_claims_that_a_cascade_makes_wait_have_the_bound(self):
        dc.add_claim(self.l1, self.l2, dc.EQUAL, dc.OPERATOR, sql=self.sql)
        self.assertEqual(self.derive(), dc.VERIFIED)
        # One claim waits already.
        dc._WAITING["other"] = (REMOTE, LOCAL, ((OTHER, THIRD),), frozenset({LOCAL}))
        with mock.patch.object(dc, "MAX_WAITING", 1):
            dc.remove_claim(self.l1, self.l2, dc.EQUAL, self.sql)

        self.assertEqual(dc.waiting_claims(), [(self.a, self.b)])

    def test_removing_the_last_source_of_a_base_starts_the_cascade(self):
        dc.add_claim(self.l1, self.l2, dc.EQUAL, dc.OPERATOR, sql=self.sql)
        self.derive()
        self.assertIsNone(dc.remove_source(self.l1, self.l2, dc.EQUAL, dc.OPERATOR, self.sql))
        self.assertEqual(self.derived(), [])

    def test_a_base_that_keeps_a_source_does_not_start_the_cascade(self):
        dc.add_claim(self.l1, self.l2, dc.EQUAL, dc.OPERATOR, sql=self.sql)
        dc.add_claim(self.l1, self.l2, dc.EQUAL, dc.OPINION, sql=self.sql)
        self.derive()
        dc.remove_source(self.l1, self.l2, dc.EQUAL, dc.OPERATOR, self.sql)
        self.assertEqual(len(self.derived()), 3)

    def test_the_node_builds_again_what_still_has_a_basis(self):
        dc.add_claim(self.l1, self.l2, dc.EQUAL, dc.OPERATOR, sql=self.sql)
        dc.add_claim(self.l2, self.l1, dc.EQUAL, dc.OPERATOR, sql=self.sql)
        self.assertEqual(self.derive(), dc.VERIFIED)
        dc.remove_claim(self.l1, self.l2, dc.EQUAL, self.sql)
        self.assertEqual(len(self.derived()), 3)
        self.assertEqual({(r["pair_remote_id"], r["pair_local_id"])
                          for r in self.sql.list_descriptor_claim_basis()},
                         {(self.l2, self.l1)})
        self.assertEqual(dc.waiting_claims(), [])

    def test_a_derived_claim_with_another_source_stays_without_its_basis(self):
        dc.add_claim(self.l1, self.l2, dc.EQUAL, dc.OPERATOR, sql=self.sql)
        self.derive()
        dc.add_claim(self.a, self.b, dc.EQUAL, dc.OPINION, reputation=0.8, sql=self.sql)
        dc.remove_claim(self.l1, self.l2, dc.EQUAL, self.sql)
        claim = self.sql.get_descriptor_claim(self.a, self.b, dc.EQUAL)
        self.assertEqual(claim["trust"], dc.REPUTATION)
        sources = self.sql.get_descriptor_claim_sources(self.a, self.b, dc.EQUAL)
        self.assertEqual([s["source"] for s in sources], [dc.OPINION])
        self.assertEqual(self.sql.list_descriptor_claim_basis(), [])

    def test_a_cascade_reaches_the_claims_of_two_levels(self):
        top = (self.a, self.b, dc.EQUAL)
        self.assertTrue(self.sql.insert_descriptor_claim(*top, dc.DERIVED))
        self.assertTrue(self.sql.put_descriptor_claim_source(*top, dc.DERIVATION))
        self.assertTrue(self.sql.insert_descriptor_claim(self.l1, self.l2, dc.EQUAL, dc.ROOT))
        self.assertTrue(self.sql.put_descriptor_claim_source(
            self.l1, self.l2, dc.EQUAL, dc.OPERATOR))
        low = (self.l1, self.l2, dc.EQUAL)
        self.assertTrue(self.sql.insert_descriptor_claim(
            self.l2, self.l1, dc.EQUAL, dc.DERIVED))
        self.assertTrue(self.sql.put_descriptor_claim_source(
            self.l2, self.l1, dc.EQUAL, dc.DERIVATION))
        middle = (self.l2, self.l1, dc.EQUAL)
        self.basis(middle, low)
        self.basis(top, middle)
        dc.remove_claim(*low, self.sql)
        self.assertEqual(self.sql.list_descriptor_claims(), [])
        self.assertEqual(self.sql.list_descriptor_claim_basis(), [])


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class ProofTests(CascadeTests):
    """Each derivation of a claim is one proof, with its own basis (#926)."""

    def setUp(self):
        super().setUp()
        # B is A with the leaf one replaced by the leaf two. D is C with A replaced by B.
        self.one, self.two = _descriptor(b"leaf one"), _descriptor(b"leaf two")
        self.three, self.four = _descriptor(b"leaf three"), _descriptor(b"leaf four")
        self.first, self.second = _descriptor(b"name=", 0), _descriptor(b"name=", 1)
        self.third, self.fourth = _descriptor(b"over=", 2), _descriptor(b"over=", 3)
        self.bibliography = [self.one, self.two, self.first, self.second,
                             self.three, self.four]
        self.l1, self.l2, self.a, self.b, self.c, self.d, self.l3, self.l4 = (
            _id(x, self.bibliography) for x in (
                self.one, self.two, self.first, self.second, self.third, self.fourth,
                self.three, self.four))
        self.local = {self.l2, self.b, self.d}

    def derive(self, first, second, *pairs):
        return dc.verify_derivation(_pair(first, second), _derivation(*pairs),
                                    self.bibliography, self.local, sql=self.sql)

    def derive_a_b(self, *more):
        self.assertEqual(self.derive(self.first, self.second, (self.one, self.two), *more),
                         dc.VERIFIED)

    def steps_of_the_issue(self):
        dc.add_claim(self.l1, self.l2, dc.EQUAL, dc.OPINION, reputation=0.8, sql=self.sql)
        self.derive_a_b()
        self.assertEqual(self.derive(self.third, self.fourth, (self.first, self.second)),
                         dc.VERIFIED)
        self.derive_a_b((self.third, self.fourth))

    def values(self, remote, local):
        return [self.sql.get_descriptor_claim(remote, local, kind)["reputation"]
                for kind in dc.KINDS]

    def test_a_cycle_of_derivations_does_not_change_the_reputation(self):
        self.steps_of_the_issue()
        self.assertEqual(self.values(self.a, self.b), [0.8] * 3)
        self.assertEqual(self.values(self.c, self.d), [0.8] * 3)

    def test_claims_that_only_a_cycle_supports_leave_with_their_root(self):
        self.steps_of_the_issue()
        dc.remove_claim(self.l1, self.l2, dc.EQUAL, self.sql)
        self.assertEqual(self.sql.list_descriptor_claims(), [])
        self.assertEqual(self.sql.list_descriptor_claim_basis(), [])
        self.assertEqual(self.sql.list_descriptor_claim_sources(), [])

    def two_proofs(self, first_score, second_score):
        """A~B with the pair of L1 and L2, and with that pair and the one of L3 and L4."""
        dc.add_claim(self.l1, self.l2, dc.EQUAL, dc.OPINION, reputation=first_score,
                     sql=self.sql)
        self.derive_a_b()
        dc.add_claim(self.l3, self.l4, dc.EQUAL, dc.OPINION, reputation=second_score,
                     sql=self.sql)
        self.derive_a_b((self.three, self.four))

    def test_a_claim_reads_the_best_of_its_proofs(self):
        self.two_proofs(0.8, 0.3)
        self.assertEqual(self.values(self.a, self.b), [0.8] * 3)

    def test_a_claim_stays_while_one_proof_holds(self):
        self.two_proofs(0.8, 0.3)
        dc._BUILT.clear()  # as after a restart: nothing builds the claims again
        dc.remove_claim(self.l3, self.l4, dc.EQUAL, self.sql)
        self.assertEqual(self.values(self.a, self.b), [0.8] * 3)
        self.assertNotIn(self.l3, {r["pair_remote_id"]
                                   for r in self.sql.list_descriptor_claim_basis()})
        dc.remove_claim(self.l1, self.l2, dc.EQUAL, self.sql)
        self.assertEqual(self.sql.list_descriptor_claims(), [])
        self.assertEqual(self.sql.list_descriptor_claim_basis(), [])

    def test_a_failed_write_of_a_proof_keeps_the_other_proofs(self):
        dc.add_claim(self.l1, self.l2, dc.EQUAL, dc.OPERATOR, sql=self.sql)
        self.derive_a_b()
        dc.add_claim(self.l3, self.l4, dc.EQUAL, dc.OPERATOR, sql=self.sql)
        before = self.sql.list_descriptor_claim_basis()
        with mock.patch.object(type(self.sql), "put_descriptor_claim_basis",
                               return_value=False):
            self.assertEqual(self.derive(self.first, self.second, (self.one, self.two),
                                         (self.three, self.four)), dc.REFUSED)
        self.assertEqual(self.sql.list_descriptor_claim_basis(), before)
        self.assertEqual(self.values(self.a, self.b), [1.0] * 3)

    def test_the_score_is_a_fixed_point_from_the_direct_claims(self):
        direct, x, y, u, v = (("%x" % n) * 64 for n in range(1, 6))
        claim = lambda remote: (remote, LOCAL, dc.EQUAL)
        self.assertTrue(self.sql.insert_descriptor_claim(*claim(direct), dc.REPUTATION, 0.5))
        for remote in (x, y, u, v):
            self.assertTrue(self.sql.insert_descriptor_claim(*claim(remote), dc.DERIVED))
        # X has a direct proof and a proof through Y, and Y needs X. U and V have only
        # each other.
        for of, needs, proof in ((x, direct, "1"), (x, y, "2"), (y, x, "3"),
                                 (u, v, "4"), (v, u, "5")):
            self.assertTrue(self.sql.put_descriptor_claim_basis(
                claim(of), claim(needs), proof))
        dc.score_derived(self.sql)
        self.assertEqual(
            [self.sql.get_descriptor_claim(*claim(r))["reputation"] for r in (x, y, u, v)],
            [0.5, 0.5, 0.0, 0.0])


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class CacheTests(CascadeTests):
    def setUp(self):
        super().setUp()
        dc.forget_cached_claims()
        self.addCleanup(dc.forget_cached_claims)

    def test_the_cache_is_read_once_and_cleared_by_a_write(self):
        dc.add_claim(REMOTE, LOCAL, dc.EQUAL, dc.OPERATOR, sql=self.sql)
        self.assertEqual(list(dc.cached_claims()), [REMOTE])
        self.connection.execute("DELETE FROM descriptor_claim")
        self.connection.commit()
        self.assertEqual(list(dc.cached_claims()), [REMOTE])  # the copy
        dc.forget_cached_claims()
        self.assertEqual(dc.cached_claims(), {})

    def test_each_kind_of_write_clears_the_cache(self):
        dc.add_claim(REMOTE, LOCAL, dc.EQUAL, dc.OPERATOR, sql=self.sql)
        dc.add_claim(REMOTE, LOCAL, dc.EQUAL, dc.OPINION, sql=self.sql)
        dc.cached_claims()
        dc.remove_source(REMOTE, LOCAL, dc.EQUAL, dc.OPERATOR, self.sql)
        self.assertEqual(dc.cached_claims()[REMOTE][0]["trust"], dc.REPUTATION)
        dc.remove_claim(REMOTE, LOCAL, dc.EQUAL, self.sql)
        self.assertEqual(dc.cached_claims(), {})


if __name__ == "__main__":
    unittest.main()
