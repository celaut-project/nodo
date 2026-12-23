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
- A message can hold another message with its own bibliography: a ``Service`` in a workload of
  a ``Service``, at any depth. Each function of this module does the same for the texts of each
  bibliography. ``descriptor_file.nested_artifacts`` finds them with the protobuf descriptors.
- A service in the registry has a block pointer in place of each big text in ``wbp.bin``
  (``store_texts_as_blocks`` writes it, and ``expand_bibliographies`` reads it).
  ``storage:prune_blocks`` keeps each block that a stored
  service points to, if it is not a published document of the contract. The database does not use
  this form: it names each descriptor (src/utils/descriptor_store.py).
- A block is a file of the block directory, or a range of a file of the contract
  (src/utils/descriptor_block_index.py). This module writes no file for the second one.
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
- A message with a bibliography as its last field (Payment, PoWRequired, Service). A multiblock
  with the end of the message goes last. It starts at the first field that holds a big text:
  the bibliography, or a field with a nested one. The other fields go first. The expanded
  bytes are the same as the bytes of the message.
- A stored service (a Dir): the big texts are blocks beside the block of the filesystem.

A text can be in more than one bibliography of a service. ``one_body_each`` then sends the body
of its block one time.

A message with no text for a block can hold a ``Signed`` (Configuration.offer). Its body is a
bytes field, and this module does not look into it.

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
directory, if it is not a text of the contract. The node does not receive that block again.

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
from typing import Container, Dict, Iterable, Iterator, List, Optional

from bee_rpc import block_builder
from bee_rpc.client import Dir, generate_random_dir, serialize_to_buffer
from bee_rpc import buffer_pb2
from bee_rpc.reader import block_exists, read_block, read_multiblock_directory
from bee_rpc.utils import (
    METADATA_FILE_NAME, WITHOUT_BLOCK_POINTERS_FILE_NAME, Enviroment, block_id_from_pointer,
    block_pointer, encode_bytes, get_expanded_block_length, is_repeated_message_field,
)
from google.protobuf.descriptor import FieldDescriptor
from google.protobuf.message import Message

from protos import celaut_pb2 as celaut
from src.utils import block_tree, descriptor_file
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
# counts only if the node still holds the block.
_text_ids: "collections.OrderedDict[tuple, str]" = collections.OrderedDict()
# The id of the block of a serialized message, by a fingerprint of its bytes.
_body_ids: "collections.OrderedDict[bytes, str]" = collections.OrderedDict()
_MEMO_SIZE = 256
# One thread at a time puts a multiblock in the block directory.
_install_lock = threading.Lock()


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
    """The id of the block of ``data``. After this call the node holds the block.

    If the block is not in the block directory and not in a file of the contract
    (``descriptor_block_index``), this call writes it in the block directory. The id is the
    hash of ``data`` with the algorithm that bee-rpc uses for blocks
    (``Enviroment.hash_factory``). The file has its id as name only when it is complete.
    """
    data = bytes(data)
    key = (len(data), _fingerprint(data))
    with _lock:
        known = _text_ids.get(key)
    if known is not None and block_exists(known):
        return known
    block_id = Enviroment.hash_factory(data).hexdigest()
    destination = _path(block_id)
    if not block_exists(block_id):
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
    return block_id


def _install_directory(block_id: bytes, directory: str) -> None:
    """Move a multiblock directory from ``build_multiblock`` into the block directory.

    The directory has its id as name only when it is complete. If another call stored the
    same block, this call removes its copy. A stored block that names a block that the node
    does not hold cannot be read: this call replaces it.
    """
    destination = _path(block_id.hex())
    source = directory.rstrip(os.sep)
    os.makedirs(Enviroment.block_dir, exist_ok=True)
    staging = f"{destination}.tmp-{uuid.uuid4().hex}"
    old = staging + ".old"
    try:
        with _install_lock:
            if _body_block_is_complete(block_id.hex()):
                shutil.rmtree(source, ignore_errors=True)
                return
            shutil.move(source, staging)
            if os.path.exists(destination):
                os.rename(destination, old)
            os.rename(staging, destination)
    except OSError:
        # Another process can store the same block at the same time.
        if not _body_block_is_complete(block_id.hex()):
            raise
    finally:
        for path in (staging, old):
            if os.path.isdir(path):
                shutil.rmtree(path, ignore_errors=True)
            elif os.path.exists(path):
                os.remove(path)


# ---------------------------------------------------------------------------
# Which text parts go as blocks
# ---------------------------------------------------------------------------

def _is_text(part) -> bool:
    return part.WhichOneof("part") == "text"


def _is_block_text(text: bytes) -> bool:
    """True if a text part of a bibliography goes as a block: it has ``MIN_BLOCK_TEXT`` bytes
    or more. The kind of its descriptor does not matter.

    A node does not need this rule to know the blocks that it holds: the index has each text
    of the contract from a lower limit (``descriptor_block_index.MIN_INDEXED_TEXT``).
    """
    return len(text) >= MIN_BLOCK_TEXT


def _texts(message) -> Iterator:
    """Each text part of the bibliography of ``message``, and of the bibliography of each
    message in it, at any depth."""
    for artifact in (message, *descriptor_file.nested_artifacts(message)):
        if _has_bibliography(artifact):
            for entry in artifact.bibliography:
                yield from (part for part in entry.formal if _is_text(part))


def block_texts(message, blocks: List[bytes]) -> int:
    """Write a block pointer in place of each text of ``message`` (``_texts``) that goes as a
    block (``_is_block_text``), and add the ids to ``blocks``. Return the number of parts that
    changed."""
    changed = 0
    for part in _texts(message):
        text = part.text
        if not _is_block_text(text):
            continue
        block_id = bytes.fromhex(ensure_block(text))
        if block_id not in blocks:
            blocks.append(block_id)
        part.text = block_pointer(block_id=block_id).SerializeToString()
        changed += 1
    return changed


def _multiblock(message, blocks: List[bytes], pointers: int):
    """``build_multiblock``, for a message with ``pointers`` block pointers. None if the result
    has another number: a text of a peer has the bytes of a pointer to one of ``blocks``. The
    builder takes it for a pointer, and the expanded bytes would not be the ones of the message.
    """
    block_id, directory = block_builder.build_multiblock(
        pf_object_with_block_pointers=message, blocks=blocks)
    if len(block_tree.manifest_block_ids(directory)) != pointers:
        shutil.rmtree(directory, ignore_errors=True)
        return None
    return block_id, directory


# ---------------------------------------------------------------------------
# Messages
# ---------------------------------------------------------------------------

def _has_bibliography(message) -> bool:
    field = message.DESCRIPTOR.fields_by_name.get("bibliography")
    return (field is not None and field.type == FieldDescriptor.TYPE_MESSAGE
            and field.message_type.full_name == _DESCRIPTOR)


def _block_of(message, raw: bytes) -> Optional[bytes]:
    """The id of the block of ``message`` (parsed from ``raw``), with its big texts
    (``_texts``) as blocks inside it. None if no text goes as a block.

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
    changed = block_texts(clone, text_blocks)
    made = _multiblock(clone, text_blocks, changed) if changed else None
    if made is None:
        return None
    block_id, directory = made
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
    """True if the block of a body is in the block directory, and the node holds each block
    that it names."""
    directory = _path(block_id)
    if not os.path.isfile(os.path.join(directory, METADATA_FILE_NAME)):
        return False
    try:
        return all(block_exists(name) for name in block_tree.manifest_block_ids(directory))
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

    The stream has the first fields, then one block with the others. The block starts at the
    first field with a big text in a nested bibliography, or at the bibliography. A reader in
    memory ends the message at the end of that block, so all the texts must be in it. The
    expanded bytes are the bytes of ``message``. None if the block is not the end of the
    message or if no text goes as a block.
    """
    def has_block_text(field, value) -> bool:
        items = value if is_repeated_message_field(field) else [value]
        return any(_is_block_text(part.text) for item in items for part in _texts(item))

    fields = message.ListFields()
    start = next((field.number for field, value in fields if field.name == "bibliography"
                  or field.message_type is not None and has_block_text(field, value)), None)
    if start is None:
        return None
    holder = type(message)()
    holder.CopyFrom(message)
    for field, _ in fields:
        if field.number < start:
            holder.ClearField(field.name)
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


def _stored_to_blocks(path: str, message_type) -> Optional[str]:
    """A new multiblock directory for the message stored at ``path`` (a multiblock directory or
    one file), with a block for each big text that is inline there. None if there is none. The
    stored ``wbp.bin`` has the message with its own block pointers."""
    stored, blocks = path, []
    if os.path.isdir(path):
        stored = os.path.join(path, WITHOUT_BLOCK_POINTERS_FILE_NAME)
        if not os.path.isfile(os.path.join(path, METADATA_FILE_NAME)):
            return None
        blocks = [bytes.fromhex(name) for name in block_tree.manifest_block_ids(path)]
    if not os.path.isfile(stored):
        return None
    with open(stored, "rb") as f:
        raw = f.read()
    message = message_type.FromString(raw)
    if message.SerializeToString() != raw:
        return None
    pointers = len(blocks)
    changed = block_texts(message, blocks)
    made = _multiblock(message, blocks, pointers + changed) if changed else None
    return made and made[1]


def _dir_to_wire(item: Dir) -> Optional[Dir]:
    """The transport form of a message that is stored in a directory (a service of the
    registry). None if it has that form: ``store_texts_as_blocks`` wrote it."""
    if (not isinstance(item.type, type) or not issubclass(item.type, Message)
            or not _has_bibliography(item.type())):
        return None
    made = _stored_to_blocks(str(item.dir), item.type)
    return made and Dir(dir=made, _type=item.type)


def store_texts_as_blocks(service_path: str) -> None:
    """Give the service at ``service_path`` the form of the registry: a block pointer in place
    of each big text of each bibliography. A peer can send the texts inline.

    The expanded bytes do not change, so the id is the same. A service that is one file becomes
    a directory. If the form cannot be made, the service stays as it is, and it is valid. This
    is so for a service with inline texts and with no filesystem (``omit_filesystem``): its
    lengths are not known.
    """
    path = str(service_path).rstrip(os.sep)
    try:
        made = _stored_to_blocks(path, celaut.Service)
        if made is None:
            return
        old = f"{path}.tmp-{uuid.uuid4().hex}"
        os.rename(path, old)
        try:
            shutil.move(made.rstrip(os.sep), path)
        except BaseException:
            shutil.rmtree(path, ignore_errors=True)
            os.rename(old, path)
            raise
        shutil.rmtree(old) if os.path.isdir(old) else os.remove(old)
    except Exception as e:
        LOGGER(f"The texts of the service at {path} stay inline: {e}")


def to_wire(item) -> Optional[Dir]:
    """The transport form of ``item`` as a ``Dir`` for ``serialize_to_buffer``. None if
    ``item`` goes as it is.

    The caller removes the directory of the result after it sends it (``wire`` does this).
    The expansion of the result is the bytes of ``item``. ``item`` is one of:

    - a ``Signed``: the body is a block that holds the blocks of its texts.
    - a message with the bibliography as its last field (``Payment``, ``PoWRequired``,
      ``Service``): the end of the message is a block.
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


# A varint has at most 10 bytes, and the tag of ``FormalPart.text`` is one byte.
_TAIL_BYTES = 11


def trailing_length(tail: bytes):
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


# The tag of ``FormalPart.text`` (field 1, bytes): a block with this tag is a text.
TEXT_TAG = 0x0A


def one_body_each(buffers: Iterable, indices) -> Iterable:
    """``buffers`` (from ``serialize_to_buffer``), with the body of each text of a ``Service``
    one time. The markers of a text that comes again go with nothing between them.

    Each reader of a ``Service`` reads it in Dir mode (``protos/gateway_bee.py``, ``import``).
    It stores the block the first time. After that it reads the content from its own copy, and
    not from the stream. A skip request can do the same, but it arrives too late for a small
    text, and a file has none. ``indices`` is the table of the call.
    """
    services = {index for index, kind in (indices or {}).items() if kind is celaut.Service}
    return _one_body_each(buffers, services) if services else buffers


def _one_body_each(buffers: Iterable, services: Container[int]) -> Iterator:
    in_service = drop = False
    sent: set = set()
    stack: List[str] = []
    tail = b""
    for buffer in buffers:
        if buffer.HasField("head"):
            in_service, drop, tail = buffer.head.index in services, False, b""
            sent.clear()
            stack.clear()
        if in_service and buffer.HasField("block"):
            block_id = block_id_from_pointer(buffer.block)
            if stack and stack[-1] == block_id:
                stack.pop()
                if stack and drop:
                    continue
                drop = drop and bool(stack)
            else:
                stack.append(block_id)
                if len(stack) > 1 and drop:
                    continue
                if len(stack) == 1 and trailing_length(tail)[1] == TEXT_TAG:
                    drop = block_id in sent
                    sent.add(block_id)
        elif in_service and buffer.chunk:
            if drop:
                continue
            if not stack:
                tail = (tail + buffer.chunk[-_TAIL_BYTES:])[-_TAIL_BYTES:]
        yield buffer


def write_file(path: str, messages: Iterable, indices) -> None:
    """``bee_rpc.client.write_to_file``, with the body of each text one time
    (``one_body_each``)."""
    with open(path, "wb") as f:
        for buffer in one_body_each(serialize_to_buffer(messages, indices=dict(indices)), indices):
            data = buffer.SerializeToString()
            f.write(len(data).to_bytes(4, byteorder="big"))
            f.write(data)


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


class MissingBlock(Exception):
    """A text part points to a block that this node does not hold. The expanded bytes cannot
    be made."""


def stored_blocks(service_path: str) -> Optional[List[str]]:
    """The ids of the blocks that came with the service stored at ``service_path``: the ones
    that its ``_.json`` names. Empty for a service that is one file. None for a directory with
    no ``_.json``: they are not known.

    A text of a peer can have the bytes of a pointer to a block that the peer did not send. It
    is a text, and its bytes are in the id of the service. The functions below do not take it
    for a pointer if they get this list.
    """
    path = str(service_path)
    if os.path.isdir(path) and not os.path.isfile(os.path.join(path, METADATA_FILE_NAME)):
        return None
    return block_tree.manifest_block_ids(path)


def _pointers(message, blocks: Optional[Container[str]]) -> Dict[str, list]:
    """The text parts of ``message`` (``_texts``) that are block pointers, by the id of the
    block, in order. With ``blocks``, only the pointers to one of them."""
    found: Dict[str, list] = {}
    for part in _texts(message):
        block_id = _pointer_id(part.text)
        if block_id is not None and (blocks is None or block_id in blocks):
            found.setdefault(block_id, []).append(part)
    return found


def expand_bibliographies(message, strict: bool = False,
                          blocks: Optional[Container[str]] = None) -> int:
    """Replace each text part that is a pointer to a block of this node with the content of
    the block, in the bibliography of ``message`` and in each nested one. Return the number of
    parts that changed.

    A node stores a service with the pointers (``wbp.bin``). A reader of the service calls this
    function with ``stored_blocks``. Then it reads the same bytes that the id covers.

    With ``strict``, a pointer to a block that this node does not hold raises ``MissingBlock``,
    and no part changes.
    """
    held = {}
    for block_id, parts in _pointers(message, blocks).items():
        if block_exists(block_id):
            held[block_id] = parts
        elif strict:
            raise MissingBlock(f"The node does not hold the block {block_id}.")
    for block_id, parts in held.items():
        text = b"".join(read_block(block_id=block_id, ignore_blocks=True))
        for part in parts:
            part.text = text
    return sum(len(parts) for parts in held.values())


def expansion_size(message, blocks: Optional[Container[str]] = None) -> int:
    """The number of bytes that ``expand_bibliographies`` writes in ``message``."""
    return sum(len(parts) * get_expanded_block_length(block_id)
               for block_id, parts in _pointers(message, blocks).items() if block_exists(block_id))


def service_blocks(service_path: str) -> List[str]:
    """The ids of the blocks of the big texts of the service stored at ``service_path`` (a
    multiblock directory), once each: the ones of its bibliography and of each nested one. The
    blocks can be absent from this node. Empty for a service that is one file or that has no
    pointer. These blocks are not part of the filesystem."""
    stored = os.path.join(str(service_path), WITHOUT_BLOCK_POINTERS_FILE_NAME)
    if not os.path.isfile(stored):
        return []
    try:
        with open(stored, "rb") as f:
            service = celaut.Service.FromString(f.read())
    except Exception:
        return []
    return list(_pointers(service, stored_blocks(service_path)))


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
