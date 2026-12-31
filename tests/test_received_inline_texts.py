"""A received service with its big texts inline (issue #952): the node moves them to blocks on
disk (``descriptor_blocks.block_inline_texts``), and the expanded bytes do not change.
"""
import json
import os
import shutil

import pytest
from bee_rpc import block_builder
from bee_rpc.block_driver import generate_wbp_file
from bee_rpc.client import Dir, serialize_to_buffer
from bee_rpc.reader import read_multiblock_directory
from bee_rpc.utils import METADATA_FILE_NAME, Enviroment, block_pointer

from tests.config_bootstrap import load_example_config
load_example_config()

from protos import celaut_pb2 as pb
from protos import registry_pb2
from src.commands import import_bee
from src.utils import descriptor_blocks, descriptor_limit, partial_service, service_canonical
from src.utils.descriptor_store import DescriptorStoreFull
from src.utils.hashing import get_configured_hash_spec

BIG = descriptor_blocks.MIN_BLOCK_TEXT


@pytest.fixture(autouse=True)
def block_dir(monkeypatch, tmp_path):
    directory = str(tmp_path / "blocks") + "/"
    os.makedirs(directory)
    monkeypatch.setattr(Enviroment, "block_dir", directory)
    monkeypatch.setattr(Enviroment, "cache_dir", str(tmp_path / "cache") + "/")
    os.makedirs(Enviroment.cache_dir)
    monkeypatch.setattr(Enviroment, "resolve_block", None)
    registry = str(tmp_path / "services") + "/"  # A removal of blocks reads it.
    os.makedirs(registry)
    monkeypatch.setattr(partial_service, "REGISTRY", registry)
    descriptor_blocks._text_ids.clear()
    yield directory


def _text(seed: str, size: int = BIG) -> bytes:
    return (seed.encode() * size)[:size]


def _service(*texts: bytes, nested: int = 0) -> pb.Service:
    service = pb.Service(prose="a service")
    service.container.architecture.parts.add().text = b"an architecture"
    service.container.filesystem = b"".join([b"\x0a\x05\x0a\x01a\x12\x00"])
    for text in texts:
        entry = service.bibliography.add()
        entry.parts.add().text = text
        if len(service.bibliography) > 1:
            entry.parts.add().ref = 0
    inner = service
    for depth in range(nested):
        dependency = inner.initial_environment_workload.add().any_of.add().workloads.add()
        inner = dependency.dependency.service
        inner.bibliography.add().parts.add().text = _text(f"nested {depth}")
    return service


def _varint(value: int) -> bytes:
    out = bytearray()
    while value > 0x7F:
        out.append(value & 0x7F | 0x80)
        value >>= 7
    out.append(value)
    return bytes(out)


def _field(number: int, content: bytes) -> bytes:
    return _varint(number << 3 | 2) + _varint(len(content)) + content


def _file(tmp_path, data: bytes) -> str:
    path = str(tmp_path / "received")
    with open(path, "wb") as f:
        f.write(data)
    return path


def _expansion(path: str) -> bytes:
    if not os.path.isdir(path):
        with open(path, "rb") as f:
            return f.read()
    return b"".join(read_multiblock_directory(path, ignore_blocks=True))


def _blocked(path: str, data: bytes) -> pb.Service:
    """The service at ``path``, rewritten, with the checks that the node makes."""
    assert _expansion(path) == data
    stored = descriptor_blocks.read_stored(path)
    assert all(len(part.text) < BIG for part in descriptor_blocks._texts(stored.message))
    with open(os.path.join(path, "wbp.bin"), "rb") as f:
        assert len(f.read()) < 2 * BIG  # One text of less than BIG can stay.
    return descriptor_blocks.expand_bibliographies(stored)


def test_the_texts_of_each_depth_go_to_blocks(tmp_path):
    service = _service(_text("a"), _text("b", BIG - 1), _text("a"), _text("c", 3 * BIG), nested=3)
    data = service.SerializeToString()
    path = _file(tmp_path, data)
    service_canonical.block_inline_texts(path)
    assert _blocked(path, data) == service
    service_canonical.enforce_spec_path(path)
    service_canonical.enforce_bibliography_path(path)
    # The same text two times is one block: "a", "c" and one for each nested service.
    assert len(set(descriptor_blocks.service_blocks(path))) == 5
    assert len(descriptor_blocks.service_blocks(path)) == 5


def test_a_service_with_no_big_text_does_not_change(tmp_path):
    data = _service(_text("a", BIG - 1)).SerializeToString()
    path = _file(tmp_path, data)
    service_canonical.block_inline_texts(path)
    assert os.path.isfile(path) and _expansion(path) == data


def test_unknown_repeated_and_out_of_order_fields_stay(tmp_path):
    entry = _field(1, _field(1, _text("a")))
    two_texts = _field(1, _field(1, _text("b")) + _field(1, _text("c")))
    data = (_field(8, entry + _field(77, b"unknown")) + _field(8, two_texts)
            + _field(99, _text("unknown")) + _field(2, b"prose after the bibliography")
            + _field(8, entry))
    path = _file(tmp_path, data)
    descriptor_blocks.block_inline_texts(path)
    assert _expansion(path) == data
    with open(os.path.join(path, METADATA_FILE_NAME)) as f:
        blocks = [e for e in json.load(f) if type(e) is list]
    assert len(blocks) == 4  # "a" two times, "b" and "c". Not the unknown field.


def test_a_length_with_extra_bytes_on_the_way_to_a_big_text(tmp_path, block_dir, monkeypatch):
    part = _field(1, _text("a"))
    long = bytearray(_varint(len(part)))
    long[-1] |= 0x80
    data = _field(8, _varint(1 << 3 | 2) + bytes(long) + b"\x00" + part)
    path = _file(tmp_path, data)
    with pytest.raises(service_canonical.ServiceNotCanonical, match="more bytes"):
        service_canonical.block_inline_texts(path)
    assert _expansion(path) == data and os.listdir(block_dir) == []
    # A node that keeps such a service keeps it as it came.
    monkeypatch.setattr(service_canonical, "policy", lambda: "warn")
    service_canonical.block_inline_texts(path)
    assert os.path.isfile(path) and _expansion(path) == data


def test_a_wrong_place_of_a_block_of_the_sender_is_refused(tmp_path, block_dir):
    path = _multiblock(_service(_text("a")), b"\x0a\x00" * 5000)
    with open(os.path.join(path, METADATA_FILE_NAME)) as f:
        entries = json.load(f)
    entries[1][1] = entries[1][1][-1:]  # The length around the filesystem is not there.
    with open(os.path.join(path, METADATA_FILE_NAME), "w") as f:
        json.dump(entries, f)
    blocks, cache = set(os.listdir(block_dir)), os.listdir(Enviroment.cache_dir)
    with pytest.raises(service_canonical.ServiceNotCanonical):
        service_canonical.block_inline_texts(path)
    assert set(os.listdir(block_dir)) == blocks and os.listdir(Enviroment.cache_dir) == cache


@pytest.mark.parametrize("damage", [
    lambda data: data[:-1],                          # Truncated.
    lambda data: data[:len(data) // 2],
    lambda data: data + b"\xff",                     # A varint with no end.
    lambda data: data + _varint(8 << 3 | 2) + _varint(1000),  # Longer than the message.
    lambda data: data + b"\x00\x00",                 # The field number 0.
    lambda data: data + _varint(5 << 3 | 3),         # A group.
])
def test_malformed_input_is_refused_and_leaves_nothing(tmp_path, block_dir, damage):
    data = damage(_service(_text("a")).SerializeToString())
    path = _file(tmp_path, data)
    with pytest.raises(service_canonical.ServiceNotCanonical):
        service_canonical.block_inline_texts(path)
    assert _expansion(path) == data
    assert os.listdir(block_dir) == [] and os.listdir(Enviroment.cache_dir) == []


def test_too_many_messages_in_messages_are_refused(tmp_path):
    data = _field(8, _field(1, _field(1, _text("a"))))
    for _ in range(60):  # A Service in a workload is 5 messages.
        data = _field(7, _field(1, _field(1, _field(2, _field(2, data)))))
    with pytest.raises(service_canonical.ServiceNotCanonical, match="too many"):
        service_canonical.block_inline_texts(_file(tmp_path, data))


def test_a_full_descriptor_store_refuses_the_service(tmp_path, block_dir, monkeypatch):
    monkeypatch.setattr(descriptor_limit, "max_bytes", lambda: BIG)
    data = _service(_text("a"), _text("b")).SerializeToString()
    path = _file(tmp_path, data)
    with pytest.raises(DescriptorStoreFull):
        service_canonical.block_inline_texts(path)
    assert _expansion(path) == data
    assert [n for n in os.listdir(block_dir) if ".tmp" in n] == []
    assert os.listdir(Enviroment.cache_dir) == []


def _multiblock(service: pb.Service, contents) -> str:
    """``service`` as a directory with the filesystem as a block."""
    block_id = descriptor_blocks.ensure_block(contents)
    service.container.filesystem = block_pointer(block_id=block_id).SerializeToString()
    _, directory = block_builder.build_multiblock(service, [bytes.fromhex(block_id)])
    return directory.rstrip(os.sep)


def test_the_texts_go_to_blocks_around_a_filesystem_block(tmp_path):
    path = _multiblock(_service(_text("a"), _text("b"), nested=1), b"\x0a\x00" * 5000)
    data = _expansion(path)
    descriptor_blocks.block_inline_texts(path)
    service = _blocked_filesystem(path, data)
    assert [len(part.text) for part in descriptor_blocks._texts(service)][:1] == [BIG]


def _blocked_filesystem(path: str, data: bytes) -> pb.Service:
    assert _expansion(path) == data
    stored = descriptor_blocks.read_stored(path)
    assert len(stored.texts) == 3
    return descriptor_blocks.expand_bibliographies(stored)


def test_the_texts_of_a_tail_block_go_to_blocks(tmp_path, block_dir):
    """A sender can put the end of the message, with its texts inline, in one block."""
    service = _service(_text("a"), _text("b", 3 * BIG))
    data = service.SerializeToString()
    tail = service.SerializeToString()[len(pb.Service(prose="a service",
                                                      container=service.container)
                                           .SerializeToString()):]
    head = data[:-len(tail)]
    directory = str(tmp_path / "tail")
    os.makedirs(directory)
    for name, content in (("1", head), ("2", b"")):
        with open(os.path.join(directory, name), "wb") as f:
            f.write(content)
    with open(os.path.join(directory, METADATA_FILE_NAME), "w") as f:
        json.dump([1, [descriptor_blocks.ensure_block(tail), []], 2], f)
    generate_wbp_file(directory)
    assert _expansion(directory) == data
    descriptor_blocks.block_inline_texts(directory)
    assert _blocked(directory, data) == service


@pytest.mark.parametrize("omit", [False, True])
def test_an_import_of_inline_texts_stores_them_as_blocks(tmp_path, block_dir, monkeypatch, omit):
    registry, metadata = str(tmp_path / "registry") + "/", str(tmp_path / "metadata") + "/"
    os.makedirs(registry)
    os.makedirs(metadata)
    for module, name, value in (
            (import_bee, "REGISTRY", registry), (import_bee, "METADATA_REGISTRY", metadata),
            (import_bee, "BLOCKDIR", block_dir), (import_bee, "VALIDATE_ON_IMPORT", True),
            (partial_service, "REGISTRY", registry), (partial_service, "BLOCKDIR", block_dir)):
        monkeypatch.setattr(module, name, value)
    service = _service(_text("a"), _text("b"))
    tree = pb.Service.Container.Filesystem()  # Each name is there one time (#1000).
    for number in range(30_000):
        tree.branch.add(name=f"file-{number:05}")
    built = _multiblock(service, tree.SerializeToString())
    spec = get_configured_hash_spec()
    service_id = import_bee._compute_service_hash(built, spec)
    record = registry_pb2.Metadata(hashtag=registry_pb2.Metadata.HashTag(
        hash=[pb.Hash(type=spec.id_bytes, value=bytes.fromhex(service_id))]))
    bee = str(tmp_path / "service.bee")
    with open(bee, "wb") as f:  # With no transport form: the texts go inline.
        for buffer in serialize_to_buffer(iter([record, Dir(dir=built, _type=pb.Service)]),
                                          indices={1: registry_pb2.Metadata, 2: pb.Service}):
            data = buffer.SerializeToString()
            f.write(len(data).to_bytes(4, "big") + data)
    shutil.rmtree(block_dir)
    os.makedirs(block_dir)

    assert import_bee.import_bee(bee, omit_fs=omit) == service_id
    stored = descriptor_blocks.read_stored(registry + service_id)
    assert len(stored.texts) == 2
    assert descriptor_blocks.expand_bibliographies(stored).bibliography == service.bibliography
    assert partial_service.is_partial(service_id, registry) == omit
