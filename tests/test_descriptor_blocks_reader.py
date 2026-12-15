"""The reader side of the descriptor blocks (``src/utils/descriptor_blocks.py``).

A node that stores a Signed Peer keeps a block pointer in place of each document. Each path that
reads, verifies, compares or sends the stored form gets the expanded bytes first. The node
keeps the blocks that a stored artifact points to.
"""
import os
import shutil
import sqlite3
import tempfile

import pytest
from bee_rpc.utils import Enviroment, block_pointer
from cryptography.hazmat.primitives.asymmetric import ed25519

from tests.config_bootstrap import load_example_config
load_example_config()

from protos import celaut_pb2 as pb
from src.identity import signed as signed_mod
from src.utils import descriptor_blocks, partial_service, peer_gossip
from tests.test_descriptor_blocks import document
from tests.test_gossip import signed_peer


@pytest.fixture(autouse=True)
def block_dir(monkeypatch):
    directory = tempfile.mkdtemp(prefix="descriptor-reader-") + "/"
    monkeypatch.setattr(Enviroment, "block_dir", directory)
    monkeypatch.setattr(Enviroment, "block_depth", 3)
    descriptor_blocks._text_ids.clear()
    descriptor_blocks._body_ids.clear()
    yield directory
    shutil.rmtree(directory, ignore_errors=True)


def test_the_stored_form_is_small_and_expands_to_the_signed_bytes(block_dir):
    signed = signed_peer()
    stored = descriptor_blocks.compact_signed(signed)
    assert len(stored) < len(signed.SerializeToString()) // 100
    # The stored form is not the signed message: its signature does not verify.
    assert not signed_mod.verify(pb.Signed.FromString(stored))
    expanded = descriptor_blocks.expand_signed(stored)
    assert expanded == signed
    assert signed_mod.verify(expanded)
    assert signed_mod.open_signed(expanded, pb.Peer) is not None
    # The caller's message did not change.
    assert signed_mod.verify(signed)


def test_a_block_that_the_stored_form_needs_but_the_node_lost_is_an_error(block_dir):
    signed = signed_peer()
    stored = descriptor_blocks.compact_signed(signed)
    shutil.rmtree(block_dir)
    os.makedirs(block_dir)
    with pytest.raises(descriptor_blocks.MissingBlock):
        descriptor_blocks.expand_signed(stored)
    # The reader of the bibliography of a stored advertisement reads no half form.
    assert peer_gossip.bibliography_of_advertisement(stored) == []


def test_a_signed_with_no_document_is_stored_as_it_is(block_dir):
    signed = signed_mod.wrap_with(pb.Peer(ts=1), ed25519.Ed25519PrivateKey.generate())
    stored = descriptor_blocks.compact_signed(signed)
    assert descriptor_blocks.expand_signed(stored) == signed


def test_a_short_text_that_looks_like_a_pointer_is_not_stored_with_pointers(block_dir):
    """A reader could not tell this text from a pointer that it must expand."""
    signed = signed_peer()
    body = pb.Signed.Body.FromString(signed.body)
    known = descriptor_blocks.ensure_block(b"other content " * 100)
    body.bibliography.add().formal.add(
        text=block_pointer(block_id=bytes.fromhex(known)).SerializeToString())
    odd = pb.Signed(body=body.SerializeToString(), signature=signed.signature)
    assert descriptor_blocks.compact_signed(odd) == odd.SerializeToString()


def test_a_stored_advertisement_gives_its_bibliography_and_its_relay_form(block_dir):
    signed = signed_peer()
    stored = descriptor_blocks.compact_signed(signed)
    assert peer_gossip.bibliography_of_advertisement(stored) == peer_gossip.bibliography_of(signed)
    assert peer_gossip.peer_of_advertisement(stored) is not None

    class Rows:
        def get_peers_id(self):
            return [peer_gossip.signer_of(signed)]

        def get_peer_advertisement(self, peer_id):
            return stored

    relayed = list(peer_gossip.iter_gossip_peers(Rows(), limit=5))
    assert relayed == [signed]
    assert signed_mod.verify(relayed[0])


def test_the_blocks_of_a_stored_advertisement_are_named(block_dir):
    signed = signed_peer()
    stored = descriptor_blocks.compact_signed(signed)
    named = descriptor_blocks.stored_signed_blocks(stored)
    assert named and all(os.path.exists(block_dir + name) for name in named)
    assert descriptor_blocks.stored_signed_blocks(signed.SerializeToString()) == []
    assert descriptor_blocks.stored_signed_blocks(b"\xff") == []


def _prune(storage, monkeypatch, block_dir, tmp_path, connection):
    import src.database.sql_connection as sql
    monkeypatch.setattr(sql, "SQLConnection", connection)
    registry = tmp_path / "registry"
    registry.mkdir()
    for module in (storage, partial_service):
        monkeypatch.setattr(module, "BLOCKDIR", block_dir)
        monkeypatch.setattr(module, "REGISTRY", str(registry))
    storage.prune_blocks()


def test_prune_keeps_the_blocks_of_a_stored_advertisement(block_dir, monkeypatch, tmp_path):
    from src.commands import storage

    stored = descriptor_blocks.compact_signed(signed_peer())
    named = set(descriptor_blocks.stored_signed_blocks(stored))
    stray = descriptor_blocks.ensure_block(b"nothing points here " * 50)

    class Connection:
        def get_peers_id(self):
            return ["a"]

        def get_peer_advertisement(self, peer_id):
            return stored

    _prune(storage, monkeypatch, block_dir, tmp_path, Connection)
    left = set(os.listdir(block_dir))
    assert named <= left
    assert stray not in left


def test_prune_removes_nothing_if_the_advertisements_cannot_be_read(block_dir, monkeypatch, tmp_path):
    from src.commands import storage

    stray = descriptor_blocks.ensure_block(b"nothing points here " * 50)

    def broken():
        raise sqlite3.OperationalError("locked")

    _prune(storage, monkeypatch, block_dir, tmp_path, broken)
    assert stray in os.listdir(block_dir)


def _stored_service(registry, bibliography):
    """A service in the registry as a node stores a service that a peer sent with the documents
    as blocks: the pointer form in ``wbp.bin``, and the document blocks in ``_.json``."""
    from bee_rpc import block_builder

    service = pb.Service()
    service.bibliography.extend(bibliography)
    document_block = descriptor_blocks.ensure_block(service.bibliography[1].formal[0].text)
    service.bibliography[1].formal[0].text = block_pointer(
        block_id=bytes.fromhex(document_block)).SerializeToString()
    filesystem = descriptor_blocks.ensure_block(os.urandom(5000))
    service.container.filesystem = block_pointer(block_id=bytes.fromhex(filesystem)).SerializeToString()
    _, built = block_builder.build_multiblock(
        pf_object_with_block_pointers=service,
        blocks=[bytes.fromhex(filesystem), bytes.fromhex(document_block)])
    shutil.move(built, os.path.join(registry, "svc"))
    return document_block, filesystem


def test_the_documents_of_a_service_are_not_its_filesystem(block_dir, tmp_path):
    registry = str(tmp_path)
    document_block, filesystem = _stored_service(registry, document())
    assert descriptor_blocks.service_blocks(os.path.join(registry, "svc")) == [document_block]
    assert partial_service.filesystem_blocks("svc", registry, block_dir) == [filesystem]
    # A partial service needs no filesystem block, and needs its documents.
    partial_service.mark_partial("svc", registry)
    assert partial_service.blocks_in_use(registry=registry, blockdir=block_dir) == {document_block}


def test_the_canonical_check_reads_the_expanded_bibliography(block_dir):
    from src.utils import service_canonical

    service = pb.Service()
    service.bibliography.extend(document())
    block = descriptor_blocks.ensure_block(service.bibliography[1].formal[0].text)
    service.bibliography[1].formal[0].text = block_pointer(
        block_id=bytes.fromhex(block)).SerializeToString()
    service_canonical.enforce_bibliography(service.SerializeToString())
    shutil.rmtree(block_dir)
    os.makedirs(block_dir)
    with pytest.raises(service_canonical.ServiceNotCanonical):
        service_canonical.enforce_bibliography(service.SerializeToString())
