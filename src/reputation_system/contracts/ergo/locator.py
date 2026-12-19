"""The boxes of the opinion type ``celaut-node-locator`` on the Ergo reputation contract
(issue #732).

A locator says where a reader can get the signed ``Peer`` of a node. The type is in
``contract/descriptors/opinion_types/celaut-node-locator.descriptor``:

* The object (R5) is the bytes of ``Signed.Body.signer`` of the ``Peer``. A big key goes in
  mode digest: :func:`proof_box.ProofBox.object_key` is the same in the two modes.
* The content (R9) is one address, as three lines ``key=value`` sorted by the bytes of the
  key, separated by one byte 10, with no byte 10 at the end: ``ip``, ``path``, ``port``.
  ``path`` is the ids of the layers of the address, from the transport to the layer of the
  gateway, as ``<type>:<digest>`` in lowercase base 16 text, separated by commas.
* One box holds one address.

This module has the code of both sides that does not need the chain: the content of a
locator (:func:`encode`, :func:`parse`), the locators of this node (:func:`own_contents`),
the transport that a reader needs to try one (:func:`transport_tag`), and the two pure
rules of the publisher (:func:`plan`, :func:`fit_amounts`). The transaction is in
``transaction.py``, and the reader is in ``peers.py``.
"""
import functools
import re
from typing import List, NamedTuple, Optional, Sequence, Tuple

from protos import celaut_pb2
from src.identity import transport_stack
from src.reputation_system.contracts.ergo import opinion_types
from src.reputation_system.contracts.ergo.proof_box import ProofBox
from src.utils import descriptor_file, integer_text
from src.utils.logger import LOGGER as logger
from src.utils.peer_address import acceptable_address

#: The key of the setting that selects if the node publishes its locators.
PUBLISH_KEY = "general_flags.SUBMIT_NETWORK_ADDRESS_TO_REPUTATION_PROOF"

#: The weight of a locator, in tokens of the proof. A box needs at least one token, and a
#: locator is not an opinion with a weight, so it has the least that the contract allows.
LOCATOR_TOKENS = 1

_KEYS = ("ip", "path", "port")
_ID = re.compile(r"[0-9a-f]{64}:[0-9a-f]{64}")
# The longest host name (253) with a margin. A longer text is not an address.
_MAX_HOST_CHARS = 255
_MAX_PORT = 65535


class Locator(NamedTuple):
    """One address: the ip or the host name, the ids of its layers, and the port."""

    ip: str
    path: Tuple[str, ...]
    port: int


def encode(locator: Locator) -> bytes:
    """The content (R9) of the locator: the three lines, sorted by key."""
    return "\n".join((
        f"ip={locator.ip}",
        f"path={','.join(locator.path)}",
        f"port={locator.port}",
    )).encode("utf-8")


def parse(content: Optional[bytes]) -> Optional[Locator]:
    """The locator that ``content`` holds, or None if it is not exactly one.

    Anybody can write a box at the contract, so this is strict: the three keys in their
    order, a port of 1 to 65535 in base 10 with no leading zero, and a path of ids. The
    content must be the one that :func:`encode` writes for what it holds.
    """
    if content is None:
        return None
    try:
        text = bytes(content).decode("utf-8")
    except UnicodeDecodeError:
        return None
    lines = text.split("\n")
    if len(lines) != len(_KEYS):
        return None
    values = []
    for key, line in zip(_KEYS, lines):
        head, separator, value = line.partition("=")
        if head != key or not separator:
            return None
        values.append(value)
    ip, path_text, port_text = values
    if not ip or len(ip) > _MAX_HOST_CHARS or any(c.isspace() or ord(c) < 32 for c in ip):
        return None
    path = tuple(path_text.split(","))
    if not 0 < len(path) <= transport_stack.MAX_PATH_LAYERS or not all(_ID.fullmatch(i) for i in path):
        return None
    port = integer_text.integer_of(port_text)
    if port is None or not 0 < port <= _MAX_PORT:
        return None
    locator = Locator(ip, path, port)
    return locator if encode(locator) == bytes(content) else None


# ----- the ids of the layers -------------------------------------------------------------

def layer_id(protocol) -> str:
    """The id of the descriptor of a layer: ``<type>:<digest>`` of its formal."""
    return descriptor_file.formal_id(descriptor_file.formal_text(protocol))


@functools.lru_cache(maxsize=None)
def _path_of_transport(tag: str) -> Tuple[str, ...]:
    uri = celaut_pb2.Uri()
    transport_stack.declare_transport_stack(uri, prose=False, tag=tag)
    paths = transport_stack.layer_paths(uri.protocol)
    return tuple(layer_id(protocol) for protocol in paths[0])


def path_for_host(host: str) -> Tuple[str, ...]:
    """The path of layers that this node speaks at ``host``: its transport, then ``tls``,
    ``http2``, ``grpc``, ``bee-rpc`` and ``celaut-gateway``."""
    return _path_of_transport(_tag_of_host(host))


def _tag_of_host(host: str) -> str:
    from src.routing.tor import is_onion_host

    return transport_stack.ONION_V3_TAG if is_onion_host(host) else "tcp"


def transport_tag(locator: Locator) -> Optional[str]:
    """The transport (``tcp`` or ``tor-onion-v3``) with which a reader tries ``locator``,
    or None if the path is not the stack that this node speaks at that host. A reader
    that does not speak the path does not try the address."""
    tag = _tag_of_host(locator.ip)
    return tag if locator.path == _path_of_transport(tag) else None


def target(locator: Locator) -> str:
    """The ``host:port`` of the gRPC channel of the locator (``[host]:port`` for IPv6)."""
    return f"[{locator.ip}]:{locator.port}" if ":" in locator.ip else f"{locator.ip}:{locator.port}"


# ----- the locators of this node ---------------------------------------------------------

def locators_of_uris(uris) -> List[Locator]:
    """The locators of the addresses ``uris``, with no repeat. An address that is not
    global is left out (the reader refuses it), and so is one with a bad port."""
    out: List[Locator] = []
    for uri in uris:
        host = str(uri.ip or "").strip()
        if not acceptable_address(host) or not 0 < int(uri.port) <= _MAX_PORT:
            continue
        locator = Locator(host, path_for_host(host), int(uri.port))
        if locator not in out:
            out.append(locator)
    return out


def own_contents(uris=None) -> List[bytes]:
    """The content of the locator of each global address of this node's gateway.

    ``uris`` is the list of addresses (``src/gateway/utils.py``) unless given. A locator
    that does not fit in R9 (``MAX_INLINE_CONTENT_BYTES``) is left out, and logged. The
    order is the one of the addresses.
    """
    from src.reputation_system.contracts.ergo.transaction import MAX_INLINE_CONTENT_BYTES

    if uris is None:
        from src.gateway.utils import _uris_for_all_interfaces

        uris = _uris_for_all_interfaces()
    out: List[bytes] = []
    for locator in locators_of_uris(uris):
        content = encode(locator)
        if len(content) > MAX_INLINE_CONTENT_BYTES:
            logger(f"The locator of {locator.ip}:{locator.port} has {len(content)} bytes, more "
                   f"than {MAX_INLINE_CONTENT_BYTES}: it is not published.")
            continue
        out.append(content)
    return out


# ----- what the publisher writes ---------------------------------------------------------

class Plan(NamedTuple):
    """What a submission does with the locator boxes of the proof."""

    #: The ids of the boxes that stay as they are: the transaction does not spend them.
    keep: Tuple[str, ...]
    #: The ids of the boxes of this node that no longer match an address: they are spent.
    spend: Tuple[str, ...]
    #: The contents of the boxes to write.
    new: Tuple[bytes, ...]
    #: The tokens in the boxes that stay.
    kept_tokens: int


def plan(boxes: Sequence[ProofBox], wanted: Sequence[bytes], owner: bytes,
         object_key: bytes, publish: bool) -> Plan:
    """Which locator boxes of the proof stay, which are spent, and which are written.

    ``boxes`` are the unspent boxes of the proof. ``wanted`` are the contents of the
    addresses of the node now. A locator box that is not about this node, or is locked, or
    is not in mode inline, stays: this code does not know what it is for. A box of this node
    that holds a wanted content stays too, so an address that did not change costs no
    transaction input. A box of this node with another content is spent, and a second box
    with the same content is spent. A wanted content with no box is written. When
    ``publish`` is false the node keeps every box and writes none: the old ones are not
    taken back.
    """
    keep: List[ProofBox] = []
    spend: List[ProofBox] = []
    held = set()
    for box in boxes:
        if box.type_name != opinion_types.CELAUT_NODE_LOCATOR:
            continue
        mine = (box.owner == owner and box.object_key == object_key and not box.locked
                and not box.by_id and box.positive)
        if not mine or not publish:
            keep.append(box)
        elif bytes(box.r9) in wanted and bytes(box.r9) not in held:
            held.add(bytes(box.r9))
            keep.append(box)
        else:
            spend.append(box)
    new = tuple(content for content in wanted if content not in held) if publish else ()
    return Plan(
        keep=tuple(box.box_id for box in keep),
        spend=tuple(box.box_id for box in spend),
        new=new,
        kept_tokens=sum(box.amount for box in keep),
    )


def fit_amounts(objects: Sequence[Tuple[Optional[str], float, Optional[bytes]]],
                available: int) -> List[Tuple[Optional[str], int, Optional[bytes]]]:
    """``objects`` with the amounts changed so that their sum (of the absolute values) is
    ``available`` tokens.

    The tokens of the locators come out of the opinions about the peers: the box of the
    node itself keeps its amount, and the peers share what is left in proportion to their
    amounts, each with at least one token and the sign of its amount. With no peer, the
    box of the node itself has all the tokens. Raises ValueError if the tokens are not
    enough for the boxes.
    """
    peers = [i for i, obj in enumerate(objects) if obj[0]]
    selves = [i for i, obj in enumerate(objects) if not obj[0]]
    out = list(objects)
    if not peers:
        first = selves[0]
        return [(objects[first][0], int(available), objects[first][2])]
    own = int(sum(abs(objects[i][1]) for i in selves))
    share = available - own
    if share < len(peers):
        raise ValueError(f"{available} tokens are not enough for {len(peers)} peers and the node itself.")
    weights = [abs(float(objects[i][1])) for i in peers]
    total = sum(weights)
    if total <= 0:
        weights, total = [1.0] * len(peers), float(len(peers))
    raw = [w / total * share for w in weights]
    amounts = [max(1, int(r)) for r in raw]
    surplus = share - sum(amounts)
    by_fraction = sorted(range(len(peers)), key=lambda k: raw[k] - int(raw[k]), reverse=True)
    while surplus > 0:
        for k in by_fraction:
            if surplus <= 0:
                break
            amounts[k] += 1
            surplus -= 1
    while surplus < 0:
        k = max(range(len(peers)), key=lambda j: amounts[j])
        amounts[k] -= 1
        surplus += 1
    for k, i in enumerate(peers):
        sign = -1 if objects[i][1] < 0 else 1
        out[i] = (objects[i][0], sign * amounts[k], objects[i][2])
    return [(o[0], int(o[1]), o[2]) for o in out]
