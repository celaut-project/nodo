from __future__ import annotations
import collections
import os
import socket
import threading
import time
import typing
import ipaddress
from contextlib import nullcontext
from decimal import Decimal
from typing import Generator, Optional

import netifaces as ni
from bee_rpc.block_driver import WITHOUT_BLOCK_POINTERS_FILE_NAME as WITHOUT_BLOCKS_FILE_NAME  # <-- Esto es engañoso, porque el nombre del archivo es "without_block_pointers" y no "without_blocks".  Pero realmente el archivo es el objeto con punteros en lugar de bloques directamente.
from bee_rpc.client import Dir

from protos import celaut_pb2 as celaut
from protos import registry_pb2
from protos import celaut_pb2
from src.database.access_functions.peers import get_peer_ids, get_peer_directions
from src.manager.resources import mem_manager
from src.routing import registry
from src.utils import descriptor_blocks, formal_parts
from src.utils.block_tree import InvalidBlockIdError
from src.utils import logger as log
from src.utils.registry_errors import (
    ServiceNotInRegistry,
    ServiceRegistryError,
    ServiceSpecUnavailable,
)
from src.utils.tools.recursion_guard import recursion_guard_message
from src.utils.verify import get_service_hex_main_hash
from src.utils.hashing import get_configured_hash_id
from src.utils.config import ConfigManager

env_manager = ConfigManager()

REGISTRY = env_manager.get("REGISTRY")
METADATA_REGISTRY = env_manager.get("METADATA_REGISTRY")
WAIT_FOR_UNLOCK_MEMORY = env_manager.get("builder.WAIT_FOR_UNLOCK_MEMORY")

def get_grpc_uri(instance: celaut.Instance) -> celaut.Uri:
    for slot in instance.api.slot:
        # if 'grpc' in slot.transport_protocol and 'http2' in slot.transport_protocol: # TODO
        # If the protobuf lib. supported map for this message it could be O(n).
        for uri_slot in instance.uri_slot:
            if uri_slot.internal_port == slot.port:
                return uri_slot.uri[0]
    raise Exception('Grpc over Http/2 not supported on this service ' + str(instance))


def service_hashes(
        hashes: typing.List[celaut_pb2.Hash]
) -> Generator[celaut.Hash, None, None]:
    for _hash in hashes:
        yield _hash


def load_service_from_disk(service_hash: str) -> celaut.Service:
    """Read a service spec from the local registry, or raise saying why not.

    :class:`ServiceNotInRegistry` when this node does not store the spec,
    :class:`ServiceSpecUnavailable` when it does but could not load it right now
    (memory-lock timeout, I/O). Callers that authorize on what a spec declares
    must use this one rather than :func:`read_service_outline`, which cannot
    tell them apart -- see #269 and :mod:`src.utils.registry_errors`.

    A file that disappears between the existence check and the read surfaces as
    ``ServiceSpecUnavailable``, not as absence: it is a race with whoever is
    mutating the registry, and the safe reading of a race is "cannot tell yet".
    """
    def expand(stored: descriptor_blocks.StoredService) -> celaut.Service:
        # The big texts of each bibliography are blocks. The result has the bytes that the id
        # covers (src/utils/descriptor_blocks.py).
        size = descriptor_blocks.expansion_size(stored)
        with mem_manager(2 * size, timeout=WAIT_FOR_UNLOCK_MEMORY) if size else nullcontext():
            return descriptor_blocks.expand_bibliographies(stored)

    return _load_stored(service_hash, expand)


def _load_stored(service_hash: str, build: typing.Callable):
    """``build`` of the ``StoredService`` of ``service_hash``, with the errors of
    ``load_service_from_disk``."""
    log.LOGGER('Getting ' + service_hash + ' service from the local registry.')
    filename: str = os.path.join(REGISTRY, service_hash)
    if not os.path.exists(filename):
        raise ServiceNotInRegistry(f"Service {service_hash} is not on the local registry.")

    if os.path.isdir(filename):
        filename = filename + '/' + WITHOUT_BLOCKS_FILE_NAME
    try:
        mem_size = 2 * os.path.getsize(filename)
        log.LOGGER(f"Wait to unlock memory {mem_size}")
        with mem_manager(mem_size, timeout=WAIT_FOR_UNLOCK_MEMORY) as iolock:
            stored = descriptor_blocks.read_stored(os.path.join(REGISTRY, service_hash))
        service = build(stored)
        log.LOGGER(f"Service {service_hash} loaded.")
        return service
    except TimeoutError as e:
        log.LOGGER(
            f"Timed out after {WAIT_FOR_UNLOCK_MEMORY}s waiting to unlock memory for service {service_hash}."
        )
        raise ServiceSpecUnavailable(
            f"Timed out after {WAIT_FOR_UNLOCK_MEMORY}s waiting to unlock memory for "
            f"service {service_hash}."
        ) from e
    except (IOError, FileNotFoundError, InvalidBlockIdError, descriptor_blocks.StoredFormError,
            descriptor_blocks.MissingBlock) as e:
        log.LOGGER(f'The service {service_hash} is on the registry but could not be read: {e}')
        raise ServiceSpecUnavailable(
            f"Service {service_hash} is on the registry but could not be read: {e}"
        ) from e


class ServiceOutline(typing.NamedTuple):
    """A stored service for a reader that compares or matches its descriptors: a start, a
    revive, a price, a report. It has the names of the fields of a ``Service``, and the texts
    that are blocks stay in their blocks.

    The services of the two ``..._environment_workload`` fields have a mark in place of such a
    text. Read their descriptors with ``dependency_bibliography(service)``, never with their
    own ``bibliography``.

    ``message`` is the stored ``Service`` itself, for a reader of each of its fields. It has
    a mark in place of each text that is a block, so read no bibliography from it.

    ``bibliography`` is the one of ``descriptor_blocks.stored_bibliography`` (empty for a
    service with none), so ``descriptor_file.bibliography_of`` reads it as that of a
    ``Service``. This is not a message: do not send, serialize or store it.
    """
    network: typing.Sequence[celaut.Service.Network]
    api: celaut.Service.Api
    container: celaut.Service.Container
    bibliography: list
    initial_environment_workload: typing.Sequence[celaut.Service.Clause]
    possible_environment_workload: typing.Sequence[celaut.Service.Clause]
    prose: str
    dependency_bibliography: typing.Callable[[celaut.Service], typing.Optional[list]]
    message: celaut.Service


class _StoredText(formal_parts.Content):
    """A text of an outline. It is read after the load, so a block that cannot be read then
    is a spec that cannot be read, as at the load."""

    def __init__(self, text: formal_parts.Content, service_hash: str):
        self._text, self._service_hash = text, service_hash
        self.key, self.size, self.block = text.key, text.size, text.block

    def chunks(self) -> typing.Iterator[bytes]:
        try:
            yield from self._text.chunks()
        except Exception as e:  # bee-rpc raises a plain Exception for a corrupted block.
            raise self._unreadable(e) from e

    def check(self) -> None:
        try:
            self._text.check()
        except Exception as e:
            raise self._unreadable(e) from e

    def _unreadable(self, e: Exception) -> ServiceSpecUnavailable:
        log.LOGGER(f"A text of the service {self._service_hash} could not be read: {e}")
        return ServiceSpecUnavailable(
            f"Service {self._service_hash} is on the registry but could not be read: {e}")


def load_service_outline(service_hash: str) -> ServiceOutline:
    """``load_service_from_disk`` for a reader that only compares or matches descriptors. It
    raises the same errors, and the memory that it uses does not grow with the texts that are
    blocks. It reads each block one time, so a service with a missing or corrupted block
    cannot be read, as for the full load.
    """
    def held(bibliography: typing.Optional[list]) -> typing.Optional[list]:
        """``bibliography`` with each text of a block as a ``_StoredText``."""
        return None if bibliography is None else [
            entry if not isinstance(entry, list) else [
                (part[0], _StoredText(part[1], service_hash))
                if isinstance(part, tuple) and isinstance(part[1], formal_parts.Content)
                else part
                for part in entry
            ]
            for entry in bibliography
        ]

    def outline(stored: descriptor_blocks.StoredService) -> ServiceOutline:
        try:
            message = descriptor_blocks.check_texts(stored)
            bibliography = held(descriptor_blocks.stored_bibliography(stored)) or []
            of_dependency = descriptor_blocks.dependency_bibliographies(stored)
        except (OSError, descriptor_blocks.StoredFormError, descriptor_blocks.MissingBlock,
                InvalidBlockIdError):
            raise
        except Exception as e:  # bee-rpc raises a plain Exception for a corrupted block.
            log.LOGGER(f"The service {service_hash} is on the registry but could not be read: {e}")
            raise ServiceSpecUnavailable(
                f"Service {service_hash} is on the registry but could not be read: {e}"
            ) from e
        return ServiceOutline(message.network, message.api, message.container, bibliography,
                              message.initial_environment_workload,
                              message.possible_environment_workload, message.prose,
                              lambda dependency: held(of_dependency(dependency)), message)

    return _load_stored(service_hash, outline)


def read_service_outline(service_hash: str) -> Optional[ServiceOutline]:
    """The outline, or ``None`` for any reason it could not be produced.

    For the callers that only report a miss (start, revive, price): to them "we do not have
    it" and "we could not load it" are the same answer. Do not use it to decide what an
    instance is allowed to do -- use :func:`load_service_outline` and handle the two
    failures apart.
    """
    try:
        return load_service_outline(service_hash=service_hash)
    except ServiceRegistryError:
        return None


def read_metadata_from_disk(service_hash: str) -> registry_pb2.Metadata:
    """The local record of a service (registry.proto): its ids and its local tags.

    The contract names a service only by its ids (celaut.Hash). A node that has the
    service and no record knows at least the id of the configured hash type, which is
    the name of the service in the registry.
    """
    record = registry_pb2.Metadata()
    path = os.path.join(METADATA_REGISTRY, service_hash)
    if os.path.isfile(path):
        with open(path, "rb") as f:
            record.ParseFromString(f.read())
    if not any(h.type == get_configured_hash_id() for h in record.hashtag.hash):
        record.hashtag.hash.append(celaut_pb2.Hash(
            type=get_configured_hash_id(), value=bytes.fromhex(service_hash)))
    return record


def service_extended(
        metadata: registry_pb2.Metadata,
        config: typing.Optional[celaut_pb2.Configuration] = None,
        send_only_hashes: typing.Optional[bool] = False,
        client_id: typing.Optional[str] = None,
        recursion_guard_token: typing.Optional[str] = None,
        start_ref: typing.Optional[bytes] = None,
) -> Generator[object, None, None]:
    # 1
    if client_id:
        yield celaut_pb2.Client(
            client_id=client_id
        )

    # 7 -- before the hashes: the receiver may begin the start at the first one (#578).
    if start_ref:
        yield celaut_pb2.StartReference(ref=start_ref)

    # 2 -- the token unchanged, with one hop less than this node was given (#456).
    recursion_guard = recursion_guard_message(recursion_guard_token)
    if recursion_guard is not None:
        yield recursion_guard

    # 3
    if config:
        yield config

    # 4 -- the ids of the service. The local record (registry.proto) is not sent:
    # the contract has no Metadata.
    yield from metadata.hashtag.hash

    if not send_only_hashes:
        # 5
        yield Dir(
            dir=REGISTRY + get_service_hex_main_hash(metadata=metadata),
            _type=celaut.Service
        )

def get_only_the_ip_from_context(context_peer: str) -> Optional[str]:
    """The IP of the caller, or None if the peer is not 'ipv4:...' or 'ipv6:...'.

    The format is 'ipv4:49.123.106.100:4442' or 'ipv6:[::1]:4442'.
    We do not want the 'ipv4:' prefix nor the port.
    None is a contract: the onion server marks its callers with the 'onion:' prefix,
    so they are not taken for a local instance.
    """
    ipv, _, rest = context_peer.partition(':')
    if ipv not in ('ipv4', 'ipv6'):
        return None
    ip = rest.rsplit(':', 1)[0]
    return ip[1:-1] if ipv == 'ipv6' else ip


def _clean_ip_value(value: str) -> str:
    return str(value).split("%", 1)[0]


def _extract_direction_host(direction: str) -> str:
    normalized = str(direction or "").replace("http://", "").replace("https://", "").strip()
    if not normalized:
        return ""

    if normalized.startswith("[") and "]" in normalized:
        return _clean_ip_value(normalized[1:normalized.index("]")])

    # IPv6 literals may contain multiple ":" and optional zone ids. Only split host:port for clear IPv4/hostnames.
    if normalized.count(":") == 1:
        return _clean_ip_value(normalized.split(":", 1)[0])

    return _clean_ip_value(normalized)


def _is_link_local_ip(ip: str) -> bool:
    try:
        return ipaddress.ip_address(_clean_ip_value(ip)).is_link_local
    except ValueError:
        return False


_VIRTUAL_INTERFACE_PREFIXES = (
    "docker",
    "br-",
    "veth",
    "virbr",
    "zt",
    "tailscale",
    "tun",
    "tap",
    "wg",
    "vmnet",
    "vboxnet",
)


def is_virtual_interface(interface: str) -> bool:
    """True for container/VPN/VM interfaces (docker0, br-*, veth*, tailscale0, ...).

    Their addresses are real on the host but not a way anyone else reaches this
    node through, so callers enumerating interfaces to advertise or prioritise a
    LAN address should skip them -- otherwise a Docker bridge IP (e.g.
    172.17.0.1) gets treated the same as the actual LAN interface.
    """
    return (interface or "").strip().lower().startswith(_VIRTUAL_INTERFACE_PREFIXES)


def get_local_ip_from_network(network: str, *, allow_link_local: bool = True) -> str:
    addresses = ni.ifaddresses(network)

    ipv4_addresses = addresses.get(ni.AF_INET, [])
    if ipv4_addresses:
        for address in ipv4_addresses:
            candidate = _clean_ip_value(address.get("addr", ""))
            if candidate and (allow_link_local or not _is_link_local_ip(candidate)):
                return candidate

    ipv6_addresses = addresses.get(ni.AF_INET6, [])
    fallback_link_local_ipv6 = ""
    for address in ipv6_addresses:
        candidate = _clean_ip_value(address.get("addr", ""))
        if not candidate:
            continue
        if not _is_link_local_ip(candidate):
            return candidate
        if allow_link_local and not fallback_link_local_ipv6:
            fallback_link_local_ipv6 = candidate

    if fallback_link_local_ipv6:
        return fallback_link_local_ipv6

    raise KeyError(
        f"No usable IPv4/IPv6 address found for interface {network}"
        + ("" if allow_link_local else " without link-local addresses")
    )

longestSublistFinder = lambda string1, string2, split: split.join(
    [a for a in string1.split(split) for b in string2.split(split) if a == b]) + split


def __address_in_network(ip_or_uri, net) -> bool:
    #  Return if the ip network portion (addr and broadcast common) is in the ip.
    return (
                   longestSublistFinder(
                       string1=ni.ifaddresses(net)[ni.AF_INET][0]['addr'],
                       string2=ni.ifaddresses(net)[ni.AF_INET][0]['broadcast'],
                       split='.'
                   ) or
                   longestSublistFinder(
                       string1=ni.ifaddresses(net)[ni.AF_INET6][0]['addr'],
                       string2=ni.ifaddresses(net)[ni.AF_INET6][0]['broadcast'],
                       split='::'
                   )
           ) in ip_or_uri \
        if net != 'lo' else \
        ni.ifaddresses(net)[ni.AF_INET][0]['addr'] == ip_or_uri or \
        ni.ifaddresses(net)[ni.AF_INET6][0]['addr'] == ip_or_uri


def get_network_name(direction: str) -> Optional[str]:
    """
    Get the network name for a given direction. If the direction contains a port, it will be removed.

    Args:
        direction (str): The direction to get the network name for.

    Returns:
        Optional[str]: The name of one of our own interfaces whose subnet contains
        ``direction``. ``"localhost"`` specifically means ``direction`` is our own
        loopback (``0.0.0.0``/``::1``). ``None`` means ``direction`` is not on any
        network we are on -- e.g. a real peer reached over the internet -- which is
        a different situation from loopback and must not be treated as if it were
        one (there is no interface actually named "localhost" to resolve an IP from).

    Raises:
        Exception: If there's an error processing the network interfaces
    """
    direction = _extract_direction_host(direction)

    # If is localhost
    # Exactly the loopback address: `"::1" in direction` also matched `5B::1`, a real
    # address whose last group happens to be 1.
    if direction.split("%", 1)[0] in ("::1", "0:0:0:0:0:0:0:1", "0.0.0.0"):
        return "localhost"

    #  https://stackoverflow.com/questions/819355/how-can-i-check-if-an-ip-is-in-a-network-in-python
    try:
        for network in ni.interfaces():
            try:
                if __address_in_network(ip_or_uri=direction, net=network):
                    return network
            except KeyError:
                continue

        # direction does not belong to any network we are on.
        return None

    except Exception as e:
        raise Exception('Error getting the network name: ' + str(e))


def to_amount(amount_mu) -> celaut_pb2.Amount:
    # Normalize through Decimal before stringifying: a float (or a config value read
    # as one) stringifies to "1e+64", which is not a decimal integer literal and makes
    # `from_amount` raise on the other side of the wire.
    return celaut_pb2.Amount(n=str(int(Decimal(str(amount_mu)))))


def from_amount(amount: celaut_pb2.Amount) -> int:
    return int(amount.n)


def peers_id_iterator(ignore_network: str = None) -> Generator[str, None, None]:
    if ignore_network == "localhost":
        ignore_network = None
    yield from (
        peer_id for peer_id in get_peer_ids()
        if not ignore_network or all(
        not __address_in_network(
            ip_or_uri=uri,
            net=ignore_network
        ) for uri in generate_uris_by_peer_id(
            peer_id=peer_id
        )
    )
    )


def format_uri(ip: str, port: int) -> str:
    """``ip:port`` as a gRPC target, bracketing IPv6 literals.

    A bare ``2001:db8::1:8080`` is not a parseable target -- the host has to be
    ``[2001:db8::1]:8080``. Announcing IPv6 became possible once a node advertises
    every interface (issue #236), so the formatting can no longer assume IPv4.
    """
    try:
        if isinstance(ipaddress.ip_address(ip), ipaddress.IPv6Address):
            return f"[{ip}]:{port}"
    except ValueError:
        pass  # A DNS name: no brackets.
    return f"{ip}:{port}"


def generate_uris_by_peer_id(peer_id: str) -> typing.Generator[str, None, None]:
    """Every address of ``peer_id`` that this node can open a gRPC channel to.

    Non-TCP addresses are skipped, not merely left unprobed: every consumer of this
    feeds the result straight to ``grpc_transport.node_channel``, so yielding a UDP endpoint
    would hand them an address that can never answer -- and, since callers take the
    *first* result, it would shadow the peer's working TCP address indefinitely.
    An empty transport is a row from before addresses declared one; those were all TCP
    gateways.
    """
    yield from (
        format_uri(ip, port) for ip, port, transport in get_peer_directions(
        peer_id=peer_id
    ) if _is_stream_transport(ip, transport)
        and is_open(ip=ip, port=port, transport=transport)
    )


def _is_stream_transport(ip: str, transport: str) -> bool:
    """Whether a stored address is one a gRPC channel can be opened to.

    TCP, and the networks a routing backend reaches (``tor-onion-v3``). A ``.onion``
    host counts whatever transport it was stored with: it is never dialled directly.
    """
    transport = (transport or "").strip().lower()
    return (
        not transport
        or transport == "tcp"
        or transport in registry.routed_tags()
        or registry.routed_host(ip)
    )


_IS_OPEN_CACHE_TTL_SECONDS = 30
_IS_OPEN_CACHE_MAX_ENTRIES = 4096
_is_open_cache: "collections.OrderedDict[typing.Tuple[str, int], typing.Tuple[bool, float]]" = (
    collections.OrderedDict()
)
_is_open_cache_lock = threading.Lock()


def is_open(ip: str, port: int, transport: str = "tcp") -> bool:
    """Whether ``ip:port`` accepts a TCP connection, cached for a short while.

    Each check is a 1s-timeout connect, and generate_uris_by_peer_id (and the ~15
    call sites that take its first result) run it on every call -- accumulating
    several addresses per peer (issue #236) multiplies how often that timeout gets
    paid. A short TTL trades a little staleness for not re-paying it on every call
    within the same handful of seconds.

    ``transport`` is what the peer declared for this address. Only TCP can be probed
    this way: a ``connect()`` on a datagram socket sends nothing and always succeeds
    locally, so it would answer "open" for every UDP address, reachable or not. A
    non-TCP address is therefore reported as usable without probing -- claiming it is
    open on no evidence is no worse than the meaningless probe, and dropping it would
    hide an address that may be perfectly reachable.

    Bounded: the keys come from peer-announced addresses and ``IntroducePeer`` accepts
    an unbounded URI list from anyone, so an unbounded dict would be a memory sink.
    Expired entries are swept and the oldest are evicted past the cap.
    """
    # Empty transport = a legacy row from before addresses declared one; those were
    # all TCP gateways, so probing them as TCP keeps the old behaviour.
    #
    # A routed address (``.onion``) is probed through its backend, which is also what
    # keeps its name away from the local resolver. With the backend down it is closed,
    # not "open on no evidence": nothing can reach it from here.
    backend = registry.backend_for_transport(transport, ip)
    if backend is None:
        return True
    if not backend.available():
        return False

    key = (ip, port)
    now = time.monotonic()

    with _is_open_cache_lock:
        cached = _is_open_cache.get(key)
        if cached is not None and cached[1] > now:
            _is_open_cache.move_to_end(key)
            return cached[0]

    try:
        if backend is registry.CLEARNET:
            family = socket.AF_INET
            try:
                if isinstance(ipaddress.ip_address(ip), ipaddress.IPv6Address):
                    family = socket.AF_INET6
            except ValueError:
                pass  # A DNS name: let getaddrinfo pick via AF_INET.
            sock = socket.socket(family, socket.SOCK_STREAM)
            sock.settimeout(1)
            sock.connect((ip, port))
        else:
            sock = backend.open_socket(ip, port, backend.probe_timeout_s)
        sock.close()
        result = True
    except Exception:
        result = False

    with _is_open_cache_lock:
        for stale_key in [k for k, (_, expiry) in _is_open_cache.items() if expiry <= now]:
            _is_open_cache.pop(stale_key, None)
        ttl = backend.probe_ttl_open_s if result else backend.probe_ttl_closed_s
        _is_open_cache[key] = (result, now + (ttl if backend is not registry.CLEARNET else _IS_OPEN_CACHE_TTL_SECONDS))
        _is_open_cache.move_to_end(key)
        while len(_is_open_cache) > _IS_OPEN_CACHE_MAX_ENTRIES:
            _is_open_cache.popitem(last=False)
    return result
