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
    from src.utils import descriptor_claims as dc
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc

REMOTE = "sha256:" + "a" * 64
LOCAL = "sha256:" + "b" * 64
OTHER = "sha256:" + "c" * 64
THIRD = "sha256:" + "d" * 64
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

    def basis(self, claim, pair):
        self.assertTrue(self.sql.put_descriptor_claim_basis(claim, pair))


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


if __name__ == "__main__":
    unittest.main()
