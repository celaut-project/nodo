"""A ``Signed`` that this node received, with no big text of its bibliography in memory.

``descriptor_blocks.SignedBlocks`` is the same idea for a ``Signed`` that this node signs.

The expanded bytes of the message are in a file of the cache directory. The sender can send
the texts as blocks or inline: the file is the same. For each big text of the
bibliography, the protobuf parser gets a short random mark in its place
(:func:`split`), and the part becomes a ``formal_parts.Content`` that reads the file in
pieces. All other bytes go to the parser as they are, so it accepts and refuses the same
messages. The signature is verified over a map of the file.

This module checks no signature. ``signed.open_signed`` and ``descriptor_store`` do the
checks of this type.
"""
from __future__ import annotations

import contextlib
import mmap
import os
import shutil
import weakref
from typing import Dict, Iterator, List, NamedTuple, Optional, Tuple

from bee_rpc.client import Dir, generate_random_dir
from bee_rpc.reader import read_multiblock_directory
from bee_rpc.utils import CHUNK_SIZE, Enviroment, MessageTooLarge
from google.protobuf.message import DecodeError

from protos import celaut_pb2 as celaut
from src.utils import formal_parts

# A text of this size or more stays in the file.
MIN_FILE_TEXT = 64 * 1024
# The most fields that the split reads. A peer announcement has some hundreds. The texts
# after this many fields go to the parser as they are.
MAX_FIELDS = 100_000
# The size of a mark. A sender cannot know the marks, so no text of its own is one.
_MARK = 16

_BODY = (celaut.Signed.DESCRIPTOR.fields_by_name["body"].number,)
_TEXTS = (
    celaut.Signed.Body.DESCRIPTOR.fields_by_name["bibliography"].number,
    celaut.Descriptor.DESCRIPTOR.fields_by_name["parts"].number,
    celaut.Descriptor.Part.DESCRIPTOR.fields_by_name["text"].number,
)


# -- The split of a serialized message -------------------------------------------------------

def _varint(view, at: int, end: int, limit: int = 5) -> Optional[Tuple[int, int]]:
    """``(value, position after it)`` of the varint at ``at``. None if it is longer than
    ``limit`` bytes, if it has more bytes than necessary, or if it does not end."""
    value = 0
    for n in range(limit):
        if at + n >= end:
            return None
        byte = view[at + n]
        value |= (byte & 0x7F) << (7 * n)
        if not byte & 0x80:
            return None if n and not byte else (value, at + n + 1)
    return None


def _encode(value: int) -> bytes:
    out = bytearray()
    while value > 0x7F:
        out.append(value & 0x7F | 0x80)
        value >>= 7
    out.append(value)
    return bytes(out)


def _split(view, start: int, end: int, path: tuple, minimum: int, values: dict,
           left: list) -> list:
    """The pieces of ``view[start:end]`` with a mark in place of each value at ``path``.

    At the first bytes that it does not read, the rest stays as it is: the protobuf parser
    decides about them. So it does after ``left[0]`` fields. The number of pieces grows
    with the number of marks, not with the number of fields.
    """
    pieces = []
    kept = at = start  # ``view[kept:]`` is not in ``pieces`` yet.
    while at < end and left[0] > 0:
        left[0] -= 1
        tag = _varint(view, at, end)
        if tag is None:
            break
        number, wire_type = tag[0] >> 3, tag[0] & 7
        value_start = tag[1]
        if wire_type == 2:
            length = _varint(view, value_start, end)
            if length is None:
                break
            length, value_start = length
            after = value_start + length
        elif wire_type == 0:
            skipped = _varint(view, value_start, end, limit=10)
            if skipped is None:
                break
            after = skipped[1]
        elif wire_type in (1, 5):
            after = value_start + (8 if wire_type == 1 else 4)
        else:  # A group, or no wire type.
            break
        if after > end or not number:
            break
        if wire_type == 2 and number == path[0]:
            if len(path) == 1:
                if length >= minimum:
                    mark = os.urandom(_MARK)
                    values[mark] = (value_start, length)
                    pieces += [view[kept:tag[1]], _encode(_MARK), mark]
                    kept = after
            else:
                found = len(values)
                inner = _split(view, value_start, after, path[1:], minimum, values, left)
                if len(values) > found:
                    pieces += [view[kept:tag[1]], _encode(sum(map(len, inner))), *inner]
                    kept = after
        at = after
    pieces.append(view[kept:end])
    return pieces


def split(view, path: tuple, minimum: int) -> Tuple[bytes, Dict[bytes, Tuple[int, int]]]:
    """``(light, values)`` of the serialized message ``view`` (a buffer).

    ``path`` has the field numbers from the message to a ``bytes`` field. In ``light``, each
    value of that field with ``minimum`` bytes or more is a mark. ``values`` has the
    ``(offset, length)`` of each value in ``view``, by its mark. ``light`` is in the
    canonical form if ``view`` is: only a header with no more bytes than necessary changes.
    """
    values: Dict[bytes, Tuple[int, int]] = {}
    with memoryview(view) as whole:
        pieces = _split(whole, 0, len(whole), path, minimum, values, [MAX_FIELDS])
        light = b"".join(pieces)
        del pieces  # The map of a file cannot close while a piece of it lives.
    return light, values


# -- The message ------------------------------------------------------------------------------

class _FileText(formal_parts.Content):
    """A text in the file of a received message. It keeps the message, and so the file."""

    def __init__(self, owner: "ReceivedSigned", offset: int, length: int):
        self._owner, self._offset, self.size = owner, offset, length

    def chunks(self) -> Iterator[bytes]:
        with open(self._owner._file, "rb") as f:
            f.seek(self._offset)
            left = self.size
            while left:
                piece = f.read(min(left, CHUNK_SIZE))
                if not piece:
                    raise OSError("The file of a received message became shorter.")
                left -= len(piece)
                yield piece


class Parsed(NamedTuple):
    """The body of a received ``Signed``.

    ``body`` has a mark in place of each big text of ``body.bibliography``: do not read the
    texts there. ``light`` is its serialized form as it was received. ``bibliography`` is
    the one to read: a list of descriptors, for ``formal_parts`` and ``descriptor_file``.
    """
    body: celaut.Signed.Body
    light: bytes
    bibliography: list


class ReceivedSigned:
    """A received ``Signed``. It owns ``directory``, which holds its expanded bytes in the
    file ``expanded``, and removes it when no object uses it.

    Raises ``DecodeError`` if the bytes are not a ``Signed``.
    """

    def __init__(self, directory: str):
        weakref.finalize(self, shutil.rmtree, directory, ignore_errors=True)
        self._file = os.path.join(directory, "expanded")
        with self._map() as view:
            light, values = split(view, _BODY, 1)
        self._envelope = celaut.Signed.FromString(light)
        self.signature = self._envelope.signature
        # None if the body is in ``_envelope``: it was empty, or in a form that stays.
        self._range = values.get(self._envelope.body)
        self._parsed: Optional[tuple] = None

    @contextlib.contextmanager
    def _map(self):
        with open(self._file, "rb") as f:
            if not os.fstat(f.fileno()).st_size:
                yield b""
                return
            with mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as view:
                yield view

    @contextlib.contextmanager
    def body_bytes(self):
        """The bytes of ``Signed.body``, as a buffer that is a map of the file."""
        if self._range is None:
            yield self._envelope.body
            return
        offset, length = self._range
        with self._map() as view, memoryview(view) as whole, whole[offset:offset + length] as body:
            yield body

    def parsed(self) -> Optional[Parsed]:
        """The body, or None if it does not parse."""
        if self._parsed is None:
            with self.body_bytes() as raw:
                light, values = split(raw, _TEXTS, MIN_FILE_TEXT)
            try:
                body = celaut.Signed.Body.FromString(light)
            except DecodeError:
                self._parsed = (None,)
                return None
            self._parsed = (body, light, values)
        if self._parsed[0] is None:
            return None
        # The entries are not kept here: each one refers to this object, and a cycle would
        # keep the file until the collector of cycles runs.
        body, light, values = self._parsed
        base = self._range[0] if self._range is not None else 0
        return Parsed(body, light, [self._entry(entry, values, base) for entry in body.bibliography])

    def _entry(self, entry, values: dict, base: int):
        """``entry``, or the list of its parts if one of its texts is in the file."""
        if not any(part.WhichOneof("part") == "text" and part.text in values
                   for part in entry.parts):
            return entry
        out: List[object] = []
        for part in entry.parts:
            if part.WhichOneof("part") == "text" and part.text in values:
                offset, length = values[part.text]
                out.append((formal_parts.TEXT, _FileText(self, base + offset, length)))
            else:
                out.append(part)
        return out

    def message(self) -> celaut.Signed:
        """The ``Signed``, with its texts in memory."""
        with self._map() as view:
            return celaut.Signed.FromString(bytes(view))

    def envelope(self, body: bytes) -> celaut.Signed:
        """The ``Signed`` with ``body`` in place of its body."""
        out = celaut.Signed()
        out.CopyFrom(self._envelope)
        out.body = body
        return out


def receive(item: Dir) -> ReceivedSigned:
    """The ``ReceivedSigned`` of a ``Dir`` of a ``Signed`` that a reader got in Dir mode.

    It removes the directory of ``item``, also when it refuses the message. The limit of
    size is the one of ``descriptor_blocks.read_message``: ``Enviroment.max_inline_size``.
    """
    path = str(item.dir)
    directory = None
    try:
        limit = Enviroment.max_inline_size
        directory = generate_random_dir()
        expanded = os.path.join(directory, "expanded")
        if os.path.isdir(path):
            size = 0
            with open(expanded, "wb") as f:
                for piece in read_multiblock_directory(path, ignore_blocks=True):
                    size += len(piece)
                    if size > limit:
                        break
                    f.write(piece)
        else:
            size = os.path.getsize(path)
            if size <= limit:
                shutil.move(path, expanded)
        if size > limit:
            raise MessageTooLarge(f"The message to read has more than {limit} bytes.")
        received, directory = ReceivedSigned(directory), None
        return received
    finally:
        if directory is not None:
            shutil.rmtree(directory, ignore_errors=True)
        if os.path.isdir(path):
            shutil.rmtree(path, ignore_errors=True)
        elif os.path.exists(path):
            os.remove(path)
