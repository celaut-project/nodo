"""The signature of a chat entry, with no database.

A node that keeps a conversation signs each message that it stores (``ChatEntry``): the
messages of the client, as a receipt that the node got them, and the answers of the
operator. A client or an operator that holds the entries can show them to others as
evidence of what the node said and kept. The hash and the check are here, apart from the
node, so that a reader of an exported conversation checks it with no state of any node
(``nodo chat_verify``).

An entry goes on the wire in a ``Signed`` (``ChatThread.entries``, ``ChatAck.entry``): the
node signs the exact bytes of its ``Signed.Body``. The hash of an entry is the hash of
``celaut-chat-entry:`` and the canonical encoding of the entry, with its ``prev_hash`` and
its ``client_ref``. The contract gives this to the celaut-chat layer, which has no
descriptor yet (open question in contract/PENDING.md).

Each entry holds the hash of the entry before it in the same conversation (``prev_hash``),
so a node cannot remove or add a message in the middle without a break in the chain.

The signature binds the node and nobody else (docs/CHAT_EVIDENCE.md).
"""
from __future__ import annotations
import hashlib
from typing import Iterable, Optional, Tuple

from protos import celaut_pb2
from protos import chat_pb2
from src.identity import signed as signed_mod
from src.identity.node_identity import normalize_public_key_hex

_CLIENT_REF_PREFIX = "celaut-chat-client:"
_GENESIS_PREFIX = "celaut-chat-genesis:"
_ENTRY_PREFIX = "celaut-chat-entry:"
# The type of every hash of a conversation: blake2b-256 (the digest of the empty input).
HASH_TYPE = hashlib.blake2b(b"", digest_size=32).digest()


def _blake(text: str) -> str:
    return hashlib.blake2b(text.encode("utf-8"), digest_size=32).hexdigest()


def as_hash(hex_: str) -> celaut_pb2.Hash:
    """A blake2b-256 digest (lowercase hex) as a ``celaut.Hash``; empty for ""."""
    if not hex_:
        return celaut_pb2.Hash()
    return celaut_pb2.Hash(type=HASH_TYPE, value=bytes.fromhex(hex_))


def hex_of(hash_) -> str:
    """The lowercase hex of the value of a ``celaut.Hash`` ("" when absent)."""
    if isinstance(hash_, str):
        return hash_
    return bytes(hash_.value).hex() if hash_ is not None else ""


def client_ref(client_id: str) -> str:
    """The hash that stands for ``client_id`` in a signed entry (``ChatEntry.client_ref``).

    Blake2b-256 hex of ``celaut-chat-client:`` followed by the client_id. A client_id is a
    credential, so it never goes into a signed conversation that can be shown to others.
    """
    return _blake(_CLIENT_REF_PREFIX + client_id)


def genesis_hash(client_ref_: str, conversation_id: int) -> str:
    """The ``prev_hash`` of the first message of a conversation."""
    return _blake(f"{_GENESIS_PREFIX}{client_ref_}#{int(conversation_id)}")


def _with_client(client_ref_: str, entry: chat_pb2.ChatEntry) -> chat_pb2.ChatEntry:
    if entry.HasField("client_ref") or not client_ref_:
        return entry
    copy = chat_pb2.ChatEntry()
    copy.CopyFrom(entry)
    copy.client_ref.CopyFrom(as_hash(client_ref_))
    return copy


def entry_hash(client_ref_: str, entry: chat_pb2.ChatEntry) -> str:
    """Blake2b-256 hex of ``celaut-chat-entry:`` and the canonical encoding of the entry.

    An entry with no ``client_ref`` gets ``client_ref_`` before it is hashed."""
    data = _with_client(client_ref_, entry).SerializeToString(deterministic=True)
    return hashlib.blake2b(_ENTRY_PREFIX.encode("utf-8") + data, digest_size=32).hexdigest()


def open_entry(signed: celaut_pb2.Signed, client_ref_: str,
               peer_id: str) -> Optional[chat_pb2.ChatEntry]:
    """The ``ChatEntry`` in ``signed`` when ``peer_id`` signed it for the client of
    ``client_ref_``, else None."""
    if not isinstance(signed, celaut_pb2.Signed):
        return None
    opened = signed_mod.open_signed(signed, chat_pb2.ChatEntry)
    if opened is None or opened.signer_hex != normalize_public_key_hex(peer_id or ""):
        return None
    if hex_of(opened.content.client_ref) != client_ref_:
        return None
    return opened.content


def verify_entry(signed: celaut_pb2.Signed, client_ref_: str, peer_id: str) -> bool:
    """Whether ``peer_id`` signed exactly this entry, for the client of ``client_ref_``."""
    return open_entry(signed, client_ref_, peer_id) is not None


def content(signed) -> Optional[chat_pb2.ChatEntry]:
    """The ``ChatEntry`` of a ``Signed``, with no check; the entry itself if it is one."""
    if isinstance(signed, chat_pb2.ChatEntry):
        return signed
    return signed_mod.content(signed, chat_pb2.ChatEntry)


def verify_chain(entries: Iterable[celaut_pb2.Signed], client_ref_: str,
                 peer_id: str) -> Tuple[bool, bool, str]:
    """Check the signed entries of one conversation, in order of sequence.

    Returns ``(valid, from_start, reason)``. ``valid`` is true if each entry has a valid
    signature, all are of the same conversation, the sequences grow, and each ``prev_hash``
    is the hash of the entry before. ``from_start`` is true if the first entry is the first
    message of the conversation (its ``prev_hash`` is the genesis hash). If it is not, the
    node removed the older messages (the cap of stored messages), and the first link
    cannot be checked: the entries are still signed. ``reason`` says what is wrong when
    ``valid`` is false.
    """
    previous: Optional[chat_pb2.ChatEntry] = None
    previous_hash = ""
    from_start = False
    for signed in entries:
        entry = open_entry(signed, client_ref_, peer_id)
        if entry is None:
            shown = content(signed)
            number = shown.sequence if shown is not None else "?"
            return False, False, f"the signature of the entry {number} is not valid"
        prev = hex_of(entry.prev_hash)
        if previous is None:
            from_start = prev == genesis_hash(client_ref_, entry.conversation_id)
        else:
            if entry.conversation_id != previous.conversation_id:
                return False, from_start, f"the entry {entry.sequence} is of another conversation"
            if entry.sequence <= previous.sequence:
                return False, from_start, f"the sequence {entry.sequence} does not grow"
            if prev != previous_hash:
                return False, from_start, (
                    f"the entry {entry.sequence} does not follow the entry {previous.sequence}"
                )
        previous, previous_hash = entry, entry_hash(client_ref_, entry)
    return True, from_start, ""
