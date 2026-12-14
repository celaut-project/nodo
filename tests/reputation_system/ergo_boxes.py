"""Boxes of the Ergo reputation contract, as the explorer returns them.

The encoders here are written by hand, and do not use the code under test, so a test
checks the code against the fixtures of the protocol and not against itself.

Serialized constants of the protocol (``ergo-reputation-proof.descriptor``):
    Boolean true 0101, false 0100
    (Boolean, (Boolean, Boolean)): 3d55 and one byte for each Boolean, for (locked, (object_digest, content_digest)):
        3d55000000 is (false, (false, false)), 3d55010001 is (true, (false, true))
    Coll[Byte]: 0e, the length as a VLQ, then the bytes; empty is 0e00
"""
from typing import Optional, Tuple

from src.reputation_system.contracts.ergo import opinion_types
from src.reputation_system.envs import REPUTATION_PROOF_ERGO_TREE

# R6 with R5 in mode raw: (locked, (false, content_digest)). The name is R6_<locked>_<content_digest>.
R6_FALSE_FALSE = "3d55000000"
R6_FALSE_TRUE = "3d55000001"
R6_TRUE_FALSE = "3d55010000"
R6_TRUE_TRUE = "3d55010001"
# R6 with R5 in mode digest, not locked: content in mode inline, and content in mode id.
R6_OBJECT_DIGEST = "3d55000100"
R6_OBJECT_DIGEST_ID = "3d55000101"
BOOLEAN_TRUE = "0101"
BOOLEAN_FALSE = "0100"
EMPTY_COLL_BYTE = "0e00"

PAIRS = {
    (False, False): R6_FALSE_FALSE,
    (False, True): R6_FALSE_TRUE,
    (True, False): R6_TRUE_FALSE,
    (True, True): R6_TRUE_TRUE,
}

NODE_KEY = bytes.fromhex("ed6df5dfbea1f0932dc7fdd25d0f0543f6086ef110fc888f1acd5c89af4c84b8")
NODE_ID = NODE_KEY.hex()
PROOF = "d4e7c77ca41e7a950cb6c46fcc5da4a91ae4021aceb718ba651f74b750ff4b2a"
OWNER = bytes.fromhex("0008cd" + "02" * 33)


def coll_byte(data: bytes) -> str:
    """The serialized Coll[Byte] of ``data``."""
    length = len(data)
    vlq = b""
    while True:
        low = length & 0x7F
        length >>= 7
        vlq += bytes([low | 0x80]) if length else bytes([low])
        if not length:
            break
    return "0e" + vlq.hex() + data.hex()


def register(serialized: str, rendered: str = "") -> dict:
    """A register as the explorer shows it: the serialized and the rendered value."""
    return {"serializedValue": serialized, "renderedValue": rendered or serialized}


def proof_box(
    *,
    r4: bytes = opinion_types.CELAUT_NODE_R4,
    r5: bytes = NODE_KEY,
    r6: Optional[str] = R6_FALSE_FALSE,
    r7: bytes = OWNER,
    r8: Optional[str] = BOOLEAN_TRUE,
    r9: Optional[bytes] = b"",
    token: str = PROOF,
    amount: int = 1,
    box_id: str = "b0",
    block: str = "block",
    ergo_tree: str = REPUTATION_PROOF_ERGO_TREE,
    assets=None,
) -> dict:
    """A box of the contract. ``None`` for r6, r8 or r9 leaves that register out."""
    registers = {
        "R4": register(coll_byte(r4), r4.hex()),
        "R5": register(coll_byte(r5), r5.hex()),
        "R7": register(coll_byte(r7), r7.hex()),
    }
    if r6 is not None:
        registers["R6"] = register(r6, "(false, false)")
    if r8 is not None:
        registers["R8"] = register(r8, "true" if r8 == BOOLEAN_TRUE else "false")
    if r9 is not None:
        registers["R9"] = register(coll_byte(r9), r9.hex())
    return {
        "boxId": box_id,
        "blockId": block,
        "ergoTree": ergo_tree,
        "assets": [{"tokenId": token, "amount": amount}] if assets is None else assets,
        "additionalRegisters": registers,
    }


def pair_of(locked: bool, by_id: bool) -> str:
    return PAIRS[(locked, by_id)]
