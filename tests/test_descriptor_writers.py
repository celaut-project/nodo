"""The readers of a stored announcement and the writers that do not load a document.

A document of the contract can be many megabytes. A reader or a writer that only compares,
hashes or names descriptors keeps each text in its file.
"""
import os
import sqlite3
import tracemalloc
from unittest import mock

import pytest

from tests.config_bootstrap import load_example_config

load_example_config()

from cryptography.hazmat.primitives.asymmetric import ed25519

from protos import celaut_pb2 as celaut
from src.commands import peers
from src.database.migrate import create_tables
from src.identity import node_identity
from src.identity import signed as signed_mod
from src.identity.transport_stack import declare_transport_stack
from src.manager import manager
from src.utils import descriptor_blocks, descriptor_file, descriptor_store, formal_parts
from src.utils.peer_gossip import announcement_of, bibliography_of
from tests.own_process import in_own_process
from tests.test_signed_blocks import block_dir  # noqa: F401  (a fixture)

MB = 1024 * 1024
AMD64 = "architectures/linux-amd64.descriptor"


def _descriptor(text: bytes) -> celaut.Descriptor:
    return celaut.Descriptor(parts=[celaut.Descriptor.Part(text=text)])


def _announcement(key, big: bytes) -> bytes:
    """A Signed Peer whose bibliography has the documents of an architecture, and a text of
    ``big`` that no file of the contract has."""
    peer = celaut.Peer(ts=7)
    peer.resources.add().architecture.CopyFrom(descriptor_file.load_message(AMD64))
    peer.conditions.add().descriptor.CopyFrom(_descriptor(big))
    return signed_mod.wrap_with(peer, key).SerializeToString()


@pytest.fixture
def stored(tmp_path, monkeypatch):
    """``stored(big)`` gives the message and the stored form of an announcement."""
    monkeypatch.setattr(descriptor_store, "store_dir", lambda: str(tmp_path))
    key = ed25519.Ed25519PrivateKey.generate()

    def make(big: bytes):
        data = _announcement(key, big)
        return data, descriptor_store.compact(data, celaut.Signed)

    return make


def _hashes(entries):
    memo = {}
    return [formal_parts.local_hash(entry, entries, memo=memo) for entry in entries]


def _loaded(data: bytes) -> list:
    """The bibliography of the message, with its documents."""
    return list(bibliography_of(celaut.Signed.FromString(data)))


def _peak(action) -> int:
    tracemalloc.start()
    try:
        action()
        return tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()


def test_the_bibliography_of_a_stored_announcement_is_the_one_of_the_message(stored):
    data, row = stored(b"x" * MB)
    peer, entries = announcement_of(row)
    assert peer.ts == 7
    loaded = _loaded(data)
    assert _hashes(entries) == _hashes(loaded)
    assert [descriptor_file.label(entry, entries) for entry in entries] == \
        [descriptor_file.label(entry, loaded) for entry in loaded]
    assert announcement_of(data)[0] == peer  # The message is read too.


def test_an_announcement_with_a_descriptor_that_is_not_here_is_not_read(stored, tmp_path):
    data, _ = stored(b"x")
    body = celaut.Signed.Body.FromString(celaut.Signed.FromString(data).body)
    body.bibliography.add().CopyFrom(_descriptor(b"a formal of no file"))
    row = descriptor_store.compact(
        celaut.Signed(body=body.SerializeToString()).SerializeToString(), celaut.Signed)
    assert os.listdir(tmp_path)
    for name in os.listdir(tmp_path):
        os.remove(tmp_path / name)
    assert announcement_of(row) == (None, [])
    assert announcement_of(None) == (None, [])
    assert announcement_of(b"\xff\xff not a peer") == (None, [])


def test_a_big_entry_of_the_bibliography_stays_in_its_file(stored):
    data, _ = stored(b"x")
    body = celaut.Signed.Body.FromString(celaut.Signed.FromString(data).body)
    body.bibliography.add().CopyFrom(_descriptor(b"y" * MB))
    message = celaut.Signed(body=body.SerializeToString()).SerializeToString()
    _, entries = announcement_of(descriptor_store.compact(message, celaut.Signed))
    text = formal_parts.unpack(entries[-1][0])[1]
    assert isinstance(text, formal_parts.Content) and bytes(text) == b"y" * MB
    assert _hashes(entries) == _hashes(_loaded(message))


@in_own_process
def test_the_read_of_a_stored_announcement_does_not_load_a_document(stored):
    # The documents of the architecture are many megabytes.
    _, row = stored(b"x")

    def read():
        peer, entries = announcement_of(row)
        descriptor_file.label(peer.resources[0].architecture, entries)

    read()  # The caches of the process are not in the peak.
    assert _peak(read) < 4 * MB


@in_own_process
def test_the_label_of_a_big_text_makes_one_copy():
    big = _descriptor(b"x" * (32 * MB))
    descriptor_file.label(big)
    assert _peak(lambda: descriptor_file.label(big)) < 48 * MB


def test_the_files_of_a_bibliography_are_the_entries_of_the_writer():
    peer = celaut.Peer()
    peer.resources.add().architecture.CopyFrom(descriptor_file.load_message(AMD64))
    copy = celaut.Peer()
    copy.CopyFrom(peer)
    entries = descriptor_file.message_bibliography([copy])
    view = descriptor_file.catalog_view().streamed()
    files = descriptor_file.bibliography_files([peer])
    assert [descriptor_file.local_hash(view[i]) for i in files] == \
        [formal_parts.local_hash(entry, entries) for entry in entries]


def test_the_binding_of_a_client_has_the_bytes_of_the_signed_message(monkeypatch, block_dir):
    key = ed25519.Ed25519PrivateKey.generate()
    public = signed_mod.public_bytes(key).hex()
    for name, value in (("get_identity_mnemonic", "words"),
                        ("get_node_public_key_hex", public),
                        ("_cached_keypair", (public, key))):
        monkeypatch.setattr(node_identity, name, lambda *a, value=value: value)
    binding = manager._peer_identity_binding(client_seed="seed")
    assert isinstance(binding, descriptor_blocks.SignedBlocks)
    assert binding.message() == signed_mod.wrap(celaut.Client(client_seed="seed"))


def test_the_binding_is_none_when_its_files_cannot_be_written(monkeypatch):
    def full(*args, **kwargs):
        raise OSError("no space left on device")

    monkeypatch.setattr(node_identity, "get_node_public_key_hex", lambda: "ab" * 32)
    monkeypatch.setattr(signed_mod, "wrap_blocks", full)
    assert manager._peer_identity_binding(client_seed="seed") is None
    assert manager.associate_client_id_on_channel(object(), "id") is False


def test_peers_keeps_the_peer_of_a_row_with_an_absent_descriptor(stored, tmp_path, monkeypatch):
    monkeypatch.setattr(peers, "sq", mock.MagicMock())
    monkeypatch.setattr(peers, "_balance_in_local_mu", lambda *args: None)
    data, _ = stored(b"x")
    body = celaut.Signed.Body.FromString(celaut.Signed.FromString(data).body)
    body.bibliography.add().CopyFrom(_descriptor(b"a formal of no file"))
    peer = celaut.Peer.FromString(body.content)
    declare_transport_stack(peer.uri.add(ip="10.0.0.1", port=1))
    body.content = peer.SerializeToString()
    row = descriptor_store.compact(
        celaut.Signed(body=body.SerializeToString()).SerializeToString(), celaut.Signed)
    for name in os.listdir(tmp_path):
        os.remove(tmp_path / name)
    connection = sqlite3.connect(":memory:")
    create_tables(connection.cursor())
    connection.execute("INSERT INTO peer (id, advertisement) VALUES ('a', ?)", (row,))
    record, = peers._peer_records(connection)
    assert record["advertisement_error"] == "a descriptor of it cannot be read on this node"
    assert record["protocol_stack"]
