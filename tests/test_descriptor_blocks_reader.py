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
    registry.mkdir(exist_ok=True)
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


@pytest.fixture
def catalogue(monkeypatch, tmp_path):
    """A small catalogue with two documents, a lexicon, a term and a class. Each document ends
    with the id of its stone. ``texts`` has the texts that are blocks: the kind of the
    descriptor does not matter."""
    from src.utils import descriptor_file

    root = tmp_path / "descriptors"
    big = descriptor_blocks.MIN_BLOCK_TEXT // 10
    stone = b"a stone " * 100
    stone_id = descriptor_file.formal_id(stone).encode()
    texts = [b"the first document " * big, b"the second document " * big, b"word=a word " * big,
             b"term=a term " * big]
    for rel, formal in (
            ("classes/stone", stone),
            ("documents/first", texts[0] + stone_id),
            ("documents/second", texts[1] + stone_id),
            ("documents/short", b"a short document" + stone_id),
            ("lexicons/words", texts[2] + stone_id),
            ("terms/term", texts[3] + stone_id)):
        path = root / (rel + descriptor_file.SUFFIX)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"tags: test\n\nProse.\n" + descriptor_file.MARKER + formal + b"\n")
    monkeypatch.setattr(descriptor_file, "ROOT", str(root))
    return root, texts


def _id(text):
    return Enviroment.hash_factory(text).hexdigest()


def test_prune_keeps_the_blocks_of_the_catalogue(block_dir, catalogue, monkeypatch, tmp_path):
    from src.commands import storage

    _, texts = catalogue
    assert descriptor_blocks.restore_contract_blocks() == len(texts)
    kept = {_id(text) for text in texts}
    assert set(os.listdir(block_dir)) == kept == descriptor_blocks.contract_block_ids()
    descriptor_blocks.ensure_block(b"nothing points here " * 50)
    _prune(storage, monkeypatch, block_dir, tmp_path)
    assert set(os.listdir(block_dir)) == kept


def test_prune_writes_no_block_of_the_catalogue(block_dir, catalogue, monkeypatch, tmp_path):
    from src.commands import storage

    _, texts = catalogue
    held = descriptor_blocks.ensure_block(texts[0])
    _prune(storage, monkeypatch, block_dir, tmp_path)
    assert os.listdir(block_dir) == [held]


@pytest.mark.parametrize("bad", ["documents/first", "classes/stone"])
def test_prune_keeps_the_other_blocks_if_a_file_cannot_be_read(
        block_dir, catalogue, monkeypatch, tmp_path, bad):
    from src.commands import storage

    root, texts = catalogue
    descriptor_blocks.restore_contract_blocks()
    (root / (bad + ".descriptor")).write_bytes(b"not a descriptor file")
    _prune(storage, monkeypatch, block_dir, tmp_path)
    expected = texts[1:] if bad == "documents/first" else texts
    assert set(os.listdir(block_dir)) == {_id(text) for text in expected}


def test_prune_keeps_the_blocks_of_a_service(block_dir, catalogue, monkeypatch, tmp_path):
    from src.commands import storage

    registry = tmp_path / "registry"
    registry.mkdir()
    needed = _stored_service(str(registry), document())
    stray = descriptor_blocks.ensure_block(b"nothing points here " * 50)
    _prune(storage, monkeypatch, block_dir, tmp_path)
    left = os.listdir(block_dir)
    assert set(needed) <= set(left) and stray not in left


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
