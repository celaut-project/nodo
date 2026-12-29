"""The big texts of a service in a workload go and stay as blocks (#803, part B).

A ``Service`` can hold a ``Service`` in ``Workload.dependency``, at any depth, and each one has
its own bibliography. A text that is in more than one of them is one block: it goes one time and
the disk has it one time. The id of the service does not change.
"""
import hashlib
import io
import json
import os
import random
import shutil
import subprocess
import sys
import tarfile
import time
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import patch

import grpc
import pytest
from bee_rpc import block_builder
from bee_rpc.block_driver import generate_wbp_file
from bee_rpc.client import MAX_BLOCK_NESTING, Dir, parse_from_buffer, serialize_to_buffer
from bee_rpc.reader import read_block, read_multiblock_directory
from bee_rpc.utils import Enviroment, block_pointer

import tests.test_omit_filesystem as node
from protos import celaut_pb2 as celaut, pack_pb2
from src.commands.packer.zip_with_dockerfile import packer_service_client
from src.utils import descriptor_blocks, descriptor_file, partial_service, service_canonical
from src.utils.formal_parts import FormalPartsError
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
    service.bibliography.add().parts.add(text=SMALL)
    for name in names:
        added = service.bibliography.add()
        added.parts.add(text=TEXTS[name])
        added.parts.add(ref=0)
        # This text is not ASCII, and its length moves the places of the blocks after it.
        added.parts.add(text=("h\u00e9llo \u2713 " * (9 * len(entry))).encode())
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


def write_directory(directory, expanded, content, block_id, wbp):
    """A multiblock directory whose block is the first ``content`` of ``expanded``."""
    first, last = expanded.split(content, 1)
    os.makedirs(directory)
    for name, data in (("1", first), ("2", last), ("wbp.bin", wbp),
                       ("_.json", json.dumps([1, [block_id, [1]], 2]).encode())):
        Path(directory, name).write_bytes(data)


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
        spec.nested_blocks = descriptor_blocks.NestedBlocks()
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
        with patch.object(node.storage_module, "_database_keys", set):
            node.storage_module.prune_blocks(remove=True)
            self.assertNotIn(stray, os.listdir(self.blocks))
            self.assert_each_text_is_one_block(service_id)
            # A partial service loses its filesystem only.
            with patch.object(partial_service, "omit_fs_enabled", lambda: True):
                node.storage_module.prune_blocks(remove=True)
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
        place(service)[1].parts[0].text = self.pointer
        return service

    def test_the_node_does_not_read_a_block_that_the_peer_did_not_send(self):
        for place in (lambda s: s.bibliography, deepest):
            service_id, service = self.store(self.with_pointer(place, self.secret))
            path = self.registry + service_id
            self.assertEqual(self.id_of(path), service_id)
            self.assertEqual(place(self.load(service_id))[1].parts[0].text, self.pointer)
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


    def store_with_lookalike(self, place, block_id=None):
        """A service whose big texts are blocks, with a text that has the bytes of a pointer to
        one of its blocks (``block_id``, or the block of its filesystem). The builder of bee-rpc
        cannot make it: the text is written in the files after."""
        other = os.urandom(len(block_pointer(block_id=BLOCKS["B"]).SerializeToString()))
        service = with_workloads()
        place(service)[1].parts[0].text = other
        old_id, _ = self.store(service)
        pointer = block_pointer(block_id=block_id or self.filesystem).SerializeToString()
        for path in files_of(self.registry + old_id):
            path.write_bytes(path.read_bytes().replace(other, pointer))
        service_id = self.id_of(self.registry + old_id)
        os.rename(self.registry + old_id, self.registry + service_id)
        metadata = Path(self.metadata, old_id).read_bytes()
        Path(self.metadata, service_id).write_bytes(
            metadata.replace(bytes.fromhex(old_id), bytes.fromhex(service_id)))
        os.remove(self.metadata + old_id)
        place(service)[1].parts[0].text = pointer
        return service_id, service

    def test_a_pointer_to_a_block_of_the_same_service_stays_a_text(self):
        """In a complete node, and in a node that omits the filesystems."""
        for place in (lambda s: s.bibliography, deepest):
            for block in (None, BLOCKS["B"], BLOCKS["D"]):
                service_id, service = self.store_with_lookalike(place, block)
                path = self.registry + service_id
                texts = set(BLOCKS.values())
                self.assertEqual(set(descriptor_blocks.service_blocks(path)), texts)
                self.assertEqual(partial_service.filesystem_blocks(service_id), [self.filesystem])
                self.assertEqual(self.load(service_id), service)
                service_canonical.enforce_bibliography_path(path)
                bee = self.export(service_id)
                for omit_fs, validate in ((False, True), (True, True), (True, False)):
                    with self.subTest(block=block, omit_fs=omit_fs, validate=validate):
                        self.forget(service_id, os.listdir(self.blocks))
                        with patch.object(node.import_module, "VALIDATE_ON_IMPORT", validate):
                            self.assertEqual(self.do_import(bee, omit_fs=omit_fs), service_id)
                        self.assertEqual(self.is_partial(service_id), omit_fs)
                        self.assertEqual(self.load(service_id), service)
                        self.assertEqual(set(os.listdir(self.blocks)),
                                         texts | (set() if omit_fs else {self.filesystem}))
                        self.assertEqual(partial_service.unreadable_services(), {})

    def test_a_text_that_the_builder_takes_for_a_missed_pointer(self):
        """A file of an inline filesystem is a block that the builder does not find. A text with
        the bytes of its pointer keeps the count of the blocks right, and the bytes wrong."""
        content = b"".join(read_block(self.secret))
        pointer = block_pointer(block_id=self.secret).SerializeToString()

        def service(file):
            message = with_workloads()
            message.bibliography[0].parts[0].text = pointer
            tree = celaut.Service.Container.Filesystem()
            tree.branch.add(name="big").file = file
            message.container.filesystem = tree.SerializeToString()
            return message.SerializeToString()

        directory = self.root + "/inline"
        expanded = service(content)
        write_directory(directory, expanded, content, self.secret, wbp=service(pointer))
        self.assertEqual(b"".join(read_multiblock_directory(directory)), expanded)
        self.assertEqual(descriptor_blocks.service_blocks(directory), [])
        partial_service.keep_blocks(directory)
        self.assertEqual(b"".join(read_multiblock_directory(directory)), expanded)


class CheckTests(Node):
    """The check of the bibliography, with the texts as blocks."""

    def refused(self, path):
        try:
            service_canonical.enforce_bibliography_path(path)
        except service_canonical.ServiceNotCanonical:
            return True
        return False

    def assert_not_read(self, path):
        """No reader takes a service whose files do not agree."""
        self.assertTrue(self.refused(path))
        shutil.move(path, self.registry + "ab")
        try:
            with self.assertRaises(ServiceSpecUnavailable):
                self.load("ab")
            with self.assertRaises((ValueError, OSError)):
                partial_service.filesystem_blocks("ab")
            with self.assertRaises((ValueError, OSError)):
                partial_service.blocks_in_use()
            self.assertEqual(partial_service.unreadable_services(), {"ab": []})
        finally:
            shutil.rmtree(self.registry + "ab", ignore_errors=True)

    def test_the_memory_does_not_grow_with_the_pointers_to_a_block(self):
        size, count = len(TEXTS["C"]), 200
        block = bytes.fromhex(descriptor_blocks.ensure_block(TEXTS["C"]))
        service = celaut.Service()
        service.bibliography.add().parts.add(text=SMALL)
        for _ in range(count):
            entry = service.bibliography.add()
            entry.parts.add(text=block_pointer(block_id=block).SerializeToString())
            entry.parts.add(ref=0)
        _, built = block_builder.build_multiblock(service, [block])

        def peak():
            lines = Path("/proc/self/status").read_text().splitlines()
            return next(int(line.split()[1]) for line in lines if line.startswith("VmHWM")) * 1024

        try:
            Path("/proc/self/clear_refs").write_text("5")
            before = peak()
        except (OSError, StopIteration):
            self.skipTest("The kernel does not give the peak memory.")
        service_canonical.enforce_bibliography_path(built)
        self.assertLess(peak() - before, 20 * size)
        # A load needs a copy for each pointer, and asks for all of them.
        stored = descriptor_blocks.read_stored(built)
        self.assertEqual(descriptor_blocks.expansion_size(stored), count * size)
        shutil.move(built, self.registry + "ab")
        asked = []
        with patch.object(node.nodo_utils, "mem_manager",
                          lambda size, timeout=None: asked.append(size) or nullcontext()):
            self.load("ab")
        self.assertEqual(asked[-1], 2 * count * size)

    def random_service(self, rnd, depth=2):
        """A service, and sometimes with one or more faults."""
        service = celaut.Service()
        service.container.init.entry_path.append("/" + "x" * rnd.randrange(200))
        size = rnd.randrange(1, 6)
        fault = 0.02 if rnd.random() < 0.5 else 0

        def descriptor(target, below):
            previous = None
            for _ in range(rnd.randrange(1, 5)):
                kind = "text" if not below and rnd.random() >= fault else rnd.choice(["text", "ref"])
                if kind == previous == "text" and rnd.random() >= fault:
                    continue
                previous = kind
                if kind == "ref":
                    limit = size + 1 if rnd.random() < fault else below
                    target.parts.add(ref=rnd.randrange(max(1, limit)))
                else:
                    text = b"" if rnd.random() < fault else rnd.choice(self.texts)
                    target.parts.add(text=text)

        descriptor(service.schema, size)
        for i in range(size):
            descriptor(service.bibliography.add(), i)
        for clauses in (service.possible_environment_workload, service.initial_environment_workload):
            if depth and rnd.random() < 0.6:
                dependency(clauses).CopyFrom(self.random_service(rnd, depth - 1))
        return service

    def test_the_result_is_the_one_of_the_expanded_message(self):
        rnd = random.Random(826)
        # A lookalike, small texts, and texts that go as blocks.
        self.texts = [block_pointer(block_id="ab" * 32).SerializeToString(), b"a", SMALL,
                      *(TEXTS[name][:70_000] for name in "ABD")]
        results = []
        for number in range(150):
            service, built = self.build(self.random_service(rnd))
            partial_service.keep_blocks(built)
            expanded = celaut.Service.FromString(service.SerializeToString())
            try:
                descriptor_file.validate(expanded)
                expected = False
            except FormalPartsError:
                expected = True
            with self.subTest(number):
                stored = descriptor_blocks.read_stored(built)
                self.assertEqual(self.refused(built), expected)
                self.assertEqual(descriptor_blocks.expand_bibliographies(stored), expanded)
            results.append((expected, bool(stored.texts)))
            shutil.rmtree(built)
        for expected in (True, False):
            self.assertGreater(results.count((expected, True)), 20)

    def test_a_block_with_no_bytes_is_an_empty_text(self):
        empty = descriptor_blocks.ensure_block(b"")
        service = celaut.Service()
        service.bibliography.add().parts.add(text=block_pointer(block_id=empty).SerializeToString())
        _, built = block_builder.build_multiblock(service, [bytes.fromhex(empty)])
        self.assertEqual(descriptor_blocks.service_blocks(built), [empty])
        self.assertTrue(self.refused(built))

    def test_files_that_do_not_agree_are_not_read(self):
        service_id, _ = self.store()
        good = self.registry + service_id
        entries = json.loads(Path(good, "_.json").read_text())
        texts = [i for i, e in enumerate(entries) if isinstance(e, list) and e[0] != self.filesystem]
        first, second = texts[0], next(i for i in texts if entries[i][0] != entries[texts[0]][0])
        pointers = {i: block_pointer(block_id=entries[i][0]).SerializeToString() for i in texts}

        def changed(change):
            copy = json.loads(json.dumps(entries))
            return json.dumps(change(copy) or copy).encode()

        def swap(e):
            e[first], e[second] = e[second], e[first]

        wbp = Path(good, "wbp.bin").read_bytes()
        cases = {
            "other order of the blocks": ("_.json", changed(swap)),
            "a block that is not named": ("_.json", changed(lambda e: e[:first] + e[first + 1:])),
            "no block": ("_.json", b"[1]"),
            "two blocks together": ("_.json", changed(lambda e: e[:first] + [e[first]] + e[first:])),
            "a part that is not there": ("_.json", changed(lambda e: e + [e[first], 9999])),
            "not a list": ("_.json", b"7"),
            "not JSON": ("_.json", b"["),
            "a name that is not an id": ("_.json", changed(lambda e: e[first].__setitem__(0, "../x"))),
            "a part with other bytes": ("1", b"\x12\x01x" + Path(good, "1").read_bytes()),
            "a pointer to another block": ("wbp.bin", wbp.replace(pointers[first], pointers[second], 1)),
            "a longer wbp.bin": ("wbp.bin", wbp + b"\x12\x01x"),
            "a shorter wbp.bin": ("wbp.bin", wbp[:-3]),
        }
        for name, (file, data) in cases.items():
            with self.subTest(name):
                bad = self.root + "/bad"
                shutil.copytree(good, bad)
                Path(bad, file).write_bytes(data)
                shutil.move(good, self.root + "/good")
                try:
                    self.assert_not_read(bad)
                finally:
                    shutil.rmtree(bad, ignore_errors=True)
                    shutil.move(self.root + "/good", good)
        self.assertFalse(self.refused(good))

    def test_a_part_that_is_named_two_times(self):
        """The two parts have the same bytes, so only the number of the part is wrong."""
        service = celaut.Service()
        for _ in range(2):
            service.bibliography.add().parts.add(text=TEXTS["A"])
        _, built = block_builder.build_multiblock(service, [])
        partial_service.keep_blocks(built)
        manifest = Path(built, "_.json")
        entries = json.loads(manifest.read_text())
        self.assertFalse(self.refused(built))
        self.assertEqual(*(Path(built, str(entries[i])).read_bytes() for i in (0, 2)))
        manifest.write_text(json.dumps(entries[:2] + entries[:1] + entries[3:]))
        self.assert_not_read(built.rstrip(os.sep))

    def test_a_length_that_is_not_the_one_of_the_block(self):
        """The field says one byte more than the block has: the next byte of the message."""
        text = TEXTS["A"]
        service = celaut.Service()
        service.bibliography.add().parts.add(text=text + b"!")
        expanded = service.SerializeToString()
        service.bibliography[0].parts[0].text = pointer = \
            block_pointer(block_id=descriptor_blocks.ensure_block(text)).SerializeToString()
        bad = self.root + "/bad"
        write_directory(bad, expanded, text, BLOCKS["A"], service.SerializeToString())
        self.assertTrue(self.refused(bad))
        Path(bad, "2").write_bytes(b"")
        self.assertIn(pointer, Path(bad, "wbp.bin").read_bytes())
        self.assertTrue(self.refused(bad))

    def test_a_length_in_the_place_of_a_reference(self):
        """A peer says that a reference is a length. bee-rpc then writes a smaller one, and the
        reference that is out of range in the message is in range in ``wbp.bin``."""
        text = TEXTS["C"]
        # The bytes that the pointer saves, less the two bytes of each of two shorter lengths.
        less = len(text) - len(block_pointer(block_id=BLOCKS["C"]).SerializeToString()) + 4
        head = celaut.Service()
        head.bibliography.add().parts.add(text=SMALL)
        ref, body = celaut.Descriptor(), celaut.Descriptor()
        ref.parts.add(ref=less)
        body.parts.add(text=text)
        # A field that no parser knows. The shorter part of the reference takes it in wbp.bin.
        entry = ref.SerializeToString() + b"\x78\x00" + body.SerializeToString()
        expanded = head.SerializeToString() + b"\x42" + descriptor_blocks.encode_bytes(len(entry)) + entry
        service = celaut.Service.FromString(expanded)
        descriptor_blocks.ensure_block(text)
        with self.assertRaises(FormalPartsError):
            descriptor_file.validate(service)
        bad = self.root + "/bad"
        write_directory(bad, expanded, text, BLOCKS["C"], b"")
        at = expanded.index(text)
        reference = descriptor_blocks.encode_bytes(less)
        of_text, of_part, of_ref = at - 3, at - 7, at - 10 - len(reference)
        self.assertEqual(expanded[of_ref:of_ref + len(reference)], reference)
        of_entry = len(head.SerializeToString()) + 1
        Path(bad, "_.json").write_text(json.dumps(
            [1, [BLOCKS["C"], [of_entry, of_ref, of_part, of_text]], 2]))
        generate_wbp_file(bad)
        written = celaut.Service.FromString(Path(bad, "wbp.bin").read_bytes())
        self.assertEqual(written.bibliography[1].parts[0].ref, 0)
        descriptor_file.validate(written)
        self.assert_not_read(bad)

    def test_a_block_in_another_field(self):
        """The readers do not expand it, so the bytes would not be the ones of the id."""
        block = bytes.fromhex(descriptor_blocks.ensure_block(TEXTS["A"]))
        pointer = block_pointer(block_id=block).SerializeToString()
        places = {
            "the value of a policy": lambda s: s.api.slot.add().policies.add(),
            "a text that is not in a bibliography": lambda s: s.schema.parts.add(),
        }
        for name, place in places.items():
            with self.subTest(name):
                service = with_workloads()
                target = place(service)
                setattr(target, "text" if hasattr(target, "text") else "value", pointer)
                _, built = block_builder.build_multiblock(service, [block])
                self.assert_not_read(built.rstrip(os.sep))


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
