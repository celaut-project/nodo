"""Publish a claim of synonym or of subset on the ledger (#849).

The box of a claim holds the digest of a ``Signed`` ``ReputationProof`` with that one
opinion (``claim_box``). The node signs it, keeps it, and writes the box with a submission
of its reputation proof. A new claim of the same type about the same pair replaces the box
of the earlier one. A reader gets the ``Signed`` from a peer by its digest (``published``).
"""
import os
import shutil
import time
from typing import Optional

from bee_rpc.client import Dir, generate_random_dir

from protos import celaut_pb2
from src.database.sql_connection import SQLConnection
from src.reputation_system import offchain_proof
from src.reputation_system.contracts.ergo import claim_box, opinion_types
from src.utils.formal_parts import parts_of
from src.utils.hashing import BLAKE2B_ID

#: The names that a person gives to the types.
TYPES = {
    "synonym": opinion_types.DESCRIPTOR_SYNONYM,
    "subset": opinion_types.DESCRIPTOR_SUBSET,
}


def _pair_key(type_name: str, pair: tuple) -> tuple:
    """The order of the two descriptors of a synonym does not matter."""
    return tuple(sorted(pair)) if type_name == opinion_types.DESCRIPTOR_SYNONYM else pair


def _earlier(sql: SQLConnection, type_name: str, pair: tuple) -> frozenset:
    """The digests of the claims of this node of the type ``type_name`` about ``pair``."""
    found = set()
    for data in sql.get_claim_signeds():
        kept = offchain_proof.read(data, verify=False)
        other = None if kept is None else claim_box.claim_of(kept, type_name)
        if other is not None and _pair_key(type_name, other) == _pair_key(type_name, pair):
            found.add(claim_box.signed_digest(kept.signed).hex())
    return frozenset(found)


def published(wanted: celaut_pb2.Hash) -> Optional[Dir]:
    """The object with the digest ``wanted`` that this node publishes, or None.

    Now the one kind of object is the ``Signed`` of a claim of this node. The bytes are the
    ones that the digest is of (``claim_box.signed_bytes``). They are in a file, which is
    alone in its directory: the caller removes the directory.
    """
    if wanted.type != BLAKE2B_ID or len(wanted.value) != opinion_types.SIGNED_DIGEST_BYTES:
        return None
    signed = SQLConnection().get_claim_signed(wanted.value.hex())
    if signed is None:
        return None
    directory = generate_random_dir()
    try:
        path = os.path.join(directory, "object")
        with open(path, "wb") as f:
            f.writelines(claim_box.signed_chunks(signed))
    except BaseException:
        shutil.rmtree(directory, ignore_errors=True)
        raise
    return Dir(dir=path, _type=bytes)


def publish(type_name: str, first: celaut_pb2.Descriptor, second: celaut_pb2.Descriptor,
            amount: int, positive: bool) -> str:
    """Write the claim on the ledger with ``amount`` tokens of the proof of this node.

    ``first`` and ``second`` are in catalog form, and for a subset ``first`` is the subset.
    Give the digest of the ``Signed``, as base 16 text. Raise ValueError if the claim is not
    valid or the transaction was not sent. The ``Signed`` stays stored in that case too: the
    node cannot always know that no box holds its digest.
    """
    from src.reputation_system.interface import submit_reputation

    opinion = celaut_pb2.ReputationOpinion(
        type=celaut_pb2.Descriptor(parts=parts_of(opinion_types.descriptor_of(type_name))),
        object=celaut_pb2.DescriptorPair(first=first, second=second).SerializeToString(
            deterministic=True),
        amount=amount, positive=positive)
    kept = offchain_proof.sign(
        celaut_pb2.ReputationProof(ts=int(time.time()), opinions=[opinion]))
    if kept is None:
        raise ValueError("This node has no identity key (identity.MNEMONIC).")
    digest = claim_box.proof_object(kept.signed, type_name)["value"]
    sql = SQLConnection()
    replaces = _earlier(sql, type_name, claim_box.claim_of(kept, type_name)) - {digest}
    sql.store_claim_signed(digest, kept.signed.SerializeToString())
    claim = claim_box.Claim(type_name, digest, amount, positive, replaces)
    if not submit_reputation(force_submit=True, claims=[claim]):
        raise ValueError("The claim was not published (see the log).")
    return digest
