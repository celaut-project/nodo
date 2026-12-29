"""The announcement of this node is signed, kept and sent with no text of a descriptor in
memory (``descriptor_blocks.SignedBlocks``).

The bytes must be the ones of the ``Signed`` that ``signed.wrap`` makes, and the stream the
one of its transport form.
"""
import hashlib
import mmap
import os
import resource
import shutil
import tempfile

import pytest
from bee_rpc.client import serialize_to_buffer
from bee_rpc.utils import Enviroment

from tests.config_bootstrap import load_example_config
load_example_config()

from protos import celaut_pb2 as pb
from src.identity import node_identity, schemes, signed as signed_mod
from src.identity.transport_stack import declare_transport_stack
from src.utils import descriptor_block_index, descriptor_blocks, ledger_descriptors
from tests.own_process import in_own_process

MB = 1024 * 1024


@pytest.fixture(autouse=True)
def block_dir(monkeypatch):
    directory = tempfile.mkdtemp(prefix="signed-blocks-") + "/"
    cache = tempfile.mkdtemp(prefix="signed-blocks-cache-") + "/"
    monkeypatch.setattr(Enviroment, "block_dir", directory)
    monkeypatch.setattr(Enviroment, "cache_dir", cache)
    monkeypatch.setattr(Enviroment, "block_depth", 3)
    monkeypatch.setattr(Enviroment, "resolve_block", None)
    descriptor_blocks._text_ids.clear()
    descriptor_blocks._body_ids.clear()
    descriptor_block_index.use()
    descriptor_block_index.build()
    yield directory
    shutil.rmtree(directory, ignore_errors=True)
    shutil.rmtree(cache, ignore_errors=True)


def announcement():
    peer = pb.Peer(ts=100)
    declare_transport_stack(peer.uri.add(ip="8.8.8.8", port=40001))
    contract = peer.payment_contracts.add(mu_per_unit=pb.Amount(n="1")).contract
    contract.ledger.CopyFrom(ledger_descriptors.ergo_payment_ledger())
    contract.protocol.CopyFrom(ledger_descriptors.ergo_payment_protocol())
    return peer


def stream(item):
    """The frames that a sender writes for ``item``."""
    return [buffer.SerializeToString()
            for buffer in serialize_to_buffer(descriptor_blocks.wire(item))]


def test_the_signed_bytes_and_the_stream_are_the_ones_of_wrap(block_dir):
    peer = announcement()
    old = signed_mod.wrap(peer)
    new = signed_mod.wrap_blocks(peer)

    assert new.signature == old.signature  # Ed25519 has one signature for a message.
    assert new.body_id == hashlib.sha3_256(old.body).digest()
    assert new.message().SerializeToString() == old.SerializeToString()
    assert (signed_mod.open_signed(new.message(), pb.Peer).content
            == signed_mod.open_signed(old, pb.Peer).content)
    sent = stream(new)
    descriptor_blocks._body_ids.clear()
    assert sent == stream(old)
    # No file of the sends stays, and no copy of a document of the contract was made.
    assert os.listdir(Enviroment.cache_dir) == []
    assert not set(os.listdir(block_dir)) & set(descriptor_block_index._rows)


def test_a_removed_block_of_a_body_is_made_again(block_dir):
    new = signed_mod.wrap_blocks(announcement())
    before = stream(new)
    shutil.rmtree(block_dir + new.body_id.hex())
    assert stream(new) == before


def test_with_no_room_for_the_block_the_message_goes_inline(monkeypatch, block_dir):
    from src.utils import descriptor_limit, descriptor_store

    peer = announcement()
    old = signed_mod.wrap(peer)

    def full(missing, write):
        if missing():
            raise descriptor_store.DescriptorStoreFull("full")

    monkeypatch.setattr(descriptor_limit, "admit", full)
    new = signed_mod.wrap_blocks(peer)
    assert new.signature == old.signature
    sent = [buffer.SerializeToString() for buffer in serialize_to_buffer(
        descriptor_blocks.wire(new), indices={1: pb.Signed})]
    assert sent == [buffer.SerializeToString() for buffer in serialize_to_buffer(
        old, indices={1: pb.Signed})]
    for item in descriptor_blocks.wire(new):
        with open(item.dir, "rb") as f:
            assert f.read() == old.SerializeToString()
    assert os.listdir(Enviroment.cache_dir) == []  # The file of the send does not stay.


@pytest.mark.skipif(schemes.ML_DSA_87 not in schemes.SCHEMES, reason="no ML-DSA")
def test_ml_dsa_signs_a_map_of_a_file():
    scheme = schemes.get(schemes.ML_DSA_87)
    key = scheme.private_from_seed(b"\x01" * 32)
    new = descriptor_blocks.sign_blocks(
        announcement(), scheme.public_bytes(key), None, lambda body: scheme.sign(key, body))
    # ML-DSA signatures are not deterministic, so the signature itself is checked.
    assert signed_mod.verify(new.message())


def test_offer_and_invite_say_why_they_cannot_sign(monkeypatch, capsys):
    from src.commands import invite, offer
    from src.gateway import utils as gateway

    def refused(peer):
        raise PermissionError("the cache directory is read-only")

    gateway._signed_peers.clear()
    monkeypatch.setattr(signed_mod, "wrap_blocks", refused)
    monkeypatch.setattr(gateway, "_uris_for_all_interfaces",
                        lambda: [pb.Uri(ip="8.8.8.8", port=40001)])

    # This test has no database.
    monkeypatch.setattr(gateway, "_local_payment_contracts", lambda: [])

    assert invite.invite_command(["--raw", "-"]) is False
    assert "cannot sign its announcement: PermissionError" in capsys.readouterr().out

    document = offer.build()
    assert document["announcement"]["signed"] is False
    assert ("signature: PermissionError: the cache directory is read-only"
            in document["announcement"]["errors"])
    offer._print(document)
    out = capsys.readouterr().out
    assert "not signed: the signature failed" in out and "no identity key" not in out


def _status(name):
    with open("/proc/self/status") as f:
        return next(int(line.split()[1]) * 1024 for line in f if line.startswith(name + ":"))


def _add_document(monkeypatch, size, path):
    """One more document of ``size`` bytes in the bibliography, in a file, as the ones of
    the contract."""
    piece = b"x" * MB
    digest = Enviroment.hash_factory()
    with open(path, "wb") as f:
        for _ in range(size // MB):
            f.write(piece)
            digest.update(piece)
    block_id = digest.hexdigest()
    shutil.copy(path, Enviroment.block_dir + block_id)
    real = descriptor_blocks._blocked

    def blocked(messages, blocks, extras=()):
        entries, pointers = real(messages, blocks, extras)
        entry = pb.Descriptor()
        entry.parts.add().text = descriptor_blocks.block_pointer(
            block_id=bytes.fromhex(block_id)).SerializeToString()
        blocks.append(bytes.fromhex(block_id))
        return entries + [entry], pointers + 1

    monkeypatch.setattr(descriptor_blocks, "_blocked", blocked)


@in_own_process
def test_the_peak_memory_does_not_grow_with_the_text(monkeypatch, tmp_path):
    """Sign and send with a text of 256 MB, and with a limit of 48 MB of new private memory.

    The signature step needs the whole body in one buffer. That buffer is a map of a file:
    its pages are in the RSS, but they are not private memory. A send grows no RSS.
    """
    size = 256 * MB
    _add_document(monkeypatch, size, str(tmp_path / "document"))
    peer = announcement()
    signed_mod.wrap_blocks(peer)  # The caches of the files of the contract are full now.

    soft, hard = resource.getrlimit(resource.RLIMIT_DATA)
    heap = 48 * MB  # The limit does not count the map of a file.
    resource.setrlimit(resource.RLIMIT_DATA, (_status("VmData") + heap, hard))
    try:
        new = signed_mod.wrap_blocks(peer)
        with open("/proc/self/clear_refs", "w") as f:
            f.write("5")  # The peak RSS starts again at the present RSS.
        before = _status("VmRSS")
        length = sum(len(buffer.chunk)
                     for buffer in serialize_to_buffer(descriptor_blocks.wire(new)))
        growth = _status("VmHWM") - before
        # The control: the limit stops a form that has the text in memory.
        with pytest.raises(MemoryError):
            new.message()
    finally:
        resource.setrlimit(resource.RLIMIT_DATA, (soft, hard))
    assert length > size
    assert growth < 32 * MB


@in_own_process
def test_the_peak_memory_of_a_send_inline_does_not_grow_with_the_text(monkeypatch, tmp_path):
    """A send with no transport form of a text of 256 MB, with a limit of 48 MB."""
    size = 256 * MB
    _add_document(monkeypatch, size, str(tmp_path / "document"))
    new = signed_mod.wrap_blocks(announcement())

    def refused(*args, **kwargs):
        raise OSError("no room")

    monkeypatch.setattr(descriptor_blocks.SignedBlocks, "directory", refused)
    soft, hard = resource.getrlimit(resource.RLIMIT_DATA)
    resource.setrlimit(resource.RLIMIT_DATA, (_status("VmData") + 48 * MB, hard))
    try:
        length = sum(len(buffer.chunk)
                     for buffer in serialize_to_buffer(descriptor_blocks.wire(new),
                                                       indices={1: pb.Signed}))
    finally:
        resource.setrlimit(resource.RLIMIT_DATA, (soft, hard))
    assert length > size
