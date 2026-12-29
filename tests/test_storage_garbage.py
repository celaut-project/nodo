"""``nodo storage:prune_blocks`` (#803): the report, the removal, and the texts of the
descriptor store in the index of the blocks.

Each test has its own registry, block directory, descriptor store and database.
"""
import io
import os
import shutil
import sqlite3
import time
import unittest
from types import SimpleNamespace
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from tests import test_omit_filesystem as node
from tests.test_descriptor_store import descriptor, key_of, with_entries

from bee_rpc import block_builder
from bee_rpc.reader import block_exists, read_block
from bee_rpc.utils import block_pointer, modify_env
from cryptography.hazmat.primitives.asymmetric import ed25519

from protos import celaut_pb2 as celaut
from src.database.migrate import create_tables
from src.database.sql_connection import SQLConnection
from src.reputation_system.contracts.ergo import claim_box
from src.utils import (
    descriptor_block_index as index, descriptor_blocks, descriptor_limit, descriptor_store,
    partial_service,
)

# Big enough to go as a block in a stored service.
TEXT = b"a document that a service and the store hold " * 3000
LEAF = b"a descriptor that only the file of the document names " * 20


class StoreFixture(node.Fixture):
    """A node with a descriptor store, an index of the blocks and a database."""

    def setUp(self):
        super().setUp()
        self.store = os.path.join(self.root, "descriptors")
        for patcher in (
            patch.object(descriptor_store, "store_dir", lambda: self.store),
            patch.object(index, "_built", False),
            patch.object(index, "_rows", {}),
            patch.object(index, "_added", {}),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        # The real function, not the stand-in of the fixture.
        self.sc = SQLConnection()
        original = SQLConnection._connection
        self.connection = sqlite3.connect(":memory:", check_same_thread=False)
        self.connection.row_factory = sqlite3.Row
        create_tables(self.connection.cursor())
        self.connection.commit()
        SQLConnection._connection = self.connection
        self.addCleanup(setattr, SQLConnection, "_connection", original)
        self.addCleanup(self.connection.close)
        patcher = patch.object(
            node.storage_module, "_database_keys", lambda: self.sc.descriptor_references())
        patcher.start()
        self.addCleanup(patcher.stop)
        index.use()
        self.addCleanup(modify_env, resolve_block=index.location)
        self.key = ed25519.Ed25519PrivateKey.generate()

    # --- helpers

    def service_with_a_text(self):
        """A service of the registry with a filesystem block and a text block."""
        service_id, (filesystem,) = self.make_service("svc", b"S")
        directory = os.path.join(self.registry, service_id)
        shutil.rmtree(directory)
        service = celaut.Service()
        service.container.filesystem = block_pointer(
            block_id=bytes.fromhex(filesystem)).SerializeToString()
        service.bibliography.add().parts.add(text=TEXT)
        _, built = block_builder.build_multiblock(service, [bytes.fromhex(filesystem)])
        service_id = node.import_module._compute_service_hash(built, self.spec)
        shutil.move(built, os.path.join(self.registry, service_id))
        with node.Quiet():
            partial_service.keep_blocks(os.path.join(self.registry, service_id))
        [text] = descriptor_blocks.service_blocks(os.path.join(self.registry, service_id))
        shutil.copyfile(os.path.join(self.metadata, os.listdir(self.metadata)[0]),
                        os.path.join(self.metadata, service_id))
        return service_id, filesystem, text


class GarbageTests(StoreFixture):
    def fill(self):
        """A service, a row, and what nothing needs."""
        self.service_id, self.filesystem, self.text = self.service_with_a_text()
        # A row names one descriptor of the store.
        self.signed = with_entries(self.key, descriptor(b"a formal of a row " * 100))
        self.sc.add_peer("a", self.signed)
        self.row_keys = set(os.listdir(self.store))
        # No row names these two: the first one holds the text of the service.
        descriptor_store.compact(with_entries(self.key, descriptor(TEXT, 1), descriptor(LEAF)))
        leaf = descriptor(LEAF)
        self.held = {key_of(leaf), key_of(descriptor(TEXT, 0), [leaf])}
        descriptor_store.compact(with_entries(self.key, descriptor(b"nobody needs this " * 100)))
        [self.stray] = set(os.listdir(self.store)) - self.row_keys - self.held
        self.unused = descriptor_blocks.ensure_block(b"nothing points here " * 50)
        self.age()

    def age(self):
        past = time.time() - 2 * descriptor_store.GARBAGE_AGE_SECONDS
        for name in os.listdir(self.store):
            os.utime(os.path.join(self.store, name), (past, past))

    def state(self):
        out = {}
        for folder in (self.blocks, self.registry, self.store):
            for path in Path(folder).rglob("*"):
                if path.is_file():
                    out[str(path)] = path.read_bytes()
        return out

    def prune(self, remove=False):
        output = io.StringIO()
        with redirect_stdout(output):
            done = node.storage_module.prune_blocks(remove=remove)
        return done, output.getvalue()

    def assert_nothing_is_removed(self):
        before = self.state()
        done, output = self.prune(remove=True)
        self.assertFalse(done, output)
        self.assertIn("Nothing was removed.", output)
        self.assertEqual(self.state(), before)

    # --- report and removal

    def test_the_report_is_the_default_and_removes_nothing(self):
        self.fill()
        before = self.state()
        output = io.StringIO()
        with redirect_stdout(output):
            self.assertTrue(node.storage_module.prune_blocks())
        output = output.getvalue()
        self.assertEqual(self.state(), before)
        self.assertIn(f"Would delete the block {self.unused} (1000 bytes)", output)
        self.assertIn(f"Would delete the descriptor {self.stray} ", output)
        self.assertIn("Would delete 1 block(s) and 1 descriptor(s)", output)
        self.assertIn("Read 1 service(s) of the registry", output)
        for name in (self.filesystem, self.text, *self.row_keys, *self.held):
            self.assertNotIn(name, output)

    def test_after_a_removal_each_service_and_each_signed_has_its_bytes(self):
        self.fill()
        exported = Path(self.export(self.service_id, "before.celaut.bee")).read_bytes()
        done, output = self.prune(remove=True)
        self.assertTrue(done, output)
        self.assertEqual(set(os.listdir(self.blocks)), {self.filesystem, self.text})
        self.assertEqual(set(os.listdir(self.store)), self.row_keys | self.held)
        self.assertEqual(
            Path(self.export(self.service_id, "after.celaut.bee")).read_bytes(), exported)
        self.assertEqual(
            b"".join(claim_box.signed_chunks(self.sc.get_peer_advertisement("a"))), self.signed)

    def test_the_filesystem_of_a_service_is_reported_before_it_is_dropped(self):
        self.fill()
        with patch.object(partial_service, "omit_fs_enabled", lambda: True):
            before = self.state()
            _, output = self.prune()
            self.assertIn(f"Would drop the filesystem of the service {self.service_id}", output)
            self.assertIn(f"Would delete the block {self.filesystem} ", output)
            self.assertEqual(self.state(), before)
            self.assertTrue(self.prune(remove=True)[0])
        self.assertTrue(self.is_partial(self.service_id))
        self.assertEqual(os.listdir(self.blocks), [self.text])

    # --- what cannot be read

    def test_a_service_with_a_bad_manifest(self):
        self.fill()
        os.makedirs(os.path.join(self.registry, "ab" * 32))
        self.assert_nothing_is_removed()

    def test_a_service_with_a_block_that_the_node_does_not_hold(self):
        self.fill()
        os.remove(os.path.join(self.blocks, self.filesystem))
        self.assert_nothing_is_removed()

    def test_a_partial_service_with_no_specification(self):
        self.fill()
        partial_service.mark_partial(self.service_id, self.registry)
        os.remove(os.path.join(self.registry, self.service_id, "wbp.bin"))
        self.assert_nothing_is_removed()

    def test_a_row_that_cannot_be_read(self):
        self.fill()
        for column, value in (("advertisement", b"\xff\xff"),
                              ("advertisement", celaut.Signed(body=b"\xff").SerializeToString())):
            self.connection.execute(f"UPDATE peer SET {column} = ?", (value,))
            self.assert_nothing_is_removed()

    def test_a_table_that_cannot_be_read(self):
        self.fill()
        self.connection.execute("DROP TABLE successions")
        self.assert_nothing_is_removed()

    def test_a_registry_that_cannot_be_read(self):
        self.fill()
        with patch.object(node.storage_module.partial_service, "service_names",
                          side_effect=PermissionError("no")):
            self.assert_nothing_is_removed()

    def test_a_file_of_the_store_that_cannot_be_read(self):
        self.fill()
        Path(self.store, "cd" * 32).write_bytes(b"not parts")
        self.assert_nothing_is_removed()

    def test_the_text_of_a_peer_in_a_chat_row_does_not_stop_a_removal(self):
        self.fill()
        for i, signature in enumerate(("not hexadecimal", "ffff")):
            self.sc.add_chat_message("c", 1, False, "hi", 1, sequence=i + 1,
                                     keep_per_client=10, sealed=("h", "p", signature))
        done, output = self.prune(remove=True)
        self.assertTrue(done, output)
        self.assertNotIn(self.stray, os.listdir(self.store))

    # --- the store in the index

    def test_a_text_of_the_store_is_a_block_with_no_copy(self):
        descriptor_store.compact(with_entries(self.key, descriptor(TEXT)))
        block_id = node.block_builder.Enviroment.hash_factory(TEXT).hexdigest()
        self.assertTrue(block_exists(block_id))
        self.assertEqual(descriptor_blocks.ensure_block(TEXT), block_id)
        self.assertEqual(os.listdir(self.blocks), [])
        self.assertEqual(b"".join(read_block(block_id)), TEXT)
        # A second write of the descriptor changes the time of the file only.
        descriptor_store.compact(with_entries(self.key, descriptor(TEXT)))
        os.utime(os.path.join(self.store, key_of(descriptor(TEXT))), (1, 1))
        self.assertTrue(block_exists(block_id))
        self.age()
        self.assertEqual(descriptor_store.collect_garbage(set()), 1)
        self.assertNotIn(block_id, index._added)
        self.assertFalse(block_exists(block_id))

    def test_a_build_reads_the_store_and_hashes_a_file_one_time(self):
        descriptor_store.compact(with_entries(self.key, descriptor(TEXT)))
        block_id = node.block_builder.Enviroment.hash_factory(TEXT).hexdigest()
        index._added.clear()  # Another process wrote the file.
        index.build()
        self.assertEqual(index.location(block_id).length, len(TEXT))

        hashed = []
        original = index.descriptor_file.hash_range

        def hash_range(path, *args):
            hashed.append(path)
            return original(path, *args)

        with patch.object(index.descriptor_file, "hash_range", hash_range), \
                patch.object(index, "_built", False), patch.object(index, "_rows", {}):
            index.build()
            self.assertEqual(hashed, [])
            self.assertIsNotNone(index.location(block_id))


class VanishedEntryTest(unittest.TestCase):
    """A writer renames its staging file while the command runs."""

    def test_an_entry_that_is_not_there_has_no_size(self):
        self.assertEqual(descriptor_limit.size_of("/nonexistent/entry"), 0)

    def test_the_removal_continues_when_a_block_is_not_there(self):
        from src.commands import storage
        with patch.object(storage.descriptor_store, "collect_garbage", return_value=0) as last:
            storage._remove(SimpleNamespace(filesystems=[], blocks=["ab" * 32], used=set()))
        last.assert_called_once()


if __name__ == "__main__":
    unittest.main()
