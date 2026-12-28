"""Chat between a client and the operator of a node (issue: peer chat; issue #431).

A free-text channel outside any service execution. Without it, there is no way for a
client to reach the operator of a node when something about a shared instance or a
payment goes wrong, and the operator cannot answer.

**One kind of conversation.** A conversation is always opened by a client against a
node, and it lives on that node. Its name is ``client_id#number``: ``client_id`` is the
id that the node gave to the client, ``number`` is 1 for the first conversation of that
client, then 2, 3, and so on. The node gives the number, and it never reuses one, so the
name is unique in the node and both sides use it. A message names a conversation by
``number``; ``0`` opens a new one.

The operator of a node that wants to talk to the operator of another node is a client of
that other node (the client_id that it holds there, ``peer.remote_client_id``), the same
as any other client. So the node keeps two kinds of rows, in the same tables:

* *served*: a conversation of one of its own clients. The operator answers it
  (:func:`reply`). A client that is bound to a peer is a client like any other.
* *mirror*: a conversation that this node opened as a client of another node. It lives
  on that node. The rows here are a local copy, so that the operator reads them with no
  network, and :func:`sync_all` fills them with the answers (``GetChatThread``).

**Binding a client to a peer** (``associate_client_with_peer``) changes nothing in the
conversations. The peer of a served conversation is read from the binding when needed
(the view ``chat_threads``), so the conversations that exist stay the same and a reader
groups them by peer.

**How a client learns about an answer.** The node never sends it: the client reads the
messages with ``GetChatThread`` and a cursor, the ``sequence`` of the last message that
it has. ``ChatThread.latest`` tells at once if there is something new. For a mirror,
:func:`sync_all` does this for every peer; the daemon runs it on a timer and the commands
that read a conversation run it first.

**Evidence.** The node that keeps a conversation signs every message that it stores, and
chains the messages of a conversation (``src/identity/chat_signature.py``). The signature
binds that node and nobody else. A mirror checks each entry that it copies and refuses the
ones that do not verify. :func:`export_conversation` writes a conversation with its
signatures, with a hash of the client_id instead of the client_id, and
:func:`verify_document` checks it with no state of any node (docs/CHAT_EVIDENCE.md).

Authentication is the same as every other client-facing RPC of the gateway: ``client_id``
is a bearer credential, like ``TokenMessage.token``. A peer that wants to be recognised
signs over the client_id in the request that creates it (a ``Signed`` ``Client``,
``manager.associate_client_with_peer``), not in ``Chat``: a
signature in ``Chat`` would have put a bearer secret inside a message that others may
relay.
"""
from __future__ import annotations

import os
import time
from typing import Callable, Iterator, List, Optional, Tuple

from protos import celaut_pb2
from protos import registry_pb2
from protos import chat_pb2
from src.database.sql_connection import SQLConnection
from src.gateway.client_pow import verify_client_id
from src.identity import chat_signature, node_identity
from src.identity import signed as signed_mod
from src.identity.grpc_transport import peer_channel
from src.utils.bee_client import BeeClient
from src.manager.manager import get_client_id_on_other_peer
from src.utils import integer_text, logger as log
from src.utils.config import ConfigManager
from src.utils.verify import registry_service_id
from src.utils.short_key import short_key

env_manager = ConfigManager()
sc = SQLConnection()

MAX_MESSAGE_BYTES = int(env_manager.get("chat.MAX_MESSAGE_BYTES", 4096) or 4096)
# The most messages that the node keeps for one client, over all its conversations.
MAX_STORED_MESSAGES_PER_CLIENT = int(
    env_manager.get("chat.MAX_STORED_MESSAGES_PER_CLIENT", 200) or 200
)
# How often the daemon copies the answers of the peers (see :func:`sync_tick`).
SYNC_INTERVAL_SECONDS = int(env_manager.get("chat.SYNC_INTERVAL_SECONDS", 30) or 30)
MAX_TOPIC_CHARS = 120
# The most messages one GetChatThread answer holds.
MAX_THREAD_ENTRIES_PER_ANSWER = 200

# The shape a shared service's Metadata (issue #438, `ChatMessage.service`) must
# have to be stored. It comes from a peer, so it is bounded like a body is: a cap on
# its serialized size (which also bounds everything nested in it), and hashes and
# tags that are few and short -- the parts the card shows and `get` is handed.
MAX_SERVICE_METADATA_BYTES = 32 * 1024
MAX_SERVICE_HASHES = 8
MAX_SERVICE_HASH_BYTES = 64
MAX_SERVICE_TAGS = 16
MAX_SERVICE_TAG_CHARS = 64


class ChatError(Exception):
    """A Chat message was refused: unknown client_id or conversation, or a bad body."""


def format_ref(client_id: str, number: int) -> str:
    """The name of a conversation: ``client_id#number``."""
    return f"{client_id}#{int(number)}"


def parse_ref(ref: str) -> Tuple[str, int]:
    """The ``(client_id, number)`` of a name ``client_id#number``. Raises :class:`ChatError`.

    The number is ASCII digits with no leading zero (``integer_text.integer_of``), so a
    conversation has one name: ``client#12``, not also ``client#012`` or ``client#١٢``.
    """
    client_id, separator, number = (ref or "").rpartition("#")
    value = integer_text.integer_of(number)
    if not separator or not client_id or value is None or value < 1:
        raise ChatError(f"{ref!r} is not a conversation. A conversation is client_id#number.")
    return client_id, value


def _validated_body(body: str) -> str:
    if not body:
        raise ChatError("Message is empty.")
    if len(body.encode("utf-8")) > MAX_MESSAGE_BYTES:
        raise ChatError(
            f"Message is over the {MAX_MESSAGE_BYTES}-byte limit; send something shorter."
        )
    return body


def service_fallback_line(metadata: registry_pb2.Metadata) -> str:
    """The line a shared service travels as in ``body``, for a reader without cards.

    A node that predates ``ChatMessage.service`` skips the field and shows only the
    body, so the body has to name the service on its own -- by the sender's registry
    id, the one ``nodo get`` there took. A reader that has the Metadata strips this
    exact line back off (:func:`_strip_fallback`) rather than show the service twice.
    """
    return _fallback_line(registry_service_id(metadata) or "", list(metadata.hashtag.tag))


def _fallback_line(service_id: str, tags: List[str]) -> str:
    tagged = f" ({', '.join(tags)})" if tags else ""
    return f"[service {service_id}{tagged} -- get it with: nodo get {service_id}]"


def _strip_fallback(body: str, metadata: registry_pb2.Metadata) -> str:
    # The sender named the service by *its* registry hash type, which need not be
    # this node's, so the line may carry any of the Metadata's hashes.
    # The message carries no tags (ChatMessage.service is the hashes only), so the tags
    # in the line are any text in one pair of parentheses.
    import re
    last = body.rsplit("\n", 1)
    line = last[-1]
    for hash in metadata.hashtag.hash:
        service_id = re.escape(hash.value.hex())
        if re.fullmatch(rf"\[service {service_id}( \([^()\n]*\))? -- get it with: "
                        rf"nodo get {service_id}\]", line):
            return "" if len(last) == 1 else last[0]
    return body


def _metadata_of(hashes) -> registry_pb2.Metadata:
    """The Metadata that this node keeps for a shared service: the content hashes of
    ``ChatMessage.service`` or ``ChatEntry.service``, with no tag (the message carries none)."""
    metadata = registry_pb2.Metadata()
    metadata.hashtag.hash.extend(hashes)
    return metadata


def _validated_service(metadata: registry_pb2.Metadata) -> registry_pb2.Metadata:
    if metadata.ByteSize() > MAX_SERVICE_METADATA_BYTES:
        raise ChatError(
            f"The shared service's metadata is over the {MAX_SERVICE_METADATA_BYTES}-byte limit."
        )
    hashes = metadata.hashtag.hash
    if not hashes or len(hashes) > MAX_SERVICE_HASHES or any(
        not hash.type or not hash.value
        or len(hash.type) > MAX_SERVICE_HASH_BYTES or len(hash.value) > MAX_SERVICE_HASH_BYTES
        for hash in hashes
    ):
        raise ChatError(
            f"The shared service must carry 1 to {MAX_SERVICE_HASHES} hashes, each a type "
            f"and a value of up to {MAX_SERVICE_HASH_BYTES} bytes."
        )
    tags = metadata.hashtag.tag
    if len(tags) > MAX_SERVICE_TAGS or any(
        not tag.strip() or len(tag) > MAX_SERVICE_TAG_CHARS or "\n" in tag for tag in tags
    ):
        raise ChatError(
            f"The shared service's tags must be at most {MAX_SERVICE_TAGS} single-line "
            f"tags of up to {MAX_SERVICE_TAG_CHARS} characters."
        )
    return metadata


def local_service_metadata(service: str) -> registry_pb2.Metadata:
    """The Metadata of a service in this node's own registry, by id or tag.

    The same Metadata ``nodo services``, ``get`` and ``execute`` read, sent as it is.
    Only a service this node holds can be shared, and only if its Metadata names it
    by the id the registry keys it under -- the card is a promise that the Metadata
    leads to something real, and the one place that can be checked is here.
    """
    from src.commands.__by_tag import get_id
    from src.utils.utils import read_metadata_from_disk

    registry = env_manager.get("REGISTRY")
    service_id = (get_id(service) or service or "").lower()
    if not service_id or not os.path.isdir(os.path.join(registry, service_id)):
        raise ChatError(f"{service} is not a service in the local registry.")
    metadata = read_metadata_from_disk(service_hash=service_id)
    if metadata is None or registry_service_id(metadata) != service_id:
        raise ChatError(f"{service}'s metadata does not name it by its registry id.")
    return _validated_service(metadata)


def _validated_topic(topic: Optional[str]) -> str:
    topic = " ".join((topic or "").split())
    if len(topic) > MAX_TOPIC_CHARS:
        raise ChatError(f"The topic is over {MAX_TOPIC_CHARS} characters; use a shorter one.")
    return topic


# ---------------------------------------------------------------------------------------
# The node that serves the conversations.


def _seal(client_id: str, number: int, from_operator: bool, body: str,
          service: Optional[registry_pb2.Metadata]):
    """The function that signs a message of a conversation that this node keeps.

    It is called by the database inside the transaction that gives the sequence, so the
    chain of the conversation never has two messages after the same one.
    """
    client_ref = chat_signature.client_ref(client_id)

    def seal(sequence: int, ts: int, previous_hash: Optional[str]):
        prev_hash = previous_hash or chat_signature.genesis_hash(client_ref, number)
        entry = chat_pb2.ChatEntry(
            sequence=sequence, conversation_id=number, ts=ts, from_operator=from_operator,
            body=body, prev_hash=chat_signature.as_hash(prev_hash),
            client_ref=chat_signature.as_hash(client_ref),
        )
        if service is not None:
            entry.service.extend(service.hashtag.hash)
        digest = chat_signature.entry_hash(client_ref, entry)
        # The signature column keeps the Signed of the entry, in hexadecimal. With no
        # identity key the entry has no signature, and a reader refuses it.
        signed = signed_mod.wrap(entry)
        return digest, prev_hash, signed.SerializeToString().hex() if signed else ""
    return seal


def _entry_of(row, conversation: Optional[int] = None,
              client_id: Optional[str] = None) -> chat_pb2.ChatEntry:
    """The ChatEntry of a row of the messages, with no signature."""
    row = dict(row)
    client_id = client_id or row.get("client_id")
    entry = chat_pb2.ChatEntry(
        sequence=row["sequence"], ts=row["ts"],
        conversation_id=int(conversation or row.get("conversation") or 0),
        from_operator=bool(row["from_operator"]), body=row["body"],
        prev_hash=chat_signature.as_hash(row["prev_hash"] or ""),
    )
    if client_id:
        entry.client_ref.CopyFrom(chat_signature.as_hash(chat_signature.client_ref(client_id)))
    if row["service_metadata"] is not None:
        metadata = registry_pb2.Metadata()
        metadata.ParseFromString(row["service_metadata"])
        entry.service.extend(metadata.hashtag.hash)
    return entry


def _to_entry(row, conversation: Optional[int] = None,
              client_id: Optional[str] = None) -> Optional[celaut_pb2.Signed]:
    """The Signed ChatEntry of a row of ``get_chat_messages_after``: the one that the node
    stored.

    A row that the node stored with no identity key has no signature: it gives the entry
    with no signature, and a reader refuses it. A row whose signature is not the hex of a
    Signed was written before the entries were Signed. It gives None: the node does not
    sign it again and does not give it with no signature (#699, comment 7436361051).
    """
    if not row["signature"]:
        return celaut_pb2.Signed(body=celaut_pb2.Signed.Body(
            content=_entry_of(row, conversation, client_id).SerializeToString()
        ).SerializeToString())
    try:
        signed = celaut_pb2.Signed.FromString(bytes.fromhex(row["signature"]))
    except Exception:
        return None
    return signed if signed.body and signed.signature else None


def receive_chat_message(message: chat_pb2.ChatMessage) -> celaut_pb2.Signed:
    """Verify and store an incoming Chat message. Return the entry that was stored, as a
    Signed ChatEntry of this node.

    Raises :class:`ChatError` when ``client_id`` is not a client of this node, the
    conversation is not one of that client, or the body or the shared service is not
    valid. Nothing is stored in that case, and no conversation is opened.

    ``conversation_id`` 0 opens a new conversation of the client with the next number
    (``topic`` is its label). A message in a conversation that the operator closed opens
    it again: the client waits for an answer. The entry is the receipt of this node: it
    carries the number of the conversation, the sequence and the time, and the signature.
    """
    client_id = message.client_id
    # The tag first (issue #727): CPU only. An id that this node did not issue costs no
    # read of the database.
    if not verify_client_id(client_id) or not sc.client_exists(client_id=client_id):
        raise ChatError("Unknown client_id.")

    body = _validated_body(message.body)
    # A shared service (issue #438). Validated before anything is stored, like the
    # body: malformed Metadata refuses the whole message rather than storing a card
    # the TUI would then offer to `get`.
    service = _validated_service(_metadata_of(message.service)) if message.service else None
    if service is not None:
        body = _strip_fallback(body, service)

    number = int(message.conversation_id)
    if number:
        row = sc.get_chat_thread_row(client_id=client_id, number=number)
        if row is None or row["opened_by_us"]:
            raise ChatError(f"Unknown conversation {format_ref(client_id, number)}.")
        if row["closed_at"]:
            sc.reopen_chat_conversation(client_id=client_id, number=number)
    else:
        topic = _validated_topic(message.topic) if message.HasField("topic") else ""
        number = sc.open_chat_conversation(client_id=client_id, topic=topic)

    sequence = sc.add_chat_message(
        client_id=client_id, conversation=number, from_operator=False, body=body,
        ts=int(time.time()), keep_per_client=MAX_STORED_MESSAGES_PER_CLIENT, service=service,
        seal=_seal(client_id, number, False, body, service),
    )
    log.LOGGER(f"Chat message {sequence} stored in {format_ref(client_id, number)}.")
    [stored] = sc.get_chat_messages_after(client_id=client_id, after_sequence=sequence - 1, limit=1)
    return _to_entry(stored)


def get_client_thread(client_id: str, after_sequence: int = 0) -> chat_pb2.ChatThread:
    """The ChatThread of ``client_id`` for ``GetChatThread``.

    The messages with a sequence over ``after_sequence``, in order, of all the
    conversations of the client. At most ``MAX_THREAD_ENTRIES_PER_ANSWER``: if there
    are more, these are the first ones after the cursor (not the newest), so a client
    that moves its cursor to the last sequence that it got reads everything. ``latest``
    is the last sequence of the client whatever the cut, 0 if it has no message. Each
    entry carries the signature of this node. A row written before the entries were
    Signed is left out (``_to_entry``).
    """
    thread = chat_pb2.ChatThread(latest=sc.get_chat_latest(client_id=client_id))
    for row in sc.get_chat_messages_after(
        client_id=client_id, after_sequence=after_sequence,
        limit=MAX_THREAD_ENTRIES_PER_ANSWER,
    ):
        signed = _to_entry(row)
        if signed is not None:
            thread.entries.append(signed)
    return thread


def _reply_as_operator(client_id: str, number: int, body: str,
                       service: Optional[str] = None) -> int:
    """Store the answer of the operator in a served conversation; return its sequence.

    Nothing is sent: the client reads it with ``GetChatThread``.
    """
    row = sc.get_chat_thread_row(client_id=client_id, number=number)
    if row is None or row["opened_by_us"]:
        raise ChatError(f"{format_ref(client_id, number)} is not a conversation of a client of this node.")
    if row["closed_at"]:
        raise ChatError(f"{format_ref(client_id, number)} is closed; reopen it before replying.")
    metadata = local_service_metadata(service) if service else None
    if body or metadata is None:
        _validated_body(body)
    sequence = sc.add_chat_message(
        client_id=client_id, conversation=number, from_operator=True, body=body,
        ts=int(time.time()), keep_per_client=MAX_STORED_MESSAGES_PER_CLIENT, service=metadata,
        seal=_seal(client_id, number, True, body, metadata),
    )
    log.LOGGER(f"Chat answer {sequence} stored in {format_ref(client_id, number)}.")
    return sequence


# ---------------------------------------------------------------------------------------
# The node that is the client (a mirror of a conversation that lives on another node).


def _client_id_on(peer_id: str) -> str:
    """The client_id that this node holds on ``peer_id``; it becomes a client if it has none."""
    if not sc.peer_exists(peer_id=peer_id):
        raise ChatError(f"{peer_id} is not a known peer.")
    client_id = sc.get_peer_client(peer_id=peer_id)
    if not client_id:
        try:
            # Also the call that lets the peer bind that new client_id to this node.
            client_id = get_client_id_on_other_peer(peer_id=peer_id)
        except Exception as e:
            raise ChatError(f"Could not become a client of {peer_id}: {e}") from e
    if not client_id:
        raise ChatError(f"Could not become a client of {peer_id}.")
    return client_id


def _send_to_peer(peer_id: str, client_id: str, conversation_id: int, body: str,
                  service: Optional[str] = None, topic: str = "") -> chat_pb2.ChatEntry:
    """Send one message to ``peer_id`` in a conversation of ``client_id``.

    Returns the entry that the peer stored: its receipt. The signature of the receipt is
    checked, and a receipt that does not verify is an error, because it is the evidence
    that the peer got the message.
    """
    metadata = local_service_metadata(service) if service else None
    wire_body = body
    if metadata is not None:
        line = service_fallback_line(metadata)
        wire_body = f"{body}\n{line}" if body else line
    _validated_body(wire_body)
    topic = _validated_topic(topic)

    chat_message = chat_pb2.ChatMessage(
        client_id=client_id, conversation_id=int(conversation_id), body=wire_body,
    )
    if topic and not conversation_id:
        chat_message.topic = topic
    if metadata is not None:
        chat_message.service.extend(metadata.hashtag.hash)

    ack = BeeClient.chat(peer_channel(peer_id=peer_id), chat_message)
    if ack is None or not ack.stored:
        # The reason of the peer travels back as it is: the node of the peer knows why.
        raise ChatError((ack.reason if ack is not None else "") or f"{peer_id} refused the message.")
    entry = chat_signature.open_entry(
        ack.entry, chat_signature.client_ref(client_id), peer_id) if ack.HasField("entry") else None
    if entry is None or not entry.conversation_id:
        raise ChatError(
            f"{peer_id} stored the message but its receipt has no valid signature."
        )
    return entry


def open_conversation(peer_id: str, topic: str, body: str, service: Optional[str] = None) -> str:
    """Open a conversation with the operator of ``peer_id`` and send its first message.

    This node acts as a client of that peer. The peer gives the number; the conversation
    is then mirrored here. Returns the name ``client_id#number``. ``topic`` is a label for
    the lists of conversations, ``body`` the first message (it may be empty if
    ``service`` is given).
    """
    topic = _validated_topic(topic)
    client_id = _client_id_on(peer_id)
    receipt = _send_to_peer(peer_id, client_id, 0, body, service=service, topic=topic)
    sc.open_chat_conversation(
        client_id=client_id, topic=topic, remote_peer_id=peer_id, number=receipt.conversation_id,
    )
    _sync_after_send(client_id, peer_id)
    log.LOGGER(f"Opened {format_ref(client_id, receipt.conversation_id)} with peer {short_key(peer_id)}.")
    return format_ref(client_id, receipt.conversation_id)


def _send_in_mirror(row: dict, body: str, service: Optional[str] = None) -> None:
    if row["closed_at"]:
        raise ChatError(f"{row['ref']} is closed; reopen it before replying.")
    _send_to_peer(row["peer_id"], row["client_id"], row["number"], body, service=service)
    _sync_after_send(row["client_id"], row["peer_id"])


def _sync_after_send(client_id: str, peer_id: str) -> None:
    # The message is already stored on the peer. If the read fails now, the next sync
    # brings it, so a failure here is not an error of the send.
    try:
        _sync_client(client_id, peer_id)
    except Exception as e:
        log.LOGGER(f"Chat sync with peer {short_key(peer_id)} failed after a send: {e}")


def _copy_entry(client_id: str, peer_id: str, signed: celaut_pb2.Signed) -> bool:
    """Check one entry that a peer gave, and copy it to the mirror. Return whether it was copied.

    The entry is stored exactly as the peer signed it. It is refused, with a line in the
    log, if the signature is not valid, if it is over the size of a message, if its
    service is not valid, or if it does not follow the message before it in the chain.
    A peer that signs two different messages after the same one is caught by the last
    check, and the signatures are the evidence.
    """
    entry = chat_signature.open_entry(signed, chat_signature.client_ref(client_id), peer_id)
    if entry is None:
        shown = chat_signature.content(signed)
        log.LOGGER(f"Chat entry {shown.sequence if shown is not None else '?'} of peer "
                   f"{short_key(peer_id)} refused: bad signature.")
        return False
    if not entry.conversation_id or not entry.sequence:
        return False
    if len(entry.body.encode("utf-8")) > MAX_MESSAGE_BYTES:
        log.LOGGER(f"Chat entry {entry.sequence} of peer {short_key(peer_id)} refused: too long.")
        return False
    service = None
    if entry.service:
        try:
            service = _validated_service(_metadata_of(entry.service))
        except ChatError:
            log.LOGGER(f"Chat entry {entry.sequence} of peer {short_key(peer_id)} refused: bad service.")
            return False
    last_hash = sc.get_chat_last_hash(client_id=client_id, conversation=entry.conversation_id)
    if last_hash and chat_signature.hex_of(entry.prev_hash) != last_hash:
        log.LOGGER(
            f"Chat entry {entry.sequence} of peer {short_key(peer_id)} refused: it does not follow "
            "the message before it."
        )
        return False
    sc.open_chat_conversation(
        client_id=client_id, remote_peer_id=peer_id, number=entry.conversation_id,
    )
    sc.add_chat_message(
        client_id=client_id, conversation=entry.conversation_id,
        from_operator=entry.from_operator, body=entry.body, ts=entry.ts,
        keep_per_client=MAX_STORED_MESSAGES_PER_CLIENT, sequence=entry.sequence,
        service=service,
        sealed=(chat_signature.entry_hash(chat_signature.client_ref(client_id), entry),
                chat_signature.hex_of(entry.prev_hash), signed.SerializeToString().hex()),
    )
    return True


def _sync_client(client_id: str, peer_id: str) -> int:
    """Copy the new messages of ``client_id`` on ``peer_id`` to the mirror. Return how many."""
    channel = peer_channel(peer_id=peer_id)
    cursor = sc.get_chat_latest(client_id=client_id)
    copied = 0
    while True:
        thread = BeeClient.get_chat_thread(channel, client_id, after_sequence=cursor)
        if thread is None or not thread.entries:
            break
        for entry in thread.entries:
            shown = chat_signature.content(entry)
            cursor = max(cursor, shown.sequence if shown is not None else 0)
            if _copy_entry(client_id, peer_id, entry):
                copied += 1
        if cursor >= thread.latest:
            break
    return copied


def sync_all(peer_id: Optional[str] = None) -> int:
    """Copy the new messages of every mirror (or of one peer's) here. Return how many.

    A peer that does not answer is skipped, and the others still sync.
    """
    copied = 0
    for mirrored in sc.get_mirrored_clients():
        if peer_id is not None and mirrored["peer_id"] != peer_id:
            continue
        try:
            copied += _sync_client(mirrored["client_id"], mirrored["peer_id"])
        except Exception as e:
            log.LOGGER(f"Chat sync with peer {short_key(mirrored['peer_id'])} failed: {e}")
    return copied


_last_sync = 0.0


def sync_tick() -> None:
    """Copy the answers of the peers, at most once every ``SYNC_INTERVAL_SECONDS``.

    Called on every pass of the maintenance loop. It gates itself on the interval and
    never raises, like the other ticks, so a peer that is down cannot stop the loop.
    """
    global _last_sync
    now = time.monotonic()
    if now - _last_sync < SYNC_INTERVAL_SECONDS:
        return
    _last_sync = now
    try:
        sync_all()
    except Exception as e:
        log.LOGGER(f"Chat sync failed: {e}")


# ---------------------------------------------------------------------------------------
# What the operator does, whichever side the conversation is on.


def reply(ref: str, body: str, service: Optional[str] = None) -> None:
    """Send ``body`` in the conversation ``ref`` (``client_id#number``).

    On a served conversation this is the answer of the operator to a client. On a mirror
    this node writes as the client, to the peer where the conversation lives.
    """
    client_id, number = parse_ref(ref)
    row = sc.get_chat_thread_row(client_id=client_id, number=number)
    if row is None:
        raise ChatError(f"No such conversation: {ref}.")
    if row["opened_by_us"]:
        _send_in_mirror(row, body, service=service)
    else:
        _reply_as_operator(client_id, number, body, service=service)


def close_conversation(ref: str) -> None:
    """Mark a conversation closed. Local only -- the other side is never told."""
    client_id, number = parse_ref(ref)
    if sc.get_chat_thread_row(client_id=client_id, number=number) is None:
        raise ChatError(f"No such conversation: {ref}.")
    if not sc.close_chat_conversation(client_id=client_id, number=number):
        raise ChatError(f"Could not close conversation {ref}.")


def reopen_conversation(ref: str) -> None:
    """Undo :func:`close_conversation`, so replying in it is allowed again."""
    client_id, number = parse_ref(ref)
    if sc.get_chat_thread_row(client_id=client_id, number=number) is None:
        raise ChatError(f"No such conversation: {ref}.")
    if not sc.reopen_chat_conversation(client_id=client_id, number=number):
        raise ChatError(f"Could not reopen conversation {ref}.")


def list_conversations(peer_id: Optional[str] = None, opened_by_us: Optional[bool] = None,
                       include_closed: bool = True) -> List[dict]:
    """The conversations, the most recently active first. See :meth:`SQLConnection.list_chat_threads`."""
    return sc.list_chat_threads(
        peer_id=peer_id, opened_by_us=opened_by_us, include_closed=include_closed,
    )


def get_conversation_history(ref: str, limit: int = 200,
                             signatures: bool = True) -> Iterator[dict]:
    """The stored messages of one conversation, oldest first, one at a time. See
    :meth:`SQLConnection.get_conversation_messages`."""
    client_id, number = parse_ref(ref)
    return sc.get_conversation_messages(client_id=client_id, conversation=number, limit=limit,
                                        signatures=signatures)


def get_conversation(ref: str) -> Optional[dict]:
    """One conversation as ``chat_threads`` shows it, or None."""
    client_id, number = parse_ref(ref)
    return sc.get_chat_thread_row(client_id=client_id, number=number)


# ---------------------------------------------------------------------------------------
# Evidence: a conversation with the signatures of the node that keeps it.

EVIDENCE_FORMAT = "celaut-chat-evidence/1"


def export_conversation(ref: str, stream: bool = False) -> dict:
    """The conversation ``ref`` as a document that others can check (docs/CHAT_EVIDENCE.md).

    It holds the id of the node that signed (``node``), a hash of the client_id
    (``client_ref``, never the client_id: it is a credential) and the entries with their
    signatures. :func:`verify_document` checks it with no state of any node. The entries
    are the ones that this node stores; the oldest may be removed by the cap of stored
    messages, and then the document says that it does not start at the first message.

    With ``stream``, ``entries`` is an iterator that makes each entry when it is read: a
    signature has the descriptors and can be big. The refusals are the same, and they come
    from this call, before the first entry.
    """
    client_id, number = parse_ref(ref)
    row = sc.get_chat_thread_row(client_id=client_id, number=number)
    if row is None:
        raise ChatError(f"No such conversation: {ref}.")
    node = row["peer_id"] if row["opened_by_us"] else node_identity.get_node_public_key_hex()
    if not node:
        raise ChatError("This node has no identity key, so it has signed nothing.")
    def refuse(sequence: int):
        raise ChatError(f"The message {sequence} of {ref} has no signature.")

    def refuse_unreadable(sequence: int):
        raise ChatError(f"The signature of the message {sequence} of {ref} cannot be read.")

    def messages():
        return sc.get_conversation_messages(
            client_id=client_id, conversation=number, limit=MAX_STORED_MESSAGES_PER_CLIENT,
            on_unsigned=refuse,
        )

    # All are read once before the first entry, so that a stream does not stop in the middle.
    for _ in _evidence_entries(client_id, number, messages(), refuse_unreadable):
        pass
    entries = _evidence_entries(client_id, number, messages(), refuse_unreadable)
    return {
        "format": EVIDENCE_FORMAT, "node": node,
        "client_ref": chat_signature.client_ref(client_id), "conversation_id": number,
        "topic": row["topic"] or "", "entries": entries if stream else list(entries),
    }


def _evidence_entries(client_id: str, number: int, messages: Iterator[dict],
                      refuse_unreadable: Callable[[int], None]) -> Iterator[dict]:
    """The ``entries`` of :func:`export_conversation`, one for each of ``messages``.

    The oldest messages with a signature that cannot be read are left out: the document
    then does not start at the first message. After an entry, such a message is refused,
    because the document cannot show that it is missing.
    """
    started = False
    for message in messages:
        signed = _to_entry(message, number, client_id)
        if signed is None:
            if started:
                refuse_unreadable(message["sequence"])
            continue
        started = True
        item = {
            "sequence": message["sequence"], "conversation_id": number, "ts": message["ts"],
            "from_operator": bool(message["from_operator"]), "body": message["body"],
            "prev_hash": message["prev_hash"],
            # The Signed ChatEntry that the node gave, in hexadecimal: the evidence. The
            # other keys are for a person to read, and the check holds them to it.
            "signed": signed.SerializeToString().hex(),
        }
        if message["service_metadata"] is not None:
            metadata = registry_pb2.Metadata.FromString(message["service_metadata"])
            item["service"] = {
                "hashes": [[h.type.hex(), h.value.hex()] for h in metadata.hashtag.hash],
            }
        yield item


def verify_document(document: dict) -> dict:
    """Check an exported conversation. It needs nothing from any node.

    Returns ``{"valid", "from_start", "reason", "node", "entries"}``. ``valid`` is true
    if every signature verifies for ``node`` and the chain holds. ``from_start`` is true
    if the first entry is the first message of the conversation; if it is false, the
    older messages were removed and are not part of the evidence. It never raises: a
    document that is not well formed is not valid.
    """
    def result(valid, from_start=False, reason="", node="", entries=0):
        return {"valid": valid, "from_start": from_start, "reason": reason,
                "node": node, "entries": entries}

    try:
        if document.get("format") != EVIDENCE_FORMAT:
            return result(False, reason="This is not a chat evidence document.")
        node, client_ref, number = document["node"], document["client_ref"], document["conversation_id"]
        # No entry is kept: a Signed has the descriptors and can be big.
        items, count, other = document["entries"], 0, False
        if type(items) is not list:  # The check of the chain reads it a second time.
            items = list(items)
        for item in items:
            signed = celaut_pb2.Signed.FromString(bytes.fromhex(item["signed"]))
            entry = chat_signature.content(signed)
            if entry is None:
                raise ValueError("an entry is not a Signed ChatEntry")
            shown = (int(item["sequence"]), int(item["conversation_id"]), int(item["ts"]),
                     bool(item["from_operator"]), str(item["body"]), str(item["prev_hash"]),
                     [[str(t), str(v)] for t, v in item.get("service", {}).get("hashes", [])])
            signed_fields = (entry.sequence, entry.conversation_id, entry.ts,
                             entry.from_operator, entry.body,
                             chat_signature.hex_of(entry.prev_hash),
                             [[h.type.hex(), h.value.hex()] for h in entry.service])
            if shown != signed_fields:
                return result(False, reason=f"The entry {item['sequence']} is not the entry "
                                            f"that the node signed.", node=node)
            count, other = count + 1, other or entry.conversation_id != number
    except (AttributeError, KeyError, TypeError, ValueError) as e:
        return result(False, reason=f"The document is not well formed: {e!r}.")
    if not count:
        return result(False, reason="The document has no entry.", node=node)
    if other:
        return result(False, reason="An entry is of another conversation.", node=node)
    valid, from_start, reason = chat_signature.verify_chain(
        (celaut_pb2.Signed.FromString(bytes.fromhex(item["signed"])) for item in items),
        client_ref, node)
    return result(valid, from_start, reason, node, count)
