"""What an address speaks, written down layer by layer (issue #257).

An address announces the stack it speaks in ``Peer.Uri.protocol_stack``, and a tag on
its own says almost nothing: two nodes can both write ``tls`` and disagree on the
extension OID, on what the signature covers, or on which RPCs exist, and neither would
be able to tell from the announcement. celaut has no conventions to fall back on -- the
proto is where a thing is defined -- so a node that announces a stack has to say what
it means by it, completely: everything two nodes must have agreed on to talk is in
it, and nothing that each one chooses for itself is. The port an address listens on
is the example of the second kind: every peer picks its own, so it is in
``Peer.Uri.port`` and never in a layer. So is anything a receiver accepts in any
variant -- the size of a bee-rpc chunk, say -- since a sender is then free to choose.

The stack is ordered, bottom to top, one entry per layer of abstraction:

    tls -> http2 -> grpc -> bee-rpc -> celaut-gateway

on top of ``Peer.Uri.transport`` (tcp), which is declared the same way in its own
field. Each entry is declared the way every replaceable component in celaut is:

``tags``
    The plain name of the protocol -- ``tls``, ``grpc``. What a reader looks for, and
    deliberately not a versioned label: a variant is not a new protocol, it is the same
    protocol with different parameters, and those belong in the fields below.

``formal``
    The parameters, as canonical ``key=value`` lines sorted by key
    (``node_identity.component_formal``). This is what decides a comparison, so any
    difference that would stop two nodes from talking -- a different OID, a different
    signed payload, a field number with another type, an RPC that carries other
    messages -- shows up here. Complete, not a pointer: the celaut-gateway and bee-rpc
    layers carry their whole message schema (``protocol_schema``), and every signed
    payload is written out with its prefix.

``prose``
    The same thing written out for a reader, in ASD-STE100 Simplified Technical
    English: short sentences, one instruction per sentence, active voice. A reader
    holding only this announcement -- off a gRPC response -- cannot follow a link into
    a repository, so the text has to stand on its own. Nodes do not compare it:
    agreeing that two differently-worded descriptions mean the same protocol is a
    judgement, and the shape of the service that could make it is ``(a, b) -> bool``
    over the two texts -- an LLM's job, not a node's. It travels so the descriptor can
    be read, not to be diffed, and only where the operator decides it is worth the
    bytes (``communication.SHARE_PROSE_ON_*``). ``nodo protocol`` prints it always.

Whatever can be derived from the code is: the RPC tables from
``protos.gateway_bee.GATEWAY_RPCS`` (which the server and the client also read), the
message schema from the compiled descriptors, the TLS constants from ``tls_identity``,
the signed payloads from the functions that build them. Changing any of those changes
what this node announces without anyone remembering to.

Comparison is positional (:func:`compatible_layer_stacks`): layer ``i`` against layer
``i``. There are no version numbers: two layers are compatible or they are not
(:func:`formal_conflicts`). Most keys must be equal on both sides. The ``schema.*`` and
``rpc.*`` keys follow protobuf and gRPC instead. A message field or an RPC that only
one side declares does not stop the two nodes from talking, because a protobuf reader
ignores a field it does not know, and a node does not call an RPC it does not know.
What both sides declare must agree. There is no fallback for a node that declares
something else, or nothing: it does not speak this protocol, and it is not spoken to.
"""
import hashlib
from typing import Dict, Final, Iterable, List, Optional, Tuple

from bee_rpc import buffer_pb2
from bee_rpc.client import MAX_BLOCK_NESTING
from bee_rpc.utils import Enviroment

from protos import celaut_pb2
from protos.gateway_bee import AUTH_KINDS, GATEWAY_RPCS
from src.identity.node_identity import (
    ComponentFormalError,
    attestation_payload,
    canonical_peer_payload,
    client_binding_payload,
    component_formal,
    parse_component_formal,
    same_component,
    offer_payload,
    receipt_payload,
    reputation_proof_payload,
    chat_entry_payload,
    statement_payload,
)
from src.identity import protocol_doc
from src.identity.protocol_schema import schema_pairs
from src.utils.config import ConfigManager
from src.identity.tls_identity import (
    HOST_KEY_EXTENSION_OID,
    TLS_SERVER_NAME,
    signature_prefix,
)

# The gRPC service a node serves on this stack. Named here rather than assumed, because
# `formal` below is built from whatever the compiled proto says it contains.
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
# Peer.Uri.transport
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
    """What ``Peer.Uri.transport`` names, under the whole stack: ``tcp``, or a routed network."""
    if tag == ONION_V3_TAG:
        return onion_transport_component()
    if tag != "tcp":
        raise ValueError(f"Unknown transport {tag!r}.")
    return _layer_from_file(_layer_rel("tcp"))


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


def _rpc_pairs() -> Dict[str, str]:
    """``rpc.<Method>`` -> its request and response indices and how it authenticates.

    From ``GATEWAY_RPCS``, which is what the server and the client read too. Every RPC
    the compiled service has must be in it, and nothing else may be: a method declared
    without its messages, or messages declared for a method nobody serves, is a
    declaration that cannot be implemented from.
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


def _service_hash_types() -> str:
    """Every hash type this node's code understands for a service id, sorted.

    Not the one ``hashing.HASH`` selects: that is the operator's choice of which digest
    the registry keys services by (docs/CONFIG.md), so two nodes on the same code could
    differ on it, and nothing each node chooses for itself belongs in ``formal``. It is
    not something a caller has to agree on either -- a service id travels as
    ``Metadata.HashTag.Hash`` entries that each name their type, and the receiver picks
    the one it keys by. What both sides must share is the set of types either may send
    or read, which the code defines (``hashing.HASH_SPECS``).
    """
    from src.utils.hashing import HASH_SPECS
    return ",".join(sorted(hash_id.hex() for hash_id in HASH_SPECS))


def _indices_prose(table: Dict[int, type]) -> str:
    return ", ".join(f"index {i} {_type_name(t)}" for i, t in sorted(table.items())) or "nothing"


def _method_prose(name: str) -> str:
    """One RPC for the prose: its indices and auth kind from ``GATEWAY_RPCS``, then the
    description from its comment in ``celaut.proto`` (``protocol_doc``)."""
    rpc = GATEWAY_RPCS[name]
    description = protocol_doc.method_prose(GATEWAY_SERVICE_NAME, name) or ""
    return (
        f"{name}. Request: {_indices_prose(rpc.input)}. "
        f"Response: {_indices_prose(rpc.output)}. Authentication: {rpc.auth}. "
        f"{description}"
    ).rstrip()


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
    """Declare the transport root of ``uri.layers``."""
    declare_transport_stack(uri, prose=prose, tag=tag)


def declare_transport_stack(uri, *, prose: bool = True, tag: str = "tcp") -> None:
    """Declare on ``uri`` the tree of layers its address speaks."""
    del uri.layers[:]
    uri.layers.append(_layer_tree(tag, prose=prose))


def node_transport_stack(*, prose: bool = True):
    """This node's stack as a detached list of layer protocol descriptors, bottom to top."""
    uri = celaut_pb2.Uri()
    declare_transport_stack(uri, prose=prose)
    out = []
    layers = list(uri.layers)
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
    return any(_prose_in_layers(uri.layers) for uri in peer.uri)


def compatible_layers(a, b) -> bool:
    """Whether two layers at the same position let two nodes talk.

    Both sides must carry a non-empty ``formal``: a layer that declares only tags names
    a protocol without its parameters, so it gives this node nothing to check. Equal
    bytes are compatible. Other bytes are compatible only when :func:`formal_conflicts`
    finds no key on which the two contradict each other.
    """
    formal_a, formal_b = bytes(a.formal), bytes(b.formal)
    if not formal_a or not formal_b:
        return False
    return formal_a == formal_b or not formal_conflicts(formal_a, formal_b)


def compatible_layer_stacks(a_layers, b_layers) -> bool:
    """Whether two ordered stacks of layers let two nodes talk.

    Layer ``i`` against layer ``i``, with :func:`compatible_layers` for each pair, and
    the same number of layers on both sides. Unlike a signature scheme, whose building
    blocks have no order, a stack does: ``grpc`` over ``tls`` is not ``tls`` over
    ``grpc``, and reading it in order is also what keeps the comparison linear in a
    length a peer chooses.
    """
    a_layers, b_layers = list(a_layers), list(b_layers)
    if len(a_layers) != len(b_layers):
        return False
    return all(compatible_layers(a, b) for a, b in zip(a_layers, b_layers))


def speaks_our_transport_stack(protocol_stack: Iterable) -> bool:
    """Whether an announced stack is the one this node speaks.

    Compared in order (:func:`compatible_layer_stacks`). So a peer whose TLS extension
    OID, signed payload, field types or RPC messages differ from this node's is seen as
    speaking something else. A peer that only worded its prose differently, or that
    has a message field or an RPC more or less than this node, is not.

    An empty stack is refused like any other: an address that declares nothing gives a
    caller nothing to check before dialling it, and every node declares its stack.
    """
    return compatible_layer_stacks(list(protocol_stack), node_transport_stack(prose=False))


def _formal_pairs(formal: bytes) -> Dict[str, str]:
    """``formal`` as its ``key=value`` pairs, or as one opaque entry when it is not that.

    A peer's ``formal`` is whatever it chose to write, and a comparison report has to
    show it either way: one that does not parse is still a declaration, only not one
    that can be diffed key by key.
    """
    try:
        return parse_component_formal(formal)
    except ComponentFormalError:
        return {"<formal>": bytes(formal).hex()}


def formal_difference(ours: bytes, theirs: bytes) -> Dict[str, Dict[str, Optional[str]]]:
    """The keys on which two ``formal`` fields disagree, with each side's value.

    ``None`` stands for a key one side does not declare. Only meaningful between two
    components already paired as the same layer: across two different layers every key
    differs, and saying so is no information.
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

    None when the value does not have the form ``protocol_schema`` writes.
    """
    fields: Dict[str, str] = {}
    for item in value.split(",") if value else ():
        number, sep, rest = item.partition(":")
        if not sep or not number.isdigit() or number in fields:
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
    """The keys on which two ``formal`` fields contradict each other.

    The rules:

    - A ``schema.<message>`` key that both sides declare must agree on each field
      number that both sides declare (the same cardinality and the same type).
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
            if key.startswith("schema.") and _schemas_agree(a[key], b[key]):
                continue
        conflicts[key] = {"ours": a.get(key), "theirs": b.get(key)}
    return conflicts


def compare_component_sets(ours: Iterable, theirs: Iterable) -> List[Dict]:
    """:func:`compare_layer_stacks` for components that have no order.

    A signature scheme is an unordered set of building blocks
    (``node_identity.same_signature_scheme``), so its report pairs components rather
    than positions: exact matches first, then components sharing a tag (``differs``),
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

    The explanation of :func:`compatible_layer_stacks`'s verdict, for whoever has to act on it
    -- an operator whose peer was skipped, a developer whose change altered what the
    node announces. One entry per position, each with a ``status``:

    ``match``
        The two layers at that position declare the same ``formal``, byte for byte.
    ``compatible``
        The two layers differ, but only by ``schema.*`` or ``rpc.*`` items that one
        side declares and the other does not (:func:`formal_conflicts`).
        ``formal_difference`` names them.
    ``differs``
        Both sides have a layer there and they are not compatible.
        ``formal_difference`` names the conflicting keys when the two share a tag --
        the same protocol with other parameters -- and is left out when they name
        different protocols.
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
        formal_a, formal_b = bytes(a.formal), bytes(b.formal)
        if formal_a and formal_a == formal_b:
            entry["status"] = "match"
        elif compatible_layers(a, b):
            entry["status"] = "compatible"
            entry["formal_difference"] = formal_difference(formal_a, formal_b)
        else:
            entry["status"] = "differs"
            if set(a.tags) & set(b.tags):
                entry["formal_difference"] = formal_conflicts(formal_a, formal_b)
        layers.append(entry)
    return layers
