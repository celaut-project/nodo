"""A formal as a list of parts (``Descriptor.Part`` in ``contract/celaut.proto``).

On the wire, the formal of a ``celaut.Descriptor`` is a list of parts. A part is text or a
reference. A reference is an index into the bibliography of the artifact that holds the
descriptor. It holds no digest. This module has the helpers that need no file of the
contract: they work on parts and on a bibliography.

A part has two forms. The tuple form is ``("text", bytes)`` or ``("ref", int)``. The message
form is ``celaut.Descriptor.Part``. Each function here reads both. A descriptor is a
``celaut.Descriptor`` or a list of parts. A bibliography is a list of descriptors.

The authoring form of a formal is the text of a descriptor file. There, a reference is an
id ``<type>:<digest>``. ``to_parts`` and ``from_parts`` convert between the two forms.

The value of a text in the tuple form can be a ``Content``: a text that is not in memory.
``text_chunks``, ``equal``, ``local_hash``, ``encoded`` and ``parts_id`` read it in pieces.
"""
import collections
import hashlib
import re
import threading
from typing import Callable, Dict, Iterable, Iterator, List, Optional, Sequence, Set, Tuple

TEXT = "text"
REF = "ref"
ID = re.compile(rb"\b([0-9a-f]{64}):([0-9a-f]{64})\b")
# The end of a document in a descriptor file: the id of its stone, with no line of its
# own (rule 3.13). A reference has this fixed length.
STONE_REF = re.compile(rb"[0-9a-f]{64}:[0-9a-f]{64}")
REF_LENGTH = 129


# What the node calculated from texts that are not in memory, by the ``Content.key`` of each
# one: local hashes and comparisons. A key names the content, so an entry does not get old.
# A key holds digests of 32 bytes and a result is a digest or a bool, never a text, so the
# number of entries also limits the bytes.
_MEMO_SIZE = 4096
_memo: "collections.OrderedDict[tuple, object]" = collections.OrderedDict()
_memo_lock = threading.Lock()


def _remembered(key: Optional[tuple], texts: Iterable, calculate: Callable[[], object]):
    """``calculate()``, one time for each ``key``. A ``None`` key is not remembered. An error
    of ``calculate`` is not remembered. ``texts`` are the values that ``calculate`` reads:
    one that is not there now raises, also with a remembered result."""
    if key is None:
        return calculate()
    with _memo_lock:
        known = key in _memo
        if known:
            _memo.move_to_end(key)
            value = _memo[key]
    if known:
        for text in texts:
            if isinstance(text, Content):
                text.check()
        return value
    value = calculate()
    with _memo_lock:
        _memo[key] = value
        while len(_memo) > _MEMO_SIZE:
            _memo.popitem(last=False)
    return value


def clear_memo() -> None:
    """Forget what was calculated from the texts that are not in memory."""
    with _memo_lock:
        _memo.clear()


def _name(value) -> Optional[bytes]:
    """32 bytes that name the content of a text: a digest of its key, or of its bytes. None
    for a ``Content`` with no key."""
    if isinstance(value, Content):
        if value.key is None:
            return None
        named = repr((value.key, value.size)).encode()
        return hashlib.blake2b(named, digest_size=32, person=b"key").digest()
    return hashlib.blake2b(value, digest_size=32, person=b"text").digest()


class FormalPartsError(ValueError):
    """A list of parts or a bibliography breaks a rule of the contract."""


class Content:
    """The value of a text part that is not in memory (tuple form). ``size`` is its length.
    ``chunks`` gives the text in pieces, from the start at each call. ``key`` names the
    content: two values with the same key that is not None have the same content. ``block`` is
    the id of the bee-rpc block that holds the text, if one does."""
    size = 0
    key = None
    block = None

    def __len__(self) -> int:
        return self.size

    def chunks(self) -> Iterator[bytes]:
        raise NotImplementedError

    def check(self) -> None:
        """Raise the error of ``chunks`` for a text that is not there now. It reads no
        content. A caller that uses what it remembered about the text calls it."""

    def __bytes__(self) -> bytes:
        """The text in memory, for a reader that needs all of it."""
        return b"".join(self.chunks())


def _pieces(value) -> Iterator[bytes]:
    """The text ``value`` in pieces. A text in memory is one piece, and is not copied."""
    if isinstance(value, Content):
        yield from value.chunks()
    else:
        yield bytes(value)


def text_chunks(part) -> Iterator[bytes]:
    """The content of a text part, in any form, in pieces. Raises ``FormalPartsError`` for a
    reference."""
    kind, value = unpack(part)
    if kind != TEXT:
        raise FormalPartsError("a ref has no content")
    return _pieces(value)


def _same_text(a, b) -> bool:
    """True if two texts of the same length have the same content."""
    if not isinstance(a, Content) and not isinstance(b, Content):
        return bytes(a) == bytes(b)
    if isinstance(a, Content) and isinstance(b, Content) and a.key is not None and a.key == b.key:
        return True
    left, right = _name(a), _name(b)
    key = None if left is None or right is None else ("same", left, right)
    return _remembered(key, (a, b), lambda: _compare(a, b))


def _compare(a, b) -> bool:
    """``_same_text`` with a read of the two texts."""
    # The two sides can cut the text at different places.
    left, right = filter(len, _pieces(a)), filter(len, _pieces(b))
    x = y = memoryview(b"")
    while True:
        x = x or memoryview(next(left, b""))
        y = y or memoryview(next(right, b""))
        n = min(len(x), len(y))
        if not n:
            return not x and not y
        if bytes(x[:n]) != bytes(y[:n]):
            return False
        x, y = x[n:], y[n:]


def unpack(part) -> Tuple[str, object]:
    """The kind (``"text"`` or ``"ref"``) and the value of a part, in any form."""
    if isinstance(part, tuple):
        return part
    kind = part.WhichOneof("part")
    if kind is None:
        raise FormalPartsError("a part has no text and no ref")
    return kind, getattr(part, kind)


def parts_of(descriptor) -> Sequence:
    """The parts of a descriptor: its ``parts``, or the list itself."""
    return descriptor.parts if hasattr(descriptor, "parts") else descriptor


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

    For a document, the parts are ``[text(the bytes before the stone), ref(the stone)]``.
    The stone is the id at the end, read by its fixed length (rule 3.13). A document that
    does not end with an id is one text part.
    For other formals, each id in the text is a reference. The text around it stays text.
    The result is in normal form.
    """
    formal = bytes(formal)
    if is_document:
        # Look at the end only: a document can be many megabytes.
        stone = formal[-REF_LENGTH:]
        if len(formal) < REF_LENGTH or not STONE_REF.fullmatch(stone):
            return normalize([(TEXT, formal)]), []
        return normalize([(TEXT, formal[:-REF_LENGTH]), (REF, 0)]), [stone.decode()]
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
    return parts_id([(TEXT, formal)], {})


def parts_id(descriptor, ids: Dict[int, str]) -> str:
    """The id of the authoring formal of a descriptor (``authoring_id``).

    ``ids`` has the id of each entry that its references name (``entry_ids``). It hashes
    part by part, and does not make a copy of the text: a document can be many megabytes.
    """
    empty = hashlib.blake2b(b"", digest_size=32).hexdigest()
    h = hashlib.blake2b(digest_size=32)
    for part in parts_of(descriptor):
        kind, value = unpack(part)
        for piece in _pieces(value) if kind == TEXT else (ids[value].encode(),):
            h.update(piece)
    return f"{empty}:{h.hexdigest()}"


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
    bibliography, must have one part or more and be in normal form. Each reference must be
    an index in range. The graph of the references must have no cycle. Raises ``FormalPartsError``.
    """
    size = len(bibliography)
    for descriptor in list(parts_list) + list(bibliography):
        check_descriptor(descriptor, size)
    check_acyclic(bibliography)


def check_descriptor(descriptor, size: int) -> None:
    """Raise ``FormalPartsError`` if a descriptor has no part, is not in normal form, or
    has a ref that is not an index of a bibliography of ``size`` entries."""
    if not len(parts_of(descriptor)):
        raise FormalPartsError("a descriptor has no part")
    check_normal_form(descriptor)
    for part in parts_of(descriptor):
        kind, value = unpack(part)
        if kind == REF and value >= size:
            raise FormalPartsError(f"a ref is {value}, and the bibliography has {size} entries")


def equal(d1, b1: Sequence, d2, b2: Sequence) -> bool:
    """True if ``d1`` (in the bibliography ``b1``) and ``d2`` (in ``b2``) are equal.

    The parts have the same length, and part by part: text with text has equal bytes, and
    ref with ref names two equal descriptors. Any other pair is not equal. For each pair of
    descriptors, the count, the kinds and the lengths of the texts are compared before the
    content of a text is read. Each pair of descriptors is compared one time (a memory of the
    pairs), and the search is iterative. Both bibliographies must be valid (see ``validate``).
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
            if ka != kb or ka == TEXT and len(va) != len(vb):
                return False
        # A second loop: the values of the first one are not held, a text can be large.
        for a, b in zip(p1, p2):
            ka, va = unpack(a)
            _, vb = unpack(b)
            if ka == TEXT:
                if not _same_text(va, vb):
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
    check: bool = True,
) -> bytes:
    """The authoring formal of ``parts``: each reference becomes the id of the entry.

    The id of an entry is the id of its own authoring formal, so this works down the
    graph. A document is written in the same way: its bytes, then the id of its stone
    (rule 3.13), so the wire does not need to say what a document is. Raises
    ``FormalPartsError`` for a graph with a cycle or a ref out of range. ``check`` false
    skips the test of the whole graph: use it for a bibliography that is large or lazy (the
    files of the contract). A cycle then gives a ``KeyError``, so the caller must know it has none.
    """
    if check:
        check_acyclic(bibliography)
    ids: Dict[int, str] = {}
    entry_ids(parts, bibliography, ids)
    out = []
    for part in parts_of(parts):
        kind, value = unpack(part)
        out.append(bytes(value) if kind == TEXT else ids[value].encode())
    return b"".join(out)


def entry_ids(descriptor, bibliography: Sequence, ids: Dict[int, str]) -> None:
    """Add to ``ids`` the authoring id of each entry that ``descriptor`` reaches.

    An entry that is in ``ids`` is not read, so the caller can use one ``ids`` for all the
    descriptors of one bibliography. The bibliography must have no cycle
    (``check_acyclic``). Raises ``FormalPartsError`` for a ref out of range.
    """
    roots = _ref_children(descriptor)
    for root in roots:
        if root >= len(bibliography):
            raise FormalPartsError(f"a ref is {root}, and the bibliography has {len(bibliography)} entries")
    # Post-order over the entries that the parts name, with an explicit stack.
    order: List[int] = []
    visited: Set[int] = set(ids)
    for root in roots:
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
        ids[node] = parts_id(bibliography[node], ids)


def _ref_children(descriptor) -> List[int]:
    return [value for kind, value in (unpack(p) for p in parts_of(descriptor)) if kind == REF]


# The length of a local hash in the encoded form, with either algorithm.
HASH_LENGTH = 32


def encoded(parts, hashes) -> Iterator[bytes]:
    """The pieces of ``encode(parts, hashes)``, in order. A text in memory is one piece and is
    not copied: a caller that hashes or writes does not make a second copy of a large text.
    A ``Content`` comes in its own pieces."""
    for part in parts_of(parts):
        kind, value = unpack(part)
        if kind == TEXT:
            yield b"T" + len(value).to_bytes(8, "big")
            yield from _pieces(value)
        else:
            yield b"R"
            yield hashes[value]


def encode(parts, hashes) -> bytes:
    """The bytes that ``local_hash`` hashes, and the content of a file of the descriptor
    store. For each part, in order: ``T``, the length (8 bytes, big endian) and the bytes
    of a text; or ``R`` and the local hash (32 bytes) of the entry that a reference names.
    ``hashes[value]`` is the hash of the entry of the reference ``value``."""
    return b"".join(encoded(parts, hashes))


def decode(data: bytes) -> Tuple[List[Tuple[str, object]], List[bytes]]:
    """``(parts, hashes)`` of which ``encode`` makes ``data``. The references are numbered
    in the order of their use: the reference ``i`` has the hash ``hashes[i]``. Raises
    ``FormalPartsError`` for other bytes."""
    view = memoryview(data)
    parts: List[Tuple[str, object]] = []
    hashes: List[bytes] = []
    at = 0

    def take(length: int) -> memoryview:
        nonlocal at
        if length > len(view) - at:
            raise FormalPartsError("the encoded descriptor is too short")
        at += length
        return view[at - length:at]

    while at < len(view):
        mark = take(1)
        if mark == b"T":
            parts.append((TEXT, bytes(take(int.from_bytes(take(8), "big")))))
        elif mark == b"R":
            parts.append((REF, len(hashes)))
            hashes.append(bytes(take(HASH_LENGTH)))
        else:
            raise FormalPartsError("the encoded descriptor has an unknown kind of part")
    return parts, hashes


def scan(f) -> Iterator[Tuple[str, int, int]]:
    """``(kind, offset, length)`` of the value of each part of ``encode`` in the binary file
    ``f``. It reads the marks and the lengths only, so no text is in memory. Raises
    ``FormalPartsError`` for other bytes."""
    end = f.seek(0, 2)
    at = 0
    while at < end:
        f.seek(at)
        mark = f.read(1)
        if mark == b"T":
            field = f.read(8)
            if len(field) != 8:
                raise FormalPartsError("the encoded descriptor is too short")
            kind, offset, length = TEXT, at + 9, int.from_bytes(field, "big")
        elif mark == b"R":
            kind, offset, length = REF, at + 1, HASH_LENGTH
        else:
            raise FormalPartsError("the encoded descriptor has an unknown kind of part")
        if length > end - offset:
            raise FormalPartsError("the encoded descriptor is too short")
        yield kind, offset, length
        at = offset + length


_ALGORITHMS: Dict[str, Callable[[bytes], "hashlib._Hash"]] = {
    "blake2b-256": lambda data: hashlib.blake2b(data, digest_size=32),
    "sha256": lambda data: hashlib.sha256(data),
}


def local_hash(descriptor, bibliography: Sequence, algo: str = "blake2b-256",
               memo: Optional[Dict[int, bytes]] = None, *, check: bool = True) -> str:
    """A local hash of a descriptor, to index it. It is not a part of the contract.

    It hashes ``encode(parts, hashes)``: the parts, with each reference replaced by the
    local hash of the entry that it names. Two equal descriptors give the same hash, in any bibliography. Do not write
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
        def calculate() -> bytes:
            h = make(b"")
            for piece in encoded(sequence, hashes):
                h.update(piece)
            return h.digest()

        # Remember it only for a text that is not in memory: a read of that text is slow.
        # A ``Content`` is only in the tuple form. Do not keep a list of unpacked parts: it
        # would hold a second copy of each text of a message.
        parts = parts_of(sequence)
        if not any(isinstance(part, tuple) and isinstance(part[1], Content) for part in parts):
            return calculate()
        key, texts = hashlib.blake2b(digest_size=32), []
        for part in parts:
            kind, value = unpack(part)
            name = hashes[value] if kind == REF else _name(value)
            if name is None:
                return calculate()
            key.update(kind.encode())  # With ``algo``, the kind gives the length of the name.
            key.update(name)
            if isinstance(value, Content):
                texts.append(value)
        return _remembered(("hash", algo, key.digest()), texts, calculate)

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
