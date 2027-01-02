"""Peers that the Ergo reputation contract locates (issues #494 and #732).

A node that publishes its reputation proof writes one box ``celaut-node-locator`` for each
global address of its gateway (``transaction.py``, ``locator.py``). The object of the box is
the key that signs the ``Peer`` of the node, and the content is one address: the ip, the
path of layers and the port. Any publisher can write the locator of any node, so a locator
is not a proof of anything: it says where to look. This module reads the locators and does
what the type says to a reader: it connects to the address, asks ``GetPeerInfo``, and
accepts the ``Peer`` only if its signer is the object of the box and its signature
verifies. A false locator costs one try and stops no other.

What it returns is a *claim*. The ``Peer`` is returned as the node signed it, and the
caller registers it through ``manager.add_peer_instance``, which verifies the signature
again. Before it connects, this module skips what it cannot use or what costs for nothing:

* a box that is not at the reputation contract, is not positive (a negative locator says
  that the publisher did not get the ``Peer`` there), or has a content that is not a
  locator;
* an address that is not global (``src/utils/peer_address.py``), or a path of layers that
  this node does not speak;
* a node that the caller already has (``exclude``, and its own key);
* a proof with less than ``ledgers.ergo.reputation.DISCOVERY_MIN_LOCKED_ERG`` in its boxes at
  the contract (:func:`min_locked_nanoerg`). Minting a proof costs nothing, so the ERG that
  cannot be taken out of it is the cost of a fake locator. All of that ERG counts, also the
  ERG of the reserve box: a node with no opinion about a peer has all its ERG there. The
  share behind the opinions (``ProofStanding.burned_nanoerg``) is for the weight of an
  opinion, and is not used here.

**A proof gives a limited number of locators** (:data:`MAX_LOCATORS_PER_PROOF`, the ones with
the most weight), so one proof cannot fill every slot of a new node. The nodes found are
tried in a random order: with a fixed order, every new node would pick the same peers.

**A copy does not hide the original.** A key is kept with every locator of every proof, and
it is taken when one of them passes the filter of ERG and gives its ``Peer``.

Explorer reads, and one connection for each try. Every request has the deadline of
``ledger_http`` (30 s). The read of the certificate of a node has the timeout of its routing
backend, and each call to it has a timeout of :data:`RPC_TIMEOUT_SECONDS`; each is cut to the
time that stays of ``deadline``. The read of the boxes, if it has a locator, keeps a part of
the time for the tries: :data:`RPC_TIMEOUT_SECONDS`, or half of the time of the run if that is
less. So boxes that are not locators cannot use all the time.
"""
import random
import time
from decimal import Decimal, InvalidOperation
from typing import Callable, Dict, FrozenSet, List, Optional, Tuple

from protos import celaut_pb2
from src.manager.ledger_discovery import RPC_TIMEOUT_SECONDS
from src.reputation_system.contracts.ergo import locator as locators
from src.reputation_system.contracts.ergo import opinion_types
from src.reputation_system.contracts.ergo.opinions import _opinion_boxes
from src.reputation_system.contracts.ergo.proof_box import ProofBox, object_key, parse_proof_box
from src.reputation_system.contracts.ergo.utils import explorer_api_url, proof_standing
from src.reputation_system.envs import REPUTATION_PROOF_ERGO_TREE
from src.utils.config import ConfigManager
from src.utils.logger import LOGGER as logger
from src.utils.peer_address import acceptable_address, address_to_connect

NANOERG_PER_ERG = 10 ** 9
DEFAULT_MIN_LOCKED_ERG = "0.1"
MIN_LOCKED_KEY = "ledgers.ergo.reputation.DISCOVERY_MIN_LOCKED_ERG"

#: The most locators that one proof gives: the ones with the most weight. One proof cannot
#: fill every slot of a new node.
MAX_LOCATORS_PER_PROOF = 3

def min_locked_nanoerg() -> int:
    """The minimum ERG locked in a proof, in nanoERG. A bad value gives the default."""
    raw = ConfigManager().get(MIN_LOCKED_KEY, DEFAULT_MIN_LOCKED_ERG)
    try:
        value = Decimal(str(raw).strip())
        if not value.is_finite() or value < 0:
            raise InvalidOperation
    except (InvalidOperation, ValueError):
        logger(f"{MIN_LOCKED_KEY} is {raw!r}, not a number of ERG; using {DEFAULT_MIN_LOCKED_ERG}.")
        value = Decimal(DEFAULT_MIN_LOCKED_ERG)
    return int(value * NANOERG_PER_ERG)


def locator_of_box(box: dict) -> Optional[Tuple[ProofBox, locators.Locator]]:
    """``(box, locator)`` when ``box`` is a positive locator that this node can try, else None.

    Not a box that this reader uses: one that is not at the reputation contract, has
    another layout or type, is negative, has its content in mode id (this node has no
    source for the file), has a content that is not a locator, an address that is not
    global, or a path of layers that this node does not speak. Anybody can write a box at
    the contract, so a box that does not pass is skipped and not an error.
    """
    if str(box.get("ergoTree") or "").lower() != REPUTATION_PROOF_ERGO_TREE.lower():
        return None
    parsed = parse_proof_box(box)
    if parsed is None or parsed.type_name != opinion_types.CELAUT_NODE_LOCATOR or not parsed.positive:
        return None
    found = locators.parse(parsed.content)
    if found is None or not acceptable_address(found.ip) or locators.transport_tag(found) is None:
        return None
    return parsed, found


def fetch_peer(
    found: locators.Locator, expected_key: bytes, deadline: Optional[float] = None,
) -> Optional[celaut_pb2.Signed]:
    """The ``Signed`` Peer that the address of ``found`` gives, or None.

    Connects, asks ``GetPeerInfo``, and returns the ``Peer`` only if its signer is the
    object of the locator (``expected_key`` is the key of the object), and the certificate of
    the channel holds that key too, and its signature verifies. Raises when the address
    does not answer: the caller counts it as one try. ``deadline`` is a
    ``time.monotonic()`` value for the lookup of a DNS name, the read of the certificate and
    the calls together. A DNS name is resolved first, and the connection goes to the address
    that was checked (``peer_address.address_to_connect``).
    """
    from src.identity.grpc_transport import channel_and_peer_id
    from src.manager.manager import mint_client_id_on_channel, verified_peer_public_key
    from src.utils.bee_client import BeeClient

    address = address_to_connect(found.ip, deadline)
    if address is None:
        raise ConnectionError("the name does not resolve, or not only to public addresses")
    # The read of the certificate keeps the backend's own timeout, not the 10 s of a call: a
    # first circuit of Tor is slow. The time that stays bounds it.
    time_left = None if deadline is None else deadline - time.monotonic()
    channel, certificate_peer_id = channel_and_peer_id(
        locators.target(found._replace(ip=address)), timeout=time_left)
    try:
        client_id = mint_client_id_on_channel(
            channel, timeout=RPC_TIMEOUT_SECONDS, deadline=deadline)
        timeout = RPC_TIMEOUT_SECONDS
        if deadline is not None:
            timeout = max(0.0, min(timeout, deadline - time.monotonic()))
        signed = BeeClient.get_peer_info(channel, client_id=client_id or "", timeout=timeout)
    finally:
        channel.close()
    if signed is None:
        return None
    signer = verified_peer_public_key(signed)
    if not signer or signer.lower() != certificate_peer_id.lower():
        return None
    try:
        if object_key(bytes.fromhex(signer)) != expected_key:
            return None
    except ValueError:
        return None
    return signed


def well_reputed_peers(
    limit: int,
    deadline: float,
    exclude: FrozenSet[str] = frozenset(),
    accept: Optional[Callable[[celaut_pb2.Peer], bool]] = None,
) -> list:
    """At most ``limit`` signed ``Peer`` claims, found through the locators of the chain.

    ``deadline`` is a ``time.monotonic()`` value. When it passes, the read stops and
    returns the peers that it has. ``exclude`` holds peer ids that the node has already
    (and its own key); a locator of one of them costs no request. ``accept`` is the caller's
    local check of a claim (expiry, addresses): a ``Peer`` that it refuses takes no slot.
    Raises when the explorer cannot be read at all, so the caller can say why: an empty
    list means that the chain has no such peer.
    """
    if limit <= 0:
        return []
    # The time that the read of the boxes keeps for the tries.
    reserve = min(RPC_TIMEOUT_SECONDS, max(0.0, deadline - time.monotonic()) / 2)
    minimum = min_locked_nanoerg()
    api_url = explorer_api_url()
    excluded_keys = set()
    for peer_id in exclude:
        try:
            excluded_keys.add(object_key(bytes.fromhex(peer_id)))
        except ValueError:
            continue

    # The locators of each proof. A box can be twice in a page of the explorer.
    by_proof: Dict[str, Dict[str, Tuple[ProofBox, locators.Locator]]] = {}
    for box in _opinion_boxes(api_url, {"R4": opinion_types.CELAUT_NODE_LOCATOR_R4.hex()}):
        # With no locator yet, the time has no other use: the read goes on.
        if time.monotonic() >= (deadline - reserve if by_proof else deadline):
            logger("Ledger peer discovery: out of time while reading boxes.")
            break
        try:
            found = locator_of_box(box)
            if found is None or found[0].object_key in excluded_keys:
                continue
        except Exception as e:
            logger(f"Ledger peer discovery: skipped a box that cannot be read: {e}")
            continue
        by_proof.setdefault(found[0].proof_id, {})[found[0].box_id] = found

    # Each proof gives its heaviest locators, and no more.
    by_key: Dict[bytes, List[Tuple[str, locators.Locator]]] = {}
    taken = 0
    for proof_id, boxes in by_proof.items():
        heaviest = sorted(boxes.values(), key=lambda item: (-item[0].amount, item[0].box_id))
        for parsed, found in heaviest[:MAX_LOCATORS_PER_PROOF]:
            by_key.setdefault(parsed.object_key, []).append((proof_id, found))
            taken += 1

    keys = list(by_key)
    random.shuffle(keys)
    chosen: List[celaut_pb2.Signed] = []
    standings: Dict[str, int] = {}
    tries = 0
    for key in keys:
        if len(chosen) >= limit or time.monotonic() >= deadline:
            break
        claims = list(by_key[key])
        random.shuffle(claims)
        for proof_id, found in claims:
            if time.monotonic() >= deadline:
                logger("Ledger peer discovery: out of time while reading proofs.")
                break
            if proof_id not in standings:
                try:
                    standings[proof_id] = proof_standing(
                        api_url, proof_id, deadline=deadline
                    ).contract_nanoerg
                except Exception as e:
                    logger(f"Could not read the ERG locked in proof {proof_id}: {e}")
                    standings[proof_id] = -1
            if standings[proof_id] < minimum:
                continue
            tries += 1
            try:
                peer = fetch_peer(found, key, deadline=deadline)
            except Exception as e:
                # A false or an old locator: one try, and the next one goes on.
                logger(f"Ledger peer discovery: no Peer at {found.ip}:{found.port}: {e}")
                continue
            if peer is None:
                logger(f"Ledger peer discovery: the address {found.ip}:{found.port} gave "
                       "no Peer signed by the object of its locator.")
                continue
            if accept is not None and not accept(peer):
                continue
            chosen.append(peer)
            break
    logger(
        f"Ledger peer discovery: {taken} locator(s) of {len(by_key)} node(s) in "
        f"{len(by_proof)} proof(s), {tries} tried, {len(chosen)} peer(s) found with at least "
        f"{minimum} nanoERG locked."
    )
    return chosen
