"""A ``Signed`` that this node received: the big texts of its bibliography can stay on disk.

``descriptor_blocks.SignedBlocks`` is the same idea for a ``Signed`` that this node signs.

The expanded bytes of the message are in a file of the cache directory. The sender can send
the texts as blocks or inline: the file is the same. For each big text of the
bibliography, the protobuf parser gets a short random mark in its place
(:func:`split`), and the part becomes a ``formal_parts.Content`` that reads the file in
pieces. All other bytes go to the parser as they are, so it accepts and refuses the same
messages. The signature is verified over a map of the file.

This is so only when :func:`split` reads the whole of the message. A group, a header with
more bytes than necessary, a wire form that the split does not know, or more than
``MAX_FIELDS`` fields stop it. :func:`receive` then gives a plain ``Signed`` with its texts
in memory, as it did before this module. A sender can force this, so the memory limit of a
received message is still ``Enviroment.max_inline_size``. No part is read from the file in
that case: the decisions are the ones of the form in memory.

This module checks no signature. ``signed.open_signed`` and ``descriptor_store`` do the
checks of this type.
"""
from __future__ import annotations

import contextlib
import mmap
import os
import shutil
import weakref
from typing import Dict, Iterable, Iterator, List, NamedTuple, Optional, Tuple, Union

from bee_rpc.client import Dir, generate_random_dir
from bee_rpc.reader import read_multiblock_directory
from bee_rpc.utils import CHUNK_SIZE, Enviroment, MessageTooLarge
from google.protobuf.message import DecodeError

from protos import celaut_pb2 as celaut
from src.utils import formal_parts

# A text of this size or more stays in the file.
MIN_FILE_TEXT = 64 * 1024
# The most fields that the split reads. A peer announcement has some hundreds.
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
           left: list) -> Optional[list]:
    """The pieces of ``view[start:end]`` with a mark in place of each value at ``path``.

    None if it does not read all of the bytes, or after ``left[0]`` fields. The number of
    pieces grows with the number of marks, not with the number of fields.
    """
    pieces = []
    kept = at = start  # ``view[kept:]`` is not in ``pieces`` yet.
    while at < end:
        left[0] -= 1
        tag = _varint(view, at, end)
        if tag is None or left[0] < 0:
            return None
        number, wire_type = tag[0] >> 3, tag[0] & 7
        value_start = tag[1]
        if wire_type == 2:
            length = _varint(view, value_start, end)
            if length is None:
                return None
            length, value_start = length
            after = value_start + length
        elif wire_type == 0:
            skipped = _varint(view, value_start, end, limit=10)
            if skipped is None:
                return None
            after = skipped[1]
        elif wire_type in (1, 5):
            after = value_start + (8 if wire_type == 1 else 4)
        else:  # A group, or no wire type.
            return None
        if after > end or not number:
            return None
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
                if inner is None:
                    return None
                if len(values) > found:
                    pieces += [view[kept:tag[1]], _encode(sum(map(len, inner))), *inner]
                    kept = after
        at = after
    pieces.append(view[kept:end])
    return pieces


def split(view, path: tuple, minimum: int) -> Optional[Tuple[bytes, Dict[bytes, Tuple[int, int]]]]:
    """``(light, values)`` of the serialized message ``view`` (a buffer), or None if it
    does not read the whole of it.

    ``path`` has the field numbers from the message to a ``bytes`` field. In ``light``, each
    value of that field with ``minimum`` bytes or more is a mark. ``values`` has the
    ``(offset, length)`` of each value in ``view``, by its mark. ``light`` is in the
    canonical form if ``view`` is: only a header with no more bytes than necessary changes.
    """
    values: Dict[bytes, Tuple[int, int]] = {}
    with memoryview(view) as whole:
        pieces = _split(whole, 0, len(whole), path, minimum, values, [MAX_FIELDS])
        if pieces is None:
            return None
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


@contextlib.contextmanager
def _map(path: str):
    """The bytes of the file ``path``, as a map."""
    with open(path, "rb") as f:
        if not os.fstat(f.fileno()).st_size:
            yield b""
            return
        with mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as view:
            yield view


class _Walk(NamedTuple):
    """A message that :func:`split` read whole.

    ``envelope`` is the ``Signed`` with a mark in place of its body. ``body_range`` is the
    ``(offset, length)`` of the body in the file. ``light`` and ``values`` are the ones of
    :func:`split` for the body.
    """
    envelope: celaut.Signed
    body_range: Tuple[int, int]
    light: bytes
    values: dict


def _walk(path: str) -> Optional[_Walk]:
    """The ``_Walk`` of the file ``path``. None if the split does not read the whole of the
    message or of its body, or if it has no body."""
    with _map(path) as view:
        outer = split(view, _BODY, 1)
        if outer is None:
            return None
        envelope = celaut.Signed.FromString(outer[0])
        body_range = outer[1].get(envelope.body)
        if body_range is None:
            return None
        offset, length = body_range
        with memoryview(view) as whole, whole[offset:offset + length] as body:
            inner = split(body, _TEXTS, MIN_FILE_TEXT)
    return None if inner is None else _Walk(envelope, body_range, *inner)


def _in_memory(path: str) -> celaut.Signed:
    """The ``Signed`` of the file ``path``, with its texts in memory."""
    with open(path, "rb") as f:
        return celaut.Signed.FromString(f.read())


class ReceivedSigned:
    """A received ``Signed`` that keeps its big texts in a file. It owns ``directory``,
    which holds its expanded bytes in the file ``expanded``, and removes it when no object
    uses it. :func:`receive` makes it."""

    def __init__(self, directory: str, walk: _Walk):
        weakref.finalize(self, shutil.rmtree, directory, ignore_errors=True)
        self._file = os.path.join(directory, "expanded")
        self._envelope, self._range = walk.envelope, walk.body_range
        self.signature = self._envelope.signature
        self._light, self._values = walk.light, walk.values
        self._parsed: Optional[celaut.Signed.Body] = None

    @contextlib.contextmanager
    def body_bytes(self):
        """The bytes of ``Signed.body``, as a buffer that is a map of the file."""
        offset, length = self._range
        with _map(self._file) as view, memoryview(view) as whole, \
                whole[offset:offset + length] as body:
            yield body

    @property
    def body_length(self) -> int:
        return self._range[1]

    def body_chunks(self) -> Iterator[bytes]:
        """The bytes of ``Signed.body`` in pieces, read from the file. Unlike a map, this
        does not count in the memory of the process."""
        return _FileText(self, *self._range).chunks()

    def text_places(self) -> Dict[bytes, Tuple[str, int, int]]:
        """``(file, offset, length)`` of each text that is in the file, by its mark in the
        light body (``Parsed.light``). The file is there while this object is."""
        start = self._range[0]
        return {mark: (self._file, start + offset, length)
                for mark, (offset, length) in self._values.items()}

    def parsed(self) -> Optional[Parsed]:
        """The body, or None if it does not parse."""
        if self._parsed is None:
            try:
                self._parsed = celaut.Signed.Body.FromString(self._light)
            except DecodeError:
                return None
        # The entries are not kept here: each one refers to this object, and a cycle would
        # keep the file until the collector of cycles runs.
        return Parsed(self._parsed, self._light,
                      [self._entry(entry) for entry in self._parsed.bibliography])

    def _text(self, mark: bytes) -> _FileText:
        """The text of ``mark``, which is in the body."""
        offset, length = self._values[mark]
        start, size = self._range
        if offset < 0 or offset + length > size:
            raise RuntimeError("A text of a received message is not in its body.")
        return _FileText(self, start + offset, length)

    def _entry(self, entry):
        """``entry``, or the list of its parts if one of its texts is in the file."""
        if not any(part.WhichOneof("part") == "text" and part.text in self._values
                   for part in formal_parts.parts_of(entry)):
            return entry
        out: List[object] = []
        for part in formal_parts.parts_of(entry):
            if part.WhichOneof("part") == "text" and part.text in self._values:
                out.append((formal_parts.TEXT, self._text(part.text)))
            else:
                out.append(part)
        return out

    def message(self) -> celaut.Signed:
        """The ``Signed``, with its texts in memory."""
        return _in_memory(self._file)

    def inline_file(self) -> Dir:
        """The ``Signed`` with its texts inline, in a file of a new directory: the bytes of
        ``message().SerializeToString()``. It reads the texts in pieces. It is for a send
        with no transport form. The caller removes the folder of the file."""
        folder = generate_random_dir()
        try:
            path = os.path.join(folder, "signed")
            with open(path, "wb") as f:
                if self.body_length:
                    f.write(b"\x0a" + _encode(self.body_length))  # Signed.body
                    f.writelines(self.body_chunks())
                f.write(celaut.Signed(signature=self.signature).SerializeToString())
        except BaseException:
            shutil.rmtree(folder, ignore_errors=True)
            raise
        return Dir(dir=path, _type=celaut.Signed)

    def envelope(self, body: bytes) -> celaut.Signed:
        """The ``Signed`` with ``body`` in place of its body."""
        out = celaut.Signed()
        out.CopyFrom(self._envelope)
        out.body = body
        return out


def from_chunks(chunks: Iterable[bytes]) -> Union[ReceivedSigned, celaut.Signed]:
    """The ``Signed`` whose bytes ``chunks`` gives, as :func:`receive` gives it, with no
    limit of size: for a message that this node keeps."""
    directory = generate_random_dir()
    try:
        expanded = os.path.join(directory, "expanded")
        with open(expanded, "wb") as f:
            f.writelines(chunks)
        walk = _walk(expanded)
        if walk is None:
            return _in_memory(expanded)
        received, directory = ReceivedSigned(directory, walk), None
        return received
    finally:
        if directory is not None:
            shutil.rmtree(directory, ignore_errors=True)


def receive(item: Dir) -> Union[ReceivedSigned, celaut.Signed]:
    """The ``Signed`` of a ``Dir`` that a reader got in Dir mode: a ``ReceivedSigned``, or a
    plain ``Signed`` if the split cannot read it (see the top of this module).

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
        walk = _walk(expanded)
        if walk is None:
            return _in_memory(expanded)
        received, directory = ReceivedSigned(directory, walk), None
        return received
    finally:
        if directory is not None:
            shutil.rmtree(directory, ignore_errors=True)
        if os.path.isdir(path):
            shutil.rmtree(path, ignore_errors=True)
        elif os.path.exists(path):
            os.remove(path)
