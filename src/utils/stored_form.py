"""The places of the blocks of a stored message, from its ``_.json``.

A message in a multiblock directory has two forms that must say the same thing:

- ``_.json`` and the parts: the bytes of the message in order, with the id of a block in the
  place of its content. These are the bytes that an id covers.
- ``wbp.bin``: the message with a block pointer in the place of each block.

The author of a service can write a text with the bytes of a pointer. In ``wbp.bin`` it looks
the same as a pointer. Thus a reader must know the pointers by their places, and only
``_.json`` has them. ``read`` finds them. It reads the parts as protobuf fields, but only on the
way to each block, and makes the pointer form again. The result must be ``wbp.bin``, byte by
byte.

A peer sends the data of ``_.json``. These faults raise ``StoredFormError``: a block that is not a
complete field, a block in a field that cannot have one, or a ``wbp.bin`` with other bytes.
The positions in ``_.json`` are not used: bee-rpc makes ``wbp.bin`` with them, so a wrong one
gives other bytes there. No block is read, so a block can be absent from this node.
"""
import json
import os
from typing import List, NamedTuple, Optional, Tuple, Union

from bee_rpc.utils import WITHOUT_BLOCK_POINTERS_FILE_NAME, block_pointer, encode_bytes
from google.protobuf.descriptor import Descriptor, FieldDescriptor

from protos import celaut_pb2 as celaut
from src.utils.block_tree import MANIFEST, InvalidBlockIdError, MissingManifestError, manifest_block_ids

_CHUNK = 1024 * 1024
# The limit of the protobuf parser for a message in a message.
_MAX_DEPTH = 100
# A varint has at most 10 bytes, and the tag before it can end with one more.
TAIL_BYTES = 11

_FILESYSTEM = celaut.Service.Container.Filesystem.DESCRIPTOR
_VARINT, _FIXED64, _BYTES, _FIXED32 = 0, 1, 2, 5


class StoredFormError(ValueError):
    """The ``_.json`` of a stored message does not agree with its other files."""


class Block(NamedTuple):
    """A block of a stored message. ``size`` is the length of its content. ``is_text`` is true
    for a text of a bibliography, and false for a part of a filesystem."""
    block_id: str
    size: int
    is_text: bool

    def pointer(self) -> bytes:
        return block_pointer(block_id=self.block_id).SerializeToString()


Piece = Union[bytes, memoryview, Block]


def trailing_length(tail: bytes) -> Tuple[Optional[int], Optional[int]]:
    """``(value, byte before)`` of the varint that ends ``tail``: the length of a block that
    starts now, and the tag of its field. None for each one that is not there."""
    if not tail or tail[-1] & 0x80:
        return None, None
    start = len(tail) - 1
    while start > 0 and tail[start - 1] & 0x80:
        start -= 1
    value = 0
    for shift, byte in enumerate(tail[start:]):
        value |= (byte & 0x7F) << (7 * shift)
    return value, (tail[start - 1] if start > 0 else None)


def read(directory: str, kind: Descriptor = celaut.Service.DESCRIPTOR) -> List[Piece]:
    """``wbp.bin`` of the message of type ``kind`` stored in ``directory``, in pieces: bytes, and
    a ``Block`` in the place of each pointer.

    Raises ``StoredFormError`` or ``InvalidBlockIdError``, and ``MissingManifestError`` if there
    is no ``_.json``."""
    if not os.path.isfile(os.path.join(directory, MANIFEST)):
        raise MissingManifestError(
            f"The directory '{directory}' has no {MANIFEST}, so its blocks are not known.")
    pieces = _Walk(directory).pieces(kind)
    with open(os.path.join(directory, WITHOUT_BLOCK_POINTERS_FILE_NAME), "rb") as f:
        same = all(_is_next(f, piece.pointer() if isinstance(piece, Block) else piece)
                   for piece in pieces)
        if not same or f.read(1):
            raise StoredFormError(f"The files {MANIFEST} and {WITHOUT_BLOCK_POINTERS_FILE_NAME} "
                                  f"of '{directory}' are not of the same message.")
    return pieces


def _is_next(f, data) -> bool:
    pieces = (bytes(data[at:at + _CHUNK]) for at in range(0, len(data), _CHUNK))
    return all(f.read(len(piece)) == piece for piece in pieces)


class _Walk:
    """One pass over the parts of a directory. A position is one in the expanded message.

    A block always comes after a part, because the part has the tag and the length of its field.
    The part ``i`` is the one before the block ``i``. The pass goes forward only, so the part
    that it reads is the one before the next block.
    """

    def __init__(self, directory: str):
        self.parts: List[memoryview] = []
        self.starts: List[int] = []  # Of the parts.
        self.sizes: List[int] = []   # Of the blocks.
        self.next = 0
        try:
            self.ids = manifest_block_ids(directory)
            with open(os.path.join(directory, MANIFEST)) as f:
                entries = json.load(f)
            end, names = 0, set()
            for number, entry in enumerate(entries):
                if number % 2:
                    size, _ = trailing_length(bytes(self.parts[-1][-TAIL_BYTES:]))
                    if size is None or entry[0] != self.ids[number // 2]:
                        raise StoredFormError(f"A block has no length before it in '{directory}'.")
                    self.sizes.append(size)
                    end += size
                    continue
                if type(entry) is not int:
                    raise StoredFormError(f"{MANIFEST} of '{directory}' has no part before a block.")
                # A part that is named many times would be in memory many times.
                if entry in names:
                    raise StoredFormError(f"{MANIFEST} of '{directory}' names a part two times.")
                names.add(entry)
                with open(os.path.join(directory, str(entry)), "rb") as f:
                    self.parts.append(memoryview(f.read()))
                self.starts.append(end)
                end += len(self.parts[-1])
        except (InvalidBlockIdError, StoredFormError):
            raise
        except (ValueError, TypeError, IndexError, KeyError) as e:
            raise StoredFormError(f"{MANIFEST} of '{directory}' does not have the right form.") from e
        if len(self.parts) == len(self.sizes):  # The last entry is a block.
            self.parts.append(memoryview(b""))
            self.starts.append(end)
        self.end = end

    def pieces(self, kind: Descriptor) -> List[Piece]:
        return self._message(0, self.end, kind, False, 0)[0]

    def _slice(self, start: int, end: int) -> memoryview:
        base = self.starts[self.next]
        return self.parts[self.next][start - base:end - base]

    def _varint(self, at: int) -> Tuple[int, int]:
        """The varint at ``at``, and the position after it."""
        part, index = self.parts[self.next], at - self.starts[self.next]
        value = 0
        for shift in range(0, 70, 7):
            if not 0 <= index < len(part):
                break
            byte = part[index]
            index += 1
            value |= (byte & 0x7F) << shift
            if not byte & 0x80:
                return value, self.starts[self.next] + index
        raise StoredFormError("A field before a block cannot be read.")

    def _message(self, start: int, end: int, kind: Descriptor, in_bibliography: bool,
                 depth: int) -> Tuple[List[Piece], int]:
        """The pointer form of the message from ``start`` to ``end``, and its length."""
        if depth > _MAX_DEPTH:
            raise StoredFormError("A block is in too many messages.")
        out: List[Piece] = []
        size, at, copied = 0, start, start

        def add(piece, length):
            nonlocal size
            out.append(piece)
            size += length

        while self.next < len(self.sizes):
            block = self.starts[self.next] + len(self.parts[self.next])
            block_end = block + self.sizes[self.next]
            # An empty block can be at the end of its message.
            if block > end or block == end < block_end:
                break
            if at > block or block_end > end:
                raise StoredFormError("A block is not a complete field.")
            tag, at = self._varint(at)
            wire = tag & 7
            if wire == _VARINT:
                _, at = self._varint(at)
                continue
            if wire in (_FIXED64, _FIXED32):
                at += 8 if wire == _FIXED64 else 4
                continue
            if wire != _BYTES:
                raise StoredFormError("A field before a block cannot be read.")
            of_length = at
            length, content = self._varint(at)
            at = content + length
            is_block = content == block and at == block_end
            if (at < block or at == block < block_end) and not is_block:
                continue
            if at > end:
                raise StoredFormError("A field is longer than its message.")
            field = kind.fields_by_number.get(tag >> 3)
            if field is None:
                raise StoredFormError("A block is in a field that is not known.")
            add(self._slice(copied, of_length), of_length - copied)
            if is_block:
                found = Block(self.ids[self.next], length, _is_text(field, in_bibliography))
                self.next += 1
                pointer = len(found.pointer())
                add(encode_bytes(pointer), len(encode_bytes(pointer)))
                add(found, pointer)
            else:
                inner, inner_size = self._message(
                    content, at, _type_of(field), in_bibliography or field.name == "bibliography",
                    depth + 1)
                add(encode_bytes(inner_size), len(encode_bytes(inner_size)))
                out += inner
                size += inner_size
            copied = at
        add(self._slice(copied, end), end - copied)
        return out, size


def _is_text(field: FieldDescriptor, in_bibliography: bool) -> bool:
    """True for a text of a bibliography, false for a filesystem or a file of one. No other
    field can be a block: the readers would take its pointer for its content."""
    if in_bibliography and field.name == "text" and field.containing_type.full_name == "celaut.Descriptor.Part":
        return True
    if field.name == "filesystem" or field.name == "file" and field.containing_type.name == "ItemBranch":
        return False
    raise StoredFormError(f"The field {field.full_name} cannot be a block.")


def _type_of(field: FieldDescriptor) -> Descriptor:
    """The type of the message in ``field``. ``Container.filesystem`` has the bytes of one."""
    if field.message_type is not None:
        return field.message_type
    if field.name == "filesystem":
        return _FILESYSTEM
    raise StoredFormError(f"A part of the field {field.full_name} cannot be a block.")
