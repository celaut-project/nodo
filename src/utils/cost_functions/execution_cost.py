"""What an instance costs, per resource.

The model this replaced collapsed CPU, memory and disk into a single availability
scalar and multiplied it by one flat `EXECUTION_COST`, so an 8 GiB instance and a
128 MiB instance paid nearly the same, and a node could not say "memory is scarce here
but disk is not". Here each resource carries its own price and its own scarcity
surcharge, and the charge grows with what is actually held.

A note on what was silently broken: the old code read `cpu_limit` and `disk_limit` off
`Sysresources` through `getattr(..., None)`. Those fields do not exist on the message --
it carries `cpu_period` / `cpu_quota` (CFS) and `disk_space` -- so both always read as
absent and only memory ever influenced a price. CPU and disk are billed here for the
first time.

Amounts are MU (see src/utils/monetary.py). Nothing here deals in ERG or in floats:
scarcity is the only fractional quantity and it travels as integer basis points.
"""
from __future__ import annotations
import dataclasses
import math
import time
from decimal import Decimal
from fractions import Fraction
from typing import Dict, Mapping, Optional

import psutil

from protos import celaut_pb2 as celaut
from protos import registry_pb2
from src.utils.cost_functions.price_bound import PriceBound
from src.utils.logger import LOGGER as logger
from src.utils.monetary import (
    SCARCITY_SCALE,
    Prices,
    bytes_to_gib,
    free_tier,
    per_time_charge,
    per_volume_charge,
    prices,
)
from src.utils.utils import read_service_outline
from src.utils.verify import get_service_hex_main_hash
from src.virtualizers.architecture import UnsupportedArchitectureException, check_supported_architecture
from src.virtualizers.interface import is_built

CPU = "cpu"
MEM = "mem"
DISK = "disk"
RESOURCES = (CPU, MEM, DISK)
# The key of the rate of the disk of a hibernated instance in the rates of a launch.
KEPT_STATE = "kept_state"

# A key of a load sample that is not a resource: set, `is_free` is False whatever the load.
# Only `base_load` sets it.
_CHARGING = "charging"

# Scarcity is sampled from the whole machine, so every caller within a tick wants the
# same answer. Re-reading it per instance would both cost syscalls and let two instances
# in one tick be priced against different readings.
_SCARCITY_TTL_SECONDS = 1.0
_scarcity_cache: Optional[Dict[str, float]] = None
_scarcity_cached_at: float = 0.0


def requested_units(system_resources: registry_pb2.Sysresources) -> Dict[str, Decimal]:
    """What an instance asks for, in the units its prices are quoted in.

    Memory and disk in GiB; CPU in vCPUs, derived from the CFS pair the way the
    hypervisor reads it (quota/period: 200000/100000 is two cores).
    """
    mem_bytes = int(getattr(system_resources, "mem_limit", 0) or 0)
    disk_bytes = int(getattr(system_resources, "disk_space", 0) or 0)
    # No period is the kernel's default period (Sysresources.cpu_period), not "no
    # CPU": billing 0 vCPUs for a quota with no period gave the CPU away.
    from src.utils.cost_functions.resource_availability import _DEFAULT_CPU_PERIOD_US

    period = int(getattr(system_resources, "cpu_period", 0) or 0) or _DEFAULT_CPU_PERIOD_US
    quota = int(getattr(system_resources, "cpu_quota", 0) or 0)

    vcpus = Decimal(quota) / Decimal(period) if quota > 0 else Decimal(0)
    return {
        MEM: bytes_to_gib(mem_bytes),
        DISK: bytes_to_gib(disk_bytes),
        CPU: vcpus,
    }


def system_scarcity(force_refresh: bool = False) -> Dict[str, float]:
    """How much of each resource is missing: 0.0 plentiful, 1.0 exhausted.

    Per resource, never averaged together -- that separation is the whole point.

    CPU is sampled non-blockingly (usage since the previous call), so the very first
    reading after start reports an idle machine. The manager re-reads every iteration,
    so it self-corrects within one tick, and that is preferable to blocking the caller
    for a sampling interval on every price quote.
    """
    global _scarcity_cache, _scarcity_cached_at

    now = time.monotonic()
    if not force_refresh and _scarcity_cache is not None and (now - _scarcity_cached_at) < _SCARCITY_TTL_SECONDS:
        return _scarcity_cache

    try:
        memory = psutil.virtual_memory()
        disk = psutil.disk_usage("/")
        scarcity = {
            CPU: max(0.0, min(psutil.cpu_percent(interval=None) / 100.0, 1.0)),
            MEM: 1.0 - (memory.available / memory.total if memory.total else 0.0),
            DISK: 1.0 - (disk.free / disk.total if disk.total else 0.0),
        }
    except (psutil.Error, OSError) as e:
        # Treat an unreadable machine as exhausted rather than free: the failure mode of
        # over-charging is a refused client, and of under-charging is giving the node
        # away. Only one of those is recoverable.
        #
        # OSError as well as psutil.Error, and they are unrelated types: `disk_usage`
        # raises the former (a missing or unreadable mount point), and this runs inside
        # the manager loop, which does not guard its calls -- an escaping exception here
        # kills the thread that charges every instance.
        logger(f"[PRICING] Could not read system load ({e}); pricing as fully scarce.")
        scarcity = {resource: 1.0 for resource in RESOURCES}

    _scarcity_cache, _scarcity_cached_at = scarcity, now
    return scarcity


def scarcity_bp(lack_of_supply: float, price_vector: Optional[Prices] = None) -> int:
    """Scarcity surcharge as basis points: 10_000 is 1x, i.e. no surcharge.

    Runs from 1x when the resource is plentiful to SCARCITY_MAX_MULTIPLIER when it is
    gone. SCARCITY_CURVE shapes the approach: 1.0 is linear, higher values stay near 1x
    until the resource is genuinely scarce and then climb steeply.

    The exponent is the curve itself, not its reciprocal: at curve 2.0 a tenth of the
    supply gone costs 1.09x, not 3.85x. Reciprocating it made the surcharge arrive
    *earlier* as the curve rose, the opposite of what every description of the setting
    says, and only the linear case (1.0, where the two agree) had a test.

    The integer rule of the condition ``scarcity-curve`` (#744): the load ``L`` in
    millionths (the closest whole one), the curve as ``num / den``, the shape ``S`` the
    largest integer ``s`` with ``s^den * 1000000^num <= L^num * 1000000^den``, and the
    multiplier ``floor(10000 + (M - 1) * 10000 * S / 1000000)``.
    """
    p = price_vector or prices()
    lack = max(0.0, min(float(lack_of_supply), 1.0))
    load = math.floor(lack * _MILLION + 0.5)
    curve = curve_fraction(p.scarcity_curve)
    num, den = curve.numerator, curve.denominator
    shape = _integer_root(load ** num * _MILLION ** den // _MILLION ** num, den)
    return SCARCITY_SCALE + (int(p.scarcity_max_multiplier) - 1) * SCARCITY_SCALE * shape // _MILLION


_MILLION = 1_000_000
# The largest den of the curve as num / den. A curve is a short decimal (1.0, 1.5, 2.0).
CURVE_DENOMINATOR = 1000


def curve_fraction(curve) -> Fraction:
    """``pricing.SCARCITY_CURVE`` as the ``num / den`` of the condition ``scarcity-curve``:
    the decimal of the setting, with ``den`` at most :data:`CURVE_DENOMINATOR`."""
    return Fraction(repr(float(curve))).limit_denominator(CURVE_DENOMINATOR)


def _integer_root(n: int, k: int) -> int:
    """The largest integer ``s`` with ``s^k <= n`` (``n`` at least 0, ``k`` at least 1)."""
    low, high = 0, 1
    while high ** k <= n:
        high *= 2
    while high - low > 1:
        middle = (low + high) // 2
        if middle ** k <= n:
            low = middle
        else:
            high = middle
    return low


def is_free(scarcity: Optional[Dict[str, float]] = None) -> bool:
    """True while the node is giving its capacity away.

    `free_tier.FREE_WHILE_SCARCITY_BELOW` is a load threshold, not an allowance: every
    resource has to be below it. One busy resource is enough to start charging, because
    that is the one the next client will contend for.
    """
    threshold = free_tier().free_while_scarcity_below
    if threshold <= 0:
        return False
    current = scarcity if scarcity is not None else system_scarcity()
    if current.get(_CHARGING):
        return False
    return all(current.get(resource, 1.0) < threshold for resource in RESOURCES)


def base_load() -> Dict[str, float]:
    """The load sample of the lowest price that this node quotes while it charges.

    No surcharge on any resource (scarcity 0.0), and not free: ``is_free`` is False for
    it even with ``free_tier`` on. Every price of this module rises with the load
    (``scarcity_bp``, and the ceiling of the launch price), so a quote at any load is at
    least the quote at this sample. The funding check of a
    start prices the children at it (``workload_admission.evaluate_start_funding``,
    #538), so it never asks for more than a quote that the client got before.
    """
    return {**{resource: 0.0 for resource in RESOURCES}, _CHARGING: 1.0}


def launch_price_bp(scarcity: Optional[Dict[str, float]] = None) -> Dict[str, int]:
    """The multiplier each resource was priced at, in basis points, for a launch now.

    This is what `local_instances` records for an instance, and what its price bound
    (#636) is measured from. A launch while the node is free (`is_free`) records 1x for
    every resource, the base price: the node charges nothing while it is free, but the
    bound still needs a price to be measured from, and 0 times any bound is 0, which
    would keep the instance free for as long as it runs. Anchored at 1x, a rise stops at
    the bound times the base price.

    The multiplier is recorded, not an amount of MU, because an instance can be resized
    (`ModifyServiceSystemResources`) and an amount would then price the old shape.
    """
    current = scarcity if scarcity is not None else system_scarcity()
    if is_free(current):
        return {resource: SCARCITY_SCALE for resource in RESOURCES}
    p = prices()
    return {resource: scarcity_bp(current.get(resource, 1.0), p) for resource in RESOURCES}


def launch_rates(arch: Optional[str] = None) -> Dict[str, int]:
    """The rates of a launch now, in MU per unit-hour: one for each resource, and
    ``kept_state`` for the disk of a hibernated instance.

    The other half of the price of a launch: the price of a resource is its rate times its
    multiplier (`launch_price_bp`). The row of the instance keeps both, because a change of
    `pricing` must not move the ceiling of an instance that runs (#985).
    """
    p = prices()
    return {**_rates(arch, p), KEPT_STATE: p.kept_state()}


def _rates(arch: Optional[str], p: Prices) -> Dict[str, int]:
    return {MEM: p.ram_for_arch(arch), CPU: p.cpu_mu_per_vcpu_hour, DISK: p.disk_mu_per_gib_hour}


def _bounded_bp(current_bp: int, launch_bp: Optional[int], bound: Optional[PriceBound],
                k: int, p: Prices) -> int:
    """`current_bp`, held down to the ceiling of the period `k`: `launch_bp` times
    `(1 + v)^k` (#636).

    Ceiling only, not symmetric: the bound limits how far the price may RISE above the
    launch price, and a fall passes through whole. A symmetric bound would also keep a
    price up while the node empties, so a client would pay more than the current load
    asks for -- the case where the node is idle and the client has no reason to stay.
    The risk the bound answers is the other one: a rise that the funding of the
    instance did not cover, which stops it and costs the client reputation (#323).

    No bound (the instance was launched with `pricing.PRICE_BOUNDED` false), or no
    launch price known (NULL on a dev instance), leaves `current_bp` as it is.
    """
    if bound is None or launch_bp is None:
        return current_bp
    top = p.scarcity_max_multiplier * SCARCITY_SCALE
    return min(current_bp, bound.ceiling_bp(int(launch_bp), k, top))


def maintenance_charge_mu(
    system_resources: registry_pb2.Sysresources,
    seconds: float,
    scarcity: Optional[Dict[str, float]] = None,
    arch: Optional[str] = None,
    launch_bp: Optional[Mapping[str, int]] = None,
    bound: Optional[PriceBound] = None,
    elapsed_seconds: Optional[float] = None,
    kept_state: bool = False,
    launch_rates: Optional[Mapping[str, int]] = None,
) -> int:
    """MU owed for holding the requested resources for `seconds`.

    ``kept_state`` prices the disk at the rate kept-state, for a hibernated instance (#745).

    This is the recurring charge: the manager calls it once per iteration with that
    iteration's length, so the price of an hour is the same however often the node ticks.

    ``arch`` is the guest's architecture, which selects the memory price when the
    operator has set one per arch (`pricing.BY_ARCH.<arch>.RAM_MU_PER_GIB_HOUR`).
    Omitted -- or naming an arch with no price of its own -- charges the node's scalar
    memory price, so a caller that does not know the arch bills the ordinary rate
    rather than nothing.

    ``launch_bp`` is the price the instance was launched at (`launch_price_bp`), and
    ``bound`` the price bound that it was launched with (#636: the volatility and the
    period that its row stores, never the config of now). ``elapsed_seconds`` is the
    time since its launch, at the end of the interval that is charged: it gives the
    period ``k``, so an interval that spans a change of period is held to the higher
    ceiling. Each resource's multiplier is held to ``launch_bp * (1 + v)^k``. With no
    bound or no launch price, the charge is unbounded. This clamp lives here, and not in
    the maintenance loop, so that every caller that prices a running instance gets it.
    ``k`` comes from ``PriceBound.period_index``, the function of the funding sum
    (``price_bound.tick_period_index``): a balance funded for ``N`` periods covers the
    ceilings of the first ``N`` ticks (#636, 6).

    ``launch_rates`` are the rates of the launch (`launch_rates`), from the row of the
    instance. The bound is on the price of each resource, rate times multiplier, so its
    ceiling uses them: each resource costs the lower of its price now and its price at the
    launch times ``(1 + v)^k``. A rate that falls after the launch lowers the charge, and
    one that rises does so only up to the ceiling (#985). Omitted, the ceiling uses the
    rates of now.
    """
    current = scarcity if scarcity is not None else system_scarcity()
    if is_free(current):
        return 0

    p = prices()
    if kept_state:
        p = dataclasses.replace(p, disk_mu_per_gib_hour=p.kept_state())
    k = bound.period_index(elapsed_seconds) if bound is not None else 1
    bps = {
        resource: _bounded_bp(
            scarcity_bp(current.get(resource, 1.0), p),
            None if launch_bp is None else launch_bp.get(resource),
            bound,
            k,
            p,
        )
        for resource in RESOURCES
    }
    now = _rates(arch, p)
    charges = _charges(system_resources, seconds, bps, now)
    if bound is not None and launch_bp is not None \
            and all(launch_bp.get(resource) is not None for resource in RESOURCES):
        # The term of the funding sum for this period: the charge at the launch price
        # times (1 + v)^k, rounded down. Each resource rounds down on its own above, and
        # the sum of those can pass the term by a fraction of a MU per resource. Held to
        # the term, N ticks never charge more than the sum of N periods
        # (`price_bound.funding_sum_mu`, #636, 6).
        factor = bound.factor(k)
        if factor is not None:
            launch = {resource: int(launch_bp[resource]) for resource in RESOURCES}
            rates = now
            if launch_rates is not None:
                rates = {**{resource: launch_rates[resource] for resource in RESOURCES},
                         **({DISK: launch_rates[KEPT_STATE]} if kept_state else {})}
                ceilings = _charges(
                    system_resources, seconds,
                    {resource: int(launch[resource] * factor) for resource in RESOURCES}, rates)
                charges = {resource: min(charges[resource], ceilings[resource])
                           for resource in RESOURCES}
            term = sum(_charges(system_resources, seconds, launch, rates).values()) * factor
            return min(sum(charges.values()), int(term))
    return sum(charges.values())


def launch_charge_mu(
    system_resources: registry_pb2.Sysresources,
    seconds: float,
    scarcity: Optional[Dict[str, float]] = None,
    arch: Optional[str] = None,
) -> int:
    """MU for holding the resources for `seconds` at the price of a launch now (#636).

    The maintenance figures of a quote: the price ``P`` at the time of the estimate,
    which the bound multiplies by ``(1 + v)^k``. A free node quotes the anchor of a
    launch while free (1x), not 0, so its quote shows the ceiling that a launch then
    gets (H).
    """
    current = scarcity if scarcity is not None else system_scarcity()
    return _charge_at(system_resources, seconds, launch_price_bp(current), arch, prices())


def charge_at_launch_price(
    system_resources: registry_pb2.Sysresources,
    seconds: float,
    launch_bp: Mapping[str, int],
    arch: Optional[str] = None,
    launch_rates: Optional[Mapping[str, int]] = None,
) -> int:
    """MU for holding the resources for `seconds`, at the price of a launch (`launch_price_bp`).

    The price of a delegated instance (#577). Its load is on the peer and not here, so
    the scarcity of this node says nothing about it: it is priced at the multiplier of
    its launch for its whole life. And it is never free: `launch_price_bp` records the
    base price for a launch while the node is free.

    ``launch_rates`` are the rates of its launch (`launch_rates`): each resource costs the
    lower of its rate then and its rate now, so the price never rises (#985). Omitted, for
    a quote, the rates are the ones of now.
    """
    rates = _rates(arch, prices())
    if launch_rates is not None:
        rates = {resource: min(rates[resource], launch_rates[resource]) for resource in RESOURCES}
    return sum(_charges(system_resources, seconds, launch_bp, rates).values())


def _charge_at(
    system_resources: registry_pb2.Sysresources,
    seconds: float,
    bps: Mapping[str, int],
    arch: Optional[str],
    p: Prices,
) -> int:
    """MU for holding the resources for `seconds`, at one multiplier (bp) per resource."""
    return sum(_charges(system_resources, seconds, bps, _rates(arch, p)).values())


def _charges(
    system_resources: registry_pb2.Sysresources,
    seconds: float,
    bps: Mapping[str, int],
    rates: Mapping[str, int],
) -> Dict[str, int]:
    """MU of each resource for `seconds`, at one rate and one multiplier (bp) for each."""
    units = requested_units(system_resources)
    return {resource: per_time_charge(rates[resource], units[resource], seconds, bps[resource])
            for resource in RESOURCES}


def traffic_charge_mu(num_bytes: int) -> int:
    """MU owed for relaying `num_bytes`. Volume, not time, so no scarcity surcharge."""
    return per_volume_charge(prices().net_mu_per_gib, num_bytes)


def build_charge_mu(metadata: registry_pb2.Metadata) -> int:
    """MU owed for building this service's container, or 0 if it is already built."""
    try:
        service_hash = get_service_hex_main_hash(metadata=metadata)
        if is_built(service_hash):
            return 0

        logger(f"System has no built container to run service {service_hash}.")

        if not check_supported_architecture(
            service=read_service_outline(service_hash=service_hash),
        ):
            raise UnsupportedArchitectureException(arch=f"service {service_hash}")

        return prices().build_mu
    except UnsupportedArchitectureException:
        raise
    except Exception as e:
        logger(f"[PRICING] Build charge failed: {e}")
        raise


# There is deliberately no `start_charge_mu`. Starting an instance costs the one-off
# build and nothing else: the runtime window is priced exactly once, as the balance the
# instance starts with (`initial_mu` less the build, or `start_funding.default_balance_mu`
# for a start with none), which the maintenance ticks then spend. Charging occupancy for that same window here as well billed it twice --
# the client paid for two hours and got one. See compute_start_service_cost.
