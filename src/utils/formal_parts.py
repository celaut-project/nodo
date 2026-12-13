"""A formal as a list of parts (``FormalPart`` in ``contract/celaut.proto``).

On the wire, the formal of a ``celaut.Descriptor`` is a list of parts. A part is text or a
reference. A reference is an index into the bibliography of the artifact that holds the
descriptor. It holds no digest. This module has the helpers that need no file of the
contract: they work on parts and on a bibliography.

A part has two forms. The tuple form is ``("text", bytes)`` or ``("ref", int)``. The message
form is ``celaut.FormalPart``. Each function here reads both. A descriptor is a
``celaut.Descriptor`` or a list of parts. A bibliography is a list of descriptors.

The authoring form of a formal is the text of a descriptor file. There, a reference is an
id ``<type>:<digest>``. ``to_parts`` and ``from_parts`` convert between the two forms.
"""
import hashlib
import re
from typing import Callable, Dict, FrozenSet, Iterable, List, Optional, Sequence, Set, Tuple

TEXT = "text"
REF = "ref"
ID = re.compile(rb"\b([0-9a-f]{64}):([0-9a-f]{64})\b")
# The line that ends a document in a descriptor file. It names the stone of the document.
TRAILER = re.compile(rb"\nrefs=([0-9a-f]{64}:[0-9a-f]{64})\Z")
TRAILER_PREFIX = b"\nrefs="


class FormalPartsError(ValueError):
    """A list of parts or a bibliography breaks a rule of the contract."""


def unpack(part) -> Tuple[str, object]:
    """The kind (``"text"`` or ``"ref"``) and the value of a part, in any form."""
    if isinstance(part, tuple):
        return part
    kind = part.WhichOneof("part")
    if kind is None:
        raise FormalPartsError("a part has no text and no ref")
    return kind, getattr(part, kind)


def parts_of(descriptor) -> Sequence:
    """The parts of a descriptor: its ``formal``, or the list itself."""
    return descriptor.formal if hasattr(descriptor, "formal") else descriptor


def normalize(parts: Iterable) -> List[Tuple[str, object]]:
    """The tuple form of ``parts`` in normal form: no empty text, no two texts in a row."""
    out: List[Tuple[str, object]] = []
    for part in parts:
        kind, value = unpack(part)
        if kind == TEXT:
            if not value:
                continue
            if out and out[-1][0] == TEXT:
                out[-1] = (TEXT, out[-1][1] + bytes(value))
                continue
            value = bytes(value)
        out.append((kind, value))
    return out


def to_parts(formal: bytes, is_document: bool = False) -> Tuple[List[Tuple[str, object]], List[str]]:
    """The parts of an authoring formal, and the ids that its references name.

    A reference part holds an index into the second result. It lists each id one time, in
    the order of the first use. The caller maps these ids to the indexes of its own
    bibliography.

    For a document, the parts are ``[text(the bytes before the trailer), ref(the stone)]``.
    The trailer is the last line ``refs=<id>``. A document with no trailer is one text part.
    For other formals, each id in the text is a reference. The text around it stays text.
    The result is in normal form.
    """
    formal = bytes(formal)
    if is_document:
        # Look at the end only: a document can be many megabytes.
        start = max(0, len(formal) - 256)
        m = TRAILER.search(formal, start)
        if m is None:
            return normalize([(TEXT, formal)]), []
        return normalize([(TEXT, formal[:m.start()]), (REF, 0)]), [m.group(1).decode()]
    ids: List[str] = []
    parts: List[Tuple[str, object]] = []
    last = 0
    for m in ID.finditer(formal):
        fid = m.group(0).decode()
        if fid not in ids:
            ids.append(fid)
        parts.append((TEXT, formal[last:m.start()]))
        parts.append((REF, ids.index(fid)))
        last = m.end()
    parts.append((TEXT, formal[last:]))
    return normalize(parts), ids


def authoring_id(formal: bytes) -> str:
    """The id of an authoring formal: ``<type>:<digest>``, with blake2b-256."""
    empty = hashlib.blake2b(b"", digest_size=32).hexdigest()
    return f"{empty}:{hashlib.blake2b(formal, digest_size=32).hexdigest()}"


def check_acyclic(bibliography: Sequence) -> None:
    """Raise ``FormalPartsError`` if the references of ``bibliography`` have a cycle.

    It checks the range of each index too. The search is iterative, so a deep graph does
    not break the stack of the interpreter.
    """
    size = len(bibliography)
    children: List[List[int]] = []
    for position, entry in enumerate(bibliography):
        kids = []
        for part in parts_of(entry):
            kind, value = unpack(part)
            if kind == REF:
                if value >= size:
                    raise FormalPartsError(
                        f"entry {position} has the ref {value}, and the bibliography has {size} entries")
                kids.append(value)
        children.append(kids)
    state = [0] * size  # 0 new, 1 on the path, 2 done
    for start in range(size):
        if state[start]:
            continue
        state[start] = 1
        stack = [(start, iter(children[start]))]
        while stack:
            node, it = stack[-1]
            for child in it:
                if state[child] == 1:
                    raise FormalPartsError(f"the references have a cycle at entry {child}")
                if state[child] == 0:
                    state[child] = 1
                    stack.append((child, iter(children[child])))
                    break
            else:
                state[node] = 2
                stack.pop()


def check_normal_form(descriptor) -> None:
    """Raise ``FormalPartsError`` if the parts are not in normal form."""
    previous_text = False
    for part in parts_of(descriptor):
        kind, value = unpack(part)
        if kind == TEXT:
            if not value:
                raise FormalPartsError("a text part is empty")
            if previous_text:
                raise FormalPartsError("two text parts are in a row")
            previous_text = True
        else:
            previous_text = False


def validate(parts_list: Iterable, bibliography: Sequence) -> None:
    """Validate the descriptors of an artifact (REASON 2.9).

    ``parts_list`` has the descriptors (or lists of parts) at the places of the artifact.
    ``bibliography`` is its bibliography. Each formal, in the places and in the
    bibliography, must be in normal form. Each reference must be an index in range. The
    graph of the references must have no cycle. Raises ``FormalPartsError``.
    """
    size = len(bibliography)
    for descriptor in list(parts_list) + list(bibliography):
        check_normal_form(descriptor)
        for part in parts_of(descriptor):
            kind, value = unpack(part)
            if kind == REF and value >= size:
                raise FormalPartsError(f"a ref is {value}, and the bibliography has {size} entries")
    check_acyclic(bibliography)


def equal(d1, b1: Sequence, d2, b2: Sequence) -> bool:
    """True if ``d1`` (in the bibliography ``b1``) and ``d2`` (in ``b2``) are equal.

    The parts have the same length, and part by part: text with text has equal bytes, and
    ref with ref names two equal descriptors. Any other pair is not equal. Tags and prose
    do not count. Each pair of descriptors is compared one time (a memory of the pairs), and
    the search is iterative. Both bibliographies must be valid (see ``validate``).
    """
    seen: Set[Tuple[int, int]] = set()
    todo: List[Tuple[Sequence, Sequence]] = [(parts_of(d1), parts_of(d2))]
    while todo:
        p1, p2 = todo.pop()
        if len(p1) != len(p2):
            return False
        for a, b in zip(p1, p2):
            ka, va = unpack(a)
            kb, vb = unpack(b)
            if ka != kb:
                return False
            if ka == TEXT:
                if bytes(va) != bytes(vb):
                    return False
                continue
            if (va, vb) in seen:
                continue
            if va >= len(b1) or vb >= len(b2):
                raise FormalPartsError("a ref is out of range of its bibliography")
            seen.add((va, vb))
            todo.append((parts_of(b1[va]), parts_of(b2[vb])))
    return True


def from_parts(
    parts: Iterable,
    bibliography: Sequence,
    *,
    document: bool = False,
    documents: FrozenSet[int] = frozenset(),
    check: bool = True,
) -> bytes:
    """The authoring formal of ``parts``: each reference becomes the id of the entry.

    The id of an entry is the id of its own authoring formal, so this works down the
    graph. ``document`` says that ``parts`` is a document: the reference then becomes the
    trailer ``refs=<id>``. ``documents`` has the indexes of the entries that are documents.
    The wire does not say what a document is, so the caller does. Raises
    ``FormalPartsError`` for a graph with a cycle or a ref out of range. ``check`` false
    skips the test of the whole graph: use it for a bibliography that is large or lazy (the
    files of the contract). A cycle then gives a ``KeyError``, so the caller must know it has none.
    """
    if check:
        check_acyclic(bibliography)
    ids: Dict[int, str] = {}

    def render(sequence, as_document: bool) -> bytes:
        out = []
        for part in sequence:
            kind, value = unpack(part)
            if kind == TEXT:
                out.append(bytes(value))
            elif as_document:
                out.append(TRAILER_PREFIX + ids[value].encode())
            else:
                out.append(ids[value].encode())
        return b"".join(out)

    top = list(parts_of(parts))
    for part in top:
        kind, value = unpack(part)
        if kind == REF and value >= len(bibliography):
            raise FormalPartsError(f"a ref is {value}, and the bibliography has {len(bibliography)} entries")
    # Post-order over the entries that the parts name, with an explicit stack.
    order: List[int] = []
    visited: Set[int] = set()
    for root in _ref_children(top):
        if root in visited:
            continue
        visited.add(root)
        path = [(root, iter(_ref_children(bibliography[root])))]
        while path:
            node, it = path[-1]
            for child in it:
                if child not in visited:
                    visited.add(child)
                    path.append((child, iter(_ref_children(bibliography[child]))))
                    break
            else:
                order.append(node)
                path.pop()
    for node in order:
        ids[node] = authoring_id(render(parts_of(bibliography[node]), node in documents))
    return render(parts_of(parts), document)


def _ref_children(descriptor) -> List[int]:
    return [value for kind, value in (unpack(p) for p in parts_of(descriptor)) if kind == REF]


_ALGORITHMS: Dict[str, Callable[[bytes], "hashlib._Hash"]] = {
    "blake2b-256": lambda data: hashlib.blake2b(data, digest_size=32),
    "sha256": lambda data: hashlib.sha256(data),
}


def local_hash(descriptor, bibliography: Sequence, algo: str = "blake2b-256",
               memo: Optional[Dict[int, bytes]] = None, *, check: bool = True) -> str:
    """A local hash of a descriptor, to index it. It is not a part of the contract.

    It hashes the parts, with each reference replaced by the local hash of the entry that
    it names. Two equal descriptors give the same hash, in any bibliography. Do not write
    it on the wire. ``memo`` (index to hash) lets a caller reuse the work for one
    bibliography. ``check`` false skips the test for a cycle: use it for a bibliography
    that the caller knows has none (the files of the contract), or one that it checked.
    """
    if algo not in _ALGORITHMS:
        raise FormalPartsError(f"unknown algorithm {algo!r}")
    make = _ALGORITHMS[algo]
    if check:
        check_acyclic(bibliography)
    hashes: Dict[int, bytes] = memo if memo is not None else {}

    def digest(sequence) -> bytes:
        h = make(b"")
        for part in sequence:
            kind, value = unpack(part)
            if kind == TEXT:
                value = bytes(value)
                h.update(b"T" + len(value).to_bytes(8, "big") + value)
            else:
                h.update(b"R" + hashes[value])
        return h.digest()

    roots = [v for k, v in (unpack(p) for p in parts_of(descriptor)) if k == REF]
    for root in roots:
        stack = [root]
        while stack:
            node = stack[-1]
            if node in hashes:
                stack.pop()
                continue
            try:
                entry = bibliography[node]
            except IndexError:
                raise FormalPartsError(
                    f"a ref is {node}, and the bibliography has {len(bibliography)} entries") from None
            waiting = [c for c in _ref_children(entry) if c not in hashes]
            if waiting:
                stack.extend(waiting)
            else:
                hashes[node] = digest(parts_of(entry))
                stack.pop()
    return digest(parts_of(descriptor)).hex()
