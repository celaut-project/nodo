from src.reputation_system import envs
from src.reputation_system.contracts.ergo import opinion_types, proof_validation, utils
from tests.reputation_system.ergo_boxes import (
    BOOLEAN_FALSE,
    PAIR_TRUE_TRUE,
    coll_byte as _coll_byte,
    proof_box,
)


# Register spec of the reputation proof contract, shared by every reader:
#   R4 Coll[Byte]         = the 32 bytes of the digest of the formal of the opinion type
#   R5 Coll[Byte]         = the bytes of the object, as the type gives them
#   R6 (Boolean, Boolean) = (locked, id)
#   R7 Coll[Byte]         = owner propositionBytes (raw ErgoTree, NOT blake2b256(propositionBytes))
#   R8 Boolean            = positive
#   R9 Coll[Byte]         = the content, or its digest in mode id

NODE_R4 = opinion_types.CELAUT_NODE_R4
PROOF_ID = "d4e7c77ca41e7a950cb6c46fcc5da4a91ae4021aceb718ba651f74b750ff4b2a"
P2PK_PROPOSITION = "0008cd" + "02" * 33  # realistic owner ErgoTree (36 bytes)


def test_decode_coll_byte_hex_roundtrips_ids_and_proposition():
    # R4/R5 round-trip: serialized Coll[Byte] -> decode.
    for value in (NODE_R4.hex(), PROOF_ID):
        assert utils.decode_coll_byte_hex(_coll_byte(bytes.fromhex(value))) == value
    # R7 raw propositionBytes (variable length) round-trips.
    assert (
        utils.decode_coll_byte_hex(_coll_byte(bytes.fromhex(P2PK_PROPOSITION)))
        == P2PK_PROPOSITION
    )


def test_decode_coll_byte_hex_handles_multibyte_vlq_and_rendered_form():
    big = bytes(range(200))  # payload > 127 bytes -> multi-byte VLQ length
    assert utils.decode_coll_byte_hex(_coll_byte(big)) == big.hex()
    # Explorer's already-rendered raw-hex form (no 0e tag) passes through.
    assert utils.decode_coll_byte_hex(NODE_R4.hex()) == NODE_R4.hex()


def test_validate_box_structure_accepts_the_registers_of_the_contract():
    box = proof_box(r5=bytes.fromhex(PROOF_ID), r8=BOOLEAN_FALSE, r9=bytes([4]) * 32, r6=PAIR_TRUE_TRUE)
    assert proof_validation._validate_box_structure(box)


def test_validate_box_structure_accepts_a_type_that_nodo_does_not_know():
    # The proof can hold opinions of other types: they are valid boxes.
    assert proof_validation._validate_box_structure(proof_box(r4=bytes([7]) * 32))


def test_validate_box_structure_rejects_missing_r7():
    box = proof_box(r7=b"")  # empty -> undecodable owner
    assert not proof_validation._validate_box_structure(box)


def test_validate_box_structure_rejects_an_old_box():
    # In the old contract, R6 was one Boolean.
    assert not proof_validation._validate_box_structure(proof_box(r6="0100"))
    assert not proof_validation._validate_box_structure(proof_box(r6=None))


def test_validate_box_structure_rejects_a_missing_r8_or_r9():
    assert not proof_validation._validate_box_structure(proof_box(r8=None))
    assert not proof_validation._validate_box_structure(proof_box(r9=None))


def test_off_canonical_contract_rejects_v0_and_accepts_v1():
    # A proof box on the canonical ErgoTree-v1 contract is NOT flagged...
    canonical = envs.REPUTATION_PROOF_ERGO_TREE
    assert proof_validation._boxes_off_canonical_contract([{"ergoTree": canonical}]) == []
    # ...but a box on a different (e.g. locally-recompiled ErgoTree-v0) contract IS flagged,
    # so validate_reputation_proof_ownership rejects the wallet-owned-but-invisible proof.
    v0_tree = "101c0400040004000400"  # header 0x10 => ErgoTree v0
    assert proof_validation._boxes_off_canonical_contract([{"ergoTree": v0_tree}]) == [v0_tree]
    # A box without an ergoTree is left to the ownership check, not flagged here.
    assert proof_validation._boxes_off_canonical_contract([{}]) == []
    # Case-insensitive match.
    assert proof_validation._boxes_off_canonical_contract([{"ergoTree": canonical.upper()}]) == []


def test_find_reputation_proof_id_uses_defined_owner_helper():
    # Regression: the discovery function once referenced an undefined `owner_script_hash_hex`
    # (dropped in a rename), crashing sync with NameError. It must reference the helper that
    # actually exists in utils, `owner_proposition_bytes_hex`, matching validate's owner check.
    fn = proof_validation.__dict__["__find_reputation_proof_id_for_owner"]
    names = fn.__code__.co_names
    assert "owner_script_hash_hex" not in names
    assert "owner_proposition_bytes_hex" in names
    # R5 names the node rather than the proof, so discovery also needs the identity key
    # to tell our own box from the opinions we hold about peers.
    assert "get_node_public_key_hex" in names


_OWNER = "0008cd02910cc52aa89e392d2715fc556aea54d5d4d81ccca937a11481771d37395c39b7"
_PROFILE_R4 = bytes.fromhex("1820fd428a0b92d61ce3f86cd98240fdeeee8a392900f0b19a2e017d66f79926")
_NODE_PROOF = "34ad59463ca524f9a27dd9f549e6c81fda819e8772137ee800a0408b8214d1a4"
_USER_PROFILE = "cd37aa0fa3d9e2b7af812b921fdb5e2b04e351afcd74aa71f0d80d2bf91f8e58"
# Ed25519 identity keys: ours (R5 of our self-opinion) and a peer's (R5 of an edge).
_IDENTITY = "aa" * 32
_PEER_IDENTITY = "de" * 32


def _box(token, r4, r5, r7=_OWNER, **registers):
    return proof_box(
        token=token, r4=r4, r5=bytes.fromhex(r5), r7=bytes.fromhex(r7), **registers
    )


def test_discovery_adopts_only_the_nodes_own_proof():
    pick = proof_validation._node_own_proof_token_id
    # The node's own proof: R4 = celaut-node, R5 = our identity key, R7 = owner -> adopted.
    assert pick(_box(_NODE_PROOF, NODE_R4, _IDENTITY), _OWNER, _IDENTITY) == _NODE_PROOF
    # A box of another type that the same wallet owns (R4 = another formal) -> rejected.
    assert pick(_box(_USER_PROFILE, _PROFILE_R4, _IDENTITY), _OWNER, _IDENTITY) is None
    # An opinion we hold about a peer (R5 names another node's key) -> rejected.
    assert pick(_box(_NODE_PROOF, NODE_R4, _PEER_IDENTITY), _OWNER, _IDENTITY) is None
    # A proof owned by a different wallet (R7 mismatch) -> rejected.
    assert pick(_box(_NODE_PROOF, NODE_R4, _IDENTITY, r7="00" * 36), _OWNER, _IDENTITY) is None
    # The reserve box of the proof (R5 is the proof token id), where nodo writes the
    # tokens that no peer gets -> adopted.
    assert pick(_box(_NODE_PROOF, NODE_R4, _NODE_PROOF), _OWNER, _IDENTITY) == _NODE_PROOF
    # An old box (R6 is one Boolean) -> rejected.
    assert pick(_box(_NODE_PROOF, NODE_R4, _IDENTITY, r6="0100"), _OWNER, _IDENTITY) is None
