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
  (``store_texts_as_blocks`` writes it, and ``read_stored`` reads it). ``_.json`` says which
  texts are pointers: a text of the author can have the same bytes (src/utils/stored_form.py).
  ``storage:prune_blocks`` keeps each block that a stored
  service points to, if it is not a published document of the contract. The database does not use
  this form: it names each descriptor (src/utils/descriptor_store.py).
- A block is a file of the block directory, or a range of a file of the contract
  (src/utils/descriptor_block_index.py). This module writes no file for the second one.
- A message that a node builds with ``add_bibliography`` has pointers for its big texts
  (``BlockedMessage``).
- A message that a node gets in memory, or in Dir mode with ``read_message``, has the
  expanded bytes. bee-rpc expands the blocks. A ``Signed`` that ``BeeClient`` gets in Dir
  mode (a Signed Peer) keeps its big texts on disk, if its wire form permits it
  (src/utils/received_signed.py). If not, it is in memory.
- To compare or identify the descriptors of a stored service, ``stored_bibliography`` gives
  its bibliography with the big texts still in their blocks.
- The signature of a Signed covers the bytes of Signed.body. The id of a Service is the hash
  of the bytes of the Service. Both are computed on the expanded bytes, before this module
  runs (src/identity/signed.py, src/packers/zip_with_dockerfile.py).
- A block pointer expands to the exact bytes of its block. The reader gets the bytes that
  were signed or hashed. The reader verifies and compares the expanded bytes. It does not
  need to know how a part traveled.

What goes as blocks (to_wire), and where BeeClient calls it (wire):

- A Signed that this node signs with ``sign_blocks`` (its announcement). To sign, keep and
  send it, the node does not read a text of a block into its own memory. ``message``
  (``nodo offer``, ``nodo invite``) does. A send with no transport form uses
  ``inline_file``. The other Signed messages have the body in memory.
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
  holds. The Client is the first message, and the handler checks it before it reads the
  payload. The handler stops reading when it has the payload, because ``block_skip`` keeps
  the request open until the response ends. A caller without ``block_skip`` sends each
  block in full. The receiver gets the same bytes in both cases.
- GenerateClient, in both directions. The caller sends the Client, then the binding, which
  is an empty Signed if there is none. The caller uses ``block_skip`` and holds the blocks
  of the PoWRequired answer, so the answer is small. The handler reads the binding only
  after it made the client.
- ResolveNetwork, in both directions. The answer has the documents of the network and of the
  protocols of the peers. A caller with no ``client_id`` (a guest) has no ``block_skip``, and
  it gets each block in full.
- The other requests send each block in full. Their handlers read the request until it ends.

A node that gets a response with Dir mode (keep_blocks) keeps each block in its block
directory, if it is not a text of the contract. The node does not receive that block again.
IntroducePeer reads its request in Dir mode too, for an identified client.

If the form cannot be made, the artifact goes inline. The inline form is always valid.
"""
from __future__ import annotations

import bisect
import collections
import hashlib
import io
import json
import mmap
import os
import shutil
import threading
import uuid
from typing import Callable, Container, Dict, Iterable, Iterator, List, NamedTuple, Optional, Sequence

from bee_rpc import block_builder
from bee_rpc import utils as bee_utils
from bee_rpc.block_driver import generate_wbp_file
from bee_rpc.client import Dir, generate_random_dir, serialize_to_buffer
from bee_rpc.reader import block_exists, read_block, read_multiblock_directory
from bee_rpc.utils import (
    CHUNK_SIZE, METADATA_FILE_NAME, WITHOUT_BLOCK_POINTERS_FILE_NAME, Enviroment, MessageTooLarge,
    block_id_from_pointer, block_pointer, encode_bytes, get_expanded_block_length,
    is_repeated_message_field,
)
from google.protobuf.descriptor import FieldDescriptor
from google.protobuf.message import Message

from protos import celaut_pb2 as celaut
from src.utils import (
    block_tree, descriptor_file, descriptor_limit, formal_parts, stored_form,
    wire_texts)
from src.utils.block_tree import InvalidBlockIdError, manifest_block_ids
from src.utils.logger import LOGGER
from src.utils.stored_form import TAIL_BYTES, Block, StoredFormError, trailing_length
from src.utils.formal_parts import parts_of
from src.utils.received_signed import ReceivedSigned

# A text part of this size or more goes as a block, in each entry. Two nodes do not have to
# agree on it: the receiver expands the blocks of any sender to the same bytes. A smaller text
# goes inline: the skip request for it usually arrives too late to save bytes, and its block
# delays the skip requests for the big ones. A block pointer has fewer than
# 256 bytes, so it never becomes a block.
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
    Raises ``DescriptorStoreFull`` if the block does not fit in the limit of the descriptor
    store (src/utils/descriptor_limit.py).
    """
    data = bytes(data)
    return _ensure_blocks([(_block_id(data), len(data), lambda: data)])[0]


def _block_id(data: bytes) -> str:
    key = (len(data), _fingerprint(data))
    with _lock:
        known = _text_ids.get(key)
    if known is not None and block_exists(known):
        return known
    block_id = Enviroment.hash_factory(data).hexdigest()
    _remember(_text_ids, key, block_id)
    return block_id


def _ensure_blocks(blocks: list) -> List[str]:
    """Write each block of ``blocks`` that the node does not hold: ``(id, length, function
    that gives the content)``. With a limit, all of them fit, or none is written."""
    def missing() -> int:
        sizes = {}
        for block_id, length, _ in blocks:
            if not block_exists(block_id):
                sizes[block_id] = length
            else:
                _use_block(block_id)
        return sum(sizes.values())

    def write() -> None:
        for block_id, _, content in blocks:
            if not block_exists(block_id):
                _write_block(block_id, content())

    descriptor_limit.admit(missing, write)
    return [block_id for block_id, _, _ in blocks]


def _use_block(block_id: str) -> None:
    """A block that the node holds is used now: a removal of the descriptor store waits. The
    block can be a file of the block directory, or a text of a file of the store."""
    # Here, not above: these modules import this one.
    from src.utils import descriptor_block_index, descriptor_store

    if os.path.exists(_path(block_id)):
        descriptor_limit.touch(_path(block_id))
        return
    place = descriptor_block_index.location(block_id)
    # Not a file of the contract: the index knows it by its time of change.
    if place is not None and place.path.startswith(os.path.join(descriptor_store.store_dir(), "")):
        descriptor_limit.touch(place.path)


def _range_chunks(path: str, offset: int, length: int) -> Iterator[bytes]:
    with open(path, "rb") as f:
        f.seek(offset)
        while length:
            piece = f.read(min(CHUNK_SIZE, length))
            if not piece:
                raise OSError(f"The file {path} is shorter than the text to read.")
            length -= len(piece)
            yield piece


def _file_block_id(path: str, offset: int, length: int) -> str:
    hasher = Enviroment.hash_factory()
    for piece in _range_chunks(path, offset, length):
        hasher.update(piece)
    return hasher.hexdigest()


def _checked(block_id: str, pieces: Iterable[bytes]) -> Iterator[bytes]:
    """``pieces``, which must be the content of the block ``block_id``. Raises ``OSError``
    after the last one if they are not."""
    hasher = Enviroment.hash_factory()
    for piece in pieces:
        hasher.update(piece)
        yield piece
    if hasher.hexdigest() != block_id:
        raise OSError(f"The content of the block {block_id} changed before its write.")


def _write_block(block_id: str, data) -> None:
    """``data`` is the content of the block: bytes, or an iterable of pieces. Pieces come
    from a file that can change after the id was made, so they are hashed again while they
    are written. The block gets its name only if the hash is ``block_id``."""
    destination = _path(block_id)
    os.makedirs(Enviroment.block_dir, exist_ok=True)
    staging = f"{destination}.tmp-{uuid.uuid4().hex}"
    try:
        with open(staging, "wb") as f:
            f.writelines([data] if isinstance(data, bytes) else _checked(block_id, data))
        os.replace(staging, destination)
    finally:
        if os.path.exists(staging):
            os.remove(staging)


def _install_directory(block_id: bytes, directory: str) -> None:
    """Move a multiblock directory from ``build_multiblock`` into the block directory.

    The directory has its id as name only when it is complete. If another call stored the
    same block, this call removes its copy. A stored block that names a block that the node
    does not hold cannot be read: this call replaces it.
    """
    source = directory.rstrip(os.sep)

    def missing() -> int:
        if not _body_block_is_complete(block_id.hex()):
            return descriptor_limit.size_of(source)
        descriptor_limit.touch(_path(block_id.hex()))
        return 0

    descriptor_limit.admit(missing, lambda: _move_directory(block_id, source))


def _move_directory(block_id: bytes, source: str) -> None:
    destination = _path(block_id.hex())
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
                yield from (part for part in parts_of(entry) if _is_text(part))


def block_texts(message, blocks: List[bytes]) -> int:
    """Write a block pointer in place of each text of ``message`` (``_texts``) that goes as a
    block (``_is_block_text``), and add the ids to ``blocks``. Return the number of parts that
    changed."""
    parts, wanted = [], []
    for part in _texts(message):
        text = part.text
        if not _is_block_text(text):
            continue
        parts.append(part)
        # The content is read again at the write, so this list holds no copy of a text.
        wanted.append((_block_id(text), len(text), lambda part=part: part.text))
    for part, block_id in zip(parts, _ensure_blocks(wanted)):
        block_id = bytes.fromhex(block_id)
        if block_id not in blocks:
            blocks.append(block_id)
        part.text = block_pointer(block_id=block_id).SerializeToString()
    return len(parts)


def _document_block_id(path: str, offset: int, length: int) -> str:
    """``_file_block_id``, with a memo: the same documents go in many messages, and they are
    tens of megabytes. A hit counts only if the node still holds the block."""
    key = (path, offset, length, os.stat(path).st_mtime_ns)
    with _lock:
        known = _text_ids.get(key)
    if known is not None and block_exists(known):
        return known
    block_id = _file_block_id(path, offset, length)
    _remember(_text_ids, key, block_id)
    return block_id


def _content_block_id(text: formal_parts.Content) -> str:
    """The id of the block of ``text``. It reads a text that is in no block in pieces."""
    if text.block is not None and block_exists(text.block):
        text.check()
        return text.block
    hasher = Enviroment.hash_factory()
    for piece in text.chunks():
        hasher.update(piece)
    return hasher.hexdigest()


def _replaced_bibliography(messages, extras: Sequence, replace_text: Callable,
                           replace_content: Optional[Callable] = None) -> list:
    """``descriptor_file.message_bibliography`` with ``replace_text``: the one call of this
    module, which reads no document that ``replace_text`` replaces."""
    return descriptor_file.message_bibliography(
        messages, extras=extras, replace_text=replace_text, replace_content=replace_content)


def blocked_bibliography(messages, blocks: List[bytes], extras: Sequence = ()) -> list:
    """``descriptor_file.message_bibliography``, with a block pointer in place of the text of
    each document that goes as a block. It adds the ids to ``blocks``, and the node holds the
    blocks. It reads these texts in pieces.

    Raises ``OSError`` if a document changes while the node reads it for its id or writes its
    block. That block is not stored. The blocks that this call wrote before it stay.

    The other texts are inline, of files that are not documents and of ``extras``: give the
    message to ``block_texts`` also. The result of both is the one of
    ``message_bibliography`` followed by ``block_texts``.
    """
    return _blocked(messages, blocks, extras)[0]


def _blocked(messages, blocks: List[bytes], extras: Sequence = ()) -> tuple:
    """``blocked_bibliography``, and the number of parts that have a pointer."""
    wanted = []

    def pointer(path: str, offset: int, length: int) -> Optional[bytes]:
        if length < MIN_BLOCK_TEXT:
            return None
        block_id = _document_block_id(path, offset, length)
        wanted.append((block_id, length,
                       lambda: _range_chunks(path, offset, length)))
        return block_pointer(block_id=bytes.fromhex(block_id)).SerializeToString()

    entries = _replaced_bibliography(messages, extras, pointer)
    for block_id in map(bytes.fromhex, _ensure_blocks(wanted)):
        if block_id not in blocks:
            blocks.append(block_id)
    return entries, len(wanted)


class NestedBlocks:
    """The blocks of the services that a packer puts in a workload, each with its own
    bibliography: ``blocks`` has the ids and ``pointers`` the number of block pointers."""

    def __init__(self):
        self.blocks: List[bytes] = []
        self.pointers = 0

    def bibliography(self, message) -> None:
        """Write the bibliography of ``message`` (``blocked_bibliography``), which has
        none."""
        entries, pointers = _blocked([message], self.blocks)
        message.bibliography.extend(entries)
        self.pointers += pointers

    def add(self, other: "NestedBlocks") -> None:
        """``other`` has the blocks of a message that is now inside this one."""
        self.blocks += [block for block in other.blocks if block not in self.blocks]
        self.pointers += other.pointers

    def expanded(self, message) -> Iterator[bytes]:
        """The bytes of ``message`` with its texts, in pieces."""
        if not self.pointers:
            yield message.SerializeToString()
            return
        made = _multiblock(message, self.blocks, self.pointers)
        if made is None:
            raise OSError("A text of a dependency has the bytes of a block pointer.")
        try:
            yield from read_multiblock_directory(made[1], ignore_blocks=True)
        finally:
            shutil.rmtree(made[1], ignore_errors=True)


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
        # A use: a removal of the descriptor store waits. The second check finds a
        # removal that came first.
        descriptor_limit.touch(_path(known))
        if _body_block_is_complete(known):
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
    return _signed_directory(signed.signature, body_id, len(raw))


def _received_to_wire(signed: ReceivedSigned) -> Optional[Dir]:
    """:func:`_signed_to_wire` of a ``Signed`` whose big texts are in a file. It reads them
    in pieces."""
    parsed = signed.parsed()
    if parsed is None:
        return None
    body = celaut.Signed.Body.FromString(parsed.light)
    places = signed.text_places()
    parts = [part for part in _texts(body) if part.text in places]
    if not parts:
        return None
    wanted = [(_file_block_id(*places[part.text]), places[part.text][2],
               lambda place=places[part.text]: _range_chunks(*place)) for part in parts]
    blocks: List[bytes] = []
    for part, block_id in zip(parts, map(bytes.fromhex, _ensure_blocks(wanted))):
        if block_id not in blocks:
            blocks.append(block_id)
        part.text = block_pointer(block_id=block_id).SerializeToString()
    made = _multiblock(body, blocks, len(parts))
    if made is None:
        return None
    body_id, directory = made
    try:
        # The id of the block is the hash of what it expands to. It must be the signed body:
        # another order of its fields, for example, gives other bytes.
        hasher = Enviroment.hash_factory()
        for piece in signed.body_chunks():
            hasher.update(piece)
        if hasher.digest() != body_id:
            return None
        _install_directory(body_id, directory)
    finally:
        shutil.rmtree(directory, ignore_errors=True)
    return _signed_directory(signed.signature, body_id, signed.body_length)


def _signed_directory(signature: bytes, body_id: bytes, length: int) -> Dir:
    """The directory of a ``Signed`` whose body is the block ``body_id``, of ``length``
    bytes. The node holds the block."""
    signature = celaut.Signed(signature=signature).SerializeToString()
    pointer = block_pointer(block_id=body_id).SerializeToString()
    return _write_directory(
        first=signature + b"\x0a" + encode_bytes(length),
        block_id=body_id,
        positions=[len(signature) + 1],
        plain=signature + b"\x0a" + encode_bytes(len(pointer)) + pointer,
        message_type=celaut.Signed,
    )


# ---------------------------------------------------------------------------
# A message that this node builds without its documents in memory
# ---------------------------------------------------------------------------

class _HeldText(formal_parts.Content):
    """A text that the node holds as the block ``block_id``."""

    def __init__(self, block_id: str, size: int):
        self.key, self.size = block_id, size
        self.block = block_id

    def chunks(self) -> Iterator[bytes]:
        return read_block(block_id=self.key, ignore_blocks=True)


class BlockedMessage:
    """A message with a bibliography as its last field, which this node built. A block
    pointer is in place of each big text of its bibliography (``message``), so no document is
    in memory. ``wire`` sends it, with the bytes of the message that holds the texts.

    A field that is not ``bibliography`` reads and writes as the field of the message. It has
    no ``bibliography`` and no ``SerializeToString``, which would give the pointers: use
    ``inline``, ``read_bibliography`` or ``pieces``.
    """

    _HIDDEN = frozenset({"bibliography", "SerializeToString", "SerializeToOstream"})

    def __init__(self, message, texts: Dict[tuple, _HeldText]):
        object.__setattr__(self, "message", message)
        # The text of each pointer, by ``(entry, part)``.
        object.__setattr__(self, "_texts", texts)

    def __getattr__(self, name):
        if name in self._HIDDEN or name.startswith("_"):
            raise AttributeError(f"a BlockedMessage has no {name}")
        return getattr(self.message, name)

    def __setattr__(self, name, value):
        setattr(self.message, name, value)

    def lazy_bibliography(self) -> list:
        """The bibliography for a reader that compares or hashes descriptors: an entry with a
        pointer is a list of parts, as in ``stored_bibliography``."""
        out = []
        for e, entry in enumerate(self.message.bibliography):
            parts = parts_of(entry)
            if any((e, p) in self._texts for p in range(len(parts))):
                entry = [(formal_parts.TEXT, self._texts[e, p]) if (e, p) in self._texts
                         else formal_parts.unpack(part) for p, part in enumerate(parts)]
            out.append(entry)
        return out

    def inline(self):
        """The message with its texts in memory."""
        out = type(self.message)()
        out.CopyFrom(self.message)
        for (e, p), text in self._texts.items():
            parts_of(out.bibliography[e])[p].text = bytes(text)
        return out

    def _split(self) -> tuple:
        """``(first, holder)``: the bytes of the fields before the bibliography, and a message
        with only the bibliography, which is the end of the message."""
        rest = type(self.message)()
        rest.CopyFrom(self.message)
        rest.ClearField("bibliography")
        holder = type(self.message)()
        holder.bibliography.extend(self.message.bibliography)
        return rest.SerializeToString(), holder

    def _made(self, holder) -> Optional[tuple]:
        blocks = list(dict.fromkeys(bytes.fromhex(t.key) for t in self._texts.values()))
        return _multiblock(holder, blocks, len(self._texts))

    def directory(self) -> Dir:
        """The transport form, as ``_tail_to_wire`` makes it. The caller removes the
        directory. Raises ``OSError`` if the message cannot have this form."""
        first, holder = self._split()
        key = _fingerprint(b"blocked:" + holder.SerializeToString())
        with _lock:
            known = _body_ids.get(key)
        if known is not None and _body_block_is_complete(known):
            descriptor_limit.touch(_path(known))
        if known is None or not _body_block_is_complete(known):
            made = self._made(holder)
            if made is None:
                raise OSError("A text of the message has the bytes of a block pointer.")
            try:
                _install_directory(made[0], made[1])
            finally:
                shutil.rmtree(made[1], ignore_errors=True)
            known = made[0].hex()
            _remember(_body_ids, key, known)
        return _write_directory(first=first, block_id=bytes.fromhex(known), positions=[],
                                plain=first, message_type=type(self.message))

    def pieces(self) -> Iterator[bytes]:
        """The bytes of ``inline()``, in pieces."""
        first, holder = self._split()
        made = self._made(holder)
        if made is None:
            yield self.inline().SerializeToString()
            return
        try:
            yield first
            yield from read_multiblock_directory(made[1], ignore_blocks=True)
        finally:
            shutil.rmtree(made[1], ignore_errors=True)


def add_bibliography(message, extras: Sequence = ()):
    """``message.bibliography.extend(descriptor_file.message_bibliography([message]))``, with
    no document and no second copy of a big text in memory. ``message`` has its descriptors
    in catalog form, and no bibliography. It changes.

    The result is ``message``, or a ``BlockedMessage`` of it if a text goes as a block. If
    the node cannot store a block, the texts are inline in ``message``.
    """
    # The document readers get a random mark in place of each text: no text of an extra can
    # be a mark.
    marks: Dict[bytes, tuple] = {}

    def marked(block_id: str, length: int, content: Callable) -> bytes:
        name = os.urandom(32)
        marks[name] = (block_id, length, content)
        return name

    def mark_document(path: str, offset: int, length: int) -> Optional[bytes]:
        if length < MIN_BLOCK_TEXT:
            return None
        return marked(_document_block_id(path, offset, length), length,
                      lambda: _range_chunks(path, offset, length))

    def mark_extra(text: formal_parts.Content) -> Optional[bytes]:
        if len(text) < MIN_BLOCK_TEXT:
            return None
        return marked(_content_block_id(text), len(text), text.chunks)

    message.bibliography.extend(
        _replaced_bibliography([message], extras, mark_document, mark_extra))
    found = []  # (entry, part, the part, block)
    for e, entry in enumerate(message.bibliography):
        for p, part in enumerate(parts_of(entry)):
            if not _is_text(part):
                continue
            text = part.text
            if len(text) == 32 and text in marks:
                found.append((e, p, part, marks[text]))
            elif _is_block_text(text):
                # The content is read again at the write, so this holds no copy of a text.
                found.append((e, p, part, (_block_id(text), len(text),
                                           lambda part=part: part.text)))
    if not found:
        return message
    try:
        _ensure_blocks([block for *_, block in found])
    except Exception as e:
        LOGGER(f"The texts of a {type(message).__name__} stay inline: {e}")
        for *_, part, (_, _, content) in found:
            data = content()
            part.text = data if isinstance(data, bytes) else b"".join(data)
        return message
    for *_, part, (block_id, _, _) in found:
        part.text = block_pointer(block_id=bytes.fromhex(block_id)).SerializeToString()
    return BlockedMessage(message, {
        (e, p): _HeldText(block_id, size) for e, p, _, (block_id, size, _) in found})


def inline(message):
    """``message``, or the message of a ``BlockedMessage`` with its texts in memory."""
    return message.inline() if isinstance(message, BlockedMessage) else message


def read_bibliography(message):
    """The bibliography of ``message`` or of a ``BlockedMessage``, for a reader of the
    descriptors. It loads no document."""
    return message.lazy_bibliography() if isinstance(message, BlockedMessage) \
        else message.bibliography


def pieces(message) -> Iterable[bytes]:
    """The bytes of ``message`` or of a ``BlockedMessage``, in pieces."""
    return message.pieces() if isinstance(message, BlockedMessage) \
        else [message.SerializeToString()]


def to_store(message):
    """``message`` for a column that holds it (``descriptor_store.compact``): its bytes, or
    the ``BlockedMessage`` itself."""
    return message if isinstance(message, BlockedMessage) else message.SerializeToString()


# ---------------------------------------------------------------------------
# A Signed that this node signs without its texts in memory
# ---------------------------------------------------------------------------

def _pointer_body(content, signer: bytes, context) -> tuple:
    """``signed.body_for`` with a block pointer in place of each text that goes as a block:
    ``(body, block ids, number of pointers)``. The node holds the blocks. The expansion of
    ``body`` is the bytes of ``body_for(content, signer, context).SerializeToString()``."""
    # Here, not above: the identity modules are not a part of the transport.
    from src.identity import signed

    blocks: List[bytes] = []
    body, content, extras = signed.body_parts(content, signer, context)
    entries, pointers = _blocked([body, content], blocks, extras)
    body.bibliography.extend(entries)
    body.content = content.SerializeToString()
    # The texts that are not documents of the contract are still inline.
    pointers += block_texts(body, blocks)
    return body, blocks, pointers


def _expanded_multiblock(content, signer: bytes, context) -> tuple:
    """``(body_id, directory)`` of the multiblock of the body of ``content``."""
    body, blocks, pointers = _pointer_body(content, signer, context)
    made = _multiblock(body, blocks, pointers)
    if made is None:
        raise OSError("The block of a body does not have the number of pointers of the body.")
    return made


class SignedBlocks:
    """A ``Signed`` that this node signed, with no text of a block in memory.

    It holds the signature, the content and the id of the block of the body. The body is
    made again from the content if the block is gone (``storage:prune_blocks``, or the
    limit of the descriptor store). ``wire`` sends it. ``message`` gives the ``Signed``,
    for a reader that needs the message in memory.
    """

    def __init__(self, content, signer: bytes, context, signature: bytes, body_id: bytes):
        self._content, self._signer, self._context = content, signer, context
        self.signature = signature
        self.body_id = body_id

    @property
    def signer(self) -> bytes:
        """``Signed.Body.signer``."""
        return self._signer

    @property
    def content(self):
        """The message that was signed, in catalog form: the references of its descriptors
        are not the ones of the body. For a reader of its other fields."""
        return self._content

    def install(self) -> None:
        """Put the block of the body in the block directory, if it is not there."""
        block_id = self.body_id.hex()
        if _body_block_is_complete(block_id):
            descriptor_limit.touch(_path(block_id))
            if _body_block_is_complete(block_id):
                return
        _, directory = self._made()
        try:
            _install_directory(self.body_id, directory)
        finally:
            shutil.rmtree(directory, ignore_errors=True)

    def _made(self) -> tuple:
        body_id, directory = _expanded_multiblock(self._content, self._signer, self._context)
        if body_id != self.body_id:
            shutil.rmtree(directory, ignore_errors=True)
            raise OSError("The body of a signed message changed: a file of the contract changed.")
        return body_id, directory

    def directory(self) -> Dir:
        """The transport form. The caller removes the directory."""
        self.install()
        length = get_expanded_block_length(self.body_id.hex())
        return _signed_directory(self.signature, self.body_id, length)

    def message(self) -> celaut.Signed:
        """The ``Signed``, with its texts in memory."""
        _, directory = self._made()
        try:
            body = b"".join(read_multiblock_directory(directory, ignore_blocks=True))
        finally:
            shutil.rmtree(directory, ignore_errors=True)
        return celaut.Signed(body=body, signature=self.signature)

    def inline_file(self) -> Dir:
        """The ``Signed`` with its texts inline, in a file of a new directory: the bytes of
        ``message().SerializeToString()``. It reads the texts in pieces. It is for a send
        with no transport form. The caller removes the folder of the file."""
        _, directory = self._made()
        folder = None
        try:
            def body() -> Iterator[bytes]:
                return read_multiblock_directory(directory, ignore_blocks=True)

            folder = generate_random_dir()
            path = os.path.join(folder, "signed")
            with open(path, "wb") as f:
                f.write(b"\x0a" + encode_bytes(sum(map(len, body()))))  # Signed.body
                f.writelines(body())
                f.write(celaut.Signed(signature=self.signature).SerializeToString())
        except BaseException:
            if folder:
                shutil.rmtree(folder, ignore_errors=True)
            raise
        finally:
            shutil.rmtree(directory, ignore_errors=True)
        return Dir(dir=path, _type=celaut.Signed)


def sign_blocks(content, signer: bytes, context,
                sign: Callable[[object], bytes]) -> SignedBlocks:
    """A ``SignedBlocks`` of ``content`` by the key ``signer``. ``sign`` gets the bytes of
    the body as a buffer that is a map of a file, so the texts are not in the memory of the
    process, and gives the signature."""
    body_id, directory = _expanded_multiblock(content, signer, context)
    try:
        path = os.path.join(directory, "expanded")
        with open(path, "w+b") as f:
            f.writelines(read_multiblock_directory(directory, ignore_blocks=True))
            f.flush()
            with mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as body:
                signature = sign(body)
        os.remove(path)
        made = SignedBlocks(content, signer, context, signature, body_id)
        try:
            _install_directory(body_id, directory)
        except Exception as e:
            # The signature does not depend on the block. The send tries it again.
            LOGGER(f"The block of a signed body was not stored: {e}")
        return made
    finally:
        shutil.rmtree(directory, ignore_errors=True)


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


def _segments(path: str) -> list:
    """The message stored at ``path`` (a multiblock directory or one file) as
    ``wire_texts.Segment``. A tail block (no positions) holds the last fields of the message,
    so its bytes and its blocks are part of the message here, as after ``splice_tail_block``."""
    segments: list = []
    end = 0

    def add(length: int, file: str, offset: int = 0, entry=None) -> None:
        nonlocal end
        segments.append(wire_texts.Segment(end, length, file, offset, entry))
        end += length

    def walk(directory: str, start: int, depth: int) -> None:
        if depth > 8:
            raise wire_texts.WireError("A message has too many tail blocks.")
        manifest_block_ids(directory)  # A block id names a file: check each one.
        with open(os.path.join(directory, METADATA_FILE_NAME)) as f:
            entries = json.load(f)
        for entry in entries:
            if type(entry) is int:
                part = os.path.join(directory, str(entry))
                add(os.path.getsize(part), part)
                continue
            name, positions = entry
            if positions:
                add(_length_of_block(name, segments), _path(name),
                    entry=[name, [start + position for position in positions]])
            elif os.path.isdir(_path(name)):
                walk(_path(name), end, depth + 1)
            else:
                place = bee_utils.locate_block(name)
                if place is None:
                    raise wire_texts.WireError(f"This node does not hold the block {name}.")
                add(place.length, place.path, place.offset)

    try:
        if os.path.isdir(path):
            walk(path, 0, 0)
        else:
            add(os.path.getsize(path), path)
    except (wire_texts.WireError, InvalidBlockIdError):
        raise
    except Exception as e:  # bee-rpc raises a plain Exception for a wrong ``_.json``.
        raise wire_texts.WireError(f"The message at '{path}' cannot be read: {e}") from e
    return segments


def _length_of_block(name: str, before: list) -> int:
    """The length of the block ``name``, which comes after the segments ``before``. For a
    block that this node does not hold (the filesystem of a partial service), it is the one
    that the field of the block says."""
    try:
        # From bee-rpc at call time: ``omit_filesystem`` replaces it.
        return bee_utils.get_expanded_block_length(name)
    except OSError:
        last = before[-1] if before else None
        if last is None or last.entry is not None:
            raise
        tail = b"".join(_range_chunks(
            last.path, last.offset + max(last.length - TAIL_BYTES, 0),
            min(last.length, TAIL_BYTES)))
        length, _ = trailing_length(tail)
        if length is None:
            raise
        return length


def _message_range(segments: list, start: int, end: int) -> Iterator[tuple]:
    """``(segment, offset in its file, length)`` of each piece of the bytes from ``start`` to
    ``end``."""
    index = max(bisect.bisect_right(segments, start, key=lambda s: s.start) - 1, 0)
    for segment in segments[index:]:
        if segment.start >= end:
            return
        low, high = max(start, segment.start), min(end, segment.start + segment.length)
        if high > low:
            yield segment, segment.offset + low - segment.start, high - low


def _range_of(segments: list, start: int, length: int) -> Iterator[bytes]:
    for segment, offset, size in _message_range(segments, start, start + length):
        yield from _range_chunks(segment.path, offset, size)


def with_text_blocks(path: str, message_type) -> Optional[str]:
    """A new multiblock directory for the message of ``message_type`` stored at ``path`` (a
    multiblock directory or one file), with a block for each text of a bibliography that is
    inline there and goes as a block (``MIN_BLOCK_TEXT``). None if there is none. ``path``
    does not change.

    The expanded bytes are the same, so the id is the same. The message is never parsed or
    held in memory (``wire_texts``).

    Raises ``wire_texts.WireError`` for bytes that are not such a message, and
    ``DescriptorStoreFull`` if the texts do not fit in the limit of the descriptor store.
    """
    from src.utils import block_receive  # Not above: it imports this module.

    segments = _segments(path)
    texts = wire_texts.find(segments, message_type.DESCRIPTOR, MIN_BLOCK_TEXT)
    if not texts:
        return None
    wanted = []
    for text in texts:
        hasher = Enviroment.hash_factory()
        for piece in _range_of(segments, text.start, text.length):
            hasher.update(piece)
        wanted.append((hasher.hexdigest(), text.length,
                       lambda text=text: _range_of(segments, text.start, text.length)))

    new = [block_id for block_id, _, _ in wanted if not block_exists(block_id)]
    directory = generate_random_dir().rstrip(os.sep)
    try:
        _ensure_blocks(wanted)
        _write_split(directory, segments, texts, [block_id for block_id, _, _ in wanted])
        generate_wbp_file(directory)
        # The places of the blocks of the sender stay as the sender gave them. If they are
        # wrong, the new files do not agree.
        stored_form.read(directory, message_type.DESCRIPTOR)
    except BaseException as e:
        shutil.rmtree(directory, ignore_errors=True)
        with block_receive.Receive(blockdir=Enviroment.block_dir):
            block_receive.remove_later(new, Enviroment.block_dir)
        if isinstance(e, StoredFormError):
            raise wire_texts.WireError(str(e)) from e
        raise
    return directory


def _write_split(directory: str, segments: list, texts: list, block_ids: list) -> None:
    """Write in ``directory`` the parts and the ``_.json`` of the message of ``segments``, with
    the block ``block_ids[i]`` in the place of ``texts[i]``."""
    cuts = sorted(
        [(t.start, t.length, [block_id, t.positions]) for t, block_id in zip(texts, block_ids)]
        + [(s.start, s.length, s.entry) for s in segments if s.entry is not None],
        key=lambda cut: cut[:2])
    end = segments[-1].start + segments[-1].length
    entries: list = []
    at = 0
    for number, (start, length, entry) in enumerate([*cuts, (end, 0, None)], 1):
        part = os.path.join(directory, str(number))
        pieces = list(_message_range(segments, at, start))
        # A part that does not change is not copied, if the file system can do that.
        if len(pieces) != 1 or not _link_whole(*pieces[0], part):
            with open(part, "wb") as f:
                for piece in _range_of(segments, at, start - at):
                    f.write(piece)
        entries.append(number)
        if entry is not None:
            entries.append(entry)
        at = start + length
    with open(os.path.join(directory, METADATA_FILE_NAME), "w") as f:
        json.dump(entries, f)


def _link_whole(segment, offset: int, length: int, destination: str) -> bool:
    if offset or length != os.path.getsize(segment.path):
        return False
    try:
        os.link(segment.path, destination)
    except OSError:
        return False
    return True


def block_inline_texts(path: str, message_type=celaut.Service) -> None:
    """``with_text_blocks``, in the place of the message at ``path``. A message that is one
    file becomes a directory."""
    path = str(path).rstrip(os.sep)
    directory = with_text_blocks(path, message_type)
    if directory is None:
        return
    old = f"{path}.tmp-{uuid.uuid4().hex}"
    try:
        os.rename(path, old)
        try:
            shutil.move(directory, path)
        except BaseException:
            shutil.rmtree(path, ignore_errors=True)
            os.rename(old, path)
            raise
    finally:
        shutil.rmtree(directory, ignore_errors=True)
    shutil.rmtree(old) if os.path.isdir(old) else os.remove(old)


def _dir_to_wire(item: Dir) -> Optional[Dir]:
    """The transport form of a message that is stored in a directory (a service of the
    registry). None if it has that form: ``store_texts_as_blocks`` wrote it."""
    if (not isinstance(item.type, type) or not issubclass(item.type, Message)
            or not _has_bibliography(item.type())):
        return None
    made = with_text_blocks(str(item.dir), item.type)
    return made and Dir(dir=made, _type=item.type)


def store_texts_as_blocks(service_path: str) -> None:
    """Give the service at ``service_path`` the form of the registry: a block pointer in place
    of each big text of each bibliography. A peer can send the texts inline: the node calls
    ``block_inline_texts`` when it receives the service, and this is for a service that the
    node made or has.

    The expanded bytes do not change, so the id is the same. A service that is one file becomes
    a directory. If the form cannot be made, the service stays as it is, and it is valid.
    """
    try:
        block_inline_texts(service_path)
    except Exception as e:
        LOGGER(f"The texts of the service at {service_path} stay inline: {e}")


def to_wire(item) -> Optional[Dir]:
    """The transport form of ``item`` as a ``Dir`` for ``serialize_to_buffer``. None if
    ``item`` goes as it is.

    The caller removes the directory of the result after it sends it (``wire`` does this).
    The expansion of the result is the bytes of ``item``. ``item`` is one of:

    - a ``Signed``: the body is a block that holds the blocks of its texts.
    - a message with the bibliography as its last field (``Payment``, ``PoWRequired``,
      ``Service``): the end of the message is a block.
    - a ``SignedBlocks``: a ``Signed`` that this node signed in the block form.
    - a ``ReceivedSigned``: a ``Signed`` whose big texts are in a file.
    - a ``Dir`` of a message that has a bibliography (a service in the registry): the
      big texts are blocks beside the block of the filesystem.

    Other messages go as they are.
    """
    try:
        if isinstance(item, (SignedBlocks, BlockedMessage)):
            return item.directory()
        if isinstance(item, Dir):
            return _dir_to_wire(item)
        if isinstance(item, celaut.Signed):
            return _signed_to_wire(item)
        if isinstance(item, ReceivedSigned):
            return _received_to_wire(item)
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
    if isinstance(items, (Message, Dir, SignedBlocks, ReceivedSigned, BlockedMessage)):
        if isinstance(items, (Dir, SignedBlocks, ReceivedSigned, BlockedMessage)) \
                or isinstance(items, celaut.Signed) or _has_bibliography(items):
            return _each([items])
        return items
    if isinstance(items, (bytes, str)) or not hasattr(items, "__iter__"):
        return items
    return _each(items)


def _each(items: Iterable) -> Iterator:
    for item in items:
        made = to_wire(item)
        if made is not None:
            folder = str(made.dir)
        elif isinstance(item, (SignedBlocks, ReceivedSigned)):
            # The rule of each message: with no transport form, it goes inline.
            # ``inline_file`` reads the texts on disk, so it raises if the cache
            # directory cannot be written: the send then fails.
            made = item.inline_file()
            folder = os.path.dirname(str(made.dir))
        else:
            yield inline(item)
            continue
        try:
            yield made
        finally:
            shutil.rmtree(folder, ignore_errors=True)


# The tag of ``Descriptor.Part.text`` (field 1, bytes): a block with this tag is a text.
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
                tail = (tail + buffer.chunk[-TAIL_BYTES:])[-TAIL_BYTES:]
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
# A received directory with a tail block
# ---------------------------------------------------------------------------

def _splice(directory: str, entries: list, block_id: str, start: int) -> None:
    """Add the content of the block ``block_id``, which starts at ``start`` in the message, to
    ``entries``. The last entry is a part, and the content continues it. A block inside this
    one stays a block, at its new positions. The content of the block is written by chunks."""
    path = _path(block_id)
    inner = os.path.join(path, METADATA_FILE_NAME)
    last = os.path.join(directory, str(entries[-1]))
    if not os.path.isfile(inner):  # One file, or a range of a file of the contract.
        with open(last, "ab") as f:
            for piece in read_block(block_id=block_id, ignore_blocks=True):
                f.write(piece)
        return
    manifest_block_ids(path)  # A block id names a file: check each one.
    with open(inner) as f:
        inside = json.load(f)
    at = start
    for entry in inside:
        if type(entry) is int:
            part = os.path.join(path, str(entry))
            with open(part, "rb") as source, open(os.path.join(directory, str(entries[-1])), "ab") as f:
                shutil.copyfileobj(source, f, CHUNK_SIZE)
            at += os.path.getsize(part)
            continue
        name, positions = entry
        length = get_expanded_block_length(name)
        if positions:
            number = max(e for e in entries if type(e) is int) + 1
            open(os.path.join(directory, str(number)), "wb").close()
            entries += [[name, [start + position for position in positions]], number]
        else:
            _splice(directory, entries, name, at)
        at += length


def splice_tail_block(directory: str) -> None:
    """Remove the tail block of the message received in ``directory``. Other input stays as
    it is.

    A tail block has no positions: it holds the last fields of the message, and no one field.
    A sender can make this form (``_tail_to_wire``). bee-rpc receives it, but ``wbp.bin``
    cannot have a pointer for it, and ``stored_form.read`` refuses the directory. This
    function writes the content of the block in the parts. The expanded bytes do not change.
    Raises ``StoredFormError`` or ``InvalidBlockIdError``.
    """
    manifest = os.path.join(str(directory), METADATA_FILE_NAME)
    if not os.path.isfile(manifest):
        return
    directory = str(directory)
    try:
        manifest_block_ids(directory)
        with open(manifest) as f:
            entries = json.load(f)
        tail = next((i for i, entry in enumerate(entries)
                     if type(entry) is not int and not entry[1]), None)
        if tail is None:
            return
        # bee-rpc accepts only empty parts after a tail block.
        before = entries[:tail]
        start = sum(os.path.getsize(os.path.join(directory, str(e))) if type(e) is int
                    else get_expanded_block_length(e[0]) for e in before)
        _splice(directory, before, entries[tail][0], start)
        with open(manifest, "w") as f:
            json.dump(before, f)
        generate_wbp_file(directory)
    except InvalidBlockIdError:
        raise
    except Exception as e:  # bee-rpc raises a plain Exception for a wrong ``_.json``.
        raise StoredFormError(f"The last block of '{directory}' cannot be read: {e}") from e


# ---------------------------------------------------------------------------
# Reading: the expanded form
# ---------------------------------------------------------------------------

class MissingBlock(Exception):
    """A text part points to a block that this node does not hold. The expanded bytes cannot
    be made."""


class StoredService(NamedTuple):
    """A service as the node stores it: the message of ``wbp.bin``, with its pointers.

    ``texts`` has the text parts of its bibliographies that are block pointers, by the id of
    the block, in order. ``sizes`` has the length of the content of each of these blocks.
    ``own`` has the block id of each pointer of the bibliography of ``message`` itself, by
    ``(entry, part)``."""
    message: celaut.Service
    texts: Dict[str, list]
    sizes: Dict[str, int]
    own: Dict[tuple, str]


def read_stored(service_path: str) -> StoredService:
    """The service stored at ``service_path`` (a multiblock directory or one file).

    A text is a pointer only if ``_.json`` has a block at its place (``stored_form.read``). The
    author can write another text with the same bytes, and it stays a text. Raises
    ``StoredFormError`` if ``_.json`` does not agree with ``wbp.bin``.
    """
    path = str(service_path)
    if not os.path.isdir(path):
        with open(path, "rb") as f:
            return StoredService(celaut.Service.FromString(f.read()), {}, {}, {})
    # The parser does not give the place of a field. For this reason it reads a random mark in
    # the place of each pointer to a text, and then each mark becomes its pointer again.
    marks: Dict[bytes, Block] = {}

    def mark(block: Block) -> bytes:
        name = os.urandom(len(block.pointer()))
        marks[name] = block
        return name

    message = celaut.Service.FromString(b"".join([
        piece if not isinstance(piece, Block) else mark(piece) if piece.is_text else piece.pointer()
        for piece in stored_form.read(path)]))
    texts: Dict[str, list] = {}
    sizes: Dict[str, int] = {}
    lengths = {len(name) for name in marks}
    own = {
        (e, p): marks[part.text].block_id
        for e, entry in enumerate(message.bibliography if marks else ())
        for p, part in enumerate(parts_of(entry))
        if len(part.text) in lengths and part.text in marks
    }
    for part in _texts(message) if marks else ():
        text = part.text
        block = marks.get(text) if len(text) in lengths else None
        if block is not None:
            part.text = block.pointer()
            texts.setdefault(block.block_id, []).append(part)
            if sizes.setdefault(block.block_id, block.size) != block.size:
                raise StoredFormError(f"The block {block.block_id} has two lengths.")
    return StoredService(message, texts, sizes, own)


class _BlockText(formal_parts.Content):
    """A text of a stored service that is in a block."""

    def __init__(self, stored: StoredService, block_id: str):
        self._stored = stored
        self.key = self.block = block_id
        self.size = stored.sizes[block_id]

    def chunks(self) -> Iterator[bytes]:
        return _content(self._stored, self.key)

    def check(self) -> None:
        _check_held(self._stored, self.key)


def stored_bibliography(stored: StoredService) -> Optional[list]:
    """The bibliography of ``stored.message`` for ``descriptor_file.equal`` and
    ``descriptor_file.local_hash``, with no content of a block in memory. None if it is empty,
    as ``descriptor_file.bibliography_of``. It is not the bibliography of a nested message.

    An entry with no pointer is the message of the entry. An entry with a pointer is a list of
    parts, in which the value of the pointer is a ``formal_parts.Content``. The reader of its
    content raises ``MissingBlock`` for a block that this node does not hold.
    """
    out = []
    for e, entry in enumerate(stored.message.bibliography):
        parts = parts_of(entry)
        if any((e, p) in stored.own for p in range(len(parts))):
            entry = [
                (formal_parts.TEXT, _BlockText(stored, stored.own[e, p])) if (e, p) in stored.own
                else part for p, part in enumerate(parts)]
        out.append(entry)
    return out or None


def dependency_bibliographies(stored: StoredService) -> Callable[[Message], Optional[list]]:
    """``stored_bibliography`` for a service that ``stored.message`` holds (the one of a
    workload): the result of the function for that message. Call it after ``check_texts``.

    It writes a random mark in place of each pointer of ``stored.message``, so a text of the
    author that has the bytes of a pointer stays a text.
    """
    marks: Dict[bytes, _BlockText] = {}
    for block_id, parts in stored.texts.items():
        if stored.sizes[block_id]:  # ``check_texts`` made an empty text of an empty block.
            mark = os.urandom(32)
            marks[mark] = _BlockText(stored, block_id)
            for part in parts:
                part.text = mark

    def bibliography_of(message: Message) -> Optional[list]:
        out = []
        for entry in message.bibliography:
            parts = parts_of(entry)
            if any(part.text in marks for part in parts):
                entry = [(formal_parts.TEXT, marks[part.text]) if part.text in marks else part
                         for part in parts]
            out.append(entry)
        return out or None

    return bibliography_of


def _check_held(stored: StoredService, block_id: str) -> None:
    """Raise if the node does not hold the block ``block_id`` of ``stored`` with its length."""
    if not block_exists(block_id):
        raise MissingBlock(f"The node does not hold the block {block_id}.")
    if get_expanded_block_length(block_id) != stored.sizes[block_id]:
        raise StoredFormError(f"The length of the block {block_id} is not the one of its field.")


def _content(stored: StoredService, block_id: str) -> Iterator[bytes]:
    """The content of the block ``block_id`` of ``stored``, in pieces. bee-rpc checks its hash."""
    _check_held(stored, block_id)
    return read_block(block_id=block_id, ignore_blocks=True)


def expand_bibliographies(stored: StoredService) -> celaut.Service:
    """The message of ``stored`` with the content of its block in place of each pointer, in its
    bibliography and in each nested one. These are the bytes that the id covers.

    It changes ``stored.message``. It uses ``expansion_size`` bytes, so the caller asks for them
    first. Raises ``MissingBlock`` for a block that this node does not hold.
    """
    for block_id, parts in stored.texts.items():
        text = b"".join(_content(stored, block_id))
        for part in parts:
            part.text = text
    return stored.message


def check_texts(stored: StoredService) -> celaut.Service:
    """The message of ``stored``, for ``descriptor_file.validate``. The result of that check is
    the one of the expanded message.

    The check uses only one fact of a text: if it is empty. A pointer is not empty. Thus the
    pointers stay, and only the pointer to an empty block becomes an empty text. This function
    reads each block one time, in pieces, and keeps none of its bytes. Raises ``MissingBlock``
    for a block that this node does not hold.
    """
    for block_id, parts in stored.texts.items():
        for _ in _content(stored, block_id):
            pass
        if not stored.sizes[block_id]:
            for part in parts:
                part.text = b""
    return stored.message


def expansion_size(stored: StoredService) -> int:
    """The number of bytes that ``expand_bibliographies`` writes in the message. Each part has
    its own copy of its block."""
    return sum(len(parts) * stored.sizes[block_id] for block_id, parts in stored.texts.items())


def service_blocks(service_path: str) -> List[str]:
    """The ids of the blocks of the big texts of the service stored at ``service_path`` (a
    multiblock directory), once each: the ones of its bibliography and of each nested one. The
    blocks can be absent from this node. Empty for a service that is one file, or with no
    ``wbp.bin``. These blocks are not part of the filesystem. Raises ``StoredFormError`` if
    ``_.json`` does not agree with ``wbp.bin``: the blocks are then not known."""
    if not os.path.isfile(os.path.join(str(service_path), WITHOUT_BLOCK_POINTERS_FILE_NAME)):
        return []
    return list(dict.fromkeys(piece.block_id for piece in stored_form.read(str(service_path))
                              if isinstance(piece, Block) and piece.is_text))


def _file_chunks(path: str) -> Iterator[bytes]:
    with open(path, "rb") as f:
        yield from iter(lambda: f.read(CHUNK_SIZE), b"")


def read_message(item):
    """The message of a ``Dir`` that a reader got in Dir mode. Other items stay as they are.

    The directory holds the expanded bytes of the message, with the blocks that the node
    kept in its block directory. This function removes the directory after it reads it, also
    when it refuses the message. A message with more than ``Enviroment.max_inline_size``
    bytes raises ``MessageTooLarge``, as one that bee-rpc parses in memory.
    """
    if not isinstance(item, Dir) or not isinstance(item.type, type) \
            or not issubclass(item.type, Message):
        return item
    path = str(item.dir)
    try:
        limit = Enviroment.max_inline_size
        content = io.BytesIO()
        for piece in (read_multiblock_directory(path, ignore_blocks=True)
                      if os.path.isdir(path) else _file_chunks(path)):
            if content.tell() + len(piece) > limit:
                raise MessageTooLarge(
                    f"The message to read in memory has more than {limit} bytes.")
            content.write(piece)
        data = content.getvalue()
    finally:
        if os.path.isdir(path):
            shutil.rmtree(path, ignore_errors=True)
        elif os.path.exists(path):
            os.remove(path)
    return item.type.FromString(data)
