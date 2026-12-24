"""Byte limits for the caches that keep messages of other parties.

A message can have a bibliography with the documents of its descriptors. A limit by number
of entries does not limit the memory of such a cache. Thus:

- :func:`pack` keeps a protobuf message as serialized pieces. A large ``Descriptor`` in it
  is a shared piece: all the entries that have the same bytes use one copy.
  :func:`unpack` gives the message again, with the same bytes.
- :class:`ByteLRU` is a mapping that keeps the sum of the bytes of its values. It counts
  each shared piece one time.
"""
import hashlib
import threading
import weakref
from collections import OrderedDict
from collections.abc import MutableMapping
from typing import Any, Iterator

from google.protobuf.descriptor import FieldDescriptor
from google.protobuf.message import Message

from protos import celaut_pb2

# The bytes that one cache can hold.
MAX_BYTES = 64 * 1024 * 1024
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
    (``bytes_held``). It removes nothing by itself: the owner uses :meth:`trim`, or its own
    rule. It is not thread-safe."""

    def __init__(self):
        self._entries: "OrderedDict[Any, Any]" = OrderedDict()
        # id of a piece -> the number of its uses. A piece is alive while an entry has it,
        # so its id names it.
        self._uses: dict = {}
        self.bytes_held = 0

    def _count(self, value: Any, step: int) -> None:
        for piece in _pieces(value):
            key = id(piece)
            before = self._uses.get(key, 0)
            if before + step:
                self._uses[key] = before + step
            else:
                del self._uses[key]
            if not before or not before + step:
                self.bytes_held += step * len(piece.data if type(piece) is _Shared else piece)

    def __setitem__(self, key, value) -> None:
        self._count(value, 1)
        if key in self._entries:
            self._count(self._entries[key], -1)
        self._entries[key] = value

    def __delitem__(self, key) -> None:
        self._count(self._entries[key], -1)
        del self._entries[key]

    def __getitem__(self, key):
        return self._entries[key]

    def __iter__(self):
        return iter(self._entries)

    def __len__(self) -> int:
        return len(self._entries)

    def move_to_end(self, key) -> None:
        self._entries.move_to_end(key)

    def trim(self, max_entries: int, max_bytes: int) -> None:
        """Remove the oldest entries until both limits hold. The newest entry always stays,
        also when it is larger than ``max_bytes``: its writer is about to read it."""
        while len(self._entries) > max_entries or (
                len(self._entries) > 1 and self.bytes_held > max_bytes):
            del self[next(iter(self._entries))]
