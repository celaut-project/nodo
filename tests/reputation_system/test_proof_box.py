"""The register layout of the reputation proof contract, as nodo reads it.

Fixtures of the protocol (``ergo-reputation-proof.descriptor``): the serialized pairs
3d55 and three Booleans for (locked, (object_digest, content_digest)); Boolean true 0101 and false 0100;
Coll[Byte] 0e20 and 32 bytes; an empty Coll[Byte] 0e00.
"""
from unittest import mock

import pytest

from tests.config_bootstrap import load_example_config
load_example_config()

from src.reputation_system.contracts.ergo import opinion_types  # noqa: E402
from src.reputation_system.contracts.ergo import opinions as ergo_opinions  # noqa: E402
from src.reputation_system.contracts.ergo import transaction  # noqa: E402
from src.reputation_system.contracts.ergo.proof_box import object_key, parse_proof_box  # noqa: E402
from src.reputation_system.contracts.ergo.utils import (  # noqa: E402
    ProofStanding,
    decode_r6,
    decode_bool_serialized,
    decode_coll_byte,
    encode_r6,
    encode_coll_byte,
    serialized_register,
)
from tests.reputation_system.ergo_boxes import (  # noqa: E402
    BOOLEAN_FALSE,
    BOOLEAN_TRUE,
    EMPTY_COLL_BYTE,
    NODE_ID,
    NODE_KEY,
    R6_FALSE_FALSE,
    R6_FALSE_TRUE,
    R6_OBJECT_DIGEST,
    R6_OBJECT_DIGEST_ID,
    R6_TRUE_FALSE,
    R6_TRUE_TRUE,
    PROOF,
    coll_byte,
    proof_box,
)

DIGEST = bytes(range(32))


# ----- the serialized constants --------------------------------------------------------

@pytest.mark.parametrize("serialized, flags", [
    ("3d55000000", (False, False, False)),
    ("3d55000001", (False, False, True)),
    ("3d55000100", (False, True, False)),
    ("3d55000101", (False, True, True)),
    ("3d55010000", (True, False, False)),
    ("3d55010001", (True, False, True)),
    ("3d55010100", (True, True, False)),
    ("3d55010101", (True, True, True)),
])
def test_the_eight_values_of_r6_decode_and_encode(serialized, flags):
    assert decode_r6(serialized) == flags
    assert encode_r6(*flags) == serialized


@pytest.mark.parametrize("value", [
    "", "0100", "0101",                          # one Boolean: the first contract
    "550000", "550101",                          # a pair of Booleans: the second contract
    "3d55000002", "3d55000200", "3d550000", "3d5500000000", "3d54000000", "0e20" + "00" * 32, "zz55000000",
])
def test_any_other_value_is_not_an_r6(value):
    assert decode_r6(value) is None


def test_the_boolean_constants():
    assert decode_bool_serialized(BOOLEAN_TRUE) is True
    assert decode_bool_serialized(BOOLEAN_FALSE) is False
    for value in ("", "true", "0102", "0e00", R6_FALSE_FALSE):
        assert decode_bool_serialized(value) is None


def test_the_coll_byte_constants():
    assert encode_coll_byte(DIGEST) == "0e20" + DIGEST.hex()
    assert decode_coll_byte("0e20" + DIGEST.hex()) == DIGEST
    assert encode_coll_byte(b"") == EMPTY_COLL_BYTE
    # An empty collection is not the same as a missing value.
    assert decode_coll_byte(EMPTY_COLL_BYTE) == b""
    assert decode_coll_byte("") is None and decode_coll_byte(None) is None
    # More than 127 bytes: the length is a VLQ of two bytes.
    big = bytes(range(200))
    assert encode_coll_byte(big) == coll_byte(big) == "0e" + "c801" + big.hex()
    assert decode_coll_byte(encode_coll_byte(big)) == big


@pytest.mark.parametrize("value", [
    "0e21" + "00" * 32,   # a byte is missing
    "0e1f" + "00" * 32,   # a byte is left over
    "0e",                 # no length
    "0e8",                # half a byte
    "0100",               # a Boolean
    "00" * 32,            # no type code
])
def test_a_coll_byte_with_the_wrong_length_or_type_is_not_one(value):
    assert decode_coll_byte(value) is None


def test_a_register_is_read_from_its_serialized_value_and_never_from_the_rendered_one():
    box = {"additionalRegisters": {
        "R6": {"serializedValue": R6_TRUE_FALSE, "renderedValue": "(true, (false, false))"},
        "R8": {"renderedValue": "true"},      # no serialized value
        "R9": "0e00",                         # the node gives a bare string
    }}
    assert serialized_register(box, "R6") == R6_TRUE_FALSE
    assert serialized_register(box, "R8") is None
    assert serialized_register(box, "R9") == "0e00"
    assert serialized_register(box, "R4") is None


# ----- a box of the contract --------------------------------------------------------------

def test_a_box_of_the_contract_is_read_in_all_its_parts():
    box = proof_box(
        r4=opinion_types.CELAUT_NODE_FAULT_R4, r5=NODE_KEY, r6=R6_TRUE_FALSE,
        r8=BOOLEAN_FALSE, r9=b"content", amount=7, box_id="box-1",
    )
    parsed = parse_proof_box(box)
    assert parsed.type_name == "celaut-node-fault"
    assert parsed.type_digest == opinion_types.CELAUT_NODE_FAULT_R4
    assert (parsed.proof_id, parsed.amount, parsed.box_id) == (PROOF, 7, "box-1")
    assert parsed.object == NODE_KEY
    assert (parsed.locked, parsed.by_id) == (True, False)
    assert parsed.positive is False
    assert parsed.content == b"content" and parsed.content_digest is None
    assert not parsed.is_reserve


def test_an_empty_content_is_an_empty_r9_in_mode_inline():
    parsed = parse_proof_box(proof_box(r6=R6_FALSE_FALSE, r9=b""))
    assert parsed.content == b""


def test_in_mode_id_r9_is_the_digest_and_the_content_is_unknown():
    parsed = parse_proof_box(proof_box(r6=R6_FALSE_TRUE, r9=DIGEST))
    assert parsed.by_id is True
    assert parsed.content is None
    assert parsed.content_digest == DIGEST


def test_a_box_whose_object_is_the_proof_token_is_a_reserve():
    assert parse_proof_box(proof_box(r5=bytes.fromhex(PROOF))).is_reserve


@pytest.mark.parametrize("registers", [
    {"r6": "0100"},                  # an old box: R6 is one Boolean
    {"r6": "550000"},                # an old box: R6 is a pair of Booleans
    {"r6": "0101"},
    {"r6": None},
    {"r8": None},
    {"r8": R6_FALSE_FALSE},        # R8 with the type of R6
    {"r9": None},
    {"r7": b""},
    {"assets": []},
])
def test_a_box_without_the_layout_of_the_contract_is_skipped_and_never_raises(registers):
    assert parse_proof_box(proof_box(**registers)) is None


def test_a_box_without_a_register_r5_is_skipped():
    box = proof_box()
    del box["additionalRegisters"]["R5"]
    assert parse_proof_box(box) is None
    assert parse_proof_box({}) is None
    assert parse_proof_box(None) is None


def test_an_r4_that_nodo_does_not_know_still_parses_with_no_type():
    parsed = parse_proof_box(proof_box(r4=bytes([9]) * 32))
    assert parsed is not None and parsed.type_name is None


# ----- the opinions that the reader counts ---------------------------------------------

class StubChain(ergo_opinions._Chain):
    def __init__(self, api_url="http://explorer.invalid"):
        super().__init__(api_url)

    def standing(self, token_id):
        return ProofStanding(assigned_amount=4, reserved_amount=0, burned_nanoerg=10 ** 9)

    def block_time(self, block_id):
        return 1_800_000_000


def test_an_opinion_in_mode_inline_has_its_content():
    read = ergo_opinions._opinion(proof_box(r9=b"signed peer"), StubChain())
    assert read.content == b"signed peer"
    assert (read.amount, read.assigned_amount, read.positive) == (1, 4, True)


def test_an_opinion_in_mode_id_counts_with_no_content():
    box = proof_box(r6=R6_TRUE_TRUE, r9=DIGEST, amount=3, r8=BOOLEAN_FALSE)
    assert ergo_opinions._is_opinion_about(box, NODE_ID)
    read = ergo_opinions._opinion(box, StubChain())
    assert read is not None
    assert read.content is None
    assert (read.amount, read.positive, read.owner) == (3, False, "0008cd" + "02" * 33)


def test_a_box_of_an_unknown_type_is_not_an_opinion_about_a_node():
    assert not ergo_opinions._is_opinion_about(proof_box(r4=bytes([9]) * 32), NODE_ID)


def test_a_box_of_the_type_fault_or_locator_is_not_a_score_about_a_node():
    for r4 in (opinion_types.CELAUT_NODE_FAULT_R4, opinion_types.CELAUT_NODE_LOCATOR_R4,
               opinion_types.PLAIN_TEXT_R4):
        assert not ergo_opinions._is_opinion_about(proof_box(r4=r4), NODE_ID)


def test_an_old_box_is_skipped_by_the_reader():
    old = proof_box(r6="0100")
    assert not ergo_opinions._is_opinion_about(old, NODE_ID)
    assert ergo_opinions._opinion(old, StubChain()) is None


def test_an_id_that_is_not_base_16_text_is_the_object_of_no_box():
    assert not ergo_opinions._is_opinion_about(proof_box(), "not hex")


def test_the_reader_asks_the_explorer_for_the_type_and_the_object():
    seen = []

    def boxes(api_url, registers):
        seen.append(dict(registers))
        return iter([
            proof_box(box_id="ours"),
            proof_box(box_id="unknown type", r4=bytes([9]) * 32),
            proof_box(box_id="old layout", r6="0100"),
            proof_box(box_id="other node", r5=bytes([1]) * 32),
            proof_box(box_id="mode id", r6=R6_FALSE_TRUE, r9=DIGEST),
        ])

    with mock.patch.object(ergo_opinions, "_Chain", StubChain), \
            mock.patch.object(ergo_opinions, "explorer_api_url", return_value="http://x"), \
            mock.patch.object(ergo_opinions, "_opinion_boxes", boxes):
        found = ergo_opinions.opinions_about(NODE_ID.upper())
    # One search for each form of the object in R5: the key, and the digest of the key.
    assert seen == [
        {"R4": opinion_types.CELAUT_NODE_R4.hex(), "R5": NODE_ID},
        {"R4": opinion_types.CELAUT_NODE_R4.hex(), "R5": object_key(NODE_KEY).hex()},
    ]
    assert [o.box_id for o in found] == ["ours", "mode id"]
    assert [o.content for o in found] == [b"", None]


def test_a_node_id_that_is_not_base_16_gives_no_opinion_and_no_request():
    with mock.patch.object(ergo_opinions, "_opinion_boxes") as boxes:
        assert ergo_opinions.opinions_about("not hex") == []
    boxes.assert_not_called()


# ----- what nodo writes ----------------------------------------------------------------

class _FakeAppkit:
    """Just enough of AppKit to see the registers that ``__build_proof_box`` writes."""

    class ErgoValue:
        @staticmethod
        def of(value):
            return ("of", value)

        @staticmethod
        def pairOf(first, second):
            return ("pair", first, second)

    @staticmethod
    def ErgoToken(token_id, amount):
        return (token_id, amount)

    Address = mock.MagicMock()


def _write(**kwargs):
    """The registers (and tokens) of the box that the code builds, with AppKit faked."""
    jpype = mock.MagicMock()
    jpype.JPackage.return_value.ergoplatform.appkit = _FakeAppkit
    jpype.JArray = lambda _type: (lambda data: bytes(data))
    jpype.JBoolean = lambda flag: ("boolean", bool(flag))
    jpype.JLong = lambda number: number
    ergo = mock.MagicMock()
    with mock.patch.object(transaction, "require_java_module", return_value=jpype), \
            mock.patch.object(transaction, "_owner_proposition_bytes",
                              return_value=bytes.fromhex("0008cd" + "02" * 33)):
        getattr(transaction, "__build_proof_box")(
            ergo=ergo, proof_id=PROOF, sender_address=object(), **kwargs
        )
    out = ergo._ctx.newTxBuilder.return_value.outBoxBuilder.return_value
    value = out.value.return_value
    tokens = value.tokens.call_args.args[0]
    registers = value.tokens.return_value.registers.call_args.args[0]
    return tokens, registers


def test_a_box_of_a_node_is_written_with_the_registers_of_the_contract():
    tokens, (r4, r5, r6, r7, r8, r9) = _write(
        token_amount=5,
        assigned_object={"type": opinion_types.CELAUT_NODE, "value": NODE_ID},
    )
    assert tokens == [(PROOF, 5)]
    assert r4 == ("of", opinion_types.CELAUT_NODE_R4)
    assert r5 == ("of", NODE_KEY)               # the bytes, and not the text of the key
    # R6 is (locked, (object_digest, content_digest)): not locked, R5 raw, R9 inline.
    assert r6 == ("pair", ("of", ("boolean", False)),
                  ("pair", ("of", ("boolean", False)), ("of", ("boolean", False))))
    assert r7 == ("of", bytes.fromhex("0008cd" + "02" * 33))
    assert r8 == ("of", ("boolean", True))
    assert r9 == ("of", b"")                   # the opinion about a node has no content


def test_a_negative_amount_writes_a_negative_opinion():
    _, registers = _write(
        token_amount=-1,
        assigned_object={"type": opinion_types.CELAUT_NODE, "value": NODE_ID},
    )
    assert registers[4] == ("of", ("boolean", False))


@pytest.mark.parametrize("name", ["descriptor-synonym", "descriptor-subset"])
def test_a_box_of_a_claim_holds_the_digest_of_the_signed_in_mode_digest(name):
    digest = bytes(range(32))
    _, (r4, r5, r6, _r7, _r8, r9) = _write(
        assigned_object={"type": name, "value": digest.hex()},
    )
    assert r4 == ("of", opinion_types.r4_of(name))
    assert r5 == ("of", digest)                # the digest as it is, not hashed again
    assert r6 == ("pair", ("of", ("boolean", False)),
                  ("pair", ("of", ("boolean", True)), ("of", ("boolean", False))))
    assert r9 == ("of", b"")
    with pytest.raises(ValueError):
        _write(assigned_object={"type": name, "value": digest.hex()}, content=b"x")


def test_r5_of_a_plain_text_is_its_utf8_bytes():
    _, registers = _write(
        assigned_object={"type": opinion_types.PLAIN_TEXT, "value": "6162"}, content=b"x",
    )
    assert registers[0] == ("of", opinion_types.PLAIN_TEXT_R4)
    assert registers[1] == ("of", b"6162")
    assert registers[5] == ("of", b"x")


def test_the_content_is_inline_up_to_the_limit():
    assert transaction.MAX_INLINE_CONTENT_BYTES == 2048
    content = bytes(transaction.MAX_INLINE_CONTENT_BYTES)
    _, registers = _write(
        assigned_object={"type": opinion_types.PLAIN_TEXT, "value": "a"}, content=content,
    )
    assert registers[5] == ("of", content)
    assert registers[2][1:] == (
        ("of", ("boolean", False)),
        ("pair", ("of", ("boolean", False)), ("of", ("boolean", False))),
    )


def test_a_content_that_needs_mode_id_raises_and_writes_no_box():
    with pytest.raises(transaction.ContentNeedsModeId) as raised:
        _write(
            assigned_object={"type": opinion_types.PLAIN_TEXT, "value": "a"},
            content=bytes(transaction.MAX_INLINE_CONTENT_BYTES + 1),
        )
    assert "digest" in str(raised.value)


def test_a_type_that_nodo_does_not_use_is_not_written():
    with pytest.raises(ValueError):
        _write(assigned_object={"type": "celaut-service", "value": "a"})


# ----- findings of the review ------------------------------------------------------------

def test_a_box_that_the_explorer_returns_twice_is_one_opinion():
    def boxes(api_url, registers):
        return iter([proof_box(box_id="same"), proof_box(box_id="same")])

    with mock.patch.object(ergo_opinions, "_Chain", StubChain), \
            mock.patch.object(ergo_opinions, "explorer_api_url", return_value="http://x"), \
            mock.patch.object(ergo_opinions, "_opinion_boxes", boxes):
        found = ergo_opinions.opinions_about(NODE_ID)
    assert [o.box_id for o in found] == ["same"]


@pytest.mark.parametrize("ergo_tree", [5, ["a"], {"a": 1}])
def test_an_ergo_tree_that_is_not_text_is_not_an_opinion_and_does_not_raise(ergo_tree):
    assert ergo_opinions._opinion_box_about(proof_box(ergo_tree=ergo_tree), NODE_ID) is None


@pytest.mark.parametrize("amount", [0, -5])
def test_an_amount_that_is_not_more_than_zero_is_not_a_box_of_the_contract(amount):
    assert parse_proof_box(proof_box(amount=amount)) is None


def test_an_r9_that_is_too_long_is_skipped():
    from src.reputation_system.contracts.ergo.proof_box import MAX_CONTENT_BYTES
    assert parse_proof_box(proof_box(r9=bytes(MAX_CONTENT_BYTES))) is not None
    assert parse_proof_box(proof_box(r9=bytes(MAX_CONTENT_BYTES + 1))) is None


@pytest.mark.parametrize("text", ["0e+1ab", "0e 01 ab", "0e01zz", "0e01AB "])
def test_a_register_that_is_not_pure_hex_is_not_a_coll_byte(text):
    # The last one is pure hex after the strip, so it is the one that parses.
    expected = b"\xab" if text == "0e01AB " else None
    assert decode_coll_byte(text) == expected


def test_an_r4_of_another_length_parses_with_no_type():
    parsed = parse_proof_box(proof_box(r4=bytes(31)))
    assert parsed is not None and parsed.type_name is None


def test_the_tokens_that_no_peer_gets_are_written_in_a_reserve_box():
    _, registers = _write(
        assigned_object={"type": opinion_types.CELAUT_NODE, "value": PROOF},
    )
    assert registers[1] == ("of", bytes.fromhex(PROOF))
    assert parse_proof_box(proof_box(r5=bytes.fromhex(PROOF))).is_reserve


def test_an_object_that_makes_the_box_too_big_goes_in_mode_digest():
    text = "a" * (transaction.MAX_OBJECT_BYTES + 1)
    _, (_, r5, r6, *_rest) = _write(assigned_object={"type": opinion_types.PLAIN_TEXT, "value": text})
    assert r5 == ("of", object_key(text.encode("utf-8")))     # R5 is the digest of the object
    assert r6 == ("pair", ("of", ("boolean", False)),
                  ("pair", ("of", ("boolean", True)), ("of", ("boolean", False))))


def test_an_object_that_fits_stays_in_mode_raw():
    text = "a" * transaction.MAX_OBJECT_BYTES
    _, (_, r5, r6, *_rest) = _write(assigned_object={"type": opinion_types.PLAIN_TEXT, "value": text})
    assert r5 == ("of", text.encode("utf-8"))
    assert r6[2][1] == ("of", ("boolean", False))


# ----- the object in mode digest ------------------------------------------------------------

def test_a_box_in_mode_digest_has_the_key_of_its_object():
    raw = parse_proof_box(proof_box(r5=NODE_KEY))
    digest = parse_proof_box(proof_box(r5=object_key(NODE_KEY), r6=R6_OBJECT_DIGEST))
    assert raw.object_by_digest is False and digest.object_by_digest is True
    assert raw.object_key == digest.object_key == object_key(NODE_KEY)


def test_r5_in_mode_digest_must_be_a_digest_of_32_bytes():
    assert parse_proof_box(proof_box(r5=b"short", r6=R6_OBJECT_DIGEST)) is None


def test_a_box_in_mode_digest_is_never_a_reserve():
    # Even if the digest equals the bytes of the proof token id, R5 is not the proof token id.
    assert not parse_proof_box(proof_box(r5=bytes.fromhex(PROOF), r6=R6_OBJECT_DIGEST)).is_reserve


def test_an_opinion_about_a_node_is_found_in_the_two_modes_of_r5():
    raw = proof_box(box_id="raw", r5=NODE_KEY)
    digest = proof_box(box_id="digest", r5=object_key(NODE_KEY), r6=R6_OBJECT_DIGEST)
    other = proof_box(box_id="other", r5=object_key(b"another key"), r6=R6_OBJECT_DIGEST)
    # A box in mode raw whose bytes are the digest of the node is an opinion about another object.
    forged = proof_box(box_id="forged", r5=object_key(NODE_KEY))
    for box, expected in ((raw, True), (digest, True), (other, False), (forged, False)):
        assert (ergo_opinions._opinion_box_about(box, NODE_ID) is not None) is expected, box["boxId"]
