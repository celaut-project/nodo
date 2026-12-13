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

Run this module to write the generated part of ``contract/descriptors/INDEX.md``:
``python -m src.utils.descriptor_file``. With ``--cascade``, it first replaces the old
id of each formal that changed since ``HEAD`` with its new id, in all the files. With
``--stats``, it prints the sizes of the descriptors and of their closures in a
bibliography, and writes nothing.
"""
import hashlib
import os
import re
from typing import Callable, Dict, Iterable, List, NamedTuple, Optional, Tuple

from src.utils import formal_parts
from src.utils.formal_parts import FormalPartsError  # noqa: F401  (part of this API)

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
    if b"\r" in head:
        raise DescriptorFileError("the tags or the prose have a carriage return: use LF only")
    if not formal:
        raise DescriptorFileError("the formal is empty")
    try:
        text = head.decode("utf-8")
    except UnicodeDecodeError as e:
        raise DescriptorFileError(f"the tags and the prose are not UTF-8: {e}") from None
    first, _, prose = text.partition("\n")
    tags = [t.strip() for t in first[len("tags:"):].split(",") if t.strip()]
    return DescriptorFile(tags=tags, prose=prose.strip("\n"), formal=formal)


def read(path: str) -> DescriptorFile:
    """The descriptor in the file at ``path``."""
    with open(path, "rb") as f:
        return parse(f.read())


def hash_type() -> str:
    """The type of the hash of an id: the digest of the empty input (REASON 6.3)."""
    return hashlib.blake2b(b"", digest_size=32).hexdigest()


def _blake2b_256(data: bytes) -> str:
    return hashlib.blake2b(data, digest_size=32).hexdigest()


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# The algorithms that this module can check, by their type.
ALGORITHMS = {f(b""): f for f in (_blake2b_256, _sha256)}
ID = re.compile(rb"\b([0-9a-f]{64}):([0-9a-f]{64})\b")
DOCUMENTS = "documents"
CLASSES = "classes"


def is_document(rel: str) -> bool:
    """True if the file at ``rel`` is a document: its formal is the bytes of the document."""
    return rel.split(os.sep)[0] == DOCUMENTS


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
        formal = read(path).formal
        cached = (stamp, {typ: f(formal) for typ, f in ALGORITHMS.items()})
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

    def __init__(self, root: str):
        self.root = root
        self.rels = files(root)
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

        For a document it reads only the end of the file: the stone is in the trailer, and
        a document can be many megabytes.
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
        m = formal_parts.TRAILER.search(tail[:-1] if tail.endswith(b"\n") else tail)
        if m is None:
            return [], []
        stone = self.find(m.group(1).decode())
        return ([stone], []) if stone is not None else ([], [m.group(1).decode()])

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


def _message(d: DescriptorFile, parts: Iterable, index: Optional[Dict[int, int]] = None):
    """A ``celaut.Descriptor`` with the tags and the prose of ``d`` and the ``parts``.

    ``index`` maps each reference to a new one.
    """
    from protos import celaut_pb2
    message = celaut_pb2.Descriptor(tags=list(d.tags), prose=d.prose)
    _write_parts(message, parts, index)
    return message


def _write_parts(message, parts: Iterable, index: Optional[Dict[int, int]] = None) -> None:
    for kind, value in (formal_parts.unpack(p) for p in parts):
        part = message.formal.add()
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
    document: its formal is the exact bytes and the trailer ``refs=``.
    """
    parts, _ = _Catalog(root).convert(d.formal, document)
    return _message(d, parts)


def load_message(rel: str, root: str = ROOT):
    """The descriptor file ``rel`` (relative to ``root``) as a ``celaut.Descriptor``, in
    catalog form."""
    catalog = _Catalog(root)
    d, parts, _ = catalog.load(catalog.rels.index(os.path.normpath(rel)))
    return _message(d, parts)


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
        out.append(_message(d, parts, index))
    return out


def descriptor_places(message):
    """Each ``celaut.Descriptor`` in ``message``, at any depth, as the message object.

    A field named ``bibliography`` is not a place: it holds the entries, not the uses.
    """
    for field, value in message.ListFields():
        if field.message_type is None or field.name == "bibliography":
            continue
        if field.message_type.GetOptions().map_entry:
            if field.message_type.fields_by_name["value"].message_type is None:
                continue
            values = list(value.values())
            kind = field.message_type.fields_by_name["value"].message_type.full_name
        else:
            values = list(value) if field.label == field.LABEL_REPEATED else [value]
            kind = field.message_type.full_name
        for item in values:
            if kind == "celaut.Descriptor":
                yield item
            else:
                yield from descriptor_places(item)


def formal_key(d) -> bytes:
    """A key of the parts of a descriptor: equal parts give equal keys. The tags and the
    prose are not in it. Two descriptors in the same bibliography (or in catalog form) are
    equal if their keys are equal."""
    from protos import celaut_pb2
    return celaut_pb2.Descriptor(formal=d.formal).SerializeToString(deterministic=True)


def keep_formal_of_repeated(message, full: Dict[bytes, object]) -> None:
    """At each place of a descriptor that repeats in ``message``, keep only its formal
    (REASON 2.9, #697). The full descriptor goes one time into ``full`` (key:
    ``formal_key``), and the writer puts it in the bibliography. A reader finds it there
    by structural equality. A descriptor that is at one place only does not change.
    """
    places = list(descriptor_places(message))
    count: Dict[bytes, int] = {}
    for d in places:
        count[formal_key(d)] = count.get(formal_key(d), 0) + 1
    for d in places:
        key = formal_key(d)
        if count[key] < 2:
            continue
        if (d.tags or d.prose) and key not in full:
            copy = type(d)()
            copy.CopyFrom(d)
            full[key] = copy
        d.ClearField("tags")
        d.ClearField("prose")


def message_bibliography(messages, full: Optional[Dict[bytes, object]] = None,
                         root: str = ROOT, *, documents: bool = True):
    """The bibliography that nodo writes for ``messages`` (for example a Service and its
    filesystem): each descriptor of the contract that their descriptors name, at any
    depth, and each descriptor of ``full`` (see ``keep_formal_of_repeated``) with what it
    names. The descriptors of ``messages`` and of ``full`` are in catalog form. An entry of
    ``full`` that is equal to a file of the closure gives its place to the file.

    This function changes the messages: it writes into each reference of their descriptors
    the index of the entry in the result. It does not change ``full``. The result is a
    post-order of the graph, so the same input gives the same bibliography. The
    bibliography of a service holds the documents too (REASON 2.10 and 7.5): it is the full
    closure, and ``documents`` false raises ``ValueError``. An id that is not a file of the
    contract stays text.
    """
    if not documents:
        raise ValueError("a bibliography cannot leave out a document: a reference must name an entry")
    catalog = _Catalog(root)
    full = full or {}
    places = [d for m in messages for d in descriptor_places(m)]

    def own(node):
        """The parts of a node, in catalog form."""
        if isinstance(node, int):
            return catalog.load(node)[1]
        return [formal_parts.unpack(p) for p in full[node[1]].formal]

    def check(parts):
        for index in _refs(parts):
            if index >= len(catalog.rels):
                raise DescriptorFileError(f"the ref {index} is not an index of files(root)")
        return parts

    def children(node) -> list:
        return _refs(check(own(node)))

    full_nodes = [("full", key) for key in sorted(full)]
    place_refs: List[int] = []
    for key in sorted({formal_key(d) for d in places}):
        d = next(p for p in places if formal_key(p) == key)
        place_refs += _refs(check([formal_parts.unpack(p) for p in d.formal]))
    order = _post_order(full_nodes + place_refs, children)
    # An entry of ``full`` that equals a file of the closure is not a second entry.
    keys = {}
    for node in order:
        if isinstance(node, int):
            keys.setdefault(_parts_key(own(node)), node)
    order = [n for n in order if isinstance(n, int) or _parts_key(own(n)) not in keys]
    index = {node: position for position, node in enumerate(order)}
    entries = []
    for node in order:
        if isinstance(node, int):
            d, parts, _ = catalog.load(node)
            entries.append(_message(d, parts, index))
        else:
            source = full[node[1]]
            entries.append(_message(DescriptorFile(list(source.tags), source.prose, b""), own(node), index))
    for d in places:
        for part in d.formal:
            if part.WhichOneof("part") == "ref":
                part.ref = index[part.ref]
    return entries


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


def formal_id(formal: bytes) -> str:
    """The id of a formal, ``<type>:<digest>``, with the algorithm that nodo uses."""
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
        d = read(os.path.join(root, rel))
        rows.append((rel, ", ".join(d.tags), formal_id(d.formal)))
    return rows


def render_generated(root: str = ROOT) -> str:
    """The generated part of ``INDEX.md``, between its two marker lines."""
    lines = [
        BEGIN,
        "",
        "The id is `<type>:<digest>` of the formal (REASON 6.3), with blake2b-256: the",
        "algorithm that nodo uses. Another algorithm gives other ids for the same bytes.",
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
