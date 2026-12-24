"""The readers of the database that see rows one at a time do not hold all of them: a
message with a bibliography can have many MB."""
import io
import os
import sqlite3
import tracemalloc
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from tests.own_process import in_own_process

IMPORT_ERROR = None
try:
    from tests.config_bootstrap import load_example_config
    load_example_config()
    from protos import celaut_pb2 as celaut
    from src.commands import instances as instances_cmd
    from src.core_services import runtime
    from src.database.migrate import create_tables
    from src.database.sql_connection import SQLConnection
    from src.utils import descriptor_store
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc

SIZE = 4 * 1024 * 1024
ROWS = 8


def _signed() -> bytes:
    return celaut.Signed(signature=os.urandom(SIZE)).SerializeToString()


def _peak(work):
    """``(result, peak)`` of ``work()``."""
    tracemalloc.start()
    try:
        return work(), tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class ReaderTests(unittest.TestCase):

    def setUp(self):
        self.connection = sqlite3.connect(":memory:", check_same_thread=False)
        self.connection.row_factory = sqlite3.Row
        create_tables(self.connection.cursor())
        self.connection.commit()
        original = SQLConnection._connection
        SQLConnection._connection = self.connection
        self.addCleanup(setattr, SQLConnection, "_connection", original)
        self.sql = SQLConnection()

    def _successions(self):
        for n in range(ROWS):
            self.sql.put_succession(f"old-{n}", f"new-{n}", 1, 0, _signed(), _signed(), seen_at=n)

    def _evidence(self):
        for n in range(ROWS):
            data = celaut.FaultEvidence(evidence=[celaut.Signed(signature=os.urandom(SIZE))])
            self.assertTrue(self.sql.record_fault_evidence(
                f"accused-{n}", "reason", "account", n, "digest", data.SerializeToString(), "own"))

    @in_own_process
    def test_the_successions_are_read_one_at_a_time(self):
        self._successions()

        read, peak = _peak(lambda: [row["old_id"] for row in self.sql.get_successions()
                                    if len(row["by_old"]) > SIZE])

        self.assertEqual(read, [f"old-{n}" for n in range(ROWS)])
        self.assertLess(peak, 8 * SIZE)  # One row is two messages; all of them are 16.

    def test_the_limit_and_a_deleted_succession(self):
        self._successions()
        rows = self.sql.get_successions(limit=3)
        self.assertEqual(next(rows)["old_id"], "old-0")
        self.sql.delete_succession("old-1")

        self.assertEqual([row["old_id"] for row in rows], ["old-2"])

    @in_own_process
    def test_the_evidences_are_read_one_at_a_time(self):
        self._evidence()

        read, peak = _peak(lambda: sum(len(row["evidence"]) > SIZE
                                       for row in self.sql.get_fault_evidence(ROWS)))

        self.assertEqual(read, ROWS)
        self.assertLess(peak, 4 * SIZE)

    def test_the_references_are_parsed_with_the_lock_free(self):
        self.sql.put_succession("old", "new", 1, 0, celaut.Signed(signature=b"a").SerializeToString(),
                                celaut.Signed(signature=b"b").SerializeToString())
        locked = []

        def parse(*args):
            locked.append(SQLConnection._lock.locked())
            return set()

        with patch.object(descriptor_store, "references_in", side_effect=parse):
            self.sql.descriptor_references()

        self.assertEqual(locked, [False, False])


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class InstanceReaderTests(unittest.TestCase):

    def setUp(self):
        import tempfile
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = directory.name
        self.path = os.path.join(self.directory, "database.sqlite")
        connection = sqlite3.connect(self.path)
        create_tables(connection.cursor())
        for n in range(ROWS):
            # No address: the reader goes through all the rows.
            data = celaut.ServiceInstance(bibliography=[
                celaut.Descriptor(parts=[celaut.Descriptor.Part(text=os.urandom(SIZE))])
            ]).SerializeToString()
            connection.execute(
                "INSERT INTO local_instances (id, name, ip, father_id, balance_mu, mem_limit, "
                "disk_space, serialized_instance, service_id) "
                "VALUES (?, ?, '', 'client', '0', 0, 0, ?, 'service')", (f"vm-{n}", f"name-{n}", data))
        connection.commit()
        connection.close()

    @in_own_process
    def test_the_endpoint_of_a_service_reads_one_instance_at_a_time(self):
        with patch.object(runtime._env_manager, "get", return_value=self.path):
            found, peak = _peak(lambda: runtime.find_running_endpoint("service"))

        self.assertIsNone(found)
        self.assertLess(peak, 4 * SIZE)

    @in_own_process
    def test_the_list_of_instances_does_not_hold_the_instances(self):
        out = io.StringIO()
        with patch.object(instances_cmd, "DATABASE_FILE", self.path), \
                patch.object(instances_cmd, "METADATA", self.directory), \
                patch.object(instances_cmd, "_prune_stale_instances"), \
                patch.object(instances_cmd, "get_vm_runtime_snapshot", return_value={}), \
                redirect_stdout(out):
            _, peak = _peak(lambda: instances_cmd.list_instances())

        self.assertEqual(out.getvalue().count("Name: name-"), ROWS)
        self.assertLess(peak, 4 * SIZE)


if __name__ == "__main__":
    unittest.main()
