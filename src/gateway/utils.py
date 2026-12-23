from __future__ import annotations
import hashlib
import ipaddress
import os
import shutil
import threading
import time
from collections import OrderedDict
from typing import Dict, Generator, List, Optional, Tuple

import netifaces as ni

from src.utils import uri_facts
from src.utils.network import is_globally_routable as _is_globally_routable

from src.payment_system.ledgers import local_payment_methods, register_local_contracts
from protos import celaut_pb2 as celaut, celaut_pb2
from protos import registry_pb2
from src.utils import logger as log
from src.utils import keyvalue, partial_service
from src.routing.policy import hidden_mode
from src.routing.tor import is_onion_host
from src.utils.config import ConfigManager
from src.identity.transport_stack import (
    ONION_V3_TAG,
    declare_transport,
    declare_transport_stack,
    share_prose_on_get_peer_info,
)
from src.utils.utils import (
    get_local_ip_from_network,
    is_virtual_interface
)

env_manager = ConfigManager()

# Both read on use rather than at import: neither port may be assigned yet when this
# module loads, and an unassigned TLS one must raise where it is needed, not here.
def _gateway_port() -> int:
    return env_manager.get_gateway_port()


# The plain-gRPC port, when the node serves one (see src/serve.py). Services get this
# one rather than the TLS port: they speak plain gRPC over a hop that never leaves the
# host. 0 when the node serves TLS only.
def _plaintext_gateway_port() -> int:
    return env_manager.get_plaintext_gateway_port()


REGISTRY = env_manager.get("REGISTRY")
METADATA_REGISTRY = env_manager.get("METADATA_REGISTRY")


# Guards the lazy recovery below: registering a contract spins up the ledger runtime
# (a JVM and a node connection, for Ergo), so a node that genuinely has no usable
# wallet must not pay that cost on every incoming GetPeerInfo. The lock makes the
# "once per process" bound hold under concurrent GetPeerInfo (gRPC serves it on
# several threads); without it two callers could both retry and spin two JVMs.
_local_contracts_retried = False
_local_contracts_lock = threading.Lock()


def _local_payment_contracts() -> list:
    """The payment contracts to present, recovering from a skipped ledger init.

    ``init()`` writes the LOCAL contract row once at daemon boot and is skipped when
    its runtime dependency is unavailable at that instant — Java installed *after*
    the daemon started, for instance. Presenting ourselves with no payment contract
    makes this node unpayable for as long as it stays up, so retry the registration
    once before announcing nothing.
    """
    global _local_contracts_retried

    contracts = list(local_payment_methods())
    if contracts:
        return contracts

    with _local_contracts_lock:
        # Re-check inside the lock: another thread may have just retried (and
        # possibly registered the contract) while we waited.
        if _local_contracts_retried:
            return list(local_payment_methods())
        _local_contracts_retried = True
        log.LOGGER('No local payment contract registered; retrying the ledger init.')
        register_local_contracts()
        return list(local_payment_methods())


def _uri_for_network(network: str) -> celaut.Uri:
    uri = celaut.Uri()
    if network == "localhost":
        uri.ip = "127.0.0.1"
        log.LOGGER('Using localhost IP: 127.0.0.1')
    elif network:
        try:
            uri.ip = ni.ifaddresses(network)[ni.AF_INET][0]['addr']
            log.LOGGER(f'Using network interface {network} with IP: {uri.ip}')
        except (ValueError, KeyError, IndexError) as e:
            log.LOGGER('You must specify a valid interface name ' + network)
            raise Exception('Error generating gateway instance --> ' + str(e))
    else:
        raise ValueError('Network interface name cannot be None')
    uri.port = _gateway_port()
    return uri


def _public_host() -> Optional[str]:
    """The outward-facing host to advertise: ``network.PUBLIC_IP``, else the outbound IP.

    Reuses ``resolve_public_host``, which is exactly the filter issue #236 point 7
    names: it prefers the operator-configured value (a public IP *or* a DNS name --
    which is how a DDNS hostname reaches peers at all), falls back to the outbound
    interface address, and refuses to publish anything private, loopback or
    link-local, since a LAN address is meaningless to a remote peer.
    """
    from src.utils.network import get_local_ip, resolve_public_host

    try:
        outbound_ip = get_local_ip()
    except Exception as e:
        log.LOGGER(f'Could not resolve the outbound IP: {e}')
        outbound_ip = None

    return resolve_public_host(
        configured=str(env_manager.get("network.PUBLIC_IP", "") or ""),
        outbound_ip=outbound_ip,
    )


def _public_port(internal_port: int) -> int:
    """The port to advertise alongside ``_public_host()``: ``network.PUBLIC_TCP_PORT``,
    else ``internal_port``.

    A router forwarding a different external port than the one this node listens on
    internally needs that external port announced, or a remote peer is told to
    connect to a port nothing is actually listening on there.
    """
    from src.utils.network import resolve_public_port

    return resolve_public_port(
        configured=str(env_manager.get("network.PUBLIC_TCP_PORT", "") or ""),
        internal_port=internal_port,
    )


def _is_loopback(ip: str) -> bool:
    """True for the whole loopback range, not just 127.0.0.1 / ::1."""
    try:
        return ipaddress.ip_address(ip).is_loopback
    except ValueError:
        return False


def _is_guest_network(interface: str, ip: str) -> bool:
    """Whether ``ip`` on ``interface`` is the host side of the network of the guests (#655).

    That is the bridge ``virtualizers.ch.NETWORK_BRIDGE_NAME``, or any address in
    ``virtualizers.ch.NETWORK_SUBNET``. The bridge name is a setting, so a prefix of the
    name is not enough. The guests reach the node there (``nodo doctor`` says so), and
    nobody else can: a client that dials it waits for a timeout, or reaches another machine
    on a LAN that uses the same subnet.
    """
    bridge = str(env_manager.get("virtualizers.ch.NETWORK_BRIDGE_NAME", "nodo-br-ch") or "").strip()
    if bridge and (interface or "").strip() == bridge:
        return True
    subnet = str(env_manager.get("virtualizers.ch.NETWORK_SUBNET", "192.168.200.0/24") or "").strip()
    try:
        return ipaddress.ip_address(ip) in ipaddress.ip_network(subnet, strict=False)
    except ValueError:
        return False


def _uris_for_all_interfaces() -> List[celaut.Uri]:
    """Every address this node is reachable at, not just one caller's subnet.

    Before issue #236, GetPeerInfo picked the single interface matching whoever
    asked (``get_network_name(direction=caller_ip)``), so two callers on different
    subnets each learned only the one address matching their own -- never the other.
    ``uri_slot.uri`` is already ``repeated``, so announcing several addresses under
    the one gateway port needs no schema change.

    Container/VPN interfaces (docker0, br-*, veth*, ...) are skipped outright via
    ``is_virtual_interface``: their addresses (e.g. 172.17.0.1) are real on this
    host but unreachable from anywhere else, so they are never a candidate LAN
    address, let alone a routable one. The same holds for the network of the guests of
    this node (``_is_guest_network``, #655), which the list of prefixes cannot name
    because its bridge is a setting. ``build_invite`` reads this list, so an invitation
    does not carry that address either.

    The public host comes first, because it is the one a remote peer can actually
    use and ``generate_uris_by_peer_id`` yields in insertion order. Private/LAN
    addresses are announced only when ``network.ANNOUNCE_PRIVATE_ADDRESSES`` is set:
    by default they are noise to a remote peer, they cost it a 1s connect timeout
    each, and -- being shared strings like ``172.17.0.1`` -- they collide across
    unrelated peers in the address-keyed lookups.
    """
    onion = _onion_uris()
    if hidden_mode():
        # Nothing but the onion address: an IP in this list is the one thing hidden mode
        # exists to keep out. Empty until Tor is up, and then the node is not reachable.
        if not onion:
            log.LOGGER('Hidden mode: the onion service is not up yet; announcing no address.')
        return onion

    uris: List[celaut.Uri] = []
    seen_ips = set()

    public_host = _public_host()
    if public_host:
        seen_ips.add(public_host)
        public_port = _public_port(_gateway_port())
        uris.append(celaut.Uri(ip=public_host, port=public_port))
        log.LOGGER(f'Announcing public host {public_host}:{public_port}')

    announce_private = bool(env_manager.get("network.ANNOUNCE_PRIVATE_ADDRESSES", False))
    private: List[celaut.Uri] = []
    for interface in ni.interfaces():
        if is_virtual_interface(interface):
            continue
        try:
            ip = get_local_ip_from_network(interface, allow_link_local=False)
        except (KeyError, ValueError):
            continue
        if ip in seen_ips or _is_loopback(ip) or _is_guest_network(interface, ip):
            continue
        seen_ips.add(ip)
        if _is_globally_routable(ip):
            uris.append(celaut.Uri(ip=ip, port=_gateway_port()))
        else:
            private.append(celaut.Uri(ip=ip, port=_gateway_port()))

    if announce_private:
        uris.extend(private)
    elif not uris:
        # Nothing globally routable to announce -- a node on a LAN with no
        # network.PUBLIC_IP set. Announce the LAN addresses anyway: they are useless
        # to a remote peer, but they are what makes an all-on-one-LAN deployment work
        # at all, and they beat the loopback fallback below, which is useful to nobody.
        # Not logged: it is the normal case on a LAN, and this runs on every call.
        uris.extend(private)

    uris.extend(onion)

    if not uris:
        # Not even a private address. Loopback is only useful to this process and is
        # actively wrong for any remote caller, so announce nothing instead.
        log.LOGGER('No reachable address to announce; leaving GetPeerInfo uri list empty.')
    return uris


def _onion_uris() -> List[celaut.Uri]:
    """This node's onion address, once Tor is up and hosts the gateway there.

    Not before: an address announced while the service is down is one every peer
    would spend a timeout on. ``announcement_change`` re-sends the announcement when
    this appears.
    """
    from src.routing import registry
    from src.routing.policy import announce_onion

    host, port = registry.TOR.onion_host(), registry.TOR.onion_port()
    if not announce_onion() or not host or not port or not registry.TOR.available():
        return []
    return [celaut.Uri(ip=host, port=port)]


# The last announcement this node signed, and the content it was signed over. A
# GetPeerInfo answer is a public, freely redistributable object -- `_passes_anti_replay`
# says so: `ts` guards only against a downgrade to a stale address, and nothing from the
# caller enters the signed payload. So signing a distinct one per caller buys nothing,
# on an unauthenticated RPC anyone can invoke at any rate they like. It also costs the
# *receiver*: a new `ts` every time drives a full `update_peer_instance` on each repeat,
# including on-chain revalidation of the announced proofs.
#
# Not persisted, deliberately. A restart signing afresh is correct and cheap, and a
# `ts` restored from disk on a host whose clock moved back is not.
# Keyed by content digest and holding more than one, because this node announces
# itself in two shapes: `generate_full_node_peer_info` (every interface, what
# GetPeerInfo and `nodo connect` answer with) and `generate_node_peer_info` (one bridge
# address, built per service launch). Their digests differ, so a single slot had each
# call evicting the other's entry, and a node launching instances while serving
# GetPeerInfo thrashed to a ~0% hit rate -- the case the cache exists for (issue #329).
#
# Bounded, and small: the shapes are enumerable, not per-caller. Nothing in the message
# depends on who is asking, so a growing key space here would mean something else went
# wrong. Whichever entry is oldest goes when the bound is reached.
_SIGNED_PEER_LOCK = threading.Lock()
_signed_peers: "OrderedDict[str, Tuple[bytes, float]]" = OrderedDict()
_SIGNED_PEERS_MAX = 4

# How long a signed announcement may be re-served. It bounds how stale a `ts` can be,
# and it matters most when an operator has set `network.ADDRESS_VALIDITY_SECONDS`: the
# expiry each URI advertises counts forward from that `ts`, so a frozen one would age.
# Clamped to a fraction of that validity for the same reason.
_SIGNED_PEER_TTL_S = 60.0
_SIGNED_PEER_TTL_FRACTION = 0.1


def _signed_peer_ttl() -> float:
    """How long the cached announcement stays servable."""
    try:
        validity = int(env_manager.get("network.ADDRESS_VALIDITY_SECONDS", 0) or 0)
    except (TypeError, ValueError):
        validity = 0
    if validity <= 0:
        # No expiry is advertised at all, so nothing in the message ages with `ts`.
        return _SIGNED_PEER_TTL_S
    return min(_SIGNED_PEER_TTL_S, validity * _SIGNED_PEER_TTL_FRACTION)


def _content_digest(peer: celaut_pb2.Peer) -> str:
    """A digest of what ``peer`` announces, without its ``ts`` and the expiry of its uris.

    A key of the local cache only: never sent and never compared by another node. The
    signature covers the exact bytes of the ``Signed.Body`` (REASON 6.2), so there is no
    canonical digest of a Peer in the contract.
    """
    copy = celaut_pb2.Peer()
    copy.CopyFrom(peer)
    copy.ClearField("ts")
    for uri in copy.uri:
        uri_facts.clear_expiry(uri)
    return hashlib.sha256(copy.SerializeToString(deterministic=True)).hexdigest()


def _cached_announcement(digest: str) -> Optional[celaut_pb2.Signed]:
    """The stored ``Signed`` announcement when it still describes ``digest``, else None.

    The caller holds ``_SIGNED_PEER_LOCK`` across this and the signing that may follow,
    so callers that arrive together pay for one signature.
    """
    entry = _signed_peers.get(digest)
    if entry is None:
        return None
    blob, signed_at = entry
    if time.monotonic() - signed_at > _signed_peer_ttl():
        del _signed_peers[digest]
        return None
    return celaut_pb2.Signed.FromString(blob)


def _sign_peer(peer: celaut_pb2.Peer) -> Optional[celaut_pb2.Signed]:
    """``peer`` in a ``Signed`` by this node's identity key, or None with no key.

    The node stamps ``ts`` and the expiry of each address, then signs the exact bytes
    of the body (``src/identity/signed.py``). The signer of the body is the identity of
    the node, so the Peer holds no key and no signature of its own. A reader refuses a
    Peer that is not in a Signed that verifies (``manager.open_peer``).
    """
    from src.identity.signed import wrap
    from src.utils.network import uri_expiry

    digest = _content_digest(peer)
    with _SIGNED_PEER_LOCK:
        cached = _cached_announcement(digest)
        if cached is not None:
            return cached

        ts = int(time.time())
        expiry = uri_expiry(ts)
        peer.ts = ts
        for uri in peer.uri:
            uri_facts.set_expiry(uri, expiry)
        signed = wrap(peer)
        if signed is not None:
            _signed_peers[digest] = (signed.SerializeToString(), time.monotonic())
            _signed_peers.move_to_end(digest)
            while len(_signed_peers) > _SIGNED_PEERS_MAX:
                _signed_peers.popitem(last=False)

    if signed is None:
        log.LOGGER(
            'No identity key, so this node cannot sign its announcement and every peer '
            'will refuse it. Check identity.MNEMONIC.'
        )
    return signed


def _build_peer(uris: List[celaut.Uri]) -> Optional[celaut_pb2.Signed]:
    return _sign_peer(_unsigned_peer(uris))


def _unsigned_peer(uris: List[celaut.Uri], *, quiet: bool = False) -> celaut_pb2.Peer:
    """Everything this node announces at ``uris``, before it is signed.

    Each address gives its tree of layers (``Uri.protocol``): the transport (``tcp``, or
    ``tor-onion-v3`` for an onion name) and the stack of the gateway above it
    (``src/identity/transport_stack.py``). ``quiet`` drops the log lines, for a caller
    that builds the announcement on a timer only to see whether it changed.

    ``Peer.rates``, ``Peer.limits``, ``Peer.resources``, ``Peer.devices`` and the
    conditions and promises are written from the formals of ``contract/descriptors/``
    (stages 4 to 6 of ``contract/PENDING.md``). Until those stages, a list that this node
    cannot write from a formal stays empty: an empty list gives no data, and a reader
    asks ``GetServiceEstimatedCost`` and ``GetResourceAvailability`` for the real answer.
    """
    peer = celaut_pb2.Peer()
    prose = share_prose_on_get_peer_info()
    for uri in uris:
        announced = peer.uri.add(ip=uri.ip, port=uri.port)
        declare_transport_stack(
            announced, prose=prose,
            tag=ONION_V3_TAG if is_onion_host(uri.ip) else "tcp",
        )

    payment_contracts = _local_payment_contracts()
    if not quiet:
        log.LOGGER(f'Using {len(payment_contracts)} local payment methods')
    if payment_contracts:
        peer.payment_contracts.extend(payment_contracts)

    _add_announced_terms(peer, quiet=quiet)
    return peer


def _add_announced_terms(peer: celaut_pb2.Peer, *, quiet: bool) -> None:
    """The rates, limits, resources and terms that this node can write from formals.

    Each part is best effort: a part that fails is left out and logged, so the node
    still announces its addresses.
    """
    for name, fill in _ANNOUNCED_TERMS:
        try:
            fill(peer)
        except Exception as e:
            if not quiet:
                log.LOGGER(f'Could not write {name} in the announcement: {e}')


# (name, function that fills that part of a Peer). The stages 4 to 6 add their parts.
_ANNOUNCED_TERMS: List[Tuple[str, object]] = []


def _fill_resources(peer: celaut_pb2.Peer) -> None:
    from src.utils.cost_functions.architecture_resources import announced_resources

    peer.resources.extend(announced_resources())


_ANNOUNCED_TERMS.append(("the resources", _fill_resources))


def _fill_conditions(peer: celaut_pb2.Peer) -> None:
    """The conditions ``schedule`` and ``on-close`` of the activity window of the node.

    With no window, the node is always open and the announcement has no schedule."""
    from src.utils import terms

    peer.conditions.extend(terms.node_terms(None)["conditions"])


_ANNOUNCED_TERMS.append(("the schedule", _fill_conditions))


# The function that writes each list of the announcement. ``nodo offer`` reads it to say where
# the code writes an entry. A list with no function (rates, limits, devices, promises) is
# one that this node does not write yet.
ANNOUNCED_BY: Dict[str, object] = {
    "payment_contracts": _local_payment_contracts,
    "resources": _fill_resources,
    "conditions": _fill_conditions,
}


def peer_gateway_instance(peer: celaut_pb2.Peer) -> celaut.Instance:
    """Convert a ``Peer`` into the ``Instance`` shape ``ConfigurationFile.gateway``
    expects.

    ``Instance`` still groups addresses under an ``internal_port``, so all of
    ``peer.uri`` is folded into one slot. The rates ride in that slot because an
    ``Instance`` has nowhere else to carry them.

    The port is the *plaintext* one when this node serves it (issue #257): this is what
    a service we execute is told to talk to, and a service speaks plain gRPC. Since the
    service learns the address from this message rather than by convention, there is
    nothing for it to guess -- and nothing to pin. With the plaintext port disabled it
    falls back to the TLS port, and then a service does have to speak TLS.
    """
    port = _plaintext_gateway_port() or _gateway_port()
    instance = celaut.Instance()

    slot = instance.api.slot.add()
    slot.port = port
    from src.identity.transport_stack import transport_descriptor
    slot.protocol.add().protocol.CopyFrom(transport_descriptor("tcp"))
    # The prices of the node ride in the slot of its gateway (Service.Api.Slot.rates).
    slot.rates.extend(peer.rates)
    instance.api.payment_contracts.extend(peer.payment_contracts)

    uri_slot = instance.uri_slot.add()
    uri_slot.internal_port = port
    # The peer's addresses, but at the port a service is meant to use: peer.uri carries
    # the announced (TLS) port, which is not the one being handed over here.
    uri_slot.uri.extend(celaut.Uri(ip=u.ip, port=port) for u in peer.uri)
    return instance


def plaintext_gateway_host() -> str:
    """The single address the plain-gRPC gateway listens on (issue #257).

    Deliberately *not* ``[::]``. That port serves the same, unauthenticated ``Gateway``
    as the TLS one, so every interface it answers on is one more network that reaches
    the full API with nothing to prove who is calling -- which is what the TLS port was
    introduced to stop.

    So it binds where the config file already says this node's gateway is:
    ``virtualizers.ch.NETWORK_BRIDGE_NAME``, the same setting
    :mod:`src.utils.configuration_file` resolves to fill ``__config__.gateway``. The
    listening address and the advertised one come out of one call, so they cannot drift
    apart, and a service finds the port exactly where its ``__config__`` told it to look
    -- the proto contract, rather than a separate env var, decides.

    Loopback is the fallback when the bridge is not up yet (a fresh install, or a
    virtualizer that never created it): the local hop still works, and a caller off-host
    is refused by the kernel rather than by an ACL nobody wrote.
    """
    network = env_manager.get("virtualizers.ch.NETWORK_BRIDGE_NAME", "nodo-br-ch")
    try:
        host = _uri_for_network(network).ip
    except Exception as e:
        log.LOGGER(
            f'No address on the gateway network {network} ({e}); binding the plaintext '
            'gateway to loopback. Services on another interface will not reach it until '
            'that network exists.'
        )
        return "127.0.0.1"

    # An interface can hold a wildcard-ish address; refuse it rather than quietly
    # serving the whole host.
    if host in ("0.0.0.0", "::", ""):
        log.LOGGER(
            f'The gateway network {network} resolves to {host!r}, which is every '
            'interface; binding the plaintext gateway to loopback instead.'
        )
        return "127.0.0.1"

    return host


def generate_node_peer_info(network: str) -> celaut_pb2.Peer:
    """A Peer with the address of a single, specific network. Not signed.

    For internal uses that need exactly one network's address (a container's bridge
    network, a service's own gateway config, ``peer_gateway_instance``). It does not
    leave this node as an announcement: P2P discovery uses
    :func:`generate_full_node_peer_info`, which is signed.
    """
    log.LOGGER(f'Generating gateway instance for the network {network}')
    return _unsigned_peer([_uri_for_network(network)])


def generate_full_node_peer_info(fresh: bool = False) -> Optional[celaut_pb2.Signed]:
    """The Signed Peer with every address this node is reachable at, signed with its
    identity key (None without a key). Used for peer-to-peer discovery (GetPeerInfo, IntroducePeer
    self-announce) -- see :func:`generate_node_peer_info` for the single-network form.

    ``fresh`` signs it now rather than re-serving a cached signature. A peer only stores
    an announcement whose ``ts`` is newer than the last one it accepted
    (``manager._passes_anti_replay``), and the cache is keyed on content: an
    announcement that changed *back* -- an address that left and returned, a policy
    turned off and on again -- would otherwise come out of it with a ``ts`` older than
    the one in between, and be dropped as stale by exactly the peers it is pushed to.
    """
    log.LOGGER('Generating gateway instance for all reachable interfaces')
    if fresh:
        with _SIGNED_PEER_LOCK:
            _signed_peers.clear()
    return _build_peer(_uris_for_all_interfaces())


def announcement_digest() -> str:
    """A digest of what :func:`generate_full_node_peer_info` would announce right now.

    The same digest the signed-announcement cache keys on (``_content_digest``), so two
    calls agree exactly when the announcement a peer would receive has not changed.
    Nothing is signed: this is what ``src/manager/announcement_change.py`` polls to
    decide whether known peers must be told.
    """
    return _content_digest(_unsigned_peer(_uris_for_all_interfaces(), quiet=True))


# If the service is not on the registry, save it.
def save_service(
        metadata: Optional[registry_pb2.Metadata],
        service_dir: str,
        service_hash: str
) -> bool:
    def __save():
        log.LOGGER('Save service on disk')
        try:
            partial_service.keep_blocks(service_dir)
            shutil.move(service_dir, REGISTRY + service_hash)
        except Exception as e:
            log.LOGGER(f'Exception saving a service {service_hash}: ' + str(e))
            return False
        if metadata:
            try:
                with open(METADATA_REGISTRY + service_hash, "wb") as f:
                    f.write(metadata.SerializeToString())
            except Exception as e:
                log.LOGGER(f'Exception writing metadata of {service_hash}: ' + str(e))
                return False
        return True

    if os.path.exists(os.path.join(REGISTRY, service_hash)):
        return True
    if not __save():
        return False
    _split_oversized_filesystem_block(service_hash)
    return True


def _split_oversized_filesystem_block(service_hash: str):
    """Right after a service is received: a peer may have sent its filesystem block
    with more inline than a message can be parsed from. Done here so the block is
    stored small from the start; the build does the same check again
    (`load_container_filesystem`), so a failure here only costs the time."""
    from src.utils.container_filesystem import split_oversized_filesystem_block
    from src.utils.utils import load_service_from_disk
    try:
        split_oversized_filesystem_block(load_service_from_disk(service_hash))
    except Exception as e:
        log.LOGGER(f'Could not give the filesystem block of {service_hash} sub-blocks: {e}')
