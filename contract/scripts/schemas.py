"""Write the schemas of the messages that a place needs, and the documents that they name.

A schema (``contract/descriptors/schemas/REASON.md``) is the schema of a component. A
component is a set of messages of ``celaut.proto`` and of the files of
``contract/extensions/`` that reach each other. It is a strongly connected component of the
graph of the types of the fields. The nodes are all the messages, nested ones too. A
message that is in no loop is a component of its own, also when it is nested in another
message. The formal of a schema holds the fields of each of its messages. A field of a message of another component cites the schema of that
component by its id. This module writes:

- A document in ``contract/descriptors/documents/`` for each component. The formal is the
  exact bytes of the extract. The extract is the header of the file and the text of the
  messages of the component, with the comments. It holds nothing else. A message that has nested messages of
  other components keeps its text with those definitions removed. A message that is nested
  in a message of another component has its own text, at its own indentation. Then comes the id
  of the stone, with no line of its own (``documents/REASON.md``). The file name is ``<file>-proto-<first message>``.
- A file ``contract/descriptors/schemas/<first message>.descriptor`` for each component
  that a type of ``TYPES`` reaches, at all depths. The first message is the first full
  name of the component in sorted order.

The formal of a schema has the lines ``base``, ``class``, ``documents``, ``language``,
``type`` and one line ``fields.<full name>`` for each message. It has no line ``refs``: the
class ``schema`` names the lexicons. The line ``type`` has the full names of the messages of
the component, sorted, separated by ``,``. The value of a line ``fields.<full name>`` has
the fields in the order of their numbers, separated by ``,``. A field is
``<number>:<cardinality>:<type>``:

- The cardinality is ``singular``, ``optional`` or ``repeated``. A field of a ``oneof`` has
  ``oneof.<name of the oneof>``.
- A map field is ``<number>:map:<key type>:<value type>``.
- The type is one of these names. A scalar of protobuf has its name. A message of the same
  component has its full name. A message of another component is
  ``<id of its schema>/<full name>``. A message in a loop is cited by its full name only
  inside its component.

This module writes the components from the leaves, so each id that a schema cites exists.
It reads the messages with the protobuf compiler, not from the text. The text of the files
gives only the extracts. A message that no field of a message that ``TYPES`` reaches
names has no schema (the three messages of ``Filesystem`` and ``Link`` today).

The node reads the files and does not use this module. The test
``tests/test_schema_files.py`` checks that the files hold what this module writes. A file of
``schemas/`` or an extract document that this module does not write is stale: ``stale()``
lists them, and ``main`` deletes them.

Run ``python -m contract.scripts.schemas`` from the root of the repository. Run it after
each change to ``contract/celaut.proto`` or to a file of ``contract/extensions/``. Run it
also after a change to a comment only. Then run
``python -m src.utils.descriptor_file --cascade``. A second run changes nothing.

``TYPES`` are the roots. A type has a schema if a place of the contract needs it:

- ``celaut.Service``: the place ``Service.schema`` (``src/packers/zip_with_dockerfile.py``).
- The types of the content of a ``Signed``: the place ``Signed.Body.context``. A writer
  gives ``schemas.of_message(content)``. A reader checks ``schemas.is_schema_of``
  (``src/identity/signed.py``). Each type has one use in ``src/``:
  ``celaut.Peer`` (``src/manager/manager.py``), ``celaut.Client`` (``src/manager/manager.py``),
  ``celaut.EstimatedCost`` (``src/utils/cost_functions/signed_offer.py``),
  ``celaut.BalanceStatement`` (``src/identity/statement_signature.py``,
  ``src/reputation_system/fault_proofs.py``), ``celaut.ReputationProof``
  (``src/reputation_system/offchain_proof.py``), ``celaut.StartReceipt``,
  ``celaut.TunnelCheckpoint`` and ``celaut.observe.ObserveCheckpoint``
  (``src/identity/execution_receipt.py``), ``celaut.chat.ChatEntry``
  (``src/identity/chat_signature.py``), and ``celaut.succession.SuccessionStatement``
  (``src/identity/succession.py``).
- ``celaut.Amount``: a place of the tests, not of ``src/``. Three tests use an ``Amount`` as
  a throwaway signed content (``tests/identity/test_signature_scheme_components.py`` and
  ``tests/identity/test_execution_receipt.py``).
- ``celaut.Signed``: a place of the tests, not of ``src/``.
  ``tests/identity/test_schema_definition.py`` reads the schema of the envelope.

The layer ``celaut-gateway`` does not use ``identity.schemas``. The script ``gateway.py``
gives the fields of each message there. That is not the extract of the text of the
``.proto``.

This module imports ``src.identity.node_identity.component_formal`` and
``src.utils.descriptor_file``.
"""
from __future__ import annotations

import functools
import os
import re
import subprocess
import sys
import tempfile
from typing import Dict, List, NamedTuple, Set, Tuple

from google.protobuf import descriptor_pb2, descriptor_pool
from google.protobuf.descriptor import Descriptor, FieldDescriptor

from src.identity.node_identity import component_formal
from src.identity.protocol_schema import (
    _is_map_entry, _is_repeated, _is_synthetic_oneof, _type_name)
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
    "celaut.succession.SuccessionStatement",
    "celaut.TunnelCheckpoint",
)

# The files that define the messages, as protoc names them (the path under ``contract/``).
SOURCES = ("celaut.proto", "extensions/chat.proto", "extensions/observe.proto",
           "extensions/succession.proto")

# The documents of the language of the files and of the encoding of the messages on the
# wire (``schemas/REASON.md``, line ``language``), and the stone (line ``base``).
LANGUAGE_DOCUMENTS = (
    "documents/protobuf-dev-proto3-spec-7712b0c3.descriptor",
    "documents/protobuf-dev-encoding-7712b0c3.descriptor",
)
STONE_DOCUMENT = "documents/stone.descriptor"

# The names of the extract documents of this module (``<file>-proto-<message>``).
_EXTRACT_NAME = re.compile(r"^(?:celaut|chat|observe|succession)-proto-")

_HEADER = re.compile(r'^(syntax\s*=.*;|package\s+[\w.]+\s*;)\s*$', re.MULTILINE)
_DEFINITION = re.compile(r'(?:message|enum|service)\s+(\w+)\s*\{')


def _read(rel: str) -> bytes:
    with open(os.path.join(CONTRACT_DIR, rel), "rb") as f:
        return f.read()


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
    """A message, an enum or a service of a file, with its comments and its nested ones."""

    def __init__(self, kind: str, full: str, start: int, end: int, inner: Tuple[int, int]):
        self.kind = kind
        self.full = full          # the full name: package, parents and name
        self.start = start        # the first character: the line of the comment before it
        self.end = end            # the end of the line of the closing brace
        self.inner = inner        # the characters between the braces
        self.children: List["_Definition"] = []


_PACKAGE = re.compile(r'^package\s+([\w.]+)\s*;', re.MULTILINE)
_OPEN = re.compile(r'^[ \t]*(message|enum|service)\s+(\w+)\s*\{', re.MULTILINE)


def _definitions(source: str) -> List[_Definition]:
    """The definitions of the top level of the file ``source``, in the order of the file.
    Each has its nested definitions in ``children``."""
    code = _blank_comments_and_strings(source)
    package = _PACKAGE.search(code)
    prefix = package.group(1) + "." if package else ""

    def scan(lo: int, hi: int, parent: str) -> List[_Definition]:
        found: List[_Definition] = []
        pos = lo
        while True:
            m = _OPEN.search(code, pos, hi)
            if not m:
                return found
            level, j = 1, m.end()
            while j < hi and level:
                level += {"{": 1, "}": -1}.get(code[j], 0)
                j += 1
            end = code.find("\n", j)
            end = len(code) if end < 0 else end
            start = source.rfind("\n", 0, m.start() + 1) + 1
            while start > 0:            # the comment right before it
                before = source.rfind("\n", 0, start - 1) + 1
                if not source[before:start].lstrip().startswith("//"):
                    break
                start = before
            d = _Definition(m.group(1), f"{parent}{m.group(2)}", start, end, (m.end(), j - 1))
            d.children = scan(m.end(), j - 1, d.full + ".")
            found.append(d)
            pos = end

    return scan(0, len(code), prefix)


def _render(source: str, definition: _Definition, drop) -> str:
    """The text of ``definition`` with the text of each nested message for which
    ``drop(child)`` is true removed (with its comments and one blank line)."""
    out = source[definition.start:definition.end]
    base = definition.start
    cuts = sorted((c.start, c.end) for c in definition.children
                  if c.kind == "message" and drop(c))
    for start, end in reversed(cuts):
        end = min(end + 1, len(source))                  # the newline of the last line
        before, after = out[:start - base], out[end - base:]
        if after.startswith("\n") and (before.endswith("\n\n") or before.endswith("{\n")):
            after = after[1:]                            # not two blank lines
        out = before + after
    return out


@functools.lru_cache(maxsize=None)
def _compile() -> descriptor_pool.DescriptorPool:
    """The files of ``SOURCES`` and their imports, compiled by protoc, in a pool."""
    with tempfile.TemporaryDirectory() as tmp:
        out = os.path.join(tmp, "schemas.binpb")
        subprocess.run(
            [sys.executable, "-m", "grpc_tools.protoc", f"-I{CONTRACT_DIR}",
             "--include_imports", f"--descriptor_set_out={out}",
             "--experimental_allow_proto3_optional"]
            + [os.path.join(CONTRACT_DIR, rel) for rel in SOURCES],
            check=True,
        )
        files = descriptor_pb2.FileDescriptorSet()
        with open(out, "rb") as f:
            files.ParseFromString(f.read())
    pool = descriptor_pool.DescriptorPool()
    for file in files.file:
        pool.Add(file)
    return pool


def _walk(message: Descriptor):
    """``message`` and its nested messages, with no map entry."""
    if _is_map_entry(message):
        return
    yield message
    for nested in message.nested_types:
        yield from _walk(nested)


def _is_message(field: FieldDescriptor) -> bool:
    return field.type in (FieldDescriptor.TYPE_MESSAGE, FieldDescriptor.TYPE_GROUP)


def _targets(field: FieldDescriptor) -> List[Descriptor]:
    """The messages that the type of ``field`` names (the value of a map is one)."""
    if field.type == FieldDescriptor.TYPE_ENUM:
        raise NotImplementedError(f"{field.full_name}: a type enum has no schema yet")
    if not _is_message(field):
        return []
    if _is_map_entry(field.message_type):
        return _targets(field.message_type.fields_by_name["value"])
    return [field.message_type]


class Component(NamedTuple):
    """A strongly connected component of the graph of the messages."""
    file: str                     # the file that defines the messages, as protoc names it
    messages: Tuple[str, ...]     # the full names of the messages, nested too, sorted

    @property
    def first(self) -> str:
        return self.messages[0]


@functools.lru_cache(maxsize=None)
def _graph():
    """The components that ``TYPES`` reach, and the component of each message.

    The nodes are all the messages, nested ones too. An edge goes from a message to each
    message that the type of one of its fields names (the value of a map too). A message
    does not cite its parent or its children by being nested. Returns ``(components,
    owner)``: the components from the leaves to the roots, and the index of the component
    of each message (full name).
    """
    pool = _compile()
    nodes: Dict[str, Descriptor] = {}
    files: Dict[str, str] = {}
    for rel in SOURCES:
        for top in pool.FindFileByName(rel).message_types_by_name.values():
            for message in _walk(top):
                nodes[message.full_name] = message
                files[message.full_name] = rel
    edges: Dict[str, Set[str]] = {name: set() for name in nodes}
    for name, message in nodes.items():
        for field in message.fields:
            for target in _targets(field):
                if target.full_name not in nodes:
                    raise KeyError(f"{field.full_name}: {target.full_name} is in no file of SOURCES")
                edges[name].add(target.full_name)
    # Tarjan, with the names sorted so that the order is the same in each run.
    index: Dict[str, int] = {}
    low: Dict[str, int] = {}
    stack: List[str] = []
    on: Set[str] = set()
    sccs: List[List[str]] = []

    def visit(v: str) -> None:
        index[v] = low[v] = len(index)
        stack.append(v)
        on.add(v)
        for w in sorted(edges[v]):
            if w not in index:
                visit(w)
                low[v] = min(low[v], low[w])
            elif w in on:
                low[v] = min(low[v], index[w])
        if low[v] == index[v]:
            group = []
            while True:
                w = stack.pop()
                on.discard(w)
                group.append(w)
                if w == v:
                    break
            sccs.append(sorted(group))

    for root in sorted(TYPES):
        if root not in nodes:
            raise KeyError(f"{root} is in no file of SOURCES")
        if root not in index:
            visit(root)
    # Tarjan gives a component after each component that it cites: the leaves first.
    components: List[Component] = []
    owner: Dict[str, int] = {}
    for i, group in enumerate(sccs):
        if len({files[m] for m in group}) != 1:
            raise ValueError(f"{group}: a loop of messages in more than one file")
        components.append(Component(files[group[0]], tuple(group)))
        for m in group:
            owner[m] = i
    return tuple(components), owner


def components() -> Tuple[Component, ...]:
    """The components that ``TYPES`` reach, from the leaves to the roots."""
    return _graph()[0]


def component_of(type_name: str) -> Component:
    """The component of the message ``type_name``. Raises KeyError for no known message."""
    return components()[_graph()[1][type_name]]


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
    """The formal of a document of an extract: the bytes and the id of the stone."""
    return text + base().encode()


def extract(component: Component) -> bytes:
    """The text of the document of ``component``: the header of its file and the text of
    its messages, with the comments, in the order of the file.

    A message of the component is a root if its parent is not in the component. The text
    of a root is its exact text, with the definitions of the nested messages of other
    components removed (each is in the extract of its own component). A root that is
    nested in a message of another component has its own indentation.
    """
    source = _read(component.file).decode("utf-8")
    wanted = set(component.messages)
    roots: List[str] = []

    def walk(definition: _Definition, parent_in: bool) -> None:
        inside = definition.kind == "message" and definition.full in wanted
        if inside and not parent_in:
            roots.append(_render(source, definition,
                                 lambda c: c.full not in wanted))
        for child in definition.children:
            walk(child, inside)

    for top in _definitions(source):
        walk(top, False)
    header = "\n".join(m.group(0).strip() for m in _HEADER.finditer(source))
    return f"{header}\n\n" .encode() + "\n\n".join(roots).encode("utf-8") + b"\n"


def _document_file(component: Component, text: bytes) -> bytes:
    name = document_name(component.file, component.first)
    source = "contract/" + component.file
    kinds = ", ".join(component.messages)
    prose = (
        f"The extract of the file {source} for the schema of {kinds}: the "
        f"header of the file and the definition of "
        f"{'these messages' if ',' in kinds else 'this message'}, as the file has them, "
        f"with the comments, in the order of the file.\n\n"
        f"The script contract/scripts/schemas.py writes this file from the source. Do not "
        f"edit it. After a change to the source, run the script again.\n\n"
        f"The formal is the exact bytes of the extract: {len(text)} bytes.\n\n"
        f"License notice: the source of nodo gives no license for this file.")
    return (f"tags: {name}, {component.first}\n\n{prose}\n\n=== formal\n").encode() \
        + document_formal(text) + b"\n"


def _field(field: FieldDescriptor, cite) -> str:
    """``<number>:<cardinality>:<type>`` of ``field``. ``cite`` gives the text of the
    type of a message."""
    def type_of(f: FieldDescriptor) -> str:
        return cite(f.message_type) if _is_message(f) else _type_name(f)

    if _is_message(field) and _is_map_entry(field.message_type):
        entry = field.message_type.fields_by_name
        return f"{field.number}:map:{type_of(entry['key'])}:{type_of(entry['value'])}"
    oneof = field.containing_oneof
    if _is_repeated(field):
        cardinality = "repeated"
    elif oneof is not None and not _is_synthetic_oneof(field):
        cardinality = f"oneof.{oneof.name}"
    elif _is_synthetic_oneof(field) or _is_message(field):
        cardinality = "optional"      # a singular message field tracks presence
    else:
        cardinality = "singular"
    return f"{field.number}:{cardinality}:{type_of(field)}"


def _schema_file(index: int, document_id: str, ids: Dict[int, str]) -> bytes:
    component = components()[index]
    pool = _compile()
    owner = _graph()[1]

    def cite(message: Descriptor) -> str:
        if owner[message.full_name] == index:
            return message.full_name
        return f"{ids[owner[message.full_name]]}/{message.full_name}"

    pairs = {
        "base": base(),
        "class": df.class_id("schema"),
        "documents": document_id,
        "language": language(),
        # No line refs: the class schema names the lexicons (classes/REASON.md).
        "type": ",".join(component.messages),
    }
    for name in component.messages:
        message = pool.FindMessageTypeByName(name)
        pairs[f"fields.{name}"] = ",".join(
            _field(f, cite) for f in sorted(message.fields, key=lambda f: f.number))
    formal = component_formal(pairs)
    many = len(component.messages) > 1
    prose = (
        f"The schema of the {'messages' if many else 'message'} "
        f"{', '.join(component.messages)}: the type{'s' if many else ''}, with the "
        f"fields of {'each message' if many else 'the message'} and the documents that "
        f"define {'them' if many else 'it'}. A field of a message of another schema cites "
        f"that schema by its id.\n\n"
        f"The script contract/scripts/schemas.py writes this file from "
        f"contract/{component.file}. Do not edit it.")
    return (f"tags: {component.first}\n\n{prose}\n\n=== formal\n").encode() + formal + b"\n"


def schema_path(component: Component) -> str:
    return f"{SCHEMAS}/{component.first}{df.SUFFIX}"


def document_path(component: Component) -> str:
    return f"{df.DOCUMENTS}/{document_name(component.file, component.first)}{df.SUFFIX}"


def files() -> Dict[str, bytes]:
    """The files that this module writes: the path under ``contract/descriptors`` and the
    bytes, for the documents and for the schemas. A component is written after each
    component that it cites."""
    out: Dict[str, bytes] = {}
    ids: Dict[int, str] = {}
    for i, component in enumerate(components()):
        text = extract(component)
        out[document_path(component)] = _document_file(component, text)
        data = _schema_file(i, df.formal_id(document_formal(text)), ids)
        out[schema_path(component)] = data
        ids[i] = df.formal_id(df.parse(data).formal)
    return out


def stale() -> List[str]:
    """The files that earlier runs wrote and that this module does not write now: the
    files of ``schemas/`` and the extract documents, as paths under ``contract/descriptors``."""
    wanted = set(files())
    found = []
    for folder in (SCHEMAS, df.DOCUMENTS):
        for name in sorted(os.listdir(os.path.join(df.ROOT, folder))):
            path = f"{folder}/{name}"
            if not name.endswith(df.SUFFIX) or path in wanted:
                continue
            if folder == SCHEMAS or _EXTRACT_NAME.match(name):
                found.append(path)
    return found


def main() -> None:
    for path in stale():
        os.remove(os.path.join(df.ROOT, path))
        print(f"{path}: deleted")
    for path, data in sorted(files().items()):
        with open(os.path.join(df.ROOT, path), "wb") as f:
            f.write(data)
        print(f"{path}: {len(df.read(os.path.join(df.ROOT, path)).formal)} bytes")


if __name__ == "__main__":
    main()
