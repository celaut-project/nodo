"""What this node charges a delegated service, and what it must cover (#577).

A delegated instance is charged what this node advertises, as a local one is: our cost
functions, its resources and our rates. Nothing of the peer reaches the client. The
margin of the delegation is the difference between that and what the peer charges this
node.

Two things are not as for a local instance, because the load of the instance is on the
peer and not here:

* it is never free: ``free_tier`` gives away the capacity of this node, and a delegated
  instance uses none of it, while the peer charges this node for it;
* it is priced at the scarcity of its launch for its whole life
  (``execution_cost.charge_at_launch_price``): the scarcity of this node later says
  nothing about it.

So the peers are not a price to pass on but a cost to cover. ``covers`` says whether a
peer is covered: its quote, in local MU, against our own price for the same service.

A node that does not run services itself (``network.EXECUTE_LOCALLY: false``) cannot
raise its rates to the level of its peers: its own price has no link to them. So its
price comes from the peers too (``delegating_price``, #684): for each figure, the
higher of its own price and the median of the quotes of the peers.
"""
from __future__ import annotations

from typing import Iterable, Mapping, Optional, Tuple

from src.utils import descriptor_file, terms
from src.utils import quantities
from protos import celaut_pb2 as celaut, celaut_pb2
from protos import registry_pb2
from src.utils.config import ConfigManager
from src.utils.cost_functions.execution_cost import (
    build_charge_mu, charge_at_launch_price, launch_price_bp, launch_rates, system_scarcity,
)
from src.utils.cost_functions.generate_estimated_cost import _service_hash_or_none
from src.utils.cost_functions.start_funding import initial_children_mu
from src.utils.monetary import prices
from src.utils.utils import to_amount
from src.virtualizers.architecture import UnsupportedArchitectureException
from src.virtualizers.interface import resolve_billable_resources

env_manager = ConfigManager()


def _mu(amount: celaut_pb2.Amount) -> int:
    return int(amount.n or 0)


def own_build_mu(metadata: registry_pb2.Metadata) -> int:
    """The build that this node charges a delegated start, in MU.

    The build of a local start, without the free tier. A service that this node cannot
    build (an architecture that it does not have) is charged the build all the same: the
    client pays what this node advertises, whoever builds it.
    """
    try:
        return int(build_charge_mu(metadata=metadata))
    except UnsupportedArchitectureException:
        return int(prices().build_mu)


def billable_shapes(
        resources: registry_pb2.Resources,
        service_hash: Optional[str] = None,
        service: Optional[celaut.Service] = None,
) -> Tuple[registry_pb2.Sysresources, registry_pb2.Sysresources]:
    """The resources that a delegated instance is charged for at the start, and the most.

    With the floors of this node (``resolve_billable_resources``), as a local instance:
    a manifest that declares no ``at_init`` is charged the floors, not nothing. The most
    is the ``at_most`` of the manifest, or the start when it declares none.
    """
    start = resolve_billable_resources(
        resources.at_init if resources.HasField("at_init") else registry_pb2.Sysresources(),
        service_hash, service=service)
    most = resolve_billable_resources(resources.at_most, service_hash, service=service) \
        if resources.HasField("at_most") else start
    return start, most


def own_price(
        metadata: registry_pb2.Metadata,
        configuration: celaut_pb2.Configuration,
        resources: registry_pb2.Resources,
        arch: Optional[str] = None,
        service: Optional[celaut.Service] = None,
        launch_bp: Optional[Mapping[str, int]] = None,
        children_mu: Optional[int] = None,
) -> celaut_pb2.EstimatedCost:
    """The price of this node for running the service on a peer, whether or not it has room.

    ``cost`` is what the start spends, with no balance (#636, 9): the build of this node
    and the builds of the initial children. One maintenance period at the start and at
    the most, at ``launch_bp``:
    the multipliers of a launch now when not given. These are the figures that the ticks
    of a delegated instance charge (``maintain.settle_child``), for its whole life: the
    quote is bounded with no volatility (#636). With the manifest, the
    cost includes the builds of the initial children too, as in the local quote (#538):
    ``children_mu``, or ``initial_children_mu`` of the manifest when not given. A caller
    that needs the build alone takes the same figure out again (``own_build_of``).
    ``configuration`` does not change the price: ``initial_mu`` is not in ``cost``.
    """
    launch_bp = launch_bp or launch_price_bp(system_scarcity())
    seconds = int(env_manager.get("MANAGER_ITERATION_TIME"))
    start, most = billable_shapes(resources, _service_hash_or_none(metadata), service)
    if children_mu is None:
        children_mu = initial_children_mu(service)
    return celaut_pb2.EstimatedCost(
        cost=to_amount(own_build_mu(metadata) + int(children_mu)),
        init_maintenance_cost=to_amount(charge_at_launch_price(start, seconds, launch_bp, arch)),
        max_maintenance_cost=to_amount(charge_at_launch_price(most, seconds, launch_bp, arch)),
        maintenance_seconds_loop=seconds,
        # The ticks of a delegated instance charge the multipliers of its launch for its
        # whole life (``maintain.settle_child``): a fixed price, the bound with v = 0
        # (#636). The peer's own bound is a cost of this node, not of the client.
        promises=[terms.price_bound(0, 0)],
        # The conditions of this node, as in its local offer. A peer with a stricter one is
        # not used (``terms.stricter_than``, #979).
        conditions=terms.node_terms(None)["conditions"],
    )


def priced_shape(
        service: Optional[celaut.Service],
        metadata: registry_pb2.Metadata,
        service_id: Optional[str],
        arch: Optional[str],
) -> dict:
    """What the tick charges a delegated instance by, for the columns of its row.

    The resources that it holds (``mem_limit``, ``disk_space``, ``cpu_period``,
    ``cpu_quota``), the same at the start (``base_*``, which the resources that the peer
    shows are measured from, ``maintain.measured_shape``), the most that it is charged for
    (``max_*``), the architecture that selects the memory price and the multipliers of
    the launch (``launch_bp``) and its rates (``launch_rates``). Empty without the service.
    """
    if service is None:
        return {}
    start, most = billable_shapes(quantities.local_resources(service.container.resources, descriptor_file.bibliography_of(service)), service_id, service)
    shape = {"arch": arch, "launch_bp": launch_price_bp(system_scarcity()),
             "launch_rates": launch_rates(arch)}
    for key in ("mem_limit", "disk_space", "cpu_period", "cpu_quota"):
        shape[key] = shape[f"base_{key}"] = int(getattr(start, key))
        shape[f"max_{key}"] = int(getattr(most, key))
    return shape


def peer_build_mu(peer_cost: celaut_pb2.EstimatedCost) -> int:
    """What the peer takes from a start before the balance of the instance, in local MU.

    ``peer_cost`` is the quote of the peer, already in local MU. Its ``cost`` is what
    the start spends (#636, 9): the build and the builds of the initial children of the
    service (#538), with no balance. The peer pays the builds of the children out of the
    balance of the instance, so this is also what the instance has spent on them once it
    runs.
    """
    return max(_mu(peer_cost.cost), 0)


def own_build_of(own: celaut_pb2.EstimatedCost, children_mu: int = 0) -> int:
    """The build of this node in its own price (``own_price``), in MU: ``cost`` less the
    builds of the initial children that it put in (``children_mu``). Those MU go to the
    peer with the balance: the peer builds the children."""
    return max(_mu(own.cost) - max(int(children_mu), 0), 0)


def _per_second_at_least(own_mu: int, own_seconds: int, peer_mu: int, peer_seconds: int) -> bool:
    """``own_mu`` per ``own_seconds`` is at least ``peer_mu`` per ``peer_seconds``.

    Each node prices one period of its own ``MANAGER_ITERATION_TIME``. A period that does
    not say its length is compared as it is.
    """
    if own_seconds > 0 and peer_seconds > 0:
        return own_mu * peer_seconds >= peer_mu * own_seconds
    return own_mu >= peer_mu


def covers(own: celaut_pb2.EstimatedCost, peer_cost: celaut_pb2.EstimatedCost) -> bool:
    """True if what this node charges covers what the peer would charge it.

    The start (the cost of both is the builds, of the service and of its initial
    children, with no balance), and
    the maintenance per second at the start and at the most that the service may grow
    to: the service changes its resources on the peer, and this node charges it for them
    by its own rates (``maintain.measured_shape``). A peer that quoted no period is
    covered by it.
    """
    own_s, peer_s = int(own.maintenance_seconds_loop), int(peer_cost.maintenance_seconds_loop)
    return _mu(own.cost) >= _mu(peer_cost.cost) \
        and _per_second_at_least(_mu(own.init_maintenance_cost), own_s,
                                 _mu(peer_cost.init_maintenance_cost), peer_s) \
        and _per_second_at_least(_mu(own.max_maintenance_cost), own_s,
                                 _mu(peer_cost.max_maintenance_cost), peer_s)


# The figures of a quote that ``delegating_price`` sets from the peers.
_QUOTED_FIELDS = ("cost", "init_maintenance_cost", "max_maintenance_cost")


def _in_period(peer_mu: int, peer_seconds: int, own_seconds: int) -> int:
    """``peer_mu`` per ``peer_seconds`` as MU per ``own_seconds``, rounded up.

    Rounded up, so that a price of this node at this figure covers the peer
    (``_per_second_at_least``). A period that does not say its length is used as it is.
    """
    if own_seconds > 0 and peer_seconds > 0:
        return -(-peer_mu * own_seconds // peer_seconds)
    return peer_mu


def _median(values: list) -> int:
    """The median of ``values``, rounded up: for an even count, the mean of the two
    middle values."""
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[middle]
    return -(-(ordered[middle - 1] + ordered[middle]) // 2)


def delegating_price(
        own: celaut_pb2.EstimatedCost,
        quotes: Iterable[celaut_pb2.EstimatedCost],
) -> celaut_pb2.EstimatedCost:
    """The price of a node that only delegates (``network.EXECUTE_LOCALLY: false``, #684).

    ``own`` is ``own_price`` of the service, and ``quotes`` are the quotes of the peers
    that can run it, in local MU (``execution_balancer.quotes_from_peers``). For each
    figure (``cost``, ``init_maintenance_cost`` and ``max_maintenance_cost``), the price
    is the higher of ``own`` and the median of the quotes. The maintenance of a peer is
    first put in the period of this node (``MANAGER_ITERATION_TIME``).

    A median for each figure does not always cover one whole quote: one peer can be
    below the median in one figure and above it in another. So the price is also raised
    to cover the peer that needs the smallest raise above the median. Thus at least one
    peer is covered (``covers``), and no figure is lower than that of the cheapest peer.

    The other fields are those of ``own``: a fixed price, with no volatility. If a peer
    raises its price during the life of the instance, this node pays the difference.
    Without quotes, the price is ``own``.
    """
    price = celaut_pb2.EstimatedCost()
    price.CopyFrom(own)
    own_seconds = int(own.maintenance_seconds_loop)
    rows = []
    for quote in quotes:
        peer_seconds = int(quote.maintenance_seconds_loop)
        rows.append({
            "cost": max(_mu(quote.cost), 0),
            "init_maintenance_cost": max(_in_period(
                _mu(quote.init_maintenance_cost), peer_seconds, own_seconds), 0),
            "max_maintenance_cost": max(_in_period(
                _mu(quote.max_maintenance_cost), peer_seconds, own_seconds), 0),
        })
    if not rows:
        return price

    floor = {
        field: max(_mu(getattr(own, field)), _median([row[field] for row in rows]))
        for field in _QUOTED_FIELDS
    }

    def raise_for(row: dict) -> tuple:
        return (sum(max(row[field] - floor[field], 0) for field in _QUOTED_FIELDS),
                sum(row[field] for field in _QUOTED_FIELDS))

    cheapest = min(rows, key=raise_for)
    for field in _QUOTED_FIELDS:
        getattr(price, field).CopyFrom(to_amount(max(floor[field], cheapest[field])))
    return price
