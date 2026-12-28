"""``nodo inspect --message`` and the readers of the files of the contract (their ids, their
local hashes, the index of ``nodo offer``, the schema checks) do not hold a whole document or
a big text in memory, and their results do not change.
"""
import hashlib
import os
from unittest.mock import patch

import pytest

from tests.config_bootstrap import load_example_config

load_example_config()  # Before ``src``: its modules keep the paths of the first config.

from protos import celaut_pb2 as celaut
from src.utils import descriptor_file
from tests.own_process import in_own_process
from tests.test_service_outline import MB, SIZES, _peak
from tests.test_start_outline import node, stored  # noqa: F401 (``stored`` is a fixture)

pytestmark = pytest.mark.skipif(
    node.IMPORT_ERROR is not None, reason=f"Missing runtime dependencies: {node.IMPORT_ERROR}")

if node.IMPORT_ERROR is None:
    from src.commands import offer, service_message
    from src.identity import schemas
    from src.utils import utils as nodo_utils

_OFFER = {"announcement": {"fields": {}}, "services": {}}
_BIG = max(descriptor_file.files(), key=lambda rel: os.path.getsize(
    os.path.join(descriptor_file.ROOT, rel)))


def test_the_message_document_of_an_outline_is_the_one_of_the_full_load(stored):
    service_id = stored(MB)
    full = service_message.build(
        service_id, nodo_utils.load_service_from_disk(service_id), _OFFER)
    outline = service_message.build(
        service_id, nodo_utils.load_service_outline(service_id), _OFFER)
    assert full["bibliography"]["size_bytes"] > 2 * MB
    assert outline == full


def test_a_part_with_no_text_and_no_ref_is_reported_and_does_not_raise(stored, monkeypatch):
    empty = celaut.Descriptor.Part()
    assert descriptor_file.label(celaut.Descriptor(parts=[empty])) == "unknown"
    assert descriptor_file.label(celaut.Descriptor(parts=[empty]), []) == "unknown"

    whole = descriptor_file.message_bibliography

    def bad_entries(messages, *args, **kwargs):
        entries = list(whole(messages, *args, **kwargs))
        # The packer refuses such a part, so it goes in after the packer read the places.
        if hasattr(messages[0], "api"):
            messages[0].api.slot[0].protocol.add().protocol.parts.add()
        # One entry with only that part, and one with it next to a text that is a block.
        return entries + [
            celaut.Descriptor(parts=[empty]),
            celaut.Descriptor(parts=[celaut.Descriptor.Part(text=b"b" * MB), empty])]

    monkeypatch.setattr(descriptor_file, "message_bibliography", bad_entries)
    service_id = stored(MB)
    full = service_message.build(
        service_id, nodo_utils.load_service_from_disk(service_id), _OFFER)
    outline = service_message.build(
        service_id, nodo_utils.load_service_outline(service_id), _OFFER)
    assert full["bibliography"]["problem"]
    assert outline == full


@in_own_process
def test_the_message_document_does_not_grow_with_the_size_of_a_text(stored):
    peaks = []
    for size in SIZES:
        service_id = stored(size)

        def inspect():
            service_message.build(
                service_id, nodo_utils.load_service_outline(service_id), _OFFER)

        inspect()  # The caches of the process are not in the peak.
        peaks.append(_peak(inspect))
    small, big = peaks
    assert big - small < 2 * MB, (small, big)


def test_the_ids_and_the_local_hashes_of_the_files_are_the_ones_of_the_full_read():
    rels = [_BIG, "documents/stone.descriptor", "architectures/linux-amd64.descriptor"]
    for rel in rels:
        whole = descriptor_file.read(os.path.join(descriptor_file.ROOT, rel))
        assert descriptor_file.file_id(rel) == descriptor_file.formal_id(whole.formal)
        assert descriptor_file.file_hash(rel) == descriptor_file.local_hash(
            descriptor_file.load_message(rel))
    assert [(rel, tags) for rel, tags, _ in descriptor_file.index_rows()] == [
        (rel, ", ".join(descriptor_file.read(os.path.join(descriptor_file.ROOT, rel)).tags))
        for rel in descriptor_file.files()]


@in_own_process
def test_no_reader_of_the_contract_holds_a_document_in_memory():
    size = os.path.getsize(os.path.join(descriptor_file.ROOT, _BIG))
    assert size > 40 * MB

    def read_all():
        descriptor_file._DIGESTS.clear()
        offer._INDEX.clear()
        descriptor_file.file_id(_BIG)
        descriptor_file.file_hash(_BIG)
        descriptor_file.index_rows()
        offer._files()
        schema = schemas.schema("celaut.Peer")
        assert schemas.is_schema_of(schema, "celaut.Peer", None)

    read_all()
    assert _peak(read_all) < 16 * MB


@in_own_process
def test_the_id_of_a_descriptor_with_a_big_text_does_not_copy_it():
    descriptor = [("text", hashlib.shake_256(b"x").digest(32 * MB))]
    expected = descriptor_file.formal_id(descriptor[0][1])
    with patch.object(offer, "_file_index") as index:
        index.return_value.by_hash = {}
        assert offer._id(descriptor, []) == expected
        assert _peak(lambda: offer._id(descriptor, [])) < 4 * MB
