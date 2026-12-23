"""What an address speaks: its tree of layers (REASON 2.7, issue #257).

Each address of a node gives, in ``Uri.protocol``, the roots of a tree of layers. Each
layer is a ``Descriptor`` of a protocol. This node announces one tree for each address:

    tcp (or tor-onion-v3) -> tls -> http2 -> grpc -> bee-rpc -> celaut-gateway
                                                                -> celaut-succession
                                                -> celaut-chat
                                                -> celaut-observe

The grpc layer carries three branches: bee-rpc, and the services of the extensions
``celaut.chat.Chat`` and ``celaut.observe.Observe`` with typed messages
(``src/gateway/extension_services.py``). The bee-rpc layer carries two layers: the Gateway,
and the service ``celaut.succession.Successions`` of the extension of the successions of
an identity (#730), which also sends buffer.Buffer. The node serves all of them on the same
servers. The header ``:path`` of a call selects one of them (the line ``selected_by`` of
the layers of the extensions). The path to celaut-gateway is the first: it is the stack of
the node (:func:`node_transport_stack`), and a peer compares it with its own.

The layers are the files of ``contract/descriptors/protocols/address/``. This module
reads them and holds no copy of their bytes (``contract/PENDING.md`` section 1).

A node compares two layers by the structure of their formals (REASON 2.5): the same
parts, and equal descriptors behind the references (``descriptor_file.equal``). It does
not read inside a formal to find a subset or a synonym here: that is a decision of a
party, with the claims of the types ``descriptor-subset`` and ``descriptor-synonym``. The
table of claims (``src/utils/descriptor_claims.py``) holds the claims that the node accepts.
Only ``same_layer_protocol`` and ``layer_subset`` read it.
Two layers with other parts are two protocols. A layer with an empty formal names no
protocol, and a node refuses it.

The layers that this node builds are in catalog form (``src/utils/descriptor_file.py``): a
reference indexes the files of the contract. A layer that a peer sent has the references of
the bibliography of its artifact (``Signed.Body.bibliography``). A function that compares
a layer of a peer takes that bibliography. A bibliography that is ``None`` says catalog form,
and it is the default of the functions that compare two layers of any origin. A bibliography
that is empty is the bibliography of an artifact with no entry: a reference in the layer has no
entry, and the layer is not equal to any other. The functions that read an address of a peer
(``speaks_our_transport_stack``, ``known_transports``, ``address_stack``) and the report
``compare_layer_stacks`` have the empty bibliography as the default for the peer side.

The prose is for a reader. A node never compares it. It travels only where the
operator decides that it is worth the bytes (``communication.SHARE_PROSE_ON_*``).
"""
import functools
from typing import Dict, Final, Iterable, List, Optional, Sequence, Tuple

from protos import celaut_pb2
from protos.gateway_bee import GATEWAY_RPCS, rpc_line
from src.identity.node_identity import (
    ComponentFormalError,
    parse_component_formal,
)
from src.utils import descriptor_file, integer_text
from src.utils.formal_parts import FormalPartsError
from src.utils.config import ConfigManager
from src.utils.formal_parts import parts_of

# The gRPC service of the celaut-gateway layer.
GATEWAY_SERVICE_NAME = "Gateway"

# The tag of the layer on top of the stack: the RPCs of the gateway.
GATEWAY_LAYER_TAG: Final[str] = "celaut-gateway"

# The tags of the layers of the services of the extensions, above grpc and next to bee-rpc.
CHAT_LAYER_TAG: Final[str] = "celaut-chat"
OBSERVE_LAYER_TAG: Final[str] = "celaut-observe"

# The tag of the layer of the successions of an identity (#730). It is above bee-rpc, next
# to celaut-gateway.
SUCCESSION_LAYER_TAG: Final[str] = "celaut-succession"

# Where the prose travels, decided per destination because the two destinations charge
# for it differently: gRPC bytes are transient, a ledger register's are rented forever.
SHARE_PROSE_ON_GET_PEER_INFO_KEY: Final[str] = (
    "communication.SHARE_PROSE_ON_GET_PEER_INFO"
)
SHARE_PROSE_ON_LEDGER_KEY: Final[str] = "communication.SHARE_PROSE_ON_LEDGER"

# A layer from a file: the tags, the prose and the parts of the formal, in catalog form.
# A part is ``("text", bytes)`` or ``("ref", int)`` (``src/utils/formal_parts.py``).
Layer = Tuple[Tuple[str, ...], str, Tuple[Tuple[str, object], ...]]


# ---------------------------------------------------------------------------------
# The root of a path: the transport
# ---------------------------------------------------------------------------------

ONION_V3_TAG: Final[str] = "tor-onion-v3"


@functools.lru_cache(maxsize=None)
def _layer_from_file(rel: str) -> Layer:
    """One layer from ``contract/descriptors/``, as ``(tags, prose, parts)``. The files of
    the contract do not change while the node runs."""
    message = descriptor_file.load_message(rel)
    parts = tuple((kind, value) for kind, value in (
        (part.WhichOneof("part"), getattr(part, part.WhichOneof("part"))) for part in parts_of(message)))
    return tuple(message.tags), message.prose, parts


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
        CHAT_LAYER_TAG: "protocols/address/celaut-chat.descriptor",
        OBSERVE_LAYER_TAG: "protocols/address/celaut-observe.descriptor",
        SUCCESSION_LAYER_TAG: "protocols/address/celaut-succession.descriptor",
        "ergo-p2p": "protocols/address/ergo-p2p.descriptor",
        "ergo-rest": "protocols/address/ergo-rest.descriptor",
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

def gateway_rpc_pairs() -> Dict[str, str]:
    """``rpc.<Method>`` -> the indices and the auth kind of ``GATEWAY_RPCS``, as the
    sentence of ``protos.gateway_bee.rpc_line``.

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
        f"rpc.{name}": rpc_line(name)
        for name in GATEWAY_RPCS
    }


def gateway_component() -> Layer:
    return _layer_from_file(_layer_rel('celaut-gateway'))


# ---------------------------------------------------------------------------------
# The layers of the extensions, above grpc
# ---------------------------------------------------------------------------------

def succession_component() -> Layer:
    """The layer of ``celaut.succession.Successions``: it is above bee-rpc, as
    celaut-gateway is, and it is selected by the header ``:path``."""
    return _layer_from_file(_layer_rel(SUCCESSION_LAYER_TAG))


def extension_components() -> Tuple[Layer, ...]:
    """The layers of ``celaut.chat.Chat`` and ``celaut.observe.Observe``: each one is
    above grpc, with no bee-rpc."""
    return (_layer_from_file(_layer_rel(CHAT_LAYER_TAG)),
            _layer_from_file(_layer_rel(OBSERVE_LAYER_TAG)))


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
        _descriptor(tags, description, parts, prose=prose)
        for tags, description, parts in _layers()[1:]
    ]


def declares_gateway_layer(protocol_stack: Iterable,
                           bibliography: Optional[Sequence] = None) -> bool:
    """True if the formal of one layer of ``protocol_stack`` is the celaut-gateway layer of
    this node, or a subset of it. The tags of the layer are not read.

    ``bibliography`` is the one of the message that holds the layers. A service declares
    only the RPCs that it uses (``celaut.proto``, ``Service.Container.node_protocol``). The
    formal of the layer is a subset (:func:`gateway_formal_subset`), or a claim that this
    node accepts says that it is (:func:`same_layer_protocol`)."""
    ours = layer_descriptor(GATEWAY_LAYER_TAG)
    for layer in protocol_stack:
        if same_layer_protocol(layer, ours, bibliography, None, subset=True):
            return True
        try:
            text = descriptor_file.formal_text(layer, bibliography)
        except (FormalPartsError, KeyError, IndexError):
            continue  # A reference with no entry: nobody can say what the layer is.
        if text and gateway_formal_subset(text, _own_gateway_text()):
            return True
    return False


@functools.lru_cache(maxsize=1)
def _own_gateway_text() -> bytes:
    return formal_text(layer_descriptor(GATEWAY_LAYER_TAG))


def gateway_formal_subset(part: bytes, whole: bytes) -> bool:
    """True if the gateway formal ``part`` asks for nothing that ``whole`` does not give.

    ``part`` names one or more RPCs: an ``rpc.<Method>.doc`` key alone names none. Each of
    its keys is in ``whole``, and the two do not contradict (:func:`formal_conflicts`). A
    message of ``part`` can leave out fields, but each field that it has is in ``whole``."""
    try:
        mine, theirs = _formal_pairs(part), _formal_pairs(whole)
        names_rpc = any(key.startswith("rpc.") and not key.endswith(".doc") for key in mine)
        if not names_rpc or not set(mine) <= set(theirs):
            return False
        if formal_conflicts(whole, part):
            return False
    except ComponentFormalError:
        return False
    for key, value in mine.items():
        if key.startswith("schema.") and not key.endswith(".doc") and value != theirs[key]:
            # No conflict: the two values have the form of a schema.
            if not set(_schema_fields(value)) <= set(_schema_fields(theirs[key])):
                return False
    return True


def _descriptor(tags, description, parts, *, prose: bool):
    message = celaut_pb2.Descriptor(
        tags=list(tags),
        prose=description if prose else "",
    )
    for kind, value in parts:
        part = parts_of(message).add()
        if kind == "text":
            part.text = bytes(value)
        else:
            part.ref = value
    return message


def _layer_tree(tag: str = "tcp", *, prose: bool = True):
    """One transport root: the transport carries tls, http2, grpc, bee-rpc, celaut-gateway.

    The grpc layer also carries the layers of the extensions, after bee-rpc, and bee-rpc
    carries celaut-succession after celaut-gateway: the first layer of each ``above`` is on
    the path to celaut-gateway."""
    chain = [transport_component(tag), *_layers()]
    current = None
    for tags, description, parts in reversed(chain):
        layer = celaut_pb2.Layer(protocol=_descriptor(tags, description, parts, prose=prose))
        if current is not None:
            layer.above.append(current)
        if tags == bee_rpc_component()[0]:
            succession = succession_component()
            layer.above.add(protocol=_descriptor(*succession, prose=prose))
        if tags == grpc_component()[0]:
            for ext_tags, ext_description, ext_parts in extension_components():
                layer.above.add(protocol=_descriptor(ext_tags, ext_description, ext_parts,
                                                     prose=prose))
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
    """This node's stack as a detached list of layer protocol descriptors, bottom to top:
    the path to celaut-gateway (the first layer of each ``above``)."""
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
    comparison is in them -- a reader compares only the ``formal`` -- so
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


def _equal(a, a_bibliography, b, b_bibliography) -> bool:
    """True if the formals of two descriptors are equal by structure, and not empty. A
    reference with no entry makes the pair not equal: it is not an error of the caller."""
    if not len(parts_of(a)) or not len(parts_of(b)):
        return False
    try:
        return descriptor_file.equal(a, a_bibliography, b, b_bibliography)
    except FormalPartsError:
        return False


def compatible_layers(a, b, a_bibliography: Optional[Sequence] = None,
                      b_bibliography: Optional[Sequence] = None) -> bool:
    """True if two layers name the same protocol: equal, non-empty formals (REASON 2.5).

    ``a_bibliography`` and ``b_bibliography`` are the bibliographies of the artifacts that
    hold ``a`` and ``b`` (see the top of this module).

    A layer that declares only tags names a protocol without its parameters, so it
    gives this node nothing to compare.
    """
    return _equal(a, a_bibliography, b, b_bibliography)


def compatible_layer_stacks(a_layers, b_layers, a_bibliography: Optional[Sequence] = None,
                            b_bibliography: Optional[Sequence] = None) -> bool:
    """True if two ordered lists of layers are equal, layer for layer, by structure.

    The order is part of the protocol: ``grpc`` over ``tls`` is not ``tls`` over ``grpc``.
    """
    a_layers, b_layers = list(a_layers), list(b_layers)
    if len(a_layers) != len(b_layers):
        return False
    return all(compatible_layers(a, b, a_bibliography, b_bibliography)
               for a, b in zip(a_layers, b_layers))


def _labels(descriptor, bibliography: Optional[Sequence] = None) -> List[str]:
    """The label of ``descriptor`` for a person (``descriptor_file.label``), or nothing."""
    shown = descriptor_file.label(descriptor, bibliography)
    return [shown] if shown else []


def transport_tags(address, bibliography: Sequence = ()) -> List[str]:
    """The labels of the roots of the tree of ``address``, in order, to show them to a person.
    They do not say what the transports are: :func:`known_transports` does."""
    out: List[str] = []
    for root in _layers_of(address):
        for shown in _labels(root.protocol, bibliography):
            if shown not in out:
                out.append(shown)
    return out


def _layers_of(address) -> List:
    """The roots of the tree of ``address``: a ``Uri``, or a list of roots."""
    return list(address.protocol) if hasattr(address, "protocol") else list(address)


def known_transports(address, bibliography: Sequence = ()) -> List[str]:
    """The names (``tcp``, ``udp``, ``tor-onion-v3``) of the transports of ``address``.

    ``address`` is a ``Uri`` or the list of its roots. ``bibliography`` is the bibliography
    of the artifact that holds it. The formal of each root decides. A root that this node
    does not know gives no name, and its tags do not change that.
    """
    out: List[str] = []
    for root in _layers_of(address):
        for name in ("tcp", "udp", ONION_V3_TAG):
            if name not in out and _equal(root.protocol, bibliography, transport_descriptor(name), None):
                out.append(name)
    return out


def _known_transport(protocol, bibliography) -> bool:
    """True if ``protocol`` is the root of a transport that this node knows."""
    return any(
        _equal(protocol, bibliography, transport_descriptor(tag), None)
        for tag in ("tcp", ONION_V3_TAG)
    )


def speaks_our_transport_stack(address, bibliography: Sequence = ()) -> bool:
    """True if a path of the tree of ``address`` is the stack of this node.

    ``address`` is a ``Uri`` or the list of its roots. ``bibliography`` is the bibliography
    of the artifact that holds it. The root of the path is the transport (``tcp`` or
    ``tor-onion-v3``), which this node also speaks. Each layer above it must be equal, by
    structure, to the layer of this node at that position. An address with no layers
    declares nothing, and a node refuses it.
    """
    ours = node_transport_stack(prose=False)[1:]
    for path in layer_paths(_layers_of(address)):
        if not path or not _known_transport(path[0], bibliography):
            continue
        if compatible_layer_stacks(path[1:], ours, bibliography, None):
            return True
    return False


def address_stack(address, bibliography: Sequence = ()) -> List:
    """The path of ``address`` that this node compares with its own stack.

    The first path whose root is a transport that this node knows, without that root.
    An empty list if no path has such a root. For a report (``nodo protocol``), not
    for a decision: :func:`speaks_our_transport_stack` decides. ``bibliography`` is the
    bibliography of the artifact that holds ``address``.
    """
    ours = node_transport_stack(prose=False)[1:]
    candidates = [
        path[1:] for path in layer_paths(_layers_of(address))
        if path and _known_transport(path[0], bibliography)
    ]
    for path in candidates:
        if compatible_layer_stacks(path, ours, bibliography, None):
            return path
    return candidates[0] if candidates else []


def formal_text(descriptor, bibliography: Optional[Sequence] = None) -> bytes:
    """The formal of ``descriptor`` as text, to compare its keys in a report
    (:func:`formal_difference`). An id stands in the place of each reference. A reference
    with no entry makes the text of the parts that have no reference only, so a report
    never raises. ``None`` is catalog form, as in :func:`compatible_layers`."""
    try:
        return descriptor_file.formal_text(descriptor, bibliography)
    except (FormalPartsError, KeyError, IndexError):
        return b"".join(bytes(p.text) for p in parts_of(descriptor) if p.WhichOneof("part") == "text")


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
# schema, an RPC, and a kind of authentication that an RPC uses. One side can declare an
# item the other does not.
_EXTENSIBLE_KEY_PREFIXES: Final = ("schema.", "rpc.", "auth.")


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

    The stack of an address is compared by structure (:func:`compatible_layers`).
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
      indices and the auth kind are what both ends of the call read. So must an
      ``auth.<kind>`` key, the meaning of a kind of authentication.
    - A ``schema.*``, ``rpc.*`` or ``auth.*`` key that only one side declares is not a
      conflict.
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


def compare_layer_stacks(ours: Iterable, theirs: Iterable,
                         ours_bibliography: Optional[Sequence] = None,
                         theirs_bibliography: Optional[Sequence] = ()) -> List[Dict]:
    """Layer by layer, where two ordered stacks agree and where not.

    The explanation of the verdict of :func:`compatible_layer_stacks`, for an operator.
    One entry for each position, each with a ``status``:

    ``match``
        The two layers at that position have equal formals, by structure.
    ``differs``
        Both sides have a layer there, with other parts, or one of them has no formal.
        ``formal_difference`` names the keys that are not equal when the two share a tag.
        The tag only selects what to explain: it never makes a ``match``.
    ``missing``
        A layer of ours with nothing at that position in theirs.
    ``extra``
        A layer of theirs with nothing at that position in ours.

    ``ours`` is in catalog form by default, and ``theirs`` has the bibliography of the
    artifact that holds it (see the top of this module).
    """
    ours, theirs = list(ours), list(theirs)
    layers: List[Dict] = []
    for position in range(max(len(ours), len(theirs))):
        if position >= len(theirs):
            layers.append({"tags": _labels(ours[position], ours_bibliography), "status": "missing"})
            continue
        if position >= len(ours):
            layers.append({"tags": _labels(theirs[position], theirs_bibliography), "status": "extra"})
            continue
        a, b = ours[position], theirs[position]
        entry = {"tags": _labels(a, ours_bibliography), "their_tags": _labels(b, theirs_bibliography)}
        if compatible_layers(a, b, ours_bibliography, theirs_bibliography):
            entry["status"] = "match"
        else:
            entry["status"] = "differs"
            if set(a.tags) & set(b.tags):
                entry["formal_difference"] = formal_difference(
                    formal_text(a, ours_bibliography), formal_text(b, theirs_bibliography)
                )
        layers.append(entry)
    return layers


def _formal_id(descriptor, bibliography) -> Optional[str]:
    """The id of the formal of a descriptor, or ``None`` if the formal is empty or the
    bibliography has no entry for a reference."""
    if not len(parts_of(descriptor)):
        return None
    try:
        return descriptor_file.formal_id(descriptor_file.formal_text(descriptor, bibliography))
    except (FormalPartsError, KeyError, IndexError):
        return None


def _claim_accepts(a, a_bibliography, b, b_bibliography, subset: bool) -> bool:
    """True if the table of claims (#758) links the formals of ``a`` and ``b``.

    A claim ``equal`` links them in both directions. With ``subset``, a claim also
    links ``a`` as a subset of ``b``: ``local_subset`` when ``a`` is the local formal and
    ``b`` the remote one, ``remote_subset`` when it is the other way. The claim of the
    other direction does not link them. Any trust grade counts.
    """
    from src.utils import descriptor_claims

    claims = descriptor_claims.cached_claims()
    if not claims:
        return False
    a_id, b_id = _formal_id(a, a_bibliography), _formal_id(b, b_bibliography)
    if a_id is None or b_id is None:
        return False
    # (remote id, local id, the kind of subset that puts ``a`` in ``b``)
    for remote, local, subset_kind in (
        (b_id, a_id, descriptor_claims.LOCAL_SUBSET),
        (a_id, b_id, descriptor_claims.REMOTE_SUBSET),
    ):
        accepted = {descriptor_claims.EQUAL}
        if subset:
            accepted.add(subset_kind)
        if any(claim["local_id"] == local and claim["kind"] in accepted
               for claim in claims.get(remote, ())):
            return True
    return False


def same_layer_protocol(a, b, a_bibliography: Optional[Sequence] = None,
                        b_bibliography: Optional[Sequence] = None,
                        subset: bool = False) -> bool:
    """True if the protocols ``a`` and ``b`` of two layers are the same.

    The formals decide, by structure. A protocol with no formal names no
    protocol that a reader can compare: it is the same as no other protocol, and its
    tags are not compared (as an unknown transport, :func:`transport_descriptor`).

    The table of claims (#758) can also say that the two protocols are the same: a claim
    ``equal``. With ``subset``, a claim that ``a`` is a subset of ``b`` is enough too. The
    direction matters: the claim of ``b`` as a subset of ``a`` is not enough.
    """
    if _equal(a, a_bibliography, b, b_bibliography):
        return True
    return _claim_accepts(a, a_bibliography, b, b_bibliography, subset)


def layer_subset(a_layers, b_layers, depth: int = 0, a_bibliography: Optional[Sequence] = None,
                 b_bibliography: Optional[Sequence] = None) -> bool:
    """True if the tree ``a_layers`` is a subset of the tree ``b_layers``.

    Each layer of A has a layer of B with the same protocol (``same_layer_protocol``, with
    ``subset``: a claim that the protocol of A is a subset of the protocol of B is enough),
    at the same depth, under the layer of B that matches the parent of that layer of A, from
    the roots (``Service.Network.protocol``). B can speak more than A. A tree deeper than
    ``MAX_PATH_LAYERS`` is not a subset.

    A layer whose protocol has no formal is ignored, with the layers above it: in A it
    asks for nothing, and in B it matches nothing. The reader does not refuse the tree
    for it.
    """
    if depth >= MAX_PATH_LAYERS:
        return not any(parts_of(a.protocol) for a in a_layers)
    for a in a_layers:
        if not parts_of(a.protocol):
            continue
        if not any(same_layer_protocol(a.protocol, b.protocol, a_bibliography, b_bibliography,
                                       subset=True)
                   and layer_subset(a.above, b.above, depth + 1, a_bibliography, b_bibliography)
                   for b in b_layers):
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


def declares_gateway_layer_tree(layers, bibliography: Optional[Sequence] = None) -> bool:
    """True if one layer of the tree ``layers`` is the ``celaut-gateway`` layer
    (:func:`declares_gateway_layer`)."""
    return declares_gateway_layer(layer_protocols(layers), bibliography)


def layer_descriptor(tag: str):
    """The protocol of the layer ``tag`` from its file: the tags and the formal, no prose.

    ``KeyError`` if this node has no file for the layer."""
    return _descriptor(*_layer_from_file(_layer_rel(tag)), prose=False)


def catalogue_protocol(name: str):
    """The protocol of the file ``name`` of ``contract/descriptors/protocols/``: the tags and
    the formal, no prose. ``KeyError`` if the catalogue has no file with that name.

    For an author who writes a name (``service.json``). What the service holds is the
    formal of the file, and the formal is what a reader compares."""
    rels = [rel for rel in descriptor_file.files()
            if rel.startswith("protocols/") and rel.rsplit("/", 1)[-1] == f"{name}.descriptor"]
    if len(rels) != 1:
        raise KeyError(name)
    return _descriptor(*_layer_from_file(rels[0]), prose=False)


def transport_descriptor(tag: str = "tcp", *, prose: bool = False):
    """The protocol of the root of a tree for the transport ``tag`` (``tcp``, onion).

    A transport that this node does not know gives a descriptor with its tag only: a
    reader that does not know it ignores that root.
    """
    try:
        tags, description, parts = transport_component(tag)
    except ValueError:
        return celaut_pb2.Descriptor(tags=[tag])
    return _descriptor(tags, description, parts, prose=prose)
