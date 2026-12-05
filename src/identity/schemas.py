"""The schema of a signed content: ``Signed.Body.context`` (REASON 1.8, ``schemas/REASON.md``).

A schema names the type of a message and the source files that define it, as documents,
by their ids. The files of ``contract/`` are the source: this module reads them and
builds the formal from their bytes, so a change to a byte of a file (also of a comment)
is a new schema, as ``schemas/REASON.md`` says.

``contract/descriptors/schemas/`` has no files yet: its ``REASON.md`` says to write them
when ``celaut.proto`` is frozen. Until then this node builds each schema from the files
that it runs with. It holds no copy of the bytes of a descriptor file.

A reader of a ``Signed`` reads the content only when the context is the schema of the
type that the place needs, by the exact bytes of the formal (REASON 2.5). Two nodes that
run other versions of the files have other schemas, and each refuses the content of the
other. A reader that reads two schemas and decides that they agree is a later decision of
a party (REASON 2.5), not of this module.
"""
from __future__ import annotations

import functools
import os
import re
from typing import Dict, List

from protos import celaut_pb2
from src.identity.node_identity import component_formal
from src.utils import descriptor_file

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


@functools.lru_cache(maxsize=None)
def _formal(type_name: str) -> bytes:
    root = root_of(type_name)
    files = sorted(
        f"{rel} {descriptor_file.formal_id(_read(rel))}" for rel in _closure(root)
    )
    return component_formal({
        "class": "schema",
        "name": type_name,
        "type": type_name,
        "root": root,
        "files": ",".join(files),
        "language": language(),
    })


def schema(type_name: str) -> celaut_pb2.Descriptor:
    """The schema of ``type_name`` (for example ``celaut.Peer``), as a new message."""
    return celaut_pb2.Descriptor(tags=[type_name], formal=_formal(type_name))


def of_message(message) -> celaut_pb2.Descriptor:
    """The schema of the type of ``message``."""
    return schema(message.DESCRIPTOR.full_name)


def is_schema_of(context, type_name: str) -> bool:
    """True if ``context`` is the schema of ``type_name`` that this node knows, by bytes."""
    formal = bytes(context.formal)
    return bool(formal) and formal == _formal(type_name)
