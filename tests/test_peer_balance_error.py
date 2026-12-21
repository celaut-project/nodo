"""Why our balance on a peer is unknown is kept on the `peer` row (#769).

A failed read stores the reason and the time the failures began. A second failure
in a row moves the reason and not the time. A good read clears both. A database from
before the columns gets them without losing a row, and `nodo peers` shows them.
"""
import sqlite3
import unittest
from unittest.mock import patch

IMPORT_ERROR = None
try:
    from tests.config_bootstrap import load_example_config
    load_example_config()
    from src.database.migrate import create_tables, ensure_columns
    from src.database.sql_connection import SQLConnection, TRACEABILITY_COLUMNS
    from src.manager import metrics as metrics_mod
    from src.commands import peers as peers_mod
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class _Database(unittest.TestCase):
    """An in-memory database with the real schema and one peer."""

    def setUp(self):
        self.sc = SQLConnection()
        self._original_connection = SQLConnection._connection
        connection = sqlite3.connect(":memory:", check_same_thread=False)
        connection.row_factory = sqlite3.Row
        create_tables(connection.cursor())
        connection.execute("INSERT INTO peer (id, balance_mu) VALUES ('peer-a', '5')")
        connection.commit()
        SQLConnection._connection = connection

    def tearDown(self):
        SQLConnection._connection.close()
        SQLConnection._connection = self._original_connection

    def row(self):
        return self.sc.get_peer_by_id("peer-a")


class RecordBalanceErrorTests(_Database):
    def test_a_failure_stores_the_reason_and_the_time(self):
        self.assertTrue(self.sc.record_balance_error("peer-a", "TimeoutError: slow"))
        row = self.row()
        self.assertEqual(row["balance_last_error"], "TimeoutError: slow")
        self.assertTrue(row["balance_error_since"])

    def test_the_last_good_balance_is_left_as_it_was(self):
        self.sc.refresh_balance_for_peer("peer-a", 7)
        before = self.row()
        self.sc.record_balance_error("peer-a", "x")
        after = self.row()
        self.assertEqual(after["balance_mu"], 7)
        self.assertEqual(after["balance_last_update"], before["balance_last_update"])

    def test_a_second_failure_keeps_the_first_time_and_takes_the_new_reason(self):
        self.sc.record_balance_error("peer-a", "first")
        since = self.row()["balance_error_since"]
        self.sc.record_balance_error("peer-a", "second")
        row = self.row()
        self.assertEqual(row["balance_error_since"], since)
        self.assertEqual(row["balance_last_error"], "second")

    def test_a_good_read_clears_both(self):
        self.sc.record_balance_error("peer-a", "x")
        self.sc.refresh_balance_for_peer("peer-a", 9)
        row = self.row()
        self.assertIsNone(row["balance_last_error"])
        self.assertIsNone(row["balance_error_since"])
        self.assertEqual(row["balance_mu"], 9)

    def test_a_series_that_ends_and_begins_again_has_a_new_time(self):
        self.sc.record_balance_error("peer-a", "x")
        self.sc.refresh_balance_for_peer("peer-a", 9)
        self.sc.record_balance_error("peer-a", "y")
        self.assertTrue(self.row()["balance_error_since"])

    def test_a_missing_peer_does_nothing_and_does_not_raise(self):
        self.assertFalse(self.sc.record_balance_error("nobody", "x"))


class FetchRecordsTheErrorTests(_Database):
    def _fetch(self):
        return metrics_mod._fetch_balance_on_peer("peer-a")

    def test_a_failed_read_is_recorded_with_its_type(self):
        with patch.object(metrics_mod, "get_client_id_on_other_peer", return_value="c"), \
                patch.object(metrics_mod, "peer_channel"), \
                patch.object(metrics_mod.BeeClient, "get_client_metrics",
                             side_effect=TimeoutError("slow")), \
                patch.object(metrics_mod, "logger"):
            self.assertIsNone(self._fetch())
        self.assertIn("TimeoutError", self.row()["balance_last_error"])
        self.assertEqual(metrics_mod.balance_error_on_peer("peer-a")[1],
                         self.row()["balance_last_error"])

    def test_no_client_id_is_recorded(self):
        with patch.object(metrics_mod, "get_client_id_on_other_peer", return_value=None), \
                patch.object(metrics_mod, "logger"):
            self.assertIsNone(self._fetch())
        self.assertEqual(self.row()["balance_last_error"], "no client_id on the peer")

    def test_a_good_read_after_a_failure_clears_it(self):
        from protos import celaut_pb2 as celaut
        self.sc.record_balance_error("peer-a", "x")
        with patch.object(metrics_mod, "get_client_id_on_other_peer", return_value="c"), \
                patch.object(metrics_mod, "peer_channel"), \
                patch.object(metrics_mod.BeeClient, "get_client_metrics",
                             return_value=celaut.Amount(n="3")):
            self.assertEqual(self._fetch(), 3)
        self.assertIsNone(metrics_mod.balance_error_on_peer("peer-a"))

    def test_an_unconvertible_balance_is_not_a_read_failure(self):
        # The balance was read; only the conversion is missing (see #683).
        from protos import celaut_pb2 as celaut
        with patch.object(metrics_mod.sc, "get_peer_by_id", return_value=None), \
                patch("src.payment_system.mu_conversion.matching_payment_system",
                      side_effect=ValueError("none")), \
                patch.object(metrics_mod, "get_client_id_on_other_peer", return_value="c"), \
                patch.object(metrics_mod, "peer_channel"), \
                patch.object(metrics_mod.BeeClient, "get_client_metrics",
                             return_value=celaut.Amount(n="3")), \
                patch.object(metrics_mod, "logger"), \
                patch.object(metrics_mod.sc, "refresh_balance_for_peer", return_value=True), \
                patch.object(metrics_mod.sc, "record_balance_error") as record:
            self.assertIsNone(metrics_mod.balance_on_other_peer("peer-a"))
        record.assert_not_called()


class UpgradeTests(unittest.TestCase):
    OLD_PEER = "CREATE TABLE peer (id TEXT PRIMARY KEY, balance_mu TEXT, balance_last_update DATETIME)"

    @unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
    def test_an_old_peer_table_gets_the_columns_and_keeps_its_rows(self):
        connection = sqlite3.connect(":memory:")
        self.addCleanup(connection.close)
        connection.execute(self.OLD_PEER)
        connection.execute("INSERT INTO peer VALUES ('p', '5', '2026-01-01T00:00:00')")
        cursor = connection.cursor()
        ensure_columns(cursor, "peer", TRACEABILITY_COLUMNS["peer"])
        ensure_columns(cursor, "peer", TRACEABILITY_COLUMNS["peer"])  # idempotent
        row = connection.execute(
            "SELECT id, balance_mu, balance_last_error, balance_error_since FROM peer"
        ).fetchall()
        self.assertEqual(row, [("p", "5", None, None)])


class PeersCommandTests(_Database):
    def _record(self):
        with patch.object(peers_mod, "sq"), patch.object(
            peers_mod, "_balance_in_local_mu", return_value=5
        ):
            return peers_mod._peer_records(SQLConnection._connection)[0]

    def test_the_record_and_the_listing_show_the_unknown_state(self):
        self.sc.record_balance_error("peer-a", "TimeoutError (DEADLINE_EXCEEDED): slow")
        record = self._record()
        self.assertEqual(record["balance_last_error"], "TimeoutError (DEADLINE_EXCEEDED): slow")
        self.assertTrue(record["balance_error_since"])

    def test_nothing_extra_is_printed_when_the_last_read_succeeded(self):
        import io
        from contextlib import redirect_stdout
        record = self._record()
        self.assertIsNone(record["balance_last_error"])
        out = io.StringIO()
        with redirect_stdout(out), patch.object(peers_mod, "format_mu", return_value="5"):
            peers_mod._print_peer(record)
        self.assertNotIn("Balance unknown", out.getvalue())

    def test_the_listing_says_why_and_since_when(self):
        import io
        from contextlib import redirect_stdout
        self.sc.record_balance_error("peer-a", "boom")
        record = self._record()
        out = io.StringIO()
        with redirect_stdout(out), patch.object(peers_mod, "format_mu", return_value="5"):
            peers_mod._print_peer(record)
        self.assertIn("Balance unknown since", out.getvalue())
        self.assertIn("boom", out.getvalue())


if __name__ == "__main__":
    unittest.main()
