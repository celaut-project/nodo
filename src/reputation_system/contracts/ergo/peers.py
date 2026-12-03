"""Peers that announce themselves on the Ergo reputation contract (issue #494).

**On-chain discovery waits.** The old contract gave a node a box that
declared it: R9 held its signed ``Peer`` as JSON. The new type ``celaut-node`` has no such
content, and a ``Peer`` in an opinion is not a way to find a node. The replacement is the
type ``celaut-node-locator``: its content is one address (ip, path of layers, port). A
reader connects to the address, asks ``GetPeerInfo``, and accepts the ``Peer`` only if its
signer is the object of the locator. The path of layers needs the new ``Uri`` of
``contract/celaut.proto``, and ``protos/celaut_pb2.py`` does not have it yet
(``contract/PENDING.md``, section 1). Until then :func:`well_reputed_peers` returns no
peers from the chain, and logs that one time. The other sources of peers do not change.

When it returns, the filter of ERG stays the one that this module gives: minting a proof
costs nothing, so a proof must have at least
``ledgers.ergo.reputation.DISCOVERY_MIN_LOCKED_ERG`` locked behind its opinions
(:func:`min_locked_nanoerg`).
"""
from decimal import Decimal, InvalidOperation
from typing import Callable, FrozenSet, Optional

from protos import celaut_pb2
from src.utils.config import ConfigManager
from src.utils.logger import LOGGER as logger

NANOERG_PER_ERG = 10 ** 9
DEFAULT_MIN_LOCKED_ERG = "0.1"
MIN_LOCKED_KEY = "ledgers.ergo.reputation.DISCOVERY_MIN_LOCKED_ERG"

_waiting_logged = False


def min_locked_nanoerg() -> int:
    """The minimum ERG locked in a proof, in nanoERG. A bad value gives the default."""
    raw = ConfigManager().get(MIN_LOCKED_KEY, DEFAULT_MIN_LOCKED_ERG)
    try:
        value = Decimal(str(raw).strip())
        if not value.is_finite() or value < 0:
            raise InvalidOperation
    except (InvalidOperation, ValueError):
        logger(f"{MIN_LOCKED_KEY} is {raw!r}, not a number of ERG; using {DEFAULT_MIN_LOCKED_ERG}.")
        value = Decimal(DEFAULT_MIN_LOCKED_ERG)
    return int(value * NANOERG_PER_ERG)


def well_reputed_peers(
    limit: int,
    deadline: float,
    exclude: FrozenSet[str] = frozenset(),
    accept: Optional[Callable[[celaut_pb2.Peer], bool]] = None,
) -> list:
    """At most ``limit`` signed ``Peer`` claims from the Ergo chain.

    It returns no peers today: on-chain discovery waits for the type
    ``celaut-node-locator`` (see the head of this module). It makes no request, and it
    logs the reason one time for each run of the node. The arguments are those of the
    readers in ``interface._peer_readers``, so the reader stays in place.
    """
    global _waiting_logged
    if not _waiting_logged:
        _waiting_logged = True
        logger("Ledger peer discovery on Ergo waits for the opinion type celaut-node-locator "
               "(contract/PENDING.md): no peer is read from the chain.")
    return []
