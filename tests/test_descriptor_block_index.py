"""The index of the texts of the catalogue (``src/utils/descriptor_block_index.py``).

bee-rpc reads a text of ``contract/descriptors/`` from its file, so the block directory has no
copy. A stored service that points to such a text must stay readable, or the node says that it
is not.
"""
import io
import os
import shutil
import tarfile
import threading
import tracemalloc
from pathlib import Path
from unittest.mock import Mock, patch

import pytest
from bee_rpc import block_builder
from bee_rpc.reader import block_exists, read_block
from bee_rpc.utils import Enviroment, block_pointer

from tests import test_omit_filesystem as node
from tests.test_descriptor_blocks_reader import (  # noqa: F401 (fixtures)
    _id, block_dir, catalogue, fresh_index,
)

from protos import celaut_pb2 as celaut
from src.utils import (
    block_tree, descriptor_block_index as index, descriptor_blocks, descriptor_file, partial_service,
)


@pytest.fixture
def hashed(monkeypatch):
    """The path of each range that is hashed."""
    paths = []
    original = descriptor_file.hash_range

    def hash_range(path, *args):
        paths.append(path)
        return original(path, *args)
    monkeypatch.setattr(descriptor_file, "hash_range", hash_range)
    monkeypatch.setattr(descriptor_file, "_DIGESTS", {})
    return paths


def _file(root, rel):
    return root / (rel + descriptor_file.SUFFIX)


def test_each_range_has_the_hash_of_its_block(block_dir, monkeypatch):
    fresh_index(monkeypatch)
    index.use()
    assert index.build() == len(index._rows) > 100
    for block_id, row in index._rows.items():
        assert row.length >= index.MIN_INDEXED_TEXT
        with open(row.path, "rb") as f:
            f.seek(row.offset)
            assert Enviroment.hash_factory(f.read(row.length)).hexdigest() == block_id


@pytest.mark.parametrize("rel", ["documents/lost", "terms/lost"])
def test_an_id_that_no_file_has_does_not_split_a_text(block_dir, catalogue, rel):
    root, _ = catalogue
    lost = f"{descriptor_file.hash_type()}:{'ab' * 32}".encode()
    formal = b"x" * 600 + b" " + lost + (b"" if rel.startswith("documents") else b" " + b"y" * 600)
    _file(root, rel).write_bytes(b"tags: test\n" + descriptor_file.MARKER + formal + b"\n")
    index.use()
    index.build()
    assert b"".join(read_block(_id(formal))) == formal
    [entry] = [e for e in descriptor_file.CatalogView(str(root)) if e.parts[0].text == formal]
    assert len(entry.parts) == 1


def test_a_second_build_hashes_only_the_files_that_changed(block_dir, catalogue, hashed, monkeypatch):
    root, texts = catalogue
    index.build()
    before = dict(index._rows)
    assert hashed

    fresh_index(monkeypatch)
    descriptor_file._DIGESTS.clear()
    hashed.clear()
    index.build()
    assert hashed == [] and index._rows == before

    # The digests of the ids of the files are of ``descriptor_file``, one time in a process.
    for i, rel in enumerate(descriptor_file.files(str(root))):
        descriptor_file._digests(str(root), rel)
    changed = _file(root, "lexicons/words")
    changed.write_bytes(changed.read_bytes().replace(b"word=", b"WORD="))
    descriptor_file._digests(str(root), "lexicons/words.descriptor")
    hashed.clear()
    fresh_index(monkeypatch)
    index.build()
    assert set(hashed) == {str(changed)}
    assert index.location(_id(texts[2])) is None
    assert index.location(_id(texts[2].replace(b"word=", b"WORD="))) is not None


@pytest.mark.parametrize("rebuild", [False, True])
@pytest.mark.parametrize("how", ["changed", "same size and time", "moved", "removed"])
def test_a_file_that_changes_never_gives_other_bytes(
        block_dir, catalogue, monkeypatch, how, rebuild):
    root, texts = catalogue
    index.use()
    index.build()
    path, block_id = _file(root, "documents/first"), _id(texts[0])
    st, data = path.stat(), path.read_bytes()
    if how == "removed":
        path.unlink()
    elif how == "moved":
        path.rename(_file(root, "documents/moved"))
    elif how == "changed":
        path.write_bytes(data.replace(b"Prose.", b"More prose."))
    else:
        path.write_bytes(data.replace(b"first", b"other"))
        os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))
    if rebuild:
        fresh_index(monkeypatch)
        index.build()
    if rebuild and how in ("changed", "moved"):
        assert b"".join(read_block(block_id)) == texts[0]
        return
    assert block_exists(block_id) == (how == "same size and time")
    got = []
    with pytest.raises(Exception):
        for piece in read_block(block_id):
            got.append(piece)
    assert got == []
    # The node writes a block that it cannot read from the file.
    if how != "same size and time":
        assert descriptor_blocks.ensure_block(texts[0]) == block_id
        assert b"".join(read_block(block_id)) == texts[0]


def test_a_request_before_the_end_of_the_build_gets_its_block(block_dir, catalogue, monkeypatch):
    root, texts = catalogue
    index.build()
    # The table has the rows of the last start. They do not come from the database: other
    # tests share it, and an empty table makes each block wait for the build.
    rows = list(index._rows.values())
    monkeypatch.setattr(index, "_load", lambda: rows)
    changed = _file(root, "documents/second")
    changed.write_bytes(changed.read_bytes().replace(b"second", b"SECOND"))
    fresh_index(monkeypatch)
    index.use()
    started, go_on, original = threading.Event(), threading.Event(), index._texts

    def slow(*args):
        started.set()
        assert go_on.wait(20)
        return original(*args)
    monkeypatch.setattr(index, "_texts", slow)
    build = threading.Thread(target=index.build)
    build.start()
    assert started.wait(20)
    # A file that did not change is there at once. The other one comes with the build.
    assert b"".join(read_block(_id(texts[0]))) == texts[0]
    new, got = texts[1].replace(b"second", b"SECOND"), []
    reader = threading.Thread(target=lambda: got.append(b"".join(read_block(_id(new)))))
    reader.start()
    reader.join(0.2)
    assert reader.is_alive()
    go_on.set()
    reader.join(20)
    build.join(20)
    assert got == [new]


def test_a_text_in_two_files_is_a_document_if_one_of_them_is(block_dir, catalogue, monkeypatch):
    root, _ = catalogue
    text = b"the same text " * 50
    for rel in ("documents/same", "lexicons/same"):
        _file(root, rel).write_bytes(b"tags: test\n" + descriptor_file.MARKER + text + b"\n")
    index.build()
    rows = [row for row in index._load() if row.block_id == _id(text)]
    assert len(rows) == 2
    for order in (rows, rows[::-1]):
        monkeypatch.setattr(index, "_rows", index._index(order))
        assert index.is_published_document(_id(text))


def test_the_documents_that_the_project_writes_are_not_published(block_dir, monkeypatch):
    """The scripts of the contract write these files again, so a service needs its own copy."""
    from contract.scripts import schemas
    written = {f for f in schemas.files() if f.startswith("documents/")} | {schemas.STONE_DOCUMENT}
    root = Path(descriptor_file.ROOT)
    documents = {f"documents/{p.name}" for p in (root / "documents").glob("*" + descriptor_file.SUFFIX)}
    assert {rel for rel in documents if not index._is_published(str(root / rel))} == written
    fresh_index(monkeypatch)
    index.build()
    [stone] = [b for b, row in index._rows.items() if row.path.endswith(schemas.STONE_DOCUMENT)]
    assert not index.is_published_document(stone)


@pytest.mark.parametrize("first", ["build", "location"])
def test_a_request_does_not_wait_for_a_busy_database(block_dir, catalogue, monkeypatch, first):
    _, texts = catalogue
    index.use()
    busy, go_on = threading.Event(), threading.Event()

    def store(rows):
        if rows is not None:
            busy.set()
            assert go_on.wait(20)
    monkeypatch.setattr(index, "_store", store)
    maker = threading.Thread(
        target=index.build if first == "build" else lambda: index.location("ab" * 32))
    maker.start()
    assert busy.wait(20)
    got = []
    reader = threading.Thread(target=lambda: got.extend(
        [index.location(_id(texts[0])), index.location("cd" * 32)]))
    reader.start()
    reader.join(5)
    waited = reader.is_alive()
    go_on.set()
    maker.join(20)
    reader.join(20)
    assert not waited and got[0] is not None and got[1] is None


def test_a_request_that_waits_for_the_index_does_not_wait_for_the_table(
        block_dir, catalogue, monkeypatch):
    _, texts = catalogue
    index.use()
    started, make, busy, go_on = (threading.Event() for _ in range(4))
    original = index._texts

    def slow(*args):
        started.set()
        assert make.wait(20)
        return original(*args)

    def store(rows):
        if rows is not None:
            busy.set()
            assert go_on.wait(20)
    monkeypatch.setattr(index, "_texts", slow)
    monkeypatch.setattr(index, "_store", store)
    build = threading.Thread(target=index.build)
    build.start()
    assert started.wait(20)
    got = []
    reader = threading.Thread(target=lambda: got.append(index.location(_id(texts[0]))))
    reader.start()
    reader.join(0.2)
    assert reader.is_alive()  # It waits for the lock of the build.
    make.set()
    assert busy.wait(20)
    reader.join(5)
    waited = reader.is_alive()
    go_on.set()
    build.join(20)
    reader.join(20)
    assert not waited and got[0] is not None


def test_a_file_that_cannot_be_read_does_not_stop_the_others(block_dir, catalogue):
    root, texts = catalogue
    _file(root, "documents/first").write_bytes(b"not a descriptor file")
    index.build()
    assert index.location(_id(texts[0])) is None
    assert all(index.location(_id(text)) for text in texts[1:])


def test_the_build_holds_no_document_in_memory(block_dir, monkeypatch, tmp_path):
    root = tmp_path / "descriptors"
    (root / "documents").mkdir(parents=True)
    with open(_file(root, "documents/big"), "wb") as f:
        f.write(b"tags: test\n" + descriptor_file.MARKER)
        for _ in range(64):
            f.write(b"b" * 1024 * 1024)
        f.write(b"\n")
    monkeypatch.setattr(descriptor_file, "ROOT", str(root))
    fresh_index(monkeypatch)
    tracemalloc.start()
    try:
        assert index.build() == 1
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    print("PEAK_OF_THE_BUILD", peak)
    assert peak < 8 * 1024 * 1024


def test_the_worker_of_the_packer_and_the_command_line_set_the_index(block_dir, monkeypatch, tmp_path):
    from src.packers import zip_with_dockerfile as packer
    seen = []
    monkeypatch.setattr(packer, "zipfile_ok", lambda zip: (seen.append(Enviroment.resolve_block), "stop"))
    monkeypatch.setattr("sys.argv", ["worker", "--worker", "zip", str(tmp_path / "result")])
    packer._worker_main()
    assert seen == [index.location]
    # nodo.py runs only as a program, on the real node.
    source = (Path(__file__).parent.parent / "nodo.py").read_text()
    assert source.index("modify_env(\n") < source.index("descriptor_block_index.use()") \
        < source.index("if len(sys.argv) == 1")


def test_a_bundle_for_the_packer_has_the_bytes_of_the_text(block_dir, catalogue, tmp_path):
    """The copy of a block (also for ``ggconf`` and for the zip of a service) is a file."""
    from src.commands.packer.zip_with_dockerfile.packer_service_client import build_dependency_bundle
    _, texts = catalogue
    index.use()
    service = celaut.Service()
    service.container.filesystem = block_pointer(block_id=bytes.fromhex(_id(texts[0]))).SerializeToString()
    _, built = block_builder.build_multiblock(service, [bytes.fromhex(_id(texts[0]))])
    shutil.move(built, tmp_path / "services" / "dep")
    data = build_dependency_bundle("dep", str(tmp_path / "services"), str(tmp_path), block_dir)
    with tarfile.open(fileobj=io.BytesIO(data)) as tf:
        assert tf.extractfile(f"blocks/{_id(texts[0])}").read() == texts[0]
    assert os.listdir(block_dir) == []


class StoredServiceTest(node.Fixture):
    """A service that a peer sent with the texts of the catalogue as blocks."""

    @pytest.fixture(autouse=True)
    def _catalogue(self, block_dir, catalogue, monkeypatch):
        self.root_of_the_catalogue, self.texts = catalogue
        self.monkeypatch = monkeypatch

    def setUp(self):
        super().setUp()
        index.use()

    def make(self, filesystem=b"F" * node.BLOCK_BYTES):
        """The file of a service whose bibliography has a document and a lexicon."""
        service = celaut.Service()
        service.bibliography.add().parts.add(text=b"a stone " * 100)
        document, lexicon = _id(self.texts[0]), _id(self.texts[2])
        for block_id in (document, lexicon):
            entry = service.bibliography.add()
            entry.parts.add(text=block_pointer(block_id=bytes.fromhex(block_id)).SerializeToString())
            entry.parts.add(ref=0)
        # ``filesystem``: the bytes, or the id of a block that is there.
        file_block = filesystem.hex() if len(filesystem) == 32 \
            else descriptor_blocks.ensure_block(filesystem)
        service.container.filesystem = block_pointer(
            block_id=bytes.fromhex(file_block)).SerializeToString()
        blocks = [file_block, document, lexicon]
        _, built = block_builder.build_multiblock(service, [bytes.fromhex(b) for b in blocks])
        service_id = node.import_module._compute_service_hash(built, self.spec)
        shutil.move(built, os.path.join(self.registry, service_id))
        metadata = node.registry_pb2.Metadata(hashtag=node.registry_pb2.Metadata.HashTag(
            hash=[celaut.Hash(type=self.spec.id_bytes, value=bytes.fromhex(service_id))], tag=["s"]))
        Path(self.metadata, service_id).write_bytes(metadata.SerializeToString())
        bee = self.export(service_id)
        self.forget(service_id, [file_block] if os.path.exists(self.blocks + file_block) else [])
        self.assertEqual(os.listdir(self.blocks), [])
        return service_id, bee, blocks

    def another_catalogue(self, root):
        self.monkeypatch.setattr(descriptor_file, "ROOT", str(root))
        fresh_index(self.monkeypatch)

    def test_a_service_keeps_its_id_and_its_file_has_the_bytes(self):
        service_id, bee, (filesystem, document, lexicon) = self.make()
        self.assertEqual(self.do_import(bee, omit_fs=False), service_id)
        # The document has no copy. A lexicon can change, so the service has its own.
        self.assertEqual(set(os.listdir(self.blocks)), {filesystem, lexicon})
        again = self.export(service_id, "again.celaut.bee")
        self.assertEqual(Path(again).read_bytes(), Path(bee).read_bytes())

        # A node that has none of these files.
        self.forget(service_id, [filesystem, lexicon])
        self.another_catalogue(self.root_of_the_catalogue / "absent")
        self.assertFalse(block_exists(document))
        self.assertEqual(self.do_import(again, omit_fs=False), service_id)
        self.assertEqual(set(os.listdir(self.blocks)), {filesystem, document, lexicon})
        service = node.nodo_utils.load_service_from_disk(service_id)
        self.assertEqual(service.bibliography[1].parts[0].text, self.texts[0])

    def test_a_service_is_readable_after_a_change_of_the_stone(self):
        stone = _file(self.root_of_the_catalogue, "documents/stone")
        _file(self.root_of_the_catalogue, "documents/first").rename(stone)
        fresh_index(self.monkeypatch)
        for omit_fs in (False, True):
            service_id, bee, (_, document, _) = self.make()
            self.do_import(bee, omit_fs=omit_fs)
            self.assertIn(document, os.listdir(self.blocks))
            with patch.object(node.storage_module, "_database_keys", set):
                node.storage_module.prune_blocks(remove=True)
            data = stone.read_bytes()
            stone.write_bytes(data.replace(b"first", b"FIRST"))
            fresh_index(self.monkeypatch)
            index.build()
            self.assertEqual(partial_service.unreadable_services(), {})
            service = node.nodo_utils.load_service_from_disk(service_id)
            self.assertEqual(service.bibliography[1].parts[0].text, self.texts[0])
            stone.write_bytes(data)
            fresh_index(self.monkeypatch)
            shutil.rmtree(os.path.join(self.registry, service_id))
            shutil.rmtree(self.blocks)
            os.makedirs(self.blocks)

    def test_a_partial_service_keeps_its_documents(self):
        service_id, bee, (_, _, lexicon) = self.make()
        self.assertEqual(self.do_import(bee, omit_fs=True), service_id)
        self.assertEqual(os.listdir(self.blocks), [lexicon])
        self.assertEqual(partial_service.unreadable_services(), {})

    def test_a_file_of_the_service_with_the_bytes_of_a_document_has_its_own_copy(self):
        service_id, bee, blocks = self.make(filesystem=self.texts[1])
        self.assertEqual(self.do_import(bee, omit_fs=False), service_id)
        self.assertIn(blocks[0], os.listdir(self.blocks))
        node.storage_module.prune_blocks(remove=True)
        self.assertIn(blocks[0], os.listdir(self.blocks))

    def test_a_partial_service_that_is_completed_has_its_own_copy(self):
        # The filesystem is a directory: it names a file with the bytes of a document.
        inner = celaut.Service()
        file_block = bytes.fromhex(_id(self.texts[1]))
        inner.container.filesystem = block_pointer(block_id=file_block).SerializeToString()
        filesystem, built = block_builder.build_multiblock(inner, [file_block])
        shutil.move(built, self.blocks + filesystem.hex())
        service_id, bee, _ = self.make(filesystem=filesystem)
        self.assertEqual(self.do_import(bee, omit_fs=True), service_id)
        self.assertTrue(partial_service.is_partial(service_id))
        self.assertEqual(self.do_import(bee, omit_fs=False), service_id)
        self.assertFalse(partial_service.is_partial(service_id))
        self.assertIn(filesystem.hex(), os.listdir(self.blocks))
        self.assertIn(file_block.hex(), os.listdir(self.blocks))

    def test_the_service_that_a_peer_sent_has_its_own_copies(self):
        _, _, (_, _, lexicon) = self.make()
        service = celaut.Service()
        service.bibliography.add().parts.add(
            text=block_pointer(block_id=bytes.fromhex(lexicon)).SerializeToString())
        for name in ("one", "two"):
            _, built = block_builder.build_multiblock(service, [bytes.fromhex(lexicon)])
            if name == "one":
                with patch.object(node.gateway_utils, "REGISTRY", self.registry):
                    node.gateway_utils.save_service(None, built, name)
            else:
                partial_service.keep_blocks(built)
            self.assertEqual(os.listdir(self.blocks), [lexicon])
            os.remove(self.blocks + lexicon)

    def test_a_service_from_a_fetch_or_from_the_packer_has_its_own_copies(self):
        from bee_rpc.client import Dir, parse_from_buffer
        from bee_rpc.reader import read_bee_file
        from protos import pack_pb2
        from src.commands.packer.zip_with_dockerfile import local_pack
        from src.manager import maintain

        service_id, bee, (filesystem, _, lexicon) = self.make()
        with patch.multiple(
                maintain, REGISTRY=self.registry, METADATA_REGISTRY=self.metadata,
                GET_SERVICE_SERVICE_INDEX=2, _get_service_penalised=set(),
                get_client_id_on_other_peer=Mock(), peer_channel=Mock(),
                _get_service_channel=lambda peer: (peer, None), _reputation_interface=Mock(),
                peers_id_iterator=lambda: iter(["peer"])), \
                patch.object(partial_service, "omit_fs_enabled", lambda: False), \
                patch.object(maintain.BeeClient, "get_service", lambda *args, **kwargs: parse_from_buffer(
                    read_bee_file(bee), indices={1: node.registry_pb2.Metadata, 2: celaut.Service},
                    partitions_message_mode={1: True, 2: False})):
            self.assertTrue(maintain.fetch_service_from_peers(service_id))
        self.assertEqual(set(os.listdir(self.blocks)), {filesystem, lexicon})

        os.remove(self.blocks + lexicon)
        packed = os.path.join(self.root, "packed")
        shutil.move(os.path.join(self.registry, service_id), packed)
        with patch.multiple(local_pack, REGISTRY=self.registry, METADATA_REGISTRY=self.metadata), \
                patch("src.packers.zip_with_dockerfile.pack_zip"), \
                patch("bee_rpc.client.parse_from_buffer", lambda **kwargs: iter([
                    pack_pb2.PackOutputServiceId(id=bytes.fromhex(service_id)),
                    Dir(dir=packed, _type=pack_pb2.Service)])):
            self.assertEqual(local_pack._pack_and_register("a zip"), service_id)
        self.assertEqual(set(os.listdir(self.blocks)), {filesystem, lexicon})

    def test_an_update_that_removes_a_text(self):
        service_id, bee, (filesystem, document, lexicon) = self.make()
        self.do_import(bee, omit_fs=False)
        for rel in ("documents/first", "lexicons/words"):
            _file(self.root_of_the_catalogue, rel).unlink()
        self.another_catalogue(self.root_of_the_catalogue)
        # A block that a peer sent and that no service needs, with the text that went away.
        body = self.blocks + "cd" * 32
        os.makedirs(body)
        Path(body, "_.json").write_text('[["%s", []]]' % document)
        # And two blocks that name it, one below the other.
        for name, named in (("ab" * 32, "cd" * 32), ("ef" * 32, "ab" * 32)):
            os.makedirs(self.blocks + name)
            Path(self.blocks, name, "_.json").write_text('[["%s", []]]' % named)
        self.assertEqual(partial_service.unreadable_services(), {service_id: [document]})
        lines = []
        with patch.object(partial_service, "LOGGER", lines.append):
            partial_service.check_blocks()
        self.assertEqual(len(lines), 1)
        self.assertIn(service_id, lines[0])
        self.assertIn(document, lines[0])
        self.assertEqual(set(os.listdir(self.blocks)), {filesystem, lexicon})
        # The import of the service again gives the document.
        shutil.rmtree(os.path.join(self.registry, service_id))
        self.assertEqual(self.do_import(bee, omit_fs=False), service_id)
        self.assertEqual(partial_service.unreadable_services(), {})

    def test_a_prune_keeps_what_the_service_needs(self):
        service_id, bee, (filesystem, document, lexicon) = self.make()
        self.do_import(bee, omit_fs=False)
        Path(self.blocks, document).write_bytes(self.texts[0])  # The copy of an older version.
        with patch.object(node.storage_module, "_database_keys", set):
            node.storage_module.prune_blocks(remove=True)
        self.assertEqual(set(os.listdir(self.blocks)), {filesystem, lexicon})
        self.assertEqual(partial_service.unreadable_services(), {})
        self.assertEqual(Path(self.export(service_id, "again.celaut.bee")).read_bytes(),
                         Path(bee).read_bytes())
