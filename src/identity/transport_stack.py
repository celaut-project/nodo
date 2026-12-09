"""What an address speaks: its tree of layers (REASON 2.7, issue #257).

Each address of a node gives, in ``Uri.protocol``, the roots of a tree of layers. Each
layer is a ``Descriptor`` of a protocol. This node announces one path for each address:

    tcp (or tor-onion-v3) -> tls -> http2 -> grpc -> bee-rpc -> celaut-gateway

The layers are the files of ``contract/descriptors/protocols/address/``. This module
reads them and holds no copy of their bytes (``contract/PENDING.md`` section 1).

A node compares two layers by the exact bytes of their formals (REASON 2.5). It does
not read inside a formal to find a subset or a synonym here: that is a decision of a
party, with the claims of the types ``descriptor-subset`` and ``descriptor-synonym``.
Two layers with other bytes are two protocols. A layer with an empty formal names no
protocol, and a node refuses it.

The prose is for a reader. A node never compares it. It travels only where the
operator decides that it is worth the bytes (``communication.SHARE_PROSE_ON_*``).
"""
from typing import Dict, Final, Iterable, List, Optional, Tuple

from protos import celaut_pb2
from protos.gateway_bee import GATEWAY_RPCS
from src.identity.node_identity import (
    ComponentFormalError,
    parse_component_formal,
    same_component,
)
from src.utils import integer_text
from src.utils.config import ConfigManager

# The gRPC service of the celaut-gateway layer.
GATEWAY_SERVICE_NAME = "Gateway"

# The tag of the layer on top of the stack: the RPCs of the gateway.
GATEWAY_LAYER_TAG: Final[str] = "celaut-gateway"

# Where the prose travels, decided per destination because the two destinations charge
# for it differently: gRPC bytes are transient, a ledger register's are rented forever.
SHARE_PROSE_ON_GET_PEER_INFO_KEY: Final[str] = (
    "communication.SHARE_PROSE_ON_GET_PEER_INFO"
)
SHARE_PROSE_ON_LEDGER_KEY: Final[str] = "communication.SHARE_PROSE_ON_LEDGER"

Layer = Tuple[Tuple[str, ...], str, bytes]


# ---------------------------------------------------------------------------------
# The root of a path: the transport
# ---------------------------------------------------------------------------------

ONION_V3_TAG: Final[str] = "tor-onion-v3"


def _layer_from_file(rel: str) -> Layer:
    """One layer from ``contract/descriptors/``, as ``(tags, prose, formal)``."""
    from src.utils import descriptor_file
    import os
    d = descriptor_file.read(os.path.join(descriptor_file.ROOT, rel))
    return tuple(d.tags), d.prose, d.formal


def _layer_rel(tag: str) -> str:
    return {
        "tcp": "protocols/address/tcp.descriptor",
        "udp": "protocols/address/udp.descriptor",
        ONION_V3_TAG: "protocols/address/tor-onion-v3.descriptor",
        "tls": "protocols/address/tls.descriptor",
        "http2": "protocols/address/http2.descriptor",
        "grpc": "protocols/address/grpc.descriptor",
        "bee-rpc": "protocols/address/bee-rpc.descriptor",
        GATEWAY_LAYER_TAG: "protocols/address/celaut-gateway.descriptor",
    }[tag]



def onion_transport_component() -> Layer:
    return _layer_from_file(_layer_rel(ONION_V3_TAG))


def transport_component(tag: str = "tcp") -> Layer:
    """The root of the path of an address: ``tcp``, ``udp``, or a routed network."""
    if tag == ONION_V3_TAG:
        return onion_transport_component()
    if tag not in ("tcp", "udp"):
        raise ValueError(f"Unknown transport {tag!r}.")
    return _layer_from_file(_layer_rel(tag))


# ---------------------------------------------------------------------------------
# Layer 1: tls
# ---------------------------------------------------------------------------------

def tls_component() -> Layer:
    return _layer_from_file(_layer_rel('tls'))


# ---------------------------------------------------------------------------------
# Layer 2: http2
# ---------------------------------------------------------------------------------

def http2_component() -> Layer:
    return _layer_from_file(_layer_rel('http2'))


# ---------------------------------------------------------------------------------
# Layer 3: grpc
# ---------------------------------------------------------------------------------

def grpc_component() -> Layer:
    return _layer_from_file(_layer_rel('grpc'))


# ---------------------------------------------------------------------------------
# Layer 4: bee-rpc
# ---------------------------------------------------------------------------------

def bee_rpc_component() -> Layer:
    return _layer_from_file(_layer_rel('bee-rpc'))


# ---------------------------------------------------------------------------------
# Layer 5: celaut-gateway
# ---------------------------------------------------------------------------------

def _type_name(message_type) -> str:
    return "bytes" if message_type is bytes else message_type.DESCRIPTOR.full_name


def _indices(table: Dict[int, type]) -> str:
    return ",".join(f"{i}={_type_name(t)}" for i, t in sorted(table.items()))


def gateway_rpc_pairs() -> Dict[str, str]:
    """``rpc.<Method>`` -> the indices and the auth kind of ``GATEWAY_RPCS``.

    The code of the server and of the client reads ``GATEWAY_RPCS``. The formal of the
    file ``celaut-gateway.descriptor`` gives the same lines. A test compares the two,
    so the code cannot drift from the contract. Every RPC of the compiled service must
    be in ``GATEWAY_RPCS``, and nothing else.
    """
    served = {m.name for m in celaut_pb2.DESCRIPTOR.services_by_name[GATEWAY_SERVICE_NAME].methods}
    if served != set(GATEWAY_RPCS):
        raise RuntimeError(
            "protos.gateway_bee.GATEWAY_RPCS does not list the RPCs Gateway serves: "
            f"missing {sorted(served - set(GATEWAY_RPCS))}, "
            f"extra {sorted(set(GATEWAY_RPCS) - served)}."
        )
    return {
        f"rpc.{name}": f"in:{_indices(rpc.input)};out:{_indices(rpc.output)};auth:{rpc.auth}"
        for name, rpc in GATEWAY_RPCS.items()
    }


def gateway_component() -> Layer:
    return _layer_from_file(_layer_rel('celaut-gateway'))


# ---------------------------------------------------------------------------------
# The stack
# ---------------------------------------------------------------------------------

def _layers() -> Tuple[Layer, ...]:
    return (
        tls_component(),
        http2_component(),
        grpc_component(),
        bee_rpc_component(),
        gateway_component(),
    )


def gateway_protocol_stack(*, prose: bool = False):
    """The stack that a service speaks to the gateway of its node (#648).

    It is the stack of the node without ``tls``: a service speaks plain gRPC to the
    plaintext port. The ``celaut-gateway`` layer lists all the RPCs, so a service that
    declares it declares that it can use all of them. ``prose`` is off by default:
    the stack goes into the id of the service, and the text does not decide a
    comparison.
    """
    return [
        _descriptor(tags, description, formal, prose=prose)
        for tags, description, formal in _layers()[1:]
    ]


def declares_gateway_layer(protocol_stack: Iterable) -> bool:
    """True if one layer of ``protocol_stack`` is the ``celaut-gateway`` layer."""
    return any(GATEWAY_LAYER_TAG in layer.tags for layer in protocol_stack)


def _descriptor(tags, description, formal, *, prose: bool):
    return celaut_pb2.Descriptor(
        tags=list(tags),
        prose=description if prose else "",
        formal=formal,
    )


def _layer_tree(tag: str = "tcp", *, prose: bool = True):
    """One transport root: the transport carries tls, http2, grpc, bee-rpc, celaut-gateway."""
    chain = [transport_component(tag), *_layers()]
    current = None
    for tags, description, formal in reversed(chain):
        layer = celaut_pb2.Layer(protocol=_descriptor(tags, description, formal, prose=prose))
        if current is not None:
            layer.above.append(current)
        current = layer
    return current


def declare_transport(uri, *, prose: bool = True, tag: str = "tcp") -> None:
    """Declare the transport root of ``uri.protocol``."""
    declare_transport_stack(uri, prose=prose, tag=tag)


def declare_transport_stack(uri, *, prose: bool = True, tag: str = "tcp") -> None:
    """Declare on ``uri`` the tree of layers its address speaks."""
    del uri.protocol[:]
    uri.protocol.append(_layer_tree(tag, prose=prose))


def node_transport_stack(*, prose: bool = True):
    """This node's stack as a detached list of layer protocol descriptors, bottom to top."""
    uri = celaut_pb2.Uri()
    declare_transport_stack(uri, prose=prose)
    out = []
    layers = list(uri.protocol)
    while layers:
        layer = layers[0]
        out.append(layer.protocol)
        layers = list(layer.above)
    return out


def node_transport():
    """This node's transport layer protocol."""
    return node_transport_stack()[0]


def share_prose_on_get_peer_info() -> bool:
    """Whether an announcement served over gRPC carries its prose. Off by default.

    ``GetPeerInfo`` answers every caller, so the descriptions are paid per address on
    every call, to callers the node knows nothing about. Nothing that decides a
    comparison is in them -- ``formal`` and the tags are what a reader matches on -- so
    the default buys back the bandwidth and keeps the answer. Turn it on to serve an
    announcement complete enough to implement the protocol from, which is the one thing
    holding the prose back costs (``nodo protocol`` shows it either way).
    """
    return bool(ConfigManager().get(SHARE_PROSE_ON_GET_PEER_INFO_KEY, False))


def share_prose_on_ledger() -> bool:
    """Whether an announcement written to a ledger carries its prose. Off by default.

    A reputation box pays storage rent on every byte for as long as it exists, and these
    paragraphs are several times a register's whole budget.
    """
    return bool(ConfigManager().get(SHARE_PROSE_ON_LEDGER_KEY, False))


def carries_prose(peer) -> bool:
    """Whether ``peer`` declares any prose at all.

    Asked before stripping one, because stripping is only free on a message this node is
    about to sign: on someone else's it costs their signature, so a peer that announced
    none must not be treated as if it had.
    """
    def _prose_in_layers(layers):
        for layer in layers:
            if layer.protocol.prose:
                return True
            if _prose_in_layers(layer.above):
                return True
        return False
    return any(_prose_in_layers(uri.protocol) for uri in peer.uri)


def layer_paths(layers) -> List[List]:
    """Each path of a tree of layers, from a root to a top, as a list of protocols.

    A layer with no ``above`` is the top of its path. The depth and the width of the
    tree are what a peer sent, so the walk has a limit: a path longer than
    ``MAX_PATH_LAYERS`` is cut there, and at most ``MAX_PATHS`` paths are returned.
    """
    out: List[List] = []

    def walk(layer, prefix):
        if len(out) >= MAX_PATHS:
            return
        path = prefix + [layer.protocol]
        if not layer.above or len(path) >= MAX_PATH_LAYERS:
            out.append(path)
            return
        for child in layer.above:
            walk(child, path)

    for root in layers:
        walk(root, [])
    return out


MAX_PATH_LAYERS: Final[int] = 32
MAX_PATHS: Final[int] = 256


def compatible_layers(a, b) -> bool:
    """True if two layers name the same protocol: equal, non-empty formals (REASON 2.5).

    A layer that declares only tags names a protocol without its parameters, so it
    gives this node nothing to compare.
    """
    formal_a, formal_b = bytes(a.formal), bytes(b.formal)
    return bool(formal_a) and formal_a == formal_b


def compatible_layer_stacks(a_layers, b_layers) -> bool:
    """True if two ordered lists of layers are equal, layer for layer, by exact bytes.

    The order is part of the protocol: ``grpc`` over ``tls`` is not ``tls`` over ``grpc``.
    """
    a_layers, b_layers = list(a_layers), list(b_layers)
    if len(a_layers) != len(b_layers):
        return False
    return all(compatible_layers(a, b) for a, b in zip(a_layers, b_layers))


def transport_tags(address) -> List[str]:
    """The tags of the roots of the tree of ``address``: its transports, in order."""
    out: List[str] = []
    for root in _layers_of(address):
        for tag in root.protocol.tags:
            if tag not in out:
                out.append(tag)
    return out


def _layers_of(address) -> List:
    """The roots of the tree of ``address``: a ``Uri``, or a list of roots."""
    return list(address.protocol) if hasattr(address, "protocol") else list(address)


def speaks_our_transport_stack(address) -> bool:
    """True if a path of the tree of ``address`` is the stack of this node.

    ``address`` is a ``Uri`` or the list of its roots. The root of the path is the
    transport (``tcp`` or ``tor-onion-v3``), which this node also speaks. Each layer
    above it must have the exact bytes of the layer of this node at that position. An
    address with no layers declares nothing, and a node refuses it.
    """
    ours = node_transport_stack(prose=False)[1:]
    transports = {
        bytes(transport_component(tag)[2]) for tag in ("tcp", ONION_V3_TAG)
    }
    for path in layer_paths(_layers_of(address)):
        if not path or bytes(path[0].formal) not in transports:
            continue
        if compatible_layer_stacks(path[1:], ours):
            return True
    return False


def address_stack(address) -> List:
    """The path of ``address`` that this node compares with its own stack.

    The first path whose root is a transport that this node knows, without that root.
    An empty list if no path has such a root. For a report (``nodo protocol``), not
    for a decision: :func:`speaks_our_transport_stack` decides.
    """
    ours = node_transport_stack(prose=False)[1:]
    transports = {
        bytes(transport_component(tag)[2]) for tag in ("tcp", ONION_V3_TAG)
    }
    candidates = [
        path[1:] for path in layer_paths(_layers_of(address))
        if path and bytes(path[0].formal) in transports
    ]
    for path in candidates:
        if compatible_layer_stacks(path, ours):
            return path
    return candidates[0] if candidates else []


def _formal_pairs(formal: bytes) -> Dict[str, str]:
    """``formal`` as its ``key=value`` pairs, or as one opaque entry when it is not that.

    Only for a report: a node never decides with it.
    """
    try:
        return parse_component_formal(formal)
    except ComponentFormalError:
        return {"<formal>": bytes(formal).hex()}


def formal_difference(ours: bytes, theirs: bytes) -> Dict[str, Dict[str, Optional[str]]]:
    """The keys on which two formals are not equal, with the value of each side.

    ``None`` stands for a key that one side does not declare. This explains a
    difference to an operator. It does not decide: two formals with other bytes are two
    protocols (REASON 2.5).
    """
    a, b = _formal_pairs(ours), _formal_pairs(theirs)
    return {
        key: {"ours": a.get(key), "theirs": b.get(key)}
        for key in sorted(set(a) | set(b))
        if a.get(key) != b.get(key)
    }


# Keys whose values are items of a set that protobuf and gRPC let grow: a message of the
# schema, and an RPC. One side can declare an item the other does not.
_EXTENSIBLE_KEY_PREFIXES: Final = ("schema.", "rpc.")


def _schema_fields(value: str) -> Optional[Dict[str, str]]:
    """A ``schema.<message>`` value as ``{field number: "cardinality:type"}``.

    None when the value does not have the form ``protocol_schema`` writes. A field
    number is ASCII digits with no leading zero (``integer_text``): ``"\u0662"`` and
    ``"02"`` are not ``"2"``, and with ``str.isdigit`` they were other fields, so a
    declaration of field 2 that contradicts ours did not conflict.
    """
    fields: Dict[str, str] = {}
    for item in value.split(",") if value else ():
        number, sep, rest = item.partition(":")
        if not sep or not integer_text.is_integer_text(number) or number in fields:
            return None
        fields[number] = rest
    return fields


def _schemas_agree(a: str, b: str) -> bool:
    """Whether two declarations of one message agree on every field both declare.

    A field number that only one side declares is not a contradiction: the protobuf
    reader on the other side ignores it, or reads its default value.
    """
    fields_a, fields_b = _schema_fields(a), _schema_fields(b)
    if fields_a is None or fields_b is None:
        return False
    return all(fields_a[n] == fields_b[n] for n in set(fields_a) & set(fields_b))


def formal_conflicts(ours: bytes, theirs: bytes) -> Dict[str, Dict[str, Optional[str]]]:
    """The keys on which two ``formal`` fields of the celaut-gateway layer contradict.

    The stack of an address is compared by exact bytes (:func:`compatible_layers`).
    This function is the reading that a party can do when it judges a requirement of a
    service, for example whether the gateway layer that a service declares is a subset
    of its own (REASON 2.5, opinion type ``descriptor-subset``).

    The rules:

    - A ``schema.<message>`` key that both sides declare must agree on each field
      number that both sides declare (the same cardinality and the same type).
    - A ``.doc`` key (``schema.<message>.doc``, ``schema.<message>.<number>.doc``,
      ``rpc.<Method>.doc``) that both sides declare must be equal: the comment is the
      meaning of the element.
    - An ``rpc.<Method>`` key that both sides declare must be equal: the bee-rpc
      indices and the auth kind are what both ends of the call read.
    - A ``schema.*`` or ``rpc.*`` key that only one side declares is not a conflict.
    - Every other key must be on both sides, with the same value.

    The same form as :func:`formal_difference`, with ``None`` for a key one side does
    not declare. An empty result means the two layers are compatible.
    """
    a, b = _formal_pairs(ours), _formal_pairs(theirs)
    conflicts: Dict[str, Dict[str, Optional[str]]] = {}
    for key in sorted(set(a) | set(b)):
        if a.get(key) == b.get(key):
            continue
        if key.startswith(_EXTENSIBLE_KEY_PREFIXES):
            if key not in a or key not in b:
                continue
            if (key.startswith("schema.") and not key.endswith(".doc")
                    and _schemas_agree(a[key], b[key])):
                continue
        conflicts[key] = {"ours": a.get(key), "theirs": b.get(key)}
    return conflicts


def compare_component_sets(ours: Iterable, theirs: Iterable) -> List[Dict]:
    """:func:`compare_layer_stacks` for components that have no order.

    A set of components has no order, so its report pairs components rather than
    positions: exact matches first, then components sharing a tag (``differs``),
    then what is left on each side (``missing`` / ``extra``). Greedy, so on components
    whose tags overlap it can pair differently from the exhaustive search behind the
    verdict -- which is why a caller reports that verdict, and this as its explanation.
    """
    ours, theirs = list(ours), list(theirs)
    unpaired = list(range(len(theirs)))
    pairs: Dict[int, Tuple[int, str]] = {}

    for status, pairs_with in (
        ("match", same_component),
        ("differs", lambda a, b: bool(set(a.tags) & set(b.tags))),
    ):
        for i, component in enumerate(ours):
            if i in pairs:
                continue
            j = next((j for j in unpaired if pairs_with(component, theirs[j])), None)
            if j is not None:
                pairs[i] = (j, status)
                unpaired.remove(j)

    report: List[Dict] = []
    for i, component in enumerate(ours):
        entry = {"tags": list(component.tags)}
        if i not in pairs:
            entry["status"] = "missing"
        else:
            j, status = pairs[i]
            entry["status"] = status
            entry["their_tags"] = list(theirs[j].tags)
            if status == "differs":
                entry["formal_difference"] = formal_difference(
                    bytes(component.formal), bytes(theirs[j].formal)
                )
        report.append(entry)
    for j in unpaired:
        report.append({"tags": list(theirs[j].tags), "status": "extra"})
    return report



def compare_layer_stacks(ours: Iterable, theirs: Iterable) -> List[Dict]:
    """Layer by layer, where two ordered stacks agree and where not.

    The explanation of the verdict of :func:`compatible_layer_stacks`, for an operator.
    One entry for each position, each with a ``status``:

    ``match``
        The two layers at that position have the same formal, byte for byte.
    ``differs``
        Both sides have a layer there, with other bytes. ``formal_difference`` names
        the keys that are not equal when the two share a tag (the same protocol with
        other parameters). It is not there when they name other protocols.
    ``missing``
        A layer of ours with nothing at that position in theirs.
    ``extra``
        A layer of theirs with nothing at that position in ours.
    """
    ours, theirs = list(ours), list(theirs)
    layers: List[Dict] = []
    for position in range(max(len(ours), len(theirs))):
        if position >= len(theirs):
            layers.append({"tags": list(ours[position].tags), "status": "missing"})
            continue
        if position >= len(ours):
            layers.append({"tags": list(theirs[position].tags), "status": "extra"})
            continue
        a, b = ours[position], theirs[position]
        entry = {"tags": list(a.tags), "their_tags": list(b.tags)}
        if compatible_layers(a, b):
            entry["status"] = "match"
        else:
            entry["status"] = "differs"
            if set(a.tags) & set(b.tags):
                entry["formal_difference"] = formal_difference(
                    bytes(a.formal), bytes(b.formal)
                )
        layers.append(entry)
    return layers


def same_layer_protocol(a, b) -> bool:
    """True if the protocols ``a`` and ``b`` of two layers are the same.

    The formals decide, by their exact bytes. A protocol with no formal names no
    protocol that a reader can compare: it is the same as no other protocol, and its
    tags are not compared (as an unknown transport, :func:`transport_descriptor`).
    """
    formal_a = bytes(a.formal)
    return bool(formal_a) and formal_a == bytes(b.formal)


def layer_subset(a_layers, b_layers, depth: int = 0) -> bool:
    """True if the tree ``a_layers`` is a subset of the tree ``b_layers``.

    Each layer of A has a layer of B with the same protocol (``same_layer_protocol``), at
    the same depth, under the layer of B that matches the parent of that layer of A, from
    the roots (``Service.Network.protocol``). B can speak more than A. A tree deeper than
    ``MAX_PATH_LAYERS`` is not a subset.

    A layer whose protocol has no formal is ignored, with the layers above it: in A it
    asks for nothing, and in B it matches nothing. The reader does not refuse the tree
    for it.
    """
    if depth >= MAX_PATH_LAYERS:
        return not any(a.protocol.formal for a in a_layers)
    for a in a_layers:
        if not a.protocol.formal:
            continue
        if not any(same_layer_protocol(a.protocol, b.protocol)
                   and layer_subset(a.above, b.above, depth + 1) for b in b_layers):
            return False
    return True


def layers_of_stack(protocols) -> List:
    """One path of layers, from the bottom to the top, for a list of protocol descriptors.

    The list is the old form of a stack (``service.json``). An empty list gives no layer.
    """
    current = None
    for protocol in reversed(list(protocols)):
        layer = celaut_pb2.Layer(protocol=protocol)
        if current is not None:
            layer.above.append(current)
        current = layer
    return [current] if current is not None else []


def layer_protocols(layers) -> List:
    """Each protocol of a tree of layers, from the roots, depth first (for a report)."""
    out: List = []
    for path in layer_paths(layers):
        for protocol in path:
            if not any(protocol is p or protocol == p for p in out):
                out.append(protocol)
    return out


def declares_gateway_layer_tree(layers) -> bool:
    """True if one layer of the tree ``layers`` is the ``celaut-gateway`` layer."""
    return declares_gateway_layer(layer_protocols(layers))


def transport_descriptor(tag: str = "tcp", *, prose: bool = False):
    """The protocol of the root of a tree for the transport ``tag`` (``tcp``, onion).

    A transport that this node does not know gives a descriptor with its tag only: a
    reader that does not know it ignores that root.
    """
    try:
        tags, description, formal = transport_component(tag)
    except ValueError:
        return celaut_pb2.Descriptor(tags=[tag])
    return _descriptor(tags, description, formal, prose=prose)
