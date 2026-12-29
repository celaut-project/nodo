"""Where the big texts of the bibliographies are in a serialized message.

A peer can send the big texts of a bibliography inline. ``descriptor_blocks.with_text_blocks``
moves them to blocks. This module finds them. It reads the headers of the protobuf fields of the
message, and it skips each content that cannot hold a text of a bibliography. It does not parse
the message, and it holds one buffer of it.

The message is a list of :class:`Segment`: the bytes of its parts and its blocks, in order.
"""
import bisect
from functools import lru_cache
from typing import Dict, List, NamedTuple, Optional, Sequence, Tuple

from google.protobuf.descriptor import Descriptor

_BUFFER = 64 * 1024
# The limit of the protobuf parser for a message in a message.
_MAX_DEPTH = 100
_VARINT, _FIXED64, _BYTES, _FIXED32 = 0, 1, 2, 5
_PART = "celaut.Descriptor.Part"


class WireError(ValueError):
    """The bytes are not a message that the node can read."""


class NotMinimal(WireError):
    """A length on the way to a big text has more bytes than necessary. It is a message, but
    bee-rpc writes each such length again with no extra byte, so it has no pointer form."""


class Segment(NamedTuple):
    """``length`` bytes of the message, from ``start``. They are in the file ``path`` from
    ``offset``. For a block that stays, ``entry`` is its entry of ``_.json``, and the walker
    does not read its bytes."""
    start: int
    length: int
    path: str
    offset: int = 0
    entry: Optional[list] = None


class Text(NamedTuple):
    """A big text that is inline. ``positions`` has the place of the length of each field that
    holds it, the outer one first, as ``_.json`` gives them."""
    start: int
    length: int
    positions: List[int]


@lru_cache(maxsize=None)
def _reaches(kind: Descriptor) -> bool:
    """True if a message of ``kind`` can hold a message with a bibliography."""
    seen, pending = set(), [kind]
    while pending:
        current = pending.pop()
        for field in current.fields:
            child = field.message_type
            if field.name == "bibliography" and child is not None:
                return True
            if child is not None and child.full_name not in seen:
                seen.add(child.full_name)
                pending.append(child)
    return False


@lru_cache(maxsize=None)
def _table(kind: Descriptor, in_bibliography: bool) -> Dict[int, Optional[tuple]]:
    """The fields of ``kind`` that the walker reads, by number: ``(kind, in_bibliography)`` of
    a message to go into, or None for a text of a bibliography."""
    out: Dict[int, Optional[tuple]] = {}
    for field in kind.fields:
        if in_bibliography and kind.full_name == _PART and field.name == "text":
            out[field.number] = None
        elif field.message_type is not None and not field.message_type.GetOptions().map_entry:
            inside = in_bibliography or field.name == "bibliography"
            if inside or _reaches(field.message_type):
                out[field.number] = (field.message_type, inside)
    return out


class _Reader:
    """The bytes of the headers of the fields, one buffer at a time."""

    def __init__(self, segments: Sequence[Segment]):
        self.segments = [s for s in segments if s.length]
        self.starts = [s.start for s in self.segments]
        self.blocks = [s for s in self.segments if s.entry is not None]
        self.block_starts = [s.start for s in self.blocks]
        self.start = 0
        self.data = b""

    def byte(self, at: int) -> int:
        index = at - self.start
        if not 0 <= index < len(self.data):
            segment = self.segments[bisect.bisect_right(self.starts, at) - 1]
            if segment.entry is not None:
                raise WireError("A block is not a complete field.")
            with open(segment.path, "rb") as f:
                f.seek(segment.offset + at - segment.start)
                self.data = f.read(min(_BUFFER, segment.start + segment.length - at))
            if not self.data:
                raise WireError("The message is shorter than it was.")
            self.start, index = at, 0
        return self.data[index]

    def varint(self, at: int, end: int) -> Tuple[int, int, bool]:
        """``(value, position after it, True if it has no more bytes than necessary)``."""
        value = 0
        for n in range(10):
            if at + n >= end:
                break
            byte = self.byte(at + n)
            value |= (byte & 0x7F) << (7 * n)
            if not byte & 0x80:
                return value, at + n + 1, not n or byte != 0
        raise WireError("A varint does not end.")

    def block_in(self, start: int, end: int) -> Optional[Segment]:
        """The first block that has a byte from ``start`` to ``end``."""
        index = bisect.bisect_right(self.block_starts, start)
        if index and self.blocks[index - 1].start + self.blocks[index - 1].length > start:
            return self.blocks[index - 1]
        if index < len(self.blocks) and self.blocks[index].start < end:
            return self.blocks[index]
        return None


def find(segments: Sequence[Segment], kind: Descriptor, minimum: int) -> List[Text]:
    """Each inline text of a bibliography with ``minimum`` bytes or more, in a message of
    ``kind``, at any depth, in order.

    Raises :class:`WireError` for bytes that are not such a message, also for a group
    (proto3 has none), and :class:`NotMinimal`.
    """
    reader = _Reader(segments)
    end = segments[-1].start + segments[-1].length if segments else 0
    found: List[Text] = []
    # One frame for each message that is open: its end, its fields, the place of its length,
    # and True if that length has no extra byte.
    stack = [(end, _table(kind, False), 0, True)]
    at = 0
    while stack:
        end, table, _, _ = stack[-1]
        if at >= end:
            stack.pop()
            continue
        tag, at, _ = reader.varint(at, end)
        number, wire = tag >> 3, tag & 7
        if not number:
            raise WireError("A key of a field is not valid.")
        if wire == _VARINT:
            at = reader.varint(at, end)[1]
        elif wire == _FIXED64:
            at += 8
        elif wire == _FIXED32:
            at += 4
        elif wire == _BYTES:
            of_length = at
            length, content, minimal = reader.varint(at, end)
            at = content + length
            if at <= end and number in table:
                target = table[number]
                block = reader.block_in(content, at)
                # A block that is the whole content stays. The check of the stored form
                # says if the field can have one.
                whole = block is not None and (block.start, block.length) == (content, length)
                if target is not None:
                    if length and not whole:
                        if len(stack) >= _MAX_DEPTH:
                            raise WireError("The message has too many messages in messages.")
                        stack.append((at, _table(*target), of_length, minimal))
                        at = content
                elif length >= minimum and not whole:
                    if block is not None:
                        raise WireError("A block is not a complete field.")
                    if not (minimal and all(frame[3] for frame in stack)):
                        raise NotMinimal("A length has more bytes than necessary.")
                    positions = [frame[2] for frame in stack[1:]] + [of_length]
                    found.append(Text(content, length, positions))
        else:  # A group, or no wire type.
            raise WireError("A key of a field is not valid.")
        if at > end:
            raise WireError("A field is longer than its message.")
    return found
