"""The number that sets the price of a new client only goes up (issue #796): a client that
is deleted, or a restart of the node, does not make the next client cheaper."""
import os
import sqlite3
import tempfile
import unittest
from unittest import mock
from uuid import uuid4

from tests.config_bootstrap import load_example_config
load_example_config()

from src.database import migrate
from src.database.sql_connection import SQLConnection, TRACEABILITY_TABLES
from src.manager import maintain, manager


class ClientPriceTests(unittest.TestCase):
    def setUp(self):
        handle, self.path = tempfile.mkstemp(prefix="nodo-client-counter-", suffix=".db")
        os.close(handle)
        self.addCleanup(os.remove, self.path)
        self.sc = SQLConnection()
        self._open()
        for name, value in (("work_free_clients", 2), ("clients_per_difficulty_step", 2)):
            patch = mock.patch.object(manager, name, return_value=value)
            patch.start()
            self.addCleanup(patch.stop)

    def _open(self):
        """Open the file as a node that starts does."""
        connection = sqlite3.connect(self.path, check_same_thread=False)
        connection.row_factory = sqlite3.Row
        migrate.ensure_tables(connection.cursor(), ("clients", "balance_movements"))
        migrate.ensure_tables(connection.cursor(), TRACEABILITY_TABLES)
        connection.commit()
        patch = mock.patch.object(type(self.sc), "_connection", connection)
        patch.start()
        self.connection = connection
        self.addCleanup(connection.close)
        self.addCleanup(patch.stop)

    def _price(self):
        """The difficulty that a stranger gets now; 0 when the client is free."""
        with mock.patch.object(manager, "current_difficulty",
                               wraps=manager.current_difficulty) as difficulty, \
                mock.patch.object(manager, "_created_client"), \
                mock.patch.object(manager, "server_secret", return_value=b"s" * 32):
            manager.generate_client_or_pow_required(client_seed=uuid4().hex)
        difficulty.assert_called_once()
        return manager.current_difficulty(**difficulty.call_args.kwargs)

    def _add(self, *names):
        for name in names:
            self.sc.add_client(name, 0, None)

    def test_the_price_does_not_go_down_when_clients_expire(self):
        self._add("a", "b", "c", "d")
        self.assertEqual(self._price(), 2)
        with mock.patch.object(SQLConnection, "client_expired", return_value=True):
            maintain.maintain_clients()
        self.assertEqual(self.sc.get_clients_id(), [])
        self.assertEqual(self._price(), 2)

    def test_the_price_does_not_go_down_after_a_restart(self):
        self._add("a", "b", "c", "d")
        for name in ("a", "b", "c", "d"):
            self.sc.delete_client(name)
        self._open()
        self.assertEqual(self._price(), 2)

    def test_each_client_counts_one_time(self):
        for number in range(5):
            self._add(f"n{number}")
            self.sc.delete_client(f"n{number}")
            self.assertEqual(self.sc.count_clients_created(), number + 1)

    def test_a_client_that_is_not_stored_does_not_count(self):
        self._add("a")
        with self.assertRaises(Exception):
            self._add("a")
        self.assertEqual(self.sc.count_clients_created(), 1)

    def test_a_node_with_no_client_starts_at_zero(self):
        self.assertEqual(self.sc.count_clients_created(), 0)
        self.assertEqual(self._price(), 0)

    def test_a_database_with_clients_and_no_counter_starts_at_the_clients_it_has(self):
        self.connection.executemany("INSERT INTO clients (id, balance_mu) VALUES (?, '0')",
                                    [("a",), ("b",), ("c",)])
        self.assertEqual(self.sc.count_clients_created(), 3)
        self._add("d")
        for name in ("a", "b", "c", "d"):
            self.sc.delete_client(name)
        self.assertEqual(self.sc.count_clients_created(), 4)


if __name__ == "__main__":
    unittest.main()
