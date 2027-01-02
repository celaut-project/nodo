"""A node keeps the price of its own offer for a start (#657).

The offer of a node (``generate_estimated_cost``) is signed with a time (``valid_until``)
when it leaves the node (``sign``). A caller that starts the service before that time
sends the offer back in ``Configuration.offer``. The node then prices the instance at the
load of the offer, and not at its load of now (``honored``): the rows of the instance, the
ticks that charge it and the quote in its ``start`` movement hold the price that the node
offered. The caller checks that quote with no tolerance (``delegate_execution.stricter_quote``).

The offer proves itself: the node checks its own signature, the time, that the offer names
the service of the start (``EstimatedCost.service_id``), and that the figures of the offer
are the ones that it computes for these resources at the load of the offer.

An offer starts one instance only (#821). The node keeps the ``nonce`` of each offer that a
start took in the table ``used_offers``, until its ``valid_until``. ``HeldOffer`` takes the
offer when the launch reads it, before the check of the amount, so of two starts at the same
time only one has the price of the offer. It gives the offer back when the launch ends and
no instance has that price. An offer that is not valid writes no row.

In all other cases the start is priced at the price of now.
"""
import time
from typing import Dict, Optional, Tuple

from protos import celaut_pb2
from src.database.sql_connection import SQLConnection
from src.identity.node_identity import get_node_public_key_hex
from src.utils import logger as log
from src.utils.config import ConfigManager
from src.utils.cost_functions import execution_cost, price_bound, signed_offer
from src.utils.cost_functions.execution_cost import RESOURCES

#: ``network.OFFER_VALIDITY_SECONDS`` when the operator sets none.
DEFAULT_VALIDITY_SECONDS = 60

#: ``(scarcity, bound)``: the load and the price bound that a whole launch is priced at.
StartPrice = Tuple[Dict[str, float], Optional[price_bound.PriceBound]]


def _figures(offer: celaut_pb2.EstimatedCost) -> Tuple[int, int, int]:
    """What an offer holds to the price: one period at the start resources, at the most,
    and the length of the period."""
    return (int(offer.init_maintenance_cost.n or 0), int(offer.max_maintenance_cost.n or 0),
            int(offer.maintenance_seconds_loop))


def validity_seconds() -> int:
    """``network.OFFER_VALIDITY_SECONDS``: how long a node keeps the price of an offer. 0
    (or anything unreadable or negative) makes no promise: the offer has no signature."""
    try:
        value = int(ConfigManager().get("network.OFFER_VALIDITY_SECONDS", DEFAULT_VALIDITY_SECONDS))
    except (TypeError, ValueError):
        return 0
    return max(value, 0)


def sign(offer: celaut_pb2.EstimatedCost, service_id: Optional[str],
         now: Optional[float] = None):
    """``offer`` for the service ``service_id``, signed by this node, which keeps its price
    for ``validity_seconds``. With no
    validity the signed offer promises nothing. None with no identity key."""
    seconds = validity_seconds()
    until = int((time.time() if now is None else now) + seconds) if seconds > 0 else 0
    return signed_offer.seal(offer, until, service_id)


def price_of_now() -> StartPrice:
    """The price of a start with no offer. The load is quantised, as in an offer."""
    return (signed_offer.to_scarcity(signed_offer.quantize(execution_cost.system_scarcity())),
            price_bound.current_bound())


def honored(offer: Optional[celaut_pb2.Signed], *, service_id: Optional[str], metadata, config,
            resources, arch: Optional[str], service, now: Optional[float] = None
            ) -> Optional[StartPrice]:
    """``(scarcity, bound)`` that a start prices at, from ``offer``, or None.

    None when there is no offer, and when the offer is not valid for this start: it is not
    signed by this node, its time is past, it names another service, or its figures are not
    those of these resources at its load. It does not say if another start used the offer
    (``HeldOffer.take``). The start is then priced at the price of now. The
    reason of a refusal is logged.
    """
    if offer is None:
        return None
    try:
        own_key = get_node_public_key_hex()
        offer = signed_offer.verify(offer, own_key) if own_key else None
        if offer is None:
            log.LOGGER("Offer of the start ignored: this node did not sign it.")
            return None
        if int(offer.valid_until) <= 0:
            return None
        if not signed_offer.is_current(offer, now):
            log.LOGGER("Offer of the start ignored: its time is past.")
            return None
        if not offer.HasField("service_id") \
                or offer.service_id != signed_offer.service_hash(service_id):
            log.LOGGER("Offer of the start ignored: it is for another service.")
            return None
        if len(offer.nonce) != signed_offer.NONCE_BYTES:
            log.LOGGER("Offer of the start ignored: its nonce is not valid.")
            return None
        load = signed_offer.scarcity_of(offer)
        if any(key not in load for key in RESOURCES):
            log.LOGGER("Offer of the start ignored: it has no load for each resource.")
            return None
        scarcity = signed_offer.to_scarcity(load)
        bound = price_bound.of_quote(offer, source=" in the offer of the start")
        # Imported here: it pulls in the virtualizer stack.
        from src.utils.cost_functions.generate_estimated_cost import generate_estimated_cost
        replay = generate_estimated_cost(
            metadata=metadata, config=config, resources=resources, arch=arch, service=service,
            check_availability=False, scarcity=scarcity, bound=bound,
        )
        if replay is None or _figures(replay) != _figures(offer):
            log.LOGGER("Offer of the start ignored: it is not the price of this service "
                       "and these resources.")
            return None
        return scarcity, bound
    except Exception as e:
        log.LOGGER(f"Offer of the start ignored: {e}")
        return None


class HeldOffer:
    """The offer that one launch holds, for a ``with`` around the whole launch.

    ``take`` marks the offer as used in the database. The end of the ``with`` gives it back,
    unless an instance has its price (``used``): each exit of the launch before that point,
    with an error or with an instance on a peer, leaves the offer free for another start.
    """

    def __init__(self):
        self._nonce: Optional[bytes] = None
        #: The ``conditions`` of the offer that ``take`` accepted, or None with none. The
        #: start and its instance have them, not the conditions of now.
        self.conditions: Optional[list] = None
        #: The ``promises`` of the same offer, or None with none.
        self.promises: Optional[list] = None

    def __enter__(self) -> "HeldOffer":
        return self

    def take(self, offer: Optional[celaut_pb2.Signed], **start) -> Optional[StartPrice]:
        """The price of ``offer`` for this launch, or None when the offer is not valid
        (``honored``, which gets ``start``) or another start has it."""
        price = honored(offer, **start)
        if price is None:
            return None
        content = signed_offer.content(offer)
        nonce = bytes(content.nonce)
        try:
            taken = SQLConnection().take_offer(nonce, int(content.valid_until))
        except Exception as e:
            log.LOGGER(f"Offer of the start ignored: cannot mark it as used: {e}")
            return None
        if not taken:
            log.LOGGER("Offer of the start ignored: another start used it.")
            return None
        self._nonce = nonce
        self.conditions = list(content.conditions)
        self.promises = list(content.promises)
        return price

    def used(self) -> None:
        """An instance exists with the price of the offer: the offer does not go back."""
        self._nonce = None

    def __exit__(self, *_) -> None:
        if self._nonce is None:
            return
        try:
            SQLConnection().give_back_offer(self._nonce)
        except Exception as e:
            # The start has its own result. The offer stays used until its time.
            log.LOGGER(f"Cannot give back the offer of the start: {e}")
        self._nonce = None
