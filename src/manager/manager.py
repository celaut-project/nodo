from __future__ import annotations
from datetime import datetime, timezone
from uuid import uuid4
from decimal import Decimal, InvalidOperation
from typing import Dict, Generator, Iterable, List, Optional, Tuple
import secrets
import threading
import time

from src.virtualizers.microvm.runtime_state import lost_with_the_host
from src.utils import descriptor_blocks, descriptor_file, descriptor_store, quantities
from src.manager.resources import IOBigData
from protos import celaut_pb2
from protos import registry_pb2

from src.database import ledger
from src.database.sql_connection import (STOP_PENDING_KINDS, STOP_PENDING_UNCREDITED, SQLConnection,
                                         is_peer_available)
from src.tunneling import delegated_endpoints

from src.utils import logger as log
from src.utils import dead_instances
from src.utils.instance_lock import forget as forget_instance_lock, instance_lock
from src.utils import utils
from src.utils.peer_gossip import bibliography_of
from src.utils.received_signed import ReceivedSigned
from src.utils.bee_client import BeeClient
from src.routing import registry as routing
from src.utils.config import ConfigManager
from src.utils.instance_names import normalize_instance_name, random_instance_name
from src.identity.grpc_transport import node_channel, peer_channel
from src.gateway.client_pow import (
    DEFAULT_CLIENTS_PER_DIFFICULTY_STEP,
    DEFAULT_WORK_FREE_CLIENTS,
    DEFAULT_POW_CHALLENGE_VALID_SECONDS,
    local_deadline,
    PoWError,
    current_difficulty,
    is_uuid4_hex,
    make_challenge,
    make_client_id,
    verify_client_id,
    parse_and_verify_challenge,
    required_message,
    server_secret,
    solve_pow,
    verify_solution,
)
from src.utils.utils import (
    from_amount,
    to_amount,
    generate_uris_by_peer_id
)
from src.utils.config import ConfigManager
from src.utils.monetary import free_tier, format_mu
from src.payment_system.mu_conversion import convert_mu, matching_payment_system
from src.virtualizers.interface import remove_firewall_rule
from src.virtualizers.interface import kill
from src.virtualizers.interface import execute as vm_execute
from src.virtualizers.interface import revivable
from src.virtualizers.interface import hotplug
from src.virtualizers.microvm.errors import HostFailure
from src.virtualizers.firewall import (
    TransportProtocol,
    resolve_slot_transport_protocols,
)
from src.utils.short_key import short_key

env_manager = ConfigManager()

# Namespaced, matching where it actually lives in config.yaml and how rpc_tunnel refers
# to it. The bare name resolved to the same value only via ConfigManager's flat-key
# fallback, which searches every section -- fine until two sections hold the name.
# Defaulted off, and matched by config.example.yaml. An empty balance is the
# only thing that reaps an instance nobody stops -- see the maintenance tick in
# `src/manager/maintain.py`, which charges each instance for the interval it just
# held and stops the ones that cannot pay. Debt makes `spend_mu` always succeed,
# which removes that reaper: a config that simply omits the key must not get it.
ALLOW_DEBT = bool(env_manager.get("costs.ALLOW_DEBT", False))
DATABASE_FILE = env_manager.get("DATABASE_FILE")
MIN_SLOTS_OPEN_PER_PEER = env_manager.get("MIN_SLOTS_OPEN_PER_PEER")
MEMSWAP_FACTOR = env_manager.get("MEMSWAP_FACTOR")

DEV_CLIENT_PREFIX = "dev-"
STANDARD_DEV_CLIENT_POOL_SIZE = int(env_manager.get("client.DEV_CLIENT_POOL_SIZE", 1))

sc = SQLConnection()
_INSTANCE_NAME_RANDOM = secrets.SystemRandom()


def resolve_instance_token(reference: str, *, allow_uri_fallback: bool = False) -> Optional[str]:
    resolved = sc.resolve_local_instance_reference(reference=reference)
    if resolved:
        return resolved
    if allow_uri_fallback:
        return sc.get_local_instance_id_by_uri(uri=reference)
    return None


def reserve_instance_name(requested_name: Optional[str] = None) -> str:
    if requested_name:
        normalized = normalize_instance_name(requested_name)
        if sc.local_instance_name_exists(normalized):
            raise ValueError(f"Instance name '{normalized}' is already in use.")
        return normalized

    for _ in range(256):
        candidate = random_instance_name(_INSTANCE_NAME_RANDOM.randrange)
        if not sc.local_instance_name_exists(candidate):
            return candidate
    raise RuntimeError("Unable to generate a unique random instance name.")


def _get_dev_clients_by_prefix(prefix: str) -> List[str]:
    # A `dev-external-<uuid>` row left over from the removed `execute --remote` pool
    # still starts with `dev-`, so it is simply reused as an ordinary dev client.
    # A row from before the tag (issue #727) cannot pass the gate, so it is not a usable
    # dev client: the pool creates a new one in its place.
    return [
        client_id for client_id in sc.get_dev_clients()
        if str(client_id).startswith(prefix) and verify_client_id(str(client_id))
    ]


def _get_client_balance(client_id: str) -> Optional[int]:
    client_balance = sc.get_client_balance(client_id=client_id)
    if not client_balance:
        log.LOGGER(f"Client {client_id} has no readable balance entry. Skipping.")
        return None
    return client_balance[0]


def _target_dev_client_balance(amount_mu: int) -> int:
    """What a dev client has to hold to start something that costs ``amount_mu``.

    The least that clears it: the periodic top-up of an unlimited client
    (`top_up_unlimited_clients`) is what keeps it funded beyond that, to a target, so
    this only has to cover a launch that arrives before the next one. It used to be
    `max(DEV_CLIENT_GAS_AMOUNT, ...)` with DEV_CLIENT_GAS_AMOUNT set to 1e256 -- a
    number chosen to mean "never runs out", which is a flag pretending to be an amount.
    The balance stays a figure a human can read.
    """
    return int(amount_mu) + 1


# The `detail.reason` of the credit that keeps an unlimited client funded.
UNLIMITED_CLIENT_CREDIT = "unlimited_client"

# What the maintenance thread tops an unlimited client up to, in MU, if the operator sets
# nothing: 100 ERG at the default of one MU per nanoERG.
DEFAULT_UNLIMITED_TARGET_BALANCE_MU = 100_000_000_000


def unlimited_target_balance_mu() -> int:
    """The balance the maintenance thread keeps an unlimited client at
    (`client.UNLIMITED_TARGET_BALANCE_MU`). Zero or less turns the top-up off."""
    try:
        return int(env_manager.get(
            "client.UNLIMITED_TARGET_BALANCE_MU", DEFAULT_UNLIMITED_TARGET_BALANCE_MU))
    except (TypeError, ValueError):
        return DEFAULT_UNLIMITED_TARGET_BALANCE_MU


def top_up_unlimited_clients() -> int:
    """Credit every unlimited client that holds less than the target up to it.

    The operator marks a client unlimited (`nodo clients unlimited <id> on`) to say "keep
    this one funded", and the node's own dev clients are unlimited by default. Nobody has
    infinite MU: the balance is a finite figure, each top-up is an ordinary `credit` row
    in the ledger, and what the client spends is booked like any other client's. Turning
    the flag off stops the top-ups and takes nothing back. Returns how many were topped up.
    """
    target = unlimited_target_balance_mu()
    if target <= 0:
        return 0
    topped_up = 0
    for client in sc.get_unlimited_clients():
        missing = target - int(client['balance_mu'])
        if missing <= 0:
            continue
        try:
            sc.move_balance(client['id'], missing, ledger.CREDIT,
                            detail={"reason": UNLIMITED_CLIENT_CREDIT})
            topped_up += 1
        except Exception as e:
            log.LOGGER(f"Could not top up the unlimited client {client['id']}: {e}")
    return topped_up


# The `detail.reason` of the credit that funds a dev client.
DEV_CLIENT_CREDIT = "dev_client"


def _create_dev_client(prefix: str, amount_mu: Optional[int] = None) -> str:
    client_id = make_client_id(uuid4().hex, prefix=prefix)
    sc.add_client(
        client_id=client_id,
        balance_mu=_target_dev_client_balance(amount_mu or 0),
        last_usage=None,
        unlimited=True,
        reason=DEV_CLIENT_CREDIT,
    )
    return client_id


def _fund_dev_client(client_id: str, amount_mu: int) -> None:
    sc.move_balance(client_id, amount_mu, ledger.CREDIT, detail={"reason": DEV_CLIENT_CREDIT})


def _create_verified_dev_client(prefix: str, amount_mu: int) -> str:
    for _ in range(3):
        client_id = _create_dev_client(prefix, amount_mu=amount_mu)
        client_balance = _get_client_balance(client_id=client_id)
        if client_balance is not None and client_balance > amount_mu:
            return client_id
        log.LOGGER(f"Dev client {client_id} was created but not readable. Retrying.")
    raise RuntimeError(f"No dev client available for prefix {prefix}.")


def _ensure_dev_client_pool(prefix: str, pool_size: int) -> List[str]:
    clients = _get_dev_clients_by_prefix(prefix)
    readable_clients: List[str] = []
    for client_id in clients:
        client_balance = _get_client_balance(client_id=client_id)
        if client_balance is None:
            continue
        target_balance = _target_dev_client_balance(0)
        if client_balance < target_balance:
            _fund_dev_client(client_id, target_balance - client_balance)
        readable_clients.append(client_id)
    missing_clients = max(0, pool_size - len(readable_clients))
    for _ in range(missing_clients):
        log.LOGGER(f"Adds dev client for prefix {prefix}.")
        readable_clients.append(_create_verified_dev_client(prefix, amount_mu=0))
    return readable_clients


def ensure_dev_client_pools() -> None:
    _ensure_dev_client_pool(DEV_CLIENT_PREFIX, STANDARD_DEV_CLIENT_POOL_SIZE)


def _acquire_dev_client(prefix: str, pool_size: int, amount_mu: int) -> str:
    clients = _ensure_dev_client_pool(prefix, pool_size)

    for client_id in clients:
        client_balance = _get_client_balance(client_id=client_id)
        if client_balance is not None and client_balance > amount_mu:
            return client_id

    if not clients:
        return _create_verified_dev_client(prefix, amount_mu=amount_mu)

    client_id = clients[0]
    current_balance = _get_client_balance(client_id=client_id)
    if current_balance is None:
        return _create_verified_dev_client(prefix, amount_mu=amount_mu)

    target_balance = _target_dev_client_balance(amount_mu)
    if current_balance < target_balance:
        _fund_dev_client(client_id, target_balance - current_balance)
    return client_id


def get_dev_clients(amount_mu: int) -> Generator[str, None, None]:
    clients = _ensure_dev_client_pool(DEV_CLIENT_PREFIX, STANDARD_DEV_CLIENT_POOL_SIZE)
    for client_id in clients:
        client_balance = _get_client_balance(client_id=client_id)
        if client_balance is None:
            continue
        # The pool only holds `_target_dev_client_balance(0)`, so filtering on the balance
        # alone yields nothing for any real amount. Dev clients are unlimited: raise the
        # one handed out, as `_acquire_dev_client` does. The generator is lazy, so only the
        # clients actually consumed are topped up.
        target_balance = _target_dev_client_balance(amount_mu)
        if client_balance < target_balance:
            _fund_dev_client(client_id, target_balance - client_balance)
        yield client_id


def get_execute_client(amount_mu: int) -> str:
    return _acquire_dev_client(DEV_CLIENT_PREFIX, STANDARD_DEV_CLIENT_POOL_SIZE, amount_mu)
            
def is_dev_client_id(client_id: Optional[str]) -> bool:
    """Whether ``client_id`` names one of this node's own dev clients.

    Existence in the clients table is checked, not just the `dev-` prefix: a client id
    arrives verbatim in the request (see `AbstractInputServiceIterable`), so anything
    that grants a privilege on the strength of one has to be sure this node issued it.
    The uuid4 in a real dev client id is not guessable from outside.
    """
    if not client_id:
        return False
    text = str(client_id)
    if not text.startswith(DEV_CLIENT_PREFIX):
        return False
    try:
        return sc.client_exists(client_id=text)
    except Exception as e:
        log.LOGGER(f"Could not check whether {text} is a dev client: {e}")
        return False


def descends_from_dev_client(id: Optional[str], max_depth: int = 64) -> bool:
    """Whether ``id`` is a dev client, or an instance ultimately launched by one.

    What exempts work from `activity_window`: a launch that traces back to the operator
    is theirs, whatever hour it is, and the window exists to stop this machine being
    *rented* outside its hours -- not to stop its owner using it. `nodo execute`, the
    core services and `nodo pack` all run under a dev client, so all of them keep
    working while the node is closed to everyone else.

    Walks up the father chain, since only the instance at the top of it carries the
    client id: a service two levels deep inside a dev launch is still the operator's,
    and so is the `rundev::` sandbox `nodo ggconf` records with a dev client as its
    father. ``max_depth`` is a cycle guard -- a father chain should be a chain, and a
    database that says otherwise must not spin this loop forever.
    """
    current = id
    for _ in range(max_depth):
        if not current:
            return False
        if is_dev_client_id(current):
            return True
        if not sc.internal_instance_exists(id=current):
            return False
        parent = sc.get_internal_father_id(id=current)
        if not parent or parent == current:
            return False
        current = parent
    log.LOGGER(f"Father chain of {id} is deeper than {max_depth}; treating it as not dev.")
    return False


def _store_peer_uris(peer: celaut_pb2.Peer, peer_id: str,
                     bibliography=()) -> List[Tuple[str, int]]:
    """Persist every address ``peer`` announced, each with the transport it declares.

    The formal of the root of the tree of an address says its transport
    (``known_transports``, ``resolve_slot_transport_protocols``). An address whose
    transport the host does not support is skipped rather than stored: storing it
    would hand every later reader an endpoint it cannot speak to.

    An address has to pass twice, because a ``Peer.Uri`` declares two things: the
    family it is reached over (``transport``) and what is layered on top of it
    (``protocol_stack``). Both are the same question -- can this node talk to it --
    asked one layer apart, so a foreign stack is skipped for the same reason an
    unsupported transport is.

    Returns the addresses actually stored, so a caller pruning superseded ones keeps
    exactly those and not the ones it just refused: an address skipped here but left
    in ``keep`` would survive as a stale row carrying its previous transport.
    """
    # Imported here, like node_identity below: reading this module at import time
    # would resolve the config before the process has one.
    from src.identity.transport_stack import known_transports, speaks_our_transport_stack

    stored: List[Tuple[str, int]] = []
    for uri in peer.uri:
        try:
            routed = routing.routed_backend_for_transports(known_transports(uri, bibliography))
            if routed is None and routing.routed_host(uri.ip):
                raise ValueError("a .onion host must declare the tor-onion-v3 transport.")
            if routed is not None and not routed.handles_host(uri.ip):
                raise ValueError(f"the {routed.tag} transport needs a {routed.name} host name.")
            if routed is not None and not routed.valid_host(uri.ip):
                raise ValueError(f"{uri.ip} is not a valid {routed.name} address.")
            protocol = routed or resolve_slot_transport_protocols(
                uri,
                logger_fn=log.LOGGER,
                context=f"[PEER][{peer_id}]",
                bibliography=bibliography,
            )
        except ValueError as e:
            log.LOGGER(f"[PEER][{short_key(peer_id)}] Ignoring {uri.ip}:{uri.port}: {e}")
            continue
        if not protocol:
            log.LOGGER(
                f"[PEER][{short_key(peer_id)}] Address {uri.ip}:{uri.port} declares no "
                "host-supported transport. Skipping."
            )
            continue
        if not speaks_our_transport_stack(uri, bibliography):
            # The address carries a transport this host speaks but layers something
            # else on top of it -- a different TLS extension OID, a different signed
            # payload, a different set of RPCs. Dialling it would reach a listener and
            # then fail in the handshake, with nothing in the error saying why, so the
            # address is skipped here and the reason logged from what the peer itself
            # declared. Only the formals decide (transport_stack.compatible_layer_stacks):
            # the tags are in the log for a person.
            # The layers by name and which of them differ; the keys that differ are what
            # `nodo protocol <peer>` prints -- a formal carries the whole schema, far too
            # much for a log line.
            from src.identity.transport_stack import (
                address_stack, compare_layer_stacks, node_transport_stack,
            )
            differing = [
                "/".join(layer["tags"]) + f":{layer['status']}"
                for layer in compare_layer_stacks(
                    node_transport_stack()[1:], address_stack(uri, bibliography),
                    theirs_bibliography=bibliography,
                )
                if layer["status"] != "match"
            ]
            log.LOGGER(
                f"[PEER][{short_key(peer_id)}] Address {uri.ip}:{uri.port} speaks another protocol "
                f"({', '.join(differing) or 'nothing declared'}). Skipping; "
                f"'nodo protocol {peer_id}' shows the differences."
            )
            continue
        sc.add_peer_uri(
            uri=uri, peer_id=peer_id,
            transport=routed.tag if routed else protocol.value,
            bibliography=bibliography,
        )
        stored.append((uri.ip, uri.port))
    return stored


def open_peer(signed: celaut_pb2.Signed) -> Optional[Tuple[str, celaut_pb2.Peer]]:
    """``(peer_id, Peer)`` of a ``Signed`` Peer whose signature verifies, or None.

    The peer id is the lowercase hexadecimal of the signer (``Signed.Body.signer``). A
    reader refuses a Peer that is not in a ``Signed`` with a signature that verifies, a
    scheme that it does not know, and a context that is not the schema of ``celaut.Peer``
    (``src/identity/signed.py``). There is no fallback: a peer that cannot be identified
    this way is refused (:func:`add_peer_instance`).
    """
    from src.identity.node_identity import normalize_public_key_hex
    from src.identity.signed import open_signed

    if not isinstance(signed, (celaut_pb2.Signed, ReceivedSigned)):
        return None
    opened = open_signed(signed, celaut_pb2.Peer)
    if opened is None:
        log.LOGGER("Refusing a peer announcement: it is not a Signed Peer that verifies.")
        return None
    if normalize_public_key_hex(opened.signer_hex) != opened.signer_hex:
        log.LOGGER(f"Peer announced a non-canonical signer {short_key(opened.signer_hex)!r}; ignoring it.")
        return None
    return opened.signer_hex, opened.content


def _advertisement(signed):
    """``signed`` as the database takes it. The database reads a ``ReceivedSigned`` in
    pieces."""
    return signed if isinstance(signed, ReceivedSigned) else signed.SerializeToString()


def stored_peer(advertisement: Optional[bytes]) -> Optional[celaut_pb2.Peer]:
    """The Peer of a stored advertisement (``peer_gossip.peer_of_advertisement``)."""
    from src.utils.peer_gossip import peer_of_advertisement
    return peer_of_advertisement(advertisement)


def verified_peer_public_key(signed: celaut_pb2.Signed) -> Optional[str]:
    """The id of the signer of ``signed``, if it is a Signed Peer that verifies (:func:`open_peer`).

    Public because ``commands.connect`` re-checks it to tell a refused announcement from
    a storage failure.
    """
    opened = open_peer(signed)
    return opened[0] if opened else None


def _passes_anti_replay(peer_id: str, ts: int) -> bool:
    """Reject a signed Peer message that is not strictly newer than the last accepted.

    Guards only against a downgrade to a stale address; the claim itself (this
    node's own public_key, freely signed by itself) is safe to accept from anyone
    who relays it, so there is no check beyond monotonicity.
    """
    last_ts = sc.get_peer_last_ts(peer_id=peer_id)
    if last_ts is None:
        return True
    return int(ts) > last_ts


# Insert the instance if it does not exist, refresh it otherwise.
def add_peer_instance(peer: celaut_pb2.Signed,
                      learned_via_gossip: bool = False) -> Optional[str]:
    """The id of the peer, as :func:`register_peer_instance` gives it. ``peer`` is a Signed Peer."""
    return register_peer_instance(peer=peer, learned_via_gossip=learned_via_gossip)[0]


def register_peer_instance(peer: celaut_pb2.Signed,
                           learned_via_gossip: bool = False) -> Tuple[Optional[str], bool]:
    """Register or refresh a peer, identified by the key it signed its announcement with.

    Returns ``(peer id, inserted)``: the id, or None when the announcement is refused,
    and whether this call inserted the row. A caller that may undo its own registration
    (ledger discovery) must not remove a row that another path inserted (#653).

    An identity is mandatory: a ``Peer`` that carries no public key, or whose signature
    does not verify against it, is refused outright. A peer's id IS its public key, so
    there is no other way to name one -- the node used to fall back to a random ``uuid4``
    for unsigned announcements, which meant accepting a peer nobody could authenticate
    and whose address anyone could claim (``GetPeerInfo`` and the on-chain proof both
    publish it). Every node derives an identity key from its wallet mnemonic, which
    ConfigManager generates on first load, so signing is not an extra requirement on
    anyone -- it is what every current node already does.

    ``learned_via_gossip`` marks a *new* peer as one that came in over the network
    (``ListPeers`` pull or ``IntroducePeer``) and that this node did not choose (issue
    #427). The automatic refill will not fund it until this node chooses it with
    ``nodo connect`` or a payment. It never touches a peer already known: an incoming
    claim cannot demote a peer the operator connected.
    """
    signed = peer
    opened = open_peer(signed)
    if not opened:
        log.LOGGER(
            "Refusing a peer announcement with no verifiable identity: a peer is "
            "identified by the key that signed it."
        )
        return None, False
    peer_id, peer = opened
    bibliography = bibliography_of(signed)

    from src.identity.node_identity import get_node_public_key_hex

    # Our own signed advertisement comes straight back from any peer we announced
    # ourselves to, once gossip relays what it knows (issue #427). A row for this node
    # in its own peer table would have it delegating to, and paying, itself.
    if peer_id.lower() == (get_node_public_key_hex() or '').lower():
        log.LOGGER("Refusing a peer announcement carrying this node's own identity.")
        return None, False

    if sc.peer_exists(peer_id=peer_id):
        if not _passes_anti_replay(peer_id, peer.ts):
            log.LOGGER(f"Peer {short_key(peer_id)} sent a stale ts; ignoring the update.")
            return peer_id, False
        stored = update_peer_instance(peer=peer, peer_id=peer_id, signed=signed)
        # Only a strictly-newer announcement may drop addresses, so a replayed message
        # can never prune a peer's real ones.
        sc.prune_peer_uris(peer_id=peer_id, keep=stored)
        sc.set_peer_last_ts(peer_id=peer_id, ts=peer.ts)
        return peer_id, False

    if not sc.add_peer(peer_id=peer_id, advertisement=_advertisement(signed),
                       learned_via_gossip=learned_via_gossip):
        return None, False

    sc.set_peer_last_ts(peer_id=peer_id, ts=peer.ts)

    # Addresses
    _store_peer_uris(peer=peer, peer_id=peer_id, bibliography=bibliography)

    # Contracts
    for rate in peer.payment_contracts:
        if not _accept_contract(rate.contract, peer_id, bibliography):
            continue
        log.LOGGER(f"Adding contract {descriptor_file.label(rate.contract.ledger, bibliography)} "
                   f"for peer {short_key(peer_id)}")
        try:
            sc.add_contract(contract=rate.contract, peer_id=peer_id,
                            mu_per_unit=from_amount(rate.mu_per_unit), bibliography=bibliography)
        except Exception as e:
            log.LOGGER(f"Error adding contract {rate.contract} for peer {short_key(peer_id)}: {e}")

    return peer_id, True

def _accept_contract(contract: celaut_pb2.Contract, peer_id: str, bibliography=None) -> bool:
    """Whether a payment contract a peer advertises is one this node can pay to.

    Two things must match, each on its whole declaration and not on its tags. The ledger
    must be one of the ledgers of this node (``ledger_descriptors.own_payment_ledger``): a
    contract that says "ergo" but declares another network or other units cannot be paid by
    this node. And the payment protocol must be the one of the ledger that was found
    (``payment_protocol.same_payment_protocol`` against ``ledger_descriptors.
    payment_protocol``, #671): its formal, equal by structure. A node that does not know
    the formal does not know the keys of the contract nor how to pay, so it does not use
    the contract. A contract with only a tag is refused too.

    The payee parameters (the ``min_confirmations`` xattr, #626) are the peer's own choice
    and are not compared. They must be usable, though: a payee that asks for a number
    this node cannot wait for is a payee it cannot pay correctly.

    With ``SIMULATE_PAYMENTS`` only the simulated contract is accepted.
    """
    from src.utils.ledger_descriptors import (
        own_payment_ledger,
        payee_parameters_reason,
        payment_protocol,
        SIMULATED,
    )
    from src.utils.payment_protocol import same_payment_protocol
    from src.payment_system.real_payments import real_payments_blocked

    shown = descriptor_file.label(contract.ledger, bibliography)  # Only for the log.
    ours = own_payment_ledger(contract.ledger, bibliography)
    if ours is None:
        log.LOGGER(
            f"[PEER][{short_key(peer_id)}] Skipping a payment contract on ledger {shown or '(none)'}: "
            "it does not declare a ledger this node settles on."
        )
        return False
    if ours != SIMULATED and real_payments_blocked():
        log.LOGGER(
            f"[PEER][{short_key(peer_id)}] Skipping a payment contract on ledger {ours}: "
            "SIMULATE_PAYMENTS is on."
        )
        return False
    our_protocol = payment_protocol(ours)
    if our_protocol is None or not same_payment_protocol(
            contract.protocol, our_protocol, bibliography):
        log.LOGGER(
            f"[PEER][{short_key(peer_id)}] Skipping a payment contract on ledger {ours}: "
            "its payment protocol is not one this node knows."
        )
        return False
    reason = payee_parameters_reason(contract)
    if reason is not None:
        log.LOGGER(
            f"[PEER][{short_key(peer_id)}] Skipping a payment contract on ledger {ours}: {reason}."
        )
        return False
    return True


def update_peer_instance(peer: celaut_pb2.Peer, peer_id: str,
                         signed: celaut_pb2.Signed) -> List[Tuple[str, int]]:
    """Refresh a known peer; returns the addresses actually stored (see
    :func:`_store_peer_uris`), which is what a caller may then prune down to."""
    log.LOGGER(f"Updating peer {short_key(peer_id)}")
    bibliography = bibliography_of(signed)

    sc.set_peer_advertisement(peer_id=peer_id, advertisement=_advertisement(signed))

    # Addresses. add_peer_uri upserts on (peer_id, ip, port), so re-registering a known
    # peer accumulates its reachable addresses instead of wiping them down to whatever
    # it happened to advertise this time (issue #236).
    stored = _store_peer_uris(peer=peer, peer_id=peer_id, bibliography=bibliography)

    # Contracts
    # A peer does not announce a ledger that it does not accept any more: a simulated one
    # when it stops its simulation, a chain when it starts it. Remove those contracts, or
    # this node pays into a contract that the peer refuses, and the money is lost.
    from src.utils.ledger_descriptors import ledger_key
    sc.delete_peer_contracts_not_on(
        peer_id=peer_id,
        ledgers=[ledger_key(rate.contract.ledger, bibliography)
                 for rate in peer.payment_contracts],
    )
    if not peer.payment_contracts:
        log.LOGGER(f"Peer {short_key(peer_id)} advertises no payment contract; it cannot be paid.")
    for rate in peer.payment_contracts:
        if not _accept_contract(rate.contract, peer_id, bibliography):
            continue
        log.LOGGER(f"Adding contract {descriptor_file.label(rate.contract.ledger, bibliography)} "
                   f"for peer {short_key(peer_id)}")
        try:
            sc.add_contract(contract=rate.contract, peer_id=peer_id,
                            mu_per_unit=from_amount(rate.mu_per_unit), bibliography=bibliography)
        except Exception as e:
            # One malformed contract must not abort the rest of the refresh.
            log.LOGGER(f"Error adding contract {rate.contract} for peer {short_key(peer_id)}: {e}")

    log.LOGGER(f"Peer {short_key(peer_id)} updated.")
    return stored


def fetch_peer_info(channel, peer_id: str) -> Optional[celaut_pb2.Signed]:
    """``GetPeerInfo`` from a known peer over ``channel``, under our client_id there.

    GetPeerInfo is gated like every RPC but GenerateClient (issue #428), so asking a
    known peer without a client_id is asking to be refused. The client this node already
    holds at that peer is reused; when there is none yet it is minted over the channel
    the caller already opened -- not through ``get_client_id_on_other_peer``, which
    refuses a peer that is not currently "available", and a refresh exists precisely
    for peers whose availability is in doubt.
    """
    client_id = sc.get_peer_client(peer_id=peer_id)
    if not client_id:
        client_seed = uuid4().hex
        client_id = _mint_client_over_channel(
            channel, client_seed=client_seed, binding=_peer_identity_binding(client_seed=client_seed)
        )
        if client_id:
            sc.add_external_client(peer_id=peer_id, client_id=client_id)
    return BeeClient.get_peer_info(channel, client_id=client_id or "")


def refresh_peer_instance(peer_id: str) -> bool:
    """Re-fetch a known peer's instance over ``GetPeerInfo`` and re-register it.

    Used when the locally-stored view of a peer is stale — most importantly when we
    hold no payment contract for it, since the peer may have started advertising one
    after the handshake that created its row.
    """
    uri = next(generate_uris_by_peer_id(peer_id=peer_id), "")
    if not uri:
        log.LOGGER(f"No known URI for peer {short_key(peer_id)}; cannot refresh.")
        return False
    try:
        peer = fetch_peer_info(node_channel(uri, expected_peer_id=peer_id), peer_id)
    except Exception as e:
        log.LOGGER(f"Could not fetch info for peer {short_key(peer_id)}: {e}")
        return False

    if not peer:
        log.LOGGER(f"No peer info returned by {short_key(peer_id)}.")
        return False

    return accept_peer_refresh(peer=peer, peer_id=peer_id)


def accept_peer_refresh(peer: celaut_pb2.Signed, peer_id: str) -> bool:
    """Store a ``GetPeerInfo`` response we solicited from ``peer_id``, if it is genuinely theirs.

    Whoever answers at a stored address is not necessarily the peer we meant to reach:
    the address may have been reassigned by the ISP -- and while the channel is now TLS
    pinned to ``peer_id`` (issue #257), a peer that legitimately holds the address can
    still answer with somebody else's advertisement. This path feeds ``payment_contracts``
    straight into the DB and runs immediately before ``pay`` sends money, so it must apply
    the same signature check as an inbound IntroducePeer rather than trusting the response.

    Nothing but a signature from ``peer_id`` itself will do. Every peer id is a public
    key (``add_peer_instance`` registers no other kind), so there is no case left where
    there is no key to check the response against.
    """
    signed = peer
    opened = open_peer(signed)
    if not opened or opened[0] != peer_id:
        log.LOGGER(
            f"Refusing refresh for peer {short_key(peer_id)}: response was not signed by that identity."
        )
        return False
    peer = opened[1]
    if not _passes_anti_replay(peer_id, peer.ts):
        log.LOGGER(f"Refusing refresh for peer {short_key(peer_id)}: stale ts.")
        return False

    stored = update_peer_instance(peer=peer, peer_id=peer_id, signed=signed)
    sc.prune_peer_uris(peer_id=peer_id, keep=stored)
    sc.set_peer_last_ts(peer_id=peer_id, ts=peer.ts)
    return True

def get_internal_service_id_by_uri(uri: str) -> str:
    return sc.get_local_instance_id_by_uri(uri=uri)

def increase_local_balance_for_client(account_id: str, amount_mu: int,
                                      detail: Optional[dict] = None) -> bool:
    """Credit a payment to a client or to a local instance: a ``deposit`` row, with
    ``detail`` as its cause. ``account_id`` is the account that the deposit token names,
    and an instance can be that account (#630): a service pays for its own MU. If that
    instance stopped meanwhile, its father is credited (``detail.reason`` says so)."""
    log.LOGGER(f"Credit account {account_id} with {format_mu(amount_mu)}")
    credited = sc.payable_account(account_id)
    if not credited:
        raise Exception('Account ' + account_id + ' does not exists.')
    instance_token = None
    payer = actor_of(account_id)
    if credited != account_id:
        # The instance stopped before the payment was proved: its father gets the MU, as
        # it got the balance that the instance left. The row names the instance.
        log.LOGGER(f"Account {account_id} stopped: credit its father {credited} instead.")
        instance_token = account_id
        detail = {**(detail or {}), "reason": "instance_stopped"}
        account_id = credited
    try:
        sc.move_balance(account_id, amount_mu, ledger.DEPOSIT, instance_token=instance_token,
                        detail={**(detail or {}), "actor": payer})
    except Exception as e:
        raise Exception(
            f"Manager error: cannot credit account {account_id} with {format_mu(amount_mu)}: {e}"
        )
    return True


def _give_back(account_id: str, amount_mu: int, seq: Optional[int],
               instance_token: Optional[str]) -> bool:
    """Undo a charge of ``spend_mu``: a ``refund`` row that names the row it undoes."""
    try:
        sc.move_balance(account_id, amount_mu, ledger.REFUND, instance_token=instance_token,
                        detail=None if seq is None else {"refunds_seq": str(seq)})
    except Exception as e:
        log.LOGGER(f"Manager error giving {format_mu(amount_mu)} back to {account_id}: {e}")
        return False
    return True


def spend_mu(
        id: str,
        amount_mu: int,
        refund_function_container: list = None,
        debug_mode: bool = True,
        *,
        kind: str,
        instance_token: Optional[str] = None,
        detail: Optional[dict] = None,
        movement: Optional[list] = None,
) -> bool:
    """Take ``amount_mu`` from a client or a local instance (by token or address).

    ``kind``, ``instance_token`` and ``detail`` are the row of the ledger that says why
    (#570). The balance and the row are written in one transaction, so two threads that
    bill the same instance (the two directions of a tunnel) cannot lose a charge.

    ``refund_function_container``, if given, gets a function that gives the charge
    back, as a ``refund`` row. ``movement``, if given, gets the ``(account, seq)`` of
    the row, so the caller can name the child of a ``child_start`` once it exists
    (``bind_child_token``).

    Returns True if the MU were taken. False, with a log line, if the account does not
    exist or does not hold them and the node does not allow debt.
    """
    amount_mu = int(amount_mu)
    try:
        if not sc.client_exists(client_id=id) and not sc.internal_instance_exists(id=id):
            resolved_id = resolve_instance_token(id, allow_uri_fallback=True)
            if not resolved_id:
                return False
            id = resolved_id

        seq = sc.move_balance(id, -amount_mu, kind, allow_debt=ALLOW_DEBT,
                              instance_token=instance_token, detail=detail)
        if debug_mode:
            log.LOGGER(f"Charged {id} {format_mu(amount_mu)} ({kind}).")
        if movement is not None and seq is not None:
            movement.append((id, seq))
        if refund_function_container is not None:
            refund_function_container.append(
                lambda: _give_back(id, amount_mu, seq, instance_token)
            )
        return True

    except ledger.NoSuchAccount:
        log.LOGGER(f"'{id}' is neither a client nor a local instance; cannot charge it.")
        return False
    except ledger.InsufficientBalance as e:
        log.LOGGER(f"Insufficient balance: {e}")
        return False
    except Exception as e:
        log.LOGGER(f"Manager error charging '{id}': {e}")
        return False


def replace_child_start(movement: List[Tuple[str, int]], old_mu: int, new_mu: int,
                        detail: Optional[dict] = None) -> Optional[List[Tuple[str, int]]]:
    """Change the ``child_start`` of ``movement`` (as ``spend_mu`` gave it) from
    ``old_mu`` to ``new_mu`` in one step (#904). Returns the movement of the new row, or
    None if the earlier charge stays."""
    (account_id, seq), = movement
    try:
        new_seq = sc.replace_charge(account_id, seq, old_mu, new_mu,
                                    allow_debt=ALLOW_DEBT, detail=detail)
    except Exception as e:
        log.LOGGER(f"Manager error changing the charge of {account_id} from "
                   f"{format_mu(old_mu)} to {format_mu(new_mu)}: {e}")
        return None
    log.LOGGER(f"The start charge of {account_id} is now {format_mu(new_mu)}.")
    return [(account_id, new_seq)]


def refund_child_start(movement: List[Tuple[str, int]], amount_mu: int) -> bool:
    """Give back the ``child_start`` of ``movement``, of ``amount_mu``. True if the
    father has the money."""
    (account_id, seq), = movement
    return _give_back(account_id, amount_mu, seq, None)


def bind_child_token(movement: List[Tuple[str, int]], token: str,
                     service_id: Optional[str] = None) -> None:
    """Name the child on the ``child_start`` that paid for it, with a ``child_bound`` row.

    ``service_id`` (hex) goes in the row too: an ancestor that reads the statement knows
    which API the child has (#631)."""
    for account_id, seq in movement:
        try:
            sc.bind_child(account_id, seq, token, service_id=service_id)
        except Exception as e:
            log.LOGGER(f"Could not bind the child to row {seq} of {account_id}: {e}")


def generate_client(client_seed: str) -> celaut_pb2.Client:
    """Create a client from the seed that the caller chose.

    ``client_seed`` is the UUID4 the caller sent and proved work for (issue #361). It is
    required (issue #727). The client is created under the tagged id
    (``make_client_id``), and that is the id returned: the caller must use it from then
    on. A seed that a client already uses gives the same id, so it is refused: a duplicate
    violates the ``clients`` primary key and raises here rather than overwriting a
    balance, which is what makes the check-then-create of
    ``generate_client_or_pow_required`` safe against two requests racing for the same id.
    """
    client_id = make_client_id(client_seed)
    sc.add_client(client_id=client_id, balance_mu=free_tier().credit_mu_per_new_client, last_usage=None)
    log.LOGGER('New client created ' + client_id)
    return celaut_pb2.Client(
        client_id=client_id,
    )


def _client_count_setting(key: str, default: int, minimum: int) -> int:
    """``free_tier.<key>``, or ``default`` if the value is not a number of ``minimum`` or more."""
    try:
        value = int(env_manager.get(f"free_tier.{key}", default))
    except (TypeError, ValueError):
        return default
    return value if value >= minimum else default


def work_free_clients() -> int:
    """How many clients this node gives with no proof of work."""
    return _client_count_setting("WORK_FREE_CLIENTS", DEFAULT_WORK_FREE_CLIENTS, 0)


def clients_per_difficulty_step() -> int:
    """How many clients there are between two increases of the difficulty."""
    return _client_count_setting(
        "CLIENTS_PER_DIFFICULTY_STEP", DEFAULT_CLIENTS_PER_DIFFICULTY_STEP, 1)


def pow_challenge_valid_seconds() -> int:
    """How long a challenge of ``GenerateClient`` is valid (``communication.POW_CHALLENGE_VALID_SECONDS``)."""
    raw = env_manager.get(
        "communication.POW_CHALLENGE_VALID_SECONDS", DEFAULT_POW_CHALLENGE_VALID_SECONDS
    )
    try:
        value = int(raw)
    except (TypeError, ValueError):
        value = DEFAULT_POW_CHALLENGE_VALID_SECONDS
    return value if value > 0 else DEFAULT_POW_CHALLENGE_VALID_SECONDS


def _created_client(client_seed: str, read_binding=None) -> celaut_pb2.Client:
    """Create the client of ``client_seed`` and, when the request proved it,
    opportunistically bind it to a peer.

    An attempt, not the only chance: a ``peer_id``/``signature`` that does not verify,
    or that names a peer this node does not know *yet*, is not an error -- the client
    is still created, just as it always was, simply left for ``AssociateClient`` to
    bind later instead (issue #428) -- which is the common case now that
    ``IntroducePeer`` itself requires a client_id, so a peer introducing itself for the
    first time mints before it is known here, not after (see ``ChatMessage`` in
    celaut.proto for the other reason binding can be legitimately absent: a client is
    the common case, a peer is the exception).
    """
    created = generate_client(client_seed=client_seed)
    binding = None
    if read_binding is not None:
        try:
            binding = read_binding()
        except Exception as e:
            # The client exists, and the binding is optional: a bad one does not take it back.
            log.LOGGER(f'GenerateClient: the binding of {created.client_id} was not read: {e}')
    if binding is not None and binding.body:
        # The caller signed over the seed that it sent, not over the tagged id that it
        # did not know yet.
        bound, reason = associate_client_with_peer(
            created.client_id, binding, signed_client_seed=client_seed)
        if bound:
            from src.identity import signed
            log.LOGGER(f'Bound new client {created.client_id} to peer {short_key(signed.signer_hex(binding))}.')
        else:
            log.LOGGER(f'GenerateClient: peer binding for {created.client_id} did not bind: {reason}')
    return created


def generate_client_or_pow_required(client_seed: str = "", challenge: str = "",
                                    solution: str = "", read_binding=None):
    """Answer a ``GenerateClient`` with either the new client or the work it costs.

    ``client_seed`` is required (issue #727): the UUID4 in hex that the caller chose. The
    client is created under ``make_client_id(client_seed)``, so a seed that another
    client already used is refused. When the node gives clients for free, any new seed
    works.

    The order of the checks is the point (issue #361 §8), and it is deliberately the
    cheap-first one: the MAC says the node wrote this challenge, the existence lookup
    says the id is still free, and only then is a hash computed. Validating the proof of
    work first would mean an attacker could make this node hash for a seed that
    was never going to be used.

    ``read_binding`` gives the binding of the caller: it proves that it is also a known
    peer, as a ``Signed`` ``Client`` over the ``client_seed``. It is optional. The node
    calls it only after it created the client, so a request that gets ``PoWRequired`` or an
    error never has its binding read.

    Returns a ``celaut_pb2.Client`` when a client was created, or a
    ``celaut_pb2.PoWRequired`` carrying the challenge to solve. Raises on a request that
    is not merely unsolved but wrong -- a forged challenge, a missing or bad seed, a seed
    already used -- because there is no answer to give those that is not an oracle.
    """
    if not is_uuid4_hex(client_seed):
        raise PoWError(
            "GenerateClient requires a client_seed: the 32 hex characters of a UUID4."
        )

    secret = server_secret()

    if challenge:
        # A retry. Everything trusted from here comes out of the authenticated challenge:
        # the seed the caller re-sent alongside it is not consulted any more, so
        # changing it changes nothing.
        authenticated_seed, _, authenticated_difficulty = parse_and_verify_challenge(
            challenge=challenge, secret=secret
        )
        if sc.client_exists(client_id=make_client_id(authenticated_seed)):
            raise PoWError("Client already exists.")
        if not verify_solution(
            challenge=challenge, solution=solution, difficulty=authenticated_difficulty
        ):
            raise PoWError("Invalid proof of work solution.")
        return _created_client(authenticated_seed, read_binding)

    difficulty = current_difficulty(
        existing_clients=sc.count_clients_created(),
        free_clients=work_free_clients(),
        per_step=clients_per_difficulty_step(),
    )

    if sc.client_exists(client_id=make_client_id(client_seed)):
        raise PoWError("Client already exists.")

    if difficulty == 0:
        return _created_client(client_seed, read_binding)

    # Not free. The seed is what the challenge binds to and what stops a solution being
    # spent twice.
    log.LOGGER(f'Proof of work required for a new client, difficulty {difficulty}.')
    issued_at = int(time.time())
    expires_at = issued_at + pow_challenge_valid_seconds()
    return required_message(
        challenge=make_challenge(
            client_seed=client_seed, difficulty=difficulty, secret=secret,
            expires_at=expires_at,
        ),
        difficulty=difficulty,
        expires_at=expires_at,
        issued_at=issued_at,
    )


def _peer_identity_binding(client_id: str = "", client_seed: str = ""):
    """The binding of a client to this node: a ``Signed`` ``Client`` with only the
    ``client_seed`` (for ``GenerateClient``) or only the ``client_id`` (for
    ``AssociateClient``), signed with the identity key of the node (the key of its ``Signed``
    Peer). The receiver binds the client to the signer (``associate_client_with_peer``).
    None when this node has no identity key yet, or when the files of the signature cannot
    be written: the client is then not bound. It does not raise for that.

    The node only sends it: it is a ``descriptor_blocks.SignedBlocks``, so the documents of
    the body stay on disk. The bytes are those of ``signed.wrap``.
    """
    from src.identity import node_identity, signed
    if not node_identity.get_node_public_key_hex():
        return None
    client = celaut_pb2.Client(client_seed=client_seed) if client_seed \
        else celaut_pb2.Client(client_id=client_id)
    try:
        return signed.wrap_blocks(client)
    except OSError as e:
        log.LOGGER(f"The client binding cannot be signed: {e}")
        return None


def associate_client_with_peer(client_id: str, binding,
                               signed_client_seed: Optional[str] = None) -> Tuple[bool, str]:
    """Bind ``client_id`` (already minted) to the peer that signed ``binding``.

    ``binding`` is a ``Signed`` ``Client``: the signer is the peer, and the content names
    the ``client_id``. Shared by ``_created_client`` (an attempt at ``GenerateClient``
    time, which can only succeed if the peer was already known then) and the
    ``AssociateClient`` RPC (issue #428), which a peer calls after ``IntroducePeer``.

    Returns ``(True, "")`` once bound, or ``(False, reason)``. It never raises: an
    unverifiable or not-yet-known peer is a normal outcome here, not a caller error.
    """
    if not client_id or not sc.client_exists(client_id=client_id):
        return False, "no such client_id"
    if binding is None or not binding.body:
        return False, "a Signed Client is required"

    from src.identity import signed
    from src.identity.node_identity import normalize_public_key_hex

    # Cheap checks before the signature verification, same ordering GenerateClient's
    # own proof of work uses (issue #361 Sec8): no reason to verify a signature for a
    # peer that could not be bound anyway.
    normalized = normalize_public_key_hex(signed.signer_hex(binding) or "")
    if not normalized:
        return False, "the signer is not a valid public key"
    if not sc.peer_exists(peer_id=normalized):
        return False, "this node does not know that peer yet"
    opened = signed.open_signed(binding, celaut_pb2.Client)
    if opened is None:
        return False, "the binding is not a Signed Client that verifies"
    # At GenerateClient the binding names the seed. Later (AssociateClient) it names the id.
    if signed_client_seed:
        if opened.content.client_seed != signed_client_seed:
            return False, "the binding names another client_seed"
    elif opened.content.client_id != client_id:
        return False, "the binding names another client_id"
    if not sc.set_peer_local_client(peer_id=normalized, client_id=client_id):
        return False, "failed to store the association"
    return True, ""


# How many challenges a node asks for, as a client, before it gives up (see
# ``_mint_client_over_channel``).
MAX_POW_ATTEMPTS = 2


def _mint_client_over_channel(
        channel, client_seed: str, binding: Optional[dict] = None,
        timeout: Optional[float] = None,
        deadline: Optional[float] = None,
) -> Optional[str]:
    """Mint a client_id at whatever peer ``channel`` reaches, solving PoW if asked.

    ``client_seed`` is the caller's to choose (a UUID4) precisely because a caller
    that also wants to sign a peer-identity binding over it (`get_client_id_on_other_peer`)
    has to know it before asking -- the signature covers this exact id, so it cannot be
    computed after the fact. It is reused across the PoW retry -- a second UUID4 on the
    retry would not match the challenge and the work would be wasted.

    The shared machinery behind both ``get_client_id_on_other_peer`` (a peer already
    known well enough to have its own address in `sc`, and so its own channel) and
    ``mint_client_id_on_channel`` (issue #428: a peer this node is dialling for the
    very first time, before anything about it is stored, which is exactly the case
    ``get_client_id_on_other_peer`` cannot handle -- `peer_channel` needs a stored
    address to open its channel from).
    """
    # ``timeout`` bounds each GenerateClient call, the PoW retry too. None waits as long
    # as the peer does. ``deadline`` (``time.monotonic()``) bounds the calls and the work
    # together.
    def call_timeout():
        if deadline is None:
            return timeout
        remaining = max(0.0, deadline - time.monotonic())
        return remaining if timeout is None else min(timeout, remaining)

    client_msg = BeeClient.generate_client(
        channel, client_seed=client_seed, timeout=call_timeout(), binding=binding
    )

    # The challenge has an expiry (``expires_at``, by the clock of the peer; the time that it
    # lives is ``expires_at - issued_at``, counted here from the moment that it came). If the time
    # passes before the answer is ready, the node asks once more for a new challenge, with
    # the same seed. A second expiry is a failure: the work does not fit the time of the peer.
    for attempt in range(MAX_POW_ATTEMPTS):
        if not isinstance(client_msg, celaut_pb2.PoWRequired):
            break
        # The peer has given away its free clients. Its `difficulty` field only says what
        # to solve for; what it will actually check is sealed inside the challenge, so
        # there is nothing to gain by disbelieving it.
        log.LOGGER(
            f'Peer requires a proof of work of difficulty '
            f'{client_msg.difficulty} for a new client.'
        )
        # None is a peer that sends no time: there is nothing to check here.
        expiry = local_deadline(
            client_msg.expires_at, client_msg.issued_at, received_at=time.time())
        # The peer selects the difficulty and the expiry, so the work has our limit too.
        if deadline is not None:
            ours = time.time() + (deadline - time.monotonic())
            expiry = ours if expiry is None else min(expiry, ours)
        try:
            if expiry is not None and time.time() > expiry:
                raise PoWError("The challenge arrived already expired.")
            solution = solve_pow(
                challenge=client_msg.challenge, difficulty=client_msg.difficulty,
                deadline=expiry,
            )
            if expiry is not None and time.time() > expiry:
                raise PoWError("The challenge expired before the answer was ready.")
        except PoWError as e:
            out_of_time = deadline is not None and time.monotonic() >= deadline
            if attempt + 1 >= MAX_POW_ATTEMPTS or out_of_time:
                log.LOGGER(f'Proof of work for a new client failed: {e} No more attempts.')
                return None
            log.LOGGER(f'{e} Asks the peer for a new challenge.')
            client_msg = BeeClient.generate_client(
                channel, client_seed=client_seed, timeout=call_timeout(), binding=binding
            )
            continue
        client_msg = BeeClient.generate_client(
            channel,
            client_seed=client_seed,
            challenge=client_msg.challenge,
            pow_solution=solution,
            timeout=call_timeout(),
            binding=binding,
        )
        break

    if not client_msg or not isinstance(client_msg, celaut_pb2.Client):
        return None
    return str(client_msg.client_id)


def mint_client_id_on_channel(
        channel, timeout: Optional[float] = None, deadline: Optional[float] = None,
) -> Optional[str]:
    """Mint a client_id at whatever peer ``channel`` reaches, for a peer this node has
    not registered yet (issue #428).

    Every gateway RPC but ``GenerateClient`` now requires a client_id
    (``src/gateway/client_gate.py``), including ``GetPeerInfo`` -- which is exactly the
    first RPC ``connect()`` calls on a peer it is dialling for the first time, before
    that peer's identity or address is stored anywhere. `get_client_id_on_other_peer`
    cannot help there (it opens its own channel from a stored address via
    `peer_channel`); this mints straight over the channel the caller already has open,
    with no peer_id binding attempted -- nothing is confirmed about who is on the other
    end until `GetPeerInfo`'s answer is verified, a step later.

    ``timeout`` and ``deadline`` are those of :func:`_mint_client_over_channel`.
    """
    return _mint_client_over_channel(
        channel, client_seed=uuid4().hex, timeout=timeout, deadline=deadline)


def associate_client_id_on_channel(channel, client_id: str) -> bool:
    """Ask whatever peer ``channel`` reaches to bind ``client_id`` to our identity.

    The outbound half of ``AssociateClient`` (issue #428): unlike minting, this is a
    single RPC with no proof of work, so it is cheap enough to call defensively --
    right after a successful ``IntroducePeer``, say -- even when the caller cannot
    tell whether an earlier bind attempt (``Client.peer_id``/``signature`` at the
    ``GenerateClient`` that minted ``client_id``) already succeeded. Reapplying the
    same binding is harmless (``associate_client_with_peer`` just re-verifies it).

    Returns whether the peer confirmed the bind; ``False`` (never raises) covers "no
    identity key configured to sign with" the same as any refusal the peer sends back.
    """
    binding = _peer_identity_binding(client_id)
    if not binding:
        return False
    response = BeeClient.associate_client(channel, client_id=client_id, binding=binding)
    return bool(response and response.accepted)


def get_client_id_on_other_peer(
        peer_id: str, timeout: Optional[float] = None, deadline: Optional[float] = None,
) -> Optional[str]:
    """
    Retrieves or generates a client ID for a given peer. If the peer already has an associated client ID for our client,
    it returns that ID. If not, it checks if the peer is available. If the peer is available, it generates a new client ID,
    associates it with the peer, and returns the new client ID.

    Args:
        peer_id (str): The ID of the peer for which to retrieve or generate a client ID for our client.

    Returns:
        Optional[str]: The client ID associated with the peer for our client. Returns None if client ID generation or association fails.

    Raises:
        Exception: If the peer is not available (i.e., it does not have the minimum required open slots).
    """
    client_id = sc.get_peer_client(peer_id=peer_id)
    if client_id: return client_id
    if not is_peer_available(peer_id=peer_id, min_slots_open=MIN_SLOTS_OPEN_PER_PEER):
        raise Exception('Peer not available.')

    log.LOGGER('Generate new client for peer ' + short_key(peer_id))

    client_seed = uuid4().hex

    new_client_id = _mint_client_over_channel(
        peer_channel(peer_id=peer_id),
        client_seed=client_seed,
        binding=_peer_identity_binding(client_seed=client_seed),
        timeout=timeout,
        deadline=deadline,
    )
    if not new_client_id:
        # Preserved from before this shared the minting code with
        # mint_client_id_on_channel: existing callers of this function (delegate
        # execution, the balancer, chat, metrics) treat this as a hard failure, not a
        # None to check for -- unlike mint_client_id_on_channel, a new call site added
        # for issue #428 that always does check.
        raise Exception("No client msg returned.")
    if not sc.add_external_client(peer_id=peer_id, client_id=new_client_id):
        return None  # If fails return None.

    return new_client_id


def get_sysresources(id: str):
    """What an instance holds and what it has left to spend: an ``InstanceState``, or its
    ``descriptor_blocks.BlockedMessage``.

    All four resource fields: this is the reply to ModifyServiceSystemResources, so a
    client that just resized an instance reads back its real shape. Omitting the CFS pair
    reported every instance as having no CPU at all.
    """
    sys_req = sc.get_sys_req(id=id)
    held = registry_pb2.Sysresources(
        mem_limit=sys_req["mem_limit"] or 0,
        disk_space=sys_req["disk_space"] or 0,
        cpu_period=sys_req["cpu_period"] or 0,
        cpu_quota=sys_req["cpu_quota"] or 0,
    )
    # Imported here: the virtualizer stack is heavy and imports this module.
    from src.virtualizers.microvm.shares import disk_shares
    shares = disk_shares(id)
    state = celaut_pb2.InstanceState(
        resources=quantities.resource_quantities(held, bool(shares)),
        shares=[celaut_pb2.ShareSize(path=path, size=size) for path, size in shares],
        balance=to_amount(sc.get_instance_balance(id=id)),
        hibernated=bool(sc.is_local_instance_hibernated(id=id)),
    )
    return descriptor_blocks.add_bibliography(state)


def credit_father(father_id: str, amount_mu: int, kind: str = ledger.REFUND,
                  instance_token: Optional[str] = None) -> bool:
    """Give ``amount_mu`` back to whoever funded an instance, client or instance alike.

    The exact reverse of :func:`spend_mu`, and the one operation a stop needs: the
    father of a local instance is either a client row or another local instance, and
    a refund path that knows only one of the two silently drops the money for the
    other. ``modify_deposit`` already branches this way for a negative difference;
    this is that branch, named, so a stop can reuse it instead of re-deriving it.

    ``kind`` is the row of the father: a ``refund`` (what a stopped child left, or a
    top-up that did not happen) or a ``withdrawal``. ``instance_token`` is the child.

    Returns False (and says so) when the father is neither, which is a bookkeeping
    fault worth a log line: the MU has left the child's row by then.
    """
    amount_mu = int(amount_mu)
    if amount_mu <= 0:
        return True
    try:
        sc.move_balance(father_id, amount_mu, kind, instance_token=instance_token)
        return True
    except ledger.NoSuchAccount:
        pass
    log.LOGGER(
        f"Cannot return {format_mu(amount_mu)} left by a stopped instance: its father "
        f"{father_id!r} is neither a client nor a local instance."
    )
    return False


def _log_leftover(*, token: str, father_id: Optional[str], leftover_mu: int, credit: bool) -> None:
    """Say where the unspent deposit of a stopped instance went (``sc.settle_stop``)."""
    leftover_mu = int(leftover_mu or 0)
    if leftover_mu <= 0:
        return
    if not credit:
        log.LOGGER(
            f"Handing {format_mu(leftover_mu)} unspent by {token} to the "
            f"caller of stop_instance rather than to its father {father_id}."
        )
    elif not sc.account_exists(father_id):
        receiver = sc.payable_account(father_id)
        if receiver:
            log.LOGGER(
                f"Returned {format_mu(leftover_mu)} unspent by {token} to {receiver}, "
                f"the nearest live ancestor: its father {father_id!r} is gone."
            )
        else:
            log.LOGGER(
                f"Cannot return {format_mu(leftover_mu)} unspent by {token}: "
                f"its father {father_id!r} is gone and no ancestor is left."
            )
    else:
        log.LOGGER(
            f"Returned {format_mu(leftover_mu)} unspent by {token} to its "
            f"father {father_id}."
        )


def _death_record(token: str, father_id: Optional[str], reason: str, leftover_mu: int) -> dict:
    """What `death.json` says about a local instance. Read it before the row is marked dead.

    A field that cannot be read is left out. The record must never stop the stop.
    """
    record = {'id': token, 'father_id': father_id, 'reason': reason, 'leftover_mu': leftover_mu}
    for key, read in (
        ('name', sc.get_internal_name),
        ('service_id', sc.get_service_id_by_container_id),
        ('virtualizer', sc.get_internal_virtualizer),
    ):
        try:
            record[key] = read(id=token)
        except Exception as e:
            log.LOGGER(f"Could not read {key} of {token} for its death record: {e}")
    return record


def suspend_instance(token: str, reason: str = dead_instances.OUT_OF_BALANCE,
                     node_fault: bool = False) -> bool:
    """Stop an instance's VM and keep everything else: its disk, row, address and account.

    What an instance that cannot run gets instead of `stop_instance` (issue #594): one
    that ran out of MU, or whose VM went down on its own. Nothing is settled and nobody
    is paid: the instance is not dead. ``reason`` is recorded, and says what brings it
    back -- a top-up, or just another try. True if this call suspended it; False if it
    already was, or is gone.

    The VM goes first and the row is marked after, so a failure in between leaves a
    live row with no VM -- which the next tick suspends again. The other order would
    leave a suspended row whose VM is still running, which nothing would ever look at.
    """
    with instance_lock(token):
        if not sc.internal_instance_exists(id=token):
            return False
        log.LOGGER(f"Suspend instance {token} ({reason}): keeping its disk.")
        if not kill(vmachine_id=token, archive=False, keep_disk=True):
            return False
        return sc.suspend_local_instance(token, reason, node_fault)


def _pending_stop(token: str) -> Optional[dict]:
    """The stop of ``token`` that could not stop its VM yet (#949), or None."""
    try:
        pending = sc.get_local_stopping(token)
        return pending if pending and pending["kind"] in STOP_PENDING_KINDS else None
    except Exception:
        return None


def handle_internal_failure(token: str, reason: str) -> Optional[object]:
    """What becomes of an instance whose VM went down on its own (`process_lost`,
    `guest_panic`): it is revived if it can be, and stopped if it cannot.

    Revived means suspended here, and started again by `revive_instance` on the next
    tick that finds it with MU and past its backoff. It can be if it still has MU --
    while it has gas it must stay afloat -- and its disk and launch spec allow it. An
    instance that cannot pay is `out_of_balance`, not lost: it is the tick's to deal
    with, and what it gets is the same suspension.

    Returns what `stop_instance` returns when it stops the instance (None if there was
    nothing to stop), and True when it suspends it. False if its VM did not stop, so it
    could not be suspended: a later tick tries again.

    An instance with a pending stop (`_pending_stop`) is not lost: the stop ends here.

    A VM that a restart of the host took is a fault of the node: its suspension costs
    nothing (#970). A cause that the node cannot name is not marked.
    """
    pending = _pending_stop(token)
    if pending:
        return stop_instance(token=token, reason=pending["reason"])
    try:
        has_gas = int(sc.get_instance_balance(id=token) or 0) > 0
    except Exception:
        has_gas = False
    if has_gas and revivable(token):
        # False means there was nothing to suspend: already suspended (handled), or gone,
        # in which case `stop_instance` below clears whatever the VM left behind.
        node_fault = reason == dead_instances.PROCESS_LOST and lost_with_the_host(token)
        if suspend_instance(token=token, reason=reason, node_fault=node_fault) \
                or sc.is_local_instance_suspended(id=token):
            return True
        if sc.internal_instance_exists(id=token):
            return False
    return stop_instance(token=token, reason=reason)


def revive_instance(token: str) -> bool:
    """Start a suspended instance again, from its own disk, as the same instance.

    Same id, so the same address, MAC and tap: its clients and its firewall rules keep
    working. Its entrypoint runs again, and what it wrote to its disk is still there.
    True if it is running. Raises if it could not be started, and then it stays
    suspended with its disk, to be tried again.

    The old VM is torn down first, always: a false `process_lost` (#591) must never end
    with two VMs on one disk, and the tap and cgroup the old one held must be free.

    Under the instance's lock, so a stop waits for the boot and then stops the VM that
    came up. If the row is no longer suspended once the guest is up -- something
    changed it without the lock -- the new VM is killed, not left running unbilled.
    """
    with instance_lock(token):
        return _revive_locked(token)


def _revive_locked(token: str) -> bool:
    from src.utils.utils import read_service_outline

    if not sc.is_local_instance_suspended(id=token) or _pending_stop(token):
        return False
    service_id = sc.get_service_id_by_container_id(id=token)
    father_id = sc.get_internal_father_id(id=token)
    sys_req = sc.get_sys_req(id=token)
    service = read_service_outline(service_hash=service_id)
    if not service:
        raise RuntimeError(f"Service {service_id} of instance {token} is not on the local registry.")

    from src.virtualizers.microvm.network import firewalld_refusal

    reason = firewalld_refusal()
    if reason:
        raise HostFailure(reason)

    if not kill(vmachine_id=token, archive=False, keep_disk=True):
        raise RuntimeError(f"The old VM of {token} did not stop, so no other VM starts on its disk.")

    # What it holds now, not what its manifest declared: a resize since the launch is in
    # the row. The ceiling stays the manifest's.
    resources = registry_pb2.Resources()
    resources.CopyFrom(quantities.local_resources(service.container.resources, descriptor_file.bibliography_of(service)))
    resources.at_init.CopyFrom(registry_pb2.Sysresources(
        mem_limit=int(sys_req['mem_limit'] or 0),
        disk_space=int(sys_req['disk_space'] or 0),
        cpu_period=int(sys_req['cpu_period'] or 0),
        cpu_quota=int(sys_req['cpu_quota'] or 0),
    ))

    # The same admission a launch gets. A suspended instance holds no memory or CPU, so
    # that room may have been taken since; starting it anyway would put the node over its
    # own ceiling. It stays suspended and is tried again, like any other failed start.
    from src.utils.cost_functions.resource_availability import availability_reclaiming_disk

    # Its disk is already on this machine, and counted in what the node holds: asking
    # for it again would refuse a revive for room it already has, or delete others for it.
    # The disk is the start's (`at_init`, reserved whole); the maximum is only held
    # against the machine's total, which this instance's own disk does not change.
    admission = registry_pb2.Resources()
    admission.CopyFrom(resources)
    admission.at_init.ClearField("disk_space")
    availability = availability_reclaiming_disk(resources=admission, arch=sys_req['arch'])
    if not availability["can_execute"]:
        raise RuntimeError(
            f"No room to revive {token} right now: "
            f"{availability.get('reason') or 'not enough resources.'}"
        )
    log.LOGGER(f"Reviving instance {token} on its own disk.")
    _, vm_ip, _ = vm_execute(
        assigment_ports=None,
        by_local=True,
        service_id=service_id,
        service=service,
        config=None,
        system_resources=resources,
        father_id=father_id,
        revive_id=token,
    )
    recorded_ip = sc.get_internal_ip(id=token)
    if recorded_ip and recorded_ip != vm_ip:
        log.LOGGER(f"[WARN] Instance {token} came back on {vm_ip}, not on {recorded_ip}.")
    if not sc.resume_local_instance(token):
        log.LOGGER(f"[WARN] Instance {token} stopped being suspended during its revive; "
                   f"killing the VM that came up.")
        kill(vmachine_id=token, archive=False, keep_disk=sc.internal_instance_exists(id=token))
        return False
    return True


def stop_instance(token: str, reason: str, credit: bool = True) -> Optional[int]:  # TODO Should be divided into two functions (for internal and for external), because part of it's use knows if is external or internal before call the function.
    """Stop an instance and hand its unspent deposit back, returning that figure.

    Both kinds of instance settle the same way, and the figure is always in this
    node's MU: a local child's deposit sits on `local_instances`, a delegated one's
    on `delegated_instances`, and either way it is what its father paid up front and
    did not use. A delegated stop also collects a refund from the peer, which is a
    separate account -- this node's wholesale deposit there, in the peer's MU -- and
    settles on the peer, not with the father.

    ``token`` is the instance token, exactly: the StopService RPC calls this, and an
    RPC takes a token, never a name (a name is guessable). ``nodo kill`` resolves a
    name to the token before it calls this.

    The leftover leaves the instance and reaches its father in one transaction
    (``SQLConnection.settle_stop``): a ``refund`` row on each. The instance dies with
    nothing on it.

    ``credit=False`` stops the instance without crediting anybody: its ``refund`` row
    says ``to: caller``, and the returned figure is a debt the caller has taken on.
    Only a caller that stops a whole subtree has any use for it -- see ``nodo
    burnall``, which stops fathers before their children and so cannot let each child
    pay its own father, whose row is already gone by then. Every other caller stops one
    instance whose father is still there, and wants the default. A father that is gone
    anyway leaves ``lost: father_gone`` in the ``refund`` row.

    ``reason`` says why the instance dies, and who asked for it (a name of
    `dead_instances`, never a default). It is recorded in `death_reason`. The
    row stays in the database with `killed_at` set, and a dead instance never
    becomes alive again. A stop on an instance that is already dead does nothing.

    A local instance is stopped under its lock (`instance_lock`): a revive that is
    booting it finishes first, and the stop then takes down the VM that came up.

    A delegated instance is stopped under the lock of its deposit (`delegation_lock`).
    The call to the peer waits for the end of the stop there (#980), and meanwhile the
    tick does not charge the instance and does not stop it a second time.
    """
    if not sc.internal_instance_exists(id=token):
        with delegation_lock(token):
            return _stop_instance(token, credit, reason)
    with instance_lock(token):
        refund = _stop_instance(token, credit, reason)
        if refund is not None:
            forget_instance_lock(token)
        return refund


def _tick_of_a_stop(token: str, reason: str) -> Optional[int]:
    """The price of the tick that a local instance that stops ``out_of_balance`` could
    not pay, for its ``stop`` row (#631). None for any other reason, or when the node
    cannot price it."""
    if reason not in (dead_instances.OUT_OF_BALANCE, dead_instances.HIBERNATED_OUT_OF_BALANCE):
        return None
    try:
        from src.manager.maintain import tick_price_mu
        return tick_price_mu(token)
    except Exception as e:
        log.LOGGER(f"Could not price the last tick of {token}: {e}")
        return None


def _stop_instance(token: str, credit: bool, reason: str) -> Optional[int]:
    log.LOGGER(f'Kill service {token} ({reason})')
    father_id, serialized_instance = None, None
    reserved_mem_limit = 0
    
    if sc.internal_instance_exists(id=token):  # Is internal
        log.LOGGER(f"Token {token} is internal; let's stop it.")
        try:
            reserved_mem_limit = int(sc.get_sys_req(id=token)['mem_limit'] or 0)
        except Exception as e:
            log.LOGGER(f"Unable to read reserved memory for {token}: {e}")
        IOBigData().log_snapshot(
            context=f"stop-instance:before-kill token={token} reserved_mem_limit={reserved_mem_limit}"
        )
        # A stop that could not stop the VM before ends now with its own reason, and
        # with no credit if its caller asked for none.
        pending = _pending_stop(token)
        if pending:
            reason = pending["reason"]
            credit = credit and pending["kind"] != STOP_PENDING_UNCREDITED
        tick_mu = _tick_of_a_stop(token, reason)

        if not kill(vmachine_id=token, archive=True):
            # The instance lives while its guest runs. The row keeps the stop, and the
            # tick tries it again. A burn takes the debt on only when its stop works.
            log.LOGGER(f"Could not stop the VM of {token}; the tick tries the stop again.")
            try:
                sc.set_local_stop_pending(
                    token, reason, credit or reason == dead_instances.BURNALL)
            except Exception as e:
                log.LOGGER(f"Could not record the pending stop of {token}: {e}")
            return None
        
        father_id = sc.get_internal_father_id(id=token)
        serialized_instance = sc.get_internal_instance(id=token)
        
        try:
            if reserved_mem_limit > 0:
                #  IOBigData().unlock_ram(ram_amount=reserved_mem_limit)
                IOBigData().log_snapshot(
                    context=f"stop-instance:after-unlock token={token} released_mem_limit={reserved_mem_limit}"
                )
            death_record = _death_record(token, father_id, reason, 0)
            # What the child has left goes back to its father, and the child dies, in
            # one transaction (`settle_stop`). Reading the balance first and settling
            # after would credit the father with a figure that a charge of a tick or a
            # tunnel has already lowered. A stop that fails before this moves nothing,
            # and the next maintenance tick stops the instance again: the settlement
            # happens once.
            refund = sc.settle_stop(token, reason, father_id=father_id, credit=credit,
                                    tick_mu=tick_mu)
            if refund is None:
                # Another stop already killed it and settled the leftover.
                log.LOGGER(f"Instance {token} is already dead.")
                return None
            death_record['leftover_mu'] = refund
            death_record['killed_at'] = datetime.now(timezone.utc).isoformat()
            dead_instances.write_death_record(token, death_record)
            _log_leftover(token=token, father_id=father_id, leftover_mu=refund, credit=credit)

        except Exception as e:
            log.LOGGER('Error purging ' + token + ' ' + str(e))
            return None

    else:  # It's external
        log.LOGGER(f"Token {token} is external; let's stop it.")
        external_token = None
        try:
            external_token = sc.get_delegated_token_by_id(id=token)
            if not external_token:
                log.LOGGER(f"No external token for the token {token}")
                return None
            
            peer_id = sc.get_peer_id_by_external_service(token=external_token)
            if not external_token:
                log.LOGGER(f"No peer for the token {external_token}")
                return None
            
            peer_uri = next(utils.generate_uris_by_peer_id(peer_id))
            if not external_token:
                log.LOGGER(f"No peer uri for the peer {short_key(peer_id)}")
                return None

            # The account of the child on the peer ends with this stop. Its statement is
            # read one last time, and what the child consumed since the last reading is
            # charged from it and not from the estimate.
            from src.manager.maintain import close_delegated_charge
            close_delegated_charge(external_token)

            peer_refund = utils.from_amount(
                BeeClient.stop_service(
                    node_channel(peer_uri, expected_peer_id=peer_id), token=external_token,
                    # The father of the child on the peer is this node's client there.
                    client_id=sc.get_peer_client(peer_id=peer_id) or "",
                ).amount
            )
            # The peer's figure, in the peer's MU, and it settles on the peer: it is
            # credited to the client row this node holds there, which is this node's
            # own wholesale position (`balance_on_other_peer` reads it back). It is
            # not what the father is owed and is not converted into local MU -- the
            # father's claim is the deposit he paid *here*, on the row below, which
            # the maintenance tick has been spending down at the rate the peer
            # quoted. Logged rather than dropped so an operator can see both sides.
            log.LOGGER(
                f"Peer {short_key(peer_id)} refunded {peer_refund} of its own MU to this node's "
                f"deposit there when {external_token} stopped."
            )

            father_id = sc.get_external_father_id(token=external_token)
            serialized_instance = sc.get_delegated_instance(token=external_token)

            # The row is settled only after the peer confirmed the stop: if StopService
            # raised the row stays alive, so the stop can be retried and the refund
            # reconciled, rather than orphaning an instance the peer may still run.
            refund = sc.settle_stop(token, reason, delegated=True,
                                    father_id=father_id, credit=credit)
            if refund is None:
                log.LOGGER(f"Delegated instance {token} is already dead.")
                return None
            _log_leftover(token=token, father_id=father_id, leftover_mu=refund, credit=credit)

        except Exception as e:
            log.LOGGER('Error purging external instance with hashed token ' + token + ' ' + str(e))
            return None
        finally:
            # Local tunnel endpoints are our own listeners; tearing them down is
            # independent of the remote call and must happen even when it fails,
            # or the listener socket, its serving thread and the bound port leak
            # for the process lifetime. close() is idempotent.
            if external_token:
                delegated_endpoints.close(token=external_token)

    # Block the parent's access to the ports of the removed service.
    if sc.internal_instance_exists(id=father_id):  # Check if the father is an internal instance.
        try:
            if serialized_instance is None:  # ``stored_instance`` reads it as empty.
                raise ValueError("The instance has no stored definition.")
            stored = descriptor_store.stored_instance(serialized_instance)
            instance = stored.instance
            protocols_by_port: Dict[int, Optional[TransportProtocol]] = {}
            for api_slot in instance.api.slot:
                protocols_by_port[api_slot.port] = resolve_slot_transport_protocols(
                    api_slot,
                    logger_fn=log.LOGGER,
                    context=f"[STOP][{father_id}]",
                    bibliography=stored.bibliography,
                )

            for uri_slot in instance.uri_slot:
                internal_port = uri_slot.internal_port
                protocol = protocols_by_port.get(internal_port)
                if not protocol:
                    log.LOGGER(
                        f"[STOP][{father_id}] No host-supported transports for internal slot {internal_port}. Skipping firewall cleanup."
                    )
                    continue
                for uri in uri_slot.uri:
                    if not remove_firewall_rule(
                        vmachine_id=father_id,
                        ip=uri.ip,
                        port=uri.port,
                        protocol=protocol,
                    ):
                        log.LOGGER(
                            f"Firewall remove_rule failed for parent instance {father_id} "
                            f"({uri.ip}:{uri.port}/{protocol.value})"
                        )
                        # TODO This should be controlled.
        except Exception as e:
            log.LOGGER(f"Exception removing rules for the father {father_id}")

    return refund


# Modify an instance's deposit, in MU.
_delegation_locks: Dict[str, threading.RLock] = {}
_delegation_locks_guard = threading.Lock()


def delegation_lock(alias: str) -> threading.RLock:
    """The lock of one instance's deposit: ``modify_deposit`` holds it from the call to
    the peer until the net that it sent is written, and the maintenance tick holds it
    from reading that net until it has charged. The peer moves the balance of a child
    first and this node writes the net after, so a tick that read both in between would
    charge a withdrawal as consumption, or give back a top-up that the next tick charges
    again.

    A stop of a delegated instance holds it too. The call of ``modify_deposit`` to the
    peer has a time limit (``peer_call_timeout``). The call that stops the instance has
    none, because the peer answers after the notice of the service. A peer that never
    answers keeps the lock until the node restarts. The tick does not wait for the lock:
    when another thread holds it, the tick charges that child at a later tick."""
    with _delegation_locks_guard:
        return _delegation_locks.setdefault(alias, threading.RLock())


def forget_delegation_locks(alive: Iterable[str]) -> int:
    """Drop the locks of the instances that are not in ``alive``, and return how many.

    Without this, ``_delegation_locks`` keeps one entry for each alias for ever. A lock
    that a thread holds stays. A thread that took a lock just before it was dropped can
    run at the same time as another thread that makes a new one, but only for an
    instance that is dead: ``modify_deposit`` gives an error for it."""
    alive = set(alive)
    dropped = 0
    with _delegation_locks_guard:
        for alias in [alias for alias in _delegation_locks if alias not in alive]:
            lock = _delegation_locks[alias]
            if lock.acquire(blocking=False):
                try:
                    del _delegation_locks[alias]
                    dropped += 1
                finally:
                    lock.release()
    return dropped


def actor_of(account_id: str) -> str:
    """Who an account is, for ``detail.actor``: a client, or else an instance."""
    return ledger.ACTOR_CLIENT if sc.client_exists(client_id=account_id) else ledger.ACTOR_INSTANCE


def modify_deposit(amount_mu: int, service_token: str,
                   actor: Optional[str] = None) -> Tuple[bool, str]:
    from src.manager.statement_check import peer_call_timeout

    lock = delegation_lock(service_token)
    # The tick holds the lock while it reads the child on the peer, and each of those
    # reads has a time limit. A longer wait means that something is wrong.
    if not lock.acquire(timeout=4 * peer_call_timeout()):
        return False, "The deposit of this instance is being charged. Try again."
    try:
        return _modify_deposit(amount_mu, service_token, actor)
    finally:
        lock.release()


def _modify_deposit(amount_mu: int, service_token: str,
                    actor: Optional[str] = None) -> Tuple[bool, str]:
    """Move ``amount_mu`` between an instance and its father: a positive figure tops the
    instance up out of the father's balance, a negative one gives it back.

    ``service_token`` is the instance token, exactly: the ModifyDeposit RPC calls this,
    and an RPC takes a token, never a name (a name is guessable). ``nodo
    modify_deposit`` resolves a name to the token before it calls this.

    No MU moves before the instance is known to keep a balance of 0 or more. On a
    delegated instance the father is credited only after the peer has moved its side,
    and a top-up the peer refuses is given back to the father.

    ``actor`` is who asked (``ledger.ACTORS``), and goes in ``detail.actor`` of every row.
    ``None`` is the father of the instance: a client or an instance asking through the
    gateway. The operator passes ``ledger.ACTOR_OPERATOR``.
    """
    log.LOGGER(f"Modify deposit of {service_token} by {format_mu(abs(amount_mu))}")

    if amount_mu == 0:
        return True, 'Nothing to modify'

    is_internal = sc.internal_instance_exists(id=service_token)
    external_token = None

    if is_internal:
        father_id = sc.get_internal_father_id(id=service_token)
    else:
        external_token = sc.get_delegated_token_by_id(id=service_token)
        if not external_token:
            log.LOGGER(f"ERROR: The service {service_token} is not a valid external service.")
            return False, 'Invalid external service token'

        father_id = sc.get_external_father_id(token=external_token)

    if not father_id:
        log.LOGGER(f"ERROR: The service {service_token} (internal {is_internal})  doesn't have father.  This should never happen.")
        return False, 'No father id'

    detail = {"actor": actor or actor_of(father_id)}

    # Before any MU moves: crediting the father first and finding afterwards that the
    # instance had less than asked for made MU out of nothing.
    current = sc.get_instance_balance(id=service_token) if is_internal \
        else sc.get_delegated_balance(token=external_token)
    desired_amount = current + amount_mu
    if desired_amount < 0:
        return False, "The instance does not have that balance"

    if is_internal:
        # Both sides in one transaction: the father and the child each get a row.
        try:
            if amount_mu > 0:
                sc.transfer(father_id, service_token, amount_mu, ledger.TOP_UP,
                            child=service_token, allow_debt=ALLOW_DEBT, detail=detail)
            else:
                sc.transfer(service_token, father_id, -amount_mu, ledger.WITHDRAWAL,
                            child=service_token, detail=detail)
        except ledger.InsufficientBalance:
            return False, 'Error charging the father'
        except ledger.NoSuchAccount:
            return False, f'ERROR: The father ID {father_id} is neither a client nor an internal service.'
        return True, "Deposit modified correctly"

    top_up_refunds = []
    reservation = None
    if amount_mu > 0:
        log.LOGGER(f"Charge father {father_id}")
        if not spend_mu(
                id=father_id,
                amount_mu=amount_mu,
                refund_function_container=top_up_refunds,
                kind=ledger.TOP_UP,
                instance_token=service_token,
                detail=detail,
        ):
            return False, 'Error charging the father'

    def give_back_top_up(keep_reservation: bool = False) -> None:
        # The father paid for a top-up the peer never received. When the answer was
        # lost, the peer may have received it all the same: the reservation stays, and
        # its window (``statement_check.top_up_grace_seconds``) ends it.
        if not keep_reservation:
            sc.drop_top_up_reservation(reservation)
        if top_up_refunds and not top_up_refunds.pop()():
            log.LOGGER(f"Could not give {format_mu(amount_mu)} back to {father_id}.")

    from src.manager.statement_check import peer_call_timeout, unreachable

    asked = False
    try:
        peer_id = sc.get_peer_id_by_external_service(token=external_token)
        if not peer_id:
            log.LOGGER(f"No peer for the token {external_token}")
            give_back_top_up()
            return False, "No peer found for the external service."

        # The peer prices the instance in its own MU, so what travels is the
        # translated figure -- the same crossing `configuration_for_peer` makes
        # for the initial deposit. Rounding goes the direction that cannot pay
        # the client's costs out of this node's pocket: a top-up hands the peer
        # no more than the value moved, a withdrawal takes back no less than
        # what was credited here.
        payment_system = matching_payment_system(peer_id)
        peer_amount = convert_mu(
            abs(amount_mu),
            from_mu_per_unit=payment_system.local_mu_per_unit,
            to_mu_per_unit=payment_system.peer_mu_per_unit,
            round_up=amount_mu < 0,
        )
        if amount_mu > 0:
            # Before the peer is asked: its row may show in our account, and be checked,
            # before the call returns (``statement_check.account_faults``).
            reservation = sc.reserve_top_up(service_token, peer_amount)
        asked = True
        _output = BeeClient.modify_deposit(
            peer_channel(peer_id),
            difference=utils.to_amount(
                -peer_amount if amount_mu < 0 else peer_amount
            ),
            service_token=external_token,
            timeout=peer_call_timeout(),
            client_id=sc.get_peer_client(peer_id=peer_id) or "",
        )
        if _output is None:
            # The peer closed the call with no answer: like a lost answer.
            raise ConnectionError(f"{peer_id} gave no answer to ModifyDeposit.")
    except Exception as e:
        log.LOGGER(f"Exception on modify_deposit for external service: {e}")
        give_back_top_up(keep_reservation=asked and (
            unreachable(e) or isinstance(e, ConnectionError)))
        return False, "Node error."

    if not _output.accepted:
        give_back_top_up()
        return False, _output.reason

    # Only once the peer has actually moved its side. A local row raised for a top-up
    # the peer never received would refund the father at the stop for runtime that was
    # never bought, out of this node's own pocket; a father credited for a withdrawal
    # the peer refused would hold MU that exists nowhere.
    #
    # The rows and the net that this node has sent to the peer are written together:
    # the tick takes that net out of what the balance of the child fell by, so that a
    # withdrawal is not charged as consumption and a top-up does not hide any. The peer
    # writes the same change in the statement of the child as a `top_up` or a
    # `withdrawal`, and the tick does not count those as consumption either
    # (`statement_check.consumption`).
    try:
        if amount_mu < 0:
            log.LOGGER(f"Credit father {father_id}")
        sc.move_delegated_deposit(
            service_token, father_id, amount_mu, -peer_amount if amount_mu < 0 else peer_amount,
            detail=detail)
    except ledger.NoSuchAccount:
        return False, f'ERROR: The father ID {father_id} is neither a client nor an internal service.'
    return True, "Deposit modified correctly"
