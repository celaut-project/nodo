"""The schema of a message: ``Service.schema`` and ``Signed.Body.context`` (REASON 1.8,
``schemas/REASON.md``).

A schema names a type of a message and gives its definition. Each document holds the text
of the ``.proto`` definitions of the type and of each type that it reaches. It keeps the
comments. It holds nothing else of the files. A formal has no newline in a value, so the text is a
document. The formal names the document by a reference (``documents``).

The script ``contract/scripts/schemas.py`` generates the files. The scripts
``contract/scripts/stone.py`` and ``contract/scripts/gateway.py`` write their files in the
same way. The script reads ``celaut.proto``. It writes
``contract/descriptors/schemas/<type>.descriptor`` and the documents that it names. This
module only reads those files: it reads no ``.proto`` and parses no definition. A change to
a byte of a definition (also of a comment) is a new schema, after the script runs again
(``schemas/REASON.md``). A type that has no file raises ``KeyError``: add the type to
``TYPES`` in the script.

A reader of a ``Signed`` reads the content only when the context is the schema of the
type that the place needs, equal by structure (REASON 2.5, ``is_schema_of``). Two nodes that
run other versions of the files have other schemas, and each refuses the content of the
other. A reader that reads two schemas and decides that they agree is a later decision of
a party (REASON 2.5), not of this module.
"""
from __future__ import annotations

import functools
import os
from typing import List, Tuple

from protos import celaut_pb2
from src.utils import descriptor_file, formal_parts

# The folder of the contract (the sources of the script, not read by this module).
CONTRACT_DIR = os.path.normpath(os.path.join(os.path.dirname(__file__), "..", "..", "contract"))

# The documents of the language of the files and of the encoding of the messages on the
# wire (``schemas/REASON.md``, line ``language``). The ids come from the bytes of the
# files of ``contract/descriptors/documents/``: this module holds no id.
LANGUAGE_DOCUMENTS = (
    "documents/protobuf-dev-proto3-spec-7712b0c3.descriptor",
    "documents/protobuf-dev-encoding-7712b0c3.descriptor",
)


# The stone: the document that teaches a reader, from the laws of the universe only, all
# that it needs to read the other bytes (``schemas/REASON.md``, line ``base``).
STONE_DOCUMENT = "documents/stone.descriptor"


@functools.lru_cache(maxsize=None)
def base() -> str:
    """The value of the line ``base``: the id of the stone."""
    return descriptor_file.formal_id(
        descriptor_file.read(os.path.join(descriptor_file.ROOT, STONE_DOCUMENT)).formal
    )


@functools.lru_cache(maxsize=None)
def language() -> str:
    """The value of the line ``language``: the ids of ``LANGUAGE_DOCUMENTS``, sorted."""
    return ",".join(sorted(
        descriptor_file.formal_id(
            descriptor_file.read(os.path.join(descriptor_file.ROOT, rel)).formal
        )
        for rel in LANGUAGE_DOCUMENTS
    ))


SCHEMAS = "schemas"


def _stone() -> int:
    stone = descriptor_file.catalog_view().index_of(base())
    if stone is None:
        raise KeyError(base())
    return stone


@functools.lru_cache(maxsize=None)
def _file(type_name: str) -> descriptor_file.DescriptorFile:
    """The file of the schema of ``type_name``. Raises KeyError if the type has no file."""
    path = os.path.join(descriptor_file.ROOT, SCHEMAS, f"{type_name}{descriptor_file.SUFFIX}")
    try:
        return descriptor_file.read(path)
    except FileNotFoundError:
        raise KeyError(type_name) from None


def _document_ids(type_name: str) -> List[str]:
    return descriptor_file.formal_value(_file(type_name).formal, "documents").split(",")


@functools.lru_cache(maxsize=None)
def _extracts(type_name: str) -> Tuple[Tuple[str, bytes], ...]:
    """The documents that the formal of the schema names: ``(file, text)`` for each.

    ``text`` is the formal of the document without its trailer: a newline, ``refs=`` and the
    id of the stone.
    The order is the order of the ids in the line ``documents``.
    """
    view = descriptor_file.catalog_view()
    trailer = b"\nrefs=" + base().encode()
    out = []
    for fid in _document_ids(type_name):
        index = view.index_of(fid)
        if index is None:
            raise KeyError(fid)
        rel = view.rels[index]
        formal = descriptor_file.read(os.path.join(descriptor_file.ROOT, rel)).formal
        if not formal.endswith(trailer):
            raise KeyError(fid)
        out.append((rel, formal[:-len(trailer)]))
    return tuple(out)


@functools.lru_cache(maxsize=None)
def _documents(type_name: str) -> Tuple[celaut_pb2.Descriptor, ...]:
    stone = _stone()
    out = []
    for rel, text in _extracts(type_name):
        message = celaut_pb2.Descriptor(tags=[f"{type_name} ({rel})"])
        message.formal.add().text = text
        message.formal.add().ref = stone
        out.append(message)
    return tuple(out)


def documents(type_name: str) -> List[celaut_pb2.Descriptor]:
    """The documents that the formal of ``schema(type_name)`` names, as new messages.

    A document is ``[text(the text), ref(the stone)]`` (REASON 2.2). A document is in catalog
    form, as the descriptor of ``schema``. The text is not a file of the contract.
    """
    return [d for d in _documents(type_name)]


@functools.lru_cache(maxsize=None)
def _schema(type_name: str) -> celaut_pb2.Descriptor:
    view = descriptor_file.catalog_view()
    first_extra = len(view)
    extract_ids = {fid: first_extra + k
                   for k, fid in enumerate(_document_ids(type_name))}
    parts, ids = formal_parts.to_parts(_file(type_name).formal)
    where = []
    for fid in ids:
        index = extract_ids.get(fid)
        if index is None:
            index = view.index_of(fid)
        where.append(index)
    message = celaut_pb2.Descriptor(tags=[type_name])
    for kind, value in formal_parts.normalize(
            (formal_parts.TEXT, ids[v].encode()) if k == formal_parts.REF and where[v] is None
            else (k, where[v] if k == formal_parts.REF else v)
            for k, v in parts):
        part = message.formal.add()
        if kind == formal_parts.TEXT:
            part.text = bytes(value)
        else:
            part.ref = value
    return message


def schema(type_name: str) -> celaut_pb2.Descriptor:
    """The schema of ``type_name`` (for example ``celaut.Peer``), as a new message.

    It is in catalog form (``src/utils/descriptor_file.py``): a reference indexes
    ``files()``, and an index past the end names ``documents(type_name)``. The writer of an
    artifact gives both to ``descriptor_file.message_bibliography`` (``extras``), and the
    references become indexes into the bibliography of the artifact.
    """
    message = celaut_pb2.Descriptor()
    message.CopyFrom(_schema(type_name))
    return message


def of_message(message) -> celaut_pb2.Descriptor:
    """The schema of the type of ``message``."""
    return schema(message.DESCRIPTOR.full_name)


@functools.lru_cache(maxsize=None)
def _view(type_name: str) -> "descriptor_file.CatalogView":
    # The documents of the schema are not files, so the view holds them as extras.
    return descriptor_file.catalog_view(extras=documents(type_name))


def is_schema_of(context, type_name: str, bibliography=()) -> bool:
    """True if ``context`` is the schema of ``type_name`` that this node knows.

    The two are equal by structure (REASON 2.5): the same parts, and equal descriptors
    behind the references. ``bibliography`` is the bibliography of the artifact that holds
    ``context`` (``Signed.Body.bibliography``). The default is empty: a context that has a
    reference is then not a schema, as no entry stands in its place. ``None`` says that
    ``context`` is in catalog form, as ``schema(type_name)`` gives it, with the extras
    ``documents(type_name)``. A context with no part, or that is not valid, is no schema.
    """
    if not len(context.formal):
        return False
    try:
        expected = _schema(type_name)
        return formal_parts.equal(
            context, _view(type_name) if bibliography is None else bibliography,
            expected, _view(type_name))
    except (formal_parts.FormalPartsError, KeyError):
        return False
