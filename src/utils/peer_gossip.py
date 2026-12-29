"""The shared relay rule for ListPeers and proactive introductions.

A Peer travels in a ``Signed``: the signature covers the exact bytes of the body, so it
covers *every* URI, with its expiry. A relay that changes a byte makes the signature
invalid, and registration refuses the announcement. Thus a relay sends the ``Signed`` as
the peer signed it, or does not send it (``Signed.body``). Private, loopback and DNS URIs
travel as the peer declared them.
"""
import random
import time

from src.utils import descriptor_store, uri_facts
from protos import celaut_pb2
from src.utils.logger import LOGGER
from src.utils.short_key import short_key
from src.utils.received_signed import ReceivedSigned


def gossip_limit(config, key: str, default: int) -> int:
    """Zero disables work; malformed numeric settings retain the shipped default."""
    try:
        return max(0, int(config.get(f"communication.{key}", default)))
    except (TypeError, ValueError, OverflowError):
        return default


def peer_of_advertisement(blob):
    """The Peer of a stored advertisement (a serialized ``Signed`` that this node
    verified when it stored it), or None if the bytes are absent or do not parse."""
    if not blob:
        return None
    try:
        body = celaut_pb2.Signed.Body.FromString(celaut_pb2.Signed.FromString(blob).body)
        return celaut_pb2.Peer.FromString(body.content)
    except Exception:
        return None


def announcement_of(blob):
    """``(Peer, bibliography)`` of a stored advertisement, or ``(None, [])`` if the bytes are
    absent or do not parse, or if a descriptor is not on this node.

    ``blob`` is the stored form (a reader of the table) or the message. A big text of the
    bibliography is not read into memory (``descriptor_store.lazy_bibliography``).
    """
    if not blob:
        return None, []
    try:
        body = celaut_pb2.Signed.Body.FromString(celaut_pb2.Signed.FromString(blob).body)
        peer = celaut_pb2.Peer.FromString(body.content)
        return peer, descriptor_store.lazy_bibliography(body.bibliography)
    except Exception as e:
        LOGGER(f"A stored advertisement cannot be read: {e}")
        return None, []


def body_of(signed):
    """``(Body, bibliography)`` of a ``Signed`` or of a ``ReceivedSigned``, or None. Read
    the descriptors of the bibliography from the second value, never from the body."""
    try:
        if isinstance(signed, ReceivedSigned):
            parsed = signed.parsed()
            return None if parsed is None else (parsed.body, parsed.bibliography)
        body = celaut_pb2.Signed.Body.FromString(bytes(signed.body))
        return body, list(body.bibliography)
    except Exception:
        return None


def content_of(signed):
    """The ``Peer`` of a ``Signed`` or of a ``ReceivedSigned``, with no check of the
    signature. None if it does not parse."""
    found = body_of(signed)
    try:
        return None if found is None else celaut_pb2.Peer.FromString(found[0].content)
    except Exception:
        return None


def bibliography_of(signed) -> list:
    """The bibliography of the body of a ``Signed`` (a list of descriptors). It is the
    bibliography of the ``Peer`` in that body. Empty when the body does not parse."""
    found = body_of(signed)
    return [] if found is None else found[1]


def signer_of(signed) -> str:
    """The lowercase hexadecimal of the signer of a ``Signed``, or an empty text."""
    found = body_of(signed)
    return "" if found is None else bytes(found[0].signer).hex()


def relayable_peer(signed, peer_id: str, now=None) -> bool:
    """Is this intact Signed Peer signed by its subject and still useful?

    The receiver verifies the signature (``manager.open_peer``). This check is only
    that the message names ``peer_id`` as its signer, carries a signature, and has an
    address that did not expire.
    """
    if (not isinstance(signed, (celaut_pb2.Signed, ReceivedSigned)) or not peer_id
            or not signed.signature or signer_of(signed) != peer_id):
        return False
    peer = content_of(signed)
    if peer is None or not peer.uri:
        return False
    bibliography = bibliography_of(signed)
    now = time.time() if now is None else now
    return any(not uri_facts.expiry_of(uri, bibliography)
               or uri_facts.expiry_of(uri, bibliography) > now
               for uri in peer.uri)


def iter_gossip_peers(sc, limit: int, exclude_peer_id=None):
    """Read stored signed claims, never reconstructed/merged URI-table rows.

    Bad rows cost one candidate, not the entire response. A mismatched row identity
    is skipped, not downgraded to an unsigned claim. Receivers still verify the
    signature and timestamp through add_peer_instance, just like IntroducePeer.

    Walked in a fresh random order each call: a fixed order would relay the same
    first ``limit`` peers every time, and nobody past the cap would ever propagate.
    """
    if limit <= 0:
        return
    emitted = 0
    now = time.time()
    ids = list(sc.get_peers_id())
    for peer_id in random.sample(ids, len(ids)):
        if peer_id == exclude_peer_id:
            continue
        try:
            # A ReceivedSigned when it can be: its big texts stay in a file.
            peer = sc.get_peer_advertisement(peer_id)
            if peer is None:
                continue
            if not relayable_peer(peer, peer_id, now):
                continue
        except Exception as exc:
            LOGGER(f"[gossip] could not read advertisement for {short_key(peer_id)}: {exc}")
            continue
        yield peer
        emitted += 1
        if emitted >= limit:
            return
