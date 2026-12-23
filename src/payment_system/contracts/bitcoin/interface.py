"""The Bitcoin payment contract: get paid in BTC, and pay a peer in BTC.

Bitcoin shares the *least* mechanism with Ergo of any chain worth adding, which is why
it is the one that proves the registry is real. It has no register to write a deposit
token into, no fixed fee, no minimum box value, no two-minute finality and no JVM.
Anything that survived being made to work for both is genuinely ledger-agnostic;
anything that broke was Ergo-shaped and pretending otherwise (#340 §1).

**How a deposit is tied to a payment: a static address plus `OP_RETURN`.** The literal
translation of Ergo's register `R4`. The advertised ``script`` xattr stays one static
`scriptPubKey`, `payment_process_validator`'s signature is unchanged, and
`GenerateDepositToken` keeps returning just a token. It costs ~43 extra vB per payment
and it reuses one address -- the same privacy posture Ergo already has here.

The alternative was one derived address per deposit, with an xpub advertised and the
index derived from the token by both sides. Better privacy and cheaper transactions, but
it publishes an xpub to every peer that reads `GetPeerInfo`, which exposes that
account's whole receiving history to anyone on the network. Not for a first version
(#340 §4.1 option B); written down here so the next person does not re-litigate it.

**The payer waits for confirmations, exactly as it does on Ergo.** No new deposit-token
state and no change to the pending/payed/rejected machine: `process_payment` polls until
the *payee's* `min_confirmations` (#626), and only then does the orchestrator
call `Payable`. The receiver therefore validates against a transaction that is already
final and answers in one call. That also disposes of RBF for free -- a confirmed
transaction cannot be replaced -- so the only residual risk is a shallow reorg, which is
what `MIN_CONFIRMATIONS` is for.

A `Payable` that comes too early is not a refusal: when a transaction carries the token
and pays enough but has fewer confirmations than `MIN_CONFIRMATIONS`, the validator raises
`PaymentNotConfirmed`, the deposit token stays 'pending' and the payer is told "not
confirmed yet", so it can call again before the token expires (#626).

What is genuinely different is only *how long* the wait is, and that breaks two
Ergo-shaped constants rather than the state machine: this contract declares its own
`DEPOSIT_TOKEN_TTL`, and `needs_unspent_proof = False` keeps it out of a sweep pause it
does not need (its proof is a confirmed transaction, not an unspent output).
"""
from __future__ import annotations

import os
from contextlib import contextmanager
from contextvars import ContextVar
from decimal import Decimal
from threading import Lock
from time import sleep
from typing import Optional, Tuple

from protos import celaut_pb2
from src.payment_system import payee
from src.payment_system.exceptions import PaymentNotConfirmed
from src.utils import ledger_descriptors
from src.utils.ledger_descriptors import bitcoin_payment_ledger as _bitcoin_ledger
from src.utils.ledger_descriptors import bitcoin_payment_protocol as _bitcoin_protocol
from src.utils.payment_protocol import protocol_hash
from src.utils.ledger_descriptors import bitcoin_min_confirmations, declared_min_confirmations
from src.database import sql_connection
from src.payment_system.contracts.bitcoin import rate
from src.payment_system.contracts.bitcoin import backend as core_backend
from src.payment_system.contracts.bitcoin import explorer as explorer_backend
from src.payment_system.contracts.bitcoin import node_service as node_service_backend
from src.payment_system.contracts.bitcoin.backend import BackendUnavailable
from src.payment_system.sweeps import compute_sweep_amount
from src.utils.bitcoin_units import (
    P2WPKH_DUST_SAT,
    address_from_script_pubkey,
    btc_to_satoshi,
    is_valid_bitcoin_address,
    satoshi_to_btc_str,
    script_pubkey_from_address,
)
from src.utils.config import ConfigManager
from src.utils.contract_xattrs import (
    set_address,
    set_min_confirmations,
    set_script,
    set_token_id,
)
from src.utils.logger import LOGGER

env_manager = ConfigManager()

# Stable, wallet-independent identity of the contract TYPE: the formal of its payment
# protocol (#671). Its sha3 is the ``contract_hash`` peers match on; the specific wallet's
# `scriptPubKey` travels per-instance as the raw ``script`` xattr, exactly as Ergo carries
# propositionBytes.
CONTRACT_HASH = protocol_hash(_bitcoin_protocol())


def protocol() -> celaut_pb2.Descriptor:
    """The payment protocol of this contract, as peers receive it."""
    return _bitcoin_protocol()
# The chain: the config block (`ledgers.bitcoin`) and the `--ledger` of the command
# line. The network is `ledger_tag()`. The formal of `ledger()` is the identity of the
# ledger.
LEDGER = "bitcoin"
NATIVE_ASSET = "BTC"

# The proof of an incoming payment is a *confirmed transaction*, not an unspent output,
# so nothing here breaks if the receiving outputs are spent. That is what keeps this
# contract out of the deposit-generation pause Ergo needs -- and it has to stay out of
# it: one confirmation at a low fee rate routinely takes longer than that pause is
# bounded by, so being dragged into it would reject honest payments.
needs_unspent_proof = False

# How long a deposit token may sit unpaid here before it is written off. Six hours, not
# Ergo's one: a payer waiting for one confirmation at a low fee rate routinely takes
# longer than an hour, and a token that expires first rejects an honest payment **with
# the money already on-chain** -- the one direction an accounting error must never fall
# in. It lives on the contract because it describes how long this chain takes.
DEPOSIT_TOKEN_TTL = 6 * 3600

# What each piece of a transaction this contract builds costs, in vB. Kept apart rather
# than folded into one constant because the transactions are not all the same shape: a
# payment carries an `OP_RETURN` and one output, a donation carries one output per
# wallet and no `OP_RETURN`, and a fee is a rate times the size of the transaction it is
# actually paid on. One number for all of them is a fee reserved for a transaction
# nobody built.
TX_OVERHEAD_VSIZE = 11
P2WPKH_INPUT_VSIZE = 68
P2WPKH_OUTPUT_VSIZE = 31
OP_RETURN_VSIZE = 43


def vsize_estimate(outputs: int = 1, *, op_return: bool = False, inputs: int = 1) -> int:
    """About how large a transaction of this shape is, in vB.

    An estimate, and the direction it errs in matters: Core charges the rate it is
    given against the vsize the transaction really has, so a vsize guessed too small
    means a fee larger than the one that was reserved -- which comes out of the retained
    hot-wallet balance, or fails funding outright where the balance was sized against
    the reserve.

    ``inputs`` is one because that is what a wallet holding a few consolidated UTXOs
    spends, and it is the one term nothing here can know: Core picks the inputs when it
    funds. A wallet of many small UTXOs therefore builds a larger transaction than this
    describes; what happens then is a funding failure the caller reports and retries,
    never a payment recorded as made.
    """
    return (
        TX_OVERHEAD_VSIZE
        + max(1, int(inputs)) * P2WPKH_INPUT_VSIZE
        # The outputs asked for, plus the change Core adds.
        + (max(1, int(outputs)) + 1) * P2WPKH_OUTPUT_VSIZE
        + (OP_RETURN_VSIZE if op_return else 0)
    )


# The transaction this contract builds to *be paid*: one P2WPKH input, a P2WPKH output,
# an OP_RETURN and a change output. Used to turn a fee *rate* into a fee, which is what
# makes this ledger's floors a moving number rather than a constant.
VSIZE_ESTIMATE = vsize_estimate(outputs=1, op_return=True)  # 184 vB

# How long to wait for the payer's confirmation, and how often to look. A count of
# checks, not seconds: the wait is the two multiplied, about an hour.
WAIT_TX_ATTEMPTS = 240
WAIT_TX_SLEEP_TIME = 15  # seconds between them -- a block is ~10 minutes
# While the backend cannot be read, log one failed check in this many. Every check would
# be a line each `WAIT_TX_SLEEP_TIME` for as long as the backend stays down.
WAIT_TX_LOG_EVERY = 20

payment_lock = Lock()  # Ensures the same UTXO is not spent for more than it holds.

NETWORK = lambda: str(env_manager.get("ledgers.bitcoin.NETWORK") or "mainnet")
COLD_WALLET_KEY = "ledgers.bitcoin.payments.COLD_WALLET"
COLD_WALLET = lambda: env_manager.get(COLD_WALLET_KEY) or ""
# What this node needs before it accepts a payment. This node also states it in its
# payment contract, as the `min_confirmations` xattr (#626), read by the same function.
MIN_CONFIRMATIONS = lambda: bitcoin_min_confirmations()
TARGET_CONF = lambda: max(1, int(env_manager.get("ledgers.bitcoin.payments.TARGET_CONF", 6) or 6))
MAX_FEE_RATE_SAT_VB = lambda: float(env_manager.get("ledgers.bitcoin.payments.MAX_FEE_RATE_SAT_VB", 100) or 100)
# Where the address Core gave us is kept. A *cache*, not configuration: nothing asks
# the operator to choose it, Core remains the source of truth, and losing the file
# costs one RPC call. It is what lets a node whose bitcoind is down still know what it
# advertised -- and so still check an incoming payment against it.
RECEIVE_ADDRESS_CACHE_FILE = "bitcoind_receive_address"
# How often the cached copy is rewritten from a live answer, in reads. Every read would
# be a file write on the payment path; never would let the file rot behind a wallet
# that was replaced, or stay gone after somebody cleared the cache directory.
ADDRESS_CACHE_REWRITE_EVERY = 20
_address_reads = 0
_address_on_disk: Optional[str] = None
# How this node reaches Bitcoin. `explorer` is any public HTTP API, with the key derived
# from the mnemonic in config.yaml and every transaction signed here: Ergo's posture, and
# it needs no infrastructure at all. `core` is a bitcoind you trust with your wallet,
# which signs. `service` is a bitcoind the node runs itself as a core service, with the
# wallet derived from the same mnemonic. All three can pay as well as be paid. See
# docs/BITCOIN.md.
BACKENDS = {
    "core": core_backend,
    "explorer": explorer_backend,
    "service": node_service_backend,
}
DEFAULT_BACKEND = "core"
BACKEND = lambda: str(env_manager.get("ledgers.bitcoin.BACKEND") or DEFAULT_BACKEND).strip().lower()
# Read per call, matching the registry's own gate for the simulated contract, so the two
# can never disagree about whether this node is simulating.
SIMULATE_PAYMENTS = lambda: bool(env_manager.get("general_flags.SIMULATE_PAYMENTS"))

def _backend_module():
    """The configured way of reaching Bitcoin."""
    name = BACKEND()
    module = BACKENDS.get(name)
    if module is None:
        raise BackendUnavailable(
            f"ledgers.bitcoin.BACKEND={name!r} is not one of "
            f"{', '.join(sorted(BACKENDS))}"
        )
    return module


def backend():
    """A handle on the chain. Built per call, holding no connection of its own."""
    return _backend_module().backend()


def _address_cache_path() -> Optional[str]:
    """``CACHE/bitcoind_receive_address``, or None where no cache is configured.

    Named for the backend that needs it most: a derived address (`explorer`) is the same
    on every call, while one a bitcoind minted is only known to it.
    """
    cache = str(env_manager.get("CACHE") or "").strip()
    return os.path.join(cache, RECEIVE_ADDRESS_CACHE_FILE) if cache else None


def _read_cached_address() -> str:
    """The last address Core gave this node, or ``""``. Never raises."""
    path = _address_cache_path()
    if not path:
        return ""
    try:
        with open(path, "r") as file:
            return file.read().strip()
    except OSError:
        return ""


def _remember_address(address: str) -> None:
    """Keep ``address`` on disk, so a bitcoind that dies does not take it with it.

    Written whenever it differs from what was last written, and once every
    `ADDRESS_CACHE_REWRITE_EVERY` reads otherwise -- which is what notices a cache
    directory somebody cleared, without putting a file write on every payment.

    Best-effort throughout: failing to write costs the fallback the next time bitcoind
    is unreachable, and raising here would fail an advertisement, or a payment
    validation, over a file.
    """
    global _address_reads, _address_on_disk
    _address_reads += 1
    if address == _address_on_disk and _address_reads % ADDRESS_CACHE_REWRITE_EVERY:
        return
    path = _address_cache_path()
    if not path:
        return
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as file:
            file.write(f"{address}\n")
        _address_on_disk = address
    except OSError as e:
        LOGGER(f"Could not cache this node's Bitcoin receiving address in {path}: {e}")


def _address_from_core() -> str:
    """What the backend says this node is paid at, or the last thing it said. ``""`` if neither.

    The backend first. For Core it is the only thing that knows which addresses its
    wallet is watching -- and an address it does not watch is one whose payments it will
    not report and whose output it cannot spend; for `explorer` it is the address derived
    from the mnemonic. The cache second, because a bitcoind that is down must not stop
    this node checking a payment against the script it already advertised.
    """
    try:
        address = backend().receive_address()
    except BackendUnavailable as exc:
        LOGGER(f"Could not get this node's Bitcoin receiving address: {exc}")
        return _read_cached_address()
    if address:
        _remember_address(address)
        return address
    return _read_cached_address()


def _prepare_backend() -> None:
    """Let the backend bring up whatever it runs, if it runs anything.

    An optional hook, and only `service` has one: it launches the bitcoind this node
    keeps as a core service. Called from the two places allowed to take their time --
    boot and the periodic tick -- and never from the payment path, where a service
    download would hold a payment for as long as it takes.

    Never raises. A backend that cannot come up is one this contract cannot settle
    through, which `configuration_reason` and the payment walk already handle; failing
    here would take down the whole contract registration instead.
    """
    try:
        prepare = getattr(_backend_module(), "prepare", None)
        if callable(prepare):
            prepare()
    except Exception as e:
        LOGGER(f"Could not prepare the bitcoin backend: {e}")


def can_pay() -> bool:
    """Whether this node can *send* BTC, as opposed to only being paid in it.

    False when the backend cannot be built or reached to sign -- a bitcoind that is down,
    a mnemonic that is not valid. The payer walks the payment systems it shares with a
    peer and settles through the first it can fund, so a system that cannot sign simply
    has no funding and the walk moves on -- nothing is broadcast, and nothing raises in
    the middle of a payment.
    """
    try:
        return bool(getattr(_backend_module(), "backend")().can_pay)
    except Exception:
        return False


_transaction_url_reporter: ContextVar = ContextVar("bitcoin_transaction_url_reporter", default=None)
_transaction_id_reporter: ContextVar = ContextVar("bitcoin_transaction_id_reporter", default=None)


@contextmanager
def transaction_url_reporting(reporter):
    """Temporarily report a submitted transaction's URL to the caller."""
    token = _transaction_url_reporter.set(reporter)
    try:
        yield
    finally:
        _transaction_url_reporter.reset(token)


@contextmanager
def transaction_id_reporting(reporter):
    """Temporarily report a submitted transaction's *id* to the caller.

    Kept apart from the URL hook for the same reason Ergo does: the URL is
    presentation, the id is the record `payments.tx_id` stores. Called twice, as on
    Ergo: with ``sent=False`` once the transaction is signed, and with ``sent=True``
    once it was relayed.
    """
    token = _transaction_id_reporter.set(reporter)
    try:
        yield
    finally:
        _transaction_id_reporter.reset(token)


def manager_iteration_time() -> int:
    """How often this contract's periodic job should run, in seconds."""
    return max(1, int(env_manager.get("ledgers.bitcoin.payments.PAYMENT_MANAGER_ITERATION_TIME", 86400) or 86400))


def unavailable_reason() -> Optional[str]:
    """Why this contract cannot settle right now, or ``None`` when it can.

    Config and filesystem only -- no socket -- because the registry asks this on the
    payment path and on every advertisement. Two things make Bitcoin unusable, and
    neither is an error worth crashing over:

    * **No rate.** There is no default for `MU_PER_SATOSHI` and there must not be, so an
      unset one means this node is not offering Bitcoin rather than offering it at a
      price a million times wrong (see `rate.py`).
    * **No way to reach a node.** No RPC URL, or no credentials.
    """
    reason = rate.rate_reason()
    if reason:
        return reason
    try:
        return _backend_module().configuration_reason()
    except BackendUnavailable as exc:
        return str(exc)


def ledger_tag() -> str:
    """The local name of the network this node is on (``bitcoin-mainnet``,
    ``bitcoin-regtest``, ...): what `MethodKey` carries."""
    return ledger_descriptors.bitcoin_tag()


def ledger() -> Optional[celaut_pb2.Descriptor]:
    """The ledger message this contract settles on, as peers receive it."""
    return _bitcoin_ledger()


def mu_per_base_unit() -> int:
    """MU per satoshi: what travels to peers as ``ContractRate.mu_per_unit``."""
    return rate.advertised_mu_per_satoshi()


def mu_per_unit() -> int:
    """MU bought by one whole BTC, for a person (``nodo pay`` amounts in BTC)."""
    return rate.mu_per_unit()


def mu_to_native(amount: int) -> Decimal:
    """MU -> satoshi, exactly. What a donation debt on this ledger is counted in."""
    return rate.mu_to_satoshi_exact(amount)


def _fee_rate_sat_vb() -> float:
    """The fee rate to build with, capped, or raise rather than pay above the cap.

    Read per call and never captured at import: this is a market price, not a constant,
    and it is the reason `settlement_floors_mu()` on this ledger is a moving number.

    The cap is refused rather than clamped. Clamping would build a transaction at a rate
    the network is not accepting, which does not fail -- it sits unconfirmed, holding a
    deposit token that eventually expires. Refusing leaves the money where it is.
    """
    cap = MAX_FEE_RATE_SAT_VB()
    estimated = backend().estimate_fee_rate(TARGET_CONF())
    if estimated is None:
        # A fresh node, or regtest with no fee history. The cap is the only figure this
        # node has been told is acceptable, so it is the honest fallback.
        LOGGER(
            f"bitcoind will not estimate a fee for {TARGET_CONF()} blocks; using the "
            f"configured ceiling of {cap} sat/vB."
        )
        return cap
    if estimated > cap:
        raise BackendUnavailable(
            f"the fee rate is {estimated:.2f} sat/vB, above the configured ceiling of "
            f"{cap} sat/vB (ledgers.bitcoin.payments.MAX_FEE_RATE_SAT_VB). Nothing was "
            "broadcast; raise the ceiling or wait for fees to fall."
        )
    return estimated


def _fee_sat() -> int:
    """What one of this contract's transactions costs right now, in satoshi."""
    return int(round(_fee_rate_sat_vb() * VSIZE_ESTIMATE))


def settlement_floors_mu() -> Tuple[int, int]:
    """``(fee, smallest payable output)`` for this ledger, in MU.

    Both are moving numbers here, unlike Ergo's constants: the fee is a market rate
    times this transaction's size, and the floor is the network's dust threshold for the
    output this contract builds. Reported in MU because the caller sizing a deposit
    (`deposits.py`) is ledger-agnostic, and per contract because Bitcoin's floors are
    orders of magnitude above Ergo's -- collapsed together they price every deposit at
    the more expensive chain (#340 §5).
    """
    return rate.satoshi_to_mu(_fee_sat()), rate.satoshi_to_mu(P2WPKH_DUST_SAT)


def get_wallet_address() -> str:
    """The one address this node is paid into. **Reads; never mints.**

    One address, deliberately: the advertised ``script`` has to be a fixed
    `scriptPubKey` for a payer to build against, and rotating it would strand payments
    aimed at the old one.

    The node is paid into its own wallet, and the backend says which address that is:
    Core is asked, `explorer` derives it from the mnemonic. The cold wallet is where the
    excess is swept to, never where payers are sent.

    Minting belongs to `ensure_receiving_address`, which `init()` calls, and this must
    not do it -- it is reached from `payment_process_validator`, on the receiving path.
    An address minted there would be one no payer was ever told about, so the validator
    would check an incoming payment against the wrong script and reject a payment that
    is already on-chain.
    """
    address = _address_from_core()
    if not address:
        raise ValueError(
            "this node has no Bitcoin receiving address: the backend gave none (with "
            f"bitcoind, none under the {core_backend.RECEIVE_LABEL!r} label), and none is "
            f"cached in {RECEIVE_ADDRESS_CACHE_FILE}. One is minted when the payment "
            "interfaces are initialised; check the node log for why that did not happen."
        )
    if not is_valid_bitcoin_address(address, network=NETWORK()):
        raise ValueError(
            f"{address!r} is not a valid {NETWORK()} address, and it is what this node "
            f"would be paid at. Check ledgers.bitcoin.NETWORK against the wallet behind "
            f"ledgers.bitcoin.BACKEND."
        )
    return address


def ensure_receiving_address() -> str:
    """The receiving address, asking Core to mint one the first time.

    Called from `init()` only: the one place allowed to mint, because it is the one
    place that runs before anybody has been told what to pay. What is minted carries
    the label Core files it under, which is how every later call finds the same address
    again -- so nothing about it has to be written into `config.yaml`.

    `explorer` mints nothing: its one address is derived, so asking again gives the same
    one.
    """
    try:
        return get_wallet_address()
    except ValueError as exc:
        # An address on the wrong network is a misconfiguration, not an absence:
        # minting against the same wallet would only produce another address nobody
        # on this chain can pay to.
        if "is not a valid" in str(exc):
            raise

    address = backend().new_address()
    if not is_valid_bitcoin_address(address, network=NETWORK()):
        raise ValueError(
            f"bitcoind returned {address!r}, which is not a valid {NETWORK()} address. "
            "Check ledgers.bitcoin.NETWORK against the node you are pointing at."
        )
    _remember_address(address)
    LOGGER(f"This node will be paid in BTC at {address}.")
    return address


def get_wallet_script() -> bytes:
    """The raw `scriptPubKey` of the receiving address: what peers are advertised."""
    script = script_pubkey_from_address(get_wallet_address(), network=NETWORK())
    if script is None:
        raise ValueError("the receiving address is not a segwit address")
    return script


def get_balance() -> Tuple[str, float]:
    """``(address, confirmed balance in BTC)``, for the operator-facing surfaces."""
    address = get_wallet_address()
    return address, float(Decimal(backend().get_balance(MIN_CONFIRMATIONS())) / 100_000_000)


def transaction_history(limit: int = 10) -> list:
    """Recent wallet transactions, in the same normalised shape Ergo's answers in.

    Core already knows which side the wallet is on -- it categorises each entry as a
    send or a receive -- so there is no box-walking to do here. What it does not report
    is the deposit token, which lives in the transaction's `OP_RETURN`, so an incoming
    row costs one extra read to say who paid. Only for the handful of rows on screen.
    """
    chain = backend()
    rows = []
    for entry in chain.list_transactions(limit):
        category = str(entry.get("category") or "")
        if category not in ("send", "receive"):
            # Immature coinbase, orphaned, or a category this node has no opinion about.
            continue
        try:
            amount_sat = abs(int(
                (Decimal(str(entry.get("amount") or 0)) * 100_000_000).to_integral_value()
            ))
        except Exception:
            amount_sat = 0
        tx_id = str(entry.get("txid") or "")
        tokens = []
        if category == "receive" and tx_id:
            try:
                tokens = _op_return_tokens(chain.raw_transaction(tx_id))
            except Exception:
                # The row is still worth showing without the token that names the payer.
                tokens = []
        counterparty = str(entry.get("address") or "")
        rows.append({
            "id": tx_id,
            "timestamp": int(entry.get("time") or 0),
            "confirmations": int(entry.get("confirmations") or 0),
            "direction": "out" if category == "send" else "in",
            "amount": amount_sat,
            "unit": NATIVE_ASSET,
            "decimals": 8,
            "counterparties": [counterparty] if counterparty else [],
            "deposit_tokens": tokens,
        })
    return rows


def init():
    """Advertise this contract: the receiving address' `scriptPubKey` as the script.

    The one place that may mint an address, because it is the one place that runs
    before anybody has been told what to pay -- which is also why the backend gets to
    bring up its own infrastructure here: on the `service` backend the address comes
    from a bitcoind this node has to have started first.
    """
    _prepare_backend()
    address = ensure_receiving_address()
    script = script_pubkey_from_address(address, network=NETWORK())
    if script is None:
        raise ValueError(f"{address} is not a segwit address, so it has no scriptPubKey")

    ledger_message = _bitcoin_ledger()
    if ledger_message is None:
        LOGGER("The contract has no ledger file for this Bitcoin network, so this node "
               "announces no Bitcoin payment contract.")
        return
    contract = celaut_pb2.Contract(ledger=ledger_message, protocol=_bitcoin_protocol())
    set_token_id(contract, NATIVE_ASSET)
    # Canonical value: the raw scriptPubKey a payer builds its output against.
    set_script(contract, script)
    # Derived address for local display only; never the source of truth.
    set_address(contract, address)
    # The confirmations this node needs before it accepts a payment (#626).
    set_min_confirmations(contract, MIN_CONFIRMATIONS())
    sql_connection.SQLConnection().add_contract(contract=contract)


def check_sender_balance(amount: int) -> bool:
    """Whether this wallet can pay ``amount`` MU plus what the transaction costs.

    ``False`` outright when the backend cannot sign right now, so there is no funding and
    the payer's walk moves to the next payment system without broadcasting.
    """
    if not can_pay():
        LOGGER(
            "The Bitcoin backend cannot sign right now, so this node cannot pay in "
            "BTC. Trying another payment system."
        )
        return False
    try:
        required = rate.mu_to_satoshi(amount) + _fee_sat()
        available = backend().get_balance(MIN_CONFIRMATIONS())
        if available < required:
            LOGGER(
                f"Insufficient BTC balance. Required: {satoshi_to_btc_str(required)}, "
                f"available: {satoshi_to_btc_str(available)}."
            )
            return False
        return True
    except Exception as e:
        LOGGER(f"Error checking the BTC balance: {e}")
        return False


def process_payment(amount: int, deposit_token: str, ledger: str,
                    script: bytes) -> celaut_pb2.Contract:
    """Pay ``amount`` MU to ``script``, carrying ``deposit_token`` in an `OP_RETURN`.

    Returns only once the transaction has the confirmations the **payee** declared
    (`payee_min_confirmations`), so the peer's validator sees something final and can
    answer accepted/rejected in one call. That is the same shape Ergo already has; only
    the wait is longer.
    """
    with payment_lock:
        amount_sat = rate.mu_to_satoshi(amount)
        LOGGER(
            f"Process bitcoin payment for token {deposit_token} of "
            f"{satoshi_to_btc_str(amount_sat)} BTC"
        )

        # The network will not relay an output below the dust threshold, so a payment
        # worth less than that cannot be settled at all. Refused here rather than
        # broadcast into a transaction nobody will carry.
        if amount_sat < P2WPKH_DUST_SAT:
            raise ValueError(
                f"Payment of {satoshi_to_btc_str(amount_sat)} BTC is below Bitcoin's "
                f"dust threshold ({satoshi_to_btc_str(P2WPKH_DUST_SAT)} BTC). Nothing "
                "can be settled for that amount; see deposits.MAX_FEE_OVERHEAD."
            )

        address = address_from_script_pubkey(script, network=NETWORK())
        if not address:
            raise ValueError(
                "the peer's advertised script is not a segwit scriptPubKey, so there is "
                "no address to pay"
            )

        chain = backend()
        id_reporter = _transaction_id_reporter.get()
        tx_id = chain.send_to(
            address,
            amount_sat,
            # The deposit token, as bytes. This is Bitcoin's `R4`: it is what ties this
            # transaction to the deposit the receiver is expecting.
            op_return=deposit_token.encode("utf-8"),
            fee_rate_sat_vb=_fee_rate_sat_vb(),
            # Signed and not yet sent: the payer writes its row now, so a daemon that
            # stops right after the send still has the id to resume by (#523).
            on_signed=(lambda signed_id: id_reporter(signed_id, sent=False))
            if id_reporter else None,
        )
        url = f"https://mempool.space/tx/{tx_id}"
        LOGGER(f"Transaction submitted: {url} for token {deposit_token}")
        reporter = _transaction_url_reporter.get()
        if reporter:
            reporter(url)
        if id_reporter:
            id_reporter(tx_id, sent=True)

    # Outside the lock. It guards the choice of inputs, and that is over once the
    # transaction is relayed: the wallet now counts those inputs as spent. Held through
    # the wait, it would stop every other payment, the donation payout and the cold
    # sweep for as long as this one takes to confirm.
    return await_payment(tx_id=tx_id, script=script, chain=chain)


def payee_min_confirmations() -> int:
    """How many confirmations to wait for before the payee is told about a payment.

    The payee's number, not ours (#626): it is the payee that validates, against its own
    `MIN_CONFIRMATIONS`, and it states that number in its payment contract as the
    `min_confirmations` xattr. The payment process gives that contract
    (`payee.paying`). Waiting for our own number instead made a payee that needs more
    refuse the payment, with the money already paid.

    A payee that does not state it -- a node from before #626, or a payment with no
    known payee -- gets our own `MIN_CONFIRMATIONS`, which is what every payer did
    before. An unusable value never reaches here: `manager._accept_contract` does not
    store a contract with one. If it does arrive, our own number is used too.
    """
    declaration = payee.contract()
    if declaration is not None:
        try:
            declared = declared_min_confirmations(declaration)
        except ValueError as e:
            LOGGER(f"The payee's declaration cannot be used ({e}); waiting for this "
                   f"node's own {MIN_CONFIRMATIONS()} confirmation(s).")
            declared = None
        if declared is not None:
            return declared
        LOGGER(f"The payee does not state min_confirmations; waiting for this "
               f"node's own {MIN_CONFIRMATIONS()} confirmation(s).")
    return MIN_CONFIRMATIONS()


def await_payment(tx_id: str, script: bytes, chain=None) -> celaut_pb2.Contract:
    """Wait until ``tx_id`` has the payee's confirmations; return the contract the peer is told.

    The second half of `process_payment`, kept apart so a payment the daemon stopped in
    the middle of can be finished from its transaction id alone (#523). It spends
    nothing, so it needs no `payment_lock`.
    """
    if chain is None:
        chain = backend()
    wanted = payee_min_confirmations()
    failed = 0  # Checks in a row the backend could not answer.
    for _ in range(WAIT_TX_ATTEMPTS):
        sleep(WAIT_TX_SLEEP_TIME)
        try:
            status = chain.tx_status(tx_id)
        except BackendUnavailable as e:
            if failed % WAIT_TX_LOG_EVERY == 0:
                LOGGER(f"Could not read tx {tx_id} yet ({failed + 1} failed check(s)): {e}")
            failed += 1
            continue
        if failed:
            LOGGER(f"Read tx {tx_id} again after {failed} failed check(s).")
            failed = 0
        confirmations = int(status.get("confirmations", 0) or 0)
        if confirmations < 0:
            # Core says the transaction was replaced or reorged out. That is not
            # "not yet confirmed": waiting longer cannot make it true again.
            raise ValueError(
                f"Transaction {tx_id} was replaced or left the chain "
                f"({confirmations} confirmations); nothing was credited."
            )
        if confirmations >= wanted:
            LOGGER(f"Tx {tx_id} verified with {confirmations} confirmation(s).")
            contract = celaut_pb2.Contract(ledger=_bitcoin_ledger(), protocol=_bitcoin_protocol())
            set_token_id(contract, NATIVE_ASSET)
            set_script(contract, script)
            set_min_confirmations(contract, MIN_CONFIRMATIONS())
            return contract

    raise TimeoutError(
        f"Transaction {tx_id} did not reach {wanted} confirmation(s) in "
        f"{WAIT_TX_ATTEMPTS * WAIT_TX_SLEEP_TIME // 60} minutes. The money is on-chain; "
        "the peer has not been told."
    )


def _op_return_tokens(transaction: dict) -> list:
    """Every `OP_RETURN` payload in ``transaction``, decoded as text where possible.

    Reads the backend's normalised outputs, not any backend's JSON: Core reports an
    `OP_RETURN` as an `asm` string and an Esplora API as a hex script, and this contract
    knows neither.
    """
    payloads = []
    for output in transaction.get("outputs") or []:
        payload = output.get("op_return")
        if not payload:
            continue
        try:
            payloads.append(bytes(payload).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            continue
    return payloads


def _paid_to_script(transaction: dict, script_hex: str) -> int:
    """Total satoshi ``transaction`` paid to ``script_hex``.

    Every matching output, summed. Anything else the transaction does -- change back to
    the payer, an output to a third party -- is not a payment to this node.
    """
    total = 0
    for output in transaction.get("outputs") or []:
        if str(output.get("script_hex") or "").lower() != script_hex:
            continue
        try:
            total += int(output.get("value_sat") or 0)
        except (TypeError, ValueError):
            continue
    return total


def payment_process_validator(amount: int, token: str, ledger: str,
                              script: bytes, xattrs=None) -> bool:
    """Whether a confirmed transaction paid us ``amount`` MU carrying ``token``.

    Raises `PaymentNotConfirmed` when the transaction exists and pays enough but does not
    have `MIN_CONFIRMATIONS` yet: that is "not yet", not "no" (#626).

    Four things have to hold, and the fourth is the one worth stating: the ledger is
    ours, the script is *our* receiving script, a confirmed transaction carries the
    deposit token in an `OP_RETURN`, and it paid **at least** the expected amount.

    At least, not exactly: the payer converts our MU figure from its own scale and has
    to round down to a whole MU of ours, so a correct payment routinely carries a little
    more than the credit it asks for. Demanding equality would reject payments with the
    money already on-chain. More than asked for is never a problem -- the credit is what
    was asked for, and the rest is simply kept.
    """
    try:
        assert ledger == ledger_tag(), "Ledger does not match"

        script_hex = bytes(script).hex().lower()
        assert script_hex == get_wallet_script().hex().lower(), \
            "Contract script does not match this node's receiving script"

        chain = backend()
        address = get_wallet_address()
        expected = rate.mu_to_satoshi(amount)
        min_conf = MIN_CONFIRMATIONS()

        confirmed = set()
        for entry in chain.list_received(address, min_conf):
            for tx_id in entry.get("txids") or []:
                confirmed.add(tx_id)
                try:
                    transaction = chain.raw_transaction(tx_id)
                except BackendUnavailable as e:
                    # Could not look, which is not the same as "did not pay": leave the
                    # rest of the candidates a chance rather than answering no.
                    LOGGER(f"Could not read bitcoin tx {tx_id}: {e}")
                    continue
                if token not in _op_return_tokens(transaction):
                    continue
                paid = _paid_to_script(transaction, script_hex)
                if paid >= expected:
                    LOGGER(
                        f"Bitcoin payment for token {token} verified: "
                        f"{satoshi_to_btc_str(paid)} BTC in {tx_id}."
                    )
                    return True
                LOGGER(
                    f"Insufficient amount for token {token}. Was "
                    f"{satoshi_to_btc_str(paid)} BTC, expected at least "
                    f"{satoshi_to_btc_str(expected)} BTC."
                )
                # Keep looking, like the branch above: one transaction paying too
                # little is not a verdict on the rest. A token can appear in more than
                # one confirmed transaction -- the payer re-pays a token whose `Payable`
                # went unacknowledged -- and deciding on the first would reject a
                # payment another transaction covers in full.
                continue

        if _accept_early_payment(chain, address, token, script_hex, expected,
                                 min_conf, skip=confirmed):
            return True
        LOGGER(f"No confirmed bitcoin transaction carries the token {token}.")
        return False
    except PaymentNotConfirmed as e:
        # Not a "no": the deposit token stays pending (#626).
        LOGGER(str(e))
        raise
    except Exception as e:
        LOGGER(f"Error validating bitcoin payment process: {e}")
        return False


def _accept_early_payment(chain, address: str, token: str, script_hex: str,
                          expected: int, min_conf: int, skip: set) -> bool:
    """Look for a payment of ``token`` that does not have ``min_conf`` confirmations yet.

    Called only when no transaction with ``min_conf`` confirmations paid the token, so
    the payer called `Payable` too early, or never paid. Before #626 both were the same
    "no", and the deposit token was set to 'rejected': a payer that called too early
    lost the payment, with the money already in this node's wallet.

    Raises `PaymentNotConfirmed` for a transaction that carries the token and pays
    **at least** ``expected`` to our script, with fewer than ``min_conf`` confirmations
    (the mempool included). Then the caller keeps the token pending and the payer can
    call again. A transaction that pays too little is not a reason to wait: more
    confirmations do not make it pay more.

    Returns True in one case: the transaction got its confirmations between the two
    reads. It carries the token, pays enough and is confirmed enough, so it is the
    payment. Returns False when there is nothing to wait for; the caller then answers
    "no", as before. A read that fails is the same "no" as before, too.
    """
    try:
        entries = chain.list_received(address, 0)
    except BackendUnavailable as e:
        LOGGER(f"Could not read the unconfirmed payments to {address}: {e}")
        return False
    for entry in entries:
        for tx_id in entry.get("txids") or []:
            if tx_id in skip:
                continue
            try:
                transaction = chain.raw_transaction(tx_id)
            except BackendUnavailable as e:
                LOGGER(f"Could not read bitcoin tx {tx_id}: {e}")
                continue
            if token not in _op_return_tokens(transaction):
                continue
            if _paid_to_script(transaction, script_hex) < expected:
                continue
            try:
                confirmations = int(chain.tx_status(tx_id).get("confirmations", 0) or 0)
            except Exception:
                # It carries the token and pays enough; only the number is unknown.
                confirmations = None
            if confirmations is not None and confirmations < 0:
                # Replaced or reorged out: it will never be confirmed.
                continue
            if confirmations is not None and confirmations >= min_conf:
                LOGGER(
                    f"Bitcoin payment for token {token} verified: {tx_id} reached "
                    f"{confirmations} confirmation(s) during the validation."
                )
                return True
            raise PaymentNotConfirmed(token=token, tx_id=tx_id,
                                      confirmations=confirmations, wanted=min_conf)
    return False


def manager():
    """One periodic tick for this contract: pay what is owed, then sweep what is spare.

    Same order and same reasoning as Ergo's: a donation is a debt this node already
    incurred against payments it was paid, while the sweep only moves its own funds
    between its own wallets and pays nobody.

    The tick is also where a backend that runs something gets to notice it is no longer
    running: a bitcoind core service that died, or never came up because the node was
    started before its network was, is brought back here rather than staying down until
    somebody restarts the daemon.
    """
    _prepare_backend()
    _pay_accrued_donations()
    _sweep_to_cold_wallet()


def _pay_accrued_donations():
    """Pay the donation debt accrued on this contract, if a transaction is worth making.

    The order and the bookkeeping are shared (`donations.payout`); what is Bitcoin's is
    the money -- a fee that moves with the market, the network's dust threshold, how a
    satoshi figure reads, and how to send.
    """
    from src.payment_system.donations import config as donation_config
    from src.payment_system.donations.payout import pay_accrued

    try:
        fee_rate = _fee_rate_sat_vb()
        # Sized for the transaction this payout can actually build -- one output per
        # configured wallet -- rather than for the one-output payment `VSIZE_ESTIMATE`
        # describes. Core charges a rate against the vsize of what it funds, so a
        # reserve taken from a smaller transaction is a fee paid out of the retained hot
        # balance instead of out of the debt, or a `fundrawtransaction` that fails
        # outright where `can_cover` sized the balance against that reserve.
        #
        # Conservative on purpose: `plan_payout` routinely pays fewer wallets than are
        # configured, and over-reserving only leaves a little more accrued for next
        # time, while under-reserving is money the node did not agree to spend.
        fee = int(round(fee_rate * vsize_estimate(
            outputs=max(1, len(donation_config.pay_wallets(LEDGER)))
        )))
    except Exception as e:
        LOGGER(f"Not paying BTC donations this tick: {e}")
        return

    def send(outputs, fee_sat: int) -> str:
        chain = backend()
        # A rate, because a rate is what Core charges against the vsize of the
        # transaction it really builds -- recovered from `fee_sat` against the shape
        # being built here rather than against `VSIZE_ESTIMATE`, which describes a
        # different transaction entirely.
        #
        # `fee_sat` and not the enclosing `fee`: `pay_accrued` passes `plan.fee_native`
        # deliberately, and the two are the same number only for as long as
        # `plan_payout` does not adjust a fee. Held at the market rate read above, so a
        # reserve sized for more wallets than are being paid this tick cannot become a
        # fee above what the network is asking for -- which is also what keeps this
        # under the ceiling `_fee_rate_sat_vb` refuses to cross.
        sat_vb = fee_rate
        if fee_sat > 0:
            sat_vb = min(fee_rate, fee_sat / vsize_estimate(outputs=len(outputs)))
        if len(outputs) == 1:
            address, amount = outputs[0]
            return chain.send_to(address, amount, fee_rate_sat_vb=sat_vb)
        # Several wallets: one transaction with one output each, so a split costs one
        # fee rather than one per recipient.
        return chain.send_many(outputs, fee_rate_sat_vb=sat_vb)

    def can_cover(total_sat: int) -> bool:
        return backend().get_balance(MIN_CONFIRMATIONS()) >= total_sat

    pay_accrued(
        ledger=ledger_tag(),
        contract_hash=CONTRACT_HASH,
        asset=NATIVE_ASSET,
        fee=fee,
        minimum_output=P2WPKH_DUST_SAT,
        min_transfer=btc_to_satoshi(donation_config.min_transfer(LEDGER, NATIVE_ASSET)),
        send=send,
        render=lambda amount: f"{satoshi_to_btc_str(amount)} BTC",
        to_mu=rate.satoshi_to_mu,
        valid_address=lambda address: is_valid_bitcoin_address(address, network=NETWORK()),
        simulate=SIMULATE_PAYMENTS(),
        available=can_cover,
        lock=payment_lock,
    )


def _sweep_to_cold_wallet():
    """Move the wallet's excess to cold storage when both thresholds are met.

    The fee is left to the backend to take out of the swept output rather than reserved
    here against a guessed transaction size. A sweep is the one transaction whose size
    cannot be guessed: it moves most of a balance, so the backend spends however many UTXOs that
    balance happens to be split across, and a fee reserved for one input is a fee the
    retained hot balance ends up paying. Subtracted from the output, the difference
    lands on the amount that leaves -- money already being parted with -- and the hot
    limit is retained whatever the transaction turns out to weigh.
    """
    LOGGER("Exec bitcoin interface manager (cold sweep).")
    try:
        cold_wallet = COLD_WALLET()
        if not cold_wallet:
            LOGGER("No BTC cold wallet configured; skipping sweep.")
            return
        if not is_valid_bitcoin_address(cold_wallet, network=NETWORK()):
            # Refused at load, so this is the config having changed under a running
            # node. Refusing beats sweeping savings to an address nobody can spend.
            LOGGER(
                f"[ERROR] ledgers.bitcoin.payments.COLD_WALLET is not a valid "
                f"{NETWORK()} address; not sweeping."
            )
            return

        chain = backend()
        fee_rate = _fee_rate_sat_vb()
        # Still reserved for the decision, even though Core takes the real one out of
        # the output: an excess worth barely more than a fee is not worth a transaction,
        # and this is the figure that says so.
        fee = int(round(fee_rate * vsize_estimate(outputs=1)))
        sweep_sat = compute_sweep_amount(
            balance=chain.get_balance(MIN_CONFIRMATIONS()),
            hot_limit=btc_to_satoshi(
                env_manager.get("ledgers.bitcoin.payments.HOT_WALLET_LIMITS") or 0
            ),
            min_transfer=btc_to_satoshi(
                env_manager.get("ledgers.bitcoin.payments.COLD_WALLET_MIN_TRANSFER") or 0
            ),
            fee=fee,
            technical_min=P2WPKH_DUST_SAT,
        )
        if sweep_sat is None:
            LOGGER("Nothing to sweep on bitcoin.")
            return
        if SIMULATE_PAYMENTS():
            LOGGER(
                f"SIMULATE_PAYMENTS is on: would sweep "
                f"{satoshi_to_btc_str(sweep_sat)} BTC to {cold_wallet}."
            )
            return

        with payment_lock:
            tx_id = chain.send_to(
                cold_wallet, sweep_sat, fee_rate_sat_vb=fee_rate,
                subtract_fee_from_amount=True,
            )
        LOGGER(
            f"Cold sweep tx -> {tx_id}: {satoshi_to_btc_str(sweep_sat)} BTC to "
            f"{cold_wallet}, less the fee at {fee_rate:.2f} sat/vB."
        )
    except Exception as e:
        LOGGER(f"Exception on bitcoin cold sweep -> {e}")
