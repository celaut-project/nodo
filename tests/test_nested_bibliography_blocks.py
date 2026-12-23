"""The big texts of a service in a workload go and stay as blocks (#803, part B).

A ``Service`` can hold a ``Service`` in ``Workload.dependency``, at any depth, and each one has
its own bibliography. A text that is in more than one of them is one block: it goes one time and
the disk has it one time. The id of the service does not change.
"""
import hashlib
import io
import os
import shutil
import subprocess
import sys
import tarfile
import time
from pathlib import Path
from unittest.mock import patch

import grpc
import pytest
from bee_rpc import block_builder
from bee_rpc.client import MAX_BLOCK_NESTING, Dir, parse_from_buffer, serialize_to_buffer
from bee_rpc.reader import read_multiblock_directory
from bee_rpc.utils import Enviroment, block_pointer

import tests.test_omit_filesystem as node
from protos import celaut_pb2 as celaut, pack_pb2
from src.commands.packer.zip_with_dockerfile import packer_service_client
from src.utils import descriptor_blocks, partial_service, service_canonical
from src.utils.bee_client import BeeClient
from src.utils.registry_errors import ServiceSpecUnavailable
from src.utils.service_content import read_service_content

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SMALL = b"a small text " * 100
# A, B and C are in more than one bibliography. D is only in the deepest one.
TEXTS = {name: hashlib.shake_256(name.encode()).digest(size) for name, size in (
    ("A", descriptor_blocks.MIN_BLOCK_TEXT), ("B", 200_000), ("C", 1_500_000), ("D", 100_000))}
UNIQUE = sum(map(len, TEXTS.values()))


def _id(data: bytes) -> str:
    return hashlib.sha3_256(data).hexdigest()


BLOCKS = {name: _id(text) for name, text in TEXTS.items()}


def fill(service, names, entry):
    service.container.init.entry_path.append(entry)
    service.bibliography.add(tags=["stone"]).formal.add(text=SMALL)
    for name in names:
        # The prose is not ASCII, and its length moves the places of the blocks.
        added = service.bibliography.add(tags=[name], prose="h\u00e9llo \u2713 " * (9 * len(entry)))
        added.formal.add(text=TEXTS[name])
        added.formal.add(ref=0)
    return service


def dependency(clauses):
    workload = clauses.add().any_of.add().workloads.add(count=1)
    return workload.dependency.service


def with_workloads():
    """A service with two workloads. The second one is a service in a service in a service."""
    service = fill(celaut.Service(), "AB", "/one")
    fill(dependency(service.possible_environment_workload), "ABC", "/two")
    second = fill(dependency(service.initial_environment_workload), "AC", "/three")
    third = fill(dependency(second.initial_environment_workload), "ABC", "/four")
    fill(dependency(third.possible_environment_workload), "ABCD", "/five")
    return service


def bibliographies(service):
    yield service.bibliography
    for clauses in (service.possible_environment_workload, service.initial_environment_workload):
        for clause in clauses:
            for group in clause.any_of:
                for workload in group.workloads:
                    yield from bibliographies(workload.dependency.service)


def deepest(service):
    return list(bibliographies(service))[-1]


def files_of(directory):
    return [p for p in Path(directory).rglob("*") if p.is_file()]


class Node(node.Fixture):
    """A node with ``with_workloads`` and a filesystem. ``store`` stores it as a peer sent it:
    with the texts inline."""

    def setUp(self):
        super().setUp()
        for name, value in (("resolve_block", None), ("block_depth", MAX_BLOCK_NESTING)):
            patcher = patch.object(Enviroment, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        descriptor_blocks._text_ids.clear()
        descriptor_blocks._body_ids.clear()

    def build(self, service=None, filesystem=b"F" * node.BLOCK_BYTES):
        service = service or with_workloads()
        self.filesystem = descriptor_blocks.ensure_block(filesystem)
        pointer = bytes.fromhex(self.filesystem)
        service.container.filesystem = block_pointer(block_id=pointer).SerializeToString()
        _, built = block_builder.build_multiblock(service, [pointer])
        return service, built.rstrip(os.sep)

    def id_of(self, path):
        return node.import_module._compute_service_hash(path, self.spec)

    def store(self, service=None):
        """The id of the service, and the message with the texts inline."""
        service, built = self.build(service)
        service_id = self.id_of(built)
        partial_service.keep_blocks(built)
        shutil.move(built, self.registry + service_id)
        metadata = node.registry_pb2.Metadata(hashtag=node.registry_pb2.Metadata.HashTag(
            hash=[celaut.Hash(type=self.spec.id_bytes, value=bytes.fromhex(service_id))], tag=["s"]))
        Path(self.metadata, service_id).write_bytes(metadata.SerializeToString())
        return service_id, service

    def load(self, service_id):
        return node.nodo_utils.load_service_from_disk(service_id)

    def assert_each_text_is_one_block(self, service_id):
        self.assertEqual(set(os.listdir(self.blocks)), {self.filesystem, *BLOCKS.values()})
        self.assertLess(sum(p.stat().st_size for p in files_of(self.registry + service_id)), 60_000)


class StoredFormTests(Node):
    def test_a_service_that_came_inline_is_stored_with_each_text_one_time(self):
        service, built = self.build()
        expected = b"".join(read_multiblock_directory(built))
        self.assertGreater(len(expected), 3 * len(TEXTS["C"]))
        service_id = _id(expected)
        partial_service.keep_blocks(built)
        shutil.move(built, self.registry + service_id)
        self.assert_each_text_is_one_block(service_id)
        self.assertEqual(b"".join(read_service_content(self.registry + service_id)), expected)
        self.assertEqual(self.id_of(self.registry + service_id), service_id)
        self.assertEqual(self.load(service_id), service)
        service_canonical.enforce_spec_path(self.registry + service_id)
        service_canonical.enforce_bibliography_path(self.registry + service_id)
        # The form is made one time.
        before = {p: p.stat().st_mtime_ns for p in files_of(self.registry)}
        partial_service.keep_blocks(self.registry + service_id)
        self.assertEqual({p: p.stat().st_mtime_ns for p in files_of(self.registry)}, before)

    def test_a_service_that_is_one_file_gets_the_same_form(self):
        path = os.path.join(self.root, "one")
        service = with_workloads()
        Path(path).write_bytes(service.SerializeToString())
        partial_service.keep_blocks(path)
        self.assertTrue(os.path.isdir(path))
        self.assertEqual(self.id_of(path), _id(service.SerializeToString()))
        self.assertEqual(set(os.listdir(self.blocks)), set(BLOCKS.values()))

    def test_the_packer_writes_the_same_form(self):
        spec = node.packer.ZipContainerPacker.__new__(node.packer.ZipContainerPacker)
        spec.blocks, spec.tag, spec.full_descriptors, spec.root_filesystem = [], "s", {}, None
        spec.metadata = node.registry_pb2.Metadata()
        spec.service = pack_pb2.Service()
        dependency(spec.service.possible_environment_workload).CopyFrom(with_workloads())
        spec.filesystem_block = bytes.fromhex(descriptor_blocks.ensure_block(b"F" * 5000))
        service_id, _, built = spec.save()
        self.assertEqual(self.id_of(built), service_id)
        # The text of each document of this service, and the four of the workloads.
        content = b"".join(read_service_content(built))
        self.assertGreater(content.count(TEXTS["C"]), 1)
        stored = b"".join(p.read_bytes() for p in files_of(built))
        for name, text in TEXTS.items():
            self.assertIn(BLOCKS[name], os.listdir(self.blocks))
            self.assertNotIn(text, stored)
        # The client of the packer gets this form, and stores it.
        received = next(parse_from_buffer(
            serialize_to_buffer([Dir(dir=built, _type=pack_pb2.Service)], indices={3: pack_pb2.Service}),
            indices={3: pack_pb2.Service}, partitions_message_mode=False))
        self.assertEqual(self.id_of(received.dir), service_id)
        self.assertEqual(Path(received.dir, "wbp.bin").read_bytes(), Path(built, "wbp.bin").read_bytes())

    def test_a_prune_keeps_the_nested_texts(self):
        service_id, service = self.store()
        stray = descriptor_blocks.ensure_block(b"nothing points here " * 50)
        self.assertEqual(set(descriptor_blocks.service_blocks(self.registry + service_id)),
                         set(BLOCKS.values()))
        self.assertEqual(partial_service.filesystem_blocks(service_id), [self.filesystem])
        with patch.object(node.storage_module, "prune_descriptors", lambda: None):
            node.storage_module.prune_blocks()
            self.assertNotIn(stray, os.listdir(self.blocks))
            self.assert_each_text_is_one_block(service_id)
            # A partial service loses its filesystem only.
            with patch.object(partial_service, "omit_fs_enabled", lambda: True):
                node.storage_module.prune_blocks()
        self.assertTrue(self.is_partial(service_id))
        self.assertEqual(set(os.listdir(self.blocks)), set(BLOCKS.values()))
        self.assertEqual(self.load(service_id), service)

    def test_the_copy_for_the_packer_has_the_nested_texts(self):
        service_id, _ = self.store()
        bundle = packer_service_client.build_dependency_bundle(
            service_id, self.registry, self.metadata, self.blocks)
        with tarfile.open(fileobj=io.BytesIO(bundle)) as tar:
            for name, text in TEXTS.items():
                self.assertEqual(tar.extractfile(f"blocks/{BLOCKS[name]}").read(), text)

    def test_a_nested_text_that_is_lost(self):
        """Only the deepest bibliography names it."""
        service_id, _ = self.store()
        os.remove(self.blocks + BLOCKS["D"])
        self.assertEqual(partial_service.unreadable_services(), {service_id: [BLOCKS["D"]]})
        lines = []
        with patch.object(partial_service, "LOGGER", lines.append):
            partial_service.check_blocks()
        self.assertEqual(len(lines), 1)
        self.assertIn(service_id, lines[0])
        self.assertIn(BLOCKS["D"], lines[0])
        with self.assertRaises(ServiceSpecUnavailable):
            self.load(service_id)
        with self.assertRaises(service_canonical.ServiceNotCanonical):
            service_canonical.enforce_bibliography_path(self.registry + service_id)


class TextThatLooksLikeAPointerTests(Node):
    """The bytes of a text of a peer can be the ones of a block pointer."""

    def setUp(self):
        super().setUp()
        self.secret = descriptor_blocks.ensure_block(b"a block that the peer did not send " * 9)

    def with_pointer(self, place, block_id):
        service = with_workloads()
        self.pointer = block_pointer(block_id=block_id).SerializeToString()
        place(service)[1].formal[0].text = self.pointer
        return service

    def test_the_node_does_not_read_a_block_that_the_peer_did_not_send(self):
        for place in (lambda s: s.bibliography, deepest):
            service_id, service = self.store(self.with_pointer(place, self.secret))
            path = self.registry + service_id
            self.assertEqual(self.id_of(path), service_id)
            self.assertEqual(place(self.load(service_id))[1].formal[0].text, self.pointer)
            self.assertNotIn(self.secret, descriptor_blocks.service_blocks(path))
            # The absence of that block is not an error of the service.
            os.rename(self.blocks + self.secret, self.root + "/secret")
            self.load(service_id)
            self.assertEqual(partial_service.unreadable_services(), {})
            os.rename(self.root + "/secret", self.blocks + self.secret)

    def test_a_pointer_to_a_text_of_the_same_service_does_not_change_the_id(self):
        """The builder of bee-rpc cannot see the difference. The texts stay inline."""
        for place in (lambda s: s.bibliography, deepest):
            service, built = self.build(self.with_pointer(place, BLOCKS["B"]))
            expected = b"".join(read_multiblock_directory(built))
            partial_service.keep_blocks(built)
            self.assertEqual(b"".join(read_multiblock_directory(built)), expected)
            self.assertIsNone(descriptor_blocks.to_wire(Dir(dir=built, _type=celaut.Service)))
            self.assertIsNone(descriptor_blocks.to_wire(service))
            body = celaut.Signed.Body(bibliography=place(service)).SerializeToString()
            self.assertIsNone(descriptor_blocks.to_wire(celaut.Signed(body=body)))


class ExportTests(Node):
    def test_the_file_has_each_text_one_time_and_another_node_reads_it(self):
        service_id, service = self.store()
        bee = self.export(service_id)
        size = os.path.getsize(bee)
        self.assertGreater(size, UNIQUE + node.BLOCK_BYTES)
        self.assertLess(size, UNIQUE + node.BLOCK_BYTES + 60_000)
        blocks = os.listdir(self.blocks)
        for omit_fs, validate in ((False, True), (True, True), (True, False)):
            with self.subTest(omit_fs=omit_fs, validate=validate):
                self.forget(service_id, blocks)
                self.assertEqual(os.listdir(self.blocks), [])
                with patch.object(node.import_module, "VALIDATE_ON_IMPORT", validate):
                    self.assertEqual(self.do_import(bee, omit_fs=omit_fs), service_id)
                self.assertEqual(self.is_partial(service_id), omit_fs)
                self.assertEqual(self.load(service_id), service)
                self.assertEqual(set(os.listdir(self.blocks)),
                                 set(blocks) - ({self.filesystem} if omit_fs else set()))
                if not omit_fs:
                    self.assertEqual(self.id_of(self.registry + service_id), service_id)
                    self.assertEqual(Path(self.export(service_id, "again")).read_bytes(),
                                     Path(bee).read_bytes())

    def test_the_file_of_the_publisher_is_the_same(self):
        from src.commands.publisher import publisher
        service_id, _ = self.store()
        with patch.object(publisher, "get_id", lambda ref: ref), \
                patch("src.utils.service_content.REGISTRY", self.registry), \
                patch.object(publisher, "ConfigManager", lambda: {
                    "METADATA_REGISTRY": self.metadata, "REGISTRY": self.registry}):
            _, path = publisher._export_service_to_bee(service_id)
        self.addCleanup(os.remove, path)
        self.assertEqual(Path(path).read_bytes(), Path(self.export(service_id)).read_bytes())


class MessageInMemoryTests(Node):
    def test_a_reader_in_memory_gets_the_nested_texts(self):
        """Such a reader ends the message after the first block, so one block has them all."""
        only_nested = with_workloads()
        del only_nested.bibliography[1:]
        for service in (with_workloads(), only_nested):
            sent = list(serialize_to_buffer(descriptor_blocks.wire([service]), indices={}))
            markers = [b for b in sent if b.HasField("block")]
            self.assertGreater(len(markers), 2)
            self.assertEqual(set(os.listdir(self.blocks)) >= set(BLOCKS.values()), True)
            shutil.rmtree(self.blocks)
            os.makedirs(self.blocks)
            received = next(parse_from_buffer(iter(sent), indices={1: celaut.Service},
                                              partitions_message_mode=True))
            self.assertEqual(received.SerializeToString(), service.SerializeToString())


# The time that a sender waits after the marker of a block, so that the skip request arrives.
PACE_SECONDS = 0.1


class Wire(grpc.StreamStreamClientInterceptor):
    """Count the bytes of the calls, and send the markers slowly."""

    def __init__(self, pace):
        self.pace, self.sent, self.received = pace, 0, 0

    def intercept_stream_stream(self, continuation, details, requests):
        def count():
            for request in requests:
                self.sent += request.ByteSize()
                yield request
                if request.HasField("block"):
                    time.sleep(self.pace)

        call = continuation(details, count())

        def responses():
            for response in call:
                self.received += response.ByteSize()
                yield response

        return responses()


class TwoNodesTests(Node):
    """Real gRPC, with a peer in its own process that has its own directories."""

    def peer(self, pace, blocks=()):
        root = Path(self.root, f"peer-{time.monotonic_ns()}")
        for name in ("cache", "blocks", "registry", "metadata"):
            (root / name).mkdir(parents=True)
        for block in blocks:
            shutil.copy(self.blocks + block, root / "blocks")
        process = subprocess.Popen(
            [sys.executable, "-m", "tests._service_peer_server", str(root), str(pace)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, cwd=ROOT)

        def stop():
            process.stdin.close()
            process.wait(30)
            process.stdout.close()

        self.addCleanup(stop)
        port = next(line.split()[1] for line in process.stdout if line.startswith("PORT"))
        channel = grpc.insecure_channel(f"127.0.0.1:{port}")
        self.addCleanup(channel.close)
        self.wire = Wire(pace)
        return root, grpc.intercept_channel(channel, self.wire)

    def send(self, channel, service_id):
        _hash = celaut.Hash(type=self.spec.id_bytes, value=bytes.fromhex(service_id))
        answer = BeeClient.start_service(channel, iter([
            celaut.Client(client_id="c"), _hash,
            Dir(dir=self.registry + service_id, _type=celaut.Service)]), timeout=60)
        self.assertEqual(answer.token, "started")

    def get(self, channel, service_id):
        _hash = celaut.Hash(type=self.spec.id_bytes, value=bytes.fromhex(service_id))
        return next(item.dir for item in BeeClient.get_service(
            channel, _hash, client_id="c", timeout=60) if isinstance(item, Dir))

    def test_each_text_goes_one_time_in_each_direction(self):
        service_id, service = self.store()
        wbp = Path(self.registry, service_id, "wbp.bin").read_bytes()
        root, channel = self.peer(pace=0)
        self.send(channel, service_id)
        most = UNIQUE + node.BLOCK_BYTES + 60_000
        self.assertLess(self.wire.sent, most)
        self.assertGreater(self.wire.sent, UNIQUE)
        # The peer has the form of this node.
        self.assertEqual(set(os.listdir(root / "blocks")), set(os.listdir(self.blocks)))
        self.assertEqual((root / "registry" / service_id / "wbp.bin").read_bytes(), wbp)

        self.forget(service_id, os.listdir(self.blocks))
        received = self.get(channel, service_id)
        self.assertLess(self.wire.received, most)
        self.assertGreater(self.wire.received, UNIQUE)
        self.assertEqual(self.id_of(received), service_id)
        self.assertEqual(Path(received, "wbp.bin").read_bytes(), wbp)
        shutil.move(received, self.registry + service_id)
        self.assert_each_text_is_one_block(service_id)
        self.assertEqual(self.load(service_id), service)

    def test_a_node_that_holds_the_blocks_receives_none_of_them(self):
        service_id, _ = self.store()
        root, channel = self.peer(PACE_SECONDS, blocks=os.listdir(self.blocks))
        self.send(channel, service_id)
        self.assertLess(self.wire.sent, 60_000)
        self.assertEqual(self.id_of(root / "registry" / service_id), service_id)
        received = self.get(channel, service_id)
        self.assertLess(self.wire.received, 60_000)
        self.assertEqual(self.id_of(received), service_id)


if __name__ == "__main__":
    pytest.main([__file__])
