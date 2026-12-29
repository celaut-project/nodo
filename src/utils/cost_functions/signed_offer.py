"""The price offer that a node signs and keeps until ``valid_until`` (#657).

``EstimatedCost`` is the offer of a node for a start. In a ``Signed``, with
``valid_until``, it is also a commitment: the node keeps the price of the offer for a start
that arrives before that time and carries the offer (``Configuration.offer``). The quote in
the ``start`` movement of the instance then has the terms of the offer, and a caller, or
a third party with the offer and the signed statement, checks it with no tolerance.

The price of a node is its load: the offer carries it (the promise ``launch-load``, in parts per
million), and the node prices the instance at that load when it keeps the offer
(``offer_honor``). The offer names its service (``service_id``), and its ``nonce`` makes it
different from each other offer, so that it starts one instance only. A load is quantised to
the million (``quantize``) before the figures of
the offer are computed from it, so the offer and the start read the same price.

No database here: a reader of signed evidence checks an offer of any node with the
offer alone. The offer travels in a ``Signed`` (``src/identity/signed.py``): the node signs
the exact bytes of its body. The load is the promise ``launch-load`` and the bound the
promise ``price-bound`` (``src/utils/terms.py``).
"""
import os
import time
from typing import Dict, Mapping, Optional

from protos import celaut_pb2

#: Parts per million: the resolution of the load in an offer.
SCARCITY_SCALE = 1_000_000

#: The length of ``EstimatedCost.nonce``.
NONCE_BYTES = 16


def service_hash(service_id: Optional[str]) -> Optional[celaut_pb2.Hash]:
    """The ``Hash`` of ``service_id``, the id in hex that the registry of this node gives to
    the service. None when it is empty or not hex."""
    from src.utils.hashing import get_configured_hash_id
    try:
        value = bytes.fromhex(service_id or "")
    except ValueError:
        return None
    return celaut_pb2.Hash(type=get_configured_hash_id(), value=value) if value else None


def quantize(scarcity: Mapping[str, float]) -> Dict[str, int]:
    """The load as whole parts per million, each from 0 to ``SCARCITY_SCALE``."""
    return {
        str(key): max(0, min(SCARCITY_SCALE, int(round(float(value) * SCARCITY_SCALE))))
        for key, value in scarcity.items()
    }


def to_scarcity(ppm: Mapping[str, int]) -> Dict[str, float]:
    """The load of ``quantize``, as the fractions that the pricing functions read."""
    return {key: int(value) / SCARCITY_SCALE for key, value in ppm.items()}


def scarcity_of(offer: celaut_pb2.EstimatedCost) -> Dict[str, int]:
    """The load in ``offer`` in parts per million: its promise ``launch-load``."""
    from src.utils import terms
    return terms.read_launch_load(offer.promises)


def without_load(offer: celaut_pb2.EstimatedCost) -> celaut_pb2.EstimatedCost:
    """A copy of ``offer`` with no promise ``launch-load``: an offer that does not keep its
    price makes no promise of its load."""
    from src.utils import terms
    copy = celaut_pb2.EstimatedCost()
    copy.CopyFrom(offer)
    kept = [celaut_pb2.Policy.FromString(p.SerializeToString())
            for p in copy.promises if not terms.is_term(p, terms.LAUNCH_LOAD)]
    del copy.promises[:]
    copy.promises.extend(kept)
    return copy


def seal(offer: celaut_pb2.EstimatedCost, valid_until: int,
         service_id: Optional[str]):
    """``offer`` for the service ``service_id`` (hex), valid until ``valid_until``, signed by
    this node: a ``descriptor_blocks.SignedBlocks``, which only goes on the wire. Each call
    gives another ``nonce``.

    With ``valid_until`` 0 or not a time, or with no load in the offer, the node keeps no
    price: the signed offer has ``valid_until`` 0 and no load. None when the node has no
    identity key.
    """
    from src.identity import signed
    content = celaut_pb2.EstimatedCost()
    content.CopyFrom(offer)
    if int(valid_until) > 0 and scarcity_of(content):
        content.valid_until = int(valid_until)
    else:
        content = without_load(content)
        content.valid_until = 0
    content.nonce = os.urandom(NONCE_BYTES)
    named = service_hash(service_id)
    if named is None:
        content.ClearField("service_id")
    else:
        content.service_id.CopyFrom(named)
    return signed.wrap_blocks(content)


def content(offer) -> Optional[celaut_pb2.EstimatedCost]:
    """The ``EstimatedCost`` of a ``Signed`` offer, with no check; an ``EstimatedCost`` as
    it is. None for anything else."""
    if isinstance(offer, celaut_pb2.EstimatedCost):
        return offer
    if isinstance(offer, celaut_pb2.Signed):
        from src.identity import signed
        found = signed.content(offer, celaut_pb2.EstimatedCost)
        return None if found is None else _local(found, _bibliography(offer))
    return None


def verify(offer: Optional[celaut_pb2.Signed], peer_id: str) -> Optional[celaut_pb2.EstimatedCost]:
    """The ``EstimatedCost`` of ``offer`` when ``peer_id`` signed it, else None."""
    from src.identity import signed
    from src.identity.node_identity import normalize_public_key_hex
    if offer is None or not isinstance(offer, celaut_pb2.Signed):
        return None
    opened = signed.open_signed(offer, celaut_pb2.EstimatedCost)
    if opened is None or opened.signer_hex != normalize_public_key_hex(peer_id or ""):
        return None
    return _local(opened.content, list(opened.body.bibliography))


def _bibliography(offer: celaut_pb2.Signed) -> list:
    """The bibliography of the body of ``offer``, with no check. Empty if it does not
    parse."""
    try:
        return list(celaut_pb2.Signed.Body.FromString(bytes(offer.body)).bibliography)
    except Exception:
        return []


def _local(content: celaut_pb2.EstimatedCost, bibliography: list) -> celaut_pb2.EstimatedCost:
    """``content`` with its terms in catalog form: the references of a term index
    ``bibliography``, the one of the body of the offer, and a reader of this node reads
    catalog form."""
    from src.utils import terms
    return terms.localize(content, bibliography)


def committed_until(offer: Optional[celaut_pb2.Signed], peer_id: str) -> int:
    """The time until which ``peer_id`` keeps the price of ``offer``, or 0.

    0 when the offer promises nothing, and also when it names a time with no valid
    signature of ``peer_id``: the caller reads that as no promise."""
    opened = verify(offer, peer_id)
    if opened is None or int(opened.valid_until) <= 0:
        return 0
    return int(opened.valid_until)


def is_current(offer: celaut_pb2.EstimatedCost, now: Optional[float] = None) -> bool:
    """Whether the time of ``offer`` is not past."""
    return int(offer.valid_until) > 0 and (time.time() if now is None else now) <= offer.valid_until
