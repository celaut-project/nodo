"""A ``Signed`` of the database, read with no big text in memory.

The database holds the form of ``descriptor_store.compact``: a stub in place of each entry of
a bibliography. :func:`open_stored` writes the bytes that the signer signed to a file of the
cache directory, one piece at a time, and gives the ``received_signed.ReceivedSigned`` of that
file. It is for a ``Signed`` whose content holds no other ``Signed`` (an execution receipt):
a stub in the content stays as it is.
"""
from __future__ import annotations

import os
import shutil
from typing import Iterator

from protos import celaut_pb2 as celaut
from src.utils import descriptor_store, formal_parts, received_signed

_SIGNED_BODY = celaut.Signed.DESCRIPTOR.fields_by_name["body"].number
_BIBLIOGRAPHY = celaut.Signed.Body.DESCRIPTOR.fields_by_name["bibliography"].number
_PARTS = celaut.Descriptor.DESCRIPTOR.fields_by_name["parts"].number
_TEXT = celaut.Descriptor.Part.DESCRIPTOR.fields_by_name["text"].number


def _header(number: int, length: int) -> bytes:
    """The bytes before the value of a field of ``length`` bytes."""
    return received_signed._encode(number << 3 | 2) + received_signed._encode(length)


def _entry(entry) -> tuple:
    """``(length, pieces)`` of one bibliography entry: a ``Descriptor``, or the list of parts
    of ``descriptor_store.lazy_bibliography``. ``pieces()`` gives its serialized form."""
    if isinstance(entry, celaut.Descriptor):
        raw = entry.SerializeToString()
        return len(raw), lambda: (raw,)
    items = []  # ``(bytes before the text, text or None)``
    for kind, value in map(formal_parts.unpack, entry):
        if isinstance(value, formal_parts.Content):
            text = _header(_TEXT, value.size)
            items.append((_header(_PARTS, len(text) + value.size) + text, value))
        else:
            one = celaut.Descriptor()
            setattr(formal_parts.parts_of(one).add(), kind, value)
            items.append((one.SerializeToString(), None))

    def pieces() -> Iterator[bytes]:
        for before, text in items:
            yield before
            if text is not None:
                yield from text.chunks()

    return sum(len(before) + (text.size if text is not None else 0)
               for before, text in items), pieces


def _body_fields(raw: bytes) -> list:
    """``(number, bytes)`` of each field of a serialized ``Signed.Body``, header included.
    Each field of this message has a length."""
    out, at = [], 0
    while at < len(raw):
        tag = received_signed._varint(raw, at, len(raw))
        length = None if tag is None or tag[0] & 7 != 2 else received_signed._varint(
            raw, tag[1], len(raw))
        if length is None or length[1] + length[0] > len(raw):
            raise descriptor_store.DescriptorStoreError("a stored body cannot be read")
        after = length[1] + length[0]
        out.append((tag[0] >> 3, raw[at:after], raw[length[1]:after]))
        at = after
    return out


def open_stored(stored: bytes):
    """The ``Signed`` of the stored bytes ``stored``: a ``ReceivedSigned``, or a plain
    ``Signed`` in the cases of ``received_signed.receive``. Raises as
    ``descriptor_store.expand`` does."""
    signed = celaut.Signed.FromString(bytes(stored))
    fields = _body_fields(signed.body)
    entries = iter(descriptor_store.lazy_bibliography(
        [celaut.Descriptor.FromString(value)
         for number, _, value in fields if number == _BIBLIOGRAPHY]))
    body = []  # ``(length, pieces)``
    for number, whole, _ in fields:
        if number == _BIBLIOGRAPHY:
            length, pieces = _entry(next(entries))
            header = _header(_BIBLIOGRAPHY, length)
            body.append((len(header), lambda header=header: (header,)))
            body.append((length, pieces))
        else:
            body.append((len(whole), lambda whole=whole: (whole,)))

    directory = received_signed.generate_random_dir()
    try:
        path = os.path.join(directory, "expanded")
        with open(path, "wb") as f:
            f.write(_header(_SIGNED_BODY, sum(length for length, _ in body)))
            for _, pieces in body:
                f.writelines(pieces())
            f.write(celaut.Signed(signature=signed.signature).SerializeToString())
        walk = received_signed._walk(path)
        if walk is None:
            return received_signed._in_memory(path)
        received, directory = received_signed.ReceivedSigned(directory, walk), None
        return received
    finally:
        if directory is not None:
            shutil.rmtree(directory, ignore_errors=True)
