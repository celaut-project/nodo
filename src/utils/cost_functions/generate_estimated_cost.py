from __future__ import annotations
from typing import Dict, Optional
from protos import celaut_pb2 as celaut, celaut_pb2
from protos import registry_pb2
from src.utils.cost_functions.resource_availability import availability_reclaiming_disk
from src.utils import activity_window, notice, on_close
from src.utils import quantities, terms
from src.utils.cost_functions import price_bound
from src.utils.cost_functions import execution_cost, signed_offer
from src.utils.cost_functions.execution_cost import launch_charge_mu
from src.utils.cost_functions.general_cost_functions import compute_start_service_cost
from src.utils.utils import to_amount
from src.utils.config import ConfigManager
from src.utils.logger import LOGGER as logger
from src.utils.verify import get_service_hex_main_hash
from src.virtualizers.interface import resolve_billable_resources

env_manager = ConfigManager()
MANAGER_ITERATION_TIME = env_manager.get("MANAGER_ITERATION_TIME")


def _service_hash_or_none(metadata: registry_pb2.Metadata) -> Optional[str]:
    """The hash to look the built image up by, or None if metadata does not carry one.

    Only ever refines the quote (an already-built service prices its real image
    instead of the floor), so an unreadable hash falls back rather than failing the
    quote -- the caller's next step is `build_charge_mu`, which reports it properly.
    """
    try:
        return get_service_hex_main_hash(metadata=metadata)
    except Exception as e:
        logger(f"[PRICING] Could not read the service hash from metadata ({e}); "
               "quoting disk at its floor.")
        return None


def generate_estimated_cost(
        metadata: registry_pb2.Metadata,
        config: celaut.Configuration,
        resources: registry_pb2.Resources,
        arch: Optional[str] = None,
        service: Optional[celaut.Service] = None,
        check_availability: bool = True,
        scarcity: Optional[Dict[str, float]] = None,
        bound=price_bound.CURRENT,
) -> Optional[celaut_pb2.EstimatedCost]:
    """What running this service here would cost, at the current prices and load.

    ``arch`` is the service's architecture. It selects which of this node's benchmark
    scores admission holds the service's required ones against, and the memory price when the
    operator has set one per architecture, so a quote and the charge the maintenance
    tick then levies come from the same rate -- quoting the scalar and charging a
    per-arch rate would have the node bill above what it offered. Omitted, both sides
    use the scalar price, which is what a node with no per-arch pricing does.

    ``service`` is the manifest, where the caller holds it. ``cost`` includes the builds
    of the children of its ``initial_environment_workload``
    (``start_funding.initial_children_mu``, #538). Without the manifest they are 0. Disk reads it too, only to notice a ``read_mode=ro``
    declaration: such an instance holds its image
    and no writable capacity at all, so the rootfs floors describe nothing it will
    be given and pricing it at them would quote a small immutable capsule at the
    128 MiB MIN_ROOTFS_BYTES. Omitted, the floors stay -- which over-quotes rather
    than under-quotes, and only over-quoting is recoverable.

    ``check_availability=False`` prices the service whatever the current load, for a
    caller that remembers the price and checks availability itself on every answer.

    ``scarcity`` and ``bound`` price the service at that load and with that bound, and not
    at the ones of now. The node that keeps an offer (#657) replays them from the offer, to
    check that the offer is for these resources. A launch gives the ones that it uses for the
    whole start (#821). Omitted, both are read
    once, now. The offer carries the load, quantised (``signed_offer.quantize``): the
    figures are computed from the quantised load, so a replay gives the same figures.
    """

    # A node that cannot carry the notice of the service refuses it, as it refuses an
    # architecture that it cannot run (#645).
    notice.enforce_supported(service)

    # A Container.Resources of the contract has repeated at_init and at_most, with no
    # presence: read it as the local range, where a set at_init or at_most is present.
    resources = quantities.local_resources(resources)

    # Only the launcher checks here (the balancer's local candidate, its preflight), so a
    # refusal for disk alone may free the disk of suspended instances nobody pays for.
    if check_availability and not availability_reclaiming_disk(resources=resources, arch=arch)["can_execute"]:
        return

    # The load that the price comes from, read once and quantised (#657): the figures
    # below are from it, and the offer carries it, so that the node can price a start at
    # the same load when it keeps the offer.
    launch_load = signed_offer.quantize(
        execution_cost.system_scarcity() if scarcity is None else scarcity)
    scarcity = signed_offer.to_scarcity(launch_load)

    # What the start spends: the build, and the builds of the initial children of the
    # service (#538). No balance (#636, 9): the caller adds the balance for the periods
    # that it chooses (`price_bound.funding_sum_mu`), and a start with no `initial_mu`
    # gets the default of the node that runs it. `Configuration.initial_mu` does not
    # change the quote. A free node quotes 0 (#636, 2).
    initial_cost_mu = compute_start_service_cost(
        metadata=metadata, service=service, scarcity=scarcity)

    # Both maintenance figures are quoted for what the instance will *hold*, not for
    # what its manifest asks for. The virtualizer raises anything below a floor when it
    # creates the guest -- undeclared CPU becomes one vCPU, RAM below MIN_MEM_MIB is
    # raised to it, the rootfs image is at least MIN_ROOTFS_BYTES -- and the tick then
    # charges the resolved row, so a quote has to describe that same shape.
    service_hash = _service_hash_or_none(metadata)

    # The price bound of the quote (#636), read once. The maintenance figures are the
    # price at the time of the estimate, at the launch price of now (``P``); the bound is
    # ``P * (1 + v)^k``. A free node quotes the anchor of a launch while free (1x), not 0.
    if bound is price_bound.CURRENT:
        bound = price_bound.current_bound()

    # Calculate estimated cost for local execution.
    return celaut.EstimatedCost(

        # Initial cost: the build and the builds of the initial children. No balance.
        cost=to_amount(initial_cost_mu),

        # Maintenance cost per manager iteration, at the resources it starts with.
        init_maintenance_cost=to_amount(launch_charge_mu(
            system_resources=resolve_billable_resources(
                resources.at_init, service_hash, service=service
            ),
            seconds=MANAGER_ITERATION_TIME,
            scarcity=scarcity,
            arch=arch,
        )) if resources.HasField('at_init') else to_amount(0),

        # Maintenance cost per manager iteration, at the most it may grow to, at the same
        # price. Not a limit: the limit is this figure times (1 + v)^k when the quote is
        # bounded, and the ticks hold to it (`execution_cost.maintenance_charge_mu`).
        max_maintenance_cost=to_amount(launch_charge_mu(
            system_resources=resolve_billable_resources(
                resources.at_most, service_hash, service=service
            ),
            seconds=MANAGER_ITERATION_TIME,
            scarcity=scarcity,
            arch=arch,
        )) if resources.HasField('at_most') else to_amount(0),

        # Maintenance frecuency in seconds.
        maintenance_seconds_loop=MANAGER_ITERATION_TIME,

        # The terms (``terms.node_terms``): the promise price-bound (#636), the promise
        # launch-load, the load of this price for a start that keeps the offer (#657;
        # the node signs the offer when it sends it, ``signed_offer.seal``, or takes the
        # load out), and the conditions schedule and on-close of the activity window,
        # from the configuration of the node and never from its load (#344).
        **terms.node_terms(bound, launch_load),
    )
