"""The bibliography that keeps no second copy of its documents in memory, also with block
pointers in their place. The bytes are the ones of the form that loads the texts."""
import os
import tempfile
import tracemalloc
from pathlib import Path
from unittest.mock import patch

import pytest
from bee_rpc import block_builder
from bee_rpc.utils import Enviroment, block_pointer

from tests.config_bootstrap import load_example_config

load_example_config()

from protos import celaut_pb2 as celaut  # noqa: E402
from src.identity import schemas  # noqa: E402
from src.utils import descriptor_blocks, descriptor_file  # noqa: E402
from tests.own_process import in_own_process  # noqa: E402
from tests.test_descriptor_blocks import block_dir  # noqa: E402,F401 (a fixture)

MB = 1024 * 1024


def _catalog_message(rels):
    """A Service in catalog form that names each file of ``rels``."""
    view = descriptor_file.catalog_view()
    service = celaut.Service(schema=schemas.schema("celaut.Service"))
    for rel in rels:
        service.network.add().domain.descriptor.parts.add(ref=view.rels.index(rel))
    return service


def _some_files():
    """A few files of the contract: the three biggest documents that are smaller than 4 MB,
    and some small files of the other folders."""
    rels = descriptor_file.files()

    def size(rel):
        return os.path.getsize(os.path.join(descriptor_file.ROOT, rel))

    big = sorted((r for r in rels if descriptor_file.is_document(r) and size(r) < 4 * MB),
                 key=size)[-3:]
    assert big and size(big[0]) > descriptor_blocks.MIN_BLOCK_TEXT
    return big + [r for r in rels if r.startswith(("networks", "protocols"))][:12]


def _built(service, blocks):
    descriptor_blocks.block_texts(service, blocks)
    block_id, directory = block_builder.build_multiblock(
        pf_object_with_block_pointers=service, blocks=blocks)
    files = {name: Path(directory, name).read_bytes() for name in os.listdir(directory)}
    return block_id, files, sorted(blocks)


def test_the_stored_service_has_the_same_bytes(block_dir):
    extras = schemas.documents("celaut.Service")
    filesystem = block_pointer(
        block_id=bytes.fromhex(descriptor_blocks.ensure_block(b"f" * 100))).SerializeToString()
    first = [bytes.fromhex(descriptor_blocks.ensure_block(b"f" * 100))]

    old = _catalog_message(_some_files())
    old.container.filesystem = filesystem
    old.bibliography.extend(descriptor_file.message_bibliography([old], extras=extras))
    expected = _built(old, list(first))
    held = {name: Path(block_dir, name).read_bytes() for name in os.listdir(block_dir)
            if os.path.isfile(os.path.join(block_dir, name))}
    for name in held:
        os.remove(os.path.join(block_dir, name))
    descriptor_blocks._text_ids.clear()
    descriptor_blocks.ensure_block(b"f" * 100)

    new = _catalog_message(_some_files())
    new.container.filesystem = filesystem
    blocks = list(first)
    new.bibliography.extend(descriptor_blocks.blocked_bibliography([new], blocks, extras=extras))
    assert len(blocks) > 3
    assert _built(new, blocks) == expected
    assert {name: Path(block_dir, name).read_bytes() for name in held} == held


def test_replace_text_changes_no_other_byte():
    rels = _some_files()
    old, new = _catalog_message(rels), _catalog_message(rels)
    extras = schemas.documents("celaut.Service")
    plain = descriptor_file.message_bibliography([old], extras=extras)
    asked = []

    def replace(path, offset, length):
        asked.append(os.path.relpath(path, descriptor_file.ROOT))
        return b"#%d" % length if length > 100 else None

    given = descriptor_file.message_bibliography([new], extras=extras, replace_text=replace)
    assert new == old
    # Only the documents are asked for, and only their texts change.
    assert asked and all(descriptor_file.is_document(rel) for rel in asked)
    documents = {descriptor_file.load_message(rel).parts[0].text for rel in asked}
    changed = 0
    for made, full in zip(given, plain):
        if full.parts and full.parts[0].text in documents and len(full.parts[0].text) > 100:
            full.parts[0].text = b"#%d" % len(full.parts[0].text)
            changed += 1
        assert made == full
    assert changed >= 3 and len(given) == len(plain)


def _root(folder, count, size):
    """A catalog with ``count`` documents of ``size`` bytes."""
    stone = Path(folder, "documents", "stone.descriptor")
    stone.parent.mkdir(parents=True)
    stone.write_bytes(b"tags: a\n\n=== formal\na stone\n")
    stone_id = descriptor_file.file_id("documents/stone.descriptor", folder).encode()
    for i in range(count):
        Path(folder, "documents", f"d{i}.descriptor").write_bytes(
            b"tags: a\n\n=== formal\n" + bytes([65 + i]) * size + b"\n" + stone_id + b"\n")
    rels = descriptor_file.files(folder)
    message = celaut.Service()
    for i, rel in enumerate(rels):
        message.network.add().domain.descriptor.parts.add(ref=i)
    return message


def _peak(action) -> int:
    tracemalloc.start()
    try:
        action()
        return tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()


@in_own_process
def test_the_bibliography_does_not_keep_the_documents(tmp_path):
    size = 4 * MB
    message = _root(str(tmp_path / "root"), 6, size)
    made = []

    def build():
        clone = celaut.Service()
        clone.CopyFrom(message)
        made[:] = descriptor_file.message_bibliography([clone], str(tmp_path / "root"))

    # ``tracemalloc`` does not see the memory of protobuf: this is the memory of the reads.
    assert _peak(build) < 4 * size
    assert len(made) == 7


@in_own_process
def test_replaced_texts_are_not_read(tmp_path):
    size = 4 * MB
    message = _root(str(tmp_path / "root"), 6, size)
    assert _peak(lambda: descriptor_file.message_bibliography(
        [message], str(tmp_path / "root"),
        replace_text=lambda path, offset, length: b"#" if length > 100 else None)) < size  # Six documents.


@in_own_process
def test_the_blocks_are_written_in_pieces(tmp_path):
    size = 8 * MB
    message = _root(str(tmp_path / "root"), 4, size)
    catalog = str(tmp_path / "root")
    build = descriptor_file.message_bibliography
    blocks = []
    with patch.object(Enviroment, "block_dir", str(tmp_path / "blocks") + "/"), \
            patch.object(Enviroment, "resolve_block", None), \
            patch.object(descriptor_file, "message_bibliography",
                         lambda messages, **kw: build(messages, catalog, **kw)):
        peak = _peak(lambda: descriptor_blocks.blocked_bibliography([message], blocks))
        assert [os.path.getsize(os.path.join(Enviroment.block_dir, b.hex())) for b in blocks] \
            == [size + 1] * 4  # The newline before the stone.
    assert peak < 4 * MB


def test_a_file_that_changes_before_the_write_gives_no_block(tmp_path):
    size = 2 * descriptor_blocks.MIN_BLOCK_TEXT
    root = tmp_path / "root"
    message = _root(str(root), 1, size)
    build = descriptor_file.message_bibliography
    ensure = descriptor_blocks._ensure_blocks
    blocks, ids = [], []

    def change_then_ensure(wanted):
        ids.extend(block_id for block_id, _, _ in wanted)
        path = root / "documents" / "d0.descriptor"
        # The same size, as a new version of the node can have.
        path.write_bytes(path.read_bytes().replace(b"A", b"Z"))
        return ensure(wanted)

    with patch.object(Enviroment, "block_dir", str(tmp_path / "blocks") + "/"), \
            patch.object(Enviroment, "resolve_block", None), \
            patch.object(descriptor_file, "message_bibliography",
                         lambda messages, **kw: build(messages, str(root), **kw)), \
            patch.object(descriptor_blocks, "_ensure_blocks", change_then_ensure):
        with pytest.raises(OSError, match="changed before its write"):
            descriptor_blocks.blocked_bibliography([message], blocks)
    assert len(ids) == 1 and not blocks
    assert os.listdir(tmp_path / "blocks") == []


def test_a_document_that_grows_after_its_range_is_read_stops_the_call(tmp_path):
    size = 2 * descriptor_blocks.MIN_BLOCK_TEXT
    root = tmp_path / "root"
    message = _root(str(root), 1, size)
    build = descriptor_file.message_bibliography
    ranges = descriptor_file._Catalog.text_ranges
    blocks = []

    def ranges_then_grow(catalog, i):
        found = ranges(catalog, i)
        path = root / "documents" / "d0.descriptor"
        path.write_bytes(path.read_bytes().replace(b"AAAA", b"AAAAAAAA", 1))
        return found

    with patch.object(Enviroment, "block_dir", str(tmp_path / "blocks") + "/"), \
            patch.object(Enviroment, "resolve_block", None), \
            patch.object(descriptor_file, "message_bibliography",
                         lambda messages, **kw: build(messages, str(root), **kw)), \
            patch.object(descriptor_file._Catalog, "text_ranges", ranges_then_grow):
        with pytest.raises(OSError, match="changed during its read"):
            descriptor_blocks.blocked_bibliography([message], blocks)
    assert not blocks and not (tmp_path / "blocks").exists()
