"""The box of a claim about a pair of descriptors (``descriptor-synonym`` and
``descriptor-subset``) on the Ergo reputation contract (#791).

The two descriptors of the object are references into the bibliography of a ``Signed``
``ReputationProof``, so a box cannot hold them. R5 holds the digest of that ``Signed``, in
mode digest (the second Boolean of R6 is true), and R9 is empty. The reader takes the
object from the one opinion of the type of R4 in the ``Signed``. The amount and the
polarity are the ones of the box. See the protocol of the ledger
(``contract/descriptors/contracts/reputation/ergo-reputation-proof.descriptor``).

The node has no way to get a ``Signed`` by its digest. A reader of this node only has the
proofs that it keeps (one for each peer, the newest one) and the ``Signed`` of the claims
that it published itself. A writer of a box must keep the ``Signed`` and make it available:
this node keeps it (``claim_publication``), but no peer can ask for it yet.
"""
import hashlib
from typing import AbstractSet, Dict, NamedTuple, Optional, Sequence, Set, Tuple

from protos import celaut_pb2
from src.reputation_system import offchain_proof
from src.reputation_system.contracts.ergo import opinion_types
from src.reputation_system.contracts.ergo.proof_box import ProofBox, parse_proof_box
from src.reputation_system.envs import REPUTATION_PROOF_ERGO_TREE
from src.utils import formal_parts
from src.utils.formal_parts import FormalPartsError


class Claim(NamedTuple):
    """A claim box that a submission writes."""

    type_name: str
    #: The digest of the ``Signed``, as base 16 text (``proof_object``).
    digest: str
    #: The tokens of the proof in the box: the weight of the claim.
    amount: int
    positive: bool
    #: The digests of earlier claims of this node about the same pair: their boxes are spent.
    replaces: AbstractSet[str] = frozenset()


def signed_digest(signed: celaut_pb2.Signed) -> bytes:
    """The digest of ``signed``: blake2b-256 of the serialized ``Signed`` with its ``body``
    and its ``signature`` only. The bytes that carried the message do not change it."""
    data = celaut_pb2.Signed(body=signed.body, signature=signed.signature).SerializeToString()
    return hashlib.blake2b(data, digest_size=opinion_types.SIGNED_DIGEST_BYTES).digest()


def claim_of(kept: offchain_proof.Kept, type_name: str,
             memo: Optional[dict] = None) -> Optional[Tuple[str, str]]:
    """The local hashes of the two descriptors that a box of the type ``type_name`` with the
    digest of the ``Signed`` of ``kept`` is about, or None.

    The ``Signed`` must have exactly one opinion of that type, with an object that follows
    the rule (``offchain_proof.claim_object``). The box does not say which opinion, so
    with two or more it is about none. ``memo`` is the one of ``claim_object``.
    """
    if type_name not in opinion_types.PAIR_OBJECT_TYPES:
        return None
    opinions = [o for o in kept.opinions if kept.type_name(o) == type_name]
    if len(opinions) != 1:
        return None
    try:
        formal_parts.validate([], kept.bibliography)
    except FormalPartsError:
        return None
    return offchain_proof.claim_object(opinions[0].object, kept.bibliography, memo)


def proof_object(signed: celaut_pb2.Signed, type_name: str) -> dict:
    """The ``transaction.ProofObject`` of the box of the claim of the type ``type_name`` in
    ``signed``. It raises ValueError if the signature does not verify, or if the box would
    have no object (:func:`claim_of`)."""
    kept = offchain_proof.read(signed, verify=True)
    if kept is None:
        raise ValueError("Not a Signed ReputationProof that verifies")
    if claim_of(kept, type_name) is None:
        raise ValueError(f"The Signed needs exactly one readable opinion of {type_name!r}")
    return {"type": type_name, "value": signed_digest(signed).hex()}


def kept_claims(local: Optional[Set[str]] = None) -> Dict[Tuple[bytes, str], Tuple[str, str]]:
    """``{(digest of the Signed, type): (first, second)}`` for the claims that name a
    descriptor of ``local``, in the proofs that this node keeps and in the claims that it
    published. ``None`` reads the catalogue, and only if a message has a claim."""
    from src.database.sql_connection import SQLConnection

    def messages():
        sql = SQLConnection()
        for row in sql.get_offchain_proofs():
            yield row["proof"]
        yield from sql.get_claim_signeds()

    found: Dict[Tuple[bytes, str], Tuple[str, str]] = {}
    for data in messages():
        kept = offchain_proof.read(data, verify=False)  # verified when it was kept
        if kept is None:
            continue
        memo: dict = {}
        for type_name in sorted(opinion_types.PAIR_OBJECT_TYPES):
            pair = claim_of(kept, type_name, memo)
            if pair is None:
                continue
            if local is None:
                local = offchain_proof.local_formal_ids()
            if pair[0] in local or pair[1] in local:
                found[(signed_digest(kept.signed), type_name)] = pair
    return found


def kept_in_proof(boxes: Sequence[ProofBox],
                  claims: Sequence[Claim] = ()) -> Tuple[Set[str], int]:
    """The ids of the claim boxes that stay, and the tokens that they hold.

    ``boxes`` are the unspent boxes of the proof of this node. A submission does not spend
    a claim box: the node cannot write it again from its scores, so a claim would be lost.
    A box that one of ``claims`` replaces is spent. A locked box stays: the contract keeps
    its registers.
    """
    replaced = {(claim.type_name, digest) for claim in claims for digest in claim.replaces}
    stay = [box for box in boxes
            if box.type_name in opinion_types.PAIR_OBJECT_TYPES
            and (box.locked or (box.type_name, box.object.hex()) not in replaced)]
    return {box.box_id for box in stay}, sum(box.amount for box in stay)


def is_box_of(box: dict, type_name: str, digest: bytes) -> bool:
    """True if ``box`` is an opinion of the type ``type_name`` about the ``Signed`` with the
    digest ``digest``, with an empty R9 in mode inline. The reader checks this even when
    the explorer has filtered."""
    tree = box.get("ergoTree") if isinstance(box, dict) else None
    if tree is not None and (not isinstance(tree, str)
                             or tree.lower() != REPUTATION_PROOF_ERGO_TREE.lower()):
        return False
    parsed = parse_proof_box(box)
    return (parsed is not None and parsed.type_name == type_name
            and parsed.object_by_digest and parsed.object == digest
            and not parsed.by_id and not parsed.r9)
