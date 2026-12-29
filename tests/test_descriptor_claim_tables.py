"""The tables of descriptor claims (#758): migration and CHECK constraints."""
import sqlite3
import unittest

IMPORT_ERROR = None
try:
    from tests.config_bootstrap import load_example_config
    load_example_config()
    from src.database import migrate as migrate_module
    from src.database import sql_connection
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc

REMOTE = "sha256:" + "a" * 64
LOCAL = "sha256:" + "b" * 64
TABLES = ("descriptor_claim", "descriptor_claim_basis", "descriptor_claim_source")


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class DescriptorClaimTablesTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        migrate_module.ensure_tables(self.db.cursor(), TABLES)

    def names(self, kind="table"):
        rows = self.db.execute("SELECT name FROM sqlite_master WHERE type=?", (kind,))
        return {r[0] for r in rows}

    def test_ensure_tables_creates_the_three_tables_and_the_index(self):
        self.assertTrue(set(TABLES) <= self.names())
        self.assertIn("idx_descriptor_claim_remote", self.names("index"))

    def test_the_names_are_in_the_list_of_an_upgraded_node(self):
        listed = set(sql_connection.TRACEABILITY_TABLES)
        self.assertTrue(set(TABLES) <= listed)

    def test_create_tables_is_idempotent(self):
        migrate_module.ensure_tables(self.db.cursor(), TABLES)
        migrate_module.ensure_tables(self.db.cursor(), TABLES)

    def claim(self, kind="equal", trust="root"):
        return (
            "INSERT INTO descriptor_claim (remote_id, local_id, kind, trust) "
            f"VALUES ('{REMOTE}', '{LOCAL}', '{kind}', '{trust}')"
        )

    def test_a_right_claim_is_stored_and_its_key_is_unique(self):
        for kind in ("equal", "remote_subset", "local_subset"):
            self.db.execute(self.claim(kind))
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute(self.claim("equal"))

    def test_claim_refuses_a_wrong_kind(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute(self.claim(kind="synonym"))

    def test_claim_refuses_a_wrong_trust(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute(self.claim(trust="signed"))

    def source(self, kind="equal", source="operator"):
        return (
            "INSERT INTO descriptor_claim_source (remote_id, local_id, kind, source) "
            f"VALUES ('{REMOTE}', '{LOCAL}', '{kind}', '{source}')"
        )

    def test_source_accepts_the_four_sources_and_keeps_the_key_unique(self):
        for source in ("operator", "opinion", "derivation", "service"):
            self.db.execute(self.source(source=source))
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute(self.source(source="operator"))

    def test_source_refuses_a_wrong_source_or_kind(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute(self.source(source="project"))
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute(self.source(kind="subset"))

    def test_basis_refuses_a_wrong_kind_on_each_side(self):
        sql = (
            "INSERT INTO descriptor_claim_basis (claim_remote_id, claim_local_id, "
            "claim_kind, proof, pair_remote_id, pair_local_id, pair_kind) "
            f"VALUES ('{REMOTE}', '{LOCAL}', ?, 'p', '{REMOTE}', '{LOCAL}', ?)"
        )
        self.db.execute(sql, ("equal", "local_subset"))
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute(sql, ("x", "equal"))
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute(sql, ("equal", "x"))

    def test_the_full_migration_creates_the_tables(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        migrate_module.create_tables(db.cursor())
        found = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertTrue(set(TABLES) <= found)


if __name__ == "__main__":
    unittest.main()
