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

import random
from typing import Dict, Iterator, List, NamedTuple, Optional, Sequence, Set, Tuple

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
    """One on-chain opinion about a pair of descriptors (#758).

    ``first`` and ``second`` are the local hashes of the two. For a subset, ``first`` is
    the one of the subset. ``opinion`` holds the weight inputs.
    """
    type_name: str
    first: str
    second: str
    opinion: Opinion


def _claim_boxes(api_url: str) -> List[Tuple[bytes, str, dict, ProofBox]]:
    """``(digest, type name, box, parsed box)`` for each claim box on the chain."""
    from src.reputation_system.contracts.ergo import claim_box

    seen_boxes = set()
    found = []
    for type_name in sorted(opinion_types.PAIR_OBJECT_TYPES):
        registers = {"R4": opinion_types.r4_of(type_name).hex()}
        for box in _opinion_boxes(api_url, registers):
            parsed = parse_proof_box(box)
            if parsed is None or not claim_box.is_box_of(box, type_name, parsed.object):
                continue
            if parsed.box_id:
                if parsed.box_id in seen_boxes:
                    continue
                seen_boxes.add(parsed.box_id)
            found.append((parsed.object, type_name, box, parsed))
    return found


def _box_credibility(boxes: Sequence[Tuple[bytes, str, dict, ProofBox]]
                     ) -> Dict[bytes, float]:
    """For each digest of ``boxes``, the most credibility of the proofs that hold it. The
    credibility is the one that the node stored for the peers (``onchain_indexer.refresh``).
    """
    from src.database.sql_connection import SQLConnection

    credibility: Dict[str, float] = {}
    for row in SQLConnection().get_onchain_opinions():
        credibility[row["proof_id"]] = max(
            credibility.get(row["proof_id"], 0.0), float(row["credibility"] or 0.0))
    best: Dict[bytes, float] = {}
    for digest, _type_name, _box, parsed in boxes:
        best[digest] = max(credibility.get(parsed.proof_id, 0.0), best.get(digest, 0.0))
    return best


def _wanted(boxes: Sequence[Tuple[bytes, str, dict, ProofBox]],
            held: Set[Tuple[bytes, str]],
            credibility: Dict[bytes, float]) -> List[Tuple[bytes, str]]:
    """The claims of ``boxes`` that this node must get from a peer, the most important
    first: the ones of most credibility, in a random order when equal.

    A claim whose publishers all have no credibility has no weight
    (``onchain_credit.claim_weights``), so the node does not ask for it.
    """
    found = {(digest, type_name) for digest, type_name, *_ in boxes
             if credibility.get(digest, 0.0) > 0 and (digest, type_name) not in held}
    return sorted(found, key=lambda key: (-credibility[key[0]], random.random()))


def claims_opinions(local: Optional[Set[str]] = None) -> List[ClaimBox]:
    """The opinions on Ergo about a pair of descriptors, for the claims whose ``Signed``
    this node has.

    R5 of such a box is the digest of the ``Signed`` that holds the opinion, and the two
    descriptors are in that ``Signed`` (``claim_box``). The node reads the claim boxes. It
    asks its peers for the ``Signed`` that it does not hold (``claim_fetch``), within the
    limits there. A box of a ``Signed`` that it does not get has no weight.

    ``local`` is the set of local hashes of the catalogue; a claim that names none of them
    is left out. ``None`` reads the catalogue. Raises when the explorer cannot be reached.
    """
    from src.database.sql_connection import SQLConnection
    from src.reputation_system import claim_fetch, offchain_proof
    from src.reputation_system.contracts.ergo import claim_box

    boxes = _claim_boxes(explorer_api_url())
    credibility = _box_credibility(boxes)
    sql = SQLConnection()
    # A Signed that the node got stays only while a box holds its digest.
    sql.delete_fetched_claims_except({digest.hex() for digest, *_ in boxes})
    sql.set_fetched_claim_credibility({d.hex(): value for d, value in credibility.items()})
    held = claim_box.held_claims()
    if claim_fetch.fetch(_wanted(boxes, set(held), credibility), credibility):
        held = claim_box.held_claims()
    if not held or not boxes:
        return []
    if local is None:
        local = offchain_proof.local_formal_ids()
    chain = _Chain(explorer_api_url())
    found = []
    for digest, type_name, box, _parsed in boxes:
        pair = held.get((digest, type_name))
        if pair is None or not (pair[0] in local or pair[1] in local):
            continue
        first, second = pair
        if type_name == opinion_types.DESCRIPTOR_SYNONYM:
            first, second = sorted((first, second))     # the order does not matter
        opinion = _opinion(box, chain)
        if opinion:
            found.append(ClaimBox(type_name, first, second, opinion))
    return found
