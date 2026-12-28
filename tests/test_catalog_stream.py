"""A comparison or a hash of the files of the contract does not read a document into memory.
Its results are the ones of the entries that hold the full text.
"""
import tracemalloc

import pytest

from src.utils import descriptor_file, formal_parts
from src.utils.formal_parts import parts_of
from tests.own_process import in_own_process

MB = 1024 * 1024


def _documents(view):
    return [i for i, rel in enumerate(view.rels) if descriptor_file.is_document(rel)]


def _values(parts):
    return [(kind, bytes(value) if kind == formal_parts.TEXT else value)
            for kind, value in map(formal_parts.unpack, parts)]


def test_a_streamed_entry_has_the_parts_of_the_loaded_entry():
    view = descriptor_file.catalog_view()
    streamed = view.streamed()
    assert len(streamed) == len(view) and _documents(view)
    for i in _documents(view):
        assert _values(streamed[i]) == _values(parts_of(view[i])), view.rels[i]


def test_the_keys_and_the_ids_are_the_ones_of_the_loaded_entries():
    view = descriptor_file.catalog_view()
    loaded, streamed = {}, {}
    loaded_ids, streamed_ids = {}, {}
    for i in range(len(view)):
        ref = [(formal_parts.REF, i)]
        formal_parts.local_hash(ref, view, memo=loaded, check=False)
        formal_parts.local_hash(ref, view.streamed(), memo=streamed, check=False)
        formal_parts.entry_ids(ref, view, loaded_ids)
        formal_parts.entry_ids(ref, view.streamed(), streamed_ids)
    assert streamed == loaded and streamed_ids == loaded_ids
    assert descriptor_file._catalog_hashes()[0] == loaded
    assert descriptor_file.catalogue_hashes() == {h.hex() for h in loaded.values()}


def test_a_comparison_with_a_document_reads_its_text():
    view = descriptor_file.catalog_view()
    smallest = min(_documents(view), key=lambda i: len(view[i].parts[0].text))
    same = view[smallest]
    assert descriptor_file.equal(same, None, view[smallest], view)
    other = type(same)()
    other.CopyFrom(same)
    text = other.parts[0].text
    other.parts[0].text = text[:-1] + bytes([text[-1] ^ 1])
    assert not descriptor_file.equal(other, None, same, None)
    # The same, behind a reference: the entry of the file is a streamed one.
    extra = descriptor_file.catalog_view(extras=[other])
    ref = [(formal_parts.REF, smallest)]
    assert not descriptor_file.equal([(formal_parts.REF, len(view))], extra, ref, None)
    assert descriptor_file.equal(ref, None, ref, view)


def test_the_tags_of_a_file_are_the_ones_of_its_full_read():
    import os

    for rel in descriptor_file.files():
        full = descriptor_file.read(os.path.join(descriptor_file.ROOT, rel))
        assert descriptor_file.file_tags(rel) == tuple(full.tags), rel


@in_own_process
def test_the_keys_of_the_contract_do_not_load_a_document():
    view = descriptor_file.catalog_view()
    largest = max(_documents(view), key=lambda i: descriptor_file.formal_range(
        f"{descriptor_file.ROOT}/{view.rels[i]}")[1])
    tracemalloc.start()
    descriptor_file.catalogue_hashes()
    descriptor_file._catalog_hashes()
    descriptor_file.file_tags(view.rels[largest])
    assert descriptor_file.equal(
        [(formal_parts.REF, largest)], None, [(formal_parts.REF, largest)], None)
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    assert peak < 16 * MB, peak
