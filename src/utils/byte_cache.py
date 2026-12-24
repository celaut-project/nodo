"""Byte limits for the caches that keep messages of other parties.

A message can have a bibliography with the documents of its descriptors. A limit by number
of entries does not limit the memory of such a cache. Thus:

- :func:`pack` keeps a protobuf message as serialized pieces. A large ``Descriptor`` in it
  is a shared piece: all the entries that have the same bytes use one copy.
  :func:`unpack` gives the message again, with the same bytes.
- :class:`ByteLRU` is a mapping that keeps the sum of the bytes of its values for each
  owner. It counts each shared piece one time for each owner. The first limit in bytes is
  for one owner: under it, the bytes of an owner do not remove the entries of another
  owner. There is also a limit for all the owners together (``MAX_TOTAL_BYTES``), because a
  party can make many owners. It counts each shared piece one time. Over it, a write of one
  owner can remove an entry of another owner: the owner that holds the most loses first. An
  entry that alone is larger than the limit of one owner does not count for this total.
  These large entries have the same total limit apart, so they can only remove each other.
"""
import hashlib
import threading
import weakref
from collections import OrderedDict
from collections.abc import MutableMapping
from typing import Any, Callable, Iterator, Optional

from google.protobuf.descriptor import FieldDescriptor
from google.protobuf.message import Message

from protos import celaut_pb2

# The bytes that one owner can hold in one cache. One newest entry can be larger.
MAX_BYTES = 64 * 1024 * 1024
# The bytes that all the owners together can hold in one cache, with each shared piece one
# time. The entries that alone are larger than ``MAX_BYTES`` are not in this sum: they have a
# sum of their own with the same limit.
MAX_TOTAL_BYTES = 4 * MAX_BYTES
# A smaller ``Descriptor`` stays in the bytes of its message.
MIN_SHARED = 1024

_DESCRIPTOR = celaut_pb2.Descriptor.DESCRIPTOR.full_name
_SIGNED_BODY = celaut_pb2.Signed.DESCRIPTOR.fields_by_name["body"].full_name


class _Shared:
    __slots__ = ("data", "__weakref__")

    def __init__(self, data: bytes):
        self.data = data


# By the digest of the bytes. A piece goes away with the last entry that uses it.
_pool: "weakref.WeakValueDictionary[bytes, _Shared]" = weakref.WeakValueDictionary()
_pool_lock = threading.Lock()


def _share(data: bytes) -> _Shared:
    digest = hashlib.sha256(data).digest()
    with _pool_lock:
        found = _pool.get(digest)
        if found is None:
            found = _pool[digest] = _Shared(data)
        return found


class Packed:
    """A message as :func:`pack` keeps it."""

    __slots__ = ("cls", "pieces")

    def __init__(self, cls, pieces: tuple):
        self.cls = cls
        self.pieces = pieces

    def load(self) -> Message:
        return self.cls.FromString(b"".join(
            p.data if type(p) is _Shared else p for p in self.pieces))


def _varint(data: memoryview, pos: int):
    value = shift = 0
    while True:
        byte = data[pos]
        pos += 1
        value |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return value, pos
        shift += 7


def _cut(data: memoryview, kind, start: int, cuts: list) -> None:
    """Add to ``cuts`` the place ``(start, end)`` of each large ``Descriptor`` in ``data``,
    the bytes of a message of type ``kind`` that are at ``start`` in the outer message.

    A place only says which bytes are shared, so a wrong one cannot change a message.
    """
    pos = 0
    while pos < len(data):
        tag, pos = _varint(data, pos)
        wire = tag & 7
        if wire == 0:
            _, pos = _varint(data, pos)
            continue
        if wire == 1:
            pos += 8
            continue
        if wire == 5:
            pos += 4
            continue
        if wire != 2:
            return
        length, pos = _varint(data, pos)
        end = pos + length
        field = kind.fields_by_number.get(tag >> 3)
        if field is not None and length >= MIN_SHARED:
            if field.full_name == _SIGNED_BODY:
                _cut(data[pos:end], celaut_pb2.Signed.Body.DESCRIPTOR, start + pos, cuts)
            elif field.type == FieldDescriptor.TYPE_MESSAGE:
                if field.message_type.full_name == _DESCRIPTOR:
                    cuts.append((start + pos, start + end))
                else:
                    _cut(data[pos:end], field.message_type, start + pos, cuts)
        pos = end


def _pack_message(message: Message) -> Packed:
    data = message.SerializeToString()
    if message.DESCRIPTOR.full_name == _DESCRIPTOR:
        return Packed(type(message), (_share(data) if len(data) >= MIN_SHARED else data,))
    cuts: list = []
    _cut(memoryview(data), message.DESCRIPTOR, 0, cuts)
    pieces = []
    done = 0
    for start, end in cuts:
        pieces.append(data[done:start])
        pieces.append(_share(data[start:end]))
        done = end
    pieces.append(data[done:] if done else data)
    return Packed(type(message), tuple(pieces))


def pack(value: Any) -> Any:
    """``value`` with each message in it (also in a tuple, a list or a dict) as a
    :class:`Packed`. Other values stay as they are."""
    if isinstance(value, Message):
        return _pack_message(value)
    if type(value) in (tuple, list):
        return type(value)(pack(v) for v in value)
    if type(value) is dict:
        return {k: pack(v) for k, v in value.items()}
    return value


def unpack(value: Any) -> Any:
    """The value that :func:`pack` got, with a new copy of each message."""
    if type(value) is Packed:
        return value.load()
    if type(value) in (tuple, list):
        return type(value)(unpack(v) for v in value)
    if type(value) is dict:
        return {k: unpack(v) for k, v in value.items()}
    return value


def _size(piece: Any) -> int:
    return len(piece.data if type(piece) is _Shared else piece)


def _pieces(value: Any) -> Iterator[Any]:
    if type(value) is Packed:
        yield from value.pieces
    elif type(value) in (tuple, list):
        for v in value:
            yield from _pieces(v)
    elif type(value) is dict:
        for v in value.values():
            yield from _pieces(v)


class ByteLRU(MutableMapping):
    """An ``OrderedDict`` that knows the bytes of the packed messages in its values
    (``bytes_held``). ``owner(key, value)`` names whose bytes an entry has: with no
    ``owner``, all the entries have one. It removes nothing by itself: the user of the
    mapping calls :meth:`trim`, or uses its own rule. It is not thread-safe."""

    def __init__(self, owner: Optional[Callable[[Any, Any], Any]] = None):
        self._entries: "OrderedDict[Any, Any]" = OrderedDict()
        self._owner = owner or (lambda key, value: None)
        # (owner, id of a piece) -> the number of its uses. A piece is alive while an entry
        # has it, so its id names it.
        self._uses: dict = {}
        self._held: dict = {}  # owner -> bytes
        self.bytes_held = 0  # The sum of the bytes of all the owners.
        self._all: dict = {}  # id of a piece -> the number of its uses by all the owners
        self.unique_bytes = 0  # The bytes of all the pieces, each one time.
        self._sizes: dict = {}  # key -> the bytes of its entry alone

    def _count(self, key: Any, value: Any, step: int) -> None:
        owner = self._owner(key, value)
        for piece in _pieces(value):
            before = self._all.get(id(piece), 0)
            if before + step:
                self._all[id(piece)] = before + step
            else:
                del self._all[id(piece)]
            if not before or not before + step:
                self.unique_bytes += step * _size(piece)
            use = (owner, id(piece))
            before = self._uses.get(use, 0)
            if before + step:
                self._uses[use] = before + step
            else:
                del self._uses[use]
            if not before or not before + step:
                size = step * _size(piece)
                self.bytes_held += size
                self._held[owner] = self._held.get(owner, 0) + size
        if not self._held.get(owner):
            self._held.pop(owner, None)

    def __setitem__(self, key, value) -> None:
        self._count(key, value, 1)
        if key in self._entries:
            self._count(key, self._entries[key], -1)
        self._entries[key] = value
        self._sizes[key] = sum({id(p): _size(p) for p in _pieces(value)}.values())

    def __delitem__(self, key) -> None:
        self._count(key, self._entries[key], -1)
        del self._entries[key]
        del self._sizes[key]

    def _tally(self, keys: list) -> tuple:
        """``(all, only)`` of the entries of ``keys``: the bytes of their pieces, each one
        time, and of these the bytes that no other entry has."""
        uses: dict = {}
        sizes: dict = {}
        for key in keys:
            for piece in _pieces(self._entries[key]):
                uses[id(piece)] = uses.get(id(piece), 0) + 1
                sizes[id(piece)] = _size(piece)
        return sum(sizes.values()), sum(
            size for piece, size in sizes.items() if self._all[piece] == uses[piece])

    def __getitem__(self, key):
        return self._entries[key]

    def __iter__(self):
        return iter(self._entries)

    def __len__(self) -> int:
        return len(self._entries)

    def move_to_end(self, key) -> None:
        self._entries.move_to_end(key)

    def trim(self, max_entries: int, max_bytes: int) -> None:
        """Remove the oldest entries until there are ``max_entries`` at most. Then, while the
        owner of the newest entry holds more than ``max_bytes``, remove the oldest entries
        of that owner. Then, while the large entries (each one alone over ``max_bytes``) hold
        more than ``MAX_TOTAL_BYTES``, remove the oldest of them, but not the newest of them.
        Last, while the other entries hold more than ``MAX_TOTAL_BYTES``, remove the oldest
        of them of the owner that holds the most. Each shared piece counts one time in these
        two sums. The newest entry always stays, also when it is larger than a limit: its
        writer is about to read it.
"""
        while len(self._entries) > max_entries:
            del self[next(iter(self._entries))]
        if not self._entries:
            return
        newest = next(reversed(self._entries))
        owner = self._owner(newest, self._entries[newest])
        if self._held.get(owner, 0) > max_bytes:
            older = [key for key, value in self._entries.items()
                     if key != newest and self._owner(key, value) == owner]
            for key in older:
                del self[key]
                if self._held.get(owner, 0) <= max_bytes:
                    break
        large = [key for key in self._entries if self._sizes[key] > max_bytes]
        while len(large) > 1 and self._tally(large)[0] > MAX_TOTAL_BYTES:
            del self[large.pop(0)]
        spared = set(large)
        spared_held: dict = {}  # owner -> the bytes of its large entries
        for key in large:
            of = self._owner(key, self._entries[key])
            spared_held[of] = spared_held.get(of, 0) + self._sizes[key]

        def held(key):
            of = self._owner(key, self._entries[key])
            return self._held.get(of, 0) - spared_held.get(of, 0)

        while self.unique_bytes - self._tally(large)[1] > MAX_TOTAL_BYTES:
            candidates = [key for key in self._entries if key != newest and key not in spared]
            if not candidates:
                return
            # ``max`` gives the first of equal values: the oldest entry of that owner.
            del self[max(candidates, key=held)]
