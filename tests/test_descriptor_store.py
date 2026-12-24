"""The database holds descriptors by reference, never as bytes (#777)."""
import os
import shutil
import sqlite3
import tempfile
import unittest
from unittest import mock

from tests.config_bootstrap import load_example_config
load_example_config()

from cryptography.hazmat.primitives.asymmetric import ed25519, mldsa

from protos import celaut_pb2 as celaut
from src.database.migrate import create_tables
from src.database.sql_connection import SQLConnection
from src.identity import signed as signed_mod
from src.utils import descriptor_store


def peer(key) -> bytes:
    return signed_mod.wrap_with(celaut.Peer(ts=7), key).SerializeToString()


def with_unknown_entry(key) -> bytes:
    """A ``Signed`` with a bibliography entry that is not a file of the contract."""
    entry = celaut.Descriptor()
    entry.parts.add().text = b"a formal of no file " * 100
    body = celaut.Signed.Body.FromString(
        celaut.Signed.FromString(peer(key)).body)
    body.bibliography.append(entry)
    raw = body.SerializeToString()
    return celaut.Signed(body=raw, signature=key.sign(raw)).SerializeToString()


class _Store(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.mkdtemp(prefix="descriptor-store-")
        self.addCleanup(shutil.rmtree, self.directory, True)
        patch = mock.patch.object(descriptor_store, "store_dir", return_value=self.directory)
        patch.start()
        self.addCleanup(patch.stop)
        self.key = ed25519.Ed25519PrivateKey.generate()

    def assert_round_trip(self, data: bytes, cls=celaut.Signed) -> bytes:
        stored = descriptor_store.compact(data, cls)
        self.assertEqual(descriptor_store.expand(stored, cls), data)
        return stored


class StoreTests(_Store):
    def test_a_rebuilt_message_has_the_signed_bytes_in_each_scheme(self):
        for key in (self.key, mldsa.MLDSA87PrivateKey.generate()):
            data = peer(key)
            stored = self.assert_round_trip(data)
            self.assertLess(len(stored), len(data) // 10)
            rebuilt = celaut.Signed.FromString(descriptor_store.expand(stored))
            self.assertTrue(signed_mod.verify(rebuilt))
            self.assertIsNotNone(signed_mod.open_signed(rebuilt, celaut.Peer))

    def test_the_stored_form_holds_no_bytes_of_a_bibliography(self):
        stored = descriptor_store.compact(peer(self.key))
        body = celaut.Signed.Body.FromString(celaut.Signed.FromString(stored).body)
        self.assertTrue(body.bibliography)
        for entry in body.bibliography:
            # The empty text that marks a stub, the reference, and reference parts only.
            self.assertEqual(entry.parts[0].text, b"")
            self.assertRegex(entry.parts[1].text.decode(), r"^[0-9a-f]{64}:[0-9a-f]{64}$")
            self.assertFalse([p for p in entry.parts[2:] if p.WhichOneof("part") == "text"])

    def test_the_descriptors_of_the_contract_are_not_copied_to_the_store(self):
        descriptor_store.compact(peer(self.key))
        for name in os.listdir(self.directory):
            self.assertNotIn(name, descriptor_store._contract())

    def test_the_signed_messages_inside_a_statement_and_a_proof_are_compacted(self):
        receipt = signed_mod.wrap_with(celaut.StartReceipt(), self.key)
        page = signed_mod.wrap_with(celaut.BalanceStatement(receipts=[receipt]), self.key)
        report = celaut.FaultEvidence(evidence=[page])
        proof = celaut.ReputationProof()
        proof.opinions.add().content = report.SerializeToString()
        data = signed_mod.wrap_with(proof, self.key).SerializeToString()
        stored = self.assert_round_trip(data)
        self.assertLess(len(stored), len(data) // 20)
        self.assert_round_trip(report.SerializeToString(), celaut.FaultEvidence)
        self.assert_round_trip(
            celaut.ServiceInstance(token="t", receipt=receipt).SerializeToString(),
            celaut.ServiceInstance)

    def test_bytes_with_no_bibliography_stay_as_they_are(self):
        for data in (b"", b"not a message", celaut.Signed(signature=b"s").SerializeToString()):
            self.assertEqual(descriptor_store.compact(data), data)
            self.assertEqual(descriptor_store.expand(data), data)


    def test_a_stub_text_that_is_not_a_reference_is_not_read(self):
        entry = celaut.Descriptor()
        entry.parts.add().text = b""
        entry.parts.add().text = b"../outside"
        body = celaut.Signed.Body(bibliography=[entry]).SerializeToString()
        with mock.patch.object(descriptor_store, "_get") as get:
            self.assertEqual(descriptor_store.expand(body, celaut.Signed.Body), body)
        get.assert_not_called()


class MissingTests(_Store):
    def stored(self) -> bytes:
        stored = descriptor_store.compact(with_unknown_entry(self.key))
        self.assertTrue(os.listdir(self.directory))
        return stored

    def test_a_descriptor_that_is_not_in_the_contract_is_read_from_the_store(self):
        data = with_unknown_entry(self.key)
        self.assert_round_trip(data)

    def test_a_missing_file_is_an_error(self):
        stored = self.stored()
        for name in os.listdir(self.directory):
            os.remove(os.path.join(self.directory, name))
        with self.assertRaises(descriptor_store.MissingDescriptor):
            descriptor_store.expand(stored)

    def test_a_file_with_another_digest_is_refused(self):
        stored = self.stored()
        for name in os.listdir(self.directory):
            with open(os.path.join(self.directory, name), "ab") as f:
                f.write(b"\x12\x01x")
        with self.assertRaises(descriptor_store.MissingDescriptor):
            descriptor_store.expand(stored)
        # The next write makes the file again.
        self.stored()
        descriptor_store.expand(stored)

    def test_garbage_is_a_file_that_no_row_names_and_that_is_not_new(self):
        stored = self.stored()
        used = descriptor_store.references_in(stored)
        stray = os.path.join(self.directory, descriptor_store.reference(b"stray"))
        with open(stray, "wb") as f:
            f.write(b"stray")
        self.assertEqual(descriptor_store.collect_garbage(used), 0)  # Too new.
        self.assertEqual(descriptor_store.collect_garbage(used, min_age=-1), 1)
        self.assertFalse(os.path.exists(stray))
        descriptor_store.expand(stored)


class DatabaseTests(_Store):
    def setUp(self):
        super().setUp()
        self.sc = SQLConnection()
        original = SQLConnection._connection
        connection = sqlite3.connect(":memory:", check_same_thread=False)
        connection.row_factory = sqlite3.Row
        create_tables(connection.cursor())
        connection.commit()
        SQLConnection._connection = connection
        self.addCleanup(setattr, SQLConnection, "_connection", original)
        self.addCleanup(connection.close)
        self.connection = connection

    def column(self, table, column):
        return self.connection.execute(f"SELECT {column} FROM {table}").fetchone()[0]

    def test_a_row_holds_references_and_gives_the_signed_bytes(self):
        data = peer(self.key)
        self.sc.add_peer("a", data)
        self.assertLess(len(self.column("peer", "advertisement")), len(data) // 10)
        self.assertEqual(self.sc.get_peer_advertisement("a"), data)
        self.assertTrue(self.sc.store_offchain_proof("a", 1, data))
        self.assertEqual(self.sc.get_offchain_proof("a"), data)
        self.assertEqual([r["proof"] for r in self.sc.get_offchain_proofs()], [data])
        self.sc.put_succession("a", "b", 1, 0, data, data)
        self.assertEqual(self.sc.get_succession("a")["by_new"], data)
        self.sc.record_descendant_receipt("a", "ref", data)
        self.assertEqual(self.sc.descendant_receipt("a", "ref"), data)
        self.sc.set_descendant_head_statement("a", "ref", data)
        self.assertEqual(self.sc.descendant_head_statement("a", "ref"), data)
        for table, column in (("offchain_proofs", "proof"), ("successions", "by_old"),
                              ("descendant_peers", "receipt"),
                              ("descendant_peers", "head_statement")):
            self.assertLess(len(self.column(table, column)), len(data) // 10, column)

    def test_the_signature_of_a_chat_entry_is_compacted(self):
        data = peer(self.key)
        self.sc.add_chat_message("c", 1, False, "hi", 1, sequence=1,
                                 sealed=("h", "p", data.hex()), keep_per_client=10)
        self.assertLess(len(self.column("chat_messages", "signature")), len(data) // 5)
        self.assertEqual(self.sc.get_chat_messages_after("c")[0]["signature"], data.hex())

    def test_a_missing_descriptor_keeps_the_row_and_gives_no_message(self):
        self.sc.add_peer("a", with_unknown_entry(self.key))
        for name in os.listdir(self.directory):
            os.remove(os.path.join(self.directory, name))
        self.assertIsNone(self.sc.get_peer_advertisement("a"))
        self.assertEqual(self.column("peer", "id"), "a")

    def test_the_rows_name_the_files_that_the_garbage_collection_keeps(self):
        self.sc.add_peer("a", with_unknown_entry(self.key))
        used = self.sc.descriptor_references()
        self.assertTrue(set(os.listdir(self.directory)) <= used)


if __name__ == "__main__":
    unittest.main()
