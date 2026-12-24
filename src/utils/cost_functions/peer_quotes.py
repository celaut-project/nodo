"""The quote of a peer as the peer gave it, in its own MU (#567).

``estimate_cost_on_peer`` gives the balancer and the launcher the quote of a peer in our
MU. The check of the maintenance charge of a delegated instance needs the figures that
the peer signed, in the MU of the peer: a conversion rounds, and the rate between the two
MU can move. So each quote is kept here as it came, by the peer and by the quote in our
MU that was made from it, and the launcher finds it again when it delegates (``signed``).

The signed quote is also the offer that goes with the start (#657), and a peer keeps its
price for one start only (#821). ``claim`` gives each offer to one launch.

In memory, and bounded by number and by bytes (``src/utils/byte_cache.py``): a quote that is not found gives a delegated row with no quote,
and the charge of that instance is not checked.
"""
import hashlib
import threading
import time
from typing import Dict, Optional, Tuple

from src.utils import terms
from src.utils import byte_cache
from src.utils import on_close
from src.utils.cost_functions import price_bound

MAX_QUOTES = 1024

_quotes = byte_cache.ByteLRU(owner=lambda key, value: key[0])  # One share for each peer.
# The offers that a launch took (``claim``): the peer and the digest of the signed body,
# and the ``valid_until`` of the offer.
_claimed: Dict[Tuple[str, bytes], int] = {}
_lock = threading.Lock()


def _key(peer_id: str, local_cost) -> tuple:
    return peer_id, hashlib.sha256(local_cost.SerializeToString(deterministic=True)).digest()


def remember(peer_id: str, local_cost, peer_cost) -> None:
    """Keep ``peer_cost``, the quote that ``peer_id`` sent, under ``local_cost``, the
    same quote in our MU. Never raises: a quote that is not kept is not checked."""
    try:
        key = _key(peer_id, local_cost)
        kept = byte_cache.pack(peer_cost)
    except Exception:
        return
    with _lock:
        _quotes[key] = kept
        _quotes.move_to_end(key)
        _quotes.trim(MAX_QUOTES, byte_cache.MAX_BYTES)


def signed(peer_id: str, local_cost):
    """The quote that ``peer_id`` sent for ``local_cost``, in its MU, or None."""
    try:
        key = _key(peer_id, local_cost)
    except Exception:
        return None
    with _lock:
        found = _quotes.get(key)
    return byte_cache.unpack(found)


def claim(peer_id: str, offer) -> bool:
    """Take ``offer``, the signed quote of ``peer_id``, for one launch. False when another
    launch took it: this node must not send it again.

    The check and the mark are one step, so of two launches at the same time one gets the
    offer. An offer that promises no price (``valid_until`` 0) is never sent, so any number
    of launches can use it. A mark goes away when the time of its offer is past: an offer is
    not sent after that."""
    from src.utils.cost_functions import signed_offer
    content = signed_offer.content(offer)
    until = 0 if content is None else int(content.valid_until)
    if until <= 0:
        return True
    key = (peer_id, hashlib.sha256(offer.body).digest())
    now = time.time()
    with _lock:
        for past in [k for k, valid_until in _claimed.items() if valid_until < now]:
            del _claimed[past]
        if key in _claimed:
            return False
        _claimed[key] = until
        return True


def maintenance_terms(peer_cost) -> Optional[dict]:
    """The maintenance figures of ``peer_cost`` that a delegated row keeps, as the peer
    sent them: ``init_maintenance_cost`` and ``max_maintenance_cost`` in its MU,
    ``maintenance_seconds_loop``, and its price bound (#636): ``price_bounded``,
    ``price_volatility`` and ``volatility_period_seconds``, read strictly
    (``price_bound.strict``). An unbounded quote keeps no volatility and no period. None
    with no quote, or when a figure cannot be read."""
    from src.utils.cost_functions import signed_offer
    peer_cost = signed_offer.content(peer_cost)
    if peer_cost is None:
        return None
    try:
        bound = price_bound.of_quote(peer_cost, source=" in a quote of a peer")
        return {
            "init_maintenance_cost": int(peer_cost.init_maintenance_cost.n or 0),
            "max_maintenance_cost": int(peer_cost.max_maintenance_cost.n or 0),
            "maintenance_seconds_loop": int(peer_cost.maintenance_seconds_loop),
            "price_bounded": bound is not None,
            "price_volatility": None if bound is None else bound.volatility,
            "volatility_period_seconds": None if bound is None else bound.period_seconds,
            # What the peer said it does at closing time (#344). A quote from a peer that
            # does not set these reads as "refuse" and 0.
            "on_close": terms.closing_of(peer_cost)[0],
            "closes_at": terms.closing_of(peer_cost)[1],
        }
    except (AttributeError, TypeError, ValueError):
        return None
