"""The claims and the stored instances are read from the database with no descriptor text in
memory: the same bytes and ids, with a peak that does not grow with the size of the text."""
import ctypes
import hashlib
import os
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tests.own_process import in_own_process

IMPORT_ERROR = None
try:
    from tests.config_bootstrap import load_example_config
    load_example_config()
    from bee_rpc.client import Dir, parse_from_buffer
    from bee_rpc.utils import Enviroment
    from cryptography.hazmat.primitives.asymmetric import ed25519

    from protos import celaut_pb2 as celaut
    from protos.gateway_bee import rpc_output
    from src.database.migrate import create_tables
    from src.database.sql_connection import SQLConnection
    from src.identity import signed
    from src.reputation_system import claim_publication, offchain_proof
    from src.reputation_system.contracts.ergo import claim_box, opinion_types
    from src.utils import descriptor_block_index, descriptor_blocks, descriptor_store
    from src.utils.bee_client import BeeClient
    from src.utils.config import ConfigManager
    from src.utils.hashing import BLAKE2B_ID
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc

MiB = 1024 * 1024
SIZES = (32 * MiB, 128 * MiB)
LIMIT = 24 * MiB


def _resident(field):
    with open("/proc/self/status") as status:
        return next(int(line.split()[1]) for line in status if line.startswith(field)) * 1024


def _growth(work):
    """``(result, bytes)``: how much the resident memory grows, at its peak, in ``work()``."""
    # Free memory of the setup goes back to the system: its reuse would not be seen.
    ctypes.CDLL(None).malloc_trim(0)
    Path("/proc/self/clear_refs").write_text("5")  # The peak starts at the memory of now.
    before = _resident("VmRSS")
    result = work()
    return result, _resident("VmHWM") - before


def _key():
    return ed25519.Ed25519PrivateKey.from_private_bytes(bytes(range(32)))


def _text(value: bytes) -> celaut.Descriptor:
    return celaut.Descriptor(parts=[celaut.Descriptor.Part(text=value)])


def _claim(size: int) -> bytes:
    """The bytes of a ``Signed`` with one claim of subset, whose first descriptor names a
    descriptor with a text of ``size`` bytes."""
    key = _key()
    opinion = celaut.ReputationOpinion(
        type=opinion_types.descriptor_of(opinion_types.DESCRIPTOR_SUBSET), amount=1,
        positive=True)
    opinion.type.CopyFrom(celaut.Descriptor(parts=opinion.type.parts))
    body = signed.body_for(celaut.ReputationProof(ts=7, opinions=[opinion]),
                           signed.public_bytes(key))
    proof = celaut.ReputationProof.FromString(body.content)
    index = len(body.bibliography)
    body.bibliography.add().parts.add().text = b"x" * size
    proof.opinions[0].object = celaut.DescriptorPair(
        first=celaut.Descriptor(parts=[celaut.Descriptor.Part(ref=index)]),
        second=_text(b"name=b")).SerializeToString()
    body.content = proof.SerializeToString()
    raw = body.SerializeToString()
    del body
    return celaut.Signed(body=raw, signature=key.sign(raw)).SerializeToString()


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class _Database(unittest.TestCase):

    def setUp(self):
        storage = tempfile.mkdtemp(prefix="descriptor-database-")
        self.addCleanup(shutil.rmtree, storage, True)
        real = ConfigManager.get
        cache = os.path.join(storage, "cache", "")
        os.makedirs(cache)
        for target, name, value in (
            (ConfigManager, "get", lambda config, key, default=None: storage
                if key == "STORAGE" else real(config, key, default)),
            (descriptor_block_index, "add_file", lambda path: None),
            (Enviroment, "cache_dir", cache),
            (Enviroment, "block_dir", os.path.join(storage, "blocks", "")),
            (descriptor_store, "store_dir", lambda: os.path.join(storage, "descriptors")),
        ):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        connection = sqlite3.connect(":memory:", check_same_thread=False)
        connection.row_factory = sqlite3.Row
        create_tables(connection.cursor())
        connection.commit()
        original = SQLConnection._connection
        SQLConnection._connection = connection
        self.addCleanup(setattr, SQLConnection, "_connection", original)
        self.addCleanup(connection.close)
        self.sql = SQLConnection()


class ExpandedTests(_Database):

    def test_the_pieces_are_the_bytes_of_expand(self):
        data = _claim(200_000)
        receipt = celaut.Signed.FromString(data)
        evidence = celaut.FaultEvidence(evidence=[receipt, receipt])
        instance = celaut.ServiceInstance(receipt=receipt)
        instance.bibliography.add().parts.add().text = b"y" * 100_000
        instance.instance.uri_slot.add(internal_port=80)
        for message in (receipt, evidence, instance):
            with self.subTest(type(message).__name__):
                cls, raw = type(message), message.SerializeToString()
                stored = descriptor_store.compact(raw, cls)
                self.assertLess(len(stored), len(raw))
                self.assertEqual(b"".join(descriptor_store.expanded_chunks(stored, cls)), raw)

    def test_a_missing_descriptor_is_refused_before_the_first_piece(self):
        stored = descriptor_store.compact(_claim(100_000))
        shutil.rmtree(descriptor_store.store_dir())
        with self.assertRaises(descriptor_store.MissingDescriptor):
            descriptor_store.expanded_chunks(stored)

    def test_a_file_that_goes_away_is_a_missing_descriptor(self):
        data = _claim(100_000)
        digest = claim_box.signed_digest(celaut.Signed.FromString(data)).hex()
        self.sql.store_claim_signed(digest, data)
        real = descriptor_store.expanded_chunks

        def then_remove(stored, *args):
            chunks = real(stored, *args)
            shutil.rmtree(descriptor_store.store_dir())
            return chunks

        with patch.object(descriptor_store, "expanded_chunks", then_remove):
            self.assertIsNone(self.sql.get_claim_signed(digest))

    def test_a_claim_is_read_as_before(self):
        data = _claim(200_000)
        signed_message = celaut.Signed.FromString(data)
        digest = claim_box.signed_digest(signed_message)
        self.sql.store_claim_signed(digest.hex(), data)
        found = self.sql.get_claim_signed(digest.hex())
        self.assertEqual(claim_box.signed_digest(found), digest)
        self.assertEqual(b"".join(claim_box.signed_chunks(found)), data)
        expected = offchain_proof.read(data)
        for verify in (True, False):
            kept = offchain_proof.read(found, verify=verify)
            self.assertEqual((kept.publisher, kept.proof), (expected.publisher, expected.proof))
            self.assertEqual(claim_box.claim_of(kept, opinion_types.DESCRIPTOR_SUBSET),
                             claim_box.claim_of(expected, opinion_types.DESCRIPTOR_SUBSET))
            self.assertEqual(offchain_proof.pow_bits(kept), offchain_proof.pow_bits(expected))
        published = claim_publication.published(celaut.Hash(type=BLAKE2B_ID, value=digest))
        with open(published.dir, "rb") as f:
            self.assertEqual(f.read(), data)


class RelayTests(_Database):
    """A stored announcement goes to a peer as it does from memory."""

    def _relay(self, found=None) -> bytes:
        """The hash of the bytes that the receiver of ``found`` reads. ``found`` is the
        announcement of ``p`` as the database gives it, when None."""
        found = found or self.sql.get_peer_advertisement("p")
        hasher = hashlib.blake2b(digest_size=32)
        table = rpc_output("ListPeers")
        received = parse_from_buffer(
            BeeClient.respond(iter([found]), indices=table), indices=table,
            partitions_message_mode={index: False for index in table})
        for item in received:
            if isinstance(item, Dir):
                for piece in descriptor_blocks.read_multiblock_directory(str(item.dir), ignore_blocks=True):
                    hasher.update(piece)
                shutil.rmtree(str(item.dir), ignore_errors=True)
        return hasher.digest()

    @in_own_process
    def test_the_peak_of_a_relay_does_not_grow_with_the_size_of_a_text(self):
        for size in (100_000, *SIZES):
            with self.subTest(size // MiB):
                data = _claim(size)
                # The transport form puts the signature before the body.
                in_memory = celaut.Signed.FromString(data)
                expected = hashlib.blake2b(
                    celaut.Signed(signature=in_memory.signature).SerializeToString(),
                    digest_size=32)
                expected.update(celaut.Signed(body=in_memory.body).SerializeToString())
                expected = expected.digest()
                self.assertEqual(self._relay(in_memory), expected)
                del in_memory
                self.sql.add_peer("p", data)
                self.sql._execute("UPDATE peer SET advertisement = ? WHERE id = 'p'",
                                  (descriptor_store.compact(data),))
                del data
                relayed, grown = _growth(self._relay)
                self.assertEqual(relayed, expected)
                self.assertLess(grown, LIMIT)


class InlineRelayTests(_Database):

    def test_with_no_transport_form_the_announcement_goes_inline_from_its_file(self):
        data = _claim(200_000)
        self.sql.add_peer("p", data)
        found = self.sql.get_peer_advertisement("p")
        with patch.object(descriptor_blocks, "to_wire", return_value=None), \
                patch.object(type(found), "message", side_effect=AssertionError("loaded whole")):
            for item in descriptor_blocks.wire(found):
                with open(item.dir, "rb") as f:
                    self.assertEqual(f.read(), data)


class MemoryTests(_Database):

    def _read_claim(self, digest: bytes):
        claim, = self.sql.get_claim_signeds()
        kept = offchain_proof.read(claim, verify=False)
        pair = claim_box.claim_of(kept, opinion_types.DESCRIPTOR_SUBSET)
        published = claim_publication.published(celaut.Hash(type=BLAKE2B_ID, value=digest))
        served = hashlib.blake2b(digest_size=32)
        with open(published.dir, "rb") as f:
            for piece in iter(lambda: f.read(MiB), b""):
                served.update(piece)
        shutil.rmtree(os.path.dirname(published.dir))
        return pair, claim_box.signed_digest(kept.signed), served.digest()

    @in_own_process
    def test_the_peak_does_not_grow_with_the_size_of_a_text(self):
        small = _claim(100_000)  # The caches of the contract and of the classes.
        small_digest = hashlib.blake2b(small, digest_size=32).digest()
        self.sql.store_claim_signed(small_digest.hex(), small)
        self._read_claim(small_digest)
        for size in SIZES:
            with self.subTest(size // MiB):
                self.sql._execute("DELETE FROM claim_signed")
                data = _claim(size)
                digest = hashlib.blake2b(data, digest_size=32).digest()
                self.sql.store_claim_signed(digest.hex(), data)
                instance = celaut.ServiceInstance()
                instance.bibliography.add().parts.add().text = b"z" * size
                instance.instance.uri_slot.add(internal_port=80)
                self.sql._execute("DELETE FROM local_instances")
                self.sql._execute(
                    "INSERT INTO local_instances (id, name, ip, father_id, serialized_instance) "
                    "VALUES ('i', 'i', '', '', ?)",
                    (descriptor_store.compact(instance.SerializeToString(),
                                              celaut.ServiceInstance),))
                del data, instance

                (pair, named, served), grown = _growth(lambda: self._read_claim(digest))
                self.assertIsNotNone(pair)
                self.assertEqual((named, served), (digest, digest))
                self.assertLess(grown, LIMIT)

                found, grown = _growth(lambda: descriptor_store.stored_instance(
                    self.sql.get_internal_instance("i")))
                self.assertEqual(found.instance.uri_slot[0].internal_port, 80)
                self.assertEqual(len(found.bibliography[0][0][1]), size)
                self.assertLess(grown, LIMIT)


if __name__ == "__main__":
    unittest.main()
