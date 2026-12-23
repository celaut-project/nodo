"""The transport form of an artifact with descriptors: the big texts as bee-rpc blocks.

The bibliography of an artifact holds the whole closure of its descriptors, with the
documents. A Signed Peer holds about 25 MB. A descriptor has no hash in the contract, so a
document has no name on the wire. The transport must not send the same document again and
again. For this reason each text part of ``MIN_BLOCK_TEXT`` bytes or more goes as a bee-rpc
block, in a descriptor of any kind. A node that holds the block does not receive it again. A
node that does not hold it receives it one time. The hash of a block is only in bee-rpc. It
is not in the contract.

This module makes that form when a node sends. It never changes what a node signs or hashes.
It also reads the form (the reader).

- The artifact in memory keeps the texts inline. Its bytes are the expanded bytes.
- A service in the registry has a block pointer in place of each big text in ``wbp.bin``
  (``expand_bibliography``). ``storage:prune_blocks`` keeps each block that a stored
  service points to, and the blocks of the contract (``contract_block_ids``). The
  database does not use this form: it names each descriptor (src/utils/descriptor_store.py).
- A message that a node gets in memory, or in Dir mode with ``read_message``, has the
  expanded bytes. bee-rpc expands the blocks.
- The signature of a Signed covers the bytes of Signed.body. The id of a Service is the hash
  of the bytes of the Service. Both are computed on the expanded bytes, before this module
  runs (src/identity/signed.py, src/packers/zip_with_dockerfile.py).
- A block pointer expands to the exact bytes of its block. The reader gets the bytes that
  were signed or hashed. The reader verifies and compares the expanded bytes. It does not
  need to know how a part traveled.

What goes as blocks (to_wire), and where BeeClient calls it (wire):

- A Signed. Signed.body is a bytes field that holds a serialized Body. If the body has block
  pointers, the body is a block that holds blocks (a multiblock). The packer does the same
  for Service.container.filesystem. The signature goes before the body in the stream.
- A message with a bibliography as its last field (Payment, PoWRequired, Service). The stream
  has the other fields first. A multiblock with the bibliography follows. The expanded bytes
  are the same as the bytes of the message, because the bibliography is the last field.
- A stored service (a Dir): the big texts are blocks beside the block of the filesystem.

A reader that parses a message in memory ends the message at the end of the first block that
is not inside another block. For this reason one block can end a message, and no byte can
follow it. The two forms above put the blocks last.

Who can skip a block:

A skip request goes in the direction of the response. The receiver of a message sends it to
the sender, and the sender (with ``block_skip``) stops the body of each block that the
receiver holds.

- A response. The caller sends a skip request for each block that it holds. GetPeerInfo and
  ListPeers use block_skip. The caller that holds a block does not receive its bytes again.
- A request, when the handler reads it with ``client_gate.parse_with_client_skipping``
  (IntroducePeer, Payable, LocateShare, ResolveNetwork and GetResourceAvailability). That
  function reads the request on a worker thread, so the handler thread can send the skip
  requests while it reads. A caller that uses ``block_skip`` stops each block that the peer
  holds. The handler stops reading when it has the payload and the Client, because
  ``block_skip`` keeps the request open until the response ends. A caller without
  ``block_skip`` sends each block in full. The receiver gets the same bytes in both cases.
- GenerateClient, in both directions. The caller that sends a Client uses ``block_skip``
  and holds the blocks of the PoWRequired answer, so the answer is small. The handler stops
  reading when it holds the Client (it waits a short time for a binding that is on its way).
  A caller without a Client keeps the old form, with no ``block_skip``.
- ResolveNetwork, in both directions. The answer has the documents of the network and of the
  protocols of the peers. A caller with no ``client_id`` (a guest) has no ``block_skip``, and
  it gets each block in full.
- The other requests send each block in full. Their handlers read the request until it ends.

A node that gets a response with Dir mode (keep_blocks) keeps each block in its block
directory. The node does not receive that block again.

If the form cannot be made, the artifact goes inline. The inline form is always valid.
"""
from __future__ import annotations

import collections
import hashlib
import json
import os
import shutil
import threading
import uuid
import warnings
from typing import Iterable, Iterator, List, Optional, Set

from bee_rpc import block_builder
from bee_rpc.client import Dir, generate_random_dir
from bee_rpc import buffer_pb2
from bee_rpc.reader import read_block, read_multiblock_directory
from bee_rpc.utils import (
    METADATA_FILE_NAME, WITHOUT_BLOCK_POINTERS_FILE_NAME, Enviroment, block_id_from_pointer,
    block_pointer, encode_bytes,
)
from google.protobuf.descriptor import FieldDescriptor
from google.protobuf.message import Message

from protos import celaut_pb2 as celaut
from src.utils import block_tree
from src.utils.logger import LOGGER

# A text part of this size or more goes as a block, in each entry. Two nodes do not have to
# agree on it: the receiver expands the blocks of any sender to the same bytes. A smaller text
# goes inline: the skip request for it usually arrives too late to save bytes, and its block
# delays the skip requests for the big ones. Keep this value above ``_MAX_POINTER_BYTES``, so
# that a block pointer never becomes a block.
MIN_BLOCK_TEXT = 64 * 1024

_DESCRIPTOR = "celaut.Descriptor"

_lock = threading.Lock()
# The id of the block of a text, by a fast fingerprint of the text. The same document is in
# the body of each peer. With this memo the node does not compute the slow hash again. A hit
# counts only if the block is still in the block directory.
_text_ids: "collections.OrderedDict[tuple, str]" = collections.OrderedDict()
# The id of the block of a serialized message, by a fingerprint of its bytes.
_body_ids: "collections.OrderedDict[bytes, str]" = collections.OrderedDict()
_MEMO_SIZE = 256


# ---------------------------------------------------------------------------
# Blocks in the block directory
# ---------------------------------------------------------------------------

def _path(block_id: str) -> str:
    return os.path.join(Enviroment.block_dir, block_id)


def _fingerprint(data: bytes) -> bytes:
    return hashlib.blake2b(data, digest_size=16).digest()


def _remember(memo: "collections.OrderedDict", key, value) -> None:
    with _lock:
        memo[key] = value
        memo.move_to_end(key)
        while len(memo) > _MEMO_SIZE:
            memo.popitem(last=False)


def ensure_block(data: bytes) -> str:
    """The id of the block of ``data``. After this call the block is in the block directory.

    The id is the hash of ``data`` with the algorithm that bee-rpc uses for blocks
    (``Enviroment.hash_factory``). The file has its id as name only when it is complete.
    """
    return _ensure_block(data)[0]


def _ensure_block(data: bytes):
    """``(block id, True if this call wrote the block)``."""
    data = bytes(data)
    key = (len(data), _fingerprint(data))
    with _lock:
        known = _text_ids.get(key)
    if known is not None and os.path.isfile(_path(known)):
        return known, False
    block_id = Enviroment.hash_factory(data).hexdigest()
    destination = _path(block_id)
    created = not os.path.exists(destination)
    if created:
        os.makedirs(Enviroment.block_dir, exist_ok=True)
        staging = f"{destination}.tmp-{uuid.uuid4().hex}"
        try:
            with open(staging, "wb") as f:
                f.write(data)
            os.replace(staging, destination)
        finally:
            if os.path.exists(staging):
                os.remove(staging)
    _remember(_text_ids, key, block_id)
    return block_id, created


def _install_directory(block_id: bytes, directory: str) -> None:
    """Move a multiblock directory from ``build_multiblock`` into the block directory.

    The directory has its id as name only when it is complete. If another call stored the
    same block, this call removes its copy.
    """
    destination = _path(block_id.hex())
    source = directory.rstrip(os.sep)
    if os.path.exists(destination):
        shutil.rmtree(source, ignore_errors=True)
        return
    os.makedirs(Enviroment.block_dir, exist_ok=True)
    staging = f"{destination}.tmp-{uuid.uuid4().hex}"
    shutil.move(source, staging)
    try:
        os.rename(staging, destination)
    except OSError:
        shutil.rmtree(staging, ignore_errors=True)
        if not os.path.exists(destination):
            raise


# ---------------------------------------------------------------------------
# Which text parts go as blocks
# ---------------------------------------------------------------------------

def _is_text(part) -> bool:
    return part.WhichOneof("part") == "text"


def _is_block_text(text: bytes) -> bool:
    """True if a text part of a bibliography goes as a block: it has ``MIN_BLOCK_TEXT`` bytes
    or more. The kind of its descriptor does not matter.

    This is the only rule. The writer (``_block_bibliography``) and the blocks that the node
    holds (``_contract_texts``) use it. If the two were different, a peer would send blocks
    that this node does not ask to skip.
    """
    return len(text) >= MIN_BLOCK_TEXT


def _block_bibliography(bibliography, blocks: List[bytes]) -> bool:
    """Write a block pointer in place of each text of ``bibliography`` that goes as a block
    (``_is_block_text``). True if one part changed."""
    changed = False
    for entry in bibliography:
        for part in entry.formal:
            if not _is_text(part) or not _is_block_text(part.text):
                continue
            block_id = bytes.fromhex(ensure_block(part.text))
            if block_id not in blocks:
                blocks.append(block_id)
            part.text = block_pointer(block_id=block_id).SerializeToString()
            changed = True
    return changed


# ---------------------------------------------------------------------------
# Messages
# ---------------------------------------------------------------------------

def _has_bibliography(message) -> bool:
    field = message.DESCRIPTOR.fields_by_name.get("bibliography")
    return (field is not None and field.type == FieldDescriptor.TYPE_MESSAGE
            and field.message_type.full_name == _DESCRIPTOR)


def _block_of(message, raw: bytes) -> Optional[bytes]:
    """The id of the block of ``message`` (parsed from ``raw``), with the big texts of its
    bibliography as blocks inside it. None if no text goes as a block.

    The block is a multiblock: the message, with a pointer in place of each big text.
    Its id is the hash of the expanded bytes, which are ``raw``. The id does not depend on
    how the block travels.
    """
    key = _fingerprint(raw)
    with _lock:
        known = _body_ids.get(key)
    if known is not None and _body_block_is_complete(known):
        return bytes.fromhex(known)
    clone = type(message)()
    clone.CopyFrom(message)
    text_blocks: List[bytes] = []
    if not _block_bibliography(clone.bibliography, text_blocks):
        return None
    block_id, directory = block_builder.build_multiblock(
        pf_object_with_block_pointers=clone, blocks=text_blocks)
    try:
        _install_directory(block_id, directory)
    except Exception:
        shutil.rmtree(directory, ignore_errors=True)
        raise
    _remember(_body_ids, key, block_id.hex())
    return block_id


def _body_block(raw: bytes) -> Optional[bytes]:
    """The id of the block of the serialized ``Signed.Body`` ``raw``. None if the body has no
    text for a block, or if the block would not expand to the exact bytes of ``raw``."""
    try:
        body = celaut.Signed.Body.FromString(raw)
    except Exception:
        return None
    # A pointer replaces text in place. The block expands to ``raw`` only if ``raw`` is the
    # bytes that this parser writes (same order of fields, no padding).
    if body.SerializeToString() != raw:
        return None
    return _block_of(body, raw)


def _body_block_is_complete(block_id: str) -> bool:
    """True if the block of a body is in the block directory with each block that it names."""
    directory = _path(block_id)
    if not os.path.isfile(os.path.join(directory, METADATA_FILE_NAME)):
        return False
    try:
        return all(os.path.exists(_path(name)) for name in block_tree.manifest_block_ids(directory))
    except Exception:
        return False


def _write_directory(first: bytes, block_id: bytes, positions: List[int], plain: bytes,
                     message_type) -> Dir:
    """A multiblock directory with two items: the bytes ``first``, then the block ``block_id``.

    ``positions`` are the places in ``first`` where a length covers the block. ``plain`` is
    the message with the pointer, as ``build_multiblock`` writes it.
    """
    directory = generate_random_dir() + "/"
    try:
        with open(directory + "1", "wb") as f:
            f.write(first)
        with open(directory + METADATA_FILE_NAME, "w") as f:
            json.dump([1, [block_id.hex(), positions]], f)
        with open(directory + WITHOUT_BLOCK_POINTERS_FILE_NAME, "wb") as f:
            f.write(plain)
    except Exception:
        shutil.rmtree(directory, ignore_errors=True)
        raise
    return Dir(dir=directory, _type=message_type)


def _signed_to_wire(signed: celaut.Signed) -> Optional[Dir]:
    """The transport form of a ``Signed``: the body is a block that holds blocks.

    The signature goes first and the body goes last. The reader of a message in memory ends
    the message at the end of the first block that is not inside another one. For this
    reason no byte can follow the block of the body. The protobuf parser reads the fields
    in any order, and the signature does not cover the order of the fields of the Signed.
    """
    raw = bytes(signed.body)
    if not raw:
        return None
    body_id = _body_block(raw)
    if body_id is None:
        return None
    signature = celaut.Signed(signature=signed.signature).SerializeToString()
    pointer = block_pointer(block_id=body_id).SerializeToString()
    return _write_directory(
        first=signature + b"\x0a" + encode_bytes(len(raw)),
        block_id=body_id,
        positions=[len(signature) + 1],
        plain=signature + b"\x0a" + encode_bytes(len(pointer)) + pointer,
        message_type=celaut.Signed,
    )


def _tail_to_wire(message) -> Optional[Dir]:
    """The transport form of a message that has the bibliography as its last field.

    The stream has the other fields, then one block with the bibliography. The expanded
    bytes are the bytes of ``message``. None if the bibliography is not the last field or if
    no text goes as a block.
    """
    if not len(message.bibliography):
        return None
    holder = type(message)()
    holder.bibliography.extend(message.bibliography)
    tail = holder.SerializeToString()
    full = message.SerializeToString()
    if not full.endswith(tail):
        return None
    block_id = _block_of(holder, tail)
    if block_id is None:
        return None
    first = full[:len(full) - len(tail)]
    return _write_directory(first=first, block_id=block_id, positions=[], plain=first,
                            message_type=type(message))


def _dir_to_wire(item: Dir) -> Optional[Dir]:
    """The transport form of a message that is stored in a multiblock directory (a service
    of the registry). The stored ``wbp.bin`` has the message with its own block pointers."""
    directory = str(item.dir)
    stored = os.path.join(directory, WITHOUT_BLOCK_POINTERS_FILE_NAME)
    if (not isinstance(item.type, type) or not issubclass(item.type, Message)
            or not os.path.isfile(os.path.join(directory, METADATA_FILE_NAME))
            or not os.path.isfile(stored)):
        return None
    probe = item.type()
    if not _has_bibliography(probe):
        return None
    with open(stored, "rb") as f:
        raw = f.read()
    message = item.type.FromString(raw)
    if not len(message.bibliography) or message.SerializeToString() != raw:
        return None
    blocks = [bytes.fromhex(name) for name in block_tree.manifest_block_ids(directory)]
    if not _block_bibliography(message.bibliography, blocks):
        return None
    _, made = block_builder.build_multiblock(
        pf_object_with_block_pointers=message, blocks=blocks)
    return Dir(dir=made, _type=type(message))


def to_wire(item) -> Optional[Dir]:
    """The transport form of ``item`` as a ``Dir`` for ``serialize_to_buffer``. None if
    ``item`` goes as it is.

    The caller removes the directory of the result after it sends it (``wire`` does this).
    The expansion of the result is the bytes of ``item``. ``item`` is one of:

    - a ``Signed``: the body is a block that holds the blocks of its texts.
    - a message with the bibliography as its last field (``Payment``, ``PoWRequired``,
      ``Service``): the bibliography is a block at the end.
    - a ``Dir`` of a message that has a bibliography (a service in the registry): the
      big texts are blocks beside the block of the filesystem.

    Other messages go as they are.
    """
    try:
        if isinstance(item, Dir):
            return _dir_to_wire(item)
        if isinstance(item, celaut.Signed):
            return _signed_to_wire(item)
        if isinstance(item, Message) and _has_bibliography(item):
            return _tail_to_wire(item)
        return None
    except Exception as e:
        # The inline form is valid, so this is not a failure to send.
        LOGGER(f"The transport form of a {type(item).__name__} was not made: {e}. "
               f"It goes with the texts inline.")
        return None


def wire(items):
    """``items`` (a message, a ``Dir``, or an iterable of them) for ``serialize_to_buffer``,
    with each item in its transport form (``to_wire``).

    If ``items`` is empty, or a message that goes as it is, the result is ``items``.
    Other input gives a generator. The generator makes the transport form when the sender
    reads the item, and removes its directory after.
    """
    if items is None or (isinstance(items, (list, tuple)) and not items):
        return items
    if isinstance(items, (Message, Dir)):
        if isinstance(items, Dir) or isinstance(items, celaut.Signed) or _has_bibliography(items):
            return _each([items])
        return items
    if isinstance(items, (bytes, str)) or not hasattr(items, "__iter__"):
        return items
    return _each(items)


def _each(items: Iterable) -> Iterator:
    for item in items:
        made = to_wire(item)
        if made is None:
            yield item
            continue
        try:
            yield made
        finally:
            shutil.rmtree(str(made.dir), ignore_errors=True)


# ---------------------------------------------------------------------------
# Reading: the expanded form
# ---------------------------------------------------------------------------

# A pointer to a block is short. A text longer than this is never one.
_MAX_POINTER_BYTES = 256


def _pointer_id(text: bytes) -> Optional[str]:
    """The id of the block that ``text`` names, if ``text`` is exactly a block pointer. The
    block can be absent from this node. None for any other text."""
    if not text or len(text) > _MAX_POINTER_BYTES:
        return None
    try:
        pointer = buffer_pb2.Buffer.Block()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", category=RuntimeWarning)
            pointer.ParseFromString(bytes(text))
        block_id = block_id_from_pointer(pointer)
    except Exception:
        return None
    if not block_id or pointer.SerializeToString() != bytes(text):
        return None
    return block_id


def _pointed_block(text: bytes) -> Optional[str]:
    """The id of the block that ``text`` points to, if ``text`` is a pointer to a block that
    this node holds. None for any other text."""
    block_id = _pointer_id(text)
    if block_id is None or not os.path.exists(_path(block_id)):
        return None
    return block_id


class MissingBlock(Exception):
    """A text part points to a block that this node does not hold. The expanded bytes cannot
    be made."""


def expand_bibliography(bibliography, strict: bool = False) -> int:
    """Replace each text part that is a pointer to a block of this node with the content of
    the block. Return the number of parts that changed.

    A node stores a service with the pointers (``wbp.bin``) when a peer sends the texts
    as blocks. A reader of the service calls this function. Then it reads the same bytes
    that the peer hashed.

    With ``strict``, a text part that is a pointer to a block that this node does not hold
    raises ``MissingBlock``.
    """
    changed = 0
    for entry in bibliography:
        for part in entry.formal:
            if not _is_text(part):
                continue
            block_id = _pointed_block(part.text)
            if block_id is not None:
                part.text = b"".join(read_block(block_id=block_id, ignore_blocks=True))
                changed += 1
            elif strict and _pointer_id(part.text) is not None:
                raise MissingBlock(
                    f"The block {_pointer_id(part.text)} is not in the block directory.")
    return changed


def pointed_blocks(bibliography) -> List[str]:
    """The ids of the blocks that the text parts of ``bibliography`` point to, once each, in
    order. The blocks can be absent from this node."""
    found: List[str] = []
    for entry in bibliography:
        for part in entry.formal:
            if _is_text(part):
                block_id = _pointer_id(part.text)
                if block_id is not None and block_id not in found:
                    found.append(block_id)
    return found


def service_blocks(service_path: str) -> List[str]:
    """The ids of the blocks that the bibliography of the service stored at ``service_path``
    (a multiblock directory) points to: its big texts. Empty for a service that is one file
    or that has no pointer. These blocks are not part of the filesystem."""
    stored = os.path.join(str(service_path), WITHOUT_BLOCK_POINTERS_FILE_NAME)
    if not os.path.isfile(stored):
        return []
    try:
        with open(stored, "rb") as f:
            service = celaut.Service.FromString(f.read())
    except Exception:
        return []
    return pointed_blocks(service.bibliography)


# ---------------------------------------------------------------------------
# The blocks of the contract
# ---------------------------------------------------------------------------

def _contract_texts() -> Iterator[bytes]:
    """Each text of a file of ``contract/descriptors/`` that goes as a block
    (``_is_block_text``).

    It reads one file at a time, because the documents are big. It does not resolve the
    references of a file, because that reads all the files. Thus a file that it cannot read
    does not stop the other ones.
    """
    from src.utils import descriptor_file, formal_parts

    root = descriptor_file.ROOT
    for rel in descriptor_file.files(root):
        try:
            formal = descriptor_file.read(os.path.join(root, rel)).formal
        except Exception as e:
            LOGGER(f"The descriptor file {rel} was not read: {e}")
            continue
        for kind, value in formal_parts.to_parts(formal, descriptor_file.is_document(rel))[0]:
            if kind == formal_parts.TEXT and _is_block_text(value):
                yield value


def contract_block_ids() -> Set[str]:
    """The ids of the blocks that ``restore_contract_blocks`` writes. It writes nothing, and
    a block can be absent from the block directory."""
    return {Enviroment.hash_factory(text).hexdigest() for text in _contract_texts()}


def restore_contract_blocks() -> int:
    """Write each block of the texts of ``contract/descriptors/`` that is not in the block
    directory. Return the number of blocks that this call wrote.

    A node always has these files, and most messages hold some of their texts. With their
    blocks in the block directory, the node asks a sender to skip them. Then a peer sends a
    Peer, or a service, with none of their bytes.
    The node runs this function in the background when it starts to serve.
    ``storage:prune_blocks`` keeps these blocks (``contract_block_ids``).
    """
    return sum(_ensure_block(text)[1] for text in _contract_texts())


def read_message(item):
    """The message of a ``Dir`` that a reader got in Dir mode. Other items stay as they are.

    The directory holds the expanded bytes of the message, with the blocks that the node
    kept in its block directory. This function removes the directory after it reads it.
    """
    if not isinstance(item, Dir) or not isinstance(item.type, type) \
            or not issubclass(item.type, Message):
        return item
    path = str(item.dir)
    try:
        if os.path.isdir(path):
            data = b"".join(read_multiblock_directory(path, ignore_blocks=True))
        else:
            with open(path, "rb") as f:
                data = f.read()
    finally:
        if os.path.isdir(path):
            shutil.rmtree(path, ignore_errors=True)
        elif os.path.exists(path):
            os.remove(path)
    return item.type.FromString(data)
