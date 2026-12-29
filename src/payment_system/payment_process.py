from __future__ import annotations
from hashlib import sha3_256
from threading import Thread
from time import monotonic, sleep
from datetime import datetime, timedelta
from threading import Lock
from dataclasses import dataclass
from typing import List, Optional, Tuple
from contextlib import nullcontext
from src.payment_system.exceptions import (
    NOT_CONFIRMED_YET,
    DoubleSpendingAttempt,
    PaymentNotConfirmed,
)
from src.payment_system import payee
from src.payment_system.real_payments import RealPaymentsBlocked, real_payments_blocked
from src.utils.ledger_descriptors import SIMULATED
from src.payment_system.ledger_balancer import ledger_balancer

from protos import celaut_pb2

from src.database.sql_connection import SQLConnection
from src.utils.bee_client import BeeClient

from src.utils import keyvalue
from src.utils import logger as _l
from src.identity.grpc_transport import peer_channel
from src.identity.tls_identity import CertificateError
from src.utils import descriptor_blocks, formal_parts
from src.utils.formal_parts import FormalPartsError
from src.utils.utils import to_amount
from src.utils.monetary import format_mu
from src.database.access_functions.ledgers import get_peer_contract_instances
# Plain constants, no imports of its own, so this cannot be the edge that drags the
# reputation stack (and the JVM behind it) into the payment path -- see
# `_reputation_interface` above, which stays lazy for exactly that reason.
from src.reputation_system.reasons import Reason
from src.utils.config import ConfigManager
from src.utils.java_dependency import JavaDependencyMissing, log_java_dependency_warning
from src.utils.short_key import short_key

env_manager = ConfigManager()

COMMUNICATION_ATTEMPTS = int(env_manager.get("COMMUNICATION_ATTEMPTS"))
COMMUNICATION_ATTEMPTS_DELAY = int(env_manager.get("COMMUNICATION_ATTEMPTS_DELAY"))
# How often the manager loop wakes up when no contract says otherwise, and the floor on
# how often it may. The interval itself is each contract's own -- it used to be read
# from *Ergo's* config block and applied to everybody, so a node with no `ledgers.ergo`
# block could not even import this module.
DEFAULT_MANAGER_ITERATION_TIME = 86400
MIN_MANAGER_QUANTUM = 60

sc = SQLConnection()
deposit_generation_locked = False

# A payee that answers `Payable` with "not confirmed yet" (#626) has kept the deposit
# token pending: its view of the chain is behind ours, or it needs more confirmations
# than it declared. That is not a failed attempt. The payer asks again this many times,
# this many seconds apart -- about two Bitcoin blocks -- before it gives up.
NOT_CONFIRMED_RETRIES = 20
NOT_CONFIRMED_RETRY_DELAY = 60

# How long a sweep waits for in-flight deposits before giving up on this iteration.
DEPOSIT_DRAIN_TIMEOUT = 300

# Fallback for how long a deposit token may sit 'pending' before it is written off,
# used only when no contract says. The real figure comes from the contracts themselves
# (`deposit_token_ttl` below), because how long a payment takes is a property of the
# chain it settles on.
DEFAULT_DEPOSIT_TOKEN_TTL = 3600


def deposit_token_ttl() -> int:
    """How long a pending deposit token is given before it is written off.

    The **maximum** across every contract this node offers, and the reason is a
    limitation worth stating plainly: a deposit token is issued by the *receiver*, in
    `GenerateDepositToken`, before the payer has chosen which payment system to settle
    through -- the token row has no contract on it and cannot have one without a change
    to the wire. So there is no per-token TTL to apply; there is only one deadline, and
    it has to be long enough for the slowest chain someone might pay us on.

    The maximum rather than the minimum, because the two directions are not
    symmetrical. Too short refuses a payment that is already on-chain -- money left the
    payer and no balance arrived, the one direction an accounting error must never fall
    in. Too long only delays this node's own cold-wallet sweep, which pays nobody.

    What *is* per contract is the pause: see `_pause_and_drain_deposits`.
    """
    try:
        ttls = _payment_envs().deposit_token_ttls().values()
    except Exception:
        return DEFAULT_DEPOSIT_TOKEN_TTL
    return max(ttls, default=DEFAULT_DEPOSIT_TOKEN_TTL)

auxiliar_script_reputation = {}
auxiliar_script_reputation_lock = Lock()


@dataclass(frozen=True)
class SettlementPlan:
    """One way to pay a peer: through which contract, and for how much on each side.

    Both figures belong to *this* contract, and that is the point. They used to be
    resolved once, up front, from whichever payment system happened to be picked -- and
    then handed to a loop that was free to settle through a different one. With a single
    contract the two can never disagree. With two they can, silently: the node pays over
    Bitcoin and tells the peer a figure converted at Ergo's rate, so `Payable` claims a
    credit the transaction does not carry and the peer's validator rejects a payment
    that is already on-chain.
    """

    contract_hash: str
    ledger_tag: str
    #: What leaves our wallet, in our MU, after this method's own floors.
    amount: int
    #: What the peer is told to credit, in the peer's MU, at this method's rate.
    peer_amount: int
    #: Which asset this settles in: the chain's reserved symbol for its native unit, or
    #: a token's 64-hex id. A method is ledger + contract + asset, and two assets on one
    #: contract are two different payments with two different rates and two different
    #: floors -- so the plan carries it and every lookup below is keyed by it.
    asset: str = ""

    @property
    def key(self):
        """The payment method this plan settles through."""
        from src.payment_system.contracts.registry import MethodKey

        return MethodKey(self.ledger_tag, self.contract_hash, self.asset)


def _payment_envs():
    from src.payment_system.contracts import envs
    return envs


def _reputation_interface():
    from src.reputation_system import interface
    return interface


def _manager_module():
    from src.manager import manager
    return manager


def _donation_accrual():
    from src.payment_system.donations import accrual
    return accrual


def _ledger_tag(ledger, bibliography=None) -> Optional[str]:
    """The local name ("ergo-mainnet") of a `Contract.Ledger` that a peer sent, if it is ours.

    Only for the incoming side, where a peer sends the whole advertised message. The
    payer's own side already works in local names: that is what
    `get_peer_contract_instances` yields.

    None unless the message declares the same ledger this node settles on, by its formal
    (``ledger_descriptors.own_payment_ledger``): a payer that means another network,
    other units or another way to bind a deposit token -- or that does not say -- is not
    paying into this node's ledger, whatever its tag says. The payer's own payee
    parameters (its ``min_confirmations`` xattr) are not compared: they say how the
    payer is paid, not how it pays (#626).

    ``bibliography`` is the one of the `Payment` that holds the ledger
    (``Payment.bibliography``). The references of the ledger index that list, and never
    the files of this node. ``None`` says that the ledger is in catalog form: use it only
    for a ledger that this node built.
    """
    from src.utils.ledger_descriptors import own_payment_ledger

    return own_payment_ledger(ledger, bibliography)


def payment_message(deposit_token: str, amount_mu: int,
                    contract: celaut_pb2.Contract) -> descriptor_blocks.TailBlocks:
    """The `Payment` that a payer sends to `Payable`, with its own bibliography. The texts
    of its documents are not in memory (``descriptor_blocks.TailBlocks``).

    ``contract`` is in catalog form (this node built it from its files). The function does
    not change it. The `Payment` holds a copy with references into
    ``Payment.bibliography``. This node chooses the order of that list. A payee does not
    read the order, and does not use its own files to read a reference.
    """
    # The copy in the message is a new object: the indices are written into it only.
    return descriptor_blocks.TailBlocks(celaut_pb2.Payment(
        amount=to_amount(amount_mu),
        deposit_token=deposit_token,
        contract=contract,
    ))


def payment_bibliography_error(payment: celaut_pb2.Payment) -> Optional[str]:
    """Why ``payment.bibliography`` cannot be used, or None when it is valid.

    The rules are the ones of every artifact: each reference of the ledger, of the
    protocol and of the entries is in range, the references have no cycle, and each formal
    is in normal form.
    """
    holders = [payment.contract.ledger, payment.contract.protocol]
    try:
        formal_parts.validate(holders, list(payment.bibliography))
    except FormalPartsError as e:
        return str(e)
    return None


def _address_of(script) -> Optional[str]:
    """Where a payment went, in the form `contract_instance.address` stores it.

    `get_peer_contract_instances` hands back the raw propositionBytes it decoded out of
    that column's hex, so re-encoding is what keeps the two joinable. Deriving the
    base58 address instead would need the JVM, on a path that already has the money out
    the door and must not be able to fail.
    """
    if isinstance(script, bytes):
        return script.hex() or None
    return script or None


def generate_deposit_token(account_id: str) -> str:
    """``account_id`` is a client_id or the token of a local instance (#630)."""
    if not env_manager.get("client.ACCEPT_NEW_DEPOSITS", True):
        raise Exception("This node is not accepting new deposits.")
    if deposit_generation_locked:
        raise Exception("Deposit generation locked. Try later.")
    _l.LOGGER("Generate deposit token.")
    deposit_token = sc.add_deposit_token(account_id=account_id, status='pending')
    _l.LOGGER(f"Deposit token {deposit_token} generated.")
    return deposit_token


# Helper function to obtain a verified channel to a peer
def __get_channel(peer_id):
    try:
        return peer_channel(peer_id=peer_id)
    except (ConnectionError, CertificateError) as e:
        # Same contract as before -- callers treat None as "cannot reach this peer" --
        # but a certificate that does not prove `peer_id` now lands here too: this
        # channel is what `pay` sends money over, so an unverified answer is not a peer.
        _l.LOGGER(f"No verified channel to peer {short_key(peer_id)}: {e}")
        return None


def __obtain_deposit_token(peer_id) -> Optional[str]:
    client_id: str = _manager_module().get_client_id_on_other_peer(peer_id=peer_id)
    if not client_id:
        _l.LOGGER("No client available.")
        return

    _l.LOGGER(f"Generate deposit token on the peer {short_key(peer_id)} with client {client_id}")

    channel = __get_channel(peer_id)
    if not channel:
        _l.LOGGER("Failed to generate gRPC stub.")
        return

    try:
        return BeeClient.generate_deposit_token(channel, client_id=client_id).token  # type: ignore
    except Exception as e:
        _l.LOGGER(f"Error generating deposit token: {str(e)}")
        return

def __peer_payment_process(peer_id: str, plans: List[SettlementPlan],
                           on_transaction_url=None) -> Optional[SettlementPlan]:
    """Try each plan in turn; the first one that settles and is acknowledged wins.

    **Funding is the selection.** There is no preference policy and none is needed:
    whichever system this node has money on is the one that pays. The loop already
    skipped a contract whose wallet could not fund the amount; what is new is that the
    figures it uses are that contract's own, so the amount the peer is told always
    belongs to the contract that actually settled (#340 §4.4).

    Returns the plan that settled, not just success: the caller has to credit the peer
    the figure *that* contract converted, and with several candidates it cannot know
    which one that was. Truthy on success and ``None`` on failure, so it still reads as
    a boolean at a call site that only asks whether the money moved.
    """
    from src.utils.ledger_descriptors import payment_ledger

    payment_envs = _payment_envs()
    deposit_token = None
    processes = payment_envs.available_payment_process()
    balances = payment_envs.check_sender_balances()

    for plan in plans:
        contract_hash = plan.contract_hash
        method = plan.key
        amount = plan.amount
        peer_amount = plan.peer_amount
        process_payment = processes.get(method)
        if process_payment is None:
            # Shared with the peer, but this node cannot settle it right now -- a
            # runtime that went away between matching and paying.
            _l.LOGGER(f"No payment process available for contract {contract_hash[:6]}.")
            continue

        check_balance = balances.get(method)
        if check_balance and not check_balance(amount):
            _l.LOGGER(
                f"Insufficient balance for contract {contract_hash[:6]}; trying the "
                "next payment system."
            )
            continue

        # With no declaration there is no formal to compare with the rows of the peer, so
        # nothing is paid. Before the token: a plan that cannot pay must not use one.
        declaration = payment_ledger(plan.ledger_tag)
        if declaration is None:
            _l.LOGGER(f"This node does not settle on {plan.ledger_tag}; nothing is paid.")
            continue

        if not deposit_token:
            deposit_token = __obtain_deposit_token(peer_id=peer_id)
            if not deposit_token:
                _l.LOGGER("No deposit token available.")
                return None
            else:
                _l.LOGGER("Deposit token obtained.")
        
        try:
            # Get all available ledgers for this peer and contract
            
            # This method's instances only: on Ergo the assets of one contract share
            # a script and an address, so paying in one asset against another's rows
            # would build the output at the right address for the wrong money.
            # And only the rows of the ledger this node is on: the formal of the row must
            # be this node's (a row stored while this node was on another network of the
            # chain is not one it can pay into).
            scripts = get_peer_contract_instances(
                contract_hash, peer_id, plan.asset, ledger=declaration
            )
            # ``ledger`` below is the local name of the ledger (chain and network), which
            # is all a contract reads.
            ledgers = ledger_balancer(ledger_generator=scripts)
            
            for script, ledger, _asset in ledgers:
                
                with auxiliar_script_reputation_lock:
                    # Check if contract address is in the auxiliar dictionary        TODO use reputation instead.
                    if script in auxiliar_script_reputation:
                        if auxiliar_script_reputation[script] > datetime.now():
                            continue
                        else:
                            del auxiliar_script_reputation[script]

                _l.LOGGER(f"Processing payment: Deposit token: {deposit_token}. Ledger: {ledger}. Contract address: {script}")

                # Process the payment
                # Collects the id of the transaction the contract submits, so the payment
                # can be written down as the thing that actually happened on a chain.
                # A list because the hook is a callback and there is nothing else to
                # carry the value back through the context manager.
                submitted_tx: list = []

                def record(status: str):
                    sc.record_payment(
                        direction='out',
                        status=status,
                        amount_mu=amount,
                        tx_id=submitted_tx[-1] if submitted_tx else None,
                        peer_id=peer_id,
                        deposit_token=deposit_token,
                        ledger=ledger or plan.ledger_tag,
                        contract_hash=contract_hash,
                        # Which asset paid it: `amount_mu` is ledger-neutral, and one
                        # contract settles in several assets at several rates.
                        token_id=plan.asset,
                        address=_address_of(script),
                        # What `Payable` tells the peer, so a resumed payment can
                        # tell it the same thing.
                        peer_amount_mu=peer_amount,
                    )

                def set_status(status: str):
                    # The row written at the broadcast moves on. A contract that
                    # reported no transaction (the simulated one) has no such row, and
                    # neither has one whose broadcast row failed to land: both get a
                    # row now, so the outcome is never lost.
                    if not (submitted_tx and
                            sc.set_outgoing_payment_status(submitted_tx[-1], status)):
                        record(status)

                # Whether the network took the transaction. Until it did, a refusal
                # means no money moved.
                sent_tx: list = []

                def on_transaction_id(tx_id: str, sent: bool = True):
                    # Reported twice by a contract: once signed and not yet sent, so the
                    # row exists before any money can move, and once the network took
                    # it. A daemon that stops at any point after the first leaves this
                    # row behind, and `resume_outgoing_payments` finishes it (#523).
                    if sent:
                        sent_tx.append(tx_id)
                    if submitted_tx and submitted_tx[-1] == tx_id:
                        set_status('broadcast')
                        return
                    submitted_tx.append(tx_id)
                    _claim_outgoing(tx_id)
                    record('broadcast' if sent else 'signed')

                try:
                    # Reported against *this* contract: with two payment systems, a
                    # hook resolved from another one would attach a transaction id to
                    # the wrong payment.
                    report_url = getattr(payment_envs, "transaction_url_reporting", None)
                    reporting_context = (
                        report_url(on_transaction_url, method=method)
                        if callable(report_url)
                        else nullcontext()
                    )
                    report_id = getattr(payment_envs, "transaction_id_reporting", None)
                    id_context = (
                        report_id(on_transaction_id, method=method)
                        if callable(report_id)
                        else nullcontext()
                    )
                    # The payee's own payment contract, as it announced it, so the contract
                    # waits for the confirmations the payee needs, not ours (#626).
                    payee_contract = payee.declared_contract(
                        peer_id, ledger or plan.ledger_tag, contract_hash, connection=sc,
                    )
                    with reporting_context, id_context, payee.paying(payee_contract):
                        contract_ledger = process_payment(
                            amount=amount,
                            deposit_token=deposit_token,
                            ledger=ledger,
                            script=script
                        )
                    _l.LOGGER(f"Payment processed. Deposit token: {deposit_token}")
                    # if token_idess and ledger:
                        # update_reputation(=token_idess, amount=10)  # TODO On envs.
                        # update_reputation(=ledger, amount=1)  # TODO On envs.
                except DoubleSpendingAttempt as e:
                    _l.LOGGER(str(e))
                    if submitted_tx:
                        # The node refused the send, so the transaction never existed
                        # on the chain and the next ledger may be tried.
                        set_status('failed')
                        _release_outgoing(submitted_tx[-1])
                    # Internally, the exception updates the wait time to retry the ledger. 
                    # It is not necessary to update its reputation at this point.
                    continue
                except Exception as e:
                    _l.LOGGER(f"Error processing payment for contract {contract_hash}: {str(e)}")

                    if submitted_tx:
                        # The transaction is signed, and may be on the network: either
                        # its confirmation did not arrive in time, or the send failed in
                        # a way that does not say whether the network took it. It is NOT
                        # a failed payment: trying the next ledger would pay a second
                        # time against the same deposit token. The row keeps its state
                        # and the resume carries on waiting, then tells the peer -- or,
                        # for a 'signed' one that never shows up, marks it 'failed'.
                        state = 'broadcast' if sent_tx else 'signed'
                        _l.LOGGER(
                            f"Tx {submitted_tx[-1]} is {state} and not confirmed yet; "
                            "it will be resumed instead of paid again."
                        )
                        _release_outgoing(submitted_tx[-1])
                        resume_outgoing_payments()
                        return None

                    # TODO
                    # In case of failure, we need to handle attempts to retry x times
                    # and if it still fails, leave it until after x time or something similar.
                    # This is auxiliary because ideally, it would be based on its reputation.

                    if script:
                        with auxiliar_script_reputation_lock:  # TODO use reputation instead.
                            if script not in auxiliar_script_reputation:
                                auxiliar_script_reputation[script] = datetime.now()
                            auxiliar_script_reputation[script] += timedelta(seconds=600)  # Adds 10 minutes.

                    # if token_idess and ledger:
                        # update_reputation(=token_idess, amount=-100)  # TODO On envs.
                        # update_reputation(=ledger, amount=-10)  # TODO On envs.
                    continue

                # Past this point the payment exists on the ledger, whatever the peer
                # does next, so both outcomes below are written down. The failing one
                # is the row that matters most: money left this wallet and no balance
                # arrived, and until now that left no trace an operator could read.
                communicated = False
                try:
                    if submitted_tx:
                        set_status('confirmed')
                    communicated = _communicate_outgoing(
                        peer_id, peer_amount, deposit_token, contract_ledger,
                        contract_hash, set_status,
                    )
                except Exception as e:
                    _l.LOGGER(f"Error communicating the payment for contract {contract_hash}: {e}")
                finally:
                    if submitted_tx:
                        _release_outgoing(submitted_tx[-1])
                if communicated:
                    return plan
                if submitted_tx:
                    # Money left for this deposit token. Paying again through the next
                    # ledger would be a second payment for one deposit.
                    return None

            _l.LOGGER(f"No compatible contract found for {contract_hash}")
        except JavaDependencyMissing:
            log_java_dependency_warning(_l.LOGGER, feature="Ergo payments or reputation")
            # Not a bail-out: the JVM is missing for every Ergo-backed contract, but
            # another ledger's plan is still worth trying.
            continue
        except Exception as e:
            _l.LOGGER(f"Unhandled exception on payment process for {contract_hash}: {e}")

    _l.LOGGER("No payment system settled this deposit.")
    return None


def _communicate_outgoing(peer_id: str, peer_amount: int, deposit_token: str,
                          contract_ledger: celaut_pb2.Contract, contract_hash: str,
                          set_status, penalize: bool = True) -> bool:
    """Tell the peer about a confirmed payment, and write down how that went.

    Shared by a payment made now and by one resumed after a restart, so both end in the
    same two states. ``penalize`` is False for a resumed payment past its deposit
    token's lifetime: the peer may have written the token off by then, and the delay
    was this node's, not the peer's.
    """
    if __attempt_payment_communication(peer_id, peer_amount, deposit_token, contract_ledger):
        set_status('communicated')
        _reputation_interface().update_peer_reputation(
            peer_id=peer_id, amount=10,  # TODO On envs.
            reason=Reason.PAYMENT_COMMUNICATED
        )
        return True
    _l.LOGGER(f"Failed to communicate payment for contract {contract_hash}")
    set_status('unacknowledged')
    if penalize:
        _reputation_interface().update_peer_reputation(
            peer_id=peer_id, amount=-100,  # TODO On envs.
            reason=Reason.PAYMENT_UNACKNOWLEDGED
        )
    return False


# Transactions some thread of this process is already waiting on. A payment being made
# now has a 'broadcast' row too, and a resume that picked it up as well would send the
# peer a second `Payable` for it. Empty at startup, which is what lets every row a
# stopped daemon left behind be resumed.
_outgoing_in_flight: set = set()
_outgoing_in_flight_lock = Lock()

# How long a resume waits between two failed reads of the chain (an explorer or a
# backend that is down), so it does not spin until the deposit token expires.
RESUME_RETRY_DELAY = 60


def _claim_outgoing(tx_id: str) -> bool:
    """Mark ``tx_id`` as waited on by this thread. False if another thread has it."""
    with _outgoing_in_flight_lock:
        if tx_id in _outgoing_in_flight:
            return False
        _outgoing_in_flight.add(tx_id)
        return True


def _release_outgoing(tx_id: str) -> None:
    with _outgoing_in_flight_lock:
        _outgoing_in_flight.discard(tx_id)


def resume_outgoing_payments() -> int:
    """Finish the outgoing payments left between the broadcast and `Payable` (#523).

    A payment is two steps: the transaction goes on the network, and once it is
    confirmed the peer is told with `Payable`. Its row is written as 'signed' before
    the send, so even a stop right after the send leaves the id behind. The wait in between is long (up to
    twenty minutes on Ergo, an hour on Bitcoin), and a daemon that stopped in it --
    restart, upgrade, crash -- used to lose the payment: the money was on-chain and
    the peer never credited it. The row is written at the broadcast now, so it can be
    finished here: wait for the confirmation, then send the `Payable` the interrupted
    payment would have sent.

    One thread per payment, because each one may wait for a long time. Returns how
    many it started. Called at startup, and by a payment whose own wait ran out.
    """
    started = 0
    for row in sc.outgoing_payments_to_resume():
        tx_id = row.get('tx_id')
        if not tx_id or not _claim_outgoing(tx_id):
            continue
        _l.LOGGER(f"Resuming the outgoing payment of tx {tx_id} ({row.get('status')}).")
        Thread(target=_resume_outgoing_payment, args=(row,), daemon=True).start()
        started += 1
    return started


def _resume_outgoing_payment(row: dict) -> None:
    """Wait for one broadcast payment, then tell the peer. Releases its claim on exit.

    The wait is retried until the deposit token's lifetime has passed. After that the
    peer has written the token off, so a payment still not confirmed is marked
    'unacknowledged': the row an operator looks for when money left and nothing was
    credited. A payment confirmed late is still communicated -- the peer may yet accept
    it, and asking costs nothing -- but a refusal then is not held against the peer.
    """
    from src.payment_system.contracts.registry import MethodKey

    tx_id = row['tx_id']
    started = monotonic()

    def age() -> float:
        return float(row.get('age_seconds') or 0) + (monotonic() - started)

    def set_status(status: str):
        sc.set_outgoing_payment_status(tx_id, status)

    try:
        payment_envs = _payment_envs()
        key = MethodKey(row.get('ledger') or "", row.get('contract_hash') or "",
                        row.get('token_id') or "")
        ttl = payment_envs.deposit_token_ttls().get(key, DEFAULT_DEPOSIT_TOKEN_TTL)
        awaiter = payment_envs.payment_awaiters().get(key)
        if awaiter is None or row.get('peer_amount_mu') is None:
            _l.LOGGER(
                f"Cannot resume tx {tx_id}: its payment method {key} is not offered "
                "by this node now, or the row has no amount for the peer."
            )
            if age() > ttl:
                set_status('unacknowledged')
            return

        script = bytes.fromhex(row.get('address') or "")
        # As in a payment made now: wait for the payee's confirmations (#626).
        payee_contract = payee.declared_contract(
            row.get('peer_id') or "", row.get('ledger') or "", row.get('contract_hash') or "",
            connection=sc,
        )
        contract_ledger = None
        while contract_ledger is None:
            try:
                with payee.paying(payee_contract):
                    contract_ledger = awaiter(tx_id=tx_id, script=script)
            except JavaDependencyMissing:
                log_java_dependency_warning(_l.LOGGER, feature="Ergo payments or reputation")
                return
            except Exception as e:
                if age() > ttl:
                    # A 'signed' transaction may never have reached the network: the
                    # daemon stopped before the send, or the send failed. One that has
                    # not shown up by now is taken as never sent, and no money moved.
                    final = 'failed' if row.get('status') == 'signed' else 'unacknowledged'
                    _l.LOGGER(
                        f"Tx {tx_id} is still not confirmed after the deposit token's "
                        f"lifetime ({ttl}s): {e}. Marked {final}."
                    )
                    set_status(final)
                    return
                _l.LOGGER(f"Tx {tx_id} is not confirmed yet ({e}); waiting again.")
                sleep(RESUME_RETRY_DELAY)

        if row.get('status') != 'confirmed':
            set_status('confirmed')
        if _communicate_outgoing(
            row['peer_id'], int(row['peer_amount_mu']), row['deposit_token'],
            contract_ledger, row.get('contract_hash') or "", set_status,
            penalize=age() <= ttl,
        ):
            _l.LOGGER(f"Resumed payment of tx {tx_id} communicated to {short_key(row['peer_id'])}.")
    except Exception as e:
        _l.LOGGER(f"Failed to resume the outgoing payment of tx {tx_id}: {e}")
    finally:
        _release_outgoing(tx_id)


# Helper function for payment communication retries
def __attempt_payment_communication(peer_id: str, peer_amount: int, deposit_token: str, contract_ledger: celaut_pb2.Contract) -> bool:
    """``peer_amount`` is in the *peer's* MU: MU is an internal unit, so the figure
    a peer is told has to be on its own scale (see ``__deposit_amounts``).
    """
    attempt = 0
    not_confirmed = 0
    while attempt < COMMUNICATION_ATTEMPTS:
        try:
            channel = __get_channel(peer_id)
            if not channel:
                _l.LOGGER(f"Failed to get gRPC stub for peer {short_key(peer_id)}")
                return False

            # The same client the deposit token was issued to (__obtain_deposit_token):
            # stored by then, so this reads it back rather than minting another.
            client_id = _manager_module().get_client_id_on_other_peer(peer_id=peer_id)
            if not client_id:
                _l.LOGGER(f"No client_id at peer {short_key(peer_id)} to communicate the payment with.")
                return False

            BeeClient.payable(
                channel, payment_message(deposit_token, peer_amount, contract_ledger),
                client_id=client_id)

            _l.LOGGER(f"Payment of {peer_amount} (peer MU) to {short_key(peer_id)} communicated successfully.")
            return True
        except Exception as e:
            if NOT_CONFIRMED_YET in str(e) and not_confirmed < NOT_CONFIRMED_RETRIES:
                # The payee kept the deposit token pending (#626): ask again later. Not
                # an attempt and not a fault of the peer -- its view of the chain can
                # be a block behind ours.
                not_confirmed += 1
                _l.LOGGER(
                    f"{short_key(peer_id)} says the payment is {NOT_CONFIRMED_YET} "
                    f"({not_confirmed}/{NOT_CONFIRMED_RETRIES}); asking again in "
                    f"{NOT_CONFIRMED_RETRY_DELAY}s."
                )
                sleep(NOT_CONFIRMED_RETRY_DELAY)
                continue
            # A peer that will not take our `Payable` call is the peer failing us, so
            # this is a peer penalty and is written as one. It used to be handed to
            # `update_vmachine_reputation` with a peer id in the vmachine argument,
            # which meant it landed nowhere at all.
            _reputation_interface().update_peer_reputation(
                peer_id=peer_id, amount=-1,  # TODO On envs.
                reason=Reason.PAYMENT_CALL_FAILED
            )
            attempt += 1
            _l.LOGGER(f"Communication attempt {attempt} failed: {str(e)}")
            if attempt >= COMMUNICATION_ATTEMPTS:
                _l.LOGGER(f"Max communication attempts reached for {short_key(peer_id)}.")
                return False
            sleep(COMMUNICATION_ATTEMPTS_DELAY)
    return False


def __settlement_plans(peer_id: str, amount: int, *, floor: bool,
                       method=None) -> Tuple[List[SettlementPlan], List[str]]:
    """One :class:`SettlementPlan` per shared payment system, and why any were dropped.

    In the order the payer should try them (see `matching_payment_systems`), each with
    its own floors applied and its own rate used for the peer's figure. Every part of
    that is per system, because every part of it differs per chain: a fee, a minimum
    output, and how many of the peer's MU one unit buys.

    ``floor`` is the same flag that already separates the two callers. The automatic
    refill named no figure, so it is raised -- to a full deposit for that system, and
    then to that ledger's minimum output if it is still below it. An operator who typed
    an amount gets that amount or a reason, never a larger payment they did not ask for.

    The peer's figure rounds down: its validator checks the payment is worth at least
    the MU it is asked to credit, and claiming one MU more than the transaction carries
    would have it reject a payment already on-chain.

    ``method`` restricts the walk to one payment method, for a caller who named one
    rather than leaving the choice to funding. Without it the flag would only pick the
    rate the typed amount is read at while the payment still settled through whichever
    method happened to be funded first -- so `nodo pay --payment-method ergo:SigUSD 5`
    could convert five SigUSD and pay that many MU worth of ERG. A named method that is
    not shared with the peer comes back as a refusal, never as a fallback to the others.

    Returns an empty list rather than raising when no system can carry the amount; the
    reasons come back alongside so a caller can tell an operator which floor stopped it.
    Raises only when there is no shared system at all.
    """
    from src.payment_system.deposits import full_deposit_mu
    from src.payment_system.mu_conversion import convert_mu, matching_payment_systems

    payment_envs = _payment_envs()
    # With SIMULATE_PAYMENTS only the simulated contract can be shared (#871).
    systems = matching_payment_systems(peer_id, connection=sc)

    floors_by_contract = payment_envs.settlement_floors()
    plans: List[SettlementPlan] = []
    refusals: List[str] = []

    if method is not None:
        wanted = [system for system in systems if system.key == method]
        if not wanted:
            offered = ", ".join(str(system.key) for system in systems) or "none"
            refusals.append(
                f"{method} is not a payment method shared with this peer; it shares "
                f"{offered}"
            )
            return [], refusals
        systems = wanted

    for system in systems:
        where = str(system.key)
        system_amount = int(amount)
        try:
            if floor:
                system_amount = max(system_amount, full_deposit_mu(system))
            read_floors = floors_by_contract.get(system.key)
            minimum_output_mu = read_floors()[1] if read_floors else 0
        except Exception as e:
            # A moving fee that cannot be read right now, or a contract that has gone
            # away since the systems were matched. The others are still worth trying.
            refusals.append(f"{where}: could not read what it can settle ({e})")
            continue

        if system_amount < minimum_output_mu:
            if not floor:
                refusals.append(
                    f"{where}: {format_mu(system_amount)} is below the smallest output "
                    f"it can create ({format_mu(minimum_output_mu)}), so it cannot be "
                    "settled at all"
                )
                continue
            _l.LOGGER(
                f"Raising the automatic deposit for {short_key(peer_id)} on {where} from "
                f"{format_mu(system_amount)} to {format_mu(minimum_output_mu)}: below "
                "that the ledger refuses to create the output at all."
            )
            system_amount = minimum_output_mu

        peer_amount = convert_mu(
            system_amount,
            from_mu_per_unit=system.local_mu_per_unit,
            to_mu_per_unit=system.peer_mu_per_unit,
        )
        if peer_amount <= 0:
            refusals.append(
                f"{where}: {format_mu(system_amount)} is worth less than a single one "
                "of the peer's MU"
            )
            continue

        plans.append(SettlementPlan(
            contract_hash=system.contract_hash,
            ledger_tag=system.ledger_tag,
            asset=system.asset,
            amount=system_amount,
            peer_amount=peer_amount,
        ))

    return plans, refusals


def deposit_refusal_reason(peer_id: str, amount: int, method=None) -> Optional[str]:
    """Why ``amount`` of our MU cannot be deposited on ``peer_id``, or None if it can.

    The same check `increase_deposit_on_peer` makes, offered up front so a command can
    print the reason to the operator instead of a bare failure. Runs the real thing
    rather than re-deriving the floors, so the message an operator reads cannot drift
    from the rule that actually stops the payment.

    "Can" means *any* shared payment system can carry it: a figure below Bitcoin's dust
    limit is not refused when the same peer also accepts ERG. When none can, every
    reason is reported rather than the first, because an operator choosing a new amount
    needs to know which floor to clear.

    ``method`` narrows "any" to the one payment method the caller named, so a command
    that asked for a method is told about *that* method's floor rather than being
    cleared by a floor it will not settle against.

    Reads only local rows -- no wallet, no chain, no deposit token.
    """
    try:
        plans, refusals = __settlement_plans(
            peer_id=peer_id, amount=int(amount), floor=False, method=method
        )
    except ValueError as exc:
        return str(exc)
    if plans:
        return None
    reasons = "; ".join(refusals) or f"no payment system can settle {format_mu(int(amount))}"
    # Said once, about the whole answer rather than about each reason: what an operator
    # needs to know is that the refusal happened before anything touched a chain.
    return f"{reasons}; nothing was broadcast"


def increase_deposit_on_peer(peer_id: str, amount: int, on_transaction_url=None,
                             floor: bool = False, method=None) -> bool:
    """Deposit ``amount`` MU with ``peer_id``.

    ``amount`` is in *our* MU. What the peer is told is not: see `__deposit_amounts`.

    ``floor`` raises the amount to a full deposit when it is smaller, and belongs to the
    *automatic* refill only (``maintain.peer_deposits``), where nobody named a figure and
    a transfer worth less than its own fee is simply waste. An operator who typed an
    amount otherwise gets that amount, and `parse_to_mu` refuses to round their figure
    two calls earlier.

    ``floor`` carries the same meaning down into `__deposit_amounts`, which checks the
    ledger's *minimum output* -- the point below which no transaction can be built at
    all. An automatic refill is raised to it; a figure an operator typed is refused,
    before a deposit token is issued or the wallet is touched, rather than broadcast
    and rejected on-chain.

    ``method`` settles through that payment method -- ``(ledger, contract, asset)`` --
    and through no other. It is for the operator who named one on the command line,
    whose amount was read in that method's own unit; without it the walk is free to
    settle through a different one, which would move a figure typed in one currency
    over another. Left unset, funding is the selection: the walk tries each shared
    method in candidate order and settles through the first it can fund, which is what
    the automatic refill wants, having typed no unit at all.

    Both floors are derived from what the ledger can settle, not configured; see
    src/payment_system/deposits.py.
    """
    try:
        plans, refusals = __settlement_plans(
            peer_id=peer_id, amount=int(amount), floor=floor, method=method
        )
    except ValueError as exc:
        _l.LOGGER(f"Cannot deposit on peer {short_key(peer_id)}: {exc}.")
        return False
    if not plans:
        for refusal in refusals:
            _l.LOGGER(f"Cannot deposit on peer {short_key(peer_id)}: {refusal}.")
        return False
    for refusal in refusals:
        # Not fatal: another system can carry it. Still worth reading -- it is the
        # difference between "this peer is expensive to pay" and "this peer is unpayable".
        _l.LOGGER(f"Skipping a payment system for peer {short_key(peer_id)}: {refusal}.")

    _l.LOGGER(
        "Increase deposit on peer {} by {} (credited there as {} of its own MU), "
        "through {}".format(
            peer_id,
            format_mu(plans[0].amount),
            plans[0].peer_amount,
            " or ".join(
                f"{plan.ledger_tag}/{plan.contract_hash[:12]}"
                for plan in plans
            ),
        )
    )
    try:
        settled = __peer_payment_process(
            peer_id=peer_id,
            plans=plans,
            on_transaction_url=on_transaction_url,
        )
        if settled:
            # The peer's MU, because that is the scale `balance_on_other_peer` reads
            # back from its Metrics and the scale `delegate_execution` compares a cost
            # against -- and *this* contract's conversion of it, because a figure from
            # another candidate would credit the peer an amount its own validator never
            # saw.
            # Paying a peer is choosing it: one learned via gossip is eligible for
            # the automatic refill from here on (issue #427).
            sc.mark_peer_chosen(peer_id=peer_id)
            if sc.add_balance_to_peer(peer_id=peer_id, balance_mu=settled.peer_amount):
                return True
            else:
                _l.LOGGER(f'Failed to update the balance for peer {short_key(peer_id)} on DB')
                return False
        else:
            _l.LOGGER(f'Failed to add balance to peer {short_key(peer_id)}')
            return False
    except Exception as e:
        _l.LOGGER(f'Error increasing deposit on peer {short_key(peer_id)}: {e}')
        return False


# Deposit tokens a ``validate_payment_process`` call is working on right now. The
# gateway serves ``Payable`` from many threads, and the validators only look for the
# payment, they do not spend it: without a claim, N calls with one token all see it
# pending, all find the same box and all credit the client (issue #601). The status
# cannot carry the claim -- the column only holds pending/payed/rejected, and the
# sweep waits on 'pending' until the validation ends -- so it is held here.
_deposit_claims = set()
_deposit_claims_lock = Lock()

# Deposit tokens of a payment on a chain that was refused because the node simulates, and
# that already have their row. The payer calls `Payable` more than one time.
_refused_while_simulating = set()


def validate_payment_process(amount: int, ledger: celaut_pb2.Descriptor, contract: bytes,
                             script: bytes, token: str, asset: str = "",
                             bibliography=None, xattrs=()) -> bool:
    """Prove and credit one incoming payment.

    ``token`` is the *deposit* token -- the local UUID the payer wrote into the box'
    R4, which is what links the payment back to the client who made it. ``asset`` is
    the thing being paid *in*: the ledger's native unit ("ERG") or a token id. Two
    different things have historically been called "token" around this code; these two
    names are the distinction, and only the second one is money.

    ``bibliography`` is ``Payment.bibliography``: the list that the references of
    ``ledger`` index. ``None`` says that ``ledger`` is in catalog form (this node built it).

    ``xattrs`` are the values of ``Payment.xattrs`` that the payer sent. The validator
    of the payment method gets them as a ``{key: bytes}`` dict.
    """
    if not sc.deposit_token_exists(token_id=token, status='pending'):
        raise Exception(f"Deposit token {token} doesn't exists.")
    if real_payments_blocked():
        _refuse_real_payment(amount, ledger, contract, token, asset, bibliography)
    with _deposit_claims_lock:
        if token in _deposit_claims:
            raise Exception(f"Deposit token {token} is already being validated.")
        _deposit_claims.add(token)
    try:
        return _validate_claimed_payment(amount, ledger, contract, script, token, asset,
                                         bibliography, xattrs)
    finally:
        with _deposit_claims_lock:
            _deposit_claims.discard(token)


def _refuse_real_payment(amount: int, ledger: celaut_pb2.Descriptor, contract: bytes,
                         token: str, asset: str, bibliography) -> None:
    """Raise :class:`RealPaymentsBlocked` if this is a payment on a chain (#871).

    The money of the payer can be on the chain already: the token was given before the flag
    was on, or the payer has an old announcement of this node. So the refusal is not silent.
    The payer gets this error, and this node writes a 'rejected' row with the deposit token.
    The token stays 'pending': a new call before it expires, with the flag off, is credited.
    """
    ledger_tag = _ledger_tag(ledger, bibliography)
    if not ledger_tag or ledger_tag == SIMULATED:
        return
    reason = (
        f"SIMULATE_PAYMENTS is on: this node does not accept a payment on {ledger_tag}. "
        f"Deposit token {token} is not credited."
    )
    _l.LOGGER(reason)
    with _deposit_claims_lock:
        recorded = token in _refused_while_simulating
        _refused_while_simulating.add(token)
    if not recorded:
        sc.record_payment(
            direction='in',
            status='rejected',
            amount_mu=amount,
            account_id=sc.account_id_from_deposit_token(token_id=token),
            deposit_token=token,
            ledger=ledger_tag,
            contract_hash=sha3_256(contract).hexdigest() if contract else None,
            token_id=asset,
        )
    raise RealPaymentsBlocked(reason)


def _validate_claimed_payment(amount: int, ledger: celaut_pb2.Descriptor, contract: bytes,
                              script: bytes, token: str, asset: str = "",
                              bibliography=None, xattrs=()) -> bool:
    # The wire carries the whole `Contract.Ledger` a peer advertises. It is checked
    # against this node's own declaration of that ledger and reduced to its local name
    # here, once; everything below this line works in local names.
    ledger_tag: str = _ledger_tag(ledger, bibliography) or ""
    # Resolved once, up front, because the payment record needs it whichever way the
    # validation goes -- a deposit we refused is exactly the one a client will ask about.
    try:
        account_id: Optional[str] = sc.account_id_from_deposit_token(token_id=token)
    except Exception:
        account_id = None

    try:
        _r = bool(account_id) and __check_payment_process(
            amount=amount, ledger=ledger_tag, token=token,
            contract=contract, script=script, asset=asset, xattrs=xattrs,
        ) and _manager_module().increase_local_balance_for_client(
            account_id=account_id, amount_mu=amount,
            detail={"deposit_token": token, "ledger": ledger_tag},
        )  # TODO allow for containers too.
    except PaymentNotConfirmed:
        # The payment exists and is not confirmed enough yet (#626). That is not a
        # refusal: the token stays 'pending', nothing is recorded, and the payer can
        # call again before the token expires. Before, the token was set to 'rejected'
        # here and the money stayed with this node with no credit for anybody.
        _l.LOGGER(f"Deposit token {token} stays pending: its payment is {NOT_CONFIRMED_YET}.")
        raise
    except: _r = False
    sc.update_deposit_token(token_id=token, status="payed" if _r else "rejected")
    contract_hash = sha3_256(contract).hexdigest() if contract else None
    if _r:
        # A share of what just arrived is owed as a donation, in the asset it arrived
        # in. Accrued here rather than paid here: see `donations.accrual`.
        _donation_accrual().accrue(
            amount_mu=amount,
            ledger=ledger_tag,
            contract_hash=contract_hash,
            asset=asset,
        )
    # No tx id: an incoming payment is proved by an unspent box carrying the deposit
    # token in R4, and the transaction that created that box is not part of the proof.
    # The token is the link back to whoever paid, and it is on the row.
    sc.record_payment(
        direction='in',
        status='accepted' if _r else 'rejected',
        amount_mu=amount,
        account_id=account_id,
        deposit_token=token,
        ledger=ledger_tag,
        contract_hash=contract_hash,
        token_id=asset,
    )
    _l.LOGGER(f"Pending deposit tokens updated, there are still {len(sc.get_deposit_tokens(status='pending'))} tokens in the queue.")
    return _r


def __check_payment_process(amount: int, ledger: str, token: str,
                            contract: bytes, script: bytes, asset: str = "",
                            xattrs=()) -> bool:
    _l.LOGGER('Check payment process to ' + token + ' of ' + str(amount))
    if not sc.deposit_token_exists(token_id=token, status='pending'):
        _l.LOGGER(f"No token {token} in pending deposit_tokens")
        return False

    account_id = sc.account_id_from_deposit_token(token_id=token)
    # The account is a client or a local instance (#630).
    if not sc.payable_account(account_id):
        _l.LOGGER(f"Account {account_id} is neither a client nor a local instance.")
        return False

    from src.payment_system.contracts.registry import MethodKey

    # Keyed by the method the payment names, not by the contract: on Ergo one contract
    # validates ERG and every token at the same address, and each has its own rate, so
    # the wrong validator would check the amount against the wrong money.
    key = MethodKey(ledger, sha3_256(contract).hexdigest(), asset)
    validators = _payment_envs().payment_process_validators()
    _validator = validators.get(key)
    if _validator is None:
        _l.LOGGER(f"No payment method registered for {key}; refusing the deposit.")
        return False
    return _validator(amount, token, ledger, script, dict(keyvalue.items(xattrs)))


def _pause_and_drain_deposits(timeout: int = DEPOSIT_DRAIN_TIMEOUT) -> bool:
    """Stop issuing deposit tokens and wait for the in-flight ones to settle.

    Ergo's ``manager`` sweeps the wallet by SPENDING its boxes, while its
    ``payment_process_validator`` proves an incoming payment by finding an *unspent*
    box carrying the deposit token in R4. A sweep that consumes that box turns a
    client's honest payment into a rejected one, so no sweep may run while a deposit is
    still in flight. Generation is paused for the wait because otherwise a busy node
    never reaches zero pending.

    **This is Ergo's problem, not every chain's.** A contract that proves payment from a
    confirmed transaction -- Bitcoin's does -- needs no pause at all, and must not be
    given one: its confirmations routinely take longer than this wait is bounded by, so
    being dragged in would mean its manager never runs on a busy node. Which contracts
    need it is theirs to declare (`envs.needs_unspent_proof`), and
    `__manage_interfaces` runs the rest outside the pause entirely.

    Tokens past `deposit_token_ttl()` are written off first, since a client's
    ``Payable`` call is the only thing that ever moves one out of 'pending'; without
    that, a single deposit nobody paid would block every future sweep. The timeout
    still bounds this iteration, for a token too young to expire but already dead:
    returning False skips the sweep, rather than wedging this thread and -- with
    generation paused -- locking out every future deposit as well.
    """
    global deposit_generation_locked
    deposit_generation_locked = True
    expired = sc.expire_pending_deposit_tokens(deposit_token_ttl())
    if expired:
        _l.LOGGER(
            f"Expired {expired} deposit token(s) left unpaid for over "
            f"{deposit_token_ttl()}s."
        )
    deadline = monotonic() + timeout
    while sc.get_deposit_tokens(status="pending"):
        if monotonic() >= deadline:
            return False
        sleep(1)
    return True


def _run_managers(managers: dict, last_run: Optional[dict] = None) -> None:
    """Run each contract's periodic job, letting one failure not stop the others.

    ``last_run`` is stamped here, per contract, once that contract has actually had its
    turn -- and not by the caller before the run. The two differ whenever a contract
    does not get to run at all: the drain below can time out and send the paused
    contracts away untouched, and stamped in advance they are recorded as having run, so
    `_due_managers` skips them until a whole interval has passed. That is a day by
    default, and with Bitcoin registered it stops being rare -- `deposit_token_ttl()` is
    the maximum across contracts, so one pending Bitcoin deposit holds the pending set
    non-empty for hours.

    Stamped after the call rather than before it, including when the job raised: what
    the interval bounds is how often this node spends money reading a chain, and a
    contract whose backend is down would otherwise be retried every quantum.
    """
    for key, _manage in managers.items():
        if not callable(_manage):
            _l.LOGGER(f"Warning: {_manage} is not callable.")
            continue
        try:
            _manage()
        except JavaDependencyMissing:
            log_java_dependency_warning(_l.LOGGER, feature="Ergo payments or reputation")
        except Exception as e:
            _l.LOGGER(f"Exception on manage interface {key}. {str(e)}")
        finally:
            if last_run is not None:
                last_run[key] = monotonic()


def _manager_quantum(intervals: dict) -> int:
    """How long to sleep before looking again.

    The shortest interval any contract asked for, floored so a misconfigured second
    means a tick a minute rather than a busy loop. One loop with a quantum rather than
    a thread per contract: the pause below is a node-wide state, and two threads
    entering it would take turns locking each other out of deposit generation.
    """
    if not intervals:
        return DEFAULT_MANAGER_ITERATION_TIME
    return max(MIN_MANAGER_QUANTUM, min(intervals.values()))


def _due_managers(managers: dict, intervals: dict, last_run: dict, now: float) -> dict:
    """The contracts whose own interval has elapsed. Never raises.

    A contract that declares no interval runs every quantum, which is the old
    behaviour for anything that does not say.
    """
    due = {}
    for hash_, manage in managers.items():
        interval = intervals.get(hash_)
        previous = last_run.get(hash_)
        if interval is None or previous is None or now - previous >= interval:
            due[hash_] = manage
    return due


def __manage_interfaces():
    global deposit_generation_locked
    last_run: dict = {}
    while True:
        payment_envs = _payment_envs()
        try:
            intervals = payment_envs.manager_iteration_times()
        except Exception:
            intervals = {}
        sleep(_manager_quantum(intervals))

        managers = payment_envs.manage_interfaces()
        managers = _due_managers(managers, intervals, last_run, monotonic())
        if not managers:
            continue
        _l.LOGGER("Execute payment manager iteration.")
        try:
            pausing = set(payment_envs.needs_unspent_proof())
        except Exception:
            # A registry that cannot answer is treated as "everything needs the pause",
            # which is the old behaviour and the cautious direction: a sweep that runs
            # when it should not have can turn an honest payment into a rejected one.
            pausing = set(managers)

        # The contracts that do not need an unspent output run first and unconditionally.
        # They must not wait behind a pending deposit token: on a chain whose
        # confirmations take longer than the drain timeout, a busy node would never
        # reach zero pending and their donations and sweeps would simply never happen.
        _run_managers(
            {k: v for k, v in managers.items() if k not in pausing}, last_run
        )

        paused_managers = {k: v for k, v in managers.items() if k in pausing}
        if not paused_managers:
            continue

        try:
            if not _pause_and_drain_deposits():
                _l.LOGGER(
                    f"{len(sc.get_deposit_tokens(status='pending'))} deposit token(s) still "
                    "pending after the drain timeout; skipping this iteration for the "
                    "contracts that prove payment from an unspent output, so their boxes "
                    "stay unspent."
                )
                continue

            _l.LOGGER("No pending deposit token, now payment interfaces can be managed.")
            _run_managers(paused_managers, last_run)
        finally:
            deposit_generation_locked = False


def init_interfaces():
    Thread(target=__manage_interfaces, daemon=True).start()
    for key, _init in _payment_envs().init_interfaces().items():
        if callable(_init):
            try:
                _init()
            except JavaDependencyMissing:
                log_java_dependency_warning(_l.LOGGER, feature="Ergo payments or reputation")
            except Exception as e:
                _l.LOGGER(f"Exception on init interface {key}. {str(e)}")
        else:
            _l.LOGGER(f"Warning: {_init} is not callable.")
    # After the contracts are up, because finishing a payment reads their chain. Soon
    # after start rather than on the manager tick: the peer writes off a deposit token
    # after `deposit_token_ttl()`, and a `Payable` sent after that is refused.
    try:
        resumed = resume_outgoing_payments()
        if resumed:
            _l.LOGGER(f"Resuming {resumed} outgoing payment(s) left by a previous run.")
    except Exception as e:
        _l.LOGGER(f"Could not resume the outgoing payments: {e}")
