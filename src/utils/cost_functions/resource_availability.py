"""The local admission gate: "could this host run an instance shaped like this?".

One question with three callers -- ``launch_service``'s local preflight,
``generate_estimated_cost`` before it quotes, and the ``GetResourceAvailability`` RPC a
peer uses to evaluate a declared descendant workload -- so it lives on its own, needing
nothing but psutil and the memory pool. It is deliberately not part of
``generate_estimated_cost``, whose own imports reach ``src.utils.utils`` (netifaces) and
``src.virtualizers.interface`` (the CH build machinery, for unrelated billing helpers):
asking "does this shape fit?" should not pull in a virtualizer, nor require stubbing one
to test the answer.
"""
from __future__ import annotations
from typing import Any, Dict, Final, List, Optional, Tuple

import psutil

from src.utils import quantities
from protos import celaut_pb2 as celaut
from protos import registry_pb2
from src.manager.resources import IOBigData, could_ve_this_sysreq
from src.utils import host_limits, keyvalue, logger as log, benchmark
from src.utils.privileges import sudo_nodo
from src.utils.arch_guard import arch_from_tags, host_arch_tag


def _get_service_memory_snapshot() -> tuple[int, int]:
    # This is the same memory pool used by `could_ve_this_sysreq` through IOBigData.
    try:
        io_big_data = IOBigData()
        pool_total = int(io_big_data.ram_pool()) if callable(io_big_data.ram_pool) else 0
        pool_available = int(io_big_data.get_ram_avaliable()) if callable(io_big_data.get_ram_avaliable) else 0
        return pool_total, pool_available
    except Exception:
        memory = psutil.virtual_memory()
        fallback = int(memory.available)
        return fallback, fallback


# The CFS period the kernel uses when a Sysresources declares a quota but no period,
# so `cpu_quota / cpu_period` reads as "cores" either way.
_DEFAULT_CPU_PERIOD_US: Final[int] = 100_000

# blkio.weight's accepted range. A declaration outside it is not a capacity this host
# lacks, it is a value the runtime will refuse, so it is worth catching at admission.
_BLKIO_WEIGHT_RANGE: Final[Tuple[int, int]] = (10, 1000)


def _requested_cores(at_most: registry_pb2.Sysresources) -> float:
    """The CPU quota expressed in cores, or 0.0 when none is declared."""
    if not at_most.cpu_quota:
        return 0.0
    return float(at_most.cpu_quota) / float(at_most.cpu_period or _DEFAULT_CPU_PERIOD_US)


def _sysreq_shortfalls(
        at_init: registry_pb2.Sysresources,
        at_most: registry_pb2.Sysresources,
        *,
        disk_free: int,
        disk_total: int,
        cpu_total: int,
        ram_total: int,
        pool_total: int,
        pool_available: int,
) -> List[str]:
    """Every declared limit this host cannot honour, as one reason each.

    All of them, not the first: a service asking for more memory *and* more disk than
    exists should be told both, or it fixes one and comes back for the other.

    The two ends of the range are held against different things, because they are
    different promises:

    * **``at_init`` is what the node hands over at the start**, so memory and disk are
      checked against what is *free right now*. The disk is reserved whole, at the size
      ``at_init`` declares.
    * **``at_most`` is where the instance may grow**, with no promise about when, so it
      is checked against what the machine *has at all*: its total RAM and total disk, and
      the operator's ceiling for one instance. An instance that could never fit even on
      an empty machine is refused now; one that fits only once others leave is not.
      Growth is paid for when it is asked (`modify_resources`).

    A CPU quota is a share of time, not an exclusive amount: every instance on the host
    shares the same cores, so "free right now" is not the question for either end -- the
    question is whether the machine has that many cores at all. Checking it against
    instantaneous load would make admission flap with every spike, and would refuse a
    service the host can perfectly well run a moment later.

    ``blkio_weight`` is a relative priority; the only thing that can be wrong with it is
    being outside the range cgroups accept.

    On top of both sits the operator's own ceiling (`host_limits`), which asks a
    different question: not "does the machine have this?" but "may this node take it?".
    A PC with 32 GiB free refuses a 16 GiB instance when its owner has said nodo may
    hold 8. What an instance starts with is added to what the node already holds; its
    maximum is held against the ceiling alone. It is checked here, in the one place all
    admission callers go through, so a peer probing this node's capacity is told the same
    thing a local launch is.
    """
    shortfalls: List[str] = []

    # --- At the start: against what is free now. ---
    if not could_ve_this_sysreq(at_init):
        shortfalls.append(
            "Insufficient memory for resources.at_init.mem_limit. "
            f"Requested: {int(at_init.mem_limit)} bytes, "
            f"available in service memory pool: {pool_available} bytes, "
            f"total service memory pool: {pool_total} bytes."
            f"\n Try `{sudo_nodo('daemon restart')}` to free up memory or increase the memory pool size if possible."
        )

    if at_init.disk_space and int(at_init.disk_space) > disk_free:
        shortfalls.append(
            "Insufficient disk for resources.at_init.disk_space. "
            f"Requested: {int(at_init.disk_space)} bytes, free on the filesystem: {disk_free} bytes."
        )

    # --- At the most: against what the machine has at all. ---
    # A total that psutil could not read is 0, and an unknown capacity is not evidence
    # of an insufficient one, so the check is skipped rather than failed.
    if ram_total and int(at_most.mem_limit) > ram_total:
        shortfalls.append(
            "Insufficient memory for resources.at_most.mem_limit. "
            f"Requested: {int(at_most.mem_limit)} bytes, total memory of this host: {ram_total} bytes."
        )

    if disk_total and int(at_most.disk_space) > disk_total:
        # Not worded "Insufficient disk": `short_of_disk_only` reads that as "freeing
        # disk would admit it", and no amount of freed disk makes a disk bigger.
        shortfalls.append(
            "Disk too small for resources.at_most.disk_space. "
            f"Requested: {int(at_most.disk_space)} bytes, total on the filesystem: {disk_total} bytes."
        )

    init_cores = _requested_cores(at_init)
    most_cores = _requested_cores(at_most)
    for where, requested, sysreq in (("at_init", init_cores, at_init), ("at_most", most_cores, at_most)):
        # cpu_total is 0 when psutil cannot count physical cores; see above.
        if requested and cpu_total and requested > cpu_total:
            shortfalls.append(
                f"Insufficient CPU for resources.{where}.cpu_quota/cpu_period. "
                f"Requested: {requested:.2f} cores "
                f"(quota {int(sysreq.cpu_quota)}us / period {int(sysreq.cpu_period) or _DEFAULT_CPU_PERIOD_US}us), "
                f"this host has {cpu_total}."
            )

    low, high = _BLKIO_WEIGHT_RANGE
    for where, sysreq in (("at_init", at_init), ("at_most", at_most)):
        if sysreq.blkio_weight and not (low <= int(sysreq.blkio_weight) <= high):
            shortfalls.append(
                f"resources.{where}.blkio_weight is {int(sysreq.blkio_weight)}, outside the "
                f"accepted range {low}-{high}."
            )

    # --- The operator's ceiling. ---
    shortfalls.extend(host_limits.ceiling_shortfalls(
        cores=init_cores,
        ram_bytes=int(at_init.mem_limit or 0),
        disk_bytes=int(at_init.disk_space or 0),
    ))
    shortfalls.extend(host_limits.maximum_shortfalls(
        cores=most_cores,
        ram_bytes=int(at_most.mem_limit or 0),
        disk_bytes=int(at_most.disk_space or 0),
    ))

    return shortfalls


def _benchmark_shortfalls(resources: registry_pb2.Resources, arch: Optional[str]) -> List[str]:
    """Hold the service's required per-core scores against this node's, for ``arch``.

    The requirement is ``at_init.benchmark`` -- the minimum the service needs. The same
    field under ``at_most`` carries no meaning in a request, so it is ignored, and said
    to be. The scores are this node's for the service's architecture, read from
    config.yaml (`benchmark.BY_ARCH`) and nothing else: admission never measures, never
    boots anything and imports no virtualizer. ``arch`` None is the host's own.

    A primitive this node has not measured (``-1``), or has no name for, is logged and
    not enforced: as with ``cpu_total`` above, an unknown capacity is not evidence of an
    insufficient one, and refusing on it would make a node that never ran the benchmark
    strictly less useful than one that ignored the field.
    """
    if resources.HasField("at_most") and len(resources.at_most.benchmark):
        log.LOGGER(
            "resources.at_most.benchmark is set "
            f"({benchmark.describe(keyvalue.to_dict(resources.at_most.benchmark))}) and "
            "ignored: a required minimum belongs in resources.at_init.benchmark."
        )
    if not resources.HasField("at_init"):
        return []
    required = keyvalue.to_dict(resources.at_init.benchmark)
    if not required:
        return []

    arch = arch or host_arch_tag()
    found, unenforced = benchmark.shortfalls(
        required, benchmark.node_scores(arch), where=f"on this node for {arch}"
    )
    if unenforced:
        unknown = benchmark.unrecognised_keys(unenforced)
        log.LOGGER(
            "resources.at_init.benchmark "
            f"({benchmark.describe(unenforced)}) is not enforced: this node has no "
            f"measured score for it on {arch} (-1 in config.yaml benchmark.BY_ARCH), so "
            "admission does not consider it."
            + (f" Unrecognised primitive(s): {', '.join(unknown)}." if unknown else "")
        )
    return found


# How a shortfall of disk reads, in `_sysreq_shortfalls` and in `host_limits._breach`.
_DISK_SHORTFALLS = ("Insufficient disk", "Disk ceiling reached")


def short_of_disk_only(availability: Dict[str, Any]) -> bool:
    """Whether ``availability`` (what `get_resource_availability` returned) refused for disk
    and for nothing else: then freeing disk is all it takes to admit the instance."""
    if availability.get("can_execute"):
        return False
    parts = [part.strip() for part in str(availability.get("reason") or "").split(" | ") if part.strip()]
    return bool(parts) and all(part.startswith(_DISK_SHORTFALLS) for part in parts)


def availability_reclaiming_disk(
        resources: registry_pb2.Resources,
        arch: Optional[str] = None,
) -> Dict[str, Any]:
    """`get_resource_availability` for a launch or a revive that is about to happen.

    Refused for disk alone, it first deletes the suspended instances that nobody pays
    for (out of balance, oldest first) until the instance fits or there are none left,
    and asks again (F4 of the review of #595). Never for a question that launches
    nothing, such as a peer's GetResourceAvailability: a question must not delete
    anything.
    """
    availability = get_resource_availability(resources=resources, arch=arch)
    if not short_of_disk_only(availability):
        return availability
    from src.manager.maintain import reclaim_suspended_disk

    if reclaim_suspended_disk(
            lambda: short_of_disk_only(get_resource_availability(resources=resources, arch=arch))):
        availability = get_resource_availability(resources=resources, arch=arch)
    return availability


def get_resource_availability(
        resources: registry_pb2.Resources,
        arch: Optional[str] = None,
) -> Dict[str, Any]:
    """Could this host run one instance shaped like ``resources``, of architecture ``arch``?

    ``arch`` (a canonical tag; None for the host's own) selects which of this node's
    benchmark scores a required ``at_init.benchmark`` is held against: a guest under
    QEMU+TCG is not scored by the host's numbers (#448, #459). The other limits are the
    machine's whatever the guest's architecture.
    """
    memory = psutil.virtual_memory()
    disk = psutil.disk_usage("/")
    cpu_total = psutil.cpu_count(logical=False) or 0
    # Non-blocking: `interval=None` is usage since the previous call. A blocking
    # sample costs 100 ms on every launch and, since this function is also the body of
    # the GetResourceAvailability RPC, lets a peer make this host pay it (#288).
    # Nothing reads `system_cpu_available_percent` -- the CPU check above is against
    # total capacity, not instantaneous load, on purpose -- but the field is part of a
    # payload that travels to peers, so it is kept: what it costs to sample is a
    # separate question from what removing a wire-visible field would break.
    cpu_available_percent = max(0.0, 100.0 - psutil.cpu_percent(interval=None))

    service_memory_pool_total, service_memory_pool_available = _get_service_memory_snapshot()

    requested_mem_limit = 0
    if resources and resources.HasField("at_most") and resources.at_most.HasField("mem_limit"):
        requested_mem_limit = int(resources.at_most.mem_limit)
    elif resources and resources.HasField("at_init") and resources.at_init.HasField("mem_limit"):
        requested_mem_limit = int(resources.at_init.mem_limit)

    shortfalls: List[str] = []
    # Either end alone is a declaration: an absent one is an empty Sysresources, which
    # asks for nothing and so has nothing to fall short of (but see `ceiling_shortfalls`
    # on why asking for nothing is still held against a node at its ceiling).
    if resources and (resources.HasField("at_init") or resources.HasField("at_most")):
        shortfalls = _sysreq_shortfalls(
            resources.at_init,
            resources.at_most,
            disk_free=int(disk.free),
            disk_total=int(disk.total),
            cpu_total=int(cpu_total),
            ram_total=int(memory.total),
            pool_total=service_memory_pool_total,
            pool_available=service_memory_pool_available,
        )

    if resources:
        shortfalls.extend(_benchmark_shortfalls(resources, arch))

    can_execute = not shortfalls
    reason = " | ".join(shortfalls)

    return {
        "can_execute": can_execute,
        "reason": reason,
        "requested_mem_limit": requested_mem_limit,
        "service_memory_pool_total": service_memory_pool_total,
        "service_memory_pool_available": service_memory_pool_available,
        "system_memory_total": int(memory.total),
        "system_memory_available": int(memory.available),
        "system_disk_total": int(disk.total),
        "system_disk_free": int(disk.free),
        "system_cpu_total": int(cpu_total),
        "system_cpu_available_percent": float(cpu_available_percent),
    }


def _served_architectures() -> List[str]:
    """Canonical tags of what this node can boot (``src/utils/architectures.py``).

    Imported here, lazily, and only by :func:`get_architecture_availability`: deciding
    which architectures the node runs probes the emulator setup, which
    :func:`get_resource_availability` -- the gate every local launch goes through -- has
    no business doing.
    """
    from src.utils.architectures import SUPPORTED_ARCHITECTURES

    return [aliases[0] for aliases in SUPPORTED_ARCHITECTURES if aliases]


def get_architecture_availability(
        request: celaut.ArchitectureResources,
        served: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """:func:`get_resource_availability` for the architecture ``request`` names (#459).

    What the GetResourceAvailability RPC answers, and what a descendant workload group
    is checked against locally. An empty architecture is the question as it was asked
    before it carried one, and is answered for this node's native architecture. One this
    node does not run is a no with the reason -- never an answer about the capacity it
    has for some other architecture.
    """
    tags = list(request.architecture.tags)
    arch = arch_from_tags(tags)
    if tags:
        served = _served_architectures() if served is None else served
        if arch not in served:
            return {
                "can_execute": False,
                "reason": (
                    f"This node does not run architecture {', '.join(tags)} "
                    f"(it runs: {', '.join(served) or 'none'})."
                ),
            }
    from src.utils.cost_functions.architecture_resources import container_resources_of

    return get_resource_availability(container_resources_of(quantities.announcement_of(request)), arch=arch)
