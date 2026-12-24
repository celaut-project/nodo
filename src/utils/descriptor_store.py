"""Descriptors by reference: the database never holds the bytes of a bibliography (#777).

A ``Signed`` carries the descriptors of its formals in ``Signed.Body.bibliography``, with
their documents. Before a node writes a ``Signed`` in the database, :func:`compact` puts a
reference in place of each entry. :func:`expand` puts the entry back, with the exact bytes
that the signer signed. Both take the serialized message of a column, and find each
bibliography in it at any depth.

**Reference.** ``<type>:<digest>`` of the bytes of the whole descriptor, with blake2b-256.
It is not the id of its authoring formal. The indexes of the references of a descriptor
belong to one bibliography, so the digest is over the descriptor with each index at 0, and the row keeps the indexes.

**Where the bytes are.** A descriptor of ``contract/descriptors/`` is read from there. Any
other one is a file of ``${main.STORAGE}/descriptors/``, named by its reference. A read
checks the digest.

**The stored form** is the same protobuf message. Each entry of a bibliography is a stub:
an empty text part (the mark of a stub), a text part with the reference, and the reference
parts of the descriptor. A valid descriptor has no empty text part, so the mark is exact.
"""
from __future__ import annotations

import functools
import hashlib
import os
import re
import time
import uuid
from typing import Iterable, Set

from protos import celaut_pb2 as celaut
from src.utils import descriptor_file
from src.utils.config import ConfigManager
from src.utils.formal_parts import parts_of

FOLDER = "descriptors"
# A file of the store that no row names is kept for this long: a writer makes the file
# before it writes the row.
GARBAGE_AGE_SECONDS = 60 * 60


class DescriptorStoreError(ValueError):
    """A message cannot be stored by reference, or cannot be read back."""


class MissingDescriptor(DescriptorStoreError):
    """A reference has no file, or its file does not have its digest."""


def store_dir() -> str:
    return os.path.join(ConfigManager().get("STORAGE"), FOLDER)


def reference(data: bytes) -> str:
    """``<type>:<digest>`` of the bytes of a descriptor."""
    return descriptor_file.formal_id(data)


# -- One descriptor -------------------------------------------------------------------------

def _ref_parts(descriptor):
    return [p for p in parts_of(descriptor) if p.WhichOneof("part") == "ref"]


def _canonical(descriptor) -> bytes:
    """The bytes of ``descriptor`` that do not depend on its bibliography."""
    copy = celaut.Descriptor()
    copy.CopyFrom(descriptor)
    for part in _ref_parts(copy):
        part.ref = 0
    return copy.SerializeToString()


@functools.lru_cache(maxsize=None)
def _contract() -> dict:
    """``{reference: index}`` of the descriptors of ``contract/descriptors/``."""
    view = descriptor_file.catalog_view()
    return {reference(_canonical(view[i])): i for i in range(len(view))}


def _file_bytes(path: str, ref: str):
    """The bytes of the file at ``path`` if they have the digest of ``ref``, else None."""
    try:
        with open(path, "rb") as f:
            data = f.read()
    except FileNotFoundError:
        return None
    return data if reference(data) == ref else None


def _put(descriptor) -> str:
    """The reference of ``descriptor``. After this call, :func:`_get` can read it."""
    data = _canonical(descriptor)
    ref = reference(data)
    if ref in _contract():
        return ref
    path = os.path.join(store_dir(), ref)
    if _file_bytes(path, ref) is not None:
        os.utime(path)  # A row is about to name it: the garbage collection must wait.
        return ref
    os.makedirs(store_dir(), exist_ok=True)
    staging = f"{path}.tmp-{uuid.uuid4().hex}"
    try:
        with open(staging, "wb") as f:
            f.write(data)
        os.replace(staging, path)
    finally:
        if os.path.exists(staging):
            os.remove(staging)
    return ref


def _get(ref: str):
    index = _contract().get(ref)
    if index is not None:
        out = celaut.Descriptor()
        out.CopyFrom(descriptor_file.catalog_view()[index])
        return out
    data = _file_bytes(os.path.join(store_dir(), ref), ref)
    if data is None:
        raise MissingDescriptor(f"no file of this node has the descriptor {ref}")
    return celaut.Descriptor.FromString(data)


def _is_reference(text: str) -> bool:
    return re.fullmatch(f"{descriptor_file.hash_type()}:[0-9a-f]{{64}}", text) is not None


def _is_stub(descriptor) -> bool:
    """A stub starts with an empty text part, then a text part with a reference. No valid
    descriptor has an empty text part (it is not in normal form), so a stored entry cannot
    be a stub by accident. The format of the reference is checked before it names a file."""
    parts = parts_of(descriptor)
    return (len(parts) > 1
            and parts[0].WhichOneof("part") == "text" and not parts[0].text
            and parts[1].WhichOneof("part") == "text"
            and _is_reference(parts[1].text.decode("utf-8", "replace")))


def _stub(descriptor):
    """The empty text part that marks a stub, the reference as a text part, and the
    reference parts of ``descriptor``."""
    out = celaut.Descriptor()
    parts_of(out).add().text = b""
    parts_of(out).add().text = _put(descriptor).encode()
    for part in _ref_parts(descriptor):
        parts_of(out).add().ref = part.ref
    return out


def _restore(stub):
    if not _is_stub(stub):
        return stub  # Not a stub: an entry that was never compacted.
    ref = parts_of(stub)[1].text.decode()
    out = _get(ref)
    parts, indexes = _ref_parts(out), [p.ref for p in _ref_parts(stub)]
    if len(parts) != len(indexes):
        raise DescriptorStoreError(f"the stored indexes do not fit the descriptor {ref}")
    for part, index in zip(parts, indexes):
        part.ref = index
    return out


# -- The messages that hold a Signed --------------------------------------------------------

def _replace(entries, change) -> bool:
    new = [change(entry) for entry in entries]
    if all(a.SerializeToString() == b.SerializeToString() for a, b in zip(entries, new)):
        return False
    del entries[:]
    entries.extend(new)
    return True


def _nested(data: bytes, cls, compacting: bool):
    """The new bytes of a field that holds a serialized ``cls``, or None if no change."""
    try:
        message = cls.FromString(data)
    except Exception:
        return None
    return message.SerializeToString() if _walk(message, compacting) else None


def _walk_content(body, compacting: bool) -> bool:
    """Walk the content of a body, if its type can hold a ``Signed``. The bibliography of
    ``body`` must hold its descriptors: the type is read from the context."""
    from src.identity import schemas

    for cls in (celaut.BalanceStatement, celaut.ReputationProof):
        if schemas.is_schema_of(body.context, cls.DESCRIPTOR.full_name, body.bibliography):
            new = _nested(body.content, cls, compacting)
            if new is None:
                return False
            body.content = new
            return True
    return False


def _walk(message, compacting: bool) -> bool:
    """Change each bibliography in ``message``, in place. True if one changed."""
    changed = False
    if isinstance(message, celaut.Signed):
        new = _nested(message.body, celaut.Signed.Body, compacting)
        if new is not None:
            message.body = new
            changed = True
    elif isinstance(message, celaut.Signed.Body):
        if compacting:
            changed = _walk_content(message, compacting)
            changed |= _replace(message.bibliography, _stub)
        else:
            changed = _replace(message.bibliography, _restore)
            changed |= _walk_content(message, compacting)
    elif isinstance(message, celaut.ReputationProof):
        for opinion in message.opinions:
            # A fault report holds a FaultEvidence. Other content has no evidence.
            new = _nested(opinion.content, celaut.FaultEvidence, compacting)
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
            changed = _replace(message.bibliography, _stub if compacting else _restore)
        else:
            nested = []
        for signed in nested:
            changed |= _walk(signed, compacting)
    return changed


def _convert(data: bytes, cls, compacting: bool) -> bytes:
    new = _nested(data, cls, compacting)
    return data if new is None else new


def compact(data: bytes, cls=celaut.Signed) -> bytes:
    """The bytes to store for ``data``, a serialized ``cls``: a reference in place of each
    entry of each bibliography. The files are in the store when this returns. Bytes with no
    bibliography come back as they are.

    Raises :class:`DescriptorStoreError` if :func:`expand` would not give ``data`` again
    (an encoding that is not the one of this library): the signature would not verify.
    """
    data = bytes(data)
    stored = _convert(data, cls, True)
    if stored != data and expand(stored, cls) != data:
        raise DescriptorStoreError(
            f"a {cls.__name__} with this encoding cannot be stored by reference")
    return stored


def expand(stored: bytes, cls=celaut.Signed) -> bytes:
    """The bytes of which :func:`compact` made ``stored``. Raises
    :class:`MissingDescriptor` if a descriptor is not on this node."""
    return _convert(bytes(stored), cls, False)


# -- Garbage --------------------------------------------------------------------------------

def references_in(stored: bytes) -> Set[str]:
    """Each reference that the stored bytes name, at any depth. A reference is literal text
    in the stored form, so this needs no file of the store."""
    pattern = descriptor_file.hash_type().encode() + b":[0-9a-f]{64}"
    return {m.decode() for m in re.findall(pattern, bytes(stored))}


def collect_garbage(used: Iterable[str], min_age: float = GARBAGE_AGE_SECONDS) -> int:
    """Delete each file of the store that is not in ``used`` and is older than ``min_age``
    seconds. Returns how many."""
    used, folder, removed = set(used), store_dir(), 0
    if not os.path.isdir(folder):
        return 0
    limit = time.time() - min_age
    for name in os.listdir(folder):
        path = os.path.join(folder, name)
        if name not in used and os.path.getmtime(path) <= limit:
            os.remove(path)
            removed += 1
    return removed
