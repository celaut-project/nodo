"""Rates and limits of celaut.proto: ``Rate`` and ``Limit``, read and written by formal.

A ``Rate`` is a price: its descriptor names the thing (a file of
``contract/descriptors/prices/``), ``target`` gives the layers where it applies, ``scope``
narrows it (for example the name of a method), and ``value`` is the amount. A ``Limit``
is a number: its descriptor is a file of ``contract/descriptors/limits/``, ``value`` is the
number and ``scope`` narrows it.

A node compares two formals by their structure (REASON 2.2). A list of rates is an
announcement: a reader keeps a rate that it does not know and does not use it. In one
list, two rates do not have equal formals, targets and scopes, and a sender sorts the list
(``sort_rates``). The same holds for limits, by formal and scope.

The name of a rate or a limit is the first tag of its descriptor (``call``,
``cpu-time``, ``recursion-hops``). The node uses the name in its configuration and its
logs; it compares by the formal.
"""
from functools import lru_cache
from typing import Dict, Iterable, List, Optional, Tuple

from protos import celaut_pb2
from src.utils import descriptor_file
from src.utils.formal_parts import parts_of

CALL = "call"


@lru_cache(maxsize=None)
def _descriptors() -> Dict[str, Tuple[str, celaut_pb2.Descriptor]]:
    """Each descriptor of prices/ and limits/, by its name, with no prose."""
    out = {}
    for rel in descriptor_file.files():
        if not (rel.startswith("prices/") or rel.startswith("limits/")):
            continue
        message = descriptor_file.load_message(rel)
        name = message.tags[0] if message.tags else rel.rsplit("/", 1)[-1].split(".")[0]
        out[name] = (rel, celaut_pb2.Descriptor(tags=list(message.tags), formal=parts_of(message)))
    return out


def descriptor(name: str) -> celaut_pb2.Descriptor:
    """The descriptor of the price or the limit ``name`` (its first tag)."""
    return _descriptors()[name][1]


@lru_cache(maxsize=None)
def _names_by_hash() -> Dict[str, str]:
    """The names by the local hash of the descriptor (an index of this node)."""
    return {descriptor_file.local_hash(d): name for name, (_, d) in _descriptors().items()}


def name_of(message, bibliography=None) -> Optional[str]:
    """The name of a ``Rate`` or a ``Limit``, or None if the node does not know its formal.
    ``bibliography`` is the one of the artifact that holds ``message`` (None: catalog form)."""
    try:
        return _names_by_hash().get(descriptor_file.local_hash(message.descriptor, bibliography))
    except ValueError:
        return None


def _hash(descriptor) -> str:
    """The key of a descriptor in catalog form (the node sorts what it writes)."""
    return descriptor_file.local_hash(descriptor)


def _sort_key(rate) -> tuple:
    return (_hash(rate.descriptor),
            tuple(_hash(t) for t in rate.target),
            bytes(rate.scope))


def sort_rates(rates) -> None:
    """Sort a repeated field of ``Rate`` by formal, then target, then scope."""
    ordered = sorted((_copy(r) for r in rates), key=_sort_key)
    del rates[:]
    rates.extend(ordered)


def sort_limits(limits) -> None:
    """Sort a repeated field of ``Limit`` by formal, then scope."""
    ordered = sorted((_copy(item) for item in limits),
                     key=lambda item: (_hash(item.descriptor), bytes(item.scope)))
    del limits[:]
    limits.extend(ordered)


def _copy(message):
    out = type(message)()
    out.CopyFrom(message)
    return out


def rate(name: str, amount: str, *, scope: bytes = b"", target: Iterable = ()) -> celaut_pb2.Rate:
    """The rate ``name`` with the value ``amount`` (an amount in MU, as text)."""
    return celaut_pb2.Rate(descriptor=descriptor(name), target=list(target), scope=scope,
                           value=celaut_pb2.Amount(n=str(amount)))


def limit(name: str, value: Optional[int], *, scope: bytes = b"") -> celaut_pb2.Limit:
    out = celaut_pb2.Limit(descriptor=descriptor(name), scope=scope)
    if value is not None:
        out.value = int(value)
    return out


def rates_by_name(rates, bibliography=None) -> Dict[str, celaut_pb2.Amount]:
    """The rates that the node knows, with no scope and no target, by name.

    A rate with a scope or a target is a narrower price: it is not in this table.
    """
    out: Dict[str, celaut_pb2.Amount] = {}
    for item in rates:
        name = name_of(item, bibliography)
        if name is None or item.scope or len(item.target):
            continue
        out[name] = item.value
    return out


def limits_by_name(limits, bibliography=None) -> Dict[str, Optional[int]]:
    """The limits that the node knows, with no scope, by name."""
    out: Dict[str, Optional[int]] = {}
    for item in limits:
        name = name_of(item, bibliography)
        if name is None or item.scope:
            continue
        out[name] = item.value if item.HasField("value") else None
    return out


def call_target(slot) -> List[celaut_pb2.Descriptor]:
    """The target of a call rate of ``slot``: the first path of its tree, to its top layer."""
    from src.identity.transport_stack import layer_paths
    paths = layer_paths(slot.protocol)
    return [celaut_pb2.Descriptor(tags=list(p.tags), formal=parts_of(p)) for p in paths[0]] if paths else []


def set_call_rates(slot, per_method: Dict[str, str]) -> None:
    """Write the price of one call of each method of ``slot`` (MU for one call)."""
    target = call_target(slot)
    for method, amount in per_method.items():
        slot.rates.append(rate(CALL, str(amount), scope=str(method).encode("utf-8"), target=target))
    sort_rates(slot.rates)


def call_rates(slot, bibliography=None) -> Dict[str, celaut_pb2.Amount]:
    """The price of one call of each method of ``slot``, by the name of the method.
    ``bibliography`` is the one of the artifact that holds the slot (None: catalog form)."""
    out: Dict[str, celaut_pb2.Amount] = {}
    for item in slot.rates:
        if name_of(item, bibliography) == CALL:
            out[bytes(item.scope).decode("utf-8", "replace")] = item.value
    return out
