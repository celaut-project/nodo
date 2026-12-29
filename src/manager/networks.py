from __future__ import annotations
import hashlib
import json
import socket
import weakref
from typing import Dict, Iterable, List, Optional, Sequence, Tuple
from protos import celaut_pb2 as celaut
from src.database.sql_connection import SQLConnection
from src.utils.config import ConfigManager
from src.utils.registry_errors import ServiceNotInRegistry, ServiceSpecUnavailable
from src.utils.utils import load_service_outline
from src.identity.node_identity import (
    ComponentFormalError,
    component_formal,
    parse_component_formal,
)
from src.identity.transport_stack import layer_descriptor, layer_subset
from src.utils import (descriptor_blocks, descriptor_file, descriptor_store, env_record,
                       integer_text, network_domain)
from src.utils.formal_parts import parts_of
from src.utils.network_domain import names_of
from src.manager.network_templates import Missing, find_placeholders, has_placeholders, substitute
from src.utils.logger import LOGGER
from src.routing.policy import hidden_mode
from src.utils.network_policy import enforce_hidden_resolution, enforce_network_policy
from src.manager.network_defaults import configured_endpoints, endpoint_addresses
from src.manager.pow_networks import (
    narrow_instances_for_local_grant,
    resolve_pow_network,
)
from src.virtualizers.firewall import allow_all_egress, allow_connection_to_instance

env_manager = ConfigManager()
sc = SQLConnection()

class NetworkAuthorizationError(Exception):
    """The networks an instance may use could not be derived from its ancestry.

    Raised instead of granting: the launch is aborted rather than continued with a
    set of networks nobody checked.
    """


class NetworkRequestRejected(Exception):
    """A ``Gateway.ResolveNetwork`` request asked for more than the caller declared.

    Distinct from :class:`NetworkAuthorizationError` (this node could not work out
    what the caller is allowed) and from ``NetworkPolicyRejection`` (the operator
    refuses the domain to anyone): here the node knows exactly who is asking and what
    they declared, and the request does not fit inside it. The three are separate
    because a caller can act on the difference -- fix the request, retry later, or
    stop asking this node.
    """

_CALLER_UNREADABLE = (
    "the specification of the calling instance cannot be read now, so the node "
    "cannot tell what it can reach. Ask again later."
)

# What a host name opens when its entry names no port: the pair `resolve_domain` has
# always opened, and as much as a name on its own can say (#389).
DEFAULT_HOSTNAME_PORTS = network_domain.DEFAULT_HOST_PORTS


def hostname_ports(network: celaut.Service.Network) -> List[int]:
    """The ports a host name is opened on, from the value of its domain.

    **A declaration does not choose a peer's port.** Everything else this module
    resolves is an instance running on some node, and that node assigned the port when
    it published it -- whatever the instance would have preferred. That is why an
    ``Instance.Uri`` carries a port and a ``Service.Network`` does not: local members
    are offered on the ports their launcher recorded, the operator's seeds on the ports
    the operator wrote down, and a proof-of-work peer on the P2P port somebody observed it
    on.

    A hostname is the one exception, because there is no instance and no node that
    published one -- only a name this node looks up. The port has nowhere else to come
    from, and what the entry states is the *standard* port the service answering to
    that name is expected to be on: ``port=<n>`` in the entry's ``formal``, the same
    ``key=value`` body every other parameter of an entry is written in, ``${VAR}``
    selection included (#385) since it is substituted before this runs.

    An entry that states no port opens :data:`DEFAULT_HOSTNAME_PORTS`, which is what a
    host name with no port means.

    The ``port`` is ASCII digits only (``integer_text.integer_of``, rule 5.2 of
    ``contract/descriptors/REASON.md``): ``str.isdigit`` took ``"١٢"`` as 12.

    A ``port`` this node cannot honour -- not a port number, in a ``formal`` that is not
    readable -- yields **nothing**, and the caller grants nothing for the host. Falling
    back to 80 and 443 there would open two ports nobody asked for on the strength of a
    declaration this node could not read: the hole ``docs/NETWORKS.md`` already refuses
    for a ``pow:`` peer's second uri, at once useless for the ask and open. The packer
    refuses that shape (``_validate_network_ports``), so only a pack made before it did
    reaches here.
    """
    if not network.domain.value:
        return list(DEFAULT_HOSTNAME_PORTS)

    try:
        # The reader of the value of a domain, which the ancestor rule uses too. A second
        # reader could find a port where that rule found none.
        value = network_domain.parse_value(network.domain.value).get("port")
    except ValueError as e:
        LOGGER(f"[NETWORKS] a network entry's formal is not readable ({e}).")
        return []

    if value is None:
        return list(DEFAULT_HOSTNAME_PORTS)
    port = integer_text.integer_of(value)
    if port is None or not 0 < port < 65536:
        LOGGER(
            f"[NETWORKS] a network entry declares port={value!r}, which is not a port "
            "number."
        )
        return []
    return [port]


def resolve_domain(domain: str, ports=DEFAULT_HOSTNAME_PORTS) -> List[celaut.Uri]:
    """A hostname's IPv4 addresses, one ``Uri`` per (address, port).

    What this grants is **addresses**, and only that. The guest is not given a way to
    look the name up: nodo serves no DNS and opens no port 53 (see the note in
    ``virtualizers/microvm/network.py``), so a program inside the guest that takes a
    URL -- and therefore calls ``getaddrinfo`` -- fails before it ever uses the allow
    written here. These addresses are usable by a program that reads them out of
    ``__config__`` and connects to them directly (#389).

    ``ports`` is what :func:`hostname_ports` read out of the network entry, defaulting
    to what a host name with no port opens.

    In hidden mode the name is resolved at a Tor exit, never by the host's resolver:
    the service author selects the name, so the author also sees which resolver asks
    for it (``src/routing/tor_dns.py``). While Tor is not ready the name does not
    resolve, and the network gets no peers.
    """
    if hidden_mode():
        from src.routing import tor_dns
        from src.routing.base import RoutingUnavailable

        try:
            ips = sorted(set(tor_dns.resolve_ipv4(domain)))
        except (RoutingUnavailable, ValueError, OSError) as e:
            raise ValueError(f"Cannot resolve domain through Tor: {domain} ({e})")
        return [celaut.Uri(ip=ip, port=port) for ip in ips for port in ports]
    try:
        ips = list({
            info[4][0]
            for info in socket.getaddrinfo(domain, None)
            if info[0] == socket.AF_INET
        })
        return [
            celaut.Uri(ip=ip, port=port)
            for ip in ips
            for port in ports
        ]
    except socket.gaierror:
        raise ValueError(f"Cannot resolve domain: {domain}")


def _slot_exposes(slot: celaut.Service.Api.Slot, network: celaut.Service.Network,
                  bibliography=None, network_bibliography=None) -> bool:
    """Whether one API slot offers what peers of ``network`` are expected to speak.

    The tree of the network (``Service.Network.protocol``) must be a subset of the
    tree of the slot (``Service.Api.Slot.protocol``): ``layer_subset``. The slot can
    speak more than the network asks.

    A network that states no ``protocol`` asks nothing of the slot but that it
    exist: the requirement is then only that the instance *can* be consumed, which any
    slot satisfies. Comparing against an empty stack literally would instead require
    a slot that declares nothing, which no service that means to be reached writes.
    """
    if not len(network.protocol):
        return True
    return layer_subset(network.protocol, slot.protocol, 0, network_bibliography, bibliography)


def _launch_envs(instance_id: str) -> Dict[str, bytes]:
    """The values that a local instance was launched with, from the node's records, to fill
    the ``${VAR}`` of its networks. The record has each network variable in clear
    (``env_record``).

    Empty when there is none or it cannot be read.
    """
    try:
        recorded = _recorded_envs(instance_id)
    except Exception:
        return {}
    return {name: value.encode("utf-8") for name, value in recorded.items()}


def _recorded_envs(instance_id: str) -> Dict[str, str]:
    """The record of the launch environment (``env_record``). It raises when the record
    cannot be read."""
    raw = sc.get_local_instance_envs(id=instance_id)
    stored = json.loads(raw) if raw else {}
    return {str(name): str(value) for name, value in (stored or {}).items()}


def _template_variables(network: celaut.Service.Network, bibliography) -> Dict[str, str]:
    """``{key of the value: VAR}`` for each ``${VAR}`` that ``network`` leaves open."""
    if not network_domain.template_keys(network, bibliography):
        return {}
    return find_placeholders(network.domain.value)


def network_variables(service: celaut.Service) -> set:
    """Each ``VAR`` that a network of ``service`` leaves open."""
    bibliography = descriptor_file.bibliography_of(service)
    return {
        variable
        for network in service.network
        for variable in _template_variables(network, bibliography).values()
    }


def _declared_for_member(instance_id: str, spec: celaut.Service,
                         envs: Optional[Dict[str, bytes]] = None) -> List[celaut.Service.Network]:
    """The networks ``spec`` declares, with each ``${VAR}`` of a ``formal`` filled in
    from the environment this instance was launched with (#621).

    ``same_domain`` compares the formal and the value, and a request carries the
    *completed* ask (``check_network_request`` refuses an unfilled one). The spec of an
    instance launched with ``CLUSTER=abc`` still says ``db.cluster=${CLUSTER}``, so
    without this such an instance could never be indexed as a member of the very
    network it was started for. It is the substitution ``build_network_resolution``
    makes at launch, applied where a declaration is read for membership.

    ``envs`` is the launch environment, when the caller read it. Else it is read here.

    A network with no template is returned as it is. A variable the instance was not
    launched with leaves the declaration unfilled: it matches no completed request,
    which is the answer it had before.
    """
    declared: List[celaut.Service.Network] = []
    for network in spec.network:
        if not network_domain.template_keys(network, descriptor_file.bibliography_of(spec)):
            declared.append(network)
            continue
        if envs is None:
            envs = _launch_envs(instance_id)
        filled = substitute(network.domain.value, envs)
        if isinstance(filled, Missing):
            declared.append(network)
            continue
        completed = celaut.Service.Network()
        completed.CopyFrom(network)
        completed.domain.value = filled
        del completed.policies[:]
        declared.append(completed)
    return declared


# The index of the domains that each local instance declares, for each registry:
# ``{instance_id: (service_id, frozenset of _domain_key)}``. It has hashes only. A service
# and the launch environment of an instance do not change, so an entry stays true while the
# instance lives.
_member_domains: "weakref.WeakKeyDictionary" = weakref.WeakKeyDictionary()


def _domain_key(network: celaut.Service.Network, bibliography) -> Optional[Tuple[str, bytes]]:
    """A key that two domains share when ``network_domain.same_domain`` accepts them, or None
    for a domain with no formal, which names nothing. Raises ``ValueError`` for a formal that
    breaks a rule."""
    if not len(parts_of(network.domain.descriptor)):
        return None
    return (descriptor_file.local_hash(network.domain.descriptor, bibliography),
            hashlib.sha256(network.domain.value).digest())


def _index_member(index: dict, instance_id: str, service_id: str, spec: celaut.Service,
                  declared: List[celaut.Service.Network]) -> None:
    """Write the entry of one instance, whose domains are ``declared``."""
    bibliography = descriptor_file.bibliography_of(spec)
    try:
        keys = frozenset(_domain_key(network, bibliography) for network in declared)
    except ValueError:
        return
    index[instance_id] = (service_id, keys)


def local_network_instances(
    network: celaut.Service.Network,
    requester_id: Optional[str] = None,
    extras: Optional[list] = None,
) -> List[Tuple[str, celaut.Instance]]:
    """The instances this node runs that are members of ``network`` (#387).

    The rule is the one ``docs/NETWORKS.md`` ("Network Instance Indexing") has
    stated since before it was implemented: an instance is indexed as a member of a
    network only if **both**

    1. its service declares that network in ``Service.network`` -- it *wants* peers
       there (``network_domain.same_domain``: the same formal and the same value),
       and
    2. its service exposes, in some ``Service.Api`` slot, the ``protocol`` (a tree of layers) the
       network expects of its peers -- it *can* be consumed there. An instance that
       only declares the network is a consumer of it, not a node of it, and is not
       offered to anyone.

    What is returned per member is not its stored ``Instance`` verbatim but a view of
    it narrowed to the slots that satisfied condition 2, with the ``uri_slot`` entries
    for those ports. The consumer of a resolution writes a firewall rule per URI it is
    handed (``configure_guest_firewall_policy``), so an instance that also exposes an
    unrelated admin port is not opened on that port to a guest that asked for the
    network on another. A member with no advertisable address on any qualifying slot
    (the launcher recorded none -- the caller was expected to tunnel) is skipped, since
    there is nothing to hand out.

    ``requester_id`` names the instance the resolution is for, when it is one this
    node runs, and it is never listed as its own peer. At launch the instance is not on
    the registry yet, so nothing needs excluding; over ``Gateway.ResolveNetwork`` it is,
    and would otherwise satisfy both conditions by construction.

    An instance whose spec or definition cannot be read right now is skipped with a
    log line, not raised over. This is a source of *candidates*, like the operator's
    seeds: nothing is granted by naming one, and the launch that is waiting for the
    answer is not made to fail because an unrelated instance was mid-teardown.

    ``network`` and the result are in catalog form. ``extras`` holds the descriptors that
    are not files of the contract (``descriptor_file.into_catalog_form``): the references of
    ``network`` can name them, and the ones of the members are added.

    Pairs of ``(instance_id, Instance)`` rather than bare Instances, matching the
    other member sources this module builds.
    """
    members: List[Tuple[str, celaut.Instance]] = []
    network_bibliography = descriptor_file.catalog_view(extras=tuple(extras or ()))
    index = _member_domains.setdefault(sc, {})
    try:
        wanted = _domain_key(network, None)
    except ValueError:
        wanted = None  # The index cannot answer: each service is read.
    instance_ids = sc.get_all_internal_containers_ids()
    for gone in set(index).difference(instance_ids):
        index.pop(gone, None)
    for instance_id in instance_ids:
        if requester_id and instance_id == requester_id:
            continue
        try:
            service_id = sc.get_service_id_by_container_id(id=instance_id)
            known = index.get(instance_id)
            if wanted and known and known[0] == service_id and wanted not in known[1]:
                continue  # Not a member, with no read of its service.
            spec = load_service_outline(service_hash=service_id)
        except Exception as e:
            LOGGER(
                f"[NETWORKS] skipping local instance {instance_id} as a network member: "
                f"its spec could not be read ({type(e).__name__}: {e})."
            )
            continue

        try:
            # The environment is read one time: the entry is for the domains that it gave.
            templated = any(
                network_domain.template_keys(declared, descriptor_file.bibliography_of(spec))
                for declared in spec.network
            )
            envs = _launch_envs(instance_id) if templated else {}
            member_networks = _declared_for_member(instance_id, spec, envs)
            # A template with no environment can be filled later: no entry is written, and the
            # service is read again.
            if envs or not templated:
                _index_member(index, instance_id, service_id, spec, member_networks)
            if not any(
                network_domain.same_domain(network, declared, None, descriptor_file.bibliography_of(spec))
                for declared in member_networks
            ):
                continue

            exposing = [slot for slot in spec.api.slot
                        if _slot_exposes(slot, network, descriptor_file.bibliography_of(spec),
                                         network_bibliography)]
            if not exposing:
                continue

            serialized = sc.get_internal_instance(id=instance_id)
            if not serialized:
                # Registered but its definition not yet stored: the guest is still
                # booting and its published addresses are not known.
                continue
            try:
                stored = descriptor_store.stored_instance(serialized)
            except Exception as e:
                LOGGER(
                    f"[NETWORKS] skipping local instance {instance_id} as a network member: "
                    f"its stored definition is unreadable ({e})."
                )
                continue

            ports = {slot.port for slot in exposing}
            uri_slots = [
                uri_slot for uri_slot in stored.instance.uri_slot
                if uri_slot.internal_port in ports and len(uri_slot.uri)
            ]
            if not uri_slots:
                continue

            # The slots are of the spec, and the contracts are of the stored instance.
            api = celaut.Service.Api(slot=exposing)
            descriptor_file.into_catalog_form(api, descriptor_file.bibliography_of(spec), extras)
            contracts = celaut.Service.Api(payment_contracts=stored.instance.api.payment_contracts)
            descriptor_file.into_catalog_form(contracts, stored.bibliography, extras)
            api.payment_contracts.extend(contracts.payment_contracts)
            member = celaut.Instance(api=api, uri_slot=uri_slots)
            members.append((instance_id, member))
        except ServiceSpecUnavailable as e:
            # A block of the spec that could be read at the load, and not now.
            LOGGER(
                f"[NETWORKS] skipping local instance {instance_id} as a network member: "
                f"its spec could not be read ({type(e).__name__}: {e})."
            )
    return members


def _local_peers(
    network: celaut.Service.Network,
    requester_id: Optional[str],
    extras: Optional[list] = None,
) -> List[celaut.Instance]:
    """Local members of ``network``, as bare Instances."""
    return [
        instance for _, instance in
        local_network_instances(network, requester_id=requester_id, extras=extras)
    ]


#: ``service_networks`` keys for the peer source of a non-``pow:`` domain (#619).
PEER_ASK_KEY = "service_networks.ASK_PEERS"
PEER_ALLOW_PRIVATE_KEY = "service_networks.ALLOW_PRIVATE_PEER_ADDRESSES"
DEFAULT_PEER_ASK = 4
PEER_CONNECT_TIMEOUT = 2.0


def _peer_ask_limit() -> int:
    """How many peers to ask for a generic domain. Zero or less switches it off."""
    try:
        return int(env_manager.get(PEER_ASK_KEY, DEFAULT_PEER_ASK))
    except (TypeError, ValueError):
        return DEFAULT_PEER_ASK


def _acceptable_peer_address(ip: str, allow_private: bool) -> bool:
    """Whether an address a peer offered may become a firewall rule for a guest.

    ``configure_guest_firewall_policy`` writes one allow rule per address returned, so
    this is held to the same scrutiny as a seed: only IP literals (a name would be
    resolved by whoever reads it), never loopback, link-local, multicast, unspecified
    or this node's own guest subnet, and private ranges only when the operator opted
    in (``service_networks.ALLOW_PRIVATE_PEER_ADDRESSES``, for LAN deployments).
    """
    import ipaddress

    try:
        address = ipaddress.ip_address(str(ip).strip())
    except ValueError:
        return False
    if (address.is_loopback or address.is_link_local or address.is_multicast
            or address.is_unspecified or address.is_reserved):
        return False
    try:
        subnet = ipaddress.ip_network(
            str(env_manager.get("virtualizers.ch.NETWORK_SUBNET", "192.168.200.0/24")),
            strict=False,
        )
        if address.version == subnet.version and address in subnet:
            return False
    except ValueError:
        pass
    return address.is_global or allow_private


def _reachable(ip: str, port: int) -> bool:
    try:
        with socket.create_connection((ip, port), timeout=PEER_CONNECT_TIMEOUT):
            return True
    except OSError:
        return False


def _peer_slot(network: celaut.Service.Network) -> celaut.Service.Api.Slot:
    """The slot of a peer that no service declares: a seed, a host name, or an address
    that another node gave. Its port has no meaning.

    The firewall reads the transport from the root of the slot, and it writes no rule for
    a slot with no transport (#933). A network with no ``protocol`` gets ``tcp``, the root
    that the packer puts below a ``protocol_stack``. It gets no ``udp``.
    """
    layers = network.protocol or [celaut.Layer(protocol=layer_descriptor("tcp"))]
    return celaut.Service.Api.Slot(port=1, protocol=layers)


def _peer_members(
    network: celaut.Service.Network,
    already: set,
    extras: Sequence[celaut.Descriptor] = (),
    ports: Optional[set] = None,
) -> List[celaut.Instance]:
    """Members of ``network`` that known peers offer (#619), verified by a TCP connect.
    With ``ports``, an address on another port is dropped.

    Nothing a peer says is trusted: an address is dropped unless it is an acceptable
    literal (:func:`_acceptable_peer_address`) and accepts a TCP connection, so a lying
    peer costs one failed connect and never a firewall rule. The peer has already
    matched the domain and checked the ``protocol``; what it says that each slot speaks is
    not carried over, the stack is the one this caller declared.

    A hidden node asks nobody: connecting to a candidate from the host would show its
    address to whoever the peer named. ``already`` holds ``(ip, port)`` pairs the other
    sources produced, which are not offered twice.
    """
    limit = _peer_ask_limit()
    if limit <= 0 or hidden_mode():
        return []
    try:
        from src.manager.network_discovery import ask_peers

        suggested = ask_peers(network, limit=limit, extras=extras)
    except Exception as e:
        LOGGER(f"[NETWORKS] peers could not be asked for {names_of(network)}: "
               f"{type(e).__name__}: {e}")
        return []

    allow_private = env_manager.get(PEER_ALLOW_PRIVATE_KEY, False) is True
    uris = []
    for ip, port, _protocols in suggested:
        if (ip, port) in already:
            continue
        if ports is not None and port not in ports:
            LOGGER(f"[NETWORKS] ignoring peer address {ip}:{port}: the network does not "
                   "have this port.")
            continue
        if not _acceptable_peer_address(ip, allow_private):
            LOGGER(f"[NETWORKS] ignoring unacceptable peer address {ip}:{port}.")
            continue
        if not _reachable(ip, port):
            LOGGER(f"[NETWORKS] peer address {ip}:{port} did not accept a connection.")
            continue
        uris.append(celaut.Uri(ip=ip, port=port))
    if not uris:
        return []
    return [celaut.Instance(
        api=celaut.Service.Api(slot=[_peer_slot(network)]),
        uri_slot=[celaut.Instance.Uri_Slot(internal_port=1, uri=uris)],
    )]


def _addresses_of(instances: List[celaut.Instance]) -> set:
    return {
        (uri.ip, uri.port)
        for instance in instances
        for uri_slot in instance.uri_slot
        for uri in uri_slot.uri
    }


def resolve_network(
    network: celaut.Service.Network,
    ask_peers: bool = True,
    requester_id: Optional[str] = None,
    extras: Optional[list] = None,
) -> List[celaut.Instance]:
    """Peer instances for one declared communication domain.

    The kind of the domain (``network_domain.kind_of``: its formal) selects the sources.
    The name of the domain is only the text that a source of that kind looks up: the shape
    of the name selects nothing.

    ``ask_peers=False`` forbids the resolution from asking other celaut nodes, and is
    passed by ``Gateway.ResolveNetwork`` when answering one. It is what keeps a question
    from being relayed: see :func:`pow_networks.candidate_urls`.

    ``requester_id`` is the local instance the answer is for, if it is one, so that it
    is not offered itself as a peer (:func:`local_network_instances`).

    ``network`` and the instances are in catalog form. ``extras`` is the list that
    ``network_domain.local_form`` filled. Give it to ``message_bibliography`` with the
    message that holds the instances.

    Sources, for a domain that is not of the kind proof-of-work: **the instances this node
    runs** that are members of the network (#387), and **the operator's seeds** for the kind
    and the name (``service_networks.default_instances``), and, for a domain of the kind
    host-name with no seeds, a DNS lookup of the host. The local members are always included
    alongside whichever of the other two answered: a guest that declares ``postgres`` should
    reach both the ``postgres`` this node runs and the one the operator wrote down,
    and neither source knows about the other.

    With ``ask_peers=True`` the answers of known peers are pooled after those two
    (#619): :func:`_peer_members`, bounded by ``service_networks.ASK_PEERS`` (0 turns it
    off) and verified before anything is offered. ``Gateway.ResolveNetwork`` passes
    ``ask_peers=False`` when another node is asking, so the question is never relayed;
    a local guest's own question (a deferred ``${VAR}``) is asked of the peers.

    Local members are **not** offered for a proof-of-work network. Membership there is
    decided by verifying each candidate's chain state, not by what its spec declares,
    and ``resolve_pow_network`` owns that verification; a local instance that wants
    to be found for one enters through the same candidate list as everyone else.
    """
    kind = network_domain.kind_of(network)
    name = network_domain.name_of(network)

    if kind == network_domain.PROOF_OF_WORK:
        # Which peers qualify is decided by verifying the chain state of each candidate
        # (issue #78, docs/proposals/78-network-guarantees-and-pow.md). The seeds of the
        # operator are candidates there, and the peers are asked there too.
        return resolve_pow_network(network, ask_peers=ask_peers, extras=extras or ())

    local = _local_peers(network, requester_id, extras)

    def instance_of(uris: List[celaut.Uri]) -> celaut.Instance:
        """One peer at ``uris``. Its port of the slot has no meaning here."""
        return celaut.Instance(
            api=celaut.Service.Api(slot=[_peer_slot(network)]),
            uri_slot=[celaut.Instance.Uri_Slot(internal_port=1, uri=uris)],
        )

    found = list(local)
    seeds = endpoint_addresses(configured_endpoints(kind, name, config=env_manager)) if name else []
    if seeds:
        found += [instance_of([celaut.Uri(ip=ip, port=port)]) for ip, port in seeds]
    elif kind == network_domain.HOST_NAME and name:
        uris = _host_uris(network, name)
        if uris:
            found.append(instance_of(uris))

    # The domain all-addresses has no members: the firewall opens all egress for it.
    if not ask_peers or kind == network_domain.ALL_ADDRESSES:
        return found
    # A host name has the ports of its declaration. A peer cannot give it another one.
    ports = set(hostname_ports(network)) if kind == network_domain.HOST_NAME else None
    return found + _peer_members(network, _addresses_of(found), extras or (), ports)


def _host_uris(network: celaut.Service.Network, host: str) -> List[celaut.Uri]:
    """The addresses of ``host``, the host of a network of the kind host-name. Empty if the
    node grants nothing for it: the guest then starts with default-deny toward the host, and
    the reason is on the log. It is never a reason to refuse the launch (#391)."""
    if not host.islower() or "." not in host:
        LOGGER(
            f"[NETWORKS] the host {host!r} is not valid: the kind host-name asks for a "
            "domain name in lowercase letters with at least one '.'. No peers granted for it."
        )
        return []

    ports = hostname_ports(network)
    if not ports:
        # `hostname_ports` logged the port. 80 and 443 in its place would open what nobody
        # declared.
        LOGGER(
            f"[NETWORKS] the network of the host {host!r} declares a port that this node "
            "cannot read; no peers granted for it. "
            "The guest boots without an allow toward it."
        )
        return []

    try:
        return resolve_domain(host, ports=ports)
    except ValueError as e:
        # A typo, a host that is down now, or a glob of an older pack. "Cannot resolve" does
        # not tell the author that a glob is the cause, so the log names it.
        shape = (
            "is a wildcard hostname, which the resolver does not support"
            if host.startswith("*") else "did not resolve"
        )
        LOGGER(
            f"[NETWORKS] host {host!r} {shape} ({e}); no peers granted for it. "
            "The guest boots without an allow toward it."
        )
        return []


def _formal_pairs(formal: bytes, whose: str) -> Dict[str, str]:
    """``formal`` as pairs for the subset check, or a rejection saying whose is bad.

    Unlike the template layer's tolerant reader, this one raises: the whole check is
    a comparison of two documents, and a document that cannot be read is not one that
    agreed with the other. ``whose`` names which side failed, because the caller can
    fix its own request and can do nothing about the declaration on this node.
    """
    try:
        return parse_component_formal(formal)
    except ComponentFormalError as e:
        raise NetworkRequestRejected(f"{whose} formal is not a key=value body: {e}") from None


# The most characters of the name of a network that a refusal message shows. A name is
# the text of the service that declares it, so it has no limit of its own.
_NAME_IN_MESSAGE = 128


def _names_in_message(network: celaut.Service.Network, bibliography=None) -> List[str]:
    """``names_of``, with each long name cut."""
    return [name if len(name) <= _NAME_IN_MESSAGE else name[:_NAME_IN_MESSAGE] + "..."
            for name in names_of(network, bibliography)]


def request_fits_declaration(
    declared: celaut.Service.Network,
    requested: celaut.Service.Network,
    declared_bibliography=None,
) -> Optional[str]:
    """``None`` if ``requested`` fits inside ``declared``, else why it does not (#385).

    The rule a ``Gateway.ResolveNetwork`` request is held to, stated once so it can be
    read and tested as a rule rather than inferred from a handler. A request fits when:

    * **the kind is the same**: the formals of the two domains are equal by structure. The
      kind selects how the node resolves the network, so a request of another kind asks
      about another domain. The tags are not compared.
    * **every key the declaration fixed is present in the request with exactly that
      value.** These are the identity keys plus whatever selection the author already
      made. A request that drops one broadens the ask -- ``pow.block_id`` removed
      turns "contains block B" into "any peer" -- and a request that alters one asks
      for a domain the service never declared. Both are refused, and dropping is
      refused as firmly as altering precisely because it is the one that *looks*
      harmless.
    * **keys the declaration left templated may be filled with anything**, including
      another template (a caller narrowing in two steps). This function reads no launch:
      a value of a launch is fixed by :func:`_granted_to_caller`, and
    * **the request may add keys the declaration never mentioned.** Adding is always a
      narrowing: every reader of a ``formal`` either enforces a key or carries it, so
      a key the author did not write can only cost the caller peers, never gain it
      any. This is what makes "the instantiator picks" expressible at all. One key is
      not such a narrowing: ``port`` of a host name. A declaration with no ``port`` has
      the ports 80 and 443, so the request can add only one of these.

    The asymmetry is the point. Templates and additions narrow; removals and edits
    broaden; only the narrowing direction is granted.

    ``protocol`` is not compared: the node does not use the ``protocol`` of the request of a
    local instance (:func:`_with_declared_protocols`).
    """
    if network_domain.is_all_addresses(declared, declared_bibliography):
        return None
    if not network_domain.same_formal(declared.domain.descriptor, declared_bibliography,
                                      requested.domain.descriptor, None):
        return (
            f"the kind of the domain {_names_in_message(requested)} is not the declared "
            f"kind of {_names_in_message(declared, declared_bibliography)}. "
            "A ResolveNetwork request completes a domain the caller declared; it does "
            "not name a different one."
        )

    declared_pairs = _formal_pairs(declared.domain.value, "the declared network's")
    requested_pairs = _formal_pairs(requested.domain.value, "the requested network's")
    open_keys = set(network_domain.template_keys(declared, declared_bibliography)) & set(
        find_placeholders(declared.domain.value))

    for key, value in declared_pairs.items():
        if key in open_keys:
            continue
        if key not in requested_pairs:
            return (
                f"the request drops {key!r}, which the service declared as {value!r}. "
                "Dropping a fixed key broadens the ask; only keys the declaration "
                "left as ${VAR} may be filled, and new keys may be added."
            )
        if requested_pairs[key] != value:
            return (
                f"the request changes {key!r} from {value!r} to "
                f"{requested_pairs[key]!r}. That key is fixed by the service's own "
                "declaration; a caller may fill a ${VAR} or add a key, not rewrite "
                "what the author decided."
            )

    port = requested_pairs.get("port")
    if ("port" not in declared_pairs and port is not None
            and network_domain.kind_of(declared, declared_bibliography) == network_domain.HOST_NAME
            and not network_domain.is_default_host_port(port)):
        return (
            f"the request adds port={port!r} to a host name that the service declared "
            "with no port. Such a declaration has the ports 80 and 443 only."
        )

    return None


def check_network_request(
    declared_networks: List[celaut.Service.Network],
    requested: celaut.Service.Network,
) -> List[celaut.Service.Network]:
    """The declarations that ``requested`` fits. Raise :class:`NetworkRequestRejected` if
    it fits none.

    Some, not all: a service declares several networks and is asking about one of
    them, so the request is accepted if it fits **any** of them. The rejection then
    reports every declaration it was measured against and why each one refused it,
    because a verdict against one of a set says nothing useful on its own -- the same
    reasoning the network policy's rejection report is built on.

    A caller that declared no network at all is refused outright rather than granted
    the generous reading: an empty declaration is "I asked for no domain", and
    resolving one for it would make the whole check optional for anybody willing to
    declare nothing.
    """
    if not declared_networks:
        raise NetworkRequestRejected(
            "the calling instance's service declares no network, so there is nothing "
            f"for a request about {_names_in_message(requested)} to fit inside."
        )

    bibliography = getattr(declared_networks, "bibliography", None)
    fitting = []
    reasons = []
    for index, declared in enumerate(declared_networks, start=1):
        try:
            reason = request_fits_declaration(declared, requested, bibliography)
        except NetworkRequestRejected as e:
            # A formal that cannot be read grants nothing. Another declaration can fit.
            reason = str(e)
        if reason is None:
            fitting.append(declared)
        else:
            reasons.append(f"  #{index} {_names_in_message(declared, bibliography)}: {reason}")

    if fitting:
        return fitting

    raise NetworkRequestRejected(
        f"the request for {_names_in_message(requested)} does not fit any network the "
        "calling instance's service declares:\n" + "\n".join(reasons)
    )


def _with_declared_protocols(
    requested: celaut.Service.Network,
    fitting: List[celaut.Service.Network],
    bibliography,
    extras: list,
) -> List[celaut.Service.Network]:
    """``requested`` with the ``protocol`` of each declaration in ``fitting``, one copy for
    each different ``protocol``.

    The ``protocol`` selects the slots and the firewall rules. The request of a local
    instance must not select them: its service declaration limits them. The domain of the
    request stays. This function does not check it: :func:`request_fits_declaration` does.
    A key that a request adds is not always narrower: ``port`` of a host name is limited
    there.

    ``fitting`` has the references of ``bibliography`` (the one of the service). The result
    is in catalog form, with ``extras`` (``network_domain.local_form``).
    """
    asked: List[celaut.Service.Network] = []
    for declared in fitting:
        network = celaut.Service.Network()
        network.CopyFrom(requested)
        del network.protocol[:]
        network.protocol.extend(
            network_domain.local_form(declared, bibliography, extras).protocol)
        if network not in asked:
            asked.append(network)
    return asked


class DeclaredNetworks(list):
    """The networks that a spec declares, with the bibliography of that spec."""

    bibliography: list = []


# The start of the id of a development sandbox (``nodo ggconf``): a local instance with no
# specification, at the address of this host.
_SANDBOX_PREFIX = "rundev::"


def declared_networks_of_caller(caller_ip: str) -> Optional[List[celaut.Service.Network]]:
    """The networks declared by the local instance at ``caller_ip``, or ``None``.

    ``None`` means **"this node cannot tell who is asking"**, and it is not the same
    answer as an empty list. A ``ResolveNetwork`` caller is very often not a local
    instance at all -- it is another celaut node, asking as a peer, over the same RPC
    (``pow_networks._peer_suggested_endpoints`` makes exactly that call) -- and such a
    caller has no spec on this node to be measured against. The subset check does not
    apply to it, and inventing an empty declaration for it would turn the check into a
    blanket refusal of peer-to-peer resolution.

    The identification is the one ``ModifyServiceSystemResources`` already uses: the
    gRPC peer's address against ``local_instances.ip``. It is reused rather than
    re-derived so there is one answer on this node to "which instance is this", and a
    guest that cannot be identified for one RPC is not identified for the other.

    A development sandbox returns ``None``: it has no spec. A spec that is on the
    registry but unreadable right now returns ``None`` too. ``resolve_network_for_peer``
    answers a sandbox with no firewall rule, and refuses any other local instance with
    no spec: what it can reach cannot be told.
    """
    if not caller_ip:
        return None
    container_id = sc.get_local_instance_id_by_uri(uri=caller_ip)
    if not container_id or container_id.startswith(_SANDBOX_PREFIX):
        return None
    try:
        # `get_service_id_by_container_id` raises a bare Exception for "no row",
        # which is why this catches broadly rather than naming the registry errors:
        # every way of not arriving at a spec has the same consequence here:
        # ``resolve_network_for_peer`` refuses the request.
        service_id = sc.get_service_id_by_container_id(id=container_id)
        spec = load_service_outline(service_hash=service_id)
    except Exception as e:
        LOGGER(
            f"[NETWORKS] ResolveNetwork: {caller_ip} is local instance {container_id} "
            f"but its spec could not be read ({type(e).__name__}: {e}); the request is "
            "refused."
        )
        return None
    declared = DeclaredNetworks(spec.network)
    declared.bibliography = descriptor_file.bibliography_of(spec)
    return declared


def grant_resolved_network(
    vmachine_id: str,
    resolution: celaut.ConfigurationFile.NetworkResolution,
) -> None:
    """Open firewall rules for a network a local instance just completed (#404).

    ``configure_guest_firewall_policy`` writes a VM's firewall once, at launch, from
    whatever ``build_network_resolution`` could resolve *then*. A network deferred
    past launch -- an unfilled ``${VAR}`` (#385) -- is answered later over
    ``Gateway.ResolveNetwork``, but until now that answer was informational only:
    the guest learned the right addresses and stayed default-deny toward every one
    of them, because nothing ever wrote a rule for a resolution that arrived after
    boot. This is the missing half, called from :func:`resolve_network_for_peer`
    once a request is confirmed to fit the calling instance's own declaration --
    the same ``allow_connection_to_instance``/``allow_all_egress`` primitives launch
    itself uses, invoked here instead, additive rather than replacing anything.
    ``block_all`` is deliberately not called again: that is launch's job, run once
    per VM, and this only adds to the deny-by-default policy already standing for
    ``vmachine_id``.

    Best-effort, like the launch-time policy it mirrors: a rule that fails to apply
    is logged, not raised, because this runs after the RPC has already committed to
    answering the guest, and there is no retry the guest could usefully perform.
    """
    bibliography = descriptor_file.bibliography_of(resolution)
    names = names_of(resolution.network, bibliography)
    tag = names[0] if names else "<unnamed>"

    if network_domain.is_all_addresses(resolution.network, bibliography):
        if not allow_all_egress(vmachine_id=vmachine_id):
            LOGGER(
                f"[NETWORKS] ResolveNetwork grant for {vmachine_id}: failed to allow "
                f"all egress for network tag {tag!r}."
            )
        return

    applied = 0
    for instance in resolution.peer_instances:
        if allow_connection_to_instance(vmachine_id=vmachine_id, instance=instance,
                                        bibliography=bibliography):
            applied += 1

    if applied:
        LOGGER(
            f"[NETWORKS] ResolveNetwork grant for {vmachine_id}: opened firewall for "
            f"network tag {tag!r}, {applied} of {len(resolution.peer_instances)} peer "
            "instance(s)."
        )
    elif resolution.peer_instances:
        LOGGER(
            f"[NETWORKS] ResolveNetwork grant for {vmachine_id}: no firewall rule "
            f"could be applied for network tag {tag!r}."
        )


def _granted_to_caller(
    fitting: List[celaut.Service.Network],
    bibliography,
    instance_id: str,
    requested: celaut.Service.Network,
) -> List[celaut.Service.Network]:
    """The declarations in ``fitting`` that grant ``requested`` to ``instance_id``. Raise
    :class:`NetworkRequestRejected` if there is none.

    Two limits. A ``${VAR}`` that the launch of the instance filled keeps that value
    (:func:`_other_value`). And each ancestor has to grant the declaration: the function
    of the launch (:func:`filter_networks_with_ancestors`), with the request as the
    concrete form of each declaration. So the launch drops nothing that a request then
    gets back.
    """
    values = network_domain.values(requested)
    try:
        own, refused = [], None
        for declared in fitting:
            # Another declaration can fit the same request, with no ${VAR} or another one.
            reason = _other_value(_template_variables(declared, bibliography), instance_id,
                                  values)
            if reason is None:
                own.append(declared)
            else:
                refused = reason
        if not own:
            raise NetworkRequestRejected(
                f"the request for {names_of(requested)} is refused: {refused}")
        granted = filter_networks_with_ancestors(
            networks=own, father_id=sc.get_internal_father_id(id=instance_id),
            bibliography=bibliography, concrete_of=lambda _declared: (requested, None),
            drop_other_values=True)
    except NetworkAuthorizationError as e:
        raise NetworkRequestRejected(str(e)) from e
    if not granted:
        raise NetworkRequestRejected(
            f"the request for {names_of(requested)} is not granted by the ancestors of "
            "this instance. An instance can reach only what each of them declares, or a "
            "part of it."
        )
    return granted


def resolve_network_for_peer(
    network: celaut.Service.Network,
    subject: str = "",
    caller_ip: str = "",
    bibliography: Optional[Sequence[celaut.Descriptor]] = None,
) -> celaut.ConfigurationFile.NetworkResolution:
    """Answer another node's ``Gateway.ResolveNetwork`` question about ``network``.

    The decisions behind that RPC, kept out of its gRPC plumbing so they can be read
    and tested as decisions. Two of them:

    * **The operator's policy applies.** ``service_networks`` says which domains this
      node will reach on anyone's behalf. Resolving one it refuses to reach -- handing
      over the addresses it would not use itself -- is reaching it by proxy, the same
      argument that puts the check before the balancer in ``launch_service`` rather
      than after it. The rejection propagates as a rejection, so the caller can tell
      "not from this node" from "nobody is there".
    * **The question is never relayed** (``ask_peers=False`` for a remote node; a local
      guest's own question is asked of the peers, see below). Answering it by asking
      our own peers, who ask theirs, is a walk over a graph nobody has a view of -- and
      two nodes that know each other are already a cycle. Each node answers from what
      it knows, and a caller wanting more breadth asks more nodes itself, which keeps
      the cost with whoever chose to spend it.

    A third, added by #385: **when the caller is a local instance, the request has to
    fit what its own service declared** (:func:`check_network_request`). Before this,
    the RPC resolved any ``Service.Network`` handed to it, so a guest allowed to reach
    ``pow:ergo`` with block B pinned could ask for ``pow:ergo`` with no block at all
    and be answered with peers on any Ergo-shaped chain -- the deferred-resolution
    path would otherwise have been a way around the declaration it exists to complete.
    The check applies only when ``caller_ip`` identifies a local instance; a remote
    node asking as a peer has no spec here and keeps the behaviour it had.

    Note what the check does **not** do: it does not grant. It only refuses requests
    that do not fit; the operator policy above still decides whether this node reaches
    the domain at all, and it runs first, so a caller learns "not from this node"
    before it learns anything about its own declaration.

    For a local instance, the ``protocol`` of the request has no effect. The slots and the
    firewall rules come from the ``protocol`` of each declaration that the request fits
    (:func:`_with_declared_protocols`).

    ``bibliography`` is the one of the request that holds ``network`` (None: catalog form).
    """
    # The refusal gives the unknown formals as the request gave them, so the policy reads
    # the network before the change to catalog form.
    enforce_network_policy(networks=[network], subject=subject, bibliography=bibliography)
    extras: list = []
    network = network_domain.local_form(network, bibliography, extras)
    enforce_hidden_resolution(network, subject=subject)

    # An unfilled `${VAR}` is not a question this node can answer: there is no peer
    # holding a block named after a variable. Refused here, and before the caller is
    # identified, because it is a property of the request itself and the answer is
    # the same for a local guest and a remote node. Deliberately *not* substituted
    # from anything on this node either: the whole point of a template is that the
    # value comes from whoever instantiated the service, and this node filling one in
    # from its own environment would be picking the chain on their behalf.
    open_keys = find_placeholders(network.domain.value)
    if open_keys:
        raise NetworkRequestRejected(
            f"the requested formal still carries unfilled templates: "
            f"{', '.join(sorted(open_keys))}. A ResolveNetwork request has to be the "
            "completed ask -- this node does not fill a ${VAR} in on a caller's "
            "behalf, because which instance of the protocol is meant is the caller's "
            "decision to make."
        )

    declared = declared_networks_of_caller(caller_ip)
    unread = sc.get_local_instance_id_by_uri(uri=caller_ip) if declared is None and caller_ip else None
    # A sandbox is answered as a caller with no declaration: addresses only, and no rule.
    # A caller from the address of this host is taken as a sandbox too, and gets no more.
    if unread and not unread.startswith(_SANDBOX_PREFIX):
        raise NetworkRequestRejected(_CALLER_UNREADABLE)
    # What this node resolves. A remote node gets the answer to its own request.
    asked = [network]
    if declared is not None:
        try:
            bibliography_of_declared = getattr(declared, "bibliography", None)
            fitting = check_network_request(declared_networks=declared, requested=network)
            fitting = _granted_to_caller(
                fitting, bibliography_of_declared,
                sc.get_local_instance_id_by_uri(uri=caller_ip), network)
            asked = _with_declared_protocols(
                network, fitting, bibliography_of_declared, extras)
        except ServiceSpecUnavailable as e:
            LOGGER(f"[NETWORKS] ResolveNetwork: the spec of {caller_ip} could not be read ({e}).")
            raise NetworkRequestRejected(_CALLER_UNREADABLE) from e

    # A local caller is on the registry by now and, declaring the network and quite
    # possibly exposing its protocols, would qualify as its own peer (#387).
    requester_id = sc.get_local_instance_id_by_uri(uri=caller_ip) if caller_ip else None

    # A local guest completing its own deferred network (#619) is asked on behalf of
    # this node, so this node asks its peers -- the same as at launch. Only another
    # node asking as a peer (``declared is None`` or no local requester) is answered
    # from local knowledge alone, which is what keeps a question from being relayed.
    local_guest = declared is not None and requester_id is not None

    peer_instances: List[celaut.Instance] = []
    for query in asked:
        found = resolve_network(
            query,
            ask_peers=local_guest,
            requester_id=requester_id,
            extras=extras,
        )

        # A resolution answered to -- and about to be granted for -- a local guest is
        # narrowed to the slots its own declared network actually asked for (harmless,
        # a no-op scan, for any domain whose slots never speak ergo-rest): a
        # pow:ergo peer's Instance carries both its P2P and its REST slot (see
        # resolve_pow_network) because a remote node asking as a peer opens nothing on
        # the strength of either, but a guest that only declared pow:ergo asked for a
        # chain peer, not a REST hole granted next to it (#78, #404).
        if declared is not None and requester_id is not None:
            found = narrow_instances_for_local_grant(found, query)
        peer_instances += [instance for instance in found if instance not in peer_instances]

    resolution = celaut.ConfigurationFile.NetworkResolution(
        network=network,
        peer_instances=peer_instances,
    )
    # The answer gets a bibliography, which rewrites its references: the grant reads a copy
    # in catalog form.
    granted = celaut.ConfigurationFile.NetworkResolution()
    granted.CopyFrom(resolution)
    granted = descriptor_file.in_catalog_form(granted, extras)

    # #404: a request that reached here having been checked against a declaration
    # (``declared is not None``) is not just answered, it is granted -- the same
    # firewall rules launch would have written for this network had it resolved by
    # then. A caller this node could not identify as a local instance (``declared is
    # None``, e.g. another node asking as a peer) has no VM here to open anything
    # on, so it keeps the informational-only answer it always had.
    if declared is not None and requester_id is not None:
        grant_resolved_network(vmachine_id=requester_id, resolution=granted)

    return descriptor_blocks.add_bibliography(resolution, extras)


def match_networks(parent: celaut.Service.Network, child: celaut.Service.Network,
                   parent_bibliography=None, child_bibliography=None,
                   port: Optional[str] = None) -> bool:
    """Whether the network ``parent`` of an ancestor grants the network ``child``.

    The rule is in the formal of each kind of network (key ``grant``,
    ``contract/descriptors/networks/``): the two domains have equal formals (by structure), and the
    value of the child has each line of the value of the parent. A parent with fewer
    lines grants more networks, and a child cannot ask for more than its parent
    (``network_domain.grants``, which also has the rule of the ports of a host name, and
    of ``port``).

    ``protocol`` and the values of each ``${VAR}`` are not compared here: they do not
    say which domain this is. :func:`filter_networks_with_ancestors` compares them.
    """
    return network_domain.grants(parent, child, parent_bibliography, child_bibliography, port)

def _other_value(variables: Dict[str, str], instance_id: str,
                 values: Dict[str, str],
                 open_keys: Iterable[str] = ()) -> Optional[str]:
    """Why a network breaks a value of the launch of ``instance_id``, or None.

    ``variables`` is ``{key: VAR}`` of the declaration of ``instance_id`` that grants the
    network, ``values`` is the domain of the network, and ``open_keys`` are the keys that
    the network leaves open. A ``VAR`` that the launch filled
    needs that value at its key: only the value counts, not the name of a variable there.
    An open key never has it, also if the value of the launch is the same text.
    One that the launch did not fill limits nothing. It raises
    :class:`NetworkAuthorizationError` if the record of the launch cannot be read.
    """
    if not variables:
        return None
    try:
        envs = _recorded_envs(instance_id)
    except Exception as e:
        raise NetworkAuthorizationError(
            f"Cannot authorize networks: the environment of the instance {instance_id} "
            f"cannot be read ({e})."
        ) from e
    for key, variable in variables.items():
        if variable not in envs:
            continue
        if key in open_keys or values.get(key) != envs[variable]:
            return (f"${{{variable}}} has another value than the one of the instance "
                    f"{instance_id}, at the key {key!r}.")
    return None


def _with_open_keys(declared: celaut.Service.Network, variables: Dict[str, str],
                    values: Dict[str, str]) -> celaut.Service.Network:
    """``declared`` with each key of a ``${VAR}`` as ``values`` has it, to compare the rest
    of the domain. A key that ``values`` does not have stays, and grants nothing."""
    if not variables:
        return declared
    pairs = network_domain.values(declared)
    pairs.update({key: values[key] for key in variables if key in values})
    network = celaut.Service.Network()
    network.CopyFrom(declared)
    network.domain.value = component_formal(pairs)
    return network


def filter_networks_with_ancestors(networks: List[celaut.Service.Network], father_id: str,
                                   bibliography=None, concrete_of=None,
                                   drop_other_values: bool = False) -> List[celaut.Service.Network]:
    """Keep only the networks that every ancestor of ``father_id`` also declares.

    ``bibliography`` is the one of the artifact that holds ``networks`` (None: catalog form).

    ``concrete_of(network)`` gives ``(network, bibliography)`` with the value that the
    instance gets, when it is not the declared one (a filled ``${VAR}``, a request of
    ``ResolveNetwork``), or None. An ancestor grants a network if it grants the declared
    form (with the port of the concrete one) or the concrete form: in both cases the
    instance gets a part of what the ancestor declares.

    The same declaration of the ancestor has to grant the ``protocol``: each layer that
    it asks for is in the ``protocol`` of the network (``layer_subset``). The network can
    ask for more. All the addresses of an ancestor grant each ``protocol``.

    At a key with a ``${VAR}``, a declaration of an ancestor grants the value that its
    launch filled (:func:`_other_value`), as a literal or as a variable of any name. With
    no value there, it grants each value and each variable. A network that only
    declarations with another value grant raises :class:`NetworkAuthorizationError`. With
    ``drop_other_values``, it is only removed.

    The launch, ``ResolveNetwork`` and the network shares use this function, so that they
    cannot give different answers.

    ``father_id`` is the account that started the instance. A client (or no father) has
    no specification, so it limits nothing. It raises :class:`NetworkAuthorizationError`
    for an ancestor that is gone or whose specification cannot be read: nothing is
    granted. A hibernated ancestor limits as a running one: its specification is the same.

    This is the authorization control for ``Service.Network``: a network is usable
    only if every ancestor declares one that grants it (:func:`match_networks`).
    The AND over the chain is "only the direct father authorizes" applied by
    induction -- a father can only grant the domain its own father granted it,
    recursively -- so the walk re-derives the effective grant from each ancestor's
    spec. (It re-derives it because what is read is the ancestor's *spec*, i.e. what
    it asked for, not a persisted record of what it was actually granted.)

    An ancestor's spec that cannot be read raises and aborts the launch, because a
    spec the node failed to load is not a spec that declared no restrictions. Both
    ways of failing to read one end that way, each on its own grounds: an
    unloadable spec may well load on a retry, and a spec missing for a service
    this node launched is an inconsistent registry, since the launch path stores
    every spec it runs before running it. Telling the two apart is why the spec
    comes from ``load_service_outline`` and not from ``read_service_outline``,
    whose ``None`` covers both. Answering that ``None`` by handing the caller its
    own list back skipped this generation's check *and* every ancestor above it --
    the return preceded the recursion -- and its transient half, a timeout waiting
    to unlock memory, made the control degrade to allow-all exactly when the node
    was loaded enough to be pushed there (#269).
    """
    # Nothing left to authorize. No ancestor can subtract from an empty grant, so
    # the walk stops instead of reading specs whose answer cannot matter -- which
    # also keeps a launch that asks for no network at all from depending on the
    # registry being readable.
    if not networks:
        return []
    if not father_id:
        return list(networks)
    if not sc.internal_instance_exists(id=father_id):
        if sc.client_exists(client_id=father_id):
            return list(networks)
        # A stopped instance leaves its children. Its grant does not pass to them.
        raise NetworkAuthorizationError(
            f"Cannot authorize networks: the ancestor {father_id} is gone."
        )
    filtered = []
    service_id = sc.get_service_id_by_container_id(id=father_id)

    try:
        spec = load_service_outline(service_hash=service_id)
        spec_bibliography = descriptor_file.bibliography_of(spec)
        declared = [(spec_net, _template_variables(spec_net, spec_bibliography))
                    for spec_net in spec.network]
        for network in networks:
            refused = None
            concrete = concrete_of(network) if concrete_of else None
            port = network_domain.port_of_value(concrete[0].domain.value) if concrete else None
            candidates = [(network, bibliography)] + ([concrete] if concrete else [])
            for spec_net, variables in declared:
                # `network.protocol`, never the one of `concrete`: a request cannot
                # choose its protocol.
                if not (network_domain.is_all_addresses(spec_net, spec_bibliography)
                        or layer_subset(spec_net.protocol, network.protocol,
                                        a_bibliography=spec_bibliography,
                                        b_bibliography=bibliography)):
                    continue
                for candidate, candidate_bibliography in candidates:
                    values = network_domain.values(candidate)
                    if not match_networks(_with_open_keys(spec_net, variables, values),
                                          candidate, spec_bibliography,
                                          candidate_bibliography, port):
                        continue
                    # `bibliography` when `candidate` is a request, which has none.
                    reason = _other_value(
                        variables, father_id, values,
                        _template_variables(candidate, candidate_bibliography or bibliography))
                    if reason is None:
                        break
                    refused = reason
                else:
                    continue  # Another declaration can grant it.
                filtered.append(network)
                break
            else:
                if refused and not drop_other_values:
                    raise NetworkAuthorizationError(refused)
    except ServiceSpecUnavailable as e:
        raise NetworkAuthorizationError(
            f"Cannot authorize networks for {father_id}: the spec of its service "
            f"{service_id} is on the registry but was not loadable ({e}). Nothing is "
            "granted; the launch has to be retried when the node is less loaded."
        ) from e
    except ServiceNotInRegistry as e:
        raise NetworkAuthorizationError(
            f"Cannot authorize networks for {father_id}: its service {service_id} is not "
            f"on the local registry ({e}), so what that generation was allowed to reach "
            "cannot be re-derived. Every spec this node launches is stored first, so a "
            "missing one is an inconsistent registry, not a normal state."
        ) from e

    return filter_networks_with_ancestors(
        networks=filtered, father_id=sc.get_internal_father_id(id=father_id),
        bibliography=bibliography, concrete_of=concrete_of,
        drop_other_values=drop_other_values)


def refuse_wider_child(
    service: celaut.Service,
    instance_id: Optional[str],
    client_id: Optional[str] = None,
    env: Optional[Dict[str, bytes]] = None,
) -> None:
    """Raise :class:`NetworkAuthorizationError` if the local instance ``instance_id``
    starts a child whose ``service`` declares a network that the instance does not have.

    This node is the node of the father, so it holds the rule before the start goes to a
    peer, which does not know the father. ``instance_id`` is the local instance at the
    address of the call, never an id that the request gives: a ``client_id`` does not
    remove the check. A caller that is not a local instance (None) is not checked. A network
    is not removed from the child: the start is refused.

    A ``nodo ggconf`` sandbox has the address of this host and no specification. With a
    ``client_id``, the request is that of a client of this host (``nodo execute``).

    Each ancestor has to grant each network with the ``${VAR}`` that the start gives
    filled (:func:`filled_form`): a filled value is the same network as that literal. A
    key or ``port`` that stays open is not covered by a fixed one. The child can be
    recorded under a client, or run on a peer, and then only its own declaration and the
    record of its start limit its later requests.

    ``env`` is the environment of the start of the child. When an ancestor was launched
    with a value for a ``${VAR}`` of its declaration, the child has that value there: as
    a literal, or with a variable of any name that its start gives that value. No other
    value and no open key. A peer then has the value in the declaration or in the record
    of the child, and needs no knowledge of the father.
    """
    if not instance_id or (client_id and instance_id.startswith(_SANDBOX_PREFIX)):
        return

    bibliography = descriptor_file.bibliography_of(service)
    filled = filled_form(env or {}, bibliography)
    for network in service.network:
        name = names_of(network, bibliography) or network.domain.value.decode("utf-8", "replace")
        try:
            if filter_networks_with_ancestors(
                    networks=[network], father_id=instance_id, bibliography=bibliography,
                    # With nothing to fill, the declared form: `grants` then reads an
                    # unfilled `port=${VAR}` as a port, and does not let it pass.
                    concrete_of=lambda declared: filled(declared) or (declared, bibliography)):
                continue
        except NetworkAuthorizationError as e:
            raise NetworkAuthorizationError(f"the network {name} is refused: {e}") from e
        raise NetworkAuthorizationError(
            f"the service declares the network {name}, which the calling instance "
            f"{instance_id} does not have: a child can declare only what the service of "
            "each of its ancestors declares, or a part of it."
        )


def filled_form(env, bibliography):
    """The ``concrete_of`` of a start: each network with the ``${VAR}`` that ``env`` gives
    filled. A ``${VAR}`` with no value stays open. A filled value is the same network as
    that literal. None for a network with no template, or with nothing to fill."""
    def concrete_of(network):
        if not network_domain.template_keys(network, bibliography):
            return None
        given = {variable: env.get(variable, f"${{{variable}}}".encode("utf-8"))
                 for variable in find_placeholders(network.domain.value).values()}
        value = substitute(network.domain.value, given)
        # The same pairs: nothing to fill. ``substitute`` writes them again in its order.
        if isinstance(value, Missing) or (network_domain.parse_value(value)
                                          == network_domain.values(network)):
            return None
        filled = celaut.Service.Network()
        filled.CopyFrom(network)
        filled.domain.value = value
        return filled, bibliography
    return concrete_of
