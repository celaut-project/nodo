"""The schema of a message: ``Service.schema`` and ``Signed.Body.context`` (REASON 1.8,
``schemas/REASON.md``).

A schema is the schema of a component: the messages that reach each other (a loop is one
schema). It gives the fields of each message. A field of a message of another component
cites the schema of that component by its id. The schemas that it cites are files of the
catalog. Each document holds the text of the ``.proto`` definitions of the messages of the
component. It keeps the comments. A formal has no newline in a value, so the text is a
document. The formal names the documents by a reference (``documents``).

The script ``contract/scripts/schemas.py`` generates the files. The scripts
``contract/scripts/stone.py`` and ``contract/scripts/gateway.py`` write their files in the
same way. The script reads ``celaut.proto``. It writes
``contract/descriptors/schemas/<type>.descriptor`` and the documents that it names. This
module only reads those files: it reads no ``.proto`` and parses no definition. A change to
a byte of a definition (also of a comment) is a new schema, after the script runs again
(``schemas/REASON.md``). The module maps each type to its file from the line ``type`` of the
files. A type that has no file raises ``KeyError``: add the type to ``TYPES`` in the script.

A reader of a ``Signed`` reads the content only when the context is the schema of the
type that the place needs. The two schemas must be equal by structure (REASON 2.5,
``is_schema_of``). Two nodes that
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
from src.utils.formal_parts import parts_of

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
def _index() -> dict:
    """The file of each type: ``{full name: path}``, from the line ``type`` of each schema.

    A schema is the schema of a component: its line ``type`` lists the messages of the
    component. The index is built one time, from the files themselves.
    """
    folder = os.path.join(descriptor_file.ROOT, SCHEMAS)
    index = {}
    for name in sorted(os.listdir(folder)):
        if not name.endswith(descriptor_file.SUFFIX):
            continue
        path = os.path.join(folder, name)
        formal = descriptor_file.read(path).formal
        for type_name in descriptor_file.formal_value(formal, "type").split(","):
            index[type_name] = path
    return index


def _path(type_name: str) -> str:
    """The file of the schema of the component of ``type_name``. Raises KeyError if none."""
    return _index()[type_name]


@functools.lru_cache(maxsize=None)
def _read(path: str) -> descriptor_file.DescriptorFile:
    return descriptor_file.read(path)


def _document_ids(path: str) -> List[str]:
    return descriptor_file.formal_value(_read(path).formal, "documents").split(",")


def _extracts(type_name: str) -> Tuple[Tuple[str, bytes], ...]:
    """``_extracts_of`` for the schema of the component of ``type_name``."""
    return _extracts_of(_path(type_name))


@functools.lru_cache(maxsize=None)
def _extracts_of(path: str) -> Tuple[Tuple[str, bytes], ...]:
    """The documents that the formal of the schema names: ``(file, text)`` for each.

    ``text`` is the formal of the document without the id of the stone at its end.
    The order is the order of the ids in the line ``documents``.
    """
    view = descriptor_file.catalog_view()
    trailer = base().encode()
    out = []
    for fid in _document_ids(path):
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
def _documents(path: str) -> Tuple[celaut_pb2.Descriptor, ...]:
    stone = _stone()
    out = []
    for rel, text in _extracts_of(path):
        message = celaut_pb2.Descriptor(tags=[rel])
        parts_of(message).add().text = text
        parts_of(message).add().ref = stone
        out.append(message)
    return tuple(out)


def documents(type_name: str) -> List[celaut_pb2.Descriptor]:
    """The documents that the formal of ``schema(type_name)`` names, as new messages.

    They are the documents of the component of the type: the text of its own messages. A
    document is ``[text(the text), ref(the stone)]`` (REASON 2.2), in catalog form. The
    schemas that the component cites are files of the contract, so a bibliography that
    reaches them holds their documents (at all depths) with no extra.
    """
    return list(_documents(_path(type_name)))


@functools.lru_cache(maxsize=None)
def _schema(path: str) -> celaut_pb2.Descriptor:
    view = descriptor_file.catalog_view()
    first_extra = len(view)
    extract_ids = {fid: first_extra + k for k, fid in enumerate(_document_ids(path))}
    parts, ids = formal_parts.to_parts(_read(path).formal)
    where = []
    for fid in ids:
        index = extract_ids.get(fid)
        if index is None:
            index = view.index_of(fid)
        where.append(index)
    message = celaut_pb2.Descriptor()
    for kind, value in formal_parts.normalize(
            (formal_parts.TEXT, ids[v].encode()) if k == formal_parts.REF and where[v] is None
            else (k, where[v] if k == formal_parts.REF else v)
            for k, v in parts):
        part = parts_of(message).add()
        if kind == formal_parts.TEXT:
            part.text = bytes(value)
        else:
            part.ref = value
    return message


def schema(type_name: str) -> celaut_pb2.Descriptor:
    """The schema of the component of ``type_name`` (for example ``celaut.Peer``), as a new
    message.

    It is in catalog form (``src/utils/descriptor_file.py``): a reference indexes
    ``files()`` (the schemas that it cites are files), and an index past the end names
    ``documents(type_name)``. The writer of an artifact gives both to
    ``descriptor_file.message_bibliography`` (``extras``), and the references become indexes
    into the bibliography of the artifact. Raises ``KeyError`` if the type has no schema.
    """
    message = celaut_pb2.Descriptor()
    message.CopyFrom(_schema(_path(type_name)))
    message.tags.append(type_name)
    return message


def of_message(message) -> celaut_pb2.Descriptor:
    """The schema of the type of ``message``."""
    return schema(message.DESCRIPTOR.full_name)


@functools.lru_cache(maxsize=None)
def _view(path: str) -> "descriptor_file.CatalogView":
    # The view holds the documents of the component as extras.
    return descriptor_file.catalog_view(extras=_documents(path))


def is_schema_of(context, type_name: str, bibliography=()) -> bool:
    """True if ``context`` is the schema of ``type_name`` that this node knows.

    The two are equal by structure (REASON 2.5): the same parts, and equal descriptors
    behind the references. ``bibliography`` is the bibliography of the artifact that holds
    ``context`` (``Signed.Body.bibliography``). The default is empty: a context that has a
    reference is then not a schema, as no entry stands in its place. ``None`` says that
    ``context`` is in catalog form, as ``schema(type_name)`` gives it, with the extras
    ``documents(type_name)``. A context with no part, or that is not valid, is no schema.
    """
    if not len(parts_of(context)):
        return False
    try:
        path = _path(type_name)
        view = _view(path)
        expected = _schema(path)
        return formal_parts.equal(
            context, view if bibliography is None else bibliography,
            expected, view)
    except (formal_parts.FormalPartsError, KeyError):
        return False
