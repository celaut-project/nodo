"""Write the schemas of the types that a place needs, and the documents that they name.

A schema (``contract/descriptors/schemas/REASON.md``) names a type of a message and the
documents that define it: the text of the ``.proto`` source of the type and of each type
that it reaches, with the comments, and nothing else of the files. ``celaut.proto`` and the
files of ``contract/extensions/`` are only the input of this module. They are not
documents. This module reads them and writes:

- A document in ``contract/descriptors/documents/`` for each extract of text. The formal
  is the exact bytes of the extract, then the trailer ``\nrefs=<id of the stone>``
  (``documents/REASON.md``). The file name is ``<file>-proto-<type>``.
- A file ``contract/descriptors/schemas/<type>.descriptor`` for each type of ``TYPES``. The
  formal has the lines ``base``, ``class``, ``documents``, ``language`` and ``type``. It has
  no line ``refs``: the class ``schema`` names the lexicons.

The node reads the files and does not use this module. The test ``tests/test_schema_files.py`` checks that the files hold what this module
writes. Run ``python -m contract.scripts.schemas`` from the root of the repository after each change to ``contract/celaut.proto`` or to a file
of ``contract/extensions/``, also after a change to a comment only. Then run
``python -m src.utils.descriptor_file --cascade``.

This module imports ``src.identity.node_identity.component_formal`` (the one function that
builds the bytes of a formal of ``key=value`` lines) and ``src.utils.descriptor_file``.

The types. A type has a schema if a place of the contract needs it:

- ``celaut.Service``: the place ``Service.schema`` (``src/packers/zip_with_dockerfile.py``).
- The types of the content of a ``Signed``: the place ``Signed.Body.context``. A writer
  gives ``schemas.of_message(content)`` and a reader checks ``schemas.is_schema_of``
  (``src/identity/signed.py``). Each type has one use in ``src/``:
  ``celaut.Peer`` (``src/manager/manager.py``), ``celaut.Client`` (``src/manager/manager.py``),
  ``celaut.EstimatedCost`` (``src/utils/cost_functions/signed_offer.py``),
  ``celaut.BalanceStatement`` (``src/identity/statement_signature.py``,
  ``src/reputation_system/fault_proofs.py``), ``celaut.ReputationProof``
  (``src/reputation_system/offchain_proof.py``), ``celaut.StartReceipt``,
  ``celaut.TunnelCheckpoint`` and ``celaut.observe.ObserveCheckpoint``
  (``src/identity/execution_receipt.py``), and ``celaut.chat.ChatEntry``
  (``src/identity/chat_signature.py``).

- ``celaut.Amount``: a place of the tests, not of ``src/``. Three tests use an ``Amount`` as
  a throwaway signed content (``tests/identity/test_signature_scheme_components.py``, in
  ``body_for`` and ``wrap_with``, and ``tests/identity/test_execution_receipt.py``, in
  ``wrap_with``). They call ``schemas.of_message``. When ``schema()`` reads the files, a type
  with no file raises ``KeyError``, so the type has a file. The search of ``tests/`` found
  only this extra type.

The ids in the line ``documents`` of a schema are the ids of the documents with the trailer
``refs`` (rule 3.13), the same as the ids of the document files. The old code
(``src/identity/schemas._formal``) used the id of the bare text, so the line ``documents``
differs from it by design. The ids of the schemas change on the wire when step 4 lands.

``celaut.Signed``: a place of the tests, not of ``src/``. ``tests/identity/test_schema_definition.py``
reads the schema of the envelope to check that the extract holds the types that the root
reaches. No place of ``src/`` needs it: the context of a body is the schema of its content.
The layer
``celaut-gateway`` does not use ``identity.schemas``: ``gateway.py`` gives the fields of
each message (``src/identity/protocol_schema.py``), which is not the extract of the text
of the ``.proto``, so it shares no code with this module.
"""
from __future__ import annotations

import functools
import os
import re
from typing import Dict, List, Tuple

from src.identity.node_identity import component_formal
from src.utils import descriptor_file as df

HERE = os.path.dirname(os.path.abspath(__file__))
CONTRACT_DIR = os.path.dirname(HERE)
SCHEMAS = "schemas"

TYPES = (
    "celaut.Amount",
    "celaut.BalanceStatement",
    "celaut.chat.ChatEntry",
    "celaut.Client",
    "celaut.EstimatedCost",
    "celaut.observe.ObserveCheckpoint",
    "celaut.Peer",
    "celaut.ReputationProof",
    "celaut.Service",
    "celaut.Signed",
    "celaut.StartReceipt",
    "celaut.TunnelCheckpoint",
)

# The file that defines the types of each package.
_ROOTS: Dict[str, str] = {
    "celaut.chat.": "extensions/chat.proto",
    "celaut.observe.": "extensions/observe.proto",
    "celaut.": "celaut.proto",
}

# The documents of the language of the files and of the encoding of the messages on the
# wire (``schemas/REASON.md``, line ``language``), and the stone (line ``base``).
LANGUAGE_DOCUMENTS = (
    "documents/protobuf-dev-proto3-spec-7712b0c3.descriptor",
    "documents/protobuf-dev-encoding-7712b0c3.descriptor",
)
STONE_DOCUMENT = "documents/stone.descriptor"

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


def base() -> str:
    """The value of the line ``base``: the id of the stone."""
    return df.file_id(STONE_DOCUMENT)


def language() -> str:
    """The value of the line ``language``: the ids of ``LANGUAGE_DOCUMENTS``, sorted."""
    return ",".join(sorted(df.file_id(rel) for rel in LANGUAGE_DOCUMENTS))


def _kebab(name: str) -> str:
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "-", name).lower()


def document_name(rel: str, type_name: str) -> str:
    """The name of the file of the document of the extract of ``rel`` for ``type_name``."""
    stem = os.path.splitext(os.path.basename(rel))[0]
    short = type_name[len("celaut."):] if type_name.startswith("celaut.") else type_name
    return f"{stem}-proto-" + "-".join(_kebab(p) for p in short.split("."))


def document_formal(text: bytes) -> bytes:
    """The formal of a document of an extract: the bytes and the trailer."""
    return text + b"\nrefs=" + base().encode()


def _document_file(rel: str, type_name: str, text: bytes) -> bytes:
    name = document_name(rel, type_name)
    source = "contract/" + rel
    prose = (
        f"The extract of the file {source} for the schema of the type {type_name}: the "
        f"header of the file and the definition of the type and of each type that it "
        f"reaches, as the file has them, with the comments, in the order of the file.\n\n"
        f"The script contract/scripts/schemas.py writes this file from the source. Do not "
        f"edit it. After a change to the source, run the script again.\n\n"
        f"The formal is the exact bytes of the extract: {len(text)} bytes.\n\n"
        f"License notice: the source of nodo gives no license for this file.")
    return (f"tags: {name}, {type_name}\n\n{prose}\n\n=== formal\n").encode() \
        + document_formal(text) + b"\n"


def _schema_file(type_name: str, document_ids: List[str]) -> bytes:
    formal = component_formal({
        "base": base(),
        "class": df.class_id("schema"),
        "documents": ",".join(sorted(document_ids)),
        "language": language(),
        # No line refs: the class schema names the lexicons (classes/REASON.md).
        "type": type_name,
    })
    prose = (
        f"The schema of the type {type_name}: the type of a message, with the documents "
        f"that define it. A reader that has the documents knows the type and each type "
        f"that it reaches.\n\n"
        f"The script contract/scripts/schemas.py writes this file from "
        f"contract/{root_of(type_name)}. Do not edit it.")
    return (f"tags: {type_name}\n\n{prose}\n\n=== formal\n").encode() + formal + b"\n"


def files() -> Dict[str, bytes]:
    """The files that this module writes: the path under ``contract/descriptors`` and the
    bytes, for the documents and for the schemas."""
    out: Dict[str, bytes] = {}
    for type_name in TYPES:
        ids = []
        for rel, text in _extracts(type_name):
            path = f"{df.DOCUMENTS}/{document_name(rel, type_name)}{df.SUFFIX}"
            out[path] = _document_file(rel, type_name, text)
            ids.append(df.formal_id(document_formal(text)))
        out[f"{SCHEMAS}/{type_name}{df.SUFFIX}"] = _schema_file(type_name, ids)
    return out


def main() -> None:
    for path, data in sorted(files().items()):
        with open(os.path.join(df.ROOT, path), "wb") as f:
            f.write(data)
        print(f"{path}: {len(df.read(os.path.join(df.ROOT, path)).formal)} bytes")


if __name__ == "__main__":
    main()
