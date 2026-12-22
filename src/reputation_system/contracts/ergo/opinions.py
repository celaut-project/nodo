"""Every opinion the Ergo chain holds about one node.

Every proof in the ecosystem lives on one reputation contract, so "what does the
network think of this node" is a filter over that contract: a box is an opinion about us
when R4 is the digest of the formal of the type ``celaut-node`` and R5 is the bytes of our
identity public key -- the same two registers ``transaction.__create_reputation_proof_tx``
writes when *we* publish an opinion about somebody else.

The explorer applies that filter itself, so the usual case is one request rather than a
page per hundred boxes on a contract that grows with the whole ecosystem. Scanning the
contract address remains as a fallback, because the search needs a derived template
hash and the endpoint has changed shape before -- see :func:`_opinion_boxes`.

What the box stakes is read against the supply the publishing proof has actually
assigned to opinions -- everything it holds except the reserve in its self-pointing box
-- because a share is the only comparable quantity and the reserve is not a judgement
about anything. See :func:`proof_standing` for why the minted supply is the wrong
denominator, and the module docstring of :mod:`src.reputation_system.opinions` for what
that costs when it is used.

Explorer reads only -- no wallet, no JVM, no transaction. It answers the same question
for any node id, ours or a peer's, since nothing here depends on holding a key.
"""

from typing import Dict, Iterator, List, NamedTuple, Optional, Set

import requests
from src.routing import ledger_http

from src.reputation_system.contracts.ergo import opinion_types
from src.reputation_system.contracts.ergo.proof_box import ProofBox, object_key, parse_proof_box
from src.reputation_system.contracts.ergo.utils import (
    ProofStanding,
    ergo_tree_template_hash,
    explorer_api_url,
    iter_unspent_boxes_by_address,
    iter_unspent_boxes_by_registers,
    proof_standing,
)
from src.reputation_system.envs import (
    LEDGER,
    REPUTATION_PROOF_ADDRESS,
    REPUTATION_PROOF_ERGO_TREE,
)
from src.reputation_system.opinions import Opinion
from src.utils.logger import LOGGER as logger
from src.utils.short_key import short_key

# The reputation contract holds every proof anyone has ever published, and we want the
# handful of boxes that name one node. Deliberately larger than the 2000 the ownership
# lookup settles for: that one breaks on its first match, this one has to see them all,
# and a node missing from its own reputation page because the scan stopped early is a
# wrong answer rather than a slow one. It is the *fallback* that needs the headroom;
# the filtered search returns a box or two.
MAX_BOXES = 20_000
PAGE_SIZE = 100


def _explorer_json(url: str) -> Optional[dict]:
    """``url``'s JSON body, or None with a log line when it cannot be had.

    None rather than an exception because every caller here is enriching an opinion it
    has already found: a proof whose supply or block we cannot read is still an opinion
    published about this node, and dropping it would understate the node's reputation.
    """
    try:
        response = ledger_http.get(url, timeout=30)
    except requests.RequestException as e:
        logger(f"Reputation read failed for {url}: {e}")
        return None
    if response.status_code != 200:
        logger(f"Reputation read failed for {url}: HTTP {response.status_code}")
        return None
    try:
        return response.json()
    except ValueError as e:
        logger(f"Unreadable reputation response from {url}: {e}")
        return None


class _Chain:
    """The explorer lookups an opinion needs, each asked once per distinct id.

    A page of boxes routinely repeats a proof and a block, and both lookups are a
    round-trip; memoising them is what keeps a node with a dozen opinions to a handful
    of requests rather than two per box.
    """

    def __init__(self, api_url: str):
        self.api_url = api_url.rstrip("/")
        self._standings: Dict[str, ProofStanding] = {}
        self._timestamps: Dict[str, Optional[int]] = {}

    def standing(self, token_id: str) -> ProofStanding:
        """What the proof has assigned and burned — the two figures a share needs.

        One request per proof for both, and zeros when it cannot be read: an opinion
        whose denominator is unknown reports a zero share rather than a share invented
        from a guessed denominator, and no sacrifice rather than one it may not have
        made. Both err towards understating the proof.
        """
        if token_id not in self._standings:
            try:
                self._standings[token_id] = proof_standing(self.api_url, token_id)
            except Exception as e:
                logger(f"Could not read what proof {token_id} has assigned: {e}")
                self._standings[token_id] = ProofStanding(0, 0, 0)
        return self._standings[token_id]

    def block_time(self, block_id: str) -> Optional[int]:
        """When the block carrying a box was mined, in unix **seconds**.

        The explorer reports header timestamps in milliseconds; they are divided down
        here so every date in this module is in the one unit.
        """
        if block_id not in self._timestamps:
            payload = _explorer_json(f"{self.api_url}/api/v1/blocks/{block_id}") or {}
            header = (payload.get("block") or {}).get("header") or {}
            millis = header.get("timestamp")
            self._timestamps[block_id] = int(millis) // 1000 if millis else None
        return self._timestamps[block_id]


def _opinion_box_about(box: dict, node_id: str) -> Optional[ProofBox]:
    """``box`` as a :class:`ProofBox` when it is an opinion of the type ``celaut-node``
    addressed to ``node_id``, else None.

    Applied even when the explorer has already filtered, because what it filters on is
    weaker than what we need. A search is keyed by the ErgoTree *template*, which
    constant segregation makes shared by every contract with the same code and different
    constants: a search can return a box on such a look-alike tree. A box like that is
    invisible to every other reader of the chain, so counting it would credit this node
    with reputation nobody else can see.

    Not an opinion: a box that does not follow the layout of the contract (R6 as one Boolean, or a
    register that is missing), a box of another type or of an R4 that nodo does not know, a box about
    another object, and the reserve of a proof.
    """
    ergo_tree = box.get("ergoTree")
    if ergo_tree is not None and (
        not isinstance(ergo_tree, str) or ergo_tree.lower() != REPUTATION_PROOF_ERGO_TREE.lower()
    ):
        return None
    try:
        wanted = bytes.fromhex(node_id)
    except ValueError:
        return None
    parsed = parse_proof_box(box)
    if parsed is None or parsed.type_name != opinion_types.CELAUT_NODE:
        return None
    # One object has one key in the two modes of R5: the object, or its digest.
    if parsed.object_key != object_key(wanted):
        return None
    # A box that points at its own token id is the proof's reserve -- how it declares
    # itself and parks the supply it has not assigned to anything (see `proof_standing`).
    # It is not an opinion about a node, and counting it as one would read a proof's own
    # unspent supply as reputation held on somebody.
    if parsed.is_reserve:
        return None
    return parsed


def _is_opinion_about(box: dict, node_id: str) -> bool:
    """Whether ``box`` is an opinion of the type ``celaut-node`` addressed to ``node_id``."""
    return _opinion_box_about(box, node_id) is not None


def _opinion(box: dict, chain: _Chain) -> Optional[Opinion]:
    """``box`` as an :class:`Opinion`, or None when it is not one.

    Two ways not to be: no reputation token, so there is no stake, and no polarity in
    R8, so there is no direction (or any other register of the contract that is missing).
    Either way the box is on the contract and addressed to this node but says nothing
    countable, and a report that guessed at the missing half would be reporting a stake
    nobody took.

    In mode id, R9 holds only the digest of the content. Nodo has no source to get the
    file by its digest, so the content is unknown (None). The opinion still counts.
    """
    parsed = parse_proof_box(box)
    if parsed is None:
        logger(f"Reputation box {box.get('boxId')} does not follow the layout of the contract; skipped.")
        return None

    block_id = box.get("blockId")
    standing = chain.standing(parsed.proof_id)
    return Opinion(
        ledger=LEDGER,
        proof_id=parsed.proof_id,
        owner=parsed.owner.hex(),
        amount=parsed.amount,
        assigned_amount=standing.assigned_amount,
        positive=parsed.positive,
        published_at=chain.block_time(block_id) if block_id else None,
        box_id=parsed.box_id,
        burned_nanoerg=standing.burned_nanoerg,
        content=parsed.content,
    )


def _opinion_boxes(api_url: str, registers: Dict[str, str]) -> Iterator[dict]:
    """The boxes worth looking at, filtered by the explorer wherever it can be.

    The register-filtered search turns the whole reputation contract into the one or two
    boxes that name this node, which is the difference between one request and a page
    per hundred boxes on a contract shared by every proof in the ecosystem.

    It is a fast path and not the only path. It needs the contract's ErgoTree *template*
    hash, derived from the ErgoTree of the descriptor, so it stops being available if that tree ever
    gains a constant type :func:`ergo_tree_template` cannot measure; and the endpoint's
    own contract has moved before -- an omitted ``ergoTreeTemplateHash`` used to be
    accepted and is now rejected outright. Neither may be allowed to turn into "no
    opinions", which is why a search that cannot be used at all falls back to scanning
    the contract address, and both paths run through the same client-side filter.

    The fallback is only ever taken *before the first box is emitted*. Once the search
    has handed anything back, a failure part-way through is raised: restarting on the
    address scan would re-emit what has already been yielded, and the caller adds these
    up, so the node's own reputation would come out inflated. Half an answer has to
    read as an error, never as a figure.
    """
    emitted = False
    try:
        template_hash = ergo_tree_template_hash(REPUTATION_PROOF_ERGO_TREE)
        for box in iter_unspent_boxes_by_registers(
            api_url, template_hash, registers, page_size=PAGE_SIZE, max_boxes=MAX_BOXES
        ):
            emitted = True
            yield box
        return
    except Exception as e:
        if emitted:
            raise
        logger(f"Register-filtered reputation search unavailable ({e}); scanning the contract.")

    yield from iter_unspent_boxes_by_address(
        api_url, REPUTATION_PROOF_ADDRESS, page_size=PAGE_SIZE, max_boxes=MAX_BOXES
    )


def opinions_about(node_id: str) -> List[Opinion]:
    """Every unspent opinion on the Ergo chain addressed to ``node_id``.

    Raises when the explorer cannot be reached: an empty list means "the network holds
    no opinion about this node", and a failed read must not be able to say that.
    """
    if not node_id:
        raise ValueError("No node id to look up reputation for.")

    try:
        object_bytes = bytes.fromhex(node_id)
    except ValueError:
        # R5 holds the bytes of a public key: an id that is not base 16 text is the
        # object of no box.
        logger(f"{node_id!r} is not the base 16 text of a public key; no opinion is about it.")
        return []

    # Rendered values -- the raw payload hex, no type tag. The endpoint matches those
    # and returns nothing at all for a serialized `0e…` value, so writing the filter
    # the other way would read as "nobody has an opinion about this node".
    # An object has two forms in R5: the object (mode raw) and its digest (mode digest).
    # One search asks for each form. `_is_opinion_about` checks the mode of each box.
    forms = [object_bytes, object_key(object_bytes)]

    chain = _Chain(explorer_api_url())
    # The explorer can return one box twice, for example when a page shifts while boxes
    # are spent. One box is one opinion, so a repeated box id is skipped.
    seen_boxes = set()
    opinions = []
    for form in forms:
        registers = {
            "R4": opinion_types.CELAUT_NODE_R4.hex(),
            "R5": form.hex(),
        }
        for box in _opinion_boxes(chain.api_url, registers):
            box_id = box.get("boxId") if isinstance(box, dict) else None
            if box_id:
                if box_id in seen_boxes:
                    continue
                seen_boxes.add(box_id)
            if not _is_opinion_about(box, node_id):
                continue
            opinion = _opinion(box, chain)
            if opinion:
                opinions.append(opinion)
    logger(f"Found {len(opinions)} on-chain opinions about {short_key(node_id)}.")
    return opinions


class ClaimBox(NamedTuple):
    """One on-chain opinion about a pair of descriptor ids (#758).

    ``first`` and ``second`` are the two ids of R5, in the order of the object. For a
    subset, ``first`` is the id of the subset. ``opinion`` holds the weight inputs.
    """
    type_name: str
    first: str
    second: str
    opinion: Opinion


def _claim_box(box: dict, local: Set[str]) -> Optional[tuple]:
    """``(type name, first id, second id, ProofBox)`` when ``box`` is a claim that names
    a local formal, else None.

    The same filters as :func:`_opinion_box_about` apply: the ErgoTree of the contract,
    the layout of the contract, and no reserve box. A box in mode digest holds only the
    digest of the pair, so the node cannot read the ids and skips the box.
    """
    from src.reputation_system.offchain_proof import claim_object

    ergo_tree = box.get("ergoTree")
    if ergo_tree is not None and (
        not isinstance(ergo_tree, str) or ergo_tree.lower() != REPUTATION_PROOF_ERGO_TREE.lower()
    ):
        return None
    parsed = parse_proof_box(box)
    if parsed is None or parsed.type_name not in opinion_types.PAIR_OBJECT_TYPES:
        return None
    if parsed.is_reserve or parsed.object_by_digest:
        return None
    pair = claim_object(parsed.object, parsed.type_name)
    if pair is None or (pair[0] not in local and pair[1] not in local):
        return None
    return parsed.type_name, pair[0], pair[1], parsed


def claims_opinions(local: Optional[Set[str]] = None) -> List[ClaimBox]:
    """Every unspent opinion on the Ergo chain about a pair of ids, with a local formal.

    ``opinions_about`` cannot find these boxes: it searches R4 and R5 together, and the
    node knows only one of the two ids of R5. This search asks for R4 only, once for each
    type of claim, then reads R5 of each box. The search is bounded by ``MAX_BOXES``.

    A box in mode id holds only the digest of the content (R9). The node has no
    derivation to check, so the opinion is a declared claim. The reader gives it the
    same weight as any other.

    ``local`` is the set of the ids of the local formals. ``None`` reads the catalogue.
    Raises when the explorer cannot be reached. An empty list must mean "no claim", and
    a failed read must not say that.
    """
    if local is None:
        from src.reputation_system.offchain_proof import local_formal_ids

        local = local_formal_ids()
    if not local:
        return []

    chain = _Chain(explorer_api_url())
    seen_boxes = set()
    found: List[ClaimBox] = []
    for type_name in sorted(opinion_types.PAIR_OBJECT_TYPES):
        registers = {"R4": opinion_types.r4_of(type_name).hex()}
        for box in _opinion_boxes(chain.api_url, registers):
            if not isinstance(box, dict):
                continue
            box_id = box.get("boxId")
            if box_id:
                if box_id in seen_boxes:
                    continue
                seen_boxes.add(box_id)
            read = _claim_box(box, local)
            if read is None or read[0] != type_name:
                continue
            opinion = _opinion(box, chain)
            if opinion:
                found.append(ClaimBox(read[0], read[1], read[2], opinion))
    logger(f"Found {len(found)} on-chain claim opinions about local formals.")
    return found
