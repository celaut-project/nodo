"""The access functions of descriptor claims (#758): rules on a real SQLite file."""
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
    from src.utils import descriptor_claims as dc
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc

REMOTE = "a" * 64
LOCAL = "b" * 64
OTHER = "c" * 64
NAMES = ("descriptor_claim", "descriptor_claim_basis", "descriptor_claim_source")


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class DescriptorClaimsTests(unittest.TestCase):
    def setUp(self):
        handle, self.path = tempfile.mkstemp(prefix="nodo-claims-", suffix=".db")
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

    def add(self, local=LOCAL, kind=dc.EQUAL, source=dc.OPERATOR, **kw):
        return dc.add_claim(REMOTE, local, kind, source, sql=self.sql, **kw)

    def test_add_claim_stores_the_claim_and_its_source(self):
        claim = self.add(note="studied")
        self.assertEqual(claim["trust"], "root")
        sources = self.sql.get_descriptor_claim_sources(REMOTE, LOCAL, dc.EQUAL)
        self.assertEqual([(r["source"], r["note"]) for r in sources],
                         [("operator", "studied")])

    def test_lookup_by_remote_id(self):
        self.add()
        self.add(local=OTHER, kind=dc.LOCAL_SUBSET)
        found = dc.claims_of_remote(REMOTE, self.sql)
        self.assertEqual({(r["local_id"], r["kind"]) for r in found},
                         {(LOCAL, "equal"), (OTHER, "local_subset")})
        self.assertEqual(dc.claims_of_remote("d" * 64, self.sql), [])

    def test_trust_is_the_highest_grade_of_the_sources(self):
        self.add(source=dc.DERIVATION)
        self.assertEqual(self.sql.get_descriptor_claim(REMOTE, LOCAL, "equal")["trust"],
                         "derived")
        self.add(source=dc.OPINION, reputation=0.7)
        claim = self.sql.get_descriptor_claim(REMOTE, LOCAL, "equal")
        self.assertEqual((claim["trust"], claim["reputation"]), ("reputation", 0.7))
        self.add(source=dc.OPERATOR)
        self.assertEqual(self.sql.get_descriptor_claim(REMOTE, LOCAL, "equal")["trust"],
                         "root")

    def test_removing_one_source_keeps_the_claim_and_lowers_the_grade(self):
        self.add(source=dc.OPERATOR)
        self.add(source=dc.OPINION)
        claim = dc.remove_source(REMOTE, LOCAL, "equal", dc.OPERATOR, self.sql)
        self.assertEqual(claim["trust"], "reputation")

    def test_removing_the_last_source_removes_the_claim(self):
        self.add(source=dc.OPERATOR)
        self.assertIsNone(dc.remove_source(REMOTE, LOCAL, "equal", dc.OPERATOR, self.sql))
        self.assertIsNone(self.sql.get_descriptor_claim(REMOTE, LOCAL, "equal"))
        self.assertEqual(self.sql.list_descriptor_claim_sources(), [])

    def test_removing_a_missing_source_changes_nothing(self):
        self.add(source=dc.OPERATOR)
        claim = dc.remove_source(REMOTE, LOCAL, "equal", dc.OPINION, self.sql)
        self.assertEqual(claim["trust"], "root")

    def test_remove_claim_removes_sources_and_basis_rows(self):
        self.add(source=dc.OPERATOR)
        self.add(source=dc.OPINION)
        self.connection.execute(
            "INSERT INTO descriptor_claim_basis VALUES (?, ?, 'equal', ?, ?, 'equal')",
            (REMOTE, LOCAL, OTHER, OTHER))
        self.connection.commit()
        self.assertTrue(dc.remove_claim(REMOTE, LOCAL, "equal", self.sql))
        tables = dc.list_claims(self.sql)
        self.assertEqual(tables, {"claims": [], "basis": [], "sources": []})
        self.assertFalse(dc.remove_claim(REMOTE, LOCAL, "equal", self.sql))

    def test_updated_at_is_set_again_after_a_change(self):
        self.add()
        self.connection.execute("UPDATE descriptor_claim SET updated_at = '2000-01-01'")
        self.connection.commit()
        self.add(source=dc.OPINION)
        claim = self.sql.get_descriptor_claim(REMOTE, LOCAL, "equal")
        self.assertNotEqual(claim["updated_at"], "2000-01-01")

    def test_list_gives_the_three_tables(self):
        self.add()
        tables = dc.list_claims(self.sql)
        self.assertEqual([len(tables[k]) for k in ("claims", "basis", "sources")], [1, 0, 1])

    def test_a_remote_id_does_not_make_two_local_formals_equal(self):
        self.add(source=dc.OPERATOR)
        with self.assertRaises(dc.ClaimRefused):
            self.add(local=OTHER, source=dc.OPINION)
        self.assertEqual(len(self.sql.list_descriptor_claims()), 1)
        self.assertEqual(len(self.sql.list_descriptor_claim_sources()), 1)

    def test_two_subset_claims_of_one_local_make_it_equal(self):
        self.add(kind=dc.REMOTE_SUBSET)
        self.add(kind=dc.LOCAL_SUBSET)
        with self.assertRaises(dc.ClaimRefused):
            self.add(local=OTHER, kind=dc.EQUAL)
        with self.assertRaises(dc.ClaimRefused):
            self.add(local=OTHER, kind=dc.EQUAL, source=dc.SERVICE)

    # ----- the operator and the claims with no root source (issue #794) -----

    def keys(self):
        return {(r["local_id"], r["kind"], r["source"])
                for r in self.sql.list_descriptor_claim_sources()}

    def test_the_operator_wins_over_an_opinion_and_a_service(self):
        self.add(source=dc.OPINION, reputation=0.9)
        self.add(source=dc.SERVICE)
        claim = self.add(local=OTHER)
        self.assertEqual(claim["trust"], "root")
        self.assertEqual(self.keys(), {(OTHER, "equal", "operator")})
        # The next tick of the indexer cannot add the opinion again.
        with self.assertRaises(dc.ClaimRefused):
            self.add(source=dc.OPINION, reputation=0.9)

    def test_the_operator_wins_over_two_subset_opinions_that_make_an_equality(self):
        self.add(kind=dc.REMOTE_SUBSET, source=dc.OPINION)
        self.add(kind=dc.LOCAL_SUBSET, source=dc.OPINION)
        self.add(local=OTHER)
        self.assertEqual(self.keys(), {(OTHER, "equal", "operator")})

    def test_an_opinion_that_is_not_in_conflict_stays(self):
        self.add(source=dc.OPINION)
        self.add(kind=dc.REMOTE_SUBSET, source=dc.OPINION)
        self.add(local=OTHER)
        self.assertEqual(self.keys(), {(OTHER, "equal", "operator"),
                                       (LOCAL, "remote_subset", "opinion")})

    def test_a_subset_claim_of_the_operator_removes_no_opinion(self):
        self.add(source=dc.OPINION)
        self.add(local=OTHER, kind=dc.REMOTE_SUBSET)
        self.assertEqual(self.keys(), {(LOCAL, "equal", "opinion"),
                                       (OTHER, "remote_subset", "operator")})

    def test_a_claim_with_a_root_source_keeps_its_protection(self):
        self.add()
        self.add(source=dc.OPINION, reputation=0.9)
        before = self.keys()
        with self.assertRaises(dc.ClaimRefused):
            self.add(local=OTHER)
        self.assertEqual(self.keys(), before)

    def test_one_root_subset_stays_and_the_opinion_that_completes_it_goes(self):
        self.add(kind=dc.REMOTE_SUBSET)
        self.add(kind=dc.LOCAL_SUBSET, source=dc.OPINION)
        self.add(local=OTHER)
        self.assertEqual(self.keys(), {(LOCAL, "remote_subset", "operator"),
                                       (OTHER, "equal", "operator")})

    def test_a_refused_claim_of_the_operator_changes_nothing(self):
        # A derivation is not an opinion: the claim stays, so the conflict stays too.
        self.add(source=dc.OPINION)
        self.sql.put_descriptor_claim_source(REMOTE, LOCAL, dc.EQUAL, dc.DERIVATION, None)
        before = self.keys()
        with self.assertRaises(dc.ClaimRefused):
            self.add(local=OTHER)
        self.assertEqual(self.keys(), before)

    def test_only_the_operator_wins(self):
        for source in (dc.OPINION, dc.SERVICE, dc.DERIVATION):
            self.add(source=dc.OPINION)
            with self.assertRaises(dc.ClaimRefused):
                self.add(local=OTHER, source=source)
            self.assertEqual(self.keys(), {(LOCAL, "equal", "opinion")})

    def test_the_cascade_removes_what_needs_the_opinion_that_goes(self):
        self.add(source=dc.OPINION)
        third = "d" * 64
        self.sql.insert_descriptor_claim(third, LOCAL, dc.EQUAL, dc.DERIVED, None)
        self.sql.put_descriptor_claim_source(third, LOCAL, dc.EQUAL, dc.DERIVATION, None)
        self.sql.put_descriptor_claim_basis((third, LOCAL, dc.EQUAL), (REMOTE, LOCAL, dc.EQUAL))
        self.add(local=OTHER)
        self.assertEqual(self.keys(), {(OTHER, "equal", "operator")})

    def test_a_source_that_is_written_again_keeps_its_note_and_its_date(self):
        self.add(note="studied")
        self.connection.execute(
            "UPDATE descriptor_claim_source SET created_at = '2020-01-01 00:00:00'")
        self.add()
        row, = self.sql.get_descriptor_claim_sources(REMOTE, LOCAL, dc.EQUAL)
        self.assertEqual((row["note"], row["created_at"]), ("studied", "2020-01-01 00:00:00"))
        self.add(note="studied again")
        row, = self.sql.get_descriptor_claim_sources(REMOTE, LOCAL, dc.EQUAL)
        self.assertEqual((row["note"], row["created_at"]),
                         ("studied again", "2020-01-01 00:00:00"))

    def test_subset_claims_of_two_local_formals_are_allowed(self):
        self.add(kind=dc.LOCAL_SUBSET)
        self.add(local=OTHER, kind=dc.LOCAL_SUBSET)
        self.assertEqual(len(self.sql.list_descriptor_claims()), 2)

    def test_a_wrong_kind_source_or_id_is_refused(self):
        with self.assertRaises(dc.ClaimRefused):
            self.add(kind="same")
        with self.assertRaises(dc.ClaimRefused):
            self.add(source="friend")
        with self.assertRaises(dc.ClaimRefused):
            dc.add_claim("abc", LOCAL, "equal", "operator", sql=self.sql)
        self.assertEqual(self.sql.list_descriptor_claims(), [])

    def test_highest_grade_of_no_source_is_none(self):
        self.assertIsNone(dc.highest_grade([]))


if __name__ == "__main__":
    unittest.main()
