"""A box of the Ergo reputation contract, read by its layout (see
``contract/descriptors/contracts/reputation/ergo-reputation-proof.descriptor``).

Token 0 is the proof token, and its amount is the weight. The registers:

* R4 ``Coll[Byte]``: the 32 bytes of the digest of the formal of the opinion type.
* R5 ``Coll[Byte]``: the bytes of the object, as the type gives them (``object_digest`` false,
  mode raw), or the 32-byte digest of the object (``object_digest`` true, mode digest).
* R6 ``(Boolean, (Boolean, Boolean))``: ``(locked, (object_digest, content_digest))``.
* R7 ``Coll[Byte]``: the propositionBytes of the owner.
* R8 ``Boolean``: true for a positive opinion.
* R9 ``Coll[Byte]``: the content (``content_digest`` false, mode inline), or the 32-byte
  digest of the content (``content_digest`` true, mode id).

Anybody can write a box at the contract, so a reader skips a box that does not have this
layout. It does not raise.
"""
import hashlib
import re
from typing import NamedTuple, Optional

from src.reputation_system.contracts.ergo import opinion_types
from src.reputation_system.contracts.ergo.utils import (
    decode_r6,
    decode_bool_serialized,
    decode_coll_byte,
    serialized_register,
)

# The most bytes that R9 can hold in a box that the reader accepts. A box of Ergo has at
# most 4096 bytes in all, so a longer R9 is not from a real box.
MAX_CONTENT_BYTES = 4096
_HEX = re.compile(r"^[0-9a-f]*$")


def object_key(obj: bytes) -> bytes:
    """The key of an object: its blake2b-256 digest. R5 holds the object or this digest."""
    return hashlib.blake2b(obj, digest_size=32).digest()


class ProofBox(NamedTuple):
    box_id: str
    #: The id of the proof token, which is the first token of the box.
    proof_id: str
    #: The amount of the proof token in the box: the weight of the opinion.
    amount: int
    #: R4.
    type_digest: bytes
    #: The name of the type (``opinion_types``), or None if nodo does not know R4.
    type_name: Optional[str]
    #: R5: the object (mode raw), or the digest of the object (mode digest).
    object: bytes
    #: The first Boolean of R6.
    locked: bool
    #: The second Boolean of R6: true if R5 is the digest of the object (mode digest).
    object_by_digest: bool
    #: The third Boolean of R6: true if R9 is the digest of the content (mode id).
    by_id: bool
    #: R7.
    owner: bytes
    #: R8.
    positive: bool
    #: R9, as the box holds it.
    r9: bytes

    @property
    def content(self) -> Optional[bytes]:
        """The content of the opinion, or None if the box holds only its digest.

        In mode id, nodo has no source for the file, so the content is unknown. The other
        parts of the opinion still count.
        """
        return None if self.by_id else self.r9

    @property
    def content_digest(self) -> Optional[bytes]:
        """The digest of the content in mode id, else None."""
        return self.r9 if self.by_id else None

    @property
    def object_key(self) -> bytes:
        """The key of the object of the opinion: the same in the two modes of R5."""
        return self.object if self.object_by_digest else object_key(self.object)

    @property
    def is_reserve(self) -> bool:
        """True if R5 is the proof token id: the box holds tokens that are not an opinion."""
        if self.object_by_digest:
            return False
        try:
            return self.object == bytes.fromhex(self.proof_id)
        except ValueError:
            return False


def parse_proof_box(box: dict) -> Optional[ProofBox]:
    """``box`` as a :class:`ProofBox`, or None if it does not follow the layout of the contract.

    Not of the layout: no proof token, or a register that is missing or has another type
    (for example R6 as one Boolean or as a pair of Booleans, as in the old contracts), an amount
    that is not more than zero, or an R9 of more than ``MAX_CONTENT_BYTES``. An R4 that
    nodo does not know, of any length, is not a reason to refuse: ``type_name`` is None
    and the caller skips the opinion.
    """
    if not isinstance(box, dict):
        return None
    assets = box.get("assets") or []
    if not assets or not isinstance(assets[0], dict):
        return None
    proof_id = str(assets[0].get("tokenId") or "").lower()
    if not proof_id:
        return None
    try:
        amount = int(assets[0].get("amount") or 0)
    except (TypeError, ValueError):
        return None
    if amount <= 0:
        return None

    r4 = decode_coll_byte(serialized_register(box, "R4"))
    r5 = decode_coll_byte(serialized_register(box, "R5"))
    r6 = decode_r6(serialized_register(box, "R6"))
    r7 = decode_coll_byte(serialized_register(box, "R7"))
    positive = decode_bool_serialized(serialized_register(box, "R8"))
    r9 = decode_coll_byte(serialized_register(box, "R9"))
    if r6 is not None and r5 is not None and r6[1] and len(r5) != 32:
        return None  # R5 in mode digest is a digest of 32 bytes
    if (r4 is None or r5 is None or r6 is None or not r7 or positive is None
            or r9 is None or len(r9) > MAX_CONTENT_BYTES):
        return None

    return ProofBox(
        box_id=str(box.get("boxId") or ""),
        proof_id=proof_id,
        amount=amount,
        type_digest=r4,
        type_name=opinion_types.type_of(r4),
        object=r5,
        locked=r6[0],
        object_by_digest=r6[1],
        by_id=r6[2],
        owner=r7,
        positive=positive,
        r9=r9,
    )
