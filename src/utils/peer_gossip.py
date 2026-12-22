"""The shared relay rule for ListPeers and proactive introductions.

A Peer travels in a ``Signed``: the signature covers the exact bytes of the body, so it
covers *every* URI, with its expiry. A relay that changes a byte makes the signature
invalid, and registration refuses the announcement. Thus a relay sends the ``Signed`` as
the peer signed it, or does not send it (``Signed.body``). Private, loopback and DNS URIs
travel as the peer declared them.
"""
import random
import time

from src.utils import descriptor_blocks, uri_facts
from protos import celaut_pb2
from src.utils.logger import LOGGER
from src.utils.short_key import short_key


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


def bibliography_of_advertisement(blob) -> list:
    """The bibliography of a stored advertisement (see :func:`peer_of_advertisement`), with
    its documents, or an empty list if the bytes are absent or do not parse, or if a block
    of the documents is not in the block directory."""
    if not blob:
        return []
    try:
        return bibliography_of(descriptor_blocks.expand_signed(blob))
    except Exception:
        return []


def bibliography_of(signed) -> list:
    """The bibliography of the body of a ``Signed`` (a list of ``Descriptor``). It is the
    bibliography of the ``Peer`` in that body. Empty when the body does not parse."""
    try:
        return list(celaut_pb2.Signed.Body.FromString(bytes(signed.body)).bibliography)
    except Exception:
        return []


def signer_of(signed) -> str:
    """The lowercase hexadecimal of the signer of a ``Signed``, or an empty text."""
    try:
        return bytes(celaut_pb2.Signed.Body.FromString(signed.body).signer).hex()
    except Exception:
        return ""


def relayable_peer(signed, peer_id: str, now=None) -> bool:
    """Is this intact Signed Peer signed by its subject and still useful?

    The receiver verifies the signature (``manager.open_peer``). This check is only
    that the message names ``peer_id`` as its signer, carries a signature, and has an
    address that did not expire.
    """
    if (not isinstance(signed, celaut_pb2.Signed) or not peer_id
            or not signed.signature or signer_of(signed) != peer_id):
        return False
    try:
        body = celaut_pb2.Signed.Body.FromString(signed.body)
        peer = celaut_pb2.Peer.FromString(body.content)
    except Exception:
        return False
    if not peer.uri:
        return False
    bibliography = list(body.bibliography)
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
            blob = sc.get_peer_advertisement(peer_id)
            if not blob:
                continue
            # The stored form has block pointers. The relay sends the body as the peer
            # signed it, so it expands the pointers first.
            peer = descriptor_blocks.expand_signed(blob)
            if not relayable_peer(peer, peer_id, now):
                continue
        except Exception as exc:
            LOGGER(f"[gossip] could not read advertisement for {short_key(peer_id)}: {exc}")
            continue
        yield peer
        emitted += 1
        if emitted >= limit:
            return
