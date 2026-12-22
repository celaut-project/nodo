"""The reader side of the descriptor blocks (``src/utils/descriptor_blocks.py``).

A node that stores a service keeps a block pointer in place of each document. Each path that
reads or compares the stored form gets the expanded bytes first. The node keeps the blocks
that a stored service points to.
"""
import os
import shutil
import tempfile

import pytest
from bee_rpc.utils import Enviroment, block_pointer

from tests.config_bootstrap import load_example_config
load_example_config()

from protos import celaut_pb2 as pb
from src.utils import descriptor_blocks, partial_service
from tests.test_descriptor_blocks import document


@pytest.fixture(autouse=True)
def block_dir(monkeypatch):
    directory = tempfile.mkdtemp(prefix="descriptor-reader-") + "/"
    monkeypatch.setattr(Enviroment, "block_dir", directory)
    monkeypatch.setattr(Enviroment, "block_depth", 3)
    descriptor_blocks._text_ids.clear()
    descriptor_blocks._body_ids.clear()
    yield directory
    shutil.rmtree(directory, ignore_errors=True)


def _prune(storage, monkeypatch, block_dir, tmp_path):
    registry = tmp_path / "registry"
    registry.mkdir()
    for module in (storage, partial_service):
        monkeypatch.setattr(module, "BLOCKDIR", block_dir)
        monkeypatch.setattr(module, "REGISTRY", str(registry))
    monkeypatch.setattr(storage, "prune_descriptors", lambda: None)
    storage.prune_blocks()


def test_prune_deletes_a_block_that_no_service_names(block_dir, monkeypatch, tmp_path):
    from src.commands import storage

    stray = descriptor_blocks.ensure_block(b"nothing points here " * 50)
    _prune(storage, monkeypatch, block_dir, tmp_path)
    assert stray not in os.listdir(block_dir)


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
