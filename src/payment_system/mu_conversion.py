"""Translate amounts between two nodes' private MU scales.

MU is deliberately local to a node.  A payment contract's ``mu_per_unit`` is
therefore the bridge: it says how many of *that node's* MU one base unit of the
asset (a nanoERG, a satoshi, a token's smallest unit) is worth.  Both sides of a
conversion are rates per the same base unit, so the ratio between them is all
that is ever used.  Amounts passed to a peer must use the peer's rate; amounts charged to a
local client must use ours.

Rounding always goes the direction that cannot cost this node money: what we
promise or hand to a peer rounds **down**, what we owe or charge back to a
local client rounds **up**.  Refusing inexact conversions instead would abort
delegation for most rate pairs, and on the payment path it would abort with the
money already on-chain.
"""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha3_256
from typing import TYPE_CHECKING, Iterable, List, Mapping, Optional

from src.payment_system.real_payments import real_payments_blocked
from src.utils.ledger_descriptors import ledger_key, ledger_name

if TYPE_CHECKING:
    from src.database.sql_connection import SQLConnection


@dataclass(frozen=True)
class MatchingPaymentSystem:
    """One payment method two nodes share: a ledger, a contract **and an asset**.

    The asset is the third dimension and not a detail. On Ergo a single P2PK contract
    is paid in ERG *and* in any EIP-4 token: same script, same address, same
    contract_hash, different money. Keyed without it, a node advertising two assets
    would look like one advertising one contract twice at two different rates -- and
    the rate is what makes a price quoted in MU actionable.
    """

    #: The local name of the ledger (``ledger_descriptors.ledger_name``). The two nodes
    #: matched on its key, never on this name or on a tag.
    ledger_tag: str
    contract_hash: str
    local_mu_per_unit: int
    peer_mu_per_unit: int
    #: The chain's reserved symbol for its native unit ("ERG", "BTC"), or a token's
    #: 64-hex id. Empty only for a payment that settles on no chain.
    asset: str = ""

    @property
    def key(self) -> "MethodKey":
        """What the payment dispatch is keyed by."""
        from src.payment_system.contracts.registry import MethodKey

        return MethodKey(self.ledger_tag, self.contract_hash, self.asset)


def _rates_by_payment_system(
        contracts: Iterable[Mapping[str, object]],
        *,
        owner: str,
) -> dict[tuple[str, str, str], int]:
    """Index valid advertised rates by ``(ledger, contract, asset)``.

    The ledger is its key (``ledger_descriptors.ledger_key``): two networks are two keys,
    also when a peer gives them the same tag.

    Keyed on the asset too, and that is what stops a legitimate advertisement reading
    as a contradiction: two assets on one Ergo contract carry two different rates, and
    without the asset in the key the second would look like the first row disagreeing
    with itself. A genuine conflict -- the same method advertised twice at two rates --
    is still refused.
    """
    rates: dict[tuple[str, str, str], int] = {}
    for contract in contracts:
        ledger = contract.get("ledger")
        contract_hash = contract.get("contract_hash")
        raw_rate = contract.get("mu_per_unit")
        if not ledger or not contract_hash:
            continue
        try:
            rate = int(raw_rate)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            continue
        if rate <= 0:
            continue

        key = (str(ledger), str(contract_hash), str(contract.get("token_id") or ""))
        previous = rates.setdefault(key, rate)
        if previous != rate:
            raise ValueError(
                f"{owner} advertises conflicting MU rates for payment method "
                f"{ledger_name(key[0])}/{key[1][:12]}/{key[2] or 'native'}."
            )
    return rates


def _local_rates() -> dict[tuple[str, str, str], int]:
    """Our own rates, read from what we advertise rather than from the database.

    The ``LOCAL`` row in ``contract_instance`` is written by each ledger's
    ``init()`` through ``add_contract``'s default ``mu_per_unit=0``, and nothing
    ever writes a real rate into it -- so reading our rate from there matched
    nothing and made every peer look incompatible.  ``local_payment_methods``
    is the single source of truth: it is literally the ``ContractRate`` a peer
    receives from us, so both sides key on the same numbers.
    """
    from src.payment_system.ledgers import local_payment_methods
    from src.utils.contract_xattrs import get_token_id
    from src.utils.payment_protocol import contract_protocol_id
    from src.utils.utils import from_amount

    rates: dict[tuple[str, str, str], int] = {}
    for advertised in local_payment_methods():
        # The key that `add_contract` writes in the peer rows this is matched against.
        ledger = ledger_key(advertised.contract.ledger)
        # Same derivation `add_contract` uses for the peer rows: the stable,
        # wallet-independent protocol of the contract.
        type_bytes = contract_protocol_id(advertised.contract)
        if not ledger or not type_bytes:
            continue
        rate = from_amount(advertised.mu_per_unit)
        if rate <= 0:
            continue
        key = (
            ledger,
            sha3_256(type_bytes).hexdigest(),
            get_token_id(advertised.contract),
        )
        rates[key] = rate
    return rates


def matching_payment_systems(
        peer_id: str,
        connection: Optional["SQLConnection"] = None,
) -> List[MatchingPaymentSystem]:
    """Every payment system shared with ``peer_id``, in the order to try them.

    This used to be a single system and it *raised* when two nodes shared more than
    one: "payment selection is not implemented". Two nodes that both accepted ERG and
    BTC would therefore have been unable to pay each other at all -- strictly worse
    than accepting one currency each.

    There is still no preference policy, and none is needed: **funding is the
    selection**. The payer walks this list and settles through the first system whose
    wallet can cover the amount, which is the whole requirement. Ordering can become a
    policy the day there is a reason to prefer one over another.

    The order is the registry's own candidate order, not alphabetical: it is what
    `local_payment_methods` yields, so the payer's preference is declared in one place
    (``contracts/registry.py``) instead of falling out of how contract hashes happen to
    sort. Deterministic either way -- and it has to be, or which system settles a
    payment would vary between runs.

    Raises only when there is nothing shared at all, which is a real failure: no amount
    of retrying finds a currency two nodes do not both accept.
    """
    if connection is None:
        # Keep the arithmetic helpers importable on their own (including in
        # configuration/diagnostic contexts that do not load the gRPC database
        # stack).
        from src.database.sql_connection import SQLConnection
        connection = SQLConnection()
    local_rates = _local_rates()
    peer_rates = _rates_by_payment_system(
        connection.get_peer_payment_contracts(peer_id), owner=f"peer {peer_id!r}"
    )
    shared = [key for key in local_rates if key in peer_rates]
    if not shared:
        why = (" (SIMULATE_PAYMENTS is on: this node uses only the simulated contract)"
               if real_payments_blocked() else "")
        raise ValueError(
            f"no common payment system is registered for peer {peer_id!r}{why}"
        )
    return [
        MatchingPaymentSystem(
            ledger_tag=ledger_name(ledger),
            contract_hash=contract_hash,
            asset=asset,
            local_mu_per_unit=local_rates[(ledger, contract_hash, asset)],
            peer_mu_per_unit=peer_rates[(ledger, contract_hash, asset)],
        )
        for ledger, contract_hash, asset in shared
    ]


def matching_payment_system(
        peer_id: str,
        connection: Optional["SQLConnection"] = None,
) -> MatchingPaymentSystem:
    """The first payment system shared with ``peer_id``.

    For the callers that need *a rate* rather than a settlement: converting a balance a
    peer holds for us, a cost it just metered, a configuration we are about to quote it.
    Those produce one figure and cannot "try the next one".

    Taking the first is sound rather than arbitrary. MU is each node's own scale, so the
    ratio between two nodes' MU is a property of the pair, not of the route: with both
    sides configured coherently every shared system gives the same answer, and where
    they disagree it is because one operator's rates are inconsistent with each other --
    which is what the startup settle-check reports, and not something a conversion can
    paper over.

    The *payment* path must not use this. It has to convert at the rate of the contract
    that actually settled, which is why `matching_payment_systems` exists and why the
    conversion now lives inside the payer's loop.
    """
    return matching_payment_systems(peer_id, connection)[0]


def convert_mu(
        amount_mu: int,
        *,
        from_mu_per_unit: int,
        to_mu_per_unit: int,
        round_up: bool = False,
) -> int:
    """Convert MU through the common ledger unit, to a whole MU of the target scale.

    The protocol has no fractional MU, so a conversion that is not exact has to
    land on one side of the true value.  ``round_up`` picks which: leave it off
    for an amount handed to a peer (never promise more than the value moved),
    turn it on for an amount charged back to a local client (never charge less
    than the delegation costs us).
    """
    amount_mu = int(amount_mu)
    from_mu_per_unit = int(from_mu_per_unit)
    to_mu_per_unit = int(to_mu_per_unit)
    if amount_mu < 0:
        raise ValueError("cannot convert a negative MU amount")
    if from_mu_per_unit <= 0 or to_mu_per_unit <= 0:
        raise ValueError("MU-per-unit rates must be positive")

    numerator = amount_mu * to_mu_per_unit
    if round_up:
        return -(-numerator // from_mu_per_unit)
    return numerator // from_mu_per_unit


def peer_mu_in_local(peer_id: str, amount_mu: int, *, round_up: bool = False) -> Optional[int]:
    """A figure of the peer's, expressed in our MU, or None if nothing says what it is worth.

    The single crossing for every peer figure that enters this node against a live
    rate -- a balance we hold there, a cost the peer just metered -- so the rate is
    read at the moment of use rather than frozen into a stored number.

    ``round_up`` is the caller's, because the safe direction is not the same for
    both: understating an asset only makes this node spend less than it could, while
    understating a cost has the node pay the difference.

    None rather than zero: "no common payment system" is not "nothing there", and
    charging a client zero for runtime that was really consumed is a different
    mistake from declining to charge at all.
    """
    try:
        payment_system = matching_payment_system(peer_id)
    except ValueError:
        return None
    return convert_mu(
        int(amount_mu),
        from_mu_per_unit=payment_system.peer_mu_per_unit,
        to_mu_per_unit=payment_system.local_mu_per_unit,
        round_up=round_up,
    )


def configuration_for_peer(config, *, payment_system: MatchingPaymentSystem,
                           initial_mu: Optional[int] = None):
    """Copy ``config`` and express its initial balance in the peer's MU.

    A configuration arrives at a node in that node's MU.  Do not mutate it:
    the same configuration may be used to quote several peers, each with a
    different scale, or to launch locally after those quotes.

    ``initial_mu`` replaces the amount of ``config``, in local MU, before the
    conversion. A start through a peer sends the peer less than the caller paid:
    the build of this node stays here (#563, #577), and the peer takes its own build
    from what it gets. The amount rounds **down**, as every amount handed to a peer.
    """
    peer_config = type(config)()
    peer_config.CopyFrom(config)
    if initial_mu is not None:
        peer_config.initial_mu.n = str(int(initial_mu))
    if peer_config.HasField("initial_mu"):
        peer_initial_mu = convert_mu(
            int(peer_config.initial_mu.n),
            from_mu_per_unit=payment_system.local_mu_per_unit,
            to_mu_per_unit=payment_system.peer_mu_per_unit,
        )
        peer_config.initial_mu.n = str(peer_initial_mu)
    return peer_config


def estimated_cost_for_local(estimated_cost, *, payment_system: MatchingPaymentSystem):
    """Copy a peer quote and express every monetary field in local MU."""
    local_cost = type(estimated_cost)()
    local_cost.CopyFrom(estimated_cost)
    for field in ("cost", "init_maintenance_cost", "max_maintenance_cost"):
        amount = getattr(local_cost, field)
        amount.n = str(convert_mu(
            int(amount.n or 0),
            from_mu_per_unit=payment_system.peer_mu_per_unit,
            to_mu_per_unit=payment_system.local_mu_per_unit,
            # What we will owe the peer; rounding it down would charge our own
            # client less than the delegation costs us.
            round_up=True,
        ))
    return local_cost
