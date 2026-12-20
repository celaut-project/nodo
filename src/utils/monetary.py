"""The node's unit of account, and how it is priced, settled and displayed.

Three separate things, deliberately not conflated:

**MU (monetary unit)** is what the node counts in. Prices, balances and charges are
integer MU, everywhere, so no amount ever goes through a float. MU has no intrinsic
value: it is the node's own accounting unit.

**What an MU is worth** is a property of each *payment contract*, and is deliberately
**not in this module**. A contract declares how many MU one base unit of its asset buys
(a nanoERG, a satoshi) — that is exactly what ``ContractRate.mu_per_unit`` carries on the
wire, so a peer reading a price
can convert it to real money. Ergo's answer lives with Ergo, in
``src/payment_system/contracts/ergo/rate.py``; another ledger declares its own beside it.
Nothing here names a ledger, reads a ledger's config section, or knows a conversion into
real money, so a second payment system is added without touching the accounting core.

**What the operator reads and types** is a third thing again: the display unit
(``ui.DISPLAY_UNIT``). It exists so nobody has to think in MU. The units on offer are
``mu`` (the default) plus whatever the configured payment contracts contribute (ERG,
while Ergo is the only one), and anything the operator declares by hand under ``ui.UNITS``.

Why this is not the gas model it replaced: gas had no declared rate anywhere, so a
price quoted in it meant nothing to the node reading it, and the shipped numbers put
charges and payments 56 orders of magnitude apart. Here the rate is explicit, travels
on the wire, and ``config_validation._warn_if_charges_cannot_settle`` checks at load
time -- against the raw config mapping, before this module's singleton is usable -- that
the two scales still meet.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, Mapping, Optional, Union

from src.utils.arch_guard import normalize_arch_tag
from src.utils.config import ConfigManager


def _config() -> ConfigManager:
    """The config, resolved per call rather than captured at import.

    ConfigManager is a singleton that can be replaced wholesale (tests do it, and a
    reload rebuilds it), so a module-level ``env_manager = ConfigManager()`` binds
    whichever instance existed when this module happened to be imported. This module is
    imported from nearly everywhere, so that would make prices depend on import order.
    The lookup is a dict hit.
    """
    return ConfigManager()


GIB = 1024 ** 3
HOUR_SECONDS = 3600

# Scarcity multipliers are fractional, and every charge must stay integer, so they are
# carried as basis points: 10_000 bp == 1.0x (no surcharge).
SCARCITY_SCALE = 10_000
# The price bound of a quote (#636) when the keys are absent: bounded, one day per
# volatility period, the computed volatility over a window of seven periods, with a floor
# of 5 %. `pricing.PRICE_VOLATILITY` has no default: absent, the node computes it.
DEFAULT_PRICE_BOUNDED = True
DEFAULT_PRICE_VOLATILITY_PERIOD_HOURS = 24.0
DEFAULT_VOLATILITY_WINDOW_PERIODS = 7
DEFAULT_PRICE_VOLATILITY_MIN = 0.05

# The one display unit that needs no rate, because it *is* the unit of account. Every
# other unit comes from a payment contract or from `ui.UNITS.<name>` (see `display_unit`).
UNIT_MU = "mu"


def _decimal(value, *, what: str) -> Decimal:
    try:
        return Decimal(str(value).strip())
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError(f"{what} is not a number: {value!r}") from exc


# The curve of the condition ``scarcity-curve`` is read as ``num / den`` with ``den`` at
# most 1000 (#744). Below the minimum that fraction is 0/1, which would charge the largest
# surcharge at no load; above the maximum ``load ** num`` is a number of millions of digits.
SCARCITY_CURVE_MIN = 0.001
SCARCITY_CURVE_MAX = 100.0


def scarcity_curve_problem(curve: float) -> Optional[str]:
    """Why ``curve`` is not a valid ``pricing.SCARCITY_CURVE``, or None if it is."""
    if not math.isfinite(curve) or not SCARCITY_CURVE_MIN <= curve <= SCARCITY_CURVE_MAX:
        return (f"pricing.SCARCITY_CURVE must be a number from {SCARCITY_CURVE_MIN} to "
                f"{SCARCITY_CURVE_MAX}, got {curve}")
    return None


def _number(key: str, default: float) -> float:
    raw = _config().get(key, default)
    return float(_decimal(raw, what=key))


# There is deliberately no MU-to-real-money conversion in this module. What an MU is
# worth belongs to the payment contract that settles it: see
# `src/payment_system/contracts/ergo/rate.py` for Ergo's. `mu_per_nanoerg`,
# `mu_to_nanoerg`, `nanoerg_to_mu` and `mu_per_erg` used to live here, which made the
# accounting core read one ledger's config section and hardcode its display unit.


# --------------------------------------------------------------------------------
# What the operator reads and types
# --------------------------------------------------------------------------------

@dataclass(frozen=True)
class DisplayUnit:
    """The unit the operator sees. Never used for accounting, only at the boundary."""

    name: str
    symbol: str
    mu_per_unit: Decimal
    decimals: int


def contract_display_units() -> Dict[str, Dict[str, Any]]:
    """Units the configured payment contracts offer, keyed by name.

    Imported lazily and only the contracts' light rate modules, because this is reached
    from ``format_mu``, which runs on log lines everywhere. A payment stack that will not
    import contributes nothing and money renders in raw MU; a rate that is present but
    malformed still raises, since that is a configuration error.
    """
    from src.payment_system.contracts.envs import display_units

    return display_units()


def default_display_unit_name() -> str:
    """What to show when ``ui.DISPLAY_UNIT`` is unset: MU.

    MU is the node's own accounting unit, not money. Defaulting to a ledger's unit (ERG)
    made operators believe they were handling real ERG when the figures are only the
    value the node gives things, so a ledger's unit is something the operator opts into.
    """
    return UNIT_MU


def display_unit() -> DisplayUnit:
    """The configured display unit (``ui.DISPLAY_UNIT``).

    Three sources, in order. ``mu`` needs no rate: it *is* the unit of account. Then the
    units the payment contracts contribute (``erg`` while Ergo is the only one), whose
    rates are derived from the ledger, so changing a ledger's rate cannot leave the
    displayed figure wrong. Then anything declared under ``ui.UNITS.<name>`` with
    ``MU_PER_UNIT`` (and optionally ``SYMBOL`` / ``DECIMALS``).

    A hand-declared unit whose real-world rate moves — a fiat one, say — is a static
    number and WILL go stale; nothing in the node refreshes it, and it never affects what
    is charged, only what is printed.
    """
    contributed = contract_display_units()
    fallback = default_display_unit_name()
    name = str(_config().get("ui.DISPLAY_UNIT", fallback) or fallback).strip().lower()

    if name == UNIT_MU:
        return DisplayUnit(name=UNIT_MU, symbol="MU", mu_per_unit=Decimal(1), decimals=0)

    # A contract-derived unit first, so an operator cannot shadow the ledger's own rate
    # with a stale hand-written one.
    declared: Dict[str, Any] = contributed.get(name) or _config().get(f"ui.UNITS.{name}", None) or {}
    if not declared:
        known = ", ".join(sorted([UNIT_MU, *contributed])) or UNIT_MU
        raise ValueError(
            f"ui.DISPLAY_UNIT is {name!r}, which is neither offered by a configured "
            f"payment contract ({known}) nor declared under ui.UNITS.{name}."
        )
    rate = _decimal(declared.get("MU_PER_UNIT", 0), what=f"ui.UNITS.{name}.MU_PER_UNIT")
    if rate <= 0:
        raise ValueError(f"ui.UNITS.{name}.MU_PER_UNIT must be positive, got {rate}.")
    return DisplayUnit(
        name=name,
        symbol=str(declared.get("SYMBOL", name.upper())),
        mu_per_unit=rate,
        decimals=int(declared.get("DECIMALS", 2)),
    )


# Suffixes for large MU figures, largest first. MU is a small unit (one nanoERG on a
# default node), so an hour of a modest service is millions of them.
_MU_SUFFIXES = (("G", 10 ** 9), ("M", 10 ** 6), ("K", 10 ** 3))


def abbreviate_mu(amount_mu: int) -> str:
    """``5100000`` -> ``5.1M``; the figure itself when no suffix can say it exactly.

    Never rounds: a suffix is used only when it needs at most two decimals, so what is
    shown is always the exact amount (``5123456`` stays ``5123456``). A balance shown
    shorter than it is would be a figure nobody could reconcile.
    """
    amount = int(amount_mu)
    magnitude = abs(amount)
    for suffix, scale in _MU_SUFFIXES:
        if magnitude >= scale and (magnitude * 100) % scale == 0:
            text = format(Decimal(magnitude) / scale, "f")
            if "." in text:
                text = text.rstrip("0").rstrip(".")
            return f"{'-' if amount < 0 else ''}{text}{suffix}"
    return str(amount)


def format_mu(amount_mu: int, *, with_symbol: bool = True) -> str:
    """Render an MU amount in the display unit. Display and logging only."""
    unit = display_unit()
    if unit.name == UNIT_MU:
        text = abbreviate_mu(amount_mu)
        return f"{text} {unit.symbol}" if with_symbol else text
    value = Decimal(int(amount_mu)) / unit.mu_per_unit

    if unit.decimals <= 0:
        text = format(value.to_integral_value(), "f")
    else:
        text = format(round(value, unit.decimals), "f")
        if "." in text:
            text = text.rstrip("0").rstrip(".")
    text = text or "0"
    return f"{text} {unit.symbol}" if with_symbol else text


def parse_to_mu(text: Union[str, int, Decimal]) -> int:
    """Parse an operator-supplied amount, in the display unit, into integer MU.

    Refuses anything that does not land on a whole MU rather than rounding it: the
    operator asked for a specific amount and must not silently be charged another.
    """
    unit = display_unit()
    if unit.name == UNIT_MU and isinstance(text, str):
        # What `format_mu` prints must be what can be typed back: "5.1M" is 5100000.
        suffix = text.strip()[-1:].upper()
        scale = dict(_MU_SUFFIXES).get(suffix)
        if scale:
            text = _decimal(text.strip()[:-1], what=f"amount in {unit.symbol}") * scale
    value = _decimal(text, what=f"amount in {unit.symbol}")
    if value < 0:
        raise ValueError(f"Amount must not be negative: {text!r}")

    amount = value * unit.mu_per_unit
    if amount != amount.to_integral_value():
        raise ValueError(
            f"{text} {unit.symbol} is {amount} MU, which is not a whole number of MU. "
            f"The smallest amount this node can account for is {format_mu(1)}."
        )
    return int(amount)


# --------------------------------------------------------------------------------
# Prices
# --------------------------------------------------------------------------------

@dataclass(frozen=True)
class Prices:
    """This node's price vector, in MU.

    There is deliberately no single "price of compute": a node short on RAM but rich in
    disk has to be able to say so, which a scalar cannot express. Each dimension is
    priced on its own and scarcity is applied to each on its own.

    A price of 0 makes that dimension free.
    """

    # Recurring, charged for as long as an instance holds the resource. Memory has a
    # per-architecture override too; see `ram_mu_per_gib_hour_by_arch` below.
    ram_mu_per_gib_hour: int
    cpu_mu_per_vcpu_hour: int
    disk_mu_per_gib_hour: int
    # Metered by volume rather than by time.
    net_mu_per_gib: int
    # One-off operations. Not scarcity-scaled: they price work done once, not occupancy.
    build_mu: int
    tunnel_open_mu: int
    modify_resources_mu: int
    # A balance statement (#570): a fixed part for the call, the authentication and the
    # signature, and a part for each movement returned. Finding where the statement
    # starts costs the same whatever the size of the account, so the price follows only
    # the rows that the answer carries.
    statement_query_mu: int
    statement_row_mu: int
    # Scarcity surcharge: 1.0x when the resource is plentiful, up to this when it is
    # exhausted. The curve shapes how fast the surcharge arrives (1.0 = linear; higher
    # stays flat until the resource is genuinely scarce).
    scarcity_max_multiplier: int
    scarcity_curve: float
    # Per-architecture memory price, overriding `ram_mu_per_gib_hour` for guests of
    # that architecture. Empty means every arch pays the scalar above, so a config that
    # never mentions it needs no migration -- and it is last, with a default, for the
    # same reason: a construction of this vector that omits it is valid.
    #
    # Memory is the one resource whose real cost to the node genuinely depends on the
    # guest's architecture. A guest kernel's own footprint comes out of the VM's RAM
    # before the service sees any of it, and that footprint differs per arch (~31 MiB
    # + 1.8% on amd64, ~22.8 MiB + 2.2% on arm64 for the kernels nodo ships). The node
    # deliberately absorbs it -- a client pays for the RAM it declared and can use,
    # never for the kernel underneath it -- so an operator who wants that cost covered
    # has to price it into the memory rate, and one rate cannot cover it correctly on
    # both arches at once. See `virtualizers.microvm.limits.guest_kernel_reserve_bytes`, and
    # the TUI's pricing page, which shows the effective figure per arch.
    #
    # Only memory is per-arch. CPU and disk are not: the node hands a guest the vCPUs
    # and the image it asked for whatever architecture it is. (Emulated CPU is far more
    # expensive in wall-clock terms, but that is a throughput argument about what a
    # vCPU is worth, not a claim that the node reserves more of them -- a different
    # decision, and not one to smuggle in here.)
    ram_mu_per_gib_hour_by_arch: Mapping[str, int] = field(default_factory=dict)
    # The price bound that the quotes of this node promise (#636). `price_bounded` is
    # `pricing.PRICE_BOUNDED`. `price_volatility` is `v`, `pricing.PRICE_VOLATILITY`, or
    # None when the operator did not set it and the node computes it
    # (`price_bound.current_bound`). `volatility_period_seconds` is `T`
    # (`pricing.PRICE_VOLATILITY_PERIOD_HOURS`, 0 is one period for the whole life), and
    # the window and the floor are those of the computed volatility. Read the bound of a
    # quote or a launch through `price_bound.current_bound`, never from here: it is read
    # once, and a launch stores what it read. Last, with defaults, so a construction of
    # this vector that omits them is valid.
    price_bounded: bool = DEFAULT_PRICE_BOUNDED
    price_volatility: Optional[float] = None
    volatility_period_seconds: int = int(DEFAULT_PRICE_VOLATILITY_PERIOD_HOURS * HOUR_SECONDS)
    volatility_window_seconds: int = int(
        DEFAULT_VOLATILITY_WINDOW_PERIODS * DEFAULT_PRICE_VOLATILITY_PERIOD_HOURS * HOUR_SECONDS)
    volatility_min: float = DEFAULT_PRICE_VOLATILITY_MIN
    # The rate kept-state (#745): the disk of a hibernated instance, per GiB-hour,
    # `pricing.KEPT_STATE_MU_PER_GIB_HOUR`. None (the setting is not set): the price of
    # the disk, so a node that does not set it charges as before.
    kept_state_mu_per_gib_hour: Optional[int] = None

    def kept_state(self) -> int:
        """The price of the disk of a hibernated instance, per GiB-hour."""
        if self.kept_state_mu_per_gib_hour is None:
            return self.disk_mu_per_gib_hour
        return self.kept_state_mu_per_gib_hour

    def ram_for_arch(self, arch: Optional[str]) -> int:
        """The memory price a guest of ``arch`` pays, per GiB-hour.

        Falls back to the scalar price, so an unpriced arch is charged the node's
        ordinary rate rather than nothing. An arch the node cannot name at all (an
        instance whose row predates the column) is in exactly that position.
        """
        canonical = normalize_arch_tag(arch)
        if canonical is None:
            return self.ram_mu_per_gib_hour
        return int(self.ram_mu_per_gib_hour_by_arch.get(canonical, self.ram_mu_per_gib_hour))


@dataclass(frozen=True)
class FreeTier:
    """What this node gives away.

    ``free_while_scarcity_below`` is a load threshold, not an amount: the node charges
    nothing while every resource sits below it, and prices normally once one does not.
    Combined with a price of 0 per resource, this covers the whole range an operator may
    want — expensive, cheap, free, or free up to a point.
    """

    credit_mu_per_new_client: int
    free_while_scarcity_below: float


def _price_mu(key: str) -> int:
    """Read a price. Prices are whole MU: the unit of account has no subdivision."""
    raw = _config().get(f"pricing.{key}", 0)
    value = _decimal(raw if raw not in (None, "") else 0, what=f"pricing.{key}")
    if value < 0:
        raise ValueError(f"pricing.{key} must not be negative, got {value}.")
    if value != value.to_integral_value():
        raise ValueError(
            f"pricing.{key} must be a whole number of MU, got {value}. Prices are in MU, "
            "the node's unit of account; there is nothing smaller to express."
        )
    return int(value)


# Where a per-architecture price override lives:
#   pricing:
#     RAM_MU_PER_GIB_HOUR: 1000000        # every arch, unless overridden below
#     BY_ARCH:
#       linux/amd64:
#         RAM_MU_PER_GIB_HOUR: 1100000
#       linux/arm64:
#         RAM_MU_PER_GIB_HOUR: 1400000
#
# A nested block rather than a flattened `RAM_MU_PER_GIB_HOUR_LINUX_AMD64`: the arch
# tag contains a slash, it is the same string the rest of the node uses to name an
# architecture (`linux/amd64`), and keeping it verbatim is what lets a reader match a
# price to a service without a second naming convention to learn.
PRICING_BY_ARCH_KEY = "BY_ARCH"


def _prices_by_arch(key: str) -> Dict[str, int]:
    """Per-arch overrides for one price key, canonicalised and validated.

    Absent, malformed-as-a-whole, or empty gives ``{}`` -- i.e. every arch pays the
    scalar price. An individual *price* that is malformed still raises, exactly as a
    malformed scalar price does: a price nobody can read is a configuration error, and
    reading it as 0 gives the node's memory away.
    """
    block = _config().get(f"pricing.{PRICING_BY_ARCH_KEY}", None)
    if not isinstance(block, dict):
        return {}

    overrides: Dict[str, int] = {}
    for raw_arch, entry in block.items():
        if not isinstance(entry, dict) or key not in entry:
            continue
        canonical = normalize_arch_tag(raw_arch)
        if canonical is None:
            raise ValueError(
                f"pricing.{PRICING_BY_ARCH_KEY}.{raw_arch} names an architecture this "
                f"node does not know. Use a canonical tag (linux/amd64, linux/arm64)."
            )
        what = f"pricing.{PRICING_BY_ARCH_KEY}.{raw_arch}.{key}"
        raw = entry[key]
        value = _decimal(raw if raw not in (None, "") else 0, what=what)
        if value < 0:
            raise ValueError(f"{what} must not be negative, got {value}.")
        if value != value.to_integral_value():
            raise ValueError(
                f"{what} must be a whole number of MU, got {value}. Prices are in MU, "
                "the node's unit of account; there is nothing smaller to express."
            )
        overrides[canonical] = int(value)
    return overrides


def prices() -> Prices:
    """This node's current price vector.

    Read from config on every call rather than cached at import: ``ConfigManager`` is
    a replaceable singleton, so a module-level binding would freeze the prices to
    whichever manager happened to exist at import time. Repricing a node means editing
    `pricing:` and restarting it, which is what `nodo tui` does in one step.
    """
    max_multiplier = int(_number("pricing.SCARCITY_MAX_MULTIPLIER", 1))
    if max_multiplier < 1:
        raise ValueError(
            f"pricing.SCARCITY_MAX_MULTIPLIER must be at least 1 (1 = no surcharge), got {max_multiplier}."
        )
    curve = _number("pricing.SCARCITY_CURVE", 1.0)
    problem = scarcity_curve_problem(curve)
    if problem:
        raise ValueError(problem + ".")
    bound = _price_bound_settings()

    return Prices(
        ram_mu_per_gib_hour=_price_mu("RAM_MU_PER_GIB_HOUR"),
        ram_mu_per_gib_hour_by_arch=_prices_by_arch("RAM_MU_PER_GIB_HOUR"),
        cpu_mu_per_vcpu_hour=_price_mu("CPU_MU_PER_VCPU_HOUR"),
        disk_mu_per_gib_hour=_price_mu("DISK_MU_PER_GIB_HOUR"),
        net_mu_per_gib=_price_mu("NET_MU_PER_GIB"),
        build_mu=_price_mu("BUILD_MU"),
        tunnel_open_mu=_price_mu("TUNNEL_OPEN_MU"),
        modify_resources_mu=_price_mu("MODIFY_RESOURCES_MU"),
        statement_query_mu=_price_mu("STATEMENT_QUERY_MU"),
        statement_row_mu=_price_mu("STATEMENT_ROW_MU"),
        scarcity_max_multiplier=max_multiplier,
        scarcity_curve=curve,
        kept_state_mu_per_gib_hour=(
            None if _config().get("pricing.KEPT_STATE_MU_PER_GIB_HOUR") in (None, "")
            else _price_mu("KEPT_STATE_MU_PER_GIB_HOUR")),
        **bound,
    )


def _finite(key: str, default: float, *, least: float, strictly: bool = False) -> float:
    value = _number(key, default)
    if not math.isfinite(value) or value < least or (strictly and value == least):
        relation = "more than" if strictly else "at least"
        raise ValueError(f"{key} must be a finite number {relation} {least:g}, got {value}.")
    return value


def _price_bound_settings() -> Dict[str, Any]:
    """The `Prices` fields of the price bound (#636), from `pricing:`.

    The same rules as `config_validation`, which refuses them at load: here they keep a
    config that was changed after the load from pricing with a value that means nothing.
    """
    bounded = _config().get("pricing.PRICE_BOUNDED", DEFAULT_PRICE_BOUNDED)
    if not isinstance(bounded, bool):
        raise ValueError(f"pricing.PRICE_BOUNDED must be true or false, got {bounded!r}.")
    raw_volatility = _config().get("pricing.PRICE_VOLATILITY", None)
    volatility = None if raw_volatility in (None, "") else \
        _finite("pricing.PRICE_VOLATILITY", 0.0, least=0.0)
    period_hours = _finite("pricing.PRICE_VOLATILITY_PERIOD_HOURS",
                           DEFAULT_PRICE_VOLATILITY_PERIOD_HOURS, least=0.0)
    default_window = DEFAULT_VOLATILITY_WINDOW_PERIODS * (
        period_hours or DEFAULT_PRICE_VOLATILITY_PERIOD_HOURS)
    window_hours = _finite("pricing.PRICE_VOLATILITY_WINDOW_HOURS", default_window,
                           least=0.0, strictly=True)
    return {
        "price_bounded": bounded,
        "price_volatility": volatility,
        "volatility_period_seconds": int(round(period_hours * HOUR_SECONDS)),
        "volatility_window_seconds": max(1, int(round(window_hours * HOUR_SECONDS))),
        "volatility_min": _finite("pricing.PRICE_VOLATILITY_MIN",
                                  DEFAULT_PRICE_VOLATILITY_MIN, least=0.0),
    }


def free_tier() -> FreeTier:
    # One hour of the smallest useful guest at the shipped prices -- 0.5 GiB of RAM plus
    # one vCPU -- at the ceiling of the shipped price bound for that hour (1.10x: one
    # period of `pricing.PRICE_VOLATILITY` 0.10, #636), because that is what the first
    # launch of a client is funded at.
    # Matches config.example.yaml. Not 0: with costs.ALLOW_DEBT off, which
    # is the default, a client credited nothing is refused at its first launch and the
    # node does no work for anybody it did not fund by hand (issue #324).
    raw_credit = _config().get("free_tier.CREDIT_MU_PER_NEW_CLIENT", 4_950_000)
    credit = _decimal(raw_credit if raw_credit not in (None, "") else 0,
                      what="free_tier.CREDIT_MU_PER_NEW_CLIENT")
    return FreeTier(
        credit_mu_per_new_client=int(credit),
        free_while_scarcity_below=_number("free_tier.FREE_WHILE_SCARCITY_BELOW", 0.0),
    )


# There is deliberately no settleability check here. Whether this node's prices and its
# payment rate still land on the same scale is asked once, at config load, by
# `config_validation._warn_if_charges_cannot_settle`, which reads the raw mapping. A
# second copy in this module was only ever called by its own tests, while the docstring
# claimed it ran at load time -- two implementations of one rule, one of them dead.


# --------------------------------------------------------------------------------
# Charge arithmetic
# --------------------------------------------------------------------------------

def per_time_charge(price_mu_per_unit_hour: int, units: Union[int, float, Decimal],
                    seconds: Union[int, float], scarcity_bp: int = SCARCITY_SCALE) -> int:
    """MU owed for holding ``units`` of a resource for ``seconds``.

    Integer throughout, so repeated ticks cannot drift. ``units`` is whatever the price
    is quoted per: GiB for memory and disk, vCPUs for compute.

    Truncation is toward zero, which can only lose a sub-MU remainder. Carrying that
    remainder across ticks is the exact fix and is deliberately not done: at any sane
    price a tick is worth thousands of MU, and the carry costs a database column. See
    docs/PRICING.md, "Rounding".
    """
    if price_mu_per_unit_hour <= 0 or units <= 0 or seconds <= 0:
        return 0
    # Scale before dividing so small quantities do not vanish.
    numerator = int(price_mu_per_unit_hour * Decimal(str(units)) * Decimal(str(seconds)) * scarcity_bp)
    return numerator // (HOUR_SECONDS * SCARCITY_SCALE)


def per_volume_charge(price_mu_per_gib: int, num_bytes: int, scarcity_bp: int = SCARCITY_SCALE) -> int:
    """MU owed for moving ``num_bytes``, priced per GiB."""
    if price_mu_per_gib <= 0 or num_bytes <= 0:
        return 0
    return (int(price_mu_per_gib) * int(num_bytes) * scarcity_bp) // (GIB * SCARCITY_SCALE)


def bytes_to_gib(num_bytes: int) -> Decimal:
    """Exact GiB for a byte count, for use as ``units`` in :func:`per_time_charge`."""
    return Decimal(int(num_bytes)) / Decimal(GIB)
