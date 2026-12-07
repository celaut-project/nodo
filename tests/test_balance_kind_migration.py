"""Chains that hold a row of a kind with an old descriptor text (#704).

The hash of a movement covers the descriptor of its kind. The descriptors of ``refund``
and ``stop`` changed in #704. A chain that an older build wrote, with a refund then a
stop, did not pass the page checks after that change: the node put aside such chains
(``hash_rule`` 0), as it did at the first change of the hash.
"""
import os
import sqlite3
import tempfile
import time
import unittest

IMPORT_ERROR = None
try:
    from tests.config_bootstrap import load_example_config

    load_example_config()
    from src.database import ledger
    from src.database.migrate import create_tables
    from src.database.sql_connection import SQLConnection
    from src.manager import balance_statement, statement_check
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc


def _old_descriptor(stem):
    """The descriptor of ``stem`` as an older build had it: for ``refund`` and ``stop``,
    another formal, so that the hash of a row is not the one of today."""
    from protos import celaut_pb2
    message = celaut_pb2.Descriptor.FromString(_CURRENT(stem))
    if stem in ("refund", "stop"):
        message.formal = bytes(message.formal) + b"old"
    return message.SerializeToString()


if IMPORT_ERROR is None:
    _CURRENT = ledger._kind_descriptor


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class OldKindRowsTests(unittest.TestCase):

    def setUp(self):
        self.sc = SQLConnection()
        self._original = SQLConnection._connection
        self.directory = tempfile.TemporaryDirectory()
        self.connection = sqlite3.connect(
            os.path.join(self.directory.name, "db.sqlite"), check_same_thread=False)
        self.connection.row_factory = sqlite3.Row
        create_tables(self.connection.cursor())
        self.connection.commit()
        SQLConnection._connection = self.connection
        self.sc.add_client("c1", 1000, None)
        self.sc.add_local_instance(
            father_id="c1", container_ip="10.0.0.2", container_id="kid", name="kid",
            balance_mu=300, serialized_instance="", service_id="s", virtualizer="ch",
            disk_space=0, envs="", movements=None)
        self.addCleanup(self.cleanup)

    def cleanup(self):
        ledger._kind_descriptor = _CURRENT
        ledger._stems_by_formal.cache_clear()
        self.connection.close()
        SQLConnection._connection = self._original
        self.directory.cleanup()

    def write_old(self):
        """A refund then a stop, written with the old text of the two kinds."""
        ledger._kind_descriptor = _old_descriptor
        try:
            self.sc.settle_stop("kid", "exited", father_id="c1")
        finally:
            ledger._kind_descriptor = _CURRENT

    def page_problem(self, account):
        statement = balance_statement._answer_account("c1", account, 1, 0, True, with_dead=True)
        chain = statement_check.verify_chain(
            statement, statement_check.NO_MARK, now=time.time(), from_seq=1)
        return chain.problem

    def rules(self, account):
        return [r["hash_rule"] for r in self.connection.execute(
            "SELECT hash_rule FROM balance_movements WHERE account_id = ? ORDER BY seq",
            (account,))]

    def test_a_chain_written_now_passes_the_page_checks(self):
        self.sc.settle_stop("kid", "exited", father_id="c1")

        self.assertIsNone(self.page_problem("kid"))
        self.assertIsNone(self.page_problem("c1"))

    def test_a_chain_with_the_old_text_fails_the_page_checks_until_it_is_put_aside(self):
        # The case that the review found: nothing but the descriptor changed.
        self.write_old()
        self.assertIn("does not hang", self.page_problem("kid"))
        self.assertIn("does not hang", self.page_problem("c1"))

        create_tables(self.connection.cursor())

        self.assertEqual(self.rules("kid"), [0, 0, 0])
        self.assertTrue(all(rule == 0 for rule in self.rules("c1")))
        self.assertIsNone(self.page_problem("kid"))
        self.assertIsNone(self.page_problem("c1"))

    def test_a_row_after_the_old_ones_hangs_from_the_genesis(self):
        self.write_old()
        create_tables(self.connection.cursor())

        self.sc.move_balance("c1", 5, ledger.DEPOSIT)

        row = self.connection.execute(
            "SELECT prev_hash, hash_rule FROM balance_movements WHERE account_id = 'c1' "
            "AND kind = 'deposit'").fetchone()
        self.assertEqual(row["hash_rule"], 1)
        self.assertEqual(row["prev_hash"], ledger.genesis_hash("c1"))
        self.assertIsNone(self.page_problem("c1"))

    def test_the_step_does_not_touch_a_chain_written_now(self):
        self.sc.settle_stop("kid", "exited", father_id="c1")

        create_tables(self.connection.cursor())
        create_tables(self.connection.cursor())

        self.assertTrue(all(rule == 1 for rule in self.rules("kid") + self.rules("c1")))


if __name__ == "__main__":
    unittest.main()
