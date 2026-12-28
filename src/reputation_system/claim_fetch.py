"""Get from the peers the ``Signed`` of claim boxes that this node does not hold (#849).

A claim box holds only the digest of the ``Signed`` with the claim (``claim_box``). The
node asks its peers for it (``GetObject``). It does not trust the answer: the bytes must
have the digest of the box, the signature must verify, and the ``Signed`` must hold a claim
of the type of the box.

A ``Signed`` from a peer must have exactly one opinion, as the one that
``claim_publication.publish`` signs.

The cost of a call of :func:`fetch` has limits: the number of digests, the number of peers
for each digest, the time, the size of an answer, and a memory of the digests that the
node did not get. The time limit includes the client that the node makes on a peer. What
the node keeps has a limit in rows and in bytes: a claim of more credibility replaces one
of less.
"""
import hashlib
import random
import time
from collections import OrderedDict
from typing import Dict, List, Optional, Tuple

import grpc

from protos import celaut_pb2
from src.database.sql_connection import SQLConnection
from src.reputation_system import offchain_proof
from src.reputation_system.contracts.ergo import claim_box
from src.utils.hashing import BLAKE2B_ID
from src.utils.logger import LOGGER

#: The most digests that one call asks for.
MAX_DIGESTS_PER_REFRESH = 16
#: The most peers that one call asks for one digest.
PEERS_PER_DIGEST = 3
#: The time of one call: no request and no proof of work goes on after it.
DEADLINE_SECONDS = 60.0
RPC_TIMEOUT_SECONDS = 10
#: How long the node does not ask again for a digest that it did not get.
MISS_SECONDS = 6 * 3600.0
#: The most digests in the memory of misses.
MAX_MISSES = 10_000
#: The most ``Signed`` of claims of other nodes that the node keeps.
MAX_FETCHED_CLAIMS = 1024
#: The most bytes of them together, as they came. Eight of the largest ones fit
#: (``reputation.MAX_OFFCHAIN_PROOF_BYTES``).
MAX_FETCHED_BYTES = 128 * 1024 * 1024

# (digest, type name) -> the time until which the node does not ask again.
_misses: "OrderedDict[Tuple[bytes, str], float]" = OrderedDict()


class _BadPeer(Exception):
    """The peer did not answer, or its answer is not the object. Do not ask it again."""


def forget_misses() -> None:
    _misses.clear()


def _missed(key: Tuple[bytes, str]) -> bool:
    until = _misses.get(key)
    return until is not None and time.monotonic() < until


def _miss(key: Tuple[bytes, str]) -> None:
    _misses[key] = time.monotonic() + MISS_SECONDS
    _misses.move_to_end(key)
    while len(_misses) > MAX_MISSES:
        _misses.popitem(last=False)


def _ask(peer_id: str, digest: bytes, deadline: float) -> Optional[bytes]:
    """The bytes that ``peer_id`` gives for ``digest``, or None if it does not hold them.

    Raises _BadPeer if the peer does not answer before ``deadline``
    (``time.monotonic()``), or if the bytes do not have the digest."""
    from src.identity.grpc_transport import peer_channel
    from src.manager.manager import get_client_id_on_other_peer
    from src.utils.bee_client import BeeClient

    try:
        # The peer selects the time of its answers and its proof of work.
        client_id = get_client_id_on_other_peer(
            peer_id=peer_id, timeout=RPC_TIMEOUT_SECONDS, deadline=deadline)
        if not client_id:
            raise _BadPeer("no client on this peer")
        channel = peer_channel(peer_id=peer_id)
        try:
            data = BeeClient.get_object(
                channel, celaut_pb2.Hash(type=BLAKE2B_ID, value=digest), client_id=client_id,
                timeout=max(0.0, min(RPC_TIMEOUT_SECONDS, deadline - time.monotonic())),
                max_bytes=offchain_proof.max_proof_bytes())
        finally:
            channel.close()
    except grpc.RpcError as e:
        if e.code() == grpc.StatusCode.NOT_FOUND:
            return None
        raise _BadPeer(f"{e.code()}: {e.details()}")
    except _BadPeer:
        raise
    except Exception as e:  # Includes an answer over the size limit.
        raise _BadPeer(str(e))
    if data is None:
        return None
    if hashlib.blake2b(data, digest_size=len(digest)).digest() != digest:
        raise _BadPeer("the answer does not have the digest")
    return data


def _keep(data: bytes, digest: bytes, type_name: str, credibility: float,
          sql: SQLConnection) -> bool:
    """Keep ``data`` if it is a Signed with one opinion, a claim of ``type_name``, that
    verifies, and if it fits in the limits. ``data`` has the digest ``digest``."""
    try:
        kept = offchain_proof.read(data, verify=False)
        if (kept is None or len(kept.opinions) != 1
                or claim_box.signed_digest(kept.signed) != digest
                or not offchain_proof.verify(kept.signed)
                or claim_box.claim_of(kept, type_name) is None):
            return False
        if not sql.store_fetched_claim(digest.hex(), data, credibility,
                                       max_rows=MAX_FETCHED_CLAIMS,
                                       max_bytes=MAX_FETCHED_BYTES):
            return False
    except Exception as e:
        LOGGER(f"[REPUTATION] cannot keep the Signed of the claim {digest.hex()[:12]}: {e}")
        return False
    try:
        claims = offchain_proof.local_claim_opinions(kept)
        if claims:
            offchain_proof.note_claims(kept, claims)
    except Exception as e:
        LOGGER(f"[REPUTATION] cannot verify the derivations of a fetched claim: {e}")
    return True


def fetch(wanted: List[Tuple[bytes, str]],
          credibility: Optional[Dict[bytes, float]] = None) -> int:
    """Ask the peers for the ``Signed`` of each ``(digest, type name)`` of ``wanted``, the
    most important first. ``credibility`` is the one of each digest, for the limits of what
    the node keeps. Give how many the node got and kept."""
    credibility = credibility or {}
    wanted = [key for key in wanted if not _missed(key)][:MAX_DIGESTS_PER_REFRESH]
    if not wanted:
        return 0
    sql = SQLConnection()
    peers = list(sql.get_peers_id())
    deadline = time.monotonic() + DEADLINE_SECONDS
    got = 0
    for key in wanted:
        digest, type_name = key
        asked = False
        for peer_id in random.sample(peers, min(PEERS_PER_DIGEST, len(peers))):
            if time.monotonic() >= deadline:
                return got  # A digest that the node did not ask all for is not a miss.
            asked = True
            try:
                data = _ask(peer_id, digest, deadline)
            except _BadPeer as e:
                LOGGER(f"[REPUTATION] no object from {peer_id[:12]}: {e}")
                if time.monotonic() >= deadline:
                    return got
                peers.remove(peer_id)
                continue
            if data is None:
                continue
            if _keep(data, digest, type_name, credibility.get(digest, 0.0), sql):
                got += 1
            else:
                _miss(key)  # The digest is right: each peer has the same bytes.
            break
        else:
            if asked:
                _miss(key)
    return got
