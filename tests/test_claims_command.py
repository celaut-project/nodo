"""``nodo claims`` (#758): list, accept and remove on a real SQLite file."""
import io
import json
import os
import sqlite3
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

IMPORT_ERROR = None
try:
    from tests.config_bootstrap import load_example_config
    load_example_config()
    from src.commands import _catalogue as catalogue
    from src.commands import claims as command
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
class ClaimsCommandTests(unittest.TestCase):
    def setUp(self):
        handle, self.path = tempfile.mkstemp(prefix="nodo-claims-", suffix=".db")
        os.close(handle)
        self.addCleanup(os.remove, self.path)
        self.connection = sqlite3.connect(self.path, check_same_thread=False)
        self.connection.row_factory = sqlite3.Row
        cursor = self.connection.cursor()
        for name in NAMES:
            cursor.execute(TABLES[name])
        for index in INDEXES:
            if "descriptor_claim" in index:
                cursor.execute(index)
        self.connection.commit()
        sql = SQLConnection()
        patch = mock.patch.object(type(sql), "_connection", self.connection)
        patch.start()
        self.addCleanup(patch.stop)
        self.addCleanup(self.connection.close)
        patch = mock.patch("src.reputation_system.offchain_proof.local_formal_ids",
                           return_value={LOCAL, OTHER})
        patch.start()
        self.addCleanup(patch.stop)
        dc.forget_cached_claims()

    def _run(self, *argv):
        out = io.StringIO()
        with redirect_stdout(out):
            ok = command.claims(list(argv))
        return ok, out.getvalue()

    def _json(self, *argv):
        ok, text = self._run(*argv, "--json")
        lines = text.strip().splitlines()
        self.assertEqual(len(lines), 1)
        return ok, json.loads(lines[0])

    def test_accept_marks_a_root_claim_with_one_operator_source(self):
        ok, doc = self._json("accept", REMOTE, LOCAL, "--kind", "equal", "--note", "checked")
        self.assertTrue(ok)
        self.assertEqual(doc["claim"]["trust"], "root")
        sources = SQLConnection().get_descriptor_claim_sources(REMOTE, LOCAL, "equal")
        self.assertEqual([(s["source"], s["note"]) for s in sources],
                         [("operator", "checked")])

    def test_accept_without_a_note_stores_none(self):
        self._json("accept", REMOTE, LOCAL, "--kind=remote_subset")
        sources = SQLConnection().get_descriptor_claim_sources(
            REMOTE, LOCAL, "remote_subset")
        self.assertIsNone(sources[0]["note"])

    def test_accept_refuses_a_bad_kind_and_missing_arguments(self):
        for argv in (("accept", REMOTE, LOCAL, "--kind", "same"),
                     ("accept", REMOTE, "--kind", "equal"),
                     ("accept", REMOTE, LOCAL)):
            ok, doc = self._json(*argv)
            self.assertFalse(ok, argv)
            self.assertIn("error", doc)
        self.assertEqual(SQLConnection().list_descriptor_claims(), [])

    def test_accept_refuses_two_local_formals_of_one_remote_id(self):
        self._json("accept", REMOTE, LOCAL, "--kind", "equal")
        ok, doc = self._json("accept", REMOTE, OTHER, "--kind", "equal")
        self.assertFalse(ok)
        self.assertIn("error", doc)
        self.assertEqual(len(SQLConnection().list_descriptor_claims()), 1)

    def test_accept_wins_over_a_claim_of_reputation(self):
        dc.add_claim(REMOTE, LOCAL, "equal", dc.OPINION, reputation=0.9)
        ok, doc = self._json("accept", REMOTE, OTHER, "--kind", "equal")
        self.assertTrue(ok, doc)
        self.assertEqual([(r["local_id"], r["trust"])
                          for r in SQLConnection().list_descriptor_claims()], [(OTHER, "root")])

    def test_accept_refuses_two_local_formals_and_an_unknown_local_id(self):
        unknown = "d" * 64
        for remote, local in ((LOCAL, OTHER), (REMOTE, unknown), (LOCAL, REMOTE)):
            ok, doc = self._json("accept", remote, local, "--kind", "equal")
            self.assertFalse(ok)
            self.assertIn("error", doc)
        self.assertEqual(SQLConnection().list_descriptor_claims(), [])

    def test_remove_drops_the_claim_that_has_only_the_operator_source(self):
        self._json("accept", REMOTE, LOCAL, "--kind", "equal")
        ok, doc = self._json("remove", REMOTE, LOCAL, "--kind", "equal")
        self.assertTrue(ok)
        self.assertTrue(doc["removed"])
        self.assertIsNone(doc["claim"])
        self.assertEqual(SQLConnection().list_descriptor_claims(), [])

    def test_remove_keeps_the_claim_that_has_another_source(self):
        dc.add_claim(REMOTE, LOCAL, "equal", dc.OPINION, reputation=0.9)
        self._json("accept", REMOTE, LOCAL, "--kind", "equal")
        ok, doc = self._json("remove", REMOTE, LOCAL, "--kind", "equal")
        self.assertTrue(ok)
        self.assertEqual(doc["claim"]["trust"], "reputation")

    def test_remove_starts_the_cascade(self):
        self._json("accept", REMOTE, LOCAL, "--kind", "equal")
        sql = SQLConnection()
        sql.insert_descriptor_claim(OTHER, LOCAL, "equal", "derived", None)
        sql.put_descriptor_claim_source(OTHER, LOCAL, "equal", dc.DERIVATION, None)
        sql.put_descriptor_claim_basis((OTHER, LOCAL, "equal"), (REMOTE, LOCAL, "equal"))
        ok, _ = self._json("remove", REMOTE, LOCAL, "--kind", "equal")
        self.assertTrue(ok)
        self.assertEqual(sql.list_descriptor_claims(), [])

    def test_remove_refuses_a_claim_with_no_operator_source(self):
        dc.add_claim(REMOTE, LOCAL, "equal", dc.OPINION, reputation=0.9)
        ok, doc = self._json("remove", REMOTE, LOCAL, "--kind", "equal")
        self.assertFalse(ok)
        self.assertIn("error", doc)
        self.assertEqual(len(SQLConnection().list_descriptor_claims()), 1)

    def test_list_gives_the_three_tables_on_one_line(self):
        self._json("accept", REMOTE, LOCAL, "--kind", "equal")
        with mock.patch.object(catalogue, "connect",
                               side_effect=lambda _: self._reader()), \
                mock.patch("src.utils.config.ConfigManager.get", return_value=self.path):
            ok, doc = self._json("list")
        self.assertTrue(ok)
        self.assertEqual(set(doc) - {"read_at"}, {"claims", "basis", "sources"})
        self.assertEqual(len(doc["claims"]), 1)
        self.assertEqual(doc["sources"][0]["source"], "operator")
        self.assertEqual(doc["basis"], [])

    def _reader(self):
        reader = sqlite3.connect(self.path)
        reader.row_factory = sqlite3.Row
        return reader

    def test_list_of_a_database_with_no_tables_is_empty(self):
        empty = sqlite3.connect(":memory:")
        empty.row_factory = sqlite3.Row
        self.assertEqual(command.read_tables(empty),
                         {"claims": [], "basis": [], "sources": []})

    def test_list_prints_a_readable_form_without_json(self):
        self._json("accept", REMOTE, LOCAL, "--kind", "equal")
        with mock.patch.object(catalogue, "connect",
                               side_effect=lambda _: self._reader()), \
                mock.patch("src.utils.config.ConfigManager.get", return_value=self.path):
            ok, text = self._run("list")
        self.assertTrue(ok)
        self.assertIn("claims (1)", text)
        self.assertIn(REMOTE, text)

    def test_an_unknown_subcommand_prints_the_usage(self):
        ok, doc = self._json("frobnicate")
        self.assertFalse(ok)
        self.assertIn("Usage", doc["error"])


if __name__ == "__main__":
    unittest.main()
