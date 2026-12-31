"""Descriptors by reference: the database never holds the bytes of a bibliography (#777).

A ``Signed`` carries the descriptors of its formals in ``Signed.Body.bibliography``, with
their documents. Before a node writes a ``Signed`` in the database, :func:`compact` puts a
reference in place of each entry. :func:`expand` puts the entry back, with the exact bytes
that the signer signed. Both take the serialized message of a column, and find each
bibliography in it at any depth. A reader that must not hold the texts in memory uses
:func:`expanded_chunks`, :func:`open_stored` or :func:`stored_instance`.

**Key.** The local hash of the descriptor (``formal_parts.local_hash``), in hexadecimal. It
is the hash of the parts, with each reference replaced by the key of the entry that it
names. It is the key that the node compares and indexes descriptors with, and it does not
depend on the bibliography.

**Where the bytes are.** A descriptor of ``contract/descriptors/`` is read from there. Any
other one is a file of ``${main.STORAGE}/descriptors/``, named by its key. The content is
``formal_parts.encode``: the bytes that the key is the hash of, so a read checks a file
with no other file.

**The stored form** is the same protobuf message. Each entry of a bibliography is a stub:
an empty text part (the mark of a stub), a text part with the key, and the reference parts
of the descriptor, which keep its indexes in this bibliography. A valid descriptor has no
empty text part, so the mark is exact.
"""
from __future__ import annotations

import bisect
import hashlib
import os
import re
import time
import uuid
from typing import Callable, Dict, Iterable, Iterator, List, NamedTuple, Optional, Set, Union

from protos import celaut_pb2 as celaut
from src.utils import descriptor_block_index, descriptor_file, formal_parts, received_signed
from src.utils.config import ConfigManager
from src.utils.formal_parts import FormalPartsError, parts_of

FOLDER = "descriptors"
# A file of the store that no row names is kept for this long: a writer makes the file
# before it writes the row.
GARBAGE_AGE_SECONDS = 60 * 60


class DescriptorStoreError(ValueError):
    """A message cannot be stored by reference, or cannot be read back."""


class DescriptorStoreFull(DescriptorStoreError):
    """A new descriptor does not fit in ``main.MAX_DESCRIPTOR_STORE_SIZE``
    (src/utils/descriptor_limit.py)."""


def full_in(error: BaseException) -> Optional[DescriptorStoreFull]:
    """The :class:`DescriptorStoreFull` that caused ``error``, or None."""
    seen: Set[int] = set()
    while error is not None and id(error) not in seen:
        if isinstance(error, DescriptorStoreFull):
            return error
        seen.add(id(error))
        error = error.__cause__ or error.__context__
    return None


class MissingDescriptor(DescriptorStoreError):
    """A key has no file, or its file does not have that hash."""


def store_dir() -> str:
    return os.path.join(ConfigManager().get("STORAGE"), FOLDER)


def files() -> List[str]:
    """The path of each complete descriptor of the store, sorted. Raises ``OSError`` if the
    folder is there and cannot be read."""
    folder = store_dir()
    try:
        names = os.listdir(folder)
    except FileNotFoundError:
        return []
    return [os.path.join(folder, name) for name in sorted(names) if _is_key(name.encode())]


# -- One descriptor -------------------------------------------------------------------------

def _ref_parts(descriptor):
    return [p for p in parts_of(descriptor) if p.WhichOneof("part") == "ref"]


def _contract() -> dict:
    """``{key: index}`` of the descriptors of ``contract/descriptors/``. The node
    calculates the keys one time."""
    return descriptor_file._catalog_hashes()[1]


def _has_hash(path: str, key: str) -> bool:
    """True if the file at ``path`` is there and its content has the hash ``key``."""
    digest = hashlib.blake2b(digest_size=formal_parts.HASH_LENGTH)
    try:
        with open(path, "rb") as f:
            for piece in iter(lambda: f.read(1 << 20), b""):
                digest.update(piece)
    except FileNotFoundError:
        return False
    return digest.hexdigest() == key


def _put(key: str, descriptor, hashes) -> None:
    """Write the file of ``descriptor``, whose key is ``key``, if it needs one. ``hashes``
    has the hash of each entry that it names, by its index."""
    if key in _contract():
        return
    path = os.path.join(store_dir(), key)
    if _has_hash(path, key):
        os.utime(path)  # A row is about to name it: the garbage collection must wait.
        return
    os.makedirs(store_dir(), exist_ok=True)
    staging = f"{path}.tmp-{uuid.uuid4().hex}"
    try:
        with open(staging, "wb") as f:
            for piece in formal_parts.encoded(descriptor, hashes):
                f.write(piece)
        os.replace(staging, path)
    finally:
        if os.path.exists(staging):
            os.remove(staging)
    descriptor_block_index.add_file(path)


def _put_all(entries, hashes, only_check: bool = False) -> None:
    """``_put`` of each entry of ``hashes``, in its order. With a limit, all the new files
    fit, or none is written (:class:`DescriptorStoreFull`). ``only_check`` writes none."""
    # Here, not above: descriptor_limit imports this module.
    from src.utils import descriptor_limit

    if all(digest.hex() in _contract() for digest in hashes.values()):
        return  # No file to write. A signature that a transaction stores is such a case.

    def missing() -> int:
        sizes = {}
        for i in hashes:
            key = hashes[i].hex()
            if key in sizes or key in _contract():
                continue
            path = os.path.join(store_dir(), key)
            if _has_hash(path, key):
                os.utime(path)
            else:
                sizes[key] = sum(map(len, formal_parts.encoded(entries[i], hashes)))
        return sum(sizes.values())

    def write() -> None:
        for i in hashes:  # Each entry is after the entries that it names.
            _put(hashes[i].hex(), entries[i], hashes)

    descriptor_limit.admit(missing, (lambda: None) if only_check else write)


def _get(key: str):
    """The descriptor of ``key``. The indexes of its references have no meaning."""
    index = _contract().get(key)
    if index is not None:
        out = celaut.Descriptor()
        out.CopyFrom(descriptor_file.catalog_view()[index])
        return out
    try:
        with open(os.path.join(store_dir(), key), "rb") as f:
            data = f.read()
    except FileNotFoundError:
        data = None
    if data is None or hashlib.blake2b(data, digest_size=formal_parts.HASH_LENGTH).hexdigest() != key:
        raise MissingDescriptor(f"no file of this node has the descriptor {key}")
    out = celaut.Descriptor()
    for kind, value in formal_parts.decode(data)[0]:
        setattr(parts_of(out).add(), kind, value)
    return out


def _is_key(text: bytes) -> bool:
    return re.fullmatch(rb"[0-9a-f]{64}", text) is not None


def _is_stub(descriptor) -> bool:
    """A stub starts with an empty text part, then a text part with a key. No valid
    descriptor has an empty text part (it is not in normal form), so a stored entry cannot
    be a stub by accident. The format of the key is checked before it names a file."""
    parts = parts_of(descriptor)
    return (len(parts) > 1
            and parts[0].WhichOneof("part") == "text" and not parts[0].text
            and parts[1].WhichOneof("part") == "text" and _is_key(parts[1].text))


def _stub(descriptor, key: str):
    """The empty text part that marks a stub, the key as a text part, and the reference
    parts of ``descriptor``."""
    out = celaut.Descriptor()
    parts_of(out).add().text = b""
    parts_of(out).add().text = key.encode()
    for kind, value in map(formal_parts.unpack, parts_of(descriptor)):
        if kind == formal_parts.REF:
            parts_of(out).add().ref = value
    return out


def _compact_bibliography(entries) -> bool:
    """Put a stub in place of each entry, after its file is in the store. A file is written
    after the files of the descriptors that it names."""
    if not entries:
        return False
    stubs = _store_entries(entries)
    del entries[:]
    entries.extend(stubs)
    return True


def _hashes(entries) -> dict:
    """The hash of each entry, by its index. Each entry is after the entries that it names."""
    formal_parts.check_acyclic(entries)  # A cycle or a ref out of range has no hash.
    hashes: dict = {}
    for i in range(len(entries)):
        formal_parts.local_hash([(formal_parts.REF, i)], entries, memo=hashes, check=False)
    return hashes


def check_room(entries) -> None:
    """Raise :class:`DescriptorStoreFull` if the files of ``entries`` that are not in the
    store do not fit. It writes no file. It can remove what nothing needs, as a write does."""
    _put_all(entries, _hashes(entries), only_check=True)


def _store_entries(entries) -> list:
    """Put the file of each entry in the store. Returns the stub of each one."""
    hashes = _hashes(entries)
    _put_all(entries, hashes)
    return [_stub(entry, hashes[i].hex()) for i, entry in enumerate(entries)]


def _restore(stub):
    if not _is_stub(stub):
        return stub  # Not a stub: an entry that was never compacted.
    key = parts_of(stub)[1].text.decode()
    out = _get(key)
    parts, indexes = _ref_parts(out), [p.ref for p in _ref_parts(stub)]
    if len(parts) != len(indexes):
        raise DescriptorStoreError(f"the stored indexes do not fit the descriptor {key}")
    for part, index in zip(parts, indexes):
        part.ref = index
    return out


def _expand_bibliography(entries) -> bool:
    new = [_restore(entry) for entry in entries]
    if all(a.SerializeToString() == b.SerializeToString() for a, b in zip(entries, new)):
        return False
    del entries[:]
    entries.extend(new)
    return True


# The size of a mark: a random prefix and a number.
_MARK = 16


class _Marked:
    """A visit that puts each entry back as ``_expand_bibliography`` does, with a short mark
    in place of each text that stays in its file. ``texts`` has the content of each mark.
    No text of a peer is a mark: a peer cannot know the random prefix."""

    def __init__(self):
        self.prefix = os.urandom(_MARK // 2)
        self.texts: Dict[bytes, formal_parts.Content] = {}

    def __call__(self, entries) -> bool:
        return self.put_back(entries, lazy_bibliography(entries))

    def put_back(self, entries, lazy: list) -> bool:
        """``lazy`` is ``lazy_bibliography(entries)``."""
        new = [self._entry(entry) if isinstance(entry, list) else entry for entry in lazy]
        if all(a.SerializeToString() == b.SerializeToString() for a, b in zip(entries, new)):
            return False
        del entries[:]
        entries.extend(new)
        return True

    def _entry(self, parts: list):
        out = celaut.Descriptor()
        for kind, value in parts:
            if isinstance(value, formal_parts.Content):
                mark = self.prefix + len(self.texts).to_bytes(_MARK - len(self.prefix), "big")
                self.texts[mark], value = value, mark
            setattr(parts_of(out).add(), kind, value)
        return out


# -- The messages that hold a Signed --------------------------------------------------------

# What a walk does with each bibliography: ``_compact_bibliography``,
# ``_expand_bibliography``, a :class:`_Marked` or a :class:`_Keys`. It returns True if it
# changed the entries.
Visit = Callable[[object], bool]


class _Keys:
    """A visit that changes nothing and collects the key of each stub."""

    def __init__(self):
        self.found: Set[str] = set()

    def __call__(self, entries) -> bool:
        self.found.update(parts_of(e)[1].text.decode() for e in entries if _is_stub(e))
        return False


def _nested(data: bytes, cls, visit: Visit, strict: bool = False):
    """The new bytes of a field that holds a serialized ``cls``, or None if no change.
    ``strict``: bytes that are not a ``cls`` raise, because their keys are not known."""
    try:
        message = cls.FromString(data)
    except Exception as e:
        if strict:
            raise DescriptorStoreError(f"a stored value is not a {cls.__name__}") from e
        return None
    return message.SerializeToString() if _walk(message, visit) else None


# The types of the content of a body that can hold a Signed.
_WITH_SIGNED_CONTENT = (celaut.BalanceStatement, celaut.ReputationProof)


def _walk_content(body, visit: Visit, bibliography) -> bool:
    """Walk the content of a body, if its type can hold a ``Signed``. The type is read from
    the context, so ``bibliography``, the one of ``body``, must hold its descriptors. A
    :class:`_Keys` reads a stored body, whose bibliography holds stubs: it needs no file of
    the store, and reads the content as each of the types."""
    from src.identity import schemas

    changed = False
    for cls in _WITH_SIGNED_CONTENT:
        if (isinstance(visit, _Keys)
                or schemas.is_schema_of(body.context, cls.DESCRIPTOR.full_name, bibliography)):
            new = _nested(body.content, cls, visit)
            if new is not None:
                body.content = new
                changed = True
    return changed


def _walk(message, visit: Visit) -> bool:
    """Visit each bibliography in ``message``, at any depth. True if one changed."""
    changed = False
    if isinstance(message, celaut.Signed):
        new = _nested(message.body, celaut.Signed.Body, visit,
                      strict=isinstance(visit, _Keys))
        if new is not None:
            message.body = new
            changed = True
    elif isinstance(message, celaut.Signed.Body):
        if visit is _expand_bibliography:  # The content is read with the descriptors.
            changed = visit(message.bibliography)
            changed |= _walk_content(message, visit, message.bibliography)
        elif isinstance(visit, _Marked):  # The same, with the texts in their files.
            lazy = lazy_bibliography(message.bibliography)
            changed = visit.put_back(message.bibliography, lazy)
            changed |= _walk_content(message, visit, lazy)
        else:
            changed = _walk_content(message, visit, message.bibliography)
            changed |= visit(message.bibliography)
    elif isinstance(message, celaut.ReputationProof):
        for opinion in message.opinions:
            # A fault report holds a FaultEvidence. Other content has no evidence.
            new = _nested(opinion.content, celaut.FaultEvidence, visit)
            if new is not None:
                opinion.content = new
                changed = True
    else:
        if isinstance(message, celaut.BalanceStatement):
            nested = message.receipts
        elif isinstance(message, celaut.FaultEvidence):
            nested = message.evidence
        elif isinstance(message, celaut.ServiceInstance):
            nested = [message.receipt] if message.HasField("receipt") else []
            changed = visit(message.bibliography)
        else:
            nested = []
        for signed in nested:
            changed |= _walk(signed, visit)
    return changed


def _convert(data: bytes, cls, visit: Visit) -> bytes:
    new = _nested(data, cls, visit)
    return data if new is None else new


def compact(data: bytes, cls=celaut.Signed) -> bytes:
    """The bytes to store for ``data``, a serialized ``cls``: a stub in place of each
    entry of each bibliography. The files are in the store when this returns. Bytes with no
    bibliography come back as they are.

    Raises :class:`DescriptorStoreError` if a bibliography has a cycle, a ref out of range
    or a part with no value (its entries have no key), or if :func:`expand` would not give
    ``data`` again (an encoding that is not the one of this library): the signature would
    not verify.
    """
    data = bytes(data)
    try:
        stored = _convert(data, cls, _compact_bibliography)
    except FormalPartsError as e:
        raise DescriptorStoreError(f"a {cls.__name__} cannot be stored by reference: {e}") from e
    if stored != data and expand(stored, cls) != data:
        raise DescriptorStoreError(
            f"a {cls.__name__} with this encoding cannot be stored by reference")
    return stored


def compact_blocked(blocked) -> bytes:
    """``compact`` of a ``descriptor_blocks.BlockedMessage``, with no big text in memory."""
    message = type(blocked.message)()
    message.CopyFrom(blocked.message)
    del message.bibliography[:]
    rest = compact(message.SerializeToString(), type(message))  # The receipt, for example.
    try:
        stubs = _store_entries(blocked.lazy_bibliography())
    except FormalPartsError as e:
        raise DescriptorStoreError(
            f"a {type(message).__name__} cannot be stored by reference: {e}") from e
    out = type(message).FromString(rest)
    out.bibliography.extend(stubs)
    return out.SerializeToString()


def compact_received(received) -> bytes:
    """``compact`` of the ``Signed`` of a ``received_signed.ReceivedSigned``, with no big
    text in memory. The result and the refusals are the same.

    ``compact`` expands its result to compare it with its input. Here the input is in the
    canonical form if the body with its marks is, and :func:`expand` gives an entry again
    if the entry holds only its parts.
    """
    from src.identity import schemas

    parsed = received.parsed()
    # A content that can hold a Signed, and a body with no bibliography, need no such care.
    if (parsed is None or not parsed.bibliography
            or any(schemas.is_schema_of(parsed.body.context, cls.DESCRIPTOR.full_name,
                                        parsed.bibliography)
                   for cls in _WITH_SIGNED_CONTENT)):
        return compact(received.message().SerializeToString())
    try:
        stubs = _store_entries(parsed.bibliography)
    except FormalPartsError as e:
        raise DescriptorStoreError(f"a Signed cannot be stored by reference: {e}") from e
    if (parsed.body.SerializeToString() != parsed.light
            or not all(map(_only_parts, parsed.body.bibliography))):
        raise DescriptorStoreError("a Signed with this encoding cannot be stored by reference")
    body = celaut.Signed.Body()
    body.CopyFrom(parsed.body)
    del body.bibliography[:]
    body.bibliography.extend(stubs)
    return received.envelope(body.SerializeToString()).SerializeToString()


def _only_parts(entry) -> bool:
    """True if ``entry`` has no bytes other than the ones of its parts."""
    rebuilt = celaut.Descriptor()
    for part in parts_of(entry):
        kind, value = formal_parts.unpack(part)
        setattr(parts_of(rebuilt).add(), kind, value)
    return rebuilt.SerializeToString() == entry.SerializeToString()


# -- A reader that does not expand -------------------------------------------------------------

# A text of this size or more stays in its file.
MIN_FILE_TEXT = 64 * 1024


class _StoreText(formal_parts.Content):
    """A text in a file of the store."""

    def __init__(self, path: str, offset: int, length: int, key: str):
        self._path, self._offset, self.size = path, offset, length
        self.key = ("store", key, offset)  # The key of the file is the hash of its bytes.

    def check(self) -> None:
        os.stat(self._path)

    def chunks(self) -> Iterator[bytes]:
        try:
            f = open(self._path, "rb")
        except FileNotFoundError as e:
            raise MissingDescriptor(f"the file {self._path} is not there") from e
        with f:
            f.seek(self._offset)
            left = self.size
            while left:
                piece = f.read(min(left, 1 << 20))
                if not piece:
                    raise MissingDescriptor(f"the file {self._path} became shorter")
                left -= len(piece)
                yield piece


def _lazy_parts(key: str) -> list:
    """The parts of the descriptor of ``key``, in tuple form. A big text is a ``Content``.
    The indexes of the references have no meaning."""
    index = _contract().get(key)
    if index is not None:
        source = descriptor_file.catalog_view().streamed()[index]
        return [formal_parts.unpack(part) for part in parts_of(source)]
    path = os.path.join(store_dir(), key)
    if not _has_hash(path, key):
        raise MissingDescriptor(f"no file of this node has the descriptor {key}")
    out = []
    with open(path, "rb") as f:
        for kind, offset, length in list(formal_parts.scan(f)):
            if kind == formal_parts.TEXT and length >= MIN_FILE_TEXT:
                out.append((kind, _StoreText(path, offset, length, key)))
                continue
            f.seek(offset)
            value = f.read(length)
            out.append((kind, 0 if kind == formal_parts.REF else value))
    return out


def _lazy(entry):
    if not _is_stub(entry):
        return entry
    key = parts_of(entry)[1].text.decode()
    parts = _lazy_parts(key)
    refs = [part.ref for part in _ref_parts(entry)]
    if len(refs) != sum(kind == formal_parts.REF for kind, _ in parts):
        raise DescriptorStoreError(f"the stored indexes do not fit the descriptor {key}")
    indexes = iter(refs)
    parts = [(kind, next(indexes) if kind == formal_parts.REF else value)
             for kind, value in parts]
    if any(isinstance(value, formal_parts.Content) for _, value in parts):
        return parts
    out = celaut.Descriptor()
    for kind, value in parts:
        setattr(parts_of(out).add(), kind, value)
    return out


def lazy_bibliography(entries) -> list:
    """The bibliography of a stored body, for a reader that compares or hashes descriptors.
    A big text stays in its file: its entry is a list of parts, as in
    ``descriptor_blocks.stored_bibliography``. Each other entry is a message. An entry that
    is not a stub stays as it is. Raises :class:`MissingDescriptor` as :func:`expand` does."""
    return [_lazy(entry) for entry in entries]


def expand(stored: bytes, cls=celaut.Signed) -> bytes:
    """The bytes of which :func:`compact` made ``stored``. Raises
    :class:`MissingDescriptor` if a descriptor is not on this node."""
    try:
        return _convert(bytes(stored), cls, _expand_bibliography)
    except FormalPartsError as e:
        raise DescriptorStoreError(f"a stored {cls.__name__} cannot be read: {e}") from e


def _splice(data: memoryview, start: int, end: int, marks: List[int], texts: dict) -> tuple:
    """``(pieces, length)`` of the message ``data[start:end]`` with the content of each mark
    of ``texts`` in its place, and the lengths of the fields that hold it. ``marks`` has the
    position of each mark in ``data``, sorted. ``data`` is an output of the protobuf library."""
    pieces: list = []
    length, kept, at = 0, start, start
    while at < end:
        tag, value = received_signed._varint(data, at, end)
        wire = tag & 7
        if wire == 2:
            size, value = received_signed._varint(data, value, end)
            after = value + size
            first = bisect.bisect_left(marks, value)
            if first < len(marks) and marks[first] < after:
                content = (texts.get(bytes(data[value:after]))
                           if marks[first] == value and size == _MARK else None)
                if content is None:
                    inner, size = _splice(data, value, after, marks, texts)
                else:
                    inner, size = [content], content.size
                header = received_signed._encode(tag) + received_signed._encode(size)
                pieces += [data[kept:at], header, *inner]
                length += at - kept + len(header) + size
                kept = after
        elif wire == 0:
            after = received_signed._varint(data, value, end, limit=10)[1]
        else:
            after = value + (8 if wire == 1 else 4)
        at = after
    pieces.append(data[kept:end])
    return pieces, length + end - kept


def _chunks(pieces: list) -> Iterator[bytes]:
    for piece in pieces:
        if isinstance(piece, formal_parts.Content):
            yield from piece.chunks()
        elif len(piece):
            yield bytes(piece)


def expanded_chunks(stored: bytes, cls=celaut.Signed) -> Iterator[bytes]:
    """The bytes of :func:`expand`, in pieces, with no big text in memory. Raises as
    :func:`expand` does, before it gives a piece."""
    visit = _Marked()
    try:
        light = _convert(bytes(stored), cls, visit)
    except FormalPartsError as e:
        raise DescriptorStoreError(f"a stored {cls.__name__} cannot be read: {e}") from e
    marks, at = [], light.find(visit.prefix)
    while at >= 0:
        marks.append(at)
        at = light.find(visit.prefix, at + _MARK)
    if not marks:
        return iter((light,))
    return _chunks(_splice(memoryview(light), 0, len(light), marks, visit.texts)[0])


def open_stored(stored: bytes) -> Union[received_signed.ReceivedSigned, celaut.Signed]:
    """The ``Signed`` of which :func:`compact` made ``stored``, with its big texts in a file
    (``received_signed``). Raises as :func:`expand` does, and ``DecodeError`` for bytes that
    are not a ``Signed``."""
    return received_signed.from_chunks(expanded_chunks(stored))


class StoredInstance(NamedTuple):
    """A stored ``ServiceInstance``. Read the descriptors of ``instance`` in
    ``bibliography`` (:func:`lazy_bibliography`)."""
    instance: celaut.Instance
    bibliography: list


def stored_instance(stored: bytes) -> StoredInstance:
    """``stored`` is a stored ``ServiceInstance``. Raises ``DecodeError`` for other bytes and
    :class:`MissingDescriptor` if a descriptor is not on this node. The receipt is not read."""
    message = celaut.ServiceInstance.FromString(bytes(stored or b""))
    return StoredInstance(message.instance, lazy_bibliography(message.bibliography))


# -- The old form ---------------------------------------------------------------------------

# Before #803, the key was ``<type>:<digest>`` of the bytes of the descriptor. This is a stub
# of that form in a serialized message: the two text parts, and the lengths of protobuf.
_OLD_STUB = re.compile(rb"\n\x02\n\x00\n\x84\x01\n\x81\x01[0-9a-f]{64}:[0-9a-f]{64}")
# A stub in a serialized message, the same parts with one hash.
_STUB = re.compile(rb"\n\x02\n\x00\n\x42\n\x40[0-9a-f]{64}")


def has_old_stub(stored: bytes) -> bool:
    """True if the stored bytes have a stub of the form before #803, at any depth. No code
    reads that form: the node deletes what has it."""
    return _OLD_STUB.search(bytes(stored)) is not None


def remove_old_files() -> int:
    """Delete the files of the store of the form before #803, whose names have a ``:``.
    Returns how many."""
    folder, removed = store_dir(), 0
    if os.path.isdir(folder):
        for name in os.listdir(folder):
            if ":" in name:
                os.remove(os.path.join(folder, name))
                removed += 1
    return removed


# -- Garbage --------------------------------------------------------------------------------

def references_in(stored: bytes, cls=celaut.Signed) -> Set[str]:
    """The key of each stub of ``stored``, a stored ``cls``, at any depth. It needs no file
    of the store. Raises :class:`DescriptorStoreError` for bytes that are not a ``cls``, or
    that hold a ``Signed`` with a body that cannot be read."""
    keys = _Keys()
    _nested(bytes(stored), cls, keys, strict=True)
    return keys.found


def has_stub(stored: bytes) -> bool:
    """True if the bytes have a stub, at any depth, also if they are not a message."""
    return _STUB.search(bytes(stored)) is not None


def keys_holding(blocks: Set[str]) -> Set[str]:
    """The key of each file of the store that has a text whose block id is in ``blocks``, and
    of each file that these name, at any depth. It reads each text in pieces. Raises if a
    file cannot be read, or if a file that it follows does not have its hash."""
    found: Set[str] = set()
    pending = [os.path.basename(path)
               for path, rows in descriptor_block_index.store_rows().items()
               if any(row.block_id in blocks for row in rows)]
    while pending:
        key = pending.pop()
        if key in found:
            continue
        found.add(key)
        if key in _contract():
            continue
        path = os.path.join(store_dir(), key)
        if not os.path.exists(path):
            continue  # A descriptor that the node does not have names nothing here.
        if not _has_hash(path, key):
            raise DescriptorStoreError(f"the file of the descriptor {key} has another hash")
        with open(path, "rb") as f:
            for kind, offset, length in list(formal_parts.scan(f)):
                if kind == formal_parts.REF:
                    f.seek(offset)
                    pending.append(f.read(length).hex())
    return found


def garbage(used: Iterable[str], min_age: float = GARBAGE_AGE_SECONDS) -> List[str]:
    """The name of each file of the store that is not in ``used`` and is older than
    ``min_age`` seconds."""
    used, folder = set(used), store_dir()
    try:
        names = os.listdir(folder)
    except FileNotFoundError:
        return []
    limit = time.time() - min_age
    return [name for name in sorted(names)
            if name not in used and os.path.getmtime(os.path.join(folder, name)) <= limit]


def collect_garbage(used: Iterable[str], min_age: float = GARBAGE_AGE_SECONDS) -> int:
    """Delete the files of ``garbage``. Returns how many."""
    names = garbage(used, min_age)
    for name in names:
        path = os.path.join(store_dir(), name)
        os.remove(path)
        descriptor_block_index.remove_file(path)
    return len(names)
