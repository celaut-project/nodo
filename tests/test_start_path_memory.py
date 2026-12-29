"""The messages of the start path name documents of tens of megabytes. The node builds,
stores and sends them with no document in memory (``descriptor_blocks.add_bibliography``),
and their bytes are the ones of ``descriptor_file.message_bibliography``.
"""
import hashlib
import shutil
import tracemalloc

import pytest

from tests.own_process import in_own_process

IMPORT_ERROR = None
try:
    from tests.config_bootstrap import load_example_config
    load_example_config()
    from bee_rpc.reader import read_multiblock_directory
    from bee_rpc.utils import Enviroment
    from protos import celaut_pb2 as celaut
    from src.utils import descriptor_blocks, descriptor_file, descriptor_store
    from src.utils.config import ConfigManager
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc

pytestmark = pytest.mark.skipif(
    IMPORT_ERROR is not None, reason=f"Missing runtime dependencies: {IMPORT_ERROR}")

MB = 1024 * 1024
# The documents of these have about 2 MB and about 96 MB.
SMALL = "protocols/address/tor-onion-v3.descriptor"
BIG = "architectures/linux-arm64.descriptor"


@pytest.fixture
def blocks(tmp_path, monkeypatch):
    (tmp_path / "blocks").mkdir()
    (tmp_path / "cache").mkdir()
    (tmp_path / "storage").mkdir()
    monkeypatch.setattr(Enviroment, "block_dir", str(tmp_path / "blocks") + "/")
    monkeypatch.setattr(Enviroment, "cache_dir", str(tmp_path / "cache") + "/")
    monkeypatch.setattr(descriptor_store, "store_dir", lambda: str(tmp_path / "storage"))
    descriptor_blocks._text_ids.clear()
    descriptor_blocks._body_ids.clear()


def _message(rel: str, extra: bytes = b""):
    """A ``ServiceInstance`` that names ``rel``, in catalog form, and its extras."""
    message = celaut.ServiceInstance(token="token")
    slot = message.instance.api.slot.add(port=1)
    slot.protocol.add().protocol.CopyFrom(descriptor_file.load_message(rel))
    extras = []
    if extra:
        extras.append(celaut.Descriptor())
        extras[0].parts.add().text = extra
        slot.protocol.add().protocol.parts.add().ref = len(descriptor_file.files())
    return message, extras


def _whole(rel: str, extra: bytes = b"") -> bytes:
    message, extras = _message(rel, extra)
    message.bibliography.extend(
        descriptor_file.message_bibliography([message], extras=extras))
    return message.SerializeToString()


def _digest(pieces) -> str:
    out = hashlib.sha256()
    for piece in pieces:
        out.update(piece)
    return out.hexdigest()


def _sent(message) -> str:
    """The digest of the bytes that the peer reads."""
    directory = descriptor_blocks.to_wire(message)
    try:
        return _digest(read_multiblock_directory(directory.dir, ignore_blocks=True))
    finally:
        shutil.rmtree(directory.dir, ignore_errors=True)


@pytest.mark.parametrize("rel,extra", [(SMALL, b""), (SMALL, b"x" * MB), (SMALL, b"small")])
def test_the_bytes_and_the_stored_form_do_not_change(blocks, rel, extra):
    whole = _whole(rel, extra)
    message = descriptor_blocks.add_bibliography(*_message(rel, extra))
    assert isinstance(message, descriptor_blocks.BlockedMessage)
    assert message.token == "token"
    assert message.inline().SerializeToString() == whole
    assert b"".join(message.pieces()) == whole
    held = descriptor_blocks.read_bibliography(message)
    full = message.inline()
    for ours, theirs in zip(descriptor_file.descriptor_places(message.message),
                            descriptor_file.descriptor_places(full), strict=True):
        assert descriptor_file.equal(ours, held, theirs, full.bibliography)
    assert _sent(message) == _digest([whole])
    assert _sent(message) == _digest([whole])  # From the memo.
    assert descriptor_store.compact_blocked(message) == descriptor_store.compact(
        whole, celaut.ServiceInstance)


def test_a_message_with_no_big_text_is_plain(blocks):
    message = descriptor_blocks.add_bibliography(celaut.ServiceInstance(token="t"))
    assert isinstance(message, celaut.ServiceInstance)


def test_a_text_with_the_bytes_of_a_pointer_goes_inline(blocks):
    first = descriptor_blocks.add_bibliography(*_message(SMALL))
    pointer = next(part.text for entry in first.message.bibliography for part in entry.parts
                   if 0 < len(part.text) < 256 and part.text.startswith(b"\n"))
    whole = _whole(SMALL, pointer)
    message = descriptor_blocks.add_bibliography(*_message(SMALL, pointer))
    [sent] = descriptor_blocks.wire([message])
    assert sent.SerializeToString() == whole


def test_a_block_that_cannot_be_stored_leaves_the_texts_inline(blocks, monkeypatch):
    whole = _whole(SMALL, b"x" * MB)

    def full(blocks):
        raise descriptor_store.DescriptorStoreFull("full")

    monkeypatch.setattr(descriptor_blocks, "_ensure_blocks", full)
    message = descriptor_blocks.add_bibliography(*_message(SMALL, b"x" * MB))
    assert message.SerializeToString() == whole


@in_own_process
def test_the_peak_does_not_grow_with_the_documents(blocks):
    ConfigManager()
    for rel in (SMALL, BIG):
        message, extras = _message(rel)
        descriptor_blocks._text_ids.clear()
        descriptor_blocks._body_ids.clear()
        tracemalloc.start()
        try:
            made = descriptor_blocks.add_bibliography(message, extras)
            descriptor_store.compact_blocked(made)
            _sent(made)
            _digest(made.pieces())
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        assert peak < 16 * MB, f"{rel}: peak {peak}"
