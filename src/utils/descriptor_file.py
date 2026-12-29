"""Read a descriptor file of ``contract/descriptors/`` (see ``contract/descriptors/REASON.md``).

A descriptor file holds one ``celaut.Descriptor``: a ``tags:`` line, the prose, and the
formal after the first line ``=== formal``. The formal is the bytes after that line, up to
the end of the file, without the last newline. Only these bytes are the identity of the
descriptor: a change to the tags or to the prose does not change its id. A descriptor does
not hold the descriptors that its formal names by their ids: the bibliography of the message
holds them (``Service.bibliography``, ``Signed.Body.bibliography``, REASON 2.9).
``bibliography`` gives the files that a writer puts in it.

The formal of a document (folder ``documents/``) is the exact bytes of the document. It
is not ``key=value`` lines, and it can hold any byte.

Each folder holds the descriptors of one use: one place, or a group of places, of
``celaut.proto``. The ``REASON.md`` of a folder gives its class in a line ``Class: `x```.
The folder ``classes/`` holds one class descriptor for each class: the line ``class`` of a
formal is the id of the class descriptor of its class (``class_id``). A class descriptor
has no line ``class``, as a document.

On the wire, the formal of a descriptor is a list of parts, not these bytes (see
``src/utils/formal_parts.py``). The id of a file is only the handle of its author. This
module converts a file to a ``celaut.Descriptor`` (``as_message``, ``load_message``) and
builds the bibliography of an artifact (``bibliography_messages``, ``message_bibliography``).

The catalog form: a descriptor that ``load_message`` returns has references that index the
list ``files(root)``, because the bibliography of its artifact does not exist yet.
``message_bibliography`` builds the bibliography, and it writes the right indexes into the
descriptors of the messages that it gets. Do not write a descriptor in catalog form to the
wire.

A consumer compares two descriptors with ``equal`` and indexes them with ``local_hash``. A
bibliography that is ``None`` means catalog form: ``CatalogView`` reads the files as the
entries. ``message_bibliography`` takes ``extras``: descriptors that are not files, named by an
index past the end of ``files(root)`` (the documents of a schema). ``formal_text`` writes the
authoring text of a descriptor, for a report.

Run this module to write the generated part of ``contract/descriptors/INDEX.md``:
``python -m src.utils.descriptor_file``. With ``--cascade``, it first replaces the old
id of each formal that changed since ``HEAD`` with its new id, in all the files. With
``--stats``, it prints the sizes of the descriptors and of their closures in a
bibliography, and writes nothing.
"""
import contextlib
import contextvars
import functools
import hashlib
import os
import re
from typing import (Callable, Dict, Iterable, Iterator, List, NamedTuple, Optional, Sequence,
                    Tuple)

from src.utils import formal_parts
from src.utils.formal_parts import FormalPartsError  # noqa: F401  (part of this API)
from src.utils.formal_parts import parts_of
from src.utils.registry_errors import ServiceSpecUnavailable

SUFFIX = ".descriptor"
TAGS_PREFIX = b"tags:"
MARKER = b"\n=== formal\n"
ROOT = os.path.join(os.path.dirname(__file__), "..", "..", "contract", "descriptors")
INDEX = "INDEX.md"
FOLDER_RULES = "REASON.md"
CLASS_LINE = re.compile(r"^Class: `([a-z-]+)`\.?$", re.MULTILINE)
BEGIN = "<!-- BEGIN GENERATED: python -m src.utils.descriptor_file -->"
END = "<!-- END GENERATED -->"


class DescriptorFileError(ValueError):
    """The bytes of a file do not follow the format of a descriptor file."""


class DescriptorFile(NamedTuple):
    tags: List[str]
    prose: str
    formal: bytes


def parse(data: bytes) -> DescriptorFile:
    """The tags, the prose and the formal of the bytes of a descriptor file."""
    if not data.endswith(b"\n"):
        raise DescriptorFileError("the file must end with a newline")
    if not data.startswith(TAGS_PREFIX):
        raise DescriptorFileError("the first line must start with 'tags:'")
    if MARKER not in data:
        raise DescriptorFileError("the file has no line '=== formal'")
    head, formal = data.split(MARKER, 1)
    formal = formal[:-1]
    if not formal:
        raise DescriptorFileError("the formal is empty")
    tags, prose = _parse_head(head)
    return DescriptorFile(tags=tags, prose=prose, formal=formal)


def _parse_head(head: bytes) -> Tuple[List[str], str]:
    """The tags and the prose: the bytes of a descriptor file before the ``MARKER``."""
    if b"\r" in head:
        raise DescriptorFileError("the tags or the prose have a carriage return: use LF only")
    try:
        text = head.decode("utf-8")
    except UnicodeDecodeError as e:
        raise DescriptorFileError(f"the tags and the prose are not UTF-8: {e}") from None
    first, _, prose = text.partition("\n")
    tags = [t.strip() for t in first[len("tags:"):].split(",") if t.strip()]
    return tags, prose.strip("\n")


def read(path: str) -> DescriptorFile:
    """The descriptor in the file at ``path``."""
    with open(path, "rb") as f:
        return parse(f.read())


# The bytes that a read of a big file holds in memory at one time.
CHUNK = 1024 * 1024


def formal_range(path: str) -> Tuple[int, int]:
    """The offset and the length of the formal in the file at ``path``, by the rules of
    ``parse``. It reads the head and the last byte only: a document can be many megabytes."""
    with open(path, "rb") as f:
        head = b""
        while MARKER not in head:
            piece = f.read(CHUNK)
            if not piece:
                break
            head += piece
        size = f.seek(0, os.SEEK_END)
        f.seek(max(0, size - 1))
        ends_well = f.read(1) == b"\n"
    head, marker, _ = head.partition(MARKER)
    offset = len(head) + len(MARKER)
    if not marker or not ends_well or not head.startswith(TAGS_PREFIX) or size - 1 <= offset:
        read(path)  # The file breaks a rule of ``parse``, which raises its error.
    _parse_head(head)
    return offset, size - 1 - offset


def hash_range(path: str, offset: int, length: int, factories: Iterable[Callable]) -> List[str]:
    """The digest, in hexadecimal, of ``length`` bytes of a file from ``offset``, with each
    of ``factories``. It holds ``CHUNK`` bytes in memory, never the full range."""
    hashers = [factory() for factory in factories]
    with open(path, "rb") as f:
        f.seek(offset)
        while length:
            piece = f.read(min(CHUNK, length))
            if not piece:
                raise DescriptorFileError(f"the file {path} is shorter than its range")
            for hasher in hashers:
                hasher.update(piece)
            length -= len(piece)
    return [hasher.hexdigest() for hasher in hashers]


def hash_type() -> str:
    """The type of the hash of an id: the digest of the empty input (REASON 6.3)."""
    return hashlib.blake2b(b"", digest_size=32).hexdigest()


# The algorithms that this module can check, by their type.
ALGORITHMS = {f().hexdigest(): f for f in (
    functools.partial(hashlib.blake2b, digest_size=32), hashlib.sha256)}
ID = re.compile(rb"\b([0-9a-f]{64}):([0-9a-f]{64})\b")
DOCUMENTS = "documents"
CLASSES = "classes"
LEXICONS = "lexicons"


def is_document(rel: str) -> bool:
    """True if the file at ``rel`` is a document: its formal is the bytes of the document."""
    return rel.split(os.sep)[0] == DOCUMENTS


def is_lexicon(rel: str) -> bool:
    """True if the file at ``rel`` is a lexicon: words for the formals (``lexicons/REASON.md``)."""
    return rel.split(os.sep)[0] == LEXICONS


def is_class(rel: str) -> bool:
    """True if the file at ``rel`` is a class descriptor: its formal has no line ``class``."""
    return rel.split(os.sep)[0] == CLASSES


def class_id(name: str, root: str = ROOT) -> str:
    """The id of the class descriptor of the class ``name`` (``classes/<name>.descriptor``).

    It is the value of the line ``class`` of each formal of that class. Raises
    ``FileNotFoundError`` for a class with no class descriptor (``document``, ``class``).
    """
    return formal_id(read(os.path.join(root, CLASSES, name + SUFFIX)).formal)


def references(formal: bytes) -> List[str]:
    """The ids in a formal of ``key=value`` lines, in the order of their first occurrence.

    The bibliography of the message holds one descriptor for each of them (REASON 2.9).
    Do not use it on a document: its bytes are not a formal of ``key=value`` lines, and a
    document names no descriptor.
    """
    out: List[str] = []
    for m in ID.finditer(formal):
        fid = m.group(0).decode()
        if fid not in out:
            out.append(fid)
    return out


_DIGESTS: Dict[Tuple[str, str], Tuple[Tuple[int, int], Dict[str, str]]] = {}


def _digests(root: str, rel: str) -> Dict[str, str]:
    """The digest of the formal of the file ``rel``, for each type of ``ALGORITHMS``.

    A document can be large, so each file is hashed one time, and again only when its
    size or its time of change is different.
    """
    path = os.path.join(root, rel)
    st = os.stat(path)
    key, stamp = (os.path.abspath(root), rel), (st.st_size, st.st_mtime_ns)
    cached = _DIGESTS.get(key)
    if cached is None or cached[0] != stamp:
        cached = (stamp, dict(zip(
            ALGORITHMS, hash_range(path, *formal_range(path), ALGORITHMS.values()))))
        _DIGESTS[key] = cached
    return cached[1]


def resolve(fid: str, root: str = ROOT) -> Optional[str]:
    """The file whose formal has the id ``fid``, or None."""
    typ, digest = fid.split(":")
    for rel in files(root):
        if _digests(root, rel).get(typ) == digest:
            return rel
    return None


class _Catalog:
    """The files of ``root`` as a graph. Its descriptors are in catalog form.

    A reference of a file names the index of another file in ``files(root)``. An id that no
    file has stays text, and ``load`` lists it.
    """

    def __init__(self, root: str, rels: Optional[List[str]] = None):
        self.root = root
        self.rels = files(root) if rels is None else rels
        self._by_type: Dict[str, Dict[str, int]] = {}
        self._cache: Dict[int, Tuple[DescriptorFile, list, List[str]]] = {}

    def find(self, fid: str) -> Optional[int]:
        typ, digest = fid.split(":")
        if typ not in ALGORITHMS:
            return None
        if typ not in self._by_type:
            table: Dict[str, int] = {}
            for i, rel in enumerate(self.rels):
                table.setdefault(_digests(self.root, rel)[typ], i)
            self._by_type[typ] = table
        return self._by_type[typ].get(digest)

    def convert(self, formal: bytes, document: bool) -> Tuple[list, List[str]]:
        """The parts of an authoring formal in catalog form, and the ids that no file has."""
        parts, ids = formal_parts.to_parts(formal, document)
        where = [self.find(fid) for fid in ids]
        lost = [fid for fid, w in zip(ids, where) if w is None]
        if document and lost:
            # The stone is not a file: the document keeps its trailer as text.
            return formal_parts.normalize([(formal_parts.TEXT, bytes(formal))]), lost
        parts = formal_parts.normalize(
            (formal_parts.TEXT, ids[v].encode()) if k == formal_parts.REF and where[v] is None
            else (k, where[v] if k == formal_parts.REF else v)
            for k, v in parts
        )
        return parts, lost

    def children(self, i: int) -> Tuple[List[int], List[str]]:
        """The indexes of the files that file ``i`` names, and the ids that no file has.

        For a document it reads only the end of the file: the stone is the id at its end,
        and a document can be many megabytes.
        """
        rel = self.rels[i]
        if i in self._cache or not is_document(rel):
            _, parts, lost = self.load(i)
            return _refs(parts), lost
        path = os.path.join(self.root, rel)
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            f.seek(max(0, f.tell() - 256))
            tail = f.read()
        # The file ends with the formal and one newline (``parse``).
        tail = tail[:-1] if tail.endswith(b"\n") else tail
        fid = tail[-formal_parts.REF_LENGTH:]
        if not formal_parts.STONE_REF.fullmatch(fid):
            return [], []
        stone = self.find(fid.decode())
        return ([stone], []) if stone is not None else ([], [fid.decode()])

    def text_ranges(self, i: int) -> List[Tuple[int, int]]:
        """The offset and the length, in file ``i``, of each text part of ``convert``.

        For a document it reads only the end of the formal, as ``children`` does.
        """
        document = is_document(self.rels[i])
        path = os.path.join(self.root, self.rels[i])
        at, size = formal_range(path)
        # One byte before the stone, so that the first part is a text in each document.
        read_size = min(size, formal_parts.REF_LENGTH + 1) if document else size
        with open(path, "rb") as f:
            f.seek(at + size - read_size)
            parts, _ = self.convert(f.read(read_size), document)
        out: List[Tuple[int, int]] = []
        not_read = size - read_size
        for kind, value in parts:
            length = not_read + (len(value) if kind == formal_parts.TEXT else formal_parts.REF_LENGTH)
            if kind == formal_parts.TEXT:
                out.append((at, length))
            at += length
            not_read = 0
        return out

    def load(self, i: int) -> Tuple[DescriptorFile, list, List[str]]:
        """The file, its parts in catalog form, and the ids that no file has."""
        if i not in self._cache:
            rel = self.rels[i]
            d = read(os.path.join(self.root, rel))
            parts, lost = self.convert(d.formal, is_document(rel))
            self._cache[i] = (d, parts, lost)
        return self._cache[i]


def _post_order(roots: Iterable, children: Callable[[object], List]) -> list:
    """The nodes that ``roots`` reach, children first, each one time, with no recursion."""
    order, visited = [], set()
    for root in roots:
        if root in visited:
            continue
        visited.add(root)
        path = [(root, iter(children(root)))]
        while path:
            node, it = path[-1]
            for child in it:
                if child not in visited:
                    visited.add(child)
                    path.append((child, iter(children(child))))
                    break
            else:
                order.append(node)
                path.pop()
    return order


def _refs(parts: Iterable) -> List[int]:
    """The distinct indexes of the references of ``parts``, in the order of first use."""
    out: List[int] = []
    for kind, value in (formal_parts.unpack(p) for p in parts):
        if kind == formal_parts.REF and value not in out:
            out.append(value)
    return out


def _message(parts: Iterable, index: Optional[Dict[int, int]] = None):
    """A ``celaut.Descriptor`` with the ``parts``. The tags and the prose of a file are
    local text: they are not in the message.

    ``index`` maps each reference to a new one.
    """
    from protos import celaut_pb2
    message = celaut_pb2.Descriptor()
    _write_parts(message, parts, index)
    return message


def _write_parts(message, parts: Iterable, index: Optional[Dict[int, int]] = None) -> None:
    for kind, value in (formal_parts.unpack(p) for p in parts):
        part = parts_of(message).add()
        if kind == formal_parts.TEXT:
            part.text = bytes(value)
        else:
            part.ref = value if index is None else index[value]


def bibliography(
    formals: Iterable[bytes], root: str = ROOT, *, documents: bool = True, strict: bool = True,
) -> List[Tuple[str, str]]:
    """The full bibliography that nodo writes for a message whose descriptors have
    ``formals`` (authoring form), so that the message is self-contained (REASON 2.9).

    It is the closure: each file whose id is in one of ``formals``, or in the formal of a
    file of the closure. The formal of a document names the stone only. The result has one
    ``(id, file)`` pair for each file, with the first id that names it. The order is a
    post-order of the graph: a file comes after each file that it names. The contract does
    not fix the order. This one is the choice of nodo: the same formals give the same
    bibliography (a reproducible build). It visits the formals in the order of their
    bytes, and the ids of a formal in the order of their first use.

    It raises ``KeyError`` with the id, for an id that no file of ``root`` has, or whose
    type is not an algorithm of ``ALGORITHMS``. With ``strict`` false it leaves that id
    out: a formal can name a file that is not a descriptor of ``root`` (for example a
    schema names the ``.proto`` files).

    A reference must name an entry, so the result always holds the documents. A value of
    ``documents`` that is false raises ``ValueError``.
    """
    if not documents:
        raise ValueError("a bibliography cannot leave out a document: a reference must name an entry")
    catalog = _Catalog(root)
    named: Dict[int, str] = {}

    def find(fid: str) -> Optional[int]:
        i = catalog.find(fid)
        if i is None and strict:
            raise KeyError(fid)
        if i is not None:
            named.setdefault(i, fid)
        return i

    def children(i: int) -> List[int]:
        kids, lost = catalog.children(i)
        if lost and strict:
            raise KeyError(lost[0])
        return kids

    roots: List[int] = []
    for formal in sorted(set(bytes(f) for f in formals)):
        for fid in references(formal):
            i = find(fid)
            if i is not None:
                roots.append(i)
    # ``named`` needs the first id for each file: walk the formals of the closure too.
    order = _post_order(roots, children)
    for i in order:
        if not is_document(catalog.rels[i]):
            for fid in references(catalog.load(i)[0].formal):
                find(fid)
    return [(named[i], catalog.rels[i]) for i in order]


def as_message(d: DescriptorFile, root: str = ROOT, *, document: bool = False):
    """The file as a ``celaut.Descriptor``, in catalog form (see the top of this module).

    An id that names no file of ``root`` stays text. ``document`` says that the file is a
    document: its formal is the exact bytes and the id of the stone (rule 3.13).
    """
    parts, _ = _Catalog(root).convert(d.formal, document)
    return _message(parts)


def load_message(rel: str, root: str = ROOT):
    """The descriptor file ``rel`` (relative to ``root``) as a ``celaut.Descriptor``, in
    catalog form."""
    catalog = _Catalog(root)
    d, parts, _ = catalog.load(catalog.rels.index(os.path.normpath(rel)))
    return _message(parts)


def load_external(path: str, root: str = ROOT):
    """The descriptor file at ``path``, which is not a file of ``root``, as a
    ``celaut.Descriptor`` in catalog form. It raises ``KeyError`` with the id, for an id
    that no file of ``root`` has: the references of the message would not be complete."""
    parts, lost = _Catalog(root).convert(read(path).formal, False)
    if lost:
        raise KeyError(lost[0])
    return _message(parts)


def bibliography_messages(
    formals: Iterable[bytes], root: str = ROOT, *, documents: bool = True, strict: bool = True,
):
    """``bibliography`` as ``celaut.Descriptor`` messages, in the same order. Each
    reference is an index into this list."""
    if not documents:
        raise ValueError("a bibliography cannot leave out a document: a reference must name an entry")
    entries = bibliography(formals, root, strict=strict)
    catalog = _Catalog(root)
    order = [catalog.rels.index(rel) for _fid, rel in entries]
    return _entries(catalog, order)


def _entries(catalog: _Catalog, order: List[int]) -> list:
    index = {node: position for position, node in enumerate(order)}
    out = []
    for i in order:
        d, parts, _ = catalog.load(i)
        out.append(_message(parts, index))
    return out


def _submessages(message):
    """Each message in a field of ``message``, also in a list or in a map. The field
    ``bibliography`` is left out: it holds the entries, not the uses."""
    for field, value in message.ListFields():
        if field.message_type is None or field.name == "bibliography":
            continue
        if field.message_type.GetOptions().map_entry:
            if field.message_type.fields_by_name["value"].message_type is None:
                continue
            yield from value.values()
        elif field.label == field.LABEL_REPEATED:
            yield from value
        else:
            yield value


def has_bibliography(message) -> bool:
    """True if the type of ``message`` has the field ``bibliography``."""
    return "bibliography" in message.DESCRIPTOR.fields_by_name


def descriptor_places(message):
    """Each ``celaut.Descriptor`` in ``message`` whose references index the bibliography of
    ``message``, at any depth, as the message object.

    A field named ``bibliography`` is not a place: it holds the entries, not the uses. A
    nested message whose type has the field ``bibliography`` is not read: its references
    index its own bibliography (``celaut.proto``, the comment of ``Descriptor``).
    ``message`` itself is not nested. ``nested_artifacts`` gives the messages that this
    function does not read.
    """
    for item in _submessages(message):
        if item.DESCRIPTOR.full_name == "celaut.Descriptor":
            yield item
        elif not has_bibliography(item):
            yield from descriptor_places(item)


def nested_artifacts(message):
    """Each message in ``message``, at any depth, whose type has the field ``bibliography``,
    also one that is in another one. ``message`` itself is not in the result."""
    for item in _submessages(message):
        if has_bibliography(item):
            yield item
        yield from nested_artifacts(item)


def validate(message) -> None:
    """Validate the bibliography of ``message`` and of each nested message that has one
    (REASON 2.9). Raises ``FormalPartsError``.

    It refuses a reference out of range, a cycle, and a formal that is not in normal form.
    It reads each descriptor with the bibliography of its nearest message that has one. If
    the type of ``message`` has no bibliography, each reference that is not in a nested
    message with one is out of range. This function does not open a ``Signed``: its body is
    bytes, and ``signed.open_signed`` validates it.
    """
    for artifact in (message, *nested_artifacts(message)):
        entries = artifact.bibliography if has_bibliography(artifact) else ()
        formal_parts.validate(descriptor_places(artifact), entries)


def formal_key(d) -> bytes:
    """A key of the parts of a descriptor: equal parts give equal keys. Two descriptors in
    the same bibliography (or in catalog form) are equal if their keys are equal."""
    from protos import celaut_pb2
    return celaut_pb2.Descriptor(parts=parts_of(d)).SerializeToString(deterministic=True)


def message_bibliography(messages, root: str = ROOT, *, documents: bool = True,
                         extras: Sequence = (),
                         replace_text: Optional[Callable[[str, int, int], Optional[bytes]]] = None):
    """The bibliography that nodo writes for ``messages`` (for example a Service and its
    filesystem): each descriptor of the contract that their descriptors name, at any
    depth. A nested message that has its own bibliography is not read and does not change
    (see ``descriptor_places``). The descriptors of ``messages`` are in catalog form.

    This function changes the messages: it writes into each reference of their descriptors
    the index of the entry in the result. The result is a
    post-order of the graph, so the same input gives the same bibliography. The
    bibliography of a service holds the documents too (REASON 2.10 and 7.5): it is the full
    closure, and ``documents`` false raises ``ValueError``. An id that is not a file of the
    contract stays text.

    ``extras`` has descriptors that are not files of the contract, in catalog form, and a
    reference ``len(files(root)) + k`` names ``extras[k]`` (for example the documents of a
    schema, ``schemas.documents``). Each extra that a place reaches goes in the result.

    ``replace_text(path, offset, length)`` gets the range of the text of each document of the
    result. If it gives bytes, they go in the entry in the place of the text, and this
    function does not read that range. It is for a writer that puts a block pointer there
    (``descriptor_blocks.blocked_bibliography``). Each other file is read in full, and the
    texts of ``extras`` stay as they are. Raises ``OSError`` if a document changes while this
    function and ``replace_text`` read it.
    """
    if not documents:
        raise ValueError("a bibliography cannot leave out a document: a reference must name an entry")
    catalog = _Catalog(root)
    extras = list(extras)
    first_extra = len(catalog.rels)
    places = [d for m in messages for d in descriptor_places(m)]

    def own(node):
        """The parts of a node, in catalog form."""
        if node >= first_extra:
            return [formal_parts.unpack(p) for p in parts_of(extras[node - first_extra])]
        return catalog.load(node)[1]

    def check(parts):
        for index in _refs(parts):
            if index >= first_extra + len(extras):
                raise DescriptorFileError(
                    f"the ref {index} is not an index of files(root) or of the extras")
        return parts

    def children(node) -> list:
        # The order needs only the references. Of a document, ``catalog.children`` reads
        # the end of the file only.
        return catalog.children(node)[0] if node < first_extra else _refs(check(own(node)))

    def stamp(path):
        st = os.stat(path)
        return st.st_ino, st.st_size, st.st_mtime_ns

    def replaced(node):
        """The parts of the document ``node`` with the result of ``replace_text``, or None if
        it gives none. The range of the text and the bytes that ``replace_text`` reads there
        must be of one version of the file."""
        path = os.path.join(catalog.root, catalog.rels[node])
        before = stamp(path)
        # A document has one text, and then the stone if it is a file.
        texts = [replace_text(path, *span) for span in catalog.text_ranges(node)]
        refs = children(node)
        if stamp(path) != before:
            raise OSError(f"The file {path} changed during its read.")
        if all(text is None for text in texts):
            return None
        return [(formal_parts.TEXT, texts[0])] + [(formal_parts.REF, ref) for ref in refs]

    def entry(node, index):
        document = node < first_extra and is_document(catalog.rels[node])
        parts = None
        if replace_text is not None and document:
            parts = replaced(node)
        message = _message(own(node) if parts is None else parts, index)
        # A document can be many megabytes: the entry has the only copy that stays.
        if document:
            catalog._cache.pop(node, None)
        return message

    order = _post_order(_place_refs(places, check), children)
    index = {node: position for position, node in enumerate(order)}
    entries = [entry(node, index) for node in order]
    for d in places:
        for part in parts_of(d):
            if part.WhichOneof("part") == "ref":
                part.ref = index[part.ref]
    return entries


def _place_refs(places: list, check: Callable[[list], list]) -> List[int]:
    """The references of the descriptors ``places``, in an order that depends only on their
    parts. ``check`` gets the parts of each one."""
    out: List[int] = []
    for key in sorted({formal_key(d) for d in places}):
        d = next(p for p in places if formal_key(p) == key)
        out += _refs(check([formal_parts.unpack(p) for p in parts_of(d)]))
    return out


def bibliography_files(messages, root: str = ROOT) -> List[int]:
    """The indexes in ``files(root)`` of the entries of ``message_bibliography(messages)``,
    in their order. It reads no text of a document, and it changes no message. For a writer
    of a report, for messages with no extras."""
    catalog = _Catalog(root)

    def check(parts):
        if any(index >= len(catalog.rels) for index in _refs(parts)):
            raise DescriptorFileError("a ref is not an index of files(root)")
        return parts

    places = [d for message in messages for d in descriptor_places(message)]
    return _post_order(_place_refs(places, check), lambda node: catalog.children(node)[0])


class _FileText(formal_parts.Content):
    """A text of a file of the contract that stays in the file."""

    def __init__(self, path: str, offset: int, length: int):
        self._path, self._offset, self.size = path, offset, length
        # With the time of change: the key must name the content.
        self.key = ("file", path, offset, length, os.stat(path).st_mtime_ns)

    def check(self) -> None:
        os.stat(self._path)

    def chunks(self) -> Iterator[bytes]:
        at, left = self._offset, self.size
        with open(self._path, "rb") as f:
            while left:
                f.seek(at)
                piece = f.read(min(CHUNK, left))
                if not piece:
                    raise DescriptorFileError(f"the file {self._path} is shorter than its range")
                at, left = at + len(piece), left - len(piece)
                yield piece


class CatalogView:
    """The files of ``root`` (and ``extras``) as a bibliography in catalog form.

    It is a sequence of ``celaut.Descriptor``: entry ``i`` is the file ``files(root)[i]``,
    and entry ``len(files(root)) + k`` is ``extras[k]``. Each entry is read when it is asked
    for, so a document of many megabytes is read only if a comparison reaches it. Use it as
    the bibliography of a descriptor in catalog form, for ``equal`` and ``local_hash``. It
    has no cycle: a file names other files by their digests.

    An entry that is a message holds its full text. The functions of this module that only
    compare or hash use ``streamed``, which does not read a document into memory.
    """

    def __init__(self, root: str = ROOT, extras: Sequence = ()):
        self._catalog = _Catalog(root)
        self._extras = list(extras)
        self._loaded: Dict[int, object] = {}

    def __len__(self) -> int:
        return len(self._catalog.rels) + len(self._extras)

    def __getitem__(self, i: int):
        if not isinstance(i, int) or i < 0 or i >= len(self):
            raise IndexError(i)
        first_extra = len(self._catalog.rels)
        if i >= first_extra:
            return self._extras[i - first_extra]
        if i in self._loaded:
            return self._loaded[i]
        parts = self._catalog.load(i)[1]
        message = _message(parts)
        if not is_document(self._catalog.rels[i]):
            self._loaded[i] = message
        else:
            # A document can be many megabytes: do not keep it.
            self._catalog._cache.pop(i, None)
        return message

    def __iter__(self):
        return (self[i] for i in range(len(self)))

    def streamed(self) -> "_Streamed":
        """This view for a reader of parts (``formal_parts``): the text of a document
        stays in its file."""
        return _Streamed(self)

    def _file_parts(self, i: int) -> list:
        """The parts of the document ``i`` in tuple form. Each text is a ``Content``."""
        path = os.path.join(self._catalog.root, self._catalog.rels[i])
        texts = [(formal_parts.TEXT, _FileText(path, *span))
                 for span in self._catalog.text_ranges(i)]
        return texts + [(formal_parts.REF, ref) for ref in self._catalog.children(i)[0]]

    def documents(self):
        """The indexes of the entries that are documents: the files of the folder
        ``documents/``, and the extras of the form ``[text, ref]``."""
        first_extra = len(self._catalog.rels)
        found = {i for i, rel in enumerate(self._catalog.rels) if is_document(rel)}
        for k, extra in enumerate(self._extras):
            if [part.WhichOneof("part") for part in parts_of(extra)] == ["text", "ref"]:
                found.add(first_extra + k)
        return frozenset(found)

    def index_of(self, fid: str) -> Optional[int]:
        """The index of the file whose id is ``fid``, or None."""
        return self._catalog.find(fid)

    @property
    def rels(self) -> List[str]:
        """The relative paths of the files: ``rels[i]`` is the file of entry ``i``."""
        return self._catalog.rels


class _Streamed:
    """``CatalogView.streamed``. An entry of a document is a list of parts in tuple form,
    as in ``descriptor_blocks.stored_bibliography``. Each other entry is the one of the view."""

    def __init__(self, view: CatalogView):
        self._view = view

    def __len__(self) -> int:
        return len(self._view)

    def __getitem__(self, i: int):
        rels = self._view.rels
        if isinstance(i, int) and 0 <= i < len(rels) and is_document(rels[i]):
            return self._view._file_parts(i)
        return self._view[i]


def _in_pieces(bibliography: Sequence) -> Sequence:
    """``bibliography`` for a reader of parts: a ``CatalogView`` does not read a document
    into memory."""
    return bibliography.streamed() if isinstance(bibliography, CatalogView) else bibliography


_DEFAULT_VIEW: List[Optional[CatalogView]] = [None]


def catalog_view(root: str = ROOT, extras: Sequence = ()) -> CatalogView:
    """A ``CatalogView``. With the default root and no extras it is one shared object: the
    files of the contract do not change while the node runs."""
    if root is not ROOT or extras:
        return CatalogView(root, extras)
    if _DEFAULT_VIEW[0] is None:
        _DEFAULT_VIEW[0] = CatalogView()
    return _DEFAULT_VIEW[0]


def equal(d1, b1: Optional[Sequence], d2, b2: Optional[Sequence]) -> bool:
    """True if two descriptors are equal by structure (``formal_parts.equal``).

    ``b1`` is the bibliography of ``d1`` and ``b2`` is the bibliography of ``d2``. A
    bibliography that is ``None`` means that its descriptor is in catalog form (see the top
    of this module): its references index ``files(ROOT)``. Use ``None`` for a descriptor
    that this node built and did not write to an artifact yet. For a descriptor that a peer
    sent, give the bibliography of the artifact, even if it is empty: a reference with no
    entry is then a ``FormalPartsError``, and no file of this node stands in its place.
    """
    return formal_parts.equal(
        d1, _in_pieces(catalog_view() if b1 is None else b1),
        d2, _in_pieces(catalog_view() if b2 is None else b2))


def local_hash(descriptor, bibliography: Optional[Sequence] = None,
               memo: Optional[Dict[int, bytes]] = None) -> str:
    """The local hash of a descriptor (``formal_parts.local_hash``). A ``None`` bibliography
    means catalog form, as in ``equal``. It is for an index of this node, not for the wire."""
    if bibliography is None:
        return formal_parts.local_hash(
            descriptor, _in_pieces(catalog_view()), memo=memo, check=False)
    return formal_parts.local_hash(descriptor, _in_pieces(bibliography), memo=memo)


@functools.lru_cache(maxsize=1)
def catalogue_hashes() -> frozenset:
    """The local hash of each descriptor file of the contract. The node calculates them one
    time: the files do not change while it runs. It reads one document at a time."""
    view = catalog_view().streamed()
    memo: Dict[int, bytes] = {}
    return frozenset(local_hash(view[i], memo=memo) for i in range(len(view)))


def formal_text(descriptor, bibliography: Optional[Sequence] = None) -> bytes:
    """The authoring formal of a descriptor (``formal_parts.from_parts``): its text, with each
    reference replaced by the id of the entry. ``bibliography`` is as in ``equal``:
    ``None`` is catalog form.

    It stays for the files of the contract, for the tools and for reports to a person. It is
    not a key of this node: that is ``local_hash``. Never decide from this text that two
    descriptors are equal: a text part can spell the id of a reference. Use ``equal``.

    A document ends with the id of its stone, as any other reference is written (rule
    3.13), so the id of each entry is the id of its file, in a list too.
    """
    if bibliography is None:
        bibliography = catalog_view()
    if isinstance(bibliography, CatalogView):
        return formal_parts.from_parts(descriptor, bibliography.streamed(), check=False)
    return formal_parts.from_parts(descriptor, bibliography)


def _id_reader(bibliography: Optional[Sequence]) -> Callable[[object], str]:
    """A function that gives the authoring id of a descriptor in ``bibliography`` (``None``:
    catalog form). It calculates the id of each entry one time. For catalog form it reads
    the digests of the files, and it loads no descriptor."""
    ids: Dict[int, str] = {}
    if bibliography is not None:
        formal_parts.check_acyclic(_in_pieces(bibliography))

    def read_id(descriptor) -> str:
        if bibliography is None:
            rels = catalog_view().rels
            for i in _refs(parts_of(descriptor)):
                if i >= len(rels):
                    raise FormalPartsError(f"the ref {i} is not an index of files(root)")
                ids[i] = f"{hash_type()}:{_digests(ROOT, rels[i])[hash_type()]}"
        else:
            formal_parts.entry_ids(descriptor, _in_pieces(bibliography), ids)
        return formal_parts.parts_id(descriptor, ids)

    return read_id


def descriptor_id(descriptor, bibliography: Optional[Sequence] = None) -> str:
    """The id of ``formal_text(descriptor, bibliography)``. It does not write that text: a
    document can be many megabytes."""
    return _id_reader(bibliography)(descriptor)


class CatalogForm(NamedTuple):
    """A ``NetworkResolution`` in catalog form whose descriptors name extras, with the view
    that has them. It has the fields that a reader of a resolution uses, so
    ``bibliography_of`` reads it, and no document is in memory."""
    message: object
    bibliography: "CatalogView"

    @property
    def network(self):
        return self.message.network

    @property
    def peer_instances(self):
        return self.message.peer_instances


def in_catalog_form(message, extras: Sequence = ()):
    """``message``, in catalog form with ``extras``, for a reader of this node: the message
    itself if it names no extra, and else a ``CatalogForm``."""
    return CatalogForm(message, catalog_view(extras=extras)) if extras else message


def digest_form(message):
    """A copy of ``message`` in digest form: each descriptor, at any depth, is only its
    authoring id, and each bibliography is empty (the setting ``config-file``).

    A descriptor in digest form has a formal of one text part, the ASCII bytes of
    ``<type>:<digest>``. It has no tags, no prose and no reference. The id of a file of the
    contract is the one of ``INDEX.md``.

    The descriptors are found by their type, so a new field of a message needs no change
    here. Each one is read with the bibliography of its nearest message that has one, as in
    ``validate``. An empty bibliography, or none, is catalog form (``bibliography_of``), so
    validate a message of another party before. A ``Signed`` is left out: its body is signed
    bytes that hold descriptors, and they cannot change.

    ``message`` does not change, and the copy never holds its bibliographies. Raises
    ``FormalPartsError`` for a reference out of range or a cycle.
    """
    if isinstance(message, CatalogForm):
        return _digest_copy(message.message, _id_reader(message.bibliography), own=False)
    return _digest_copy(message, _id_reader(None))


def _digest_copy(message, read_id: Callable[[object], str], own: bool = True):
    """``own``: ``message`` is read with its own bibliography, if its type has one."""
    out = type(message)()
    if message.DESCRIPTOR.full_name == "celaut.Descriptor":
        parts_of(out).add().text = read_id(message).encode("ascii")
        return out
    if own and has_bibliography(message):
        read_id = _id_reader(bibliography_of(message))
    for field, value in message.ListFields():
        if field.name == "bibliography":
            continue
        repeated = field.label == field.LABEL_REPEATED
        if field.message_type is None:
            if repeated:
                getattr(out, field.name).extend(value)
            else:
                setattr(out, field.name, value)
        elif field.message_type.full_name == "celaut.Signed":
            continue
        elif repeated:
            getattr(out, field.name).extend(_digest_copy(item, read_id) for item in value)
        else:
            getattr(out, field.name).CopyFrom(_digest_copy(value, read_id))
    return out


def known_from_digests(message) -> None:
    """Rewrite each descriptor of ``message`` from digest form to catalog form, in place.

    The places are the ones of ``descriptor_places``. The node finds the file of the contract
    that has the id. The id of the empty formal gives an empty formal again: it names
    nothing, and two of them as text would be equal. A descriptor whose id is not one
    of these keeps its digest form, so a reader finds it unknown.
    """
    view = catalog_view()
    empty = formal_id(b"").encode("ascii")
    for d in descriptor_places(message):
        fid = parts_of(d)[0].text if len(parts_of(d)) == 1 else b""
        if fid == empty:
            del parts_of(d)[:]
            continue
        i = view.index_of(fid.decode("ascii")) if ID.fullmatch(fid) else None
        if i is not None:
            del parts_of(d)[:]
            parts_of(d).extend(parts_of(view[i]))


def _parts_key(parts) -> tuple:
    return tuple((k, bytes(v) if k == formal_parts.TEXT else v) for k, v in parts)


def formal_value(formal: bytes, key: str) -> str:
    """The value of the line ``key=value`` of a formal of ``key=value`` lines.

    Raises DescriptorFileError if the formal has no such line or has more than one.
    """
    prefix = key.encode("utf-8") + b"="
    values = [line[len(prefix):] for line in formal.split(b"\n") if line.startswith(prefix)]
    if len(values) != 1:
        raise DescriptorFileError(f"the formal must have one line '{key}=', and it has {len(values)}")
    return values[0].decode("utf-8")


def bibliography_of(service) -> Optional[Sequence]:
    """The bibliography to read the descriptors of ``service`` (a ``Service``, or a
    ``NetworkResolution`` that this node builds for a launch).

    It is ``service.bibliography``. A service that has no entry there is in catalog form:
    it is a service that this node builds (the packer, a test), and its references index the
    files of the contract (see the top of this module). A service that came from the wire
    cannot be in that state when it has a reference: the node refuses it when it receives it
    (``service_canonical.enforce_bibliography``), so a service with a reference has a
    bibliography. The result is ``None`` for catalog form.
    """
    return service.bibliography if len(service.bibliography) else None


def localize(descriptor, bibliography, known: Dict[str, object]) -> None:
    """Rewrite the formal of ``descriptor`` (a ``celaut.Descriptor``, in the bibliography
    ``bibliography``) in catalog form, in place.

    ``known`` maps a local hash to a descriptor in catalog form. If the hash of ``descriptor``
    is in ``known``, its formal becomes the formal of that descriptor. If not (or if the
    bibliography breaks a rule), the formal becomes one text part that no known descriptor
    has, so a reader with the default ``bibliography=None`` finds the kind unknown. The tags
    and the prose do not change. A node uses this on a message that it keeps for its own
    use (a quote that it opened). It does not send the result.
    """
    try:
        key = local_hash(descriptor, bibliography)
    except ValueError:
        key = "invalid"
    found = known.get(key)
    if found is not None:
        del parts_of(descriptor)[:]
        parts_of(descriptor).extend(parts_of(found))
    else:
        _hide_formal(descriptor, key)


def _hide_formal(descriptor, key: str) -> None:
    """Replace the formal of ``descriptor`` with one text part that no known descriptor has."""
    del parts_of(descriptor)[:]
    parts_of(descriptor).add().text = _HIDDEN + key.encode("ascii")


@functools.lru_cache(maxsize=1)
def _catalog_hashes() -> Tuple[Dict[int, bytes], Dict[str, int]]:
    """The local hash of each file of the contract: ``{index: digest}`` and ``{hash: index}``."""
    view = catalog_view().streamed()
    digests: Dict[int, bytes] = {}
    for i in range(len(view)):
        formal_parts.local_hash([(formal_parts.REF, i)], view, memo=digests, check=False)
    index: Dict[str, int] = {}
    for i in range(len(view)):
        index.setdefault(digests[i].hex(), i)
    return digests, index


# The characters of a local hash that a person sees.
SHOWN_HASH = 12
_HIDDEN = b"unknown formal "  # The start of a formal that ``_hide_formal`` wrote.


@functools.lru_cache(maxsize=None)
def file_tags(rel: str) -> Tuple[str, ...]:
    """The tags of the file ``rel`` of the contract: names for a person on this node. They
    are not in a ``Descriptor``. It reads the head of the file only."""
    return tuple(_head_tags(os.path.join(ROOT, rel)))


def _head_tags(path: str) -> List[str]:
    """The tags of the file at ``path``, with the checks of ``read``. It reads the head and
    the last byte only."""
    offset, _ = formal_range(path)
    with open(path, "rb") as f:
        return _parse_head(f.read(offset - len(MARKER)))[0]


def _hidden_key(parts) -> Optional[str]:
    """The key in a descriptor that ``_hide_formal`` wrote, or None. The read of a text makes
    a copy of it, and this function releases that copy."""
    if len(parts) != 1:
        return None
    first = parts[0]
    # An entry of a stored bibliography is a list of parts (``formal_parts``). A part with no
    # text and no ref is not an error here: its hash is, in ``label``.
    first = first[1] if isinstance(first, tuple) else first.text
    if not isinstance(first, bytes) or not first.startswith(_HIDDEN):
        return None
    return first[len(_HIDDEN):].decode("ascii", errors="replace")


def label(descriptor, bibliography: Optional[Sequence] = None) -> str:
    """The name of ``descriptor`` for a person. Never decide from it.

    It is the first tag of the file of the contract that has the same local hash. With no
    such file, it is ``unknown`` and the first characters of the local hash.
    ``bibliography`` is as in ``equal``: ``None`` is catalog form.

    A descriptor with no parts identifies nothing: the result is an empty text. A
    descriptor that the node cannot read (a bibliography that breaks a rule) is
    ``unknown``. This function does not raise for a bad message.
    """
    parts = parts_of(descriptor)
    if not len(parts):
        return ""
    key = _hidden_key(parts)
    if key is None:
        try:
            if bibliography is None or isinstance(bibliography, CatalogView):
                view = catalog_view() if bibliography is None else bibliography
                # The hashes of the files are known: do not read a document again.
                key = formal_parts.local_hash(
                    descriptor, view.streamed(), memo=dict(_catalog_hashes()[0]), check=False)
            else:
                key = local_hash(descriptor, bibliography)
        except (ValueError, KeyError, IndexError):
            return "unknown"
    found = _catalog_hashes()[1].get(key)
    if found is not None:
        tags = file_tags(catalog_view().rels[found])
        if tags:
            return tags[0]
    return f"unknown {key[:SHOWN_HASH]}"


# In a block of ``one_memory_wait``: True after a wait for memory ended with none.
_waited: contextvars.ContextVar[Optional[bool]] = contextvars.ContextVar("waited", default=None)


@contextlib.contextmanager
def one_memory_wait():
    """One request: after a wait for the memory of a text ends with none, the next reads of
    the block do not wait. They take the memory only if it is free at that time. A block in
    another one is part of it. Also a decorator."""
    if _waited.get() is not None:
        yield
        return
    token = _waited.set(False)
    try:
        yield
    finally:
        _waited.reset(token)


@contextlib.contextmanager
def _memory_for_texts(size: int):
    """Hold the memory lock while ``size`` bytes of texts are read from their blocks: twice
    the size, as ``utils.load_service_from_disk`` does. With no such text, there is no lock.

    Raises ``ServiceSpecUnavailable`` if the memory is not free in
    ``builder.WAIT_FOR_UNLOCK_MEMORY`` seconds (see ``one_memory_wait``): the texts are of
    a stored service.
    """
    if not size:
        yield
        return
    # Imported here: this module also runs as a tool, with no node.
    from src.manager.resources import mem_manager
    from src.utils.config import ConfigManager
    timeout = 0 if _waited.get() else ConfigManager().get("builder.WAIT_FOR_UNLOCK_MEMORY")
    try:
        with mem_manager(2 * size, timeout=timeout):
            yield
    except TimeoutError as e:
        if _waited.get() is not None:
            _waited.set(True)
        raise ServiceSpecUnavailable(f"No memory to read {size} bytes of texts: {e}") from e


def into_catalog_form(message, bibliography: Optional[Sequence],
                      extras: Optional[list] = None) -> None:
    """Rewrite each descriptor of ``message`` from ``bibliography`` to catalog form, in place.

    The places are the ones of ``descriptor_places``. Do not give a message that another
    part of the node shares: give a copy. ``None`` says that ``message`` is in catalog form
    already, and nothing changes. A ``CatalogView`` is catalog form with the extras of the
    view.

    A writer uses this for a message that has parts of more than one artifact (a service, a
    peer): each part goes to catalog form with its own bibliography, and then
    ``message_bibliography`` builds the bibliography of the message.

    An entry that is not a file of the contract goes in ``extras``, and the references to it
    are ``len(files()) + k``, as in ``message_bibliography``. Give the same list to
    ``message_bibliography``. With no ``extras``, there is no place for that entry: the
    formal that names it, at any depth, becomes one text part that no known descriptor has,
    as in ``localize``.

    Raises ``FormalPartsError`` for a reference out of range or a cycle.
    """
    if bibliography is None:
        return
    places = list(descriptor_places(message))
    digests, files_by_hash = _catalog_hashes()
    first_extra = len(digests)
    in_view = isinstance(bibliography, CatalogView)
    # A view has no cycle, and a check reads each document of the contract.
    if not in_view:
        formal_parts.check_acyclic(bibliography)
    memo: Dict[int, bytes] = dict(digests) if in_view else {}
    roots = [ref for d in places for ref in _refs(parts_of(d))]
    if any(ref >= len(bibliography) for ref in roots):
        raise formal_parts.FormalPartsError("a ref is out of range of its bibliography")

    extras_by_hash: Dict[str, int] = {}
    if extras:
        view, known = catalog_view(extras=extras).streamed(), dict(digests)
        for k, extra in enumerate(extras):
            extras_by_hash[formal_parts.local_hash(extra, view, memo=known, check=False)] = first_extra + k

    def children(i: int) -> List[int]:
        if in_view and i < first_extra:
            return []
        return _refs(parts_of(bibliography[i]))

    where: Dict[int, Optional[int]] = {}  # The new index of each entry. None: it has no place.
    for i in _post_order(roots, children):
        if in_view and i < first_extra:
            where[i] = i
            continue
        entry = bibliography[i]
        key = formal_parts.local_hash(entry, bibliography, memo=memo, check=False)
        found = files_by_hash.get(key, extras_by_hash.get(key))
        if found is None and extras is not None:
            # An extra is sent, so this reads its texts, also the ones that are in blocks.
            parts = [formal_parts.unpack(part) for part in parts_of(entry)]
            with _memory_for_texts(sum(len(value) for _, value in parts
                                       if isinstance(value, formal_parts.Content))):
                copy = _message(
                    (kind, value if kind == formal_parts.REF
                     else b"".join(formal_parts.text_chunks((kind, value))))
                    for kind, value in parts)
            for part in parts_of(copy):
                if part.WhichOneof("part") == formal_parts.REF:
                    part.ref = where[part.ref]
            found = first_extra + len(extras)
            extras.append(copy)
            extras_by_hash[key] = found
        where[i] = found
    for d in places:
        refs = [p for p in parts_of(d) if p.WhichOneof("part") == formal_parts.REF]
        if any(where[p.ref] is None for p in refs):
            _hide_formal(d, formal_parts.local_hash(d, bibliography, memo=memo, check=False))
            continue
        for part in refs:
            part.ref = where[part.ref]


def file_id(rel: str, root: str = ROOT) -> str:
    """The authoring id of the file ``rel`` (relative to ``root``): the id of its formal text.
    It is for the files of the contract, the tools and reports. The node indexes a
    descriptor with ``local_hash``."""
    _head_tags(os.path.join(root, rel))  # Refuses the same files as ``read``.
    return f"{hash_type()}:{_digests(root, rel)[hash_type()]}"


def file_hash(rel: str, root: str = ROOT) -> str:
    """The local hash of the file ``rel`` (relative to ``root``), in catalog form."""
    view = catalog_view(root).streamed()
    memo: Dict[int, bytes] = {}
    index = view._view.rels.index(os.path.normpath(rel))
    formal_parts.local_hash([(formal_parts.REF, index)], view, memo=memo, check=False)
    return memo[index].hex()


def formal_id(formal: bytes) -> str:
    """The id of a formal, ``<type>:<digest>``, with the algorithm that nodo uses. It is for
    the files of the contract, the tools and reports. The node indexes a descriptor with
    ``local_hash``."""
    return f"{hash_type()}:{hashlib.blake2b(formal, digest_size=32).hexdigest()}"


def files(root: str = ROOT) -> List[str]:
    """The paths of all the descriptor files under ``root``, relative and sorted."""
    out = []
    for folder, _, names in os.walk(root):
        for name in names:
            if name.endswith(SUFFIX):
                out.append(os.path.relpath(os.path.join(folder, name), root))
    return sorted(out)


def folders(root: str = ROOT) -> List[str]:
    """The folders under ``root`` that have their own rules file, relative and sorted."""
    out = []
    for folder, _, names in os.walk(root):
        if FOLDER_RULES in names and os.path.abspath(folder) != os.path.abspath(root):
            out.append(os.path.relpath(folder, root))
    return sorted(out)


def folder_class(folder: str, root: str = ROOT) -> Optional[str]:
    """The name of the class that the rules file of ``folder`` gives, or None for a group
    folder."""
    with open(os.path.join(root, folder, FOLDER_RULES), encoding="utf-8") as f:
        m = CLASS_LINE.search(f.read())
    return m.group(1) if m else None


def folder_class_id(folder: str, root: str = ROOT) -> Optional[str]:
    """The value of the line ``class`` of each formal of ``folder``: the id of the class
    descriptor of its class. None for a group folder, and for ``documents/`` and
    ``classes/``, whose formals have no line ``class``."""
    if folder.split(os.sep)[0] in (DOCUMENTS, CLASSES):
        return None
    name = folder_class(folder, root)
    return None if name is None else class_id(name, root)


def index_rows(root: str = ROOT) -> List[Tuple[str, str, str]]:
    """One row for each file: the path, the tags and the id of the formal."""
    rows = []
    for rel in files(root):
        rows.append((rel, ", ".join(_head_tags(os.path.join(root, rel))), file_id(rel, root)))
    return rows


def render_generated(root: str = ROOT) -> str:
    """The generated part of ``INDEX.md``, between its two marker lines."""
    lines = [
        BEGIN,
        "",
        "The id is `<type>:<digest>` of the formal (REASON 6.3), with blake2b-256: the",
        "algorithm that nodo uses. Another algorithm gives other ids for the same bytes.",
        "The id is a tool for the files of this folder. It is not on the wire: a `ref` in an",
        "artifact is an index into its bibliography, and the bibliography holds the documents.",
        "",
        "| File | Tags | Id |",
        "| --- | --- | --- |",
    ]
    for rel, tags, fid in index_rows(root):
        lines.append(f"| [`{rel}`]({rel}) | {tags} | `{fid}` |")
    lines += ["", END]
    return "\n".join(lines)


def generated_part(text: str) -> str:
    """The part of ``text`` between the two marker lines, with the markers."""
    start, end = text.find(BEGIN), text.find(END)
    if start < 0 or end < start:
        raise ValueError(f"{INDEX} has no generated part")
    return text[start:end + len(END)]


def cascade(base: str = "HEAD", root: str = ROOT) -> List[str]:
    """Replace the old id of each changed formal with its new id, in all the files.

    A formal names another by its id (REASON 3.7), so a change of one formal changes the
    id that other formals hold, and so their ids too. This compares each file with its
    version at the git revision ``base`` and repeats until nothing changes. It returns the
    files that it changed.
    """
    import subprocess

    def old_id(rel):
        path = os.path.relpath(os.path.join(root, rel), _repo_root(root))
        done = subprocess.run(["git", "show", f"{base}:{path}"], capture_output=True)
        return formal_id(parse(done.stdout).formal) if done.returncode == 0 else None

    # Each id that a file had: at ``base``, and after each step. A formal can change two
    # times in one run (its own change, then a new id of a formal that it names), and a
    # file can hold the id of any of these versions.
    past = {}
    for rel in files(root):
        past[rel] = {formal_id(read(os.path.join(root, rel)).formal)}
        fid = old_id(rel)
        if fid:
            past[rel].add(fid)
    changed: List[str] = []
    while True:
        mapping = {}
        for rel in files(root):
            new = formal_id(read(os.path.join(root, rel)).formal)
            past.setdefault(rel, set()).add(new)
            for fid in past[rel] - {new}:
                mapping[fid.encode()] = new.encode()
        step = False
        for rel in files(root):
            path = os.path.join(root, rel)
            with open(path, "rb") as f:
                data = f.read()
            new_data = data
            for before, after in mapping.items():
                new_data = new_data.replace(before, after)
            if new_data != data:
                with open(path, "wb") as f:
                    f.write(new_data)
                step = True
                if rel not in changed:
                    changed.append(rel)
        if not step:
            return changed


def _repo_root(path: str) -> str:
    import subprocess

    done = subprocess.run(
        ["git", "-C", path, "rev-parse", "--show-toplevel"], capture_output=True, text=True, check=True
    )
    return done.stdout.strip()


# The set of a typical service (issue #695): its architecture, then the resources and the
# settings that most services hold. ``stats`` gives it one time for each architecture.
TYPICAL_SERVICE = (
    "quantities/resources/memory.descriptor",
    "quantities/resources/cpu.descriptor",
    "quantities/resources/disk.descriptor",
    "policies/filesystem_root/entry_metadata.descriptor",
    "policies/api_slot/access.descriptor",
    "policies/container_init/notice.descriptor",
    "networks/host-name.descriptor",
)
TYPICAL_ARCHITECTURES = ("architectures/linux-amd64.descriptor", "architectures/linux-arm64.descriptor")


class _Closure(NamedTuple):
    tree: int  # the descriptors that the formal names, at all depths, with each repeat
    tree_bytes: int  # their bytes, with each repeat
    tree_document_bytes: int
    graph: frozenset  # the same, each one time: the bibliography of the descriptor
    missing: frozenset  # the ids that no file holds


def descriptor_bytes(d: DescriptorFile) -> int:
    """The bytes of a descriptor: its tags, its prose and its formal (no protobuf headers)."""
    return sum(len(t.encode("utf-8")) for t in d.tags) + len(d.prose.encode("utf-8")) + len(d.formal)


def _closures(root: str = ROOT):
    sizes, children, missing = {}, {}, {}
    for rel in files(root):
        d = read(os.path.join(root, rel))
        sizes[rel] = descriptor_bytes(d)
        children[rel], missing[rel] = [], set()
        if is_document(rel):
            continue
        for fid in references(d.formal):
            found = resolve(fid, root)
            if found is None:
                missing[rel].add(fid)
            else:
                children[rel].append(found)
    memo: Dict[str, _Closure] = {}

    def closure(rel: str) -> _Closure:
        if rel not in memo:
            tree = tree_bytes = doc_bytes = 0
            graph, lost = set(), set(missing[rel])
            for child in children[rel]:
                sub = closure(child)
                tree += 1 + sub.tree
                tree_bytes += sizes[child] + sub.tree_bytes
                doc_bytes += (sizes[child] if is_document(child) else 0) + sub.tree_document_bytes
                graph |= {child} | sub.graph
                lost |= sub.missing
            memo[rel] = _Closure(tree, tree_bytes, doc_bytes, frozenset(graph), frozenset(lost))
        return memo[rel]

    return sizes, {rel: closure(rel) for rel in sizes}


def stats(root: str = ROOT) -> str:
    """The sizes of the descriptors and of their closures (issue #695).

    All the numbers are bytes of tags, prose and formal, with no protobuf headers. The
    graph counts each descriptor of the closure one time: it is the bibliography that nodo
    writes (``bibliography``), so it is the size on the wire. The tree counts a descriptor
    one time for each place where a formal names it: it is the size if each descriptor
    held the descriptors that it names.
    """
    sizes, closures = _closures(root)
    out = []

    def graph_bytes(graph):
        return sum(sizes[r] for r in graph)

    def doc_bytes(graph):
        return sum(sizes[r] for r in graph if is_document(r))

    out.append("== 1. Each descriptor")
    out.append("file | formal | descriptor | closure tree/graph/documents | tree bytes"
               " | graph bytes (bibliography) | document bytes (graph) | ids with no file")
    for rel, c in closures.items():
        formal = len(read(os.path.join(root, rel)).formal)
        docs = sum(1 for r in c.graph if is_document(r))
        out.append(f"{rel} | {formal} | {sizes[rel]} | {c.tree}/{len(c.graph)}/{docs} | {c.tree_bytes}"
                   f" | {graph_bytes(c.graph)} | {doc_bytes(c.graph)} | {len(c.missing)}")

    out.append("")
    out.append("== 2. A typical service (the architecture + " + ", ".join(
        os.path.basename(r)[:-len(SUFFIX)] for r in TYPICAL_SERVICE) + ")")
    out.append("architecture | descriptors | own bytes | tree bytes | graph bytes (bibliography, wire)"
               " | document bytes (graph) | documents | ids with no file")
    for arch in TYPICAL_ARCHITECTURES:
        roots = [r for r in (arch,) + TYPICAL_SERVICE if r in closures]
        own = sum(sizes[r] for r in roots)
        tree = own + sum(closures[r].tree_bytes for r in roots)
        graph = set(roots).union(*(closures[r].graph for r in roots))
        lost = set().union(*(closures[r].missing for r in roots))
        docs = [r for r in graph if is_document(r)]
        out.append(f"{os.path.basename(arch)[:-len(SUFFIX)]} | {len(graph)} | {own} | {tree}"
                   f" | {graph_bytes(graph)} | {doc_bytes(graph)} | {len(docs)} | {len(lost)}")

    out.append("")
    out.append("== 3a. The 10 largest descriptors by the bytes of their tree (own + closure)")
    ranked = sorted(closures, key=lambda r: (-(sizes[r] + closures[r].tree_bytes), r))
    for rel in ranked[:10]:
        out.append(f"{rel} | {sizes[rel] + closures[rel].tree_bytes}")
    out.append("")
    out.append("== 3b. The 10 largest documents")
    for rel in sorted((r for r in sizes if is_document(r)), key=lambda r: (-sizes[r], r))[:10]:
        out.append(f"{rel} | {sizes[rel]}")

    out.append("")
    out.append("== 4. Tree / graph (descriptors with a closure)")
    with_closure = [r for r, c in closures.items() if c.graph]
    total_tree = sum(closures[r].tree_bytes for r in with_closure)
    total_graph = sum(graph_bytes(closures[r].graph) for r in with_closure)
    if with_closure:
        worst = max(with_closure, key=lambda r: (closures[r].tree_bytes / graph_bytes(closures[r].graph), r))
        out.append(f"all | {total_tree} / {total_graph} = {total_tree / total_graph:.3f}")
        out.append(f"worst | {worst} | {closures[worst].tree_bytes} / "
                   f"{graph_bytes(closures[worst].graph)} = "
                   f"{closures[worst].tree_bytes / graph_bytes(closures[worst].graph):.3f}")
    else:
        out.append("no descriptor has a closure")
    return "\n".join(out)


def main() -> None:
    import sys

    if "--stats" in sys.argv:
        print(stats())
        return
    if "--cascade" in sys.argv:
        for rel in cascade():
            print(f"updated {rel}")
    path = os.path.join(ROOT, INDEX)
    with open(path, encoding="utf-8") as f:
        text = f.read()
    text = text.replace(generated_part(text), render_generated())
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


if __name__ == "__main__":
    main()
