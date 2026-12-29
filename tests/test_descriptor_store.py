"""The database holds descriptors by reference, never as bytes (#777), and one key names a
descriptor: its local hash (#803)."""
import hashlib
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
from protos import chat_pb2, observe_pb2, succession_pb2
from src.database.migrate import TRIGGERS, create_tables, remove_old_descriptor_rows
from src.database.sql_connection import SQLConnection
from src.identity import signed as signed_mod
from src.reputation_system.contracts.ergo import claim_box
from src.utils import descriptor_file, descriptor_store, formal_parts


def peer(key) -> bytes:
    return signed_mod.wrap_with(celaut.Peer(ts=7), key).SerializeToString()


def descriptor(*parts) -> celaut.Descriptor:
    """A descriptor: bytes are a text part, an int is a reference."""
    out = celaut.Descriptor()
    for part in parts:
        if isinstance(part, int):
            out.parts.add().ref = part
        else:
            out.parts.add().text = part
    return out


UNKNOWN = descriptor(b"a formal of no file " * 100)


def with_entries(key, *entries) -> bytes:
    """A ``Signed`` whose bibliography has ``entries`` after the ones of the contract. A
    reference of an entry counts from the first of ``entries``."""
    body = celaut.Signed.Body.FromString(
        celaut.Signed.FromString(peer(key)).body)
    first = len(body.bibliography)
    for entry in entries:
        copy = body.bibliography.add()
        copy.CopyFrom(entry)
        for part in copy.parts:
            if part.WhichOneof("part") == "ref":
                part.ref += first
    raw = body.SerializeToString()
    return celaut.Signed(body=raw, signature=key.sign(raw)).SerializeToString()


def with_unknown_entry(key) -> bytes:
    """A ``Signed`` with a bibliography entry that is not a file of the contract."""
    return with_entries(key, UNKNOWN)


def key_of(entry, bibliography=()) -> str:
    return formal_parts.local_hash(entry, list(bibliography))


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
            # The empty text that marks a stub, the key, and reference parts only.
            self.assertEqual(entry.parts[0].text, b"")
            self.assertRegex(entry.parts[1].text.decode(), r"^[0-9a-f]{64}$")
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


    def test_each_kind_of_signed_is_stored_and_read_with_its_bytes_and_signature(self):
        kinds = (celaut.Peer, celaut.Client, celaut.EstimatedCost, celaut.BalanceStatement,
                 celaut.StartReceipt, celaut.ReputationProof, celaut.TunnelCheckpoint,
                 chat_pb2.ChatEntry, observe_pb2.ObserveCheckpoint,
                 succession_pb2.SuccessionStatement)
        for cls in kinds:
            for key in (self.key, mldsa.MLDSA87PrivateKey.generate()):
                with self.subTest(cls.__name__, scheme=type(key).__name__):
                    data = signed_mod.wrap_with(cls(), key).SerializeToString()
                    stored = self.assert_round_trip(data)
                    self.assertLess(len(stored), len(data))
                    rebuilt = celaut.Signed.FromString(descriptor_store.expand(stored))
                    self.assertEqual(rebuilt.SerializeToString(), data)
                    self.assertIsNotNone(signed_mod.open_signed(rebuilt, cls))


class KeyTests(_Store):
    def files(self) -> dict:
        out = {}
        for name in os.listdir(self.directory):
            with open(os.path.join(self.directory, name), "rb") as f:
                out[name] = f.read()
        return out

    def test_the_name_of_a_file_is_the_hash_of_its_content(self):
        leaf, parent = descriptor(b"leaf"), descriptor(b"a ", 0, b" b")
        self.assert_round_trip(with_entries(self.key, leaf, parent))
        files = self.files()
        for name, content in files.items():
            self.assertEqual(name, hashlib.blake2b(content, digest_size=32).hexdigest())
        bibliography = [leaf, parent]
        parent_in = descriptor(b"a ", 0, b" b")
        self.assertEqual(set(files), {key_of(leaf), key_of(parent_in, bibliography)})

    def test_the_same_text_with_other_references_has_another_key(self):
        entries = [descriptor(b"x"), descriptor(b"y"),
                   descriptor(b"same ", 0), descriptor(b"same ", 1)]
        self.assert_round_trip(with_entries(self.key, *entries))
        self.assertEqual(len(self.files()), 4)

    def test_the_key_does_not_depend_on_the_bibliography(self):
        leaf = descriptor(b"leaf")
        first = with_entries(self.key, leaf, descriptor(0))
        second = with_entries(self.key, descriptor(b"other"), leaf, descriptor(1))
        self.assert_round_trip(first)
        files = set(self.files())
        self.assert_round_trip(second)
        self.assertEqual(len(set(self.files()) - files), 1)  # Only the other leaf.

    def test_a_file_is_written_after_the_files_that_it_names(self):
        order = []
        with mock.patch.object(descriptor_store, "_put",
                               side_effect=lambda key, entry, hashes: order.append(key)):
            with mock.patch.object(descriptor_store, "expand",
                                   side_effect=lambda stored, cls: data):
                data = with_entries(self.key, descriptor(b"top ", 1), descriptor(b"leaf"))
                descriptor_store.compact(data)
        leaf = key_of(descriptor(b"leaf"))
        top = key_of(descriptor(b"top ", 0), [descriptor(b"leaf")])
        self.assertLess(order.index(leaf), order.index(top))

    def test_a_bibliography_with_no_key_is_not_stored(self):
        for entries in ([descriptor(0)], [descriptor(1000)]):
            with self.assertRaises(descriptor_store.DescriptorStoreError):
                descriptor_store.compact(with_entries(self.key, *entries))
        empty_part = celaut.Descriptor()
        empty_part.parts.add()
        with self.assertRaises(descriptor_store.DescriptorStoreError):
            descriptor_store.compact(with_entries(self.key, empty_part))

    def test_encode_and_decode(self):
        parts = [("text", b"a"), ("ref", 7), ("text", b""), ("ref", 7)]
        data = formal_parts.encode(parts, {7: b"h" * 32})
        self.assertEqual(data, b"T" + (1).to_bytes(8, "big") + b"a" + b"R" + b"h" * 32
                         + b"T" + bytes(8) + b"R" + b"h" * 32)
        decoded, hashes = formal_parts.decode(data)
        self.assertEqual(formal_parts.encode(decoded, hashes), data)
        for bad in (data[:-1], b"T" + (2).to_bytes(8, "big") + b"a", b"X"):
            with self.assertRaises(formal_parts.FormalPartsError):
                formal_parts.decode(bad)

    def test_the_key_of_a_file_of_the_contract_is_its_local_hash(self):
        view = descriptor_file.catalog_view()
        for key, index in list(descriptor_store._contract().items())[:5]:
            self.assertEqual(key, descriptor_file.local_hash(view[index]))


class OldFormTests(_Store):
    """What the node does with the form before #803: it deletes it."""

    OLD_ID = "a" * 64 + ":" + "b" * 64

    def old(self) -> bytes:
        """A ``Signed`` with a stub of the old form."""
        stub = descriptor(b"", self.OLD_ID.encode())
        body = celaut.Signed.Body(bibliography=[stub])
        return celaut.Signed(body=body.SerializeToString(), signature=b"s").SerializeToString()

    def test_only_an_old_stub_is_found(self):
        self.assertTrue(descriptor_store.has_old_stub(self.old()))
        nested = celaut.ServiceInstance(receipt=celaut.Signed.FromString(self.old()))
        self.assertTrue(descriptor_store.has_old_stub(nested.SerializeToString()))
        new = descriptor_store.compact(with_unknown_entry(self.key))
        self.assertFalse(descriptor_store.has_old_stub(new))
        # An id of a file of the contract as a text is not a stub.
        self.assertFalse(descriptor_store.has_old_stub(
            celaut.Signed.Body(bibliography=[descriptor(self.OLD_ID.encode())]).SerializeToString()))

    def test_the_old_rows_are_removed_and_the_others_stay(self):
        connection = sqlite3.connect(":memory:")
        self.addCleanup(connection.close)
        cursor = connection.cursor()
        create_tables(cursor)
        for trigger in TRIGGERS:
            cursor.execute(trigger)
        old, new = self.old(), descriptor_store.compact(peer(self.key))
        for name, blob in (("old", old), ("new", new)):
            cursor.execute("INSERT INTO peer (id, advertisement) VALUES (?, ?)", (name, blob))
            cursor.execute("INSERT INTO offchain_proofs (publisher, ts, proof, received_at) "
                           "VALUES (?, 1, ?, 1)", (name, blob))
            cursor.execute("INSERT INTO successions (old_id, new_id, sequence, seen_at, by_old, "
                           "by_new) VALUES (?, 'n', 1, 1, ?, ?)", (name, blob, blob))
            cursor.execute("INSERT INTO chat_messages (client_id, sequence, conversation, "
                           "from_operator, body, ts, signature) VALUES (?, 1, 1, 0, 'b', 1, ?)",
                           (name, blob.hex()))
        cursor.execute("INSERT INTO local_instances (id, name, father_id, serialized_instance, "
                       "killed_at) VALUES ('dead', 'd', 'f', ?, CURRENT_TIMESTAMP)", (old,))
        cursor.execute("DELETE FROM applied_migrations")  # create_tables ran it.
        connection.commit()

        remove_old_descriptor_rows(cursor)
        connection.commit()

        def column(table, name, key):
            return dict(cursor.execute(f"SELECT {key}, {name} FROM {table}").fetchall())

        self.assertEqual(column("peer", "advertisement", "id"), {"old": None, "new": new})
        self.assertEqual(column("offchain_proofs", "proof", "publisher"), {"new": new})
        self.assertEqual(column("successions", "by_old", "old_id"), {"new": new})
        self.assertEqual(column("chat_messages", "signature", "client_id"),
                         {"old": "unreadable", "new": new.hex()})
        self.assertEqual(column("local_instances", "serialized_instance", "id"), {"dead": None})
        # A dead instance takes no change again.
        with self.assertRaises(sqlite3.IntegrityError):
            cursor.execute("UPDATE local_instances SET name = 'x' WHERE id = 'dead'")
        # It runs one time.
        cursor.execute("UPDATE peer SET advertisement = ? WHERE id = 'old'", (old,))
        remove_old_descriptor_rows(cursor)
        self.assertEqual(column("peer", "advertisement", "id")["old"], old)

    def test_a_new_database_has_nothing_to_remove(self):
        connection = sqlite3.connect(":memory:")
        self.addCleanup(connection.close)
        cursor = connection.cursor()
        remove_old_descriptor_rows(cursor)
        remove_old_descriptor_rows(cursor)
        self.assertEqual(cursor.execute("SELECT COUNT(*) FROM applied_migrations").fetchone()[0], 1)

    def test_the_old_files_are_removed(self):
        for name in (self.OLD_ID, self.OLD_ID + ".tmp-1", "c" * 64):
            with open(os.path.join(self.directory, name), "wb") as f:
                f.write(b"x")
        self.assertEqual(descriptor_store.remove_old_files(), 2)
        self.assertEqual(os.listdir(self.directory), ["c" * 64])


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

    def test_a_file_with_another_hash_is_refused(self):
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
        stray = os.path.join(self.directory, "c" * 64)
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
        self.assertEqual(b"".join(claim_box.signed_chunks(
            self.sc.get_peer_advertisement("a"))), data)
        self.assertTrue(self.sc.store_offchain_proof("a", 1, data))
        self.assertEqual(self.sc.get_offchain_proof("a"), data)
        self.assertEqual([b"".join(claim_box.signed_chunks(r["proof"]))
                          for r in self.sc.get_offchain_proofs()], [data])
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
        self.assertEqual(next(self.sc.get_chat_messages_after("c"))["signature"], data.hex())

    def test_a_missing_descriptor_keeps_the_row_and_gives_no_message(self):
        self.sc.add_peer("a", with_unknown_entry(self.key))
        for name in os.listdir(self.directory):
            os.remove(os.path.join(self.directory, name))
        self.assertIsNone(self.sc.get_peer_advertisement("a"))
        self.assertEqual(self.column("peer", "id"), "a")

    def test_the_rows_name_the_files_that_the_garbage_collection_keeps(self):
        self.sc.add_peer("a", with_unknown_entry(self.key))
        self.sc.add_chat_message("c", 1, False, "hi", 1, sequence=1, keep_per_client=10,
                                 sealed=("h", "p", with_entries(self.key, descriptor(b"chat")).hex()))
        receipt = celaut.Signed.FromString(with_entries(self.key, descriptor(b"nested")))
        statement = signed_mod.wrap_with(celaut.BalanceStatement(receipts=[receipt]), self.key)
        self.sc.record_descendant_receipt("a", "ref", statement.SerializeToString())
        self.sc.set_descendant_head_statement("a", "ref", with_entries(self.key, descriptor(b"page")))
        used = self.sc.descriptor_references()
        self.assertEqual(len(os.listdir(self.directory)), 4)
        self.assertTrue(set(os.listdir(self.directory)) <= used)

    def test_a_chat_signature_with_no_key_is_stored_as_unreadable(self):
        data = with_entries(self.key, descriptor(0))
        self.sc.add_chat_message("c", 1, False, "hi", 1, sequence=1, keep_per_client=10,
                                 sealed=("h", "p", data.hex()))
        self.assertEqual(self.column("chat_messages", "signature"), "unreadable")


if __name__ == "__main__":
    unittest.main()
