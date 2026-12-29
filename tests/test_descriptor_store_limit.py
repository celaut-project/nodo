"""The limit of the disk space of the stored descriptors (#819).

Each test has its own registry, block directory, descriptor store and database
(``tests/test_storage_garbage.py``).
"""
import os
import shutil
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import patch

import grpc

from tests import test_omit_filesystem as node
from tests import test_storage_garbage as garbage
from tests.test_descriptor_store import descriptor, key_of, with_entries

from protos import celaut_pb2 as celaut
from src.database.sql_connection import SQLConnection
from src.manager import chat
from src.reputation_system.contracts.ergo import claim_box
from src.gateway.store_full import DescriptorStoreFullInterceptor
from src.utils import (
    descriptor_blocks, descriptor_limit, descriptor_store, partial_service,
)
from src.utils.config_validation import (
    ConfigValidationError, validate_descriptor_store_config,
)

Full = descriptor_store.DescriptorStoreFull


def text_of(number: int, length: int = 10_000) -> bytes:
    head = b"%d " % number
    return head + b"x" * (length - len(head))


class LimitTests(garbage.StoreFixture):
    def setUp(self):
        super().setUp()
        self.limit = None
        self.later = 0
        os.makedirs(self.store, exist_ok=True)
        for patcher in (
            patch.object(descriptor_limit, "max_bytes", lambda: self.limit),
            patch.object(descriptor_limit, "_database_keys",
                         lambda: self.sc.descriptor_references()),
            # An entry is old when the clock of the removal is after it.
            patch.object(descriptor_limit, "time",
                         SimpleNamespace(time=lambda: time.time() + self.later)),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def get_old(self):
        self.later = 2 * descriptor_store.GARBAGE_AGE_SECONDS

    def disk(self) -> int:
        """The bytes of the store and of the block directory, with no filesystem block."""
        filesystems = set()
        for service_id in partial_service.complete_service_ids(self.registry):
            filesystems.update(
                partial_service.filesystem_blocks(service_id, self.registry, self.blocks))
        return (descriptor_limit.size_of(self.store)
                + sum(descriptor_limit.size_of(os.path.join(self.blocks, name))
                      for name in os.listdir(self.blocks) if name not in filesystems))

    def store_text(self, number: int, length: int = 10_000) -> str:
        entry = descriptor(text_of(number, length))
        descriptor_store.compact(with_entries(self.key, entry))
        return key_of(entry)

    # --- no limit

    def test_with_no_limit_nothing_is_checked_or_removed(self):
        with patch.object(descriptor_limit, "usage", side_effect=AssertionError), \
                patch.object(descriptor_limit, "_free", side_effect=AssertionError):
            for number in range(5):
                self.store_text(number)
                descriptor_blocks.ensure_block(text_of(100 + number))
        self.assertEqual(len(os.listdir(self.store)), 5)
        self.assertEqual(len(os.listdir(self.blocks)), 5)

    def test_the_setting(self):
        for value in (None, "", 0, 5, "7"):
            validate_descriptor_store_config({"main": {"MAX_DESCRIPTOR_STORE_SIZE": value}})
        for value in (-1, "1G", True, 1.5):
            with self.assertRaises(ConfigValidationError):
                validate_descriptor_store_config({"main": {"MAX_DESCRIPTOR_STORE_SIZE": value}})

    # --- the limit

    def test_many_descriptors_do_not_pass_the_limit(self):
        self.limit = 35_000
        self.get_old()
        keys = []
        for number in range(20):
            keys.append(self.store_text(number))
            descriptor_blocks.ensure_block(text_of(100 + number))
            self.assertLessEqual(self.disk(), self.limit)
        self.assertIn(keys[-1], os.listdir(self.store))
        self.assertNotIn(keys[0], os.listdir(self.store))

    def test_the_oldest_goes_first(self):
        self.limit = 35_000
        first, second, third = (self.store_text(number) for number in range(3))
        for age, key in enumerate((second, first, third)):
            past = time.time() - 1000 + age
            os.utime(os.path.join(self.store, key), (past, past))
        self.get_old()
        self.store_text(3)
        names = os.listdir(self.store)
        self.assertNotIn(second, names)
        self.assertIn(first, names)
        self.assertIn(third, names)

    def test_a_recent_entry_stays_and_the_new_one_does_not_fit(self):
        self.limit = 25_000
        keys = {self.store_text(1), self.store_text(2)}
        with self.assertRaises(Full):
            self.store_text(3)
        self.assertEqual(set(os.listdir(self.store)), keys)
        # The node continues to work: a small one fits, and one that is there is used.
        self.store_text(4, 1_000)
        self.store_text(1)

    def test_a_bibliography_that_does_not_fit_writes_no_file(self):
        self.limit = 25_000
        entries = [descriptor(text_of(number)) for number in range(3)]
        with self.assertRaises(Full):
            descriptor_store.compact(with_entries(self.key, *entries))
        self.assertEqual(os.listdir(self.store), [])

    def test_what_a_row_or_a_service_needs_is_not_removed(self):
        service_id, filesystem, text = self.service_with_a_text()
        row = with_entries(self.key, descriptor(text_of(1)))
        self.sc.add_peer("a", row)
        row_keys = set(os.listdir(self.store))
        unused = descriptor_blocks.ensure_block(text_of(2))
        self.limit = self.disk()
        self.get_old()

        self.store_text(3, 500)  # It fits after the removal of the block that nothing needs.
        self.assertNotIn(unused, os.listdir(self.blocks))
        with self.assertRaises(Full):
            self.store_text(4, self.limit)
        with self.assertRaises(Full):
            self.store_text(5, len(garbage.TEXT))
        self.assertLessEqual({filesystem, text}, set(os.listdir(self.blocks)))
        self.assertLessEqual(row_keys, set(os.listdir(self.store)))
        self.assertEqual(b"".join(claim_box.signed_chunks(self.sc.get_peer_advertisement("a"))), row)

    def test_the_filesystem_of_a_service_does_not_count(self):
        service_id, (block,) = self.make_service("svc", b"S")
        self.limit = 15_000
        self.assertEqual(descriptor_limit.usage(), 0)
        self.store_text(1)
        self.assertIn(block, os.listdir(self.blocks))

    def test_a_text_in_the_two_places_counts_one_time(self):
        text = text_of(1, 70_000)
        block_id = descriptor_blocks.ensure_block(text)
        alone = descriptor_limit.usage()
        self.assertEqual(alone, len(text))
        self.store_text(1, 70_000)
        self.assertEqual(descriptor_limit.usage(), descriptor_limit.size_of(self.store))
        self.assertIn(block_id, os.listdir(self.blocks))

    def test_a_file_of_the_store_with_a_text_of_a_recent_message_stays(self):
        self.limit = 200_000
        key = self.store_text(1, 70_000)
        past = time.time() - 1000
        os.utime(os.path.join(self.store, key), (past, past))
        body = celaut.Service()
        body.bibliography.add().parts.add(text=text_of(1, 70_000))
        made = descriptor_blocks.to_wire(body)  # A block that names the text of the store.
        self.addCleanup(shutil.rmtree, str(made.dir), True)
        [directory] = os.listdir(self.blocks)

        def stamp(path):
            st = os.stat(path)
            # Only the block of the message is recent.
            return (st.st_mtime, time.time() + self.later) if path.endswith(directory) \
                else (st.st_mtime, st.st_mtime)

        self.limit = descriptor_limit.usage()
        with patch.object(descriptor_limit, "_stamp", stamp):
            self.get_old()
            with self.assertRaises(Full):
                self.store_text(2)
        self.assertIn(key, os.listdir(self.store))

    def test_nothing_is_removed_when_something_cannot_be_read(self):
        self.store_text(1)
        self.limit = 15_000
        self.get_old()
        os.makedirs(os.path.join(self.registry, "ab" * 32))  # A service with no manifest.
        before = os.listdir(self.store)
        with self.assertRaises(Full):
            self.store_text(2)
        self.assertEqual(os.listdir(self.store), before)

    def test_nothing_is_removed_during_a_store_of_a_service(self):
        self.store_text(1)
        self.limit = 15_000
        self.get_old()
        before = os.listdir(self.store)
        with partial_service.registry_lock(self.registry), self.assertRaises(Full):
            self.store_text(2)
        self.assertEqual(os.listdir(self.store), before)
        self.store_text(2)

    def test_writes_at_the_same_time_do_not_pass_the_limit_together(self):
        self.limit = 55_000
        start, refused = threading.Barrier(12), []
        original = descriptor_limit.usage

        def slow_usage():
            size = original()
            time.sleep(0.02)  # Another thread would check the same figure now.
            return size

        def write(number):
            start.wait()
            try:
                if number % 2:
                    self.store_text(number)
                else:
                    descriptor_blocks.ensure_block(text_of(number))
            except Full:
                refused.append(number)

        with patch.object(descriptor_limit, "usage", slow_usage):
            threads = [threading.Thread(target=write, args=(number,)) for number in range(12)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
        self.assertLessEqual(self.disk(), self.limit)
        self.assertEqual(len(refused), 7)

    # --- the blocks of a message

    def test_a_message_that_does_not_fit_goes_inline(self):
        self.limit = 50_000
        message = celaut.Service()
        message.bibliography.add().parts.add(text=text_of(1, 70_000))
        self.assertIsNone(descriptor_blocks.to_wire(message))
        self.assertEqual(os.listdir(self.blocks), [])
        self.assertEqual(list(descriptor_blocks.wire(message)), [message])

    def test_the_block_of_a_message_counts(self):
        message = celaut.Service()
        message.bibliography.add().parts.add(text=text_of(1, 70_000))
        message.bibliography.add().parts.add(text=text_of(2, 60_000))
        self.limit = 100_000  # Room for the text block, not for the block of the message.
        self.assertIsNone(descriptor_blocks.to_wire(message))
        self.assertLessEqual(self.disk(), self.limit)

    # --- rows and calls

    def test_a_row_that_does_not_fit_is_not_written(self):
        self.limit = 5_000
        with self.assertRaises(Full):
            self.sc.add_peer("a", with_entries(self.key, descriptor(text_of(1))))
        self.assertFalse(self.sc.peer_exists("a"))
        signature = with_entries(self.key, descriptor(text_of(2))).hex()
        with self.assertRaises(Full):
            self.sc.add_chat_message("c", 1, False, "hi", 1, sequence=1, keep_per_client=10,
                                     sealed=("h", "p", signature))
        with self.assertRaises(Full):
            self.sc.put_succession("a", "b", 1, 0, with_entries(self.key, descriptor(text_of(3))),
                                   with_entries(self.key, descriptor(text_of(4))))
        self.assertEqual(os.listdir(self.store), [])

    def test_a_row_of_a_transaction_removes_old_entries(self):
        # The removal reads the database, so it must not be inside a transaction.
        self.store_text(1)
        self.limit = 15_000
        self.get_old()
        evidence = celaut.FaultEvidence()
        evidence.evidence.add().CopyFrom(
            celaut.Signed.FromString(with_entries(self.key, descriptor(text_of(2)))))
        done = []
        thread = threading.Thread(daemon=True, target=lambda: done.append(
            self.sc.record_fault_evidence(
                "a", "r", "c", 1, "d", evidence.SerializeToString(), "own")))
        thread.start()
        thread.join(20)
        self.assertEqual(done, [True])
        self.assertEqual(len(os.listdir(self.store)), 1)

    # --- the two locks

    def threads_end(self, *threads):
        for thread in threads:
            thread.join(20)
        self.assertEqual([t.name for t in threads if t.is_alive()], [], "deadlock")

    def test_a_seal_in_a_transaction_and_a_removal_do_not_deadlock(self):
        self.store_text(1)
        self.limit = 15_000
        self.get_old()
        seal = chat._seal("c", 1, False, "hi", None)
        sealing, reading = threading.Event(), threading.Event()
        references = self.sc.descriptor_references

        def slow_seal(*args):
            sealing.set()
            reading.wait(20)  # The other thread has the file lock now.
            return seal(*args)

        def read():
            reading.set()
            return references()

        done = []
        # A new lock: threads that stay in a deadlock must not stop the other tests.
        with patch.object(SQLConnection, "_lock", threading.Lock()), \
                patch.object(self.sc, "descriptor_references", side_effect=read):
            chats = threading.Thread(name="chat", daemon=True, target=lambda: done.append(
                self.sc.add_chat_message("c", 1, False, "hi", 1, keep_per_client=10,
                                         seal=slow_seal)))
            chats.start()
            self.assertTrue(sealing.wait(20))
            other = threading.Thread(name="store", daemon=True,
                                     target=lambda: done.append(self.store_text(2)))
            other.start()
            self.threads_end(chats, other)
        self.assertEqual(len(done), 2)
        self.assertNotEqual(self.sc._execute(
            "SELECT signature FROM chat_messages").fetchone()[0], "")

    def test_no_thread_takes_the_file_lock_in_a_transaction(self):
        self.limit = 50_000
        signed = with_entries(self.key, descriptor(text_of(1)))
        with self.assertRaisesRegex(RuntimeError, "transaction"):
            self.sc._transaction(lambda cursor: descriptor_store.compact(signed))
        self.assertEqual(os.listdir(self.store), [])

    # --- a text that a file of the store has

    def test_a_removal_does_not_delete_the_store_file_of_a_block_of_a_message(self):
        key = self.store_text(1, 70_000)
        past = time.time() - 2 * descriptor_store.GARBAGE_AGE_SECONDS
        os.utime(os.path.join(self.store, key), (past, past))
        body = celaut.Service()
        body.bibliography.add().parts.add(text=text_of(1, 70_000))
        self.limit = descriptor_limit.usage() + 1  # The block of the message does not fit.

        def stamp(path):
            st = os.stat(path)
            return st.st_mtime, st.st_mtime  # A touch sets this time.

        # The clock stays: only what this call does not use is old.
        with patch.object(descriptor_limit, "_stamp", stamp):
            made = descriptor_blocks.to_wire(body)
        self.assertIsNone(made)
        self.assertIn(key, os.listdir(self.store))

    def test_a_call_ends_with_resource_exhausted(self):
        self.limit = 5_000

        def behavior(requests, context):
            try:
                self.store_text(1)
            except Exception as e:
                raise Exception(f"No start. {e}")
            yield b""

        server = grpc.server(ThreadPoolExecutor(max_workers=1),
                             interceptors=[DescriptorStoreFullInterceptor()])
        server.add_generic_rpc_handlers((grpc.method_handlers_generic_handler(
            "test.Node", {"Call": grpc.stream_stream_rpc_method_handler(behavior)}),))
        port = server.add_insecure_port("127.0.0.1:0")
        server.start()
        self.addCleanup(server.stop, None)
        with grpc.insecure_channel(f"127.0.0.1:{port}") as channel, \
                self.assertRaises(grpc.RpcError) as raised:
            list(channel.stream_stream("/test.Node/Call")(iter([b""]), timeout=20))
        self.assertEqual(raised.exception.code(), grpc.StatusCode.RESOURCE_EXHAUSTED)
        self.assertIn("main.MAX_DESCRIPTOR_STORE_SIZE", raised.exception.details())


if __name__ == "__main__":
    unittest.main()
