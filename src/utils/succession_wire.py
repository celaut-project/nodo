"""A ``Succession`` as one object of a bee-rpc stream, with the documents of its two schemes as
blocks (#730).

A ``Signed`` holds the documents of its signature scheme in its bibliography: most of its bytes,
and the same for each key of one scheme. ``descriptor_blocks.to_wire`` turns a ``Signed`` of the
top level of a stream into blocks, so that a receiver that holds a block does not get it again.
It does not look inside another message, and a ``Succession`` is a message with two ``Signed``.

This module makes the ``Dir`` of a ``Succession`` with the general builder of bee-rpc
(``block_builder.build_multiblock``), which finds a block pointer in a nested message. The body
of each ``Signed`` is a block (``descriptor_blocks._body_block``: a block that holds the
documents as blocks), and the ``Dir`` has the signatures and the pointers. The expansion of the
``Dir`` is the bytes of the ``Succession``, so the receiver gets the same message and the same
bytes that were signed. ``descriptor_blocks.wire`` leaves a ``Dir`` that it does not know as it
is, so nothing in that module changes.
"""
from __future__ import annotations

import shutil
from typing import Iterable, Iterator, Optional

from bee_rpc import block_builder
from bee_rpc.client import Dir

from protos import succession_pb2
from src.utils import descriptor_blocks
from src.utils.logger import LOGGER

_NAMES = ("by_old", "by_new")


def to_dir(succession: succession_pb2.Succession) -> Optional[Dir]:
    """The transport form of ``succession``. ``None`` if no body of it has a document that goes
    as a block (the message then goes as it is), or if it cannot be made: the plain message is
    valid. The caller removes the directory of the result after it sends it (:func:`wire`)."""
    try:
        pointers = succession_pb2.Succession()
        blocks = []
        for name in _NAMES:
            if not succession.HasField(name):
                continue
            signed = getattr(succession, name)
            target = getattr(pointers, name)
            target.signature = signed.signature
            body = bytes(signed.body)
            body_id = descriptor_blocks._body_block(body) if body else None
            if body_id is None:
                target.body = body
                continue
            if body_id not in blocks:
                blocks.append(body_id)
            target.body = descriptor_blocks.block_pointer(block_id=body_id).SerializeToString()
        if not blocks:
            return None
        # A ``str`` field counts characters, not bytes, in the block builder: see
        # ``descriptor_blocks._bytes_class``.
        clone = descriptor_blocks._bytes_class(succession_pb2.Succession.DESCRIPTOR).FromString(
            pointers.SerializeToString())
        _, directory = block_builder.build_multiblock(
            pf_object_with_block_pointers=clone, blocks=blocks)
        return Dir(dir=directory, _type=succession_pb2.Succession)
    except Exception as e:
        LOGGER(f"The transport form of a succession was not made: {e}. It goes with the "
               f"documents inline.")
        return None


def wire(items: Iterable) -> Iterator:
    """``items`` with each ``Succession`` in its transport form (:func:`to_dir`). Other items,
    and a ``Succession`` that has no form, go as they are. The generator removes the directory
    of an item after the sender reads it, as ``descriptor_blocks.wire`` does."""
    for item in items:
        made = to_dir(item) if isinstance(item, succession_pb2.Succession) else None
        if made is None:
            yield item
            continue
        try:
            yield made
        finally:
            shutil.rmtree(str(made.dir), ignore_errors=True)
