"""Compare and identify the descriptors of a stored service with its texts in blocks
(``descriptor_blocks.stored_bibliography``, ``formal_parts.local_hash`` and ``equal``).
"""
import os
import shutil
import tracemalloc

import pytest
from bee_rpc import block_builder
from bee_rpc.utils import Enviroment, block_pointer

from tests.config_bootstrap import load_example_config
load_example_config()

from protos import celaut_pb2 as pb
from src.utils import descriptor_blocks, descriptor_file, formal_parts as fp

MB = 1024 * 1024


@pytest.fixture(autouse=True)
def block_dir(monkeypatch, tmp_path):
    directory = str(tmp_path / "blocks") + "/"
    os.makedirs(directory)
    monkeypatch.setattr(Enviroment, "block_dir", directory)
    monkeypatch.setattr(Enviroment, "cache_dir", str(tmp_path / "cache") + "/")
    os.makedirs(Enviroment.cache_dir)
    descriptor_blocks._text_ids.clear()
    descriptor_blocks._body_ids.clear()
    yield directory
    shutil.rmtree(directory, ignore_errors=True)


def _entry(*parts) -> pb.Descriptor:
    """A descriptor: bytes are a text, an int is a ref."""
    entry = pb.Descriptor()
    for part in parts:
        if isinstance(part, int):
            entry.parts.add().ref = part
        else:
            entry.parts.add().text = part
    return entry


def _bibliography(document: bytes):
    """The entry 1 names the entry 0, which has the big text."""
    return [_entry(document), _entry(b"before ", 0, b" after")]


def _stored(bibliography, pointers):
    """A service in the registry. ``pointers`` are the ``(entry, part)`` that are blocks."""
    service = pb.Service()
    service.bibliography.extend(bibliography)
    blocks = [bytes.fromhex(descriptor_blocks.ensure_block(os.urandom(5000)))]
    service.container.filesystem = block_pointer(block_id=blocks[0]).SerializeToString()
    for e, p in pointers:
        part = service.bibliography[e].parts[p]
        block = bytes.fromhex(descriptor_blocks.ensure_block(part.text))
        if block not in blocks:
            blocks.append(block)
        part.text = block_pointer(block_id=block).SerializeToString()
    _, directory = block_builder.build_multiblock(service, blocks)
    return descriptor_blocks.read_stored(directory)


def _view(document: bytes):
    return descriptor_blocks.stored_bibliography(_stored(_bibliography(document), [(0, 0)]))


TOP = _entry(1)


@pytest.mark.parametrize("algo", ["blake2b-256", "sha256"])
def test_the_local_hash_of_a_pointer_form_is_the_one_of_the_expanded_form(algo):
    document = os.urandom(3 * MB + 7)
    assert fp.local_hash(TOP, _view(document), algo) == fp.local_hash(TOP, _bibliography(document), algo)


def test_a_pointer_form_is_equal_to_the_expanded_form():
    document = os.urandom(3 * MB + 7)
    view, expanded = _view(document), _bibliography(document)
    assert descriptor_file.equal(TOP, view, TOP, expanded)
    assert descriptor_file.equal(TOP, expanded, TOP, view)
    assert descriptor_file.equal(TOP, view, TOP, _view(document))


@pytest.mark.parametrize("change", [
    lambda d: d[:-1] + bytes([d[-1] ^ 1]),  # The same length.
    lambda d: d + b"x",
])
def test_another_text_is_not_equal(change):
    document = os.urandom(2 * MB)
    view, other = _view(document), change(document)
    for bibliography in (_bibliography(other), _view(other)):
        assert not descriptor_file.equal(TOP, view, TOP, bibliography)
        assert not descriptor_file.equal(TOP, bibliography, TOP, view)


def test_the_text_of_an_author_with_the_bytes_of_a_pointer_stays_a_text():
    document = os.urandom(MB)
    # A pointer to a block that the node holds and that the service does not name.
    pointer = block_pointer(
        block_id=bytes.fromhex(descriptor_blocks.ensure_block(b"other" * 100))).SerializeToString()
    bibliography = [_entry(document), _entry(pointer)]
    view = descriptor_blocks.stored_bibliography(_stored(bibliography, [(0, 0)]))
    assert fp.local_hash(_entry(1), view) == fp.local_hash(_entry(1), bibliography)
    assert not fp.equal(_entry(0), view, _entry(1), view)


def test_the_count_and_the_lengths_are_compared_before_a_content():
    class Unread(fp.Content):
        size = 10

        def chunks(self):
            raise AssertionError("read")

    first = [(fp.TEXT, Unread()), (fp.REF, 0), (fp.TEXT, b"ab")]
    second = [(fp.TEXT, Unread()), (fp.REF, 0), (fp.TEXT, b"abc")]
    assert not fp.equal(first, [[(fp.TEXT, b"x")]], second, [[(fp.TEXT, b"x")]])


def test_text_chunks_gives_the_content_of_each_form():
    document = os.urandom(2 * MB + 1)
    view = _view(document)
    for part in (view[0][0], _bibliography(document)[0].parts[0], (fp.TEXT, document)):
        assert b"".join(fp.text_chunks(part)) == document
    with pytest.raises(fp.FormalPartsError):
        fp.text_chunks((fp.REF, 0))


def test_a_block_that_the_node_does_not_hold_cannot_be_identified(block_dir):
    view = _view(os.urandom(MB))
    os.remove(block_dir + view[0][0][1].key)
    with pytest.raises(descriptor_blocks.MissingBlock):
        fp.local_hash(TOP, view)


def test_a_bibliography_with_no_entry_is_none():
    assert descriptor_blocks.stored_bibliography(_stored([], [])) is None


def _peak(action) -> int:
    tracemalloc.start()
    try:
        action()
        return tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()


@pytest.mark.parametrize("action", [
    lambda a, b: fp.local_hash(TOP, a),
    lambda a, b: fp.equal(TOP, a, TOP, b),
    lambda a, b: fp.parts_id(a[0], {}),
], ids=["local_hash", "equal", "parts_id"])
def test_the_peak_of_memory_does_not_grow_with_the_size_of_a_text(action):
    peaks = []
    for size in (4 * MB, 32 * MB):
        document = os.urandom(size)
        a = _view(document)
        # Another block with the same length, so ``equal`` reads both contents.
        b = _view(document[:-1] + bytes([document[-1] ^ 1]))
        del document
        peaks.append(_peak(lambda: action(a, b)))
    assert peaks[1] < 8 * MB, peaks
    assert peaks[1] - peaks[0] < MB, peaks
