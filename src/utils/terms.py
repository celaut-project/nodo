"""The terms of an offer, by the formals of ``contract/descriptors/terms/``.

An ``EstimatedCost`` holds its terms as two lists of ``Policy``: ``conditions`` bind the
caller, and ``promises`` bind the node (``terms/REASON.md``). This module writes and
reads the terms that nodo uses:

* ``promises/price-bound``: the price of each resource grows by at most a factor
  ``(num + den) / den`` in each period (``price_bound.PriceBound``: ``v = num / den``).
* ``promises/launch-load``: the load of the node when it made the offer, in millionths,
  by the id of each resource.
* ``conditions/schedule``: the spans in which the node takes new work, in minutes after
  00:00 UTC.
* ``conditions/on-close``: what the node does with the instance when it closes
  (``on_close``).
* ``conditions/hibernated-reclaim`` and ``conditions/closed-growth``: the node can stop a
  hibernated instance for the room that it holds, and refuse growth while it is closed.
  Their value is empty.
* ``conditions/scarcity-curve`` and ``promises/stop-notice``: this node does not write them.
  It reads them in the quote of a peer (:func:`stricter_than`).

A term is found by its formal, equal by structure, never by its tags. The value of the
key=value terms is the canonical form of ``node_identity.component_formal``.
"""
from __future__ import annotations

import functools
import itertools
from fractions import Fraction
from typing import Dict, Iterable, List, Optional, Tuple

from protos import celaut_pb2 as celaut
from src.identity.node_identity import (
    ComponentFormalError, component_formal, parse_component_formal,
)
from src.utils import descriptor_file, integer_text

PRICE_BOUND = "terms/promises/price-bound.descriptor"
LAUNCH_LOAD = "terms/promises/launch-load.descriptor"
SCHEDULE = "terms/conditions/schedule.descriptor"
ON_CLOSE = "terms/conditions/on-close.descriptor"
HIBERNATED_RECLAIM = "terms/conditions/hibernated-reclaim.descriptor"
CLOSED_GROWTH = "terms/conditions/closed-growth.descriptor"
SCARCITY_CURVE = "terms/conditions/scarcity-curve.descriptor"
STOP_NOTICE = "terms/promises/stop-notice.descriptor"

# The largest denominator of the volatility of a price bound: a millionth.
VOLATILITY_DENOMINATOR = 1_000_000

# The names of the load in the code, and the files of the resources in the contract.
_LOAD_RESOURCES = {
    "cpu": "quantities/resources/cpu.descriptor",
    "mem": "quantities/resources/memory.descriptor",
    "disk": "quantities/resources/disk.descriptor",
}


@functools.lru_cache(maxsize=None)
def _descriptor_bytes(rel: str) -> bytes:
    return descriptor_file.load_message(rel).SerializeToString()


def descriptor(rel: str) -> celaut.Descriptor:
    """The descriptor of the term in ``rel``, as a new message."""
    return celaut.Descriptor.FromString(_descriptor_bytes(rel))


@functools.lru_cache(maxsize=None)
def _known_terms() -> Dict[str, celaut.Descriptor]:
    out = {}
    for rel in (PRICE_BOUND, LAUNCH_LOAD, SCHEDULE, ON_CLOSE,
                HIBERNATED_RECLAIM, CLOSED_GROWTH, SCARCITY_CURVE, STOP_NOTICE):
        d = descriptor(rel)
        out[descriptor_file.local_hash(d)] = d
    return out


def localize(estimated_cost: celaut.EstimatedCost, bibliography) -> celaut.EstimatedCost:
    """A copy of ``estimated_cost`` whose conditions and promises are in catalog form
    (``descriptor_file.localize``): the readers of this module then work with the default
    ``bibliography=None``. ``bibliography`` is the one of the ``Signed`` that held it. The
    copy is for the use of this node. Do not send it."""
    out = celaut.EstimatedCost()
    out.CopyFrom(estimated_cost)
    for policy in list(out.conditions) + list(out.promises):
        descriptor_file.localize(policy.descriptor, bibliography, _known_terms())
    return out


def make(rel: str, value: bytes) -> celaut.Policy:
    return celaut.Policy(descriptor=descriptor(rel), value=bytes(value))


def is_term(policy: celaut.Policy, rel: str, bibliography=None) -> bool:
    """True if the formal of ``policy`` is equal, by structure, to the one of ``rel``."""
    try:
        return descriptor_file.equal(policy.descriptor, bibliography, descriptor(rel), None)
    except ValueError:
        return False


def find(policies: Iterable[celaut.Policy], rel: str, bibliography=None) -> Optional[celaut.Policy]:
    """The last entry of ``policies`` with the formal of ``rel``, or None.

    ``bibliography`` is the one of the artifact that holds the policies. ``None`` means
    catalog form (policies that this node built)."""
    found = None
    for policy in policies:
        if is_term(policy, rel, bibliography):
            found = policy
    return found


def set_term(policies, policy: celaut.Policy) -> None:
    """Put ``policy`` in the repeated field ``policies``, in place of an entry with the
    same formal."""
    key = descriptor_file.local_hash(policy.descriptor)
    kept = [p for p in policies if descriptor_file.local_hash(p.descriptor) != key]
    copies = [celaut.Policy.FromString(p.SerializeToString()) for p in kept + [policy]]
    del policies[:]
    policies.extend(copies)


def _pairs(value: bytes) -> Optional[Dict[str, str]]:
    try:
        return parse_component_formal(bytes(value))
    except (ComponentFormalError, ValueError):
        return None


def _integer(text: str) -> Optional[int]:
    """The integer of ``text``, or None: ``integer_text.integer_of`` (rule 5.2 of
    ``contract/descriptors/REASON.md``, ASCII digits only). ``int()`` accepts a sign, a
    space, ``_`` and a digit of another script (``"١٢"``), and ``isdigit()`` accepts a
    superscript (``"²"``) that ``int()`` refuses: a term reads neither of them."""
    return integer_text.integer_of(text)


# --- price-bound ----------------------------------------------------------------

def volatility_fraction(volatility) -> Fraction:
    """``v`` as the ``num / den`` that the promise ``price-bound`` writes for it: ``den`` at
    most :data:`VOLATILITY_DENOMINATOR`. A ``Fraction`` (a promise that was read) is kept."""
    if isinstance(volatility, Fraction):
        return max(volatility, Fraction(0))
    return Fraction(max(0.0, float(volatility))).limit_denominator(VOLATILITY_DENOMINATOR)


def price_bound(volatility: float, period_seconds: int) -> celaut.Policy:
    """The promise ``price-bound`` for a growth ``volatility`` (``v``) in each period of
    ``period_seconds`` (``T``). ``v`` is written as ``num / den`` with ``den`` at most
    :data:`VOLATILITY_DENOMINATOR`."""
    fraction = volatility_fraction(volatility)
    return make(PRICE_BOUND, component_formal({
        "den": str(fraction.denominator),
        "num": str(fraction.numerator),
        "period": str(max(0, int(period_seconds))),
    }))


def read_price_bound(promises: Iterable[celaut.Policy], bibliography=None) -> Optional[Tuple[Fraction, int]]:
    """``(volatility, period_seconds)`` of the promise ``price-bound``, or None with no
    promise. The volatility is the exact ``Fraction(num, den)``: the rule of the promise
    uses only integers (#744). A value that is not valid, or a ``num / den`` over the
    largest float, is a bound of 0 (a fixed price) in one period: the caller holds the
    node to the strictest reading."""
    policy = find(promises, PRICE_BOUND, bibliography)
    if policy is None:
        return None
    pairs = _pairs(policy.value) or {}
    num, den, period = (_integer(pairs.get(key, "")) for key in ("num", "den", "period"))
    if num is None or den is None or period is None or den < 1:
        return 0.0, 0
    try:
        num / den
    except OverflowError:
        # A quotient over the largest float (num of 309 or more digits) is not valid.
        return 0.0, 0
    return Fraction(num, den), period


# --- launch-load ----------------------------------------------------------------

@functools.lru_cache(maxsize=None)
def _resource_ids() -> Dict[str, str]:
    """The id of each resource of the load, by its name in the code."""
    return {
        name: descriptor_file.file_id(rel) for name, rel in _LOAD_RESOURCES.items()
    }


def launch_load(load_ppm: Dict[str, int]) -> celaut.Policy:
    """The promise ``launch-load``: the load of each resource, in millionths, by the id of
    the resource. A name that is not a resource of the formal is left out."""
    ids = _resource_ids()
    return make(LAUNCH_LOAD, component_formal({
        ids[name]: str(int(value)) for name, value in load_ppm.items() if name in ids
    }))


def read_launch_load(promises: Iterable[celaut.Policy], bibliography=None) -> Dict[str, int]:
    """The load of the promise ``launch-load`` by the name of each resource; empty with no
    promise or with a value that is not valid."""
    policy = find(promises, LAUNCH_LOAD, bibliography)
    if policy is None:
        return {}
    pairs = _pairs(policy.value) or {}
    names = {rid: name for name, rid in _resource_ids().items()}
    out = {}
    for rid, value in pairs.items():
        load = _integer(value)
        if rid in names and load is not None and load <= 1_000_000:
            out[names[rid]] = load
    return out


# --- schedule and on-close ------------------------------------------------------

def schedule(spans: Iterable[Tuple[int, int]]) -> Optional[celaut.Policy]:
    """The condition ``schedule`` for ``spans`` (minutes after 00:00 UTC), or None with no
    span: the formal does not allow an empty value."""
    text = ",".join(f"{int(a)}-{int(b)}" for a, b in sorted(spans))
    return make(SCHEDULE, text.encode("utf-8")) if text else None


def read_schedule(conditions: Iterable[celaut.Policy], bibliography=None) -> List[Tuple[int, int]]:
    """The spans of the condition ``schedule``; empty with no condition or a value that is
    not valid."""
    policy = find(conditions, SCHEDULE, bibliography)
    return [] if policy is None else parse_spans(policy.value)


def parse_spans(value) -> List[Tuple[int, int]]:
    """The spans of a value of the condition ``schedule``, as bytes or as the text that
    an instance row keeps (:func:`kept_terms`). Empty with no value or a value that is
    not valid."""
    if not value:
        return []
    spans = []
    try:
        text = value if isinstance(value, str) else bytes(value).decode("utf-8")
        for part in text.split(","):
            a, b = (_integer(number) for number in part.split("-"))
            if a is None or b is None or not (a <= 1439 and b <= 1439):
                return []
            spans.append((a, b))
    except (UnicodeDecodeError, ValueError):
        return []
    return spans


def kept_terms(conditions: Iterable[celaut.Policy], bibliography=None) -> Dict[str, object]:
    """What the row of a local instance keeps of the ``conditions`` of its offer, for
    all the life of the instance: the arguments of ``add_local_instance``."""
    from src.utils import on_close as on_close_values
    conditions = list(conditions)
    spans = read_schedule(conditions, bibliography)
    return {
        "launch_on_close": read_on_close(conditions, bibliography) or on_close_values.default(),
        "launch_schedule": ",".join(f"{a}-{b}" for a, b in spans) or None,
        "launch_hibernated_reclaim":
            find(conditions, HIBERNATED_RECLAIM, bibliography) is not None,
    }


def closed_reason(spans: Iterable[Tuple[int, int]]) -> str:
    """Why a request is refused for the schedule ``spans`` of an offer."""
    text = " or ".join(
        f"{a // 60:02d}:{a % 60:02d} and {b // 60:02d}:{b % 60:02d}" for a, b in spans
    )
    return (f"The schedule of the accepted offer is closed: the node takes new work only "
            f"between {text} UTC.")


def on_close(name: str) -> celaut.Policy:
    from src.utils import on_close as on_close_values
    return make(ON_CLOSE, on_close_values.to_value(name))


def read_on_close(conditions: Iterable[celaut.Policy], bibliography=None) -> Optional[str]:
    """The name of the condition ``on-close``, or None with no condition."""
    from src.utils import on_close as on_close_values
    policy = find(conditions, ON_CLOSE, bibliography)
    return None if policy is None else on_close_values.to_name(policy.value)


def _in_span(minute: int, span: Tuple[int, int]) -> bool:
    start, end = span
    if start <= end:
        return start <= minute < end
    return minute >= start or minute < end      # a span that goes past 00:00:00


def is_open_at(spans: Iterable[Tuple[int, int]], unix_time: float) -> bool:
    """Whether a node with the schedule ``spans`` takes new work at ``unix_time``.
    No span is no schedule: always open."""
    spans = list(spans)
    if not spans:
        return True
    minute = int(unix_time // 60) % 1440
    return any(_in_span(minute, span) for span in spans)


def next_close(spans: Iterable[Tuple[int, int]], now: float) -> int:
    """The unix time of the next close of the schedule ``spans`` after ``now``, or 0.

    A close is the end of a span at which the node is not open: where one span ends and
    the next starts at the same minute, the node does not close. 0 with no span, or
    when the node does not close in the next three days.
    """
    spans = list(spans)
    if not spans:
        return 0
    day = int(now // 86400) * 86400
    edges = sorted({day + offset * 86400 + end * 60
                    for offset in range(3) for _start, end in spans})
    for edge in edges:
        if edge > now and not is_open_at(spans, edge):
            return int(edge)
    return 0


def closing_of(estimated_cost, now: Optional[float] = None, bibliography=None) -> Tuple[str, int]:
    """``(on_close, closes_at)`` of an offer: what the node does with the instance when it
    closes (the default of ``on-close`` with no condition), and the unix time of its next
    close by the condition ``schedule`` (0 with no schedule, or no close soon)."""
    import time
    from src.utils import on_close as on_close_values
    conditions = list(getattr(estimated_cost, "conditions", []))
    name = read_on_close(conditions, bibliography) or on_close_values.default()
    return name, next_close(read_schedule(conditions, bibliography), time.time() if now is None else now)


def node_terms(bound, load_ppm: Optional[Dict[str, int]] = None,
               now: Optional[float] = None) -> Dict[str, List[celaut.Policy]]:
    """The ``conditions`` and ``promises`` of an offer of this node: the price bound
    ``bound`` (``price_bound.PriceBound`` or None), the load ``load_ppm`` of the price,
    and the conditions of the node.

    A condition is in the list when the node can do its action: ``hibernated-reclaim`` when an instance that cannot pay has a grace period
    (with none, the node stops it at once and keeps nothing to reclaim), and
    ``schedule``, ``on-close`` and ``closed-growth`` when the node has an activity window.
    """
    from src.utils import activity_window, dead_instances
    promises = []
    if bound is not None:
        promises.append(price_bound(bound.volatility, bound.period_seconds))
    if load_ppm:
        promises.append(launch_load(load_ppm))
    conditions = []
    if dead_instances.suspended_grace_seconds() > 0:
        conditions.append(make(HIBERNATED_RECLAIM, b""))
    window = schedule(activity_window.utc_spans()) if activity_window.is_enabled() else None
    if window is not None:
        conditions.append(window)
        conditions.append(on_close(activity_window.effective_on_close()))
        conditions.append(make(CLOSED_GROWTH, b""))
    return {"conditions": conditions, "promises": promises}


# --- the conditions of a peer (#979) --------------------------------------------

# What a node does with an instance when it closes, from the softest to the hardest.
_ON_CLOSE_HARDNESS = {"refuse": 0, "hibernate": 1, "stop": 2}


def client_terms(conditions: Optional[Iterable[celaut.Policy]] = None,
                 promises: Optional[Iterable[celaut.Policy]] = None) -> celaut.EstimatedCost:
    """The terms that the client of a start has from this node, as an ``EstimatedCost``
    with only ``conditions`` and ``promises``.

    ``conditions`` and ``promises`` are those of the valid offer of the start
    (``offer_honor.HeldOffer``). None is a start with no valid offer: it has the terms of
    now (:func:`node_terms`). With ``FORCE_ACTUAL_ON_CLOSE_POLICY``, the conditions are
    the ones of now, also with an offer.
    """
    from src.utils import activity_window
    if conditions is None or activity_window.force_actual_on_close_policy():
        conditions = node_terms(None)["conditions"]
    if promises is None:
        promises = node_terms(None)["promises"]
    return celaut.EstimatedCost(conditions=conditions, promises=promises)


def _open_minutes(conditions: Iterable[celaut.Policy]) -> set:
    """The minutes of the day in which a node with ``conditions`` is open. With no
    schedule, all of them. One pass over the spans: a peer writes as many as it wants."""
    spans = read_schedule(conditions)
    if not spans:
        return set(range(1440))
    change = [0] * 1441  # How many more spans are open from this minute on.
    for start, end in spans:
        change[start] += 1
        change[end] -= 1
        if start > end:      # a span that goes past 00:00:00
            change[0] += 1
    return {minute for minute, count in enumerate(itertools.accumulate(change[:1440])) if count}


def _clock(minute: int) -> str:
    return f"{minute // 60:02d}:{minute % 60:02d}"


def read_stop_notice(promises: Iterable[celaut.Policy]) -> Optional[int]:
    """The seconds of the promise ``stop-notice``, or None with no promise or with a value
    that is not valid."""
    policy = find(promises, STOP_NOTICE)
    if policy is None:
        return None
    try:
        return _integer(bytes(policy.value).decode("utf-8"))
    except UnicodeDecodeError:
        return None


def stricter_than(peer: celaut.EstimatedCost, client: celaut.EstimatedCost) -> Optional[str]:
    """Why the terms of ``peer`` are stricter than those of ``client``, or None (#979).

    ``peer`` is the quote of a peer, in catalog form (:func:`localize`). ``client`` has the
    terms that this node gives to its client: :func:`client_terms`, or the offer that this
    node is about to make. The terms of the peer are stricter when the peer can do to the
    instance something that the terms of the client do not permit. Then this node does not
    delegate to the peer.

    Each condition of the peer is examined. A condition that this node does not know, and
    a value that the formal of its condition does not allow, are always stricter.
    ``scarcity-curve`` changes only the price, which ``delegated_price.covers`` compares.
    """
    has_schedule = any(is_term(policy, SCHEDULE) for policy in peer.conditions)
    # With no schedule, the node of the client does not close: `on-close` does nothing.
    client_on_close = read_on_close(client.conditions) \
        if read_schedule(client.conditions) else None
    client_on_close = client_on_close or "refuse"
    empty = {CLOSED_GROWTH: "closed-growth", HIBERNATED_RECLAIM: "hibernated-reclaim"}
    for policy in peer.conditions:
        value = bytes(policy.value)
        rel = next((rel for rel in (SCARCITY_CURVE, SCHEDULE, ON_CLOSE, *empty)
                    if is_term(policy, rel)), None)
        if rel is None:
            return "it has a condition that this node does not know"
        if rel == SCHEDULE:
            if not parse_spans(value):
                return "it has a schedule that this node cannot read"
            closed = _open_minutes(client.conditions) - _open_minutes([policy])
            if closed:
                return (f"its schedule is closed at {_clock(min(closed))} UTC, and the "
                        f"schedule of the client is open then")
        elif rel == ON_CLOSE:
            name = value.decode("utf-8", "replace")
            if name not in _ON_CLOSE_HARDNESS:
                return "it has a value of on-close that this node cannot read"
            if has_schedule and _ON_CLOSE_HARDNESS[name] > _ON_CLOSE_HARDNESS[client_on_close]:
                return f"its on-close is {name}, and the client has {client_on_close}"
        elif rel in empty:
            if value:
                return f"it has a value of {empty[rel]} that this node cannot read"
            if find(client.conditions, rel) is None:
                return f"it has the condition {empty[rel]}, and the client does not"
    promised = read_stop_notice(client.promises)
    if promised is not None:
        given = read_stop_notice(peer.promises)
        if given is None or given < promised:
            return (f"the client has a stop-notice of {promised} seconds, and the peer "
                    f"promises {'none' if given is None else given}")
    return None
