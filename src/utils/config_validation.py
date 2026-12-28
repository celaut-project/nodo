"""
Validation for the single-wallet Ergo configuration.

This is a *breaking* pre-production layout: the old ``reputation`` / ``payments`` root
blocks, the auxiliary/receiver wallet, and the ``PAYMENTS_RECEIVER_WALLET`` key (and its
historical ``PAYMENTS_RECIVER_WALLET`` typo) are gone. A config still carrying any of
those keys is rejected outright — there is no migration or fallback.
"""
from __future__ import annotations

import math
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Optional

from src.utils import integer_text
from src.utils.arch_guard import CANONICAL_ARCHITECTURES
from src.utils.ergo_units import erg_to_nanoerg, is_valid_ergo_address

# Keys that were removed. Their presence anywhere in the config means the file predates
# a breaking change and must be updated by hand.
REMOVED_KEYS = (
    # Single-wallet refactor.
    "AUXILIARY_MNEMONIC",
    "AUXILIAR_MNEMONIC",
    "PAYMENTS_RECEIVER_WALLET",
    "PAYMENTS_RECIVER_WALLET",
    # Bitcoin signs locally on `explorer` and `service`, so whether the config holds a
    # mnemonic now follows from BACKEND (`core` is the only one without). A stale `true`
    # said "put no key in this file"; ignoring it would mint one anyway and move where
    # this node is paid, so it is rejected and the operator decides.
    "WALLET_KEYS_EXTERNAL",
    # ERG-native pricing (docs/PRICING.md). The gas model is gone: prices are now per
    # resource, in ERG, under `pricing:`. Leaving a stale key silently in place would
    # keep a node quoting a price nobody charges, so they are rejected outright.
    "GAS_PER_ERG",
    "EXECUTION_COST",
    "EXECUTION_BENEFIT",
    "BUILD_COST",
    "MODIFY_RESOURCES_COST",
    "FREE_GAS_THRESHOLD",
    "FREE_TRIAL_GAS_AMOUNT",
    "DEFAULT_INITIAL_GAS_AMOUNT",
    "DEFAULT_INITIAL_GAS_AMOUNT_FACTOR",
    "USE_DEFAULT_INITIAL_GAS_AMOUNT_FACTOR",
    "TOTAL_REFILLED_DEPOSIT",
    "MIN_DEPOSIT_PEER",
    "INITIAL_PEER_DEPOSIT_FACTOR",
    "DEV_CLIENT_GAS_AMOUNT",
    "INIT_COST_CONFIGURATION_FACTOR",
    "MAINTENANCE_COST_CONFIGURATION_FACTOR",
    "TUNNEL_OPEN_COST",
    "TUNNEL_COST_PER_KB",
    "TUNNEL_GAS_CHARGE_INTERVAL_KB",
    "ALLOW_GAS_DEBT",
    "CLIENT_MIN_GAS_AMOUNT_TO_RESET_EXPIRATION_TIME",
    # Prices moved from ERG strings to whole MU, and the ERG rate to
    # ledgers.ergo.payments.MU_PER_NANOERG.
    "RAM_ERG_PER_GIB_HOUR",
    "CPU_ERG_PER_VCPU_HOUR",
    "DISK_ERG_PER_GIB_HOUR",
    "NET_ERG_PER_GIB",
    "BUILD_ERG",
    "TUNNEL_OPEN_ERG",
    "MODIFY_RESOURCES_ERG",
    "CREDIT_ERG_PER_NEW_CLIENT",
    "CLIENT_MIN_BALANCE_ERG_TO_RESET_EXPIRATION",
    # Which architectures the node executes is no longer declared, it is derived
    # from the host arch plus whatever `virtualizers.qemu` can emulate here
    # (src/utils/architectures.py). Keeping these would let a config claim a
    # capability the node does not have -- the exact failure they caused: true on
    # an x86_64 host sent an arm64 service into the CH build, which then died on a
    # guest kernel that was never installed.
    "ARM_SUPPORT",
    "X86_SUPPORT",
    # Donations became a share of *earnings* paid to a weighted list of wallets, so the
    # single wallet key is gone along with the split of the cold-wallet sweep that used
    # it. Leaving it in place would read as configured and donate nothing: the sweep no
    # longer looks at it, and with no cold wallet -- the default -- it never ran at all.
    "DONATION_WALLET",
)


class ConfigValidationError(ValueError):
    """Raised when the Ergo configuration is structurally invalid."""


BITCOIN_MIN_CONFIRMATIONS_KEY = "ledgers.bitcoin.payments.MIN_CONFIRMATIONS"
DONATION_MIN_CONFIRMATIONS_KEY = "DONATION_MIN_CONFIRMATIONS"
DEFAULT_INSTANCES_KEY = "service_networks.default_instances"
DESCRIPTOR_STORE_SIZE_KEY = "main.MAX_DESCRIPTOR_STORE_SIZE"

SERVICE_RECEIVE_SIZE_KEY = "main.MAX_SERVICE_RECEIVE_SIZE"
DEFAULT_MAX_SERVICE_RECEIVE_SIZE = 16 * 1024 * 1024 * 1024
# A copy of ``network_domain.KINDS``: the load of the config must not import the protos.
# tests/test_network_defaults.py checks that the two agree.
NETWORK_KINDS = ("all-addresses", "host-name", "celaut-instances", "proof-of-work")

# The largest ``min_confirmations`` a payer accepts from a payee. A Bitcoin block
# comes about every 10 minutes and a deposit token lives 6 hours
# (``contracts.bitcoin.interface.DEPOSIT_TOKEN_TTL``), so a payee that wants more than 36
# confirmations wants more than the token usually lives for: the payer would pay and the
# token would expire before the payer can tell the payee. The same limit as chatui.
# Here, and not in ``ledger_descriptors``, because the load of the config checks this
# node's own number against it and must not import the protos to do so.
MAX_PAYEE_MIN_CONFIRMATIONS = 36


def config_count(raw: Any, key: str, *, minimum: int,
                 maximum: Optional[int] = None) -> Optional[int]:
    """The whole number that ``config.yaml`` states for ``key``, or None when it is unset.

    YAML gives an integer for ``6`` and text for ``"6"``. An integer is taken as it is,
    but not ``true`` or ``false`` (a ``bool`` is an ``int`` in Python). Text is read with
    ``integer_text.integer_of``: ASCII digits only, no sign, no space, no ``_``, no
    leading zero. Any other value, or a number out of range, raises
    :class:`ConfigValidationError` with ``key`` and the value: the node does not start
    on a number it would have to guess.
    """
    if raw is None or raw == "":
        return None
    if isinstance(raw, bool):
        number = None
    elif isinstance(raw, int):
        number = raw
    else:
        number = integer_text.integer_of(raw)
    if number is None or number < minimum or (maximum is not None and number > maximum):
        bound = (f"from {minimum} to {maximum}" if maximum is not None
                 else f"of {minimum} or more")
        raise ConfigValidationError(
            f"{key} must be an integer {bound} in ASCII digits, got {raw!r}"
        )
    return number


def validate_descriptor_store_config(config: Dict[str, Any]) -> None:
    """``main.MAX_DESCRIPTOR_STORE_SIZE`` (#819): empty, or a number of bytes."""
    section = config.get("main")
    if isinstance(section, dict):
        config_count(section.get("MAX_DESCRIPTOR_STORE_SIZE"), DESCRIPTOR_STORE_SIZE_KEY,
                     minimum=0)


def validate_service_receive_config(config: Dict[str, Any]) -> None:
    """``main.MAX_SERVICE_RECEIVE_SIZE``: empty (the default), or a number of bytes."""
    section = config.get("main")
    if isinstance(section, dict):
        config_count(section.get("MAX_SERVICE_RECEIVE_SIZE"), SERVICE_RECEIVE_SIZE_KEY,
                     minimum=1)


def validate_min_confirmations_config(config: Dict[str, Any]) -> None:
    """Every number of confirmations that this node reads from ``config.yaml``.

    ``ledgers.bitcoin.payments.MIN_CONFIRMATIONS`` (1 to ``MAX_PAYEE_MIN_CONFIRMATIONS``,
    the number this node also declares to payers) and the
    ``DONATION_MIN_CONFIRMATIONS`` of each ledger (0 or more). Checked when the config
    is loaded, so that a wrong value stops the node at start and not in the middle of a
    payment. An unset key keeps its default.
    """
    ledgers = config.get("ledgers")
    if not isinstance(ledgers, dict):
        return
    for chain, block in ledgers.items():
        payments = block.get("payments") if isinstance(block, dict) else None
        if not isinstance(payments, dict):
            continue
        config_count(payments.get(DONATION_MIN_CONFIRMATIONS_KEY),
                     f"ledgers.{chain}.payments.{DONATION_MIN_CONFIRMATIONS_KEY}", minimum=0)
        if chain == "bitcoin":
            config_count(payments.get("MIN_CONFIRMATIONS"), BITCOIN_MIN_CONFIRMATIONS_KEY,
                         minimum=1, maximum=MAX_PAYEE_MIN_CONFIRMATIONS)


def _find_removed_keys(obj: Any, path: str = "") -> List[str]:
    found: List[str] = []
    if isinstance(obj, dict):
        for key, value in obj.items():
            here = f"{path}.{key}" if path else str(key)
            if key in REMOVED_KEYS:
                found.append(here)
            found.extend(_find_removed_keys(value, here))
    elif isinstance(obj, list):
        for i, item in enumerate(obj):
            found.extend(_find_removed_keys(item, f"{path}[{i}]"))
    return found


def _require_nonneg_nanoerg(block: Dict[str, Any], key: str, *, strictly_positive: bool) -> None:
    if key not in block:
        raise ConfigValidationError(f"Missing ledgers.ergo.payments.{key}")
    try:
        nano = erg_to_nanoerg(block[key])
    except ValueError as exc:
        raise ConfigValidationError(f"ledgers.ergo.payments.{key}: {exc}") from exc
    if strictly_positive and nano <= 0:
        raise ConfigValidationError(
            f"ledgers.ergo.payments.{key} must be a positive ERG amount, got {block[key]!r}"
        )


def _require_positive_int(block: Dict[str, Any], section: str, key: str) -> None:
    value = block.get(key)
    if value is None:
        raise ConfigValidationError(f"Missing ledgers.ergo.{section}.{key}")
    try:
        as_int = int(value)
    except (TypeError, ValueError) as exc:
        raise ConfigValidationError(
            f"ledgers.ergo.{section}.{key} must be an integer, got {value!r}"
        ) from exc
    if as_int <= 0:
        raise ConfigValidationError(
            f"ledgers.ergo.{section}.{key} must be positive, got {as_int}"
        )


def _require_whole_mu(block: Dict[str, Any], section: str, key: str) -> None:
    """A price is a whole, non-negative number of MU. Absent means 0 (free)."""
    if key not in block:
        return
    raw = block[key]
    try:
        value = Decimal(str(raw if raw not in (None, "") else 0).strip())
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ConfigValidationError(f"{section}.{key} must be a number, got {raw!r}") from exc
    if value < 0:
        raise ConfigValidationError(f"{section}.{key} must not be negative, got {value}")
    if value != value.to_integral_value():
        raise ConfigValidationError(
            f"{section}.{key} must be a whole number of MU, got {value}. Prices are in "
            "MU, the node's unit of account; there is nothing smaller to express."
        )


def _require_share(block: Dict[str, Any], section: str, key: str, *, strictly_positive: bool = False) -> None:
    """A share is a fraction in [0, 1] -- or (0, 1] when it divides something."""
    if key not in block:
        return
    try:
        value = float(block[key])
    except (TypeError, ValueError) as exc:
        raise ConfigValidationError(f"{section}.{key} must be a number, got {block[key]!r}") from exc
    low_ok = value > 0 if strictly_positive else value >= 0
    if not low_ok or value > 1:
        bound = "(0, 1]" if strictly_positive else "[0, 1]"
        raise ConfigValidationError(f"{section}.{key} must be a share in {bound}, got {value}")


def _require_nonneg_number(block: Dict[str, Any], section: str, key: str) -> None:
    """A quantity that cannot be negative. Absent means 0, which means "no ceiling"."""
    if key not in block:
        return
    try:
        value = float(block[key])
    except (TypeError, ValueError) as exc:
        raise ConfigValidationError(
            f"{section}.{key} must be a number, got {block[key]!r}"
        ) from exc
    if value < 0:
        raise ConfigValidationError(f"{section}.{key} must not be negative, got {value}")


def validate_instances_config(config: Dict[str, Any]) -> None:
    """Validate ``instances.STOP_GRACE_SECONDS`` (#645): a whole number, 0 or more.

    It is how long the node waits, after it writes a notice, before it stops the VM.
    A value that is not a whole number would be read as some other wait in each place that
    reads it, so it stops here. ``true`` and ``false`` are refused: YAML reads them as
    booleans, and ``True`` would be a wait of one second.
    """
    instances = config.get("instances")
    if instances is None:
        return
    if not isinstance(instances, dict):
        raise ConfigValidationError("Malformed 'instances' mapping.")
    if "STOP_GRACE_SECONDS" not in instances:
        return
    value = instances["STOP_GRACE_SECONDS"]
    if isinstance(value, bool) or not isinstance(value, int):
        raise ConfigValidationError(
            f"instances.STOP_GRACE_SECONDS must be a whole number of seconds, got {value!r}"
        )
    if value < 0:
        raise ConfigValidationError(
            f"instances.STOP_GRACE_SECONDS must be 0 or more, got {value}. "
            "0 turns the notice off."
        )


HOST_LIMIT_SHARE_KEYS = ("MAX_CPU_SHARE", "MAX_RAM_SHARE", "MAX_DISK_SHARE")
HOST_LIMIT_NET_KEYS = ("MAX_NET_GIB_PER_DAY", "MAX_NET_MIB_PER_SECOND")
ON_CLOSE_VALUES = ("refuse", "stop", "hibernate")


def validate_identity_config(config: Dict[str, Any]) -> None:
    """Validate `identity.SCHEME` and `identity.ACCEPT_SCHEMES`.

    A name with an error does not stop the node at start: each later call to verify a
    message then raises. So the two keys are checked at load.

    - `identity.SCHEME` is the scheme that this node signs with. It must be a scheme that
      this node can run: a name that it does not know stops the node, and so does
      `ml-dsa-87` when the installed `cryptography` has no ML-DSA.
    - `identity.ACCEPT_SCHEMES` is a list of names that this node verifies. Each name must
      be a name that the node knows. A known name that this node cannot run is allowed:
      the node leaves it out and writes a warning.
    """
    from src.identity import schemes

    identity = config.get("identity")
    if not isinstance(identity, dict):
        return

    scheme = identity.get("SCHEME")
    if scheme not in (None, ""):
        if not isinstance(scheme, str):
            raise ConfigValidationError("identity.SCHEME must be the name of a scheme.")
        try:
            schemes.get(scheme)
        except schemes.UnknownScheme as error:
            raise ConfigValidationError(f"identity.SCHEME: {error}") from None

    accept = identity.get("ACCEPT_SCHEMES")
    if accept not in (None, "", []):
        if not isinstance(accept, (str, list)) or (
                isinstance(accept, list) and not all(isinstance(item, str) for item in accept)):
            raise ConfigValidationError(
                "identity.ACCEPT_SCHEMES must be a list of names of schemes.")
        for name in schemes.names_of(accept):
            if name not in schemes.KNOWN_NAMES:
                raise ConfigValidationError(
                    f"identity.ACCEPT_SCHEMES: unknown signature scheme {name!r}. "
                    f"This node knows: {', '.join(schemes.KNOWN_NAMES)}.")


def validate_host_policy_config(config: Dict[str, Any]) -> None:
    """Validate `host_limits` and `activity_window`: how much of the host, and when.

    Both are refusal policies, and a malformed one fails in whichever direction the
    reader happens to guess -- a share that reads as 0 silently lifts a ceiling the
    operator set, and a window that does not parse leaves the node open all night. So
    they are checked here, at load, where the node can still say what is wrong instead
    of behaving as if nothing were.
    """
    limits = config.get("host_limits") or {}
    if not isinstance(limits, dict):
        raise ConfigValidationError("Malformed 'host_limits' mapping.")
    for key in HOST_LIMIT_SHARE_KEYS:
        _require_share(limits, "host_limits", key)
    for key in HOST_LIMIT_NET_KEYS:
        _require_nonneg_number(limits, "host_limits", key)

    window = config.get("activity_window") or {}
    if not isinstance(window, dict):
        raise ConfigValidationError("Malformed 'activity_window' mapping.")

    if "START" in window or "END" in window:
        raise ConfigValidationError(
            "activity_window.START / activity_window.END are gone: the schedule is now "
            "a list, activity_window.WINDOWS, so a node can be rented out over more than "
            "one stretch of the day (a night shift and a lunch break, say). Replace them "
            "with:\n"
            "  activity_window:\n"
            "    WINDOWS:\n"
            f"      - START: {window.get('START', '22:00')!r}\n"
            f"        END: {window.get('END', '06:00')!r}\n"
            "No migration is provided; update the config manually."
        )

    # Imported here rather than at module scope: this module is loaded from inside
    # ConfigManager.load_config, and activity_window builds a ConfigManager of its own.
    from src.utils.activity_window import parse_clock

    entries = window.get("WINDOWS") or []
    if not isinstance(entries, list):
        raise ConfigValidationError(
            f"activity_window.WINDOWS must be a list of {{START, END}} entries, got "
            f"{entries!r}"
        )
    for index, entry in enumerate(entries):
        where = f"activity_window.WINDOWS[{index}]"
        if not isinstance(entry, dict):
            raise ConfigValidationError(f"{where} must be a {{START, END}} mapping, got {entry!r}")
        for key in ("START", "END"):
            if key not in entry:
                raise ConfigValidationError(f"{where} is missing {key}")
            raw = entry[key]
            if parse_clock(str(raw).strip() if raw is not None else "") is None:
                raise ConfigValidationError(
                    f"{where}.{key} must be a time of day as HH:MM, got {raw!r}. "
                    "Midnight is 00:00; a window that ends before it starts wraps around it."
                )

    if "FORCE_ACTUAL_ON_CLOSE_POLICY" in window and not isinstance(
            window["FORCE_ACTUAL_ON_CLOSE_POLICY"], bool):
        raise ConfigValidationError(
            "activity_window.FORCE_ACTUAL_ON_CLOSE_POLICY must be true or false, "
            f"got {window['FORCE_ACTUAL_ON_CLOSE_POLICY']!r}"
        )

    if "ON_CLOSE" in window:
        on_close = str(window["ON_CLOSE"] or "").strip().lower()
        if on_close not in ON_CLOSE_VALUES:
            raise ConfigValidationError(
                f"activity_window.ON_CLOSE must be one of {ON_CLOSE_VALUES}, "
                f"got {window['ON_CLOSE']!r}"
            )


def validate_benchmark_config(config: Dict[str, Any]) -> None:
    """Validate ``benchmark.BY_ARCH``: this node's per-core scores, per architecture.

    Absent is valid and means nothing is measured: every requirement is then logged
    rather than enforced, which is how a node without the block has always behaved.

    A malformed entry raises. These are the numbers admission refuses a service on, and
    the two ways of "handling" a score nobody can read are reading it as 0 (refusing
    every service that asks for anything) or ignoring it (admitting work the node cannot
    do). Each value is a non-negative integer, or ``-1`` for "not measured", which is
    what the benchmark core service fills in at startup. An unknown architecture or key
    raises too -- ``amd64`` for ``linux/amd64`` or a misspelt primitive would otherwise be
    a score the operator believes is in force and never is.
    """
    from src.utils.benchmark import REMOVED_KEYS, SCORE_KEYS, UNMEASURED

    section = config.get("benchmark")
    if section is None:
        return
    if not isinstance(section, dict):
        raise ConfigValidationError("Malformed 'benchmark' mapping: expected a BY_ARCH block.")
    for key in section:
        if key != "BY_ARCH":
            raise ConfigValidationError(
                f"benchmark.{key} is not a setting. Scores go under benchmark.BY_ARCH.<arch>."
            )
    block = section.get("BY_ARCH")
    if block is None:
        return
    if not isinstance(block, dict):
        raise ConfigValidationError(
            "Malformed 'benchmark.BY_ARCH' mapping: expected one block per architecture, "
            f"got {type(block).__name__}."
        )
    for arch, entry in block.items():
        if arch not in CANONICAL_ARCHITECTURES:
            raise ConfigValidationError(
                f"benchmark.BY_ARCH.{arch} is not an architecture this node knows. Use a "
                f"canonical tag: {', '.join(CANONICAL_ARCHITECTURES)}."
            )
        if entry is None:
            continue
        if not isinstance(entry, dict):
            raise ConfigValidationError(
                f"Malformed 'benchmark.BY_ARCH.{arch}' mapping: expected score keys, got "
                f"{type(entry).__name__}."
            )
        for key, value in entry.items():
            if key in REMOVED_KEYS:
                raise ConfigValidationError(
                    f"benchmark.BY_ARCH.{arch}.{key} no longer exists: {REMOVED_KEYS[key]}."
                )
            if key not in SCORE_KEYS:
                raise ConfigValidationError(
                    f"benchmark.BY_ARCH.{arch}.{key} is not a benchmark this node knows. "
                    f"Known: {', '.join(SCORE_KEYS)}."
                )
            if isinstance(value, bool) or not isinstance(value, int) or value < UNMEASURED:
                raise ConfigValidationError(
                    f"benchmark.BY_ARCH.{arch}.{key} must be a non-negative integer (per "
                    f"core, per second), or {UNMEASURED} for not measured; got {value!r}."
                )


PRICE_KEYS = (
    "RAM_MU_PER_GIB_HOUR",
    "CPU_MU_PER_VCPU_HOUR",
    "DISK_MU_PER_GIB_HOUR",
    "KEPT_STATE_MU_PER_GIB_HOUR",
    "NET_MU_PER_GIB",
    "BUILD_MU",
    "TUNNEL_OPEN_MU",
    "MODIFY_RESOURCES_MU",
    "STATEMENT_QUERY_MU",
    "STATEMENT_ROW_MU",
)


def validate_pricing_config(config: Dict[str, Any], *, warn=None) -> None:
    """Validate the pricing / free-tier / display / deposit blocks (docs/PRICING.md).

    Prices are money: a malformed one must stop the node rather than be coerced into
    something plausible. A node that silently reads a broken price as 0 gives its
    resources away, and one that reads it as huge refuses every client.

    ``warn`` receives non-fatal findings (a callable taking one string).
    """
    pricing = config.get("pricing") or {}
    if not isinstance(pricing, dict):
        raise ConfigValidationError("Malformed 'pricing' mapping.")
    for key in PRICE_KEYS:
        _require_whole_mu(pricing, "pricing", key)
    _validate_pricing_by_arch(pricing)

    if "SCARCITY_MAX_MULTIPLIER" in pricing:
        try:
            multiplier = int(pricing["SCARCITY_MAX_MULTIPLIER"])
        except (TypeError, ValueError) as exc:
            raise ConfigValidationError(
                f"pricing.SCARCITY_MAX_MULTIPLIER must be an integer, got {pricing['SCARCITY_MAX_MULTIPLIER']!r}"
            ) from exc
        if multiplier < 1:
            raise ConfigValidationError(
                f"pricing.SCARCITY_MAX_MULTIPLIER must be at least 1 (1 = no surcharge), got {multiplier}"
            )
    if "SCARCITY_CURVE" in pricing:
        try:
            curve = float(pricing["SCARCITY_CURVE"])
        except (TypeError, ValueError) as exc:
            raise ConfigValidationError(
                f"pricing.SCARCITY_CURVE must be a number, got {pricing['SCARCITY_CURVE']!r}"
            ) from exc
        from src.utils.monetary import scarcity_curve_problem
        problem = scarcity_curve_problem(curve)
        if problem:
            raise ConfigValidationError(problem)

    _validate_price_bound(pricing)

    free = config.get("free_tier") or {}
    if not isinstance(free, dict):
        raise ConfigValidationError("Malformed 'free_tier' mapping.")
    _require_whole_mu(free, "free_tier", "CREDIT_MU_PER_NEW_CLIENT")
    _require_share(free, "free_tier", "FREE_WHILE_SCARCITY_BELOW")
    if "MAX_WORK_FREE_CLIENTS_PER_DIFFICULTY" in free:
        raw_free_clients = free["MAX_WORK_FREE_CLIENTS_PER_DIFFICULTY"]
        try:
            free_clients = int(raw_free_clients)
        except (TypeError, ValueError) as exc:
            raise ConfigValidationError(
                "free_tier.MAX_WORK_FREE_CLIENTS_PER_DIFFICULTY must be an integer, got "
                f"{raw_free_clients!r}"
            ) from exc
        # It is the size of a difficulty step, and the difficulty is a division by it,
        # so 0 is not "unlimited" -- it has no meaning at all. An operator who wants
        # every client to be free sets no proof of work by leaving the node's client
        # count below one step, not by zeroing the step.
        if free_clients <= 0:
            raise ConfigValidationError(
                "free_tier.MAX_WORK_FREE_CLIENTS_PER_DIFFICULTY must be positive, got "
                f"{free_clients}. It is how many clients fit in one difficulty level."
            )

    deposits = config.get("deposits") or {}
    if not isinstance(deposits, dict):
        raise ConfigValidationError("Malformed 'deposits' mapping.")
    # Both divide a deposit, so neither may be zero.
    _require_share(deposits, "deposits", "MAX_FEE_OVERHEAD", strictly_positive=True)
    _require_share(deposits, "deposits", "REFILL_BELOW", strictly_positive=True)
    # Removed (#636, 9): EstimatedCost.cost has no balance any more, and a start with
    # no initial_mu is funded for a number of maintenance periods. A config that still
    # sets the hours would silently fund a different runtime.
    if "INITIAL_RUNTIME_HOURS" in deposits:
        raise ConfigValidationError(
            "deposits.INITIAL_RUNTIME_HOURS was removed (#636). Use "
            "deposits.DEFAULT_INITIAL_PERIODS: the number of maintenance periods "
            "(MANAGER_ITERATION_TIME) that the default balance funds. 1.0 hour at a 10 s "
            "period is 360."
        )
    if "DEFAULT_INITIAL_PERIODS" in deposits:
        periods = deposits["DEFAULT_INITIAL_PERIODS"]
        if isinstance(periods, bool) or not isinstance(periods, int):
            raise ConfigValidationError(
                f"deposits.DEFAULT_INITIAL_PERIODS must be a whole number, got {periods!r}"
            )
        if periods < 1:
            raise ConfigValidationError(
                f"deposits.DEFAULT_INITIAL_PERIODS must be at least 1, got {periods}. The "
                "default balance funds at least one maintenance period."
            )

    rate = _validate_payment_rate(config)
    _validate_display_unit(config, rate)
    _warn_if_charges_cannot_settle(pricing, rate, warn)


def _validate_payment_rate(config: Dict[str, Any]) -> Decimal:
    """``MU_PER_NANOERG``: what the node's unit of account is worth on this ledger."""
    payments = (((config.get("ledgers") or {}).get("ergo") or {}).get("payments") or {})
    raw = payments.get("MU_PER_NANOERG", 1)
    try:
        rate = Decimal(str(raw if raw not in (None, "") else 1).strip())
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ConfigValidationError(
            f"ledgers.ergo.payments.MU_PER_NANOERG must be a number, got {raw!r}"
        ) from exc
    if rate <= 0:
        raise ConfigValidationError(
            f"ledgers.ergo.payments.MU_PER_NANOERG must be positive, got {rate}"
        )
    if rate != rate.to_integral_value():
        raise ConfigValidationError(
            f"ledgers.ergo.payments.MU_PER_NANOERG={rate} is not a whole number of MU per "
            "nanoERG. Peers are told it as is (ContractRate.mu_per_unit, an integer)."
        )
    return rate


def _validate_display_unit(config: Dict[str, Any], rate: Decimal) -> None:
    """``ui.DISPLAY_UNIT`` is presentational, but a broken one breaks every command."""
    ui = config.get("ui") or {}
    if not isinstance(ui, dict):
        raise ConfigValidationError("Malformed 'ui' mapping.")
    name = str(ui.get("DISPLAY_UNIT", "mu") or "mu").strip().lower()
    if name in ("erg", "mu"):
        return

    declared = (ui.get("UNITS") or {}).get(name)
    if not isinstance(declared, dict) or not declared:
        raise ConfigValidationError(
            f"ui.DISPLAY_UNIT is {name!r}, which is neither built in ('erg', 'mu') nor "
            f"declared under ui.UNITS.{name}."
        )
    try:
        unit_rate = Decimal(str(declared.get("MU_PER_UNIT", 0)).strip())
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ConfigValidationError(
            f"ui.UNITS.{name}.MU_PER_UNIT must be a number, got {declared.get('MU_PER_UNIT')!r}"
        ) from exc
    if unit_rate <= 0:
        raise ConfigValidationError(f"ui.UNITS.{name}.MU_PER_UNIT must be positive, got {unit_rate}")
    if "DECIMALS" in declared:
        try:
            decimals = int(declared["DECIMALS"])
        except (TypeError, ValueError) as exc:
            raise ConfigValidationError(
                f"ui.UNITS.{name}.DECIMALS must be an integer, got {declared['DECIMALS']!r}"
            ) from exc
        if decimals < 0:
            raise ConfigValidationError(f"ui.UNITS.{name}.DECIMALS must not be negative, got {decimals}")


# Prices that may be set per architecture. Only memory: it is the one resource whose
# real cost to the node depends on the guest's arch (the guest kernel reserve the node
# absorbs, which differs per arch). Adding a key here is all it takes to extend the
# set -- `monetary._prices_by_arch` reads any key by name.
PER_ARCH_PRICE_KEYS = (
    "RAM_MU_PER_GIB_HOUR",
)



def _validate_price_bound(pricing: dict) -> None:
    """The price bound of the quotes (#636). Invalid values refuse to load.

    ``PRICE_BOUNDED`` is a boolean. ``PRICE_VOLATILITY`` (``v``; absent or null: computed),
    ``PRICE_VOLATILITY_PERIOD_HOURS`` (``T``; 0 is one period for the whole life) and
    ``PRICE_VOLATILITY_MIN`` are finite and at least 0, and
    ``PRICE_VOLATILITY_WINDOW_HOURS`` is finite and more than 0. The old
    ``MAX_PRICE_VOLATILITY`` is refused: it was a ratio, and ``PRICE_VOLATILITY`` is a
    relative rise, so a value kept by mistake would mean something else.
    """
    if "MAX_PRICE_VOLATILITY" in pricing:
        raise ConfigValidationError(
            "pricing.MAX_PRICE_VOLATILITY was removed (#636). Use pricing.PRICE_BOUNDED, "
            "pricing.PRICE_VOLATILITY (a relative rise per period: 0.10 is 10 %) and "
            "pricing.PRICE_VOLATILITY_PERIOD_HOURS. MAX_PRICE_VOLATILITY: 2.0 is "
            "PRICE_VOLATILITY: 1.0 with PRICE_VOLATILITY_PERIOD_HOURS: 0."
        )
    if "PRICE_BOUNDED" in pricing and not isinstance(pricing["PRICE_BOUNDED"], bool):
        raise ConfigValidationError(
            f"pricing.PRICE_BOUNDED must be true or false, got {pricing['PRICE_BOUNDED']!r}"
        )
    for key, strictly in (("PRICE_VOLATILITY", False), ("PRICE_VOLATILITY_PERIOD_HOURS", False),
                          ("PRICE_VOLATILITY_WINDOW_HOURS", True), ("PRICE_VOLATILITY_MIN", False)):
        if key not in pricing:
            continue
        raw = pricing[key]
        if raw is None and key == "PRICE_VOLATILITY":
            continue
        try:
            if isinstance(raw, bool):
                raise TypeError("a boolean is not a number")
            value = float(raw)
        except (TypeError, ValueError) as exc:
            raise ConfigValidationError(f"pricing.{key} must be a number, got {raw!r}") from exc
        if not math.isfinite(value) or value < 0 or (strictly and value == 0):
            relation = "more than 0" if strictly else "at least 0"
            raise ConfigValidationError(
                f"pricing.{key} must be a finite number {relation}, got {raw!r}"
            )


def _validate_pricing_by_arch(pricing: Dict[str, Any]) -> None:
    """Validate ``pricing.BY_ARCH``: per-architecture price overrides.

    Absent is valid and means every arch pays the scalar prices, so a config that never
    mentions the block needs no change.

    A malformed entry raises, exactly as a malformed scalar price does. A price nobody
    can read is a configuration error, and the two ways of "handling" one are giving
    the node's memory away (read as 0) or refusing every client (read as huge).
    An unrecognised arch tag raises too: it is silently dead config otherwise, and the
    operator who wrote `amd64` instead of `linux/amd64` believes they have set a price
    that never applies to anything. The tags come from
    :data:`src.utils.arch_guard.CANONICAL_ARCHITECTURES`, which is the node's whole
    vocabulary of architectures rather than what this host happens to be able to boot
    -- see there for why validation must not depend on the latter.
    """
    block = pricing.get("BY_ARCH")
    if block is None:
        return
    if not isinstance(block, dict):
        raise ConfigValidationError(
            "Malformed 'pricing.BY_ARCH' mapping: expected one block per architecture, "
            f"got {type(block).__name__}."
        )

    for arch, entry in block.items():
        if arch not in CANONICAL_ARCHITECTURES:
            raise ConfigValidationError(
                f"pricing.BY_ARCH.{arch} is not an architecture this node knows. Use a "
                f"canonical tag: {', '.join(CANONICAL_ARCHITECTURES)}."
            )
        if not isinstance(entry, dict):
            raise ConfigValidationError(
                f"Malformed 'pricing.BY_ARCH.{arch}' mapping: expected price keys, got "
                f"{type(entry).__name__}."
            )
        for key in entry:
            if key not in PER_ARCH_PRICE_KEYS:
                raise ConfigValidationError(
                    f"pricing.BY_ARCH.{arch}.{key} cannot be set per architecture. Only "
                    f"{', '.join(PER_ARCH_PRICE_KEYS)} can: the node hands a guest the "
                    "vCPUs and the image it asked for whatever architecture it is, so "
                    "only memory has a per-arch cost to recover."
                )
            _require_whole_mu(entry, f"pricing.BY_ARCH.{arch}", key)


def _warn_if_charges_cannot_settle(pricing: Dict[str, Any], rate: Decimal, warn) -> None:
    """Do prices and Ergo's rate still live on the same scale?

    This is the failure the gas model actually shipped with: charges of order 1e2 and a
    conversion factor of 1e58, so every real charge became zero on-chain and nothing
    could ever be settled. Configuring prices (MU) and the rate (MU per base unit)
    separately makes it reachable again, so it is checked rather than assumed.

    Ergo's, and only Ergo's. This once carried a `rate_key`/`unit` pair so it could be
    asked of each registered payment system, and no caller ever passed one: Bitcoin
    cannot answer it. On-chain Bitcoin does not settle a single GiB-hour by design, so
    the check fires on a correctly configured node -- see `_warn_if_the_two_rates_-
    disagree`, which is what asks the scale question of Bitcoin instead, and which needs
    no per-charge arithmetic at all. The parameters are gone rather than left dead so
    the signature stops promising a second caller that is not coming.

    A warning, not an error: a node may legitimately price everything at zero, and an
    operator mid-edit should not be locked out of their own config.
    """
    if warn is None:
        return
    reference = pricing.get("RAM_MU_PER_GIB_HOUR", 0)
    try:
        reference_mu = Decimal(str(reference if reference not in (None, "") else 0))
    except (InvalidOperation, ValueError, TypeError):
        return
    if reference_mu <= 0 or rate <= 0:
        return
    if reference_mu / rate < 1:
        warn(
            f"pricing.RAM_MU_PER_GIB_HOUR={reference_mu} MU is worth less than one "
            f"nanoERG at ledgers.ergo.payments.MU_PER_NANOERG={rate}, so an hour of a "
            "GiB of memory settles as nothing on-chain. Raise the prices or lower the "
            "rate; see docs/PRICING.md."
        )


def _validate_ergo_assets(payments: Dict[str, Any], *, config: Dict[str, Any], warn):
    """``ledgers.ergo.payments.ASSETS``: the tokens this node accepts, if any.

    The rules themselves live in the contract's own rate module and are *called* from
    here rather than restated: a rule enforced at startup but not when the list is read
    gives a config the node boots on and then refuses to settle through, and one
    enforced only when reading surfaces as a payment failure instead of a startup error.

    Refused rather than warned about, unlike the scale checks below: a mistyped token id
    or a duplicated display unit is not a judgement call, and a node that started with
    one would advertise a payment method it cannot honour.
    """
    # Imported here, not at module scope: this module is reached from `utils.config`
    # while it loads, and the rate module reads config through it.
    from src.payment_system.contracts.ergo import rate as ergo_rate

    raw = payments.get("ASSETS") or []
    try:
        assets = ergo_rate.parse_assets(raw)
    except ValueError as exc:
        raise ConfigValidationError(str(exc)) from exc

    declared_units = (config.get("ui") or {}).get("UNITS") or {}
    for asset, entry in zip(assets, raw):
        where = f"ledgers.ergo.payments.ASSETS[{asset.symbol}]"
        if asset.unit_name in declared_units:
            # `monetary.display_unit` prefers what a payment contract contributes, so
            # the operator's own block would be silently ignored rather than clash.
            raise ConfigValidationError(
                f"{where}.UNIT_NAME={asset.unit_name!r} is also declared under "
                f"ui.UNITS.{asset.unit_name}. A unit name has to say which money it is, "
                "so rename one -- the asset's would win, and the hand-declared block "
                "would be read by nobody."
            )
        # Amounts in whole units of the asset, the same decimal-string shape as ERG's.
        # A limit finer than the asset's own decimals cannot be expressed in it at all,
        # and reading as zero would silently sweep or donate everything.
        for key in ("HOT_WALLET_LIMITS", "COLD_WALLET_MIN_TRANSFER",
                    "DONATION_MIN_TRANSFER"):
            if entry.get(key) in (None, ""):
                continue
            try:
                ergo_rate.whole_to_base_units(entry.get(key), asset,
                                              what=f"{where}.{key}")
            except ValueError as exc:
                raise ConfigValidationError(str(exc)) from exc
        # Per method, for the same reason the ledger has its own: what is right for a
        # chain's native unit is absurd for a token priced far from it.
        _require_share(entry, where, "MAX_FEE_OVERHEAD", strictly_positive=True)
        _require_share(entry, where, "DONATION_PERCENTAGE")

    if assets and warn is not None:
        _warn_if_asset_rates_are_implausible(payments, assets, warn)
    return assets


def _warn_if_asset_rates_are_implausible(payments: Dict[str, Any], assets, warn) -> None:
    """Are an asset's rate and ERG's on the same scale?

    ``MU_PER_NANOERG`` and an asset's ``MU_PER_UNIT`` are each "MU per base unit", so
    their ratio *is* this node's opinion about what the token is worth in ERG -- no
    price feed needed. And the two have to be coherent whether or not the operator
    prices anything in ERG, because a token method's fee floor is denominated in ERG
    while its minimum output is in the token: deposit sizing is wrong by exactly the
    ratio between them (#342 4.4).

    A warning rather than an error, like every other scale check here: an operator may
    be mid-edit, and a token really can be worth very little.
    """
    raw = payments.get("MU_PER_NANOERG", 1)
    try:
        mu_per_nanoerg = Decimal(str(raw if raw not in (None, "") else 1).strip())
    except (InvalidOperation, ValueError, TypeError):
        return
    if mu_per_nanoerg <= 0:
        return

    for asset in assets:
        where = f"ledgers.ergo.payments.ASSETS[{asset.symbol}]"
        # value(whole token)/value(ERG), from the two rates alone.
        implied = (asset.mu_per_base_unit * (Decimal(10) ** asset.decimals)) / (
            mu_per_nanoerg * Decimal(1_000_000_000)
        )
        if implied <= 0:
            continue
        if implied < Decimal("0.000000001"):
            warn(
                f"{where}.MU_PER_UNIT={asset.mu_per_base_unit} and "
                f"ledgers.ergo.payments.MU_PER_NANOERG={mu_per_nanoerg} together say "
                f"one whole {asset.symbol} is worth {implied} ERG -- less than a single "
                "nanoERG, so nothing priced in it can settle. One of the two rates is "
                "probably out by a power of ten; see docs/PRICING.md."
            )
        elif implied > Decimal(1_000_000):
            warn(
                f"{where}.MU_PER_UNIT={asset.mu_per_base_unit} and "
                f"ledgers.ergo.payments.MU_PER_NANOERG={mu_per_nanoerg} together say "
                f"one whole {asset.symbol} is worth {implied} ERG, which is not a market "
                "anyone trades in. Check DECIMALS and MU_PER_UNIT: MU_PER_UNIT is MU "
                "per BASE unit, not per whole unit."
            )


def _validate_wallet_list(
    payments: Dict[str, Any], key: str, *, ledger: str, network: str, address_check=None
) -> List[Dict[str, Any]]:
    """One donation wallet list: addresses valid for the chain, weights non-negative.

    Returns the entries, so the caller can tell an empty list from a populated one.
    """
    entries = payments.get(key)
    if entries in (None, ""):
        return []
    where = f"ledgers.{ledger}.payments.{key}"
    if not isinstance(entries, list):
        raise ConfigValidationError(
            f"{where} must be a list of {{address, weight}} entries, got {entries!r}"
        )

    seen: Dict[str, int] = {}
    total = Decimal(0)
    for index, entry in enumerate(entries):
        at = f"{where}[{index}]"
        if not isinstance(entry, dict):
            raise ConfigValidationError(f"{at} must be an {{address, weight}} mapping, got {entry!r}")
        address = str(entry.get("address") or "").strip()
        if not address:
            raise ConfigValidationError(f"{at} has no address.")
        valid = address_check or is_valid_ergo_address
        if not valid(address, network=network):
            raise ConfigValidationError(
                f"{at}.address is not a valid {ledger.capitalize()} address: {address!r}"
            )
        if address in seen:
            # Two rows for one address would double its weight without looking like it.
            raise ConfigValidationError(
                f"{at}.address duplicates {where}[{seen[address]}]: {address!r}. "
                "Give the address one entry with the weight you mean."
            )
        seen[address] = index
        try:
            weight = Decimal(str(entry.get("weight", 0)).strip())
        except (InvalidOperation, ValueError, TypeError) as exc:
            raise ConfigValidationError(
                f"{at}.weight must be a number, got {entry.get('weight')!r}"
            ) from exc
        if not weight.is_finite() or weight < 0:
            raise ConfigValidationError(f"{at}.weight must not be negative, got {weight}")
        total += weight

    if entries and total <= 0:
        # Not the same thing as an empty list, and worth saying so: weights are
        # normalised, so a total of zero has nothing to normalise by and the list pays
        # (or counts) nobody -- while looking configured.
        raise ConfigValidationError(
            f"{where} has entries whose weights are all zero, so it splits nothing. "
            "Remove the list to mean 'none', or give at least one entry a weight."
        )
    return entries


def validate_donation_config(
    payments: Dict[str, Any], *, ledger: str = "ergo", network: str = "mainnet", warn=None,
    address_check=None,
) -> None:
    """Validate one ledger's donation block: the share, the two lists, the floors.

    ``address_check`` is the chain's own address validator, because an address only
    means anything on its own chain -- a Bitcoin donation wallet checked against Ergo's
    base58 rules would be refused for the wrong reason, or worse, accepted.
    """
    _require_share(payments, f"ledgers.{ledger}.payments", "DONATION_PERCENTAGE")
    if "DONATION_MIN_TRANSFER" in payments and address_check is None:
        # Ergo's amounts are ERG decimal strings; another ledger's are checked by its
        # own caller, in its own units.
        _require_nonneg_nanoerg(payments, "DONATION_MIN_TRANSFER", strictly_positive=False)
    config_count(payments.get(DONATION_MIN_CONFIRMATIONS_KEY),
                 f"ledgers.{ledger}.payments.{DONATION_MIN_CONFIRMATIONS_KEY}", minimum=0)

    pay = _validate_wallet_list(payments, "DONATION_WALLETS", ledger=ledger,
                                network=network, address_check=address_check)
    _validate_wallet_list(payments, "DONATION_CREDIT_WALLETS", ledger=ledger,
                          network=network, address_check=address_check)

    if warn is None:
        return
    try:
        share = Decimal(str(payments.get("DONATION_PERCENTAGE", 0) or 0).strip())
    except (InvalidOperation, ValueError, TypeError):
        return
    if share > 0 and not pay:
        # A warning rather than an error: the node runs, it just donates nothing. It is
        # worth being loud about because the config reads as though it does.
        warn(
            f"ledgers.{ledger}.payments.DONATION_PERCENTAGE is {share} but "
            "DONATION_WALLETS is empty, so nothing is accrued and nothing will ever be "
            "donated. Add a wallet, or set the percentage to 0 to say so on purpose."
        )


# Every parameter of the peer-selection formula, and what it may be.
#
# The weights must not be negative, and that is a design constraint rather than a
# sanity check: a negative donation weight would turn the count list into a punishment
# mechanism, and punishing peers for not donating is exactly what would make patching
# donations out of a node rational.
BALANCER_NONNEG = (
    "SOCIALIZATION_FACTOR", "DONATION_WEIGHT", "LOCAL_BIAS", "COST_AVERAGE_VARIATION",
    "ONCHAIN_REPUTATION_WEIGHT", "OFFCHAIN_REPUTATION_WEIGHT", "OFFCHAIN_SUBJECT_VOICE_CAP",
)
# Scores of a descriptor claim (#758). A score is below 1, so 1 or more never passes.
BALANCER_CLAIM_SCORES = ("DESCRIPTOR_CLAIM_ENTER_SCORE", "DESCRIPTOR_CLAIM_LEAVE_SCORE")
BALANCER_POSITIVE = (
    "REPUTATION_HALF_CREDIT", "DONATION_HALF_CREDIT", "DONATION_AGE_SCALE",
    "ONCHAIN_REPUTATION_HALF_CREDIT", "ONCHAIN_PUBLISHER_CAP", "OFFCHAIN_REPUTATION_PRIOR",
)


def validate_default_instances(mapping: Any) -> None:
    """Validate ``service_networks.default_instances``: ``{kind: {name: URI or URIs}}``.

    The kind comes first, because two networks of different kinds can have one name. An
    entry of one URI that is not valid does not stop the node: the resolver ignores it."""
    if mapping is None:
        return
    form = (f"{DEFAULT_INSTANCES_KEY} must give the kind of network first, then the name, then "
            f"the URIs, for example {{celaut-instances: {{my-domain: [\"tcp://192.168.1.60:1234\"]}}}}. "
            f"The kinds are {', '.join(NETWORK_KINDS)}.")
    if not isinstance(mapping, dict):
        raise ConfigValidationError(f"{form} The value is not a mapping.")
    for kind, names in mapping.items():
        if kind not in NETWORK_KINDS:
            raise ConfigValidationError(f"{form} {kind!r} is not a kind.")
        if names is not None and not isinstance(names, dict):
            raise ConfigValidationError(f"{form} The value of {kind!r} is not a mapping of names.")


def validate_service_networks_config(config: Dict[str, Any]) -> None:
    """Validate the seeds of the ``service_networks`` section. A missing key means no seeds.

    ``network_policy`` reads the lists of the section, and reports their errors."""
    section = config.get("service_networks")
    if isinstance(section, dict):
        validate_default_instances(section.get("default_instances"))


def validate_routing_config(config: Dict[str, Any]) -> None:
    """Validate the ``routing`` section. A missing section or key means the defaults."""
    routing = config.get("routing")
    if routing is None:
        return
    if not isinstance(routing, dict):
        raise ConfigValidationError("routing must be a mapping.")
    hidden = routing.get("HIDDEN", False)
    if not isinstance(hidden, bool):
        raise ConfigValidationError(f"routing.HIDDEN must be true or false, not {hidden!r}.")
    tor = routing.get("tor")
    if tor is None:
        tor = {}
    if not isinstance(tor, dict):
        raise ConfigValidationError("routing.tor must be a mapping.")
    for key in ("ENABLED", "ANNOUNCE", "LEDGER_VIA_TOR"):
        value = tor.get(key, "auto")
        if not isinstance(value, bool) and value != "auto":
            raise ConfigValidationError(
                f"routing.tor.{key} must be true, false or auto, not {value!r}."
            )
    binary = tor.get("BINARY", "")
    if binary is not None and not isinstance(binary, str):
        raise ConfigValidationError("routing.tor.BINARY must be a path or empty.")
    for key, default in (("CLEARNET_VIA_EXIT", False), ("SERVICE_EGRESS", True)):
        value = tor.get(key, default)
        if not isinstance(value, bool):
            raise ConfigValidationError(f"routing.tor.{key} must be true or false, not {value!r}.")

    from src.routing.addresses import parse_local_networks

    try:
        parse_local_networks(routing.get("LOCAL_NETWORKS", []))
    except ValueError as e:
        raise ConfigValidationError(str(e)) from None

    if not hidden:
        return
    # Each of these would put the IP address in the announcement, or leave the node
    # with no way to be reached, so hidden mode refuses to start on them.
    if tor.get("ENABLED", "auto") is False:
        raise ConfigValidationError("routing.HIDDEN needs routing.tor.ENABLED to be true or auto.")
    if tor.get("ANNOUNCE", "auto") is False:
        raise ConfigValidationError(
            "routing.HIDDEN needs an onion address to announce: routing.tor.ANNOUNCE must not be false."
        )
    network = config.get("network") if isinstance(config.get("network"), dict) else {}
    if str(network.get("PUBLIC_IP") or "").strip():
        raise ConfigValidationError(
            "routing.HIDDEN conflicts with network.PUBLIC_IP: that address would be announced."
        )
    if network.get("ANNOUNCE_PRIVATE_ADDRESSES"):
        raise ConfigValidationError(
            "routing.HIDDEN conflicts with network.ANNOUNCE_PRIVATE_ADDRESSES."
        )


def validate_balancers_config(config: Dict[str, Any], *, warn=None) -> None:
    """Validate the ``balancers:`` block: the shape of the peer-selection formula.

    Absent keys are fine -- each has a default in code, and a node that never edits
    this section gets today's behaviour. What is refused is a value that would make the
    formula meaningless: a negative weight, or a half-credit of zero (which divides).

    ``warn`` receives non-fatal findings (a callable taking one string) -- notably the
    exchange rate between burning an ERG and donating one, which is a policy rather than
    a mistake.
    """
    balancers = config.get("balancers")
    if balancers in (None, ""):
        return
    if not isinstance(balancers, dict):
        raise ConfigValidationError(f"'balancers' must be a mapping, got {balancers!r}")

    for key in BALANCER_NONNEG:
        _require_nonneg_number(balancers, "balancers", key)
    for key in BALANCER_POSITIVE:
        if key not in balancers:
            continue
        raw = balancers[key]
        try:
            value = Decimal(str(raw).strip())
        except (InvalidOperation, ValueError, TypeError) as exc:
            raise ConfigValidationError(
                f"balancers.{key} must be a number, got {raw!r}"
            ) from exc
        if not value.is_finite() or value <= 0:
            raise ConfigValidationError(
                f"balancers.{key} must be positive, got {raw!r}: it is the point at "
                "which half the weight is earned, and the formula divides by it."
            )

    _validate_claim_scores(balancers)

    _warn_if_burning_is_the_better_buy(balancers, warn)


def _validate_claim_scores(balancers: Dict[str, Any]) -> None:
    """The two scores of a descriptor claim are in [0, 1). The leave score is not above
    the enter score: if it is, a claim could enter and leave on the same tick."""
    values = {}
    for key in BALANCER_CLAIM_SCORES:
        if key not in balancers:
            continue
        raw = balancers[key]
        try:
            value = float(raw)
        except (TypeError, ValueError) as exc:
            raise ConfigValidationError(
                f"balancers.{key} must be a number, got {raw!r}"
            ) from exc
        if not 0 <= value < 1:
            raise ConfigValidationError(
                f"balancers.{key} must be at least 0 and below 1, got {raw!r}: it is a "
                "score, and a score is below 1."
            )
        values[key] = value
    enter = values.get("DESCRIPTOR_CLAIM_ENTER_SCORE")
    leave = values.get("DESCRIPTOR_CLAIM_LEAVE_SCORE")
    if enter is not None and leave is not None and leave > enter:
        raise ConfigValidationError(
            "balancers.DESCRIPTOR_CLAIM_LEAVE_SCORE must not be above "
            f"balancers.DESCRIPTOR_CLAIM_ENTER_SCORE, got {leave} and {enter}."
        )


# What one nanoERG is worth in MU at the shipped rate, which is what puts
# ``DONATION_HALF_CREDIT`` (in MU) and ``ONCHAIN_REPUTATION_HALF_CREDIT`` (in ERG) on one
# scale. A node that reprices its MU also reprices this comparison, and the warning below
# says which numbers it used so that can be seen rather than guessed at.
NANOERG_PER_ERG = Decimal(10) ** 9


def _warn_if_burning_is_the_better_buy(balancers: Dict[str, Any], warn) -> None:
    """The exchange rate between destroying one ERG and donating one. A warning.

    Both terms are per ERG and both saturate, so the rate an operator actually faces is
    the value of the **first** ERG on each curve: ``W / H``, the weight over the ERG at
    which half of it is earned. Comparing only the ceilings ``W_o`` and ``W_d`` -- which
    is what this used to refuse on -- misses a config where the burn pays better at the
    margin and worse at the limit, and that margin is where an operator spends.

    The shipped defaults make the two rates equal: a burned ERG is worth a donated ERG at
    every point on the curve, which is the position issue #353 settled on. Weighing one
    system above the other is then a **policy** an operator may set, so this says what the
    config does and does not refuse it. Worth saying because the consequence is neither
    local nor visible: burning destroys money that donating would have put into the
    software every node here runs on (``docs/DONATIONS.md``).
    """
    if warn is None:
        return
    try:
        onchain_weight = Decimal(str(balancers.get("ONCHAIN_REPUTATION_WEIGHT", "0.3")).strip())
        onchain_half = Decimal(str(balancers.get("ONCHAIN_REPUTATION_HALF_CREDIT", "5.0")).strip())
        donation_weight = Decimal(str(balancers.get("DONATION_WEIGHT", "0.3")).strip())
        donation_half_mu = Decimal(str(balancers.get("DONATION_HALF_CREDIT", "5000000000")).strip())
    except (InvalidOperation, ValueError, TypeError):
        # Shape is the other loops' job; they have already raised for anything unusable.
        return
    donation_half = donation_half_mu / NANOERG_PER_ERG
    if onchain_half <= 0 or donation_half <= 0:
        return
    burn_rate = onchain_weight / onchain_half
    donate_rate = donation_weight / donation_half
    if burn_rate > donate_rate:
        warn(
            f"balancers: burning is the better buy at the margin -- the first ERG burned "
            f"is worth {burn_rate} of log-space bonus against {donate_rate} for the first "
            "ERG donated (weight over half-credit, each in ERG). That is allowed and may "
            "be what you want; it does mean a rational peer destroys money this node's "
            "donation list would have sent to the software's developers."
        )


BITCOIN_NETWORKS = ("mainnet", "testnet", "signet", "regtest")


def _validate_bitcoin_node_service(config: Dict[str, Any], bitcoin: Dict[str, Any]) -> None:
    """The `service` backend needs three things to agree, and none of them can be guessed.

    Refused rather than warned about: every one of these leaves a node that boots,
    advertises Bitcoin, and then cannot settle a single payment -- and the reason would
    surface as a failed payout on a tick nobody is watching.

    * A **published service id**, because the node cannot invent one and a core service
      with no id is not configured (see ``core_services.get_core_service_id``).
    * A **mnemonic of its own**, which the config loader mints on load for every backend
      but ``core``. Its emptiness is not checked here, deliberately: this runs **before**
      the loader mints one, so refusing an empty value would refuse exactly the setup the
      documentation asks for -- an operator who left the phrase blank for the node to
      fill in. If it somehow does not, the launch refuses and says which key it wanted
      rather than starting a bitcoind with no wallet.
    * ``RPC_USER`` **and** ``RPC_PASSWORD``, because they are what nodo and the service
      agree on. Core's cookie is written inside the service's own filesystem, where nodo
      cannot read it -- and a stale cookie from some other node on this host would
      authenticate against the wrong wallet, which is worse than failing.
    """
    from src.core_services import BITCOIN_NODE, UNSET_PLACEHOLDER

    entries = config.get("core_services")
    service_id = ""
    if isinstance(entries, dict):
        service_id = str(entries.get(BITCOIN_NODE, "") or "").strip()
    if not service_id or service_id == UNSET_PLACEHOLDER:
        raise ConfigValidationError(
            f"ledgers.bitcoin.BACKEND is 'service' but core_services.{BITCOIN_NODE} is "
            "not set to a published service id, so there is no bitcoind for this node "
            "to run. Set it, or use 'explorer' to reach Bitcoin without running a node."
        )

    for key in ("RPC_USER", "RPC_PASSWORD"):
        if not str(bitcoin.get(key) or "").strip():
            raise ConfigValidationError(
                f"ledgers.bitcoin.{key} is required with BACKEND 'service': it is what "
                "nodo and the service authenticate with. Core's cookie file lives inside "
                "the service and cannot be read from here."
            )

    prune = bitcoin.get("PRUNE_MIB")
    if prune not in (None, ""):
        try:
            kept = int(prune)
        except (TypeError, ValueError) as exc:
            raise ConfigValidationError(
                f"ledgers.bitcoin.PRUNE_MIB must be a whole number of MiB, got {prune!r}"
            ) from exc
        # Core's own floor. Below it bitcoind refuses to start, which is a failure an
        # operator would meet as a service that never comes up.
        if kept != 0 and kept < 550:
            raise ConfigValidationError(
                f"ledgers.bitcoin.PRUNE_MIB is {kept}: Core refuses to prune below 550 "
                "MiB. Use 0 to keep the whole chain (and a txindex with it), or 550 and up."
            )


def validate_bitcoin_config(config: Dict[str, Any], *, warn=None) -> None:
    """Validate the Bitcoin ledger block, if there is one.

    Structural only: addresses are checked against the configured network with bech32
    and base58check arithmetic, never by asking a node. That matters more here than it
    did for Ergo -- a cold wallet is where an operator's savings go, and validating it
    over RPC would mean a node that cannot reach `bitcoind` accepts a typo silently and
    sweeps to nowhere.
    """
    from src.utils.bitcoin_units import btc_to_satoshi, is_valid_bitcoin_address

    ledgers = config.get("ledgers")
    if not isinstance(ledgers, dict):
        return
    bitcoin = ledgers.get("bitcoin")
    if not isinstance(bitcoin, dict):
        return

    network = str(bitcoin.get("NETWORK") or "mainnet").strip()
    if network not in BITCOIN_NETWORKS:
        raise ConfigValidationError(
            f"ledgers.bitcoin.NETWORK must be one of {', '.join(BITCOIN_NETWORKS)}, "
            f"got {network!r}"
        )

    chosen = str(bitcoin.get("BACKEND") or "core").strip().lower()
    if chosen not in ("core", "explorer", "service"):
        raise ConfigValidationError(
            f"ledgers.bitcoin.BACKEND must be 'core', 'explorer' or 'service', got "
            f"{chosen!r}. 'explorer' is a public HTTP API, with the node signing locally "
            "from a mnemonic it holds; 'core' is a bitcoind you run that holds the wallet "
            "and signs; 'service' is a bitcoind the node runs itself as a core service, "
            "with the wallet derived from a mnemonic it holds."
        )
    if chosen == "service":
        _validate_bitcoin_node_service(config, bitcoin)

    payments = bitcoin.get("payments")
    if not isinstance(payments, dict):
        return

    for key in ("HOT_WALLET_LIMITS", "COLD_WALLET_MIN_TRANSFER", "DONATION_MIN_TRANSFER"):
        if payments.get(key) in (None, ""):
            continue
        try:
            btc_to_satoshi(payments[key])
        except ValueError as exc:
            raise ConfigValidationError(f"ledgers.bitcoin.payments.{key}: {exc}") from exc

    cold = str(payments.get("COLD_WALLET") or "").strip()
    if cold and not is_valid_bitcoin_address(cold, network=network):
        raise ConfigValidationError(
            f"ledgers.bitcoin.payments.COLD_WALLET is not a valid {network} Bitcoin "
            f"address: {cold!r}. An address valid on another network is refused too -- "
            "sweeping to it would send funds nobody on this chain can spend, and on the "
            "read-only backend it is also the address this node is paid at."
        )

    rate = payments.get("MU_PER_SATOSHI")
    # An unset rate means this node does not offer Bitcoin at all -- the shipped default
    # -- so everything below is still checked for shape but nothing is *warned* about.
    # A dormant ledger must not talk at every startup about a donation it will never pay.
    offered = rate not in (None, "")
    dormant_warn = warn if offered else None

    _require_share(payments, "ledgers.bitcoin.payments", "DONATION_PERCENTAGE")
    _require_share(payments, "ledgers.bitcoin.payments", "MAX_FEE_OVERHEAD",
                   strictly_positive=True)
    validate_donation_config(payments, ledger="bitcoin", network=network,
                             warn=dormant_warn, address_check=is_valid_bitcoin_address)

    if not offered:
        return
    try:
        rate_value = Decimal(str(rate).strip())
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ConfigValidationError(
            f"ledgers.bitcoin.payments.MU_PER_SATOSHI must be a number, got {rate!r}"
        ) from exc
    if rate_value <= 0:
        raise ConfigValidationError(
            f"ledgers.bitcoin.payments.MU_PER_SATOSHI must be positive, got {rate_value}"
        )
    if rate_value != rate_value.to_integral_value():
        raise ConfigValidationError(
            f"ledgers.bitcoin.payments.MU_PER_SATOSHI={rate_value} is not a whole number "
            "of MU per satoshi. Peers are told it as is (ContractRate.mu_per_unit, an "
            "integer)."
        )
    if warn is not None and rate_value == 1:
        # The specific mistake worth naming: 1 is what MU_PER_NANOERG is, and copying it
        # here misprices the node by about a million.
        warn(
            "ledgers.bitcoin.payments.MU_PER_SATOSHI is 1, which is MU_PER_NANOERG's "
            "value. A satoshi is worth about a million nanoERG, so this sells an hour "
            "of compute for roughly a millionth of its price. See docs/BITCOIN.md."
        )

    # And the check that two payment systems are on *compatible* scales, which needs no
    # market data at all: their two rates imply an exchange rate between the chains, and
    # an implausible one is a rate borrowed from the other by analogy.
    #
    # Deliberately not Ergo's per-charge settle-check applied here. On-chain Bitcoin
    # cannot settle a single GiB-hour by design -- §5 of the issue that added this
    # spells out the arithmetic, and the prepaid-deposit model is what absorbs it -- so
    # that check fires on a correctly configured node, and a warning that sounds on the
    # shipped config trains operators to ignore warnings.
    if warn is not None:
        _warn_if_the_two_rates_disagree(config, rate_value, warn)


def _warn_if_the_two_rates_disagree(config: Dict[str, Any], mu_per_satoshi: Decimal,
                                    warn) -> None:
    """Do this node's two payment rates imply a believable world?

    ``MU_PER_NANOERG`` and ``MU_PER_SATOSHI`` are each "MU per base unit", so their
    ratio *is* this node's opinion about what a satoshi is worth in nanoERG -- and since
    one BTC is 1e8 satoshi and one ERG is 1e9 nanoERG, they imply a BTC/ERG price
    without anybody having to supply one.

    A config implying that one BTC is worth less than one ERG is not a market view, it
    is a rate copied from the other chain by analogy. That is the mistake worth catching
    here, and it is catchable with arithmetic rather than with a price feed.
    """
    ergo = ((config.get("ledgers") or {}).get("ergo") or {}).get("payments") or {}
    raw = ergo.get("MU_PER_NANOERG")
    if raw in (None, ""):
        return
    try:
        mu_per_nanoerg = Decimal(str(raw).strip())
    except (InvalidOperation, ValueError, TypeError):
        return
    if mu_per_nanoerg <= 0 or mu_per_satoshi <= 0:
        return

    # value(BTC)/value(ERG) = (1e8 x value(sat)) / (1e9 x value(nanoERG))
    implied = (mu_per_satoshi / mu_per_nanoerg) / 10
    if implied < 1:
        warn(
            f"ledgers.bitcoin.payments.MU_PER_SATOSHI={mu_per_satoshi} and "
            f"ledgers.ergo.payments.MU_PER_NANOERG={mu_per_nanoerg} together say one "
            f"BTC is worth {implied} ERG, which is not a market anyone trades in. One "
            "of the two rates was probably copied from the other; see docs/BITCOIN.md."
        )


def validate_ergo_config(
    config: Dict[str, Any],
    *,
    payments_enabled: bool = True,
    reputation_enabled: bool = True,
    network: str = "mainnet",
    warn=None,
) -> None:
    """
    Validate the Ergo section of a fully-loaded config mapping. Raises
    :class:`ConfigValidationError` on the first problem; returns ``None`` when valid.
    """
    removed = _find_removed_keys(config)
    if removed:
        raise ConfigValidationError(
            "Removed configuration keys are still present (no migration is provided; "
            f"update the config manually): {', '.join(sorted(removed))}"
        )

    # Unconditional, unlike every ledger check below: a node without an identity has no
    # peer_id, so it can neither serve nor dial -- with payments and reputation switched
    # off and every ledger removed, it still needs a name.
    identity = config.get("identity")
    if not isinstance(identity, dict) or not (identity.get("MNEMONIC") or ""):
        raise ConfigValidationError(
            "identity.MNEMONIC is required: it is the key this node is named by. "
            "Leave it empty in the file and one is generated on first load."
        )

    ledgers = config.get("ledgers")
    if not isinstance(ledgers, dict):
        raise ConfigValidationError("Missing or malformed 'ledgers' mapping.")
    ergo = ledgers.get("ergo")
    if not isinstance(ergo, dict):
        # No Ergo ledger configured; nothing more to validate.
        return

    mnemonic = ergo.get("WALLET_MNEMONIC") or ""
    if (payments_enabled or reputation_enabled) and not mnemonic:
        raise ConfigValidationError(
            "ledgers.ergo.WALLET_MNEMONIC is required when payments or reputation are enabled."
        )

    if payments_enabled:
        payments = ergo.get("payments")
        if not isinstance(payments, dict):
            raise ConfigValidationError("Missing ledgers.ergo.payments block.")
        # HOT_WALLET_LIMITS may be 0 (sweep everything); COLD_WALLET_MIN_TRANSFER must be > 0.
        _require_nonneg_nanoerg(payments, "HOT_WALLET_LIMITS", strictly_positive=False)
        _require_nonneg_nanoerg(payments, "COLD_WALLET_MIN_TRANSFER", strictly_positive=True)
        cold = payments.get("COLD_WALLET") or ""
        if cold and not is_valid_ergo_address(cold, network=network):
            raise ConfigValidationError(
                f"ledgers.ergo.payments.COLD_WALLET is not a valid Ergo address: {cold!r}"
            )
        _validate_ergo_assets(payments, config=config, warn=warn)
        validate_donation_config(payments, ledger="ergo", network=network, warn=warn)

    if reputation_enabled:
        reputation = ergo.get("reputation")
        if not isinstance(reputation, dict):
            raise ConfigValidationError("Missing ledgers.ergo.reputation block.")
        _require_positive_int(reputation, "reputation", "LEDGER_REPUTATION_SUBMISSION_THRESHOLD")
        _require_positive_int(reputation, "reputation", "TOTAL_REPUTATION_TOKEN_AMOUNT")
