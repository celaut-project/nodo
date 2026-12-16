"""The schema of a message: ``Service.schema`` and ``Signed.Body.context`` (REASON 1.8,
``schemas/REASON.md``).

A schema names a type of a message and gives its definition: the text of the ``.proto``
source of that type and of each type that it reaches, with their comments, and nothing
else of the files. A formal has no newline in a value, so the text is a document, and the
formal names it by a reference (``documents``). The files of ``contract/`` are the source: this
module reads them and builds the text from their bytes, so a change to a byte of a
definition (also of a comment) is a new schema, as ``schemas/REASON.md`` says.

``contract/descriptors/schemas/`` has no files yet: its ``REASON.md`` says to write them
when ``celaut.proto`` is frozen. Until then this node builds each schema from the files
that it runs with. It holds no copy of the bytes of a descriptor file.

A reader of a ``Signed`` reads the content only when the context is the schema of the
type that the place needs, equal by structure (REASON 2.5, ``is_schema_of``). Two nodes that
run other versions of the files have other schemas, and each refuses the content of the
other. A reader that reads two schemas and decides that they agree is a later decision of
a party (REASON 2.5), not of this module.
"""
from __future__ import annotations

import functools
import os
import re
from typing import Dict, List, Tuple

from protos import celaut_pb2
from src.identity.node_identity import component_formal
from src.utils import descriptor_file, formal_parts

CONTRACT_DIR = os.path.normpath(os.path.join(os.path.dirname(__file__), "..", "..", "contract"))

# The file that defines the types of each package.
_ROOTS: Dict[str, str] = {
    "celaut.chat.": "extensions/chat.proto",
    "celaut.observe.": "extensions/observe.proto",
    "celaut.": "celaut.proto",
}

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

_IMPORT = re.compile(r'^\s*import\s+(?:public\s+|weak\s+)?"([^"]+)"\s*;', re.MULTILINE)
_HEADER = re.compile(r'^(syntax\s*=.*;|package\s+[\w.]+\s*;)\s*$', re.MULTILINE)
_PACKAGE = re.compile(r'^package\s+([\w.]+)\s*;', re.MULTILINE)
_DEFINITION = re.compile(r'(?:message|enum|service)\s+(\w+)\s*\{')
_IDENTIFIER = re.compile(r'[A-Za-z_]\w*')


def _read(rel: str) -> bytes:
    with open(os.path.join(CONTRACT_DIR, rel), "rb") as f:
        return f.read()


def _closure(root: str) -> List[str]:
    """``root`` and each file that it imports, at all depths, as an import writes them."""
    seen: List[str] = []
    todo = [root]
    while todo:
        rel = todo.pop()
        if rel in seen:
            continue
        seen.append(rel)
        todo.extend(_IMPORT.findall(_read(rel).decode("utf-8")))
    return seen


def root_of(type_name: str) -> str:
    """The file that defines ``type_name``. Raises KeyError for a type of no known package."""
    for prefix, rel in _ROOTS.items():
        if type_name.startswith(prefix):
            return rel
    raise KeyError(type_name)


def _blank_comments_and_strings(text: str) -> str:
    """``text`` with each comment and each string as spaces (same length, same newlines)."""
    out = []
    i, n = 0, len(text)
    while i < n:
        two = text[i:i + 2]
        if two == "//":
            j = text.find("\n", i)
            j = n if j < 0 else j
        elif two == "/*":
            j = text.find("*/", i + 2)
            j = n if j < 0 else j + 2
        elif text[i] in "\"'":
            j = i + 1
            while j < n and text[j] != text[i]:
                j += 2 if text[j] == "\\" else 1
            j = min(j + 1, n)
        else:
            out.append(text[i])
            i += 1
            continue
        out.append("".join(c if c == "\n" else " " for c in text[i:j]))
        i = j
    return "".join(out)


class _Definition:
    """A message, an enum or a service of the top level of a file, with its comments."""

    def __init__(self, name: str, text: str, code: str):
        self.name = name
        self.text = text      # as the file has it, with the comment before it
        self.code = code      # the same, with no comment and no string


def _definitions(source: str) -> List[_Definition]:
    """The definitions of the top level of the file ``source``, in the order of the file."""
    code = _blank_comments_and_strings(source)
    lines = source.split("\n")
    starts = [0]
    for line in lines[:-1]:
        starts.append(starts[-1] + len(line) + 1)
    found: List[_Definition] = []
    depth = 0
    i = 0
    while i < len(code):
        if depth == 0 and (i == 0 or code[i - 1] == "\n"):
            m = _DEFINITION.match(code, i)
            if m:
                j, level = m.end(), 1
                while j < len(code) and level:
                    level += {"{": 1, "}": -1}.get(code[j], 0)
                    j += 1
                end = code.find("\n", j)
                end = len(code) if end < 0 else end
                first = starts.index(i)           # the line of the definition
                while first > 0 and lines[first - 1].lstrip().startswith("//"):
                    first -= 1                    # the comment right before it
                found.append(_Definition(m.group(1), source[starts[first]:end],
                                         code[i:end]))
                i = end
                continue
        depth += {"{": 1, "}": -1}.get(code[i], 0)
        i += 1
    return found


def _top_level_name(type_name: str, package: str) -> str:
    """``Service`` for ``celaut.Service`` or ``celaut.Service.Container``."""
    if not type_name.startswith(package + "."):
        raise KeyError(type_name)
    return type_name[len(package) + 1:].split(".")[0]


@functools.lru_cache(maxsize=None)
def _extracts(type_name: str) -> Tuple[Tuple[str, bytes], ...]:
    """The definition of ``type_name`` and of each type that it reaches, at all depths.

    One ``(file, text)`` for each file that has a definition of the closure, in the order
    of the closure. The text is the header of the file (``syntax`` and ``package``) and
    the definitions, as the file has them, with the comments, in the order of the file.
    Nothing else of the file is in it: a type that the root does not reach is not.
    """
    root = root_of(type_name)
    sources = {rel: _read(rel).decode("utf-8") for rel in _closure(root)}
    definitions = {rel: _definitions(text) for rel, text in sources.items()}
    by_name: Dict[str, Tuple[str, _Definition]] = {}
    for rel in sources:                    # the root first: its names win
        for d in definitions[rel]:
            by_name.setdefault(d.name, (rel, d))

    package = _PACKAGE.search(sources[root]).group(1)
    first = _top_level_name(type_name, package)
    if first not in by_name or by_name[first][0] != root:
        raise KeyError(type_name)
    needed = {first}
    todo = [first]
    while todo:
        for word in _IDENTIFIER.findall(by_name[todo.pop()][1].code):
            if word in by_name and word not in needed:
                needed.add(word)
                todo.append(word)

    out = []
    for rel in sources:
        chosen = [d for d in definitions[rel] if d.name in needed and by_name[d.name][1] is d]
        if chosen:
            header = "\n".join(m.group(0).strip() for m in _HEADER.finditer(sources[rel]))
            body = "\n\n".join(d.text for d in chosen)
            out.append((rel, f"{header}\n\n{body}\n".encode("utf-8")))
    return tuple(out)


@functools.lru_cache(maxsize=None)
def _formal(type_name: str) -> bytes:
    """The authoring formal of the schema: the text of a descriptor file. Each id in it
    becomes a reference on the wire (``schema``)."""
    documents = sorted(descriptor_file.formal_id(text) for _rel, text in _extracts(type_name))
    return component_formal({
        "base": base(),
        "class": descriptor_file.class_id("schema"),
        "documents": ",".join(documents),
        "language": language(),
        # The lexicon of the words and the names of celaut.proto (lexicons/REASON.md).
        "refs": descriptor_file.file_id(os.path.join(descriptor_file.LEXICONS, "celaut-core.descriptor")),
        "type": type_name,
    })


@functools.lru_cache(maxsize=None)
def _documents(type_name: str) -> Tuple[celaut_pb2.Descriptor, ...]:
    stone = descriptor_file.catalog_view().index_of(base())
    if stone is None:
        raise KeyError(base())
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
    extract_ids = {descriptor_file.formal_id(text): first_extra + k
                   for k, (_rel, text) in enumerate(_extracts(type_name))}
    parts, ids = formal_parts.to_parts(_formal(type_name))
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
