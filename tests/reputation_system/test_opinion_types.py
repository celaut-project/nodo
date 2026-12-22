"""The R4 of each opinion type that nodo uses, and the R5 that each type gives."""
import hashlib
import os

import pytest

from src.reputation_system.contracts.ergo import opinion_types
from src.utils import descriptor_file

TYPES_FOLDER = os.path.join(descriptor_file.ROOT, "opinion_types")

FROM_THE_DESCRIPTORS = {
    "celaut-node": opinion_types.CELAUT_NODE_R4,
    "celaut-node-fault": opinion_types.CELAUT_NODE_FAULT_R4,
    "celaut-node-locator": opinion_types.CELAUT_NODE_LOCATOR_R4,
    "plain-text": opinion_types.PLAIN_TEXT_R4,
}


def digest_of_descriptor(name: str) -> bytes:
    """The digest part of the id of the formal of ``opinion_types/<name>.descriptor``."""
    formal = descriptor_file.read(os.path.join(TYPES_FOLDER, name + ".descriptor")).formal
    hash_type, digest = descriptor_file.formal_id(formal).split(":")
    assert hash_type == descriptor_file.hash_type()  # blake2b-256
    assert bytes.fromhex(digest) == hashlib.blake2b(formal, digest_size=32).digest()
    return bytes.fromhex(digest)


@pytest.mark.parametrize("name", sorted(FROM_THE_DESCRIPTORS))
def test_the_r4_is_the_digest_of_the_formal_of_the_descriptor(name):
    # The module reads the file; the test calculates the digest again with its own code.
    assert opinion_types.r4_of(name) == FROM_THE_DESCRIPTORS[name] == digest_of_descriptor(name)
    assert len(FROM_THE_DESCRIPTORS[name]) == 32


def test_a_change_of_the_formal_gives_another_r4(tmp_path, monkeypatch):
    # The code holds no copy of the digest: a file with another formal gives another R4.
    folder = tmp_path / "opinion_types"
    folder.mkdir()
    source = os.path.join(TYPES_FOLDER, "plain-text.descriptor")
    text = open(source, "rb").read()
    (folder / "plain-text.descriptor").write_bytes(text.replace(b"about=", b"about=A change of the formal: ", 1))
    monkeypatch.setattr(opinion_types, "TYPES_FOLDER", str(folder))
    changed = opinion_types._r4_of_descriptor("plain-text")
    assert changed != opinion_types.PLAIN_TEXT_R4


def test_a_missing_descriptor_stops_the_node_with_a_clear_error(tmp_path, monkeypatch):
    monkeypatch.setattr(opinion_types, "TYPES_FOLDER", str(tmp_path))
    with pytest.raises(RuntimeError, match="plain-text"):
        opinion_types._r4_of_descriptor("plain-text")


def test_each_type_has_its_own_r4_and_maps_back():
    assert len(set(FROM_THE_DESCRIPTORS.values())) == len(FROM_THE_DESCRIPTORS)
    for name, r4 in FROM_THE_DESCRIPTORS.items():
        assert opinion_types.type_of(r4) == name


def test_an_r4_that_nodo_does_not_know_is_of_no_type():
    assert opinion_types.type_of(bytes(32)) is None
    # The id of a type NFT of the old contract is not an R4 either.
    old_nft = bytes.fromhex("64060577c3393e0e3cf8938ec8e6a2002ded27ece17750aa5add7d5c3e1227ba")
    assert opinion_types.type_of(old_nft) is None
    with pytest.raises(ValueError):
        opinion_types.r4_of("celaut-service")


# The R4 that the boxes on chain hold. A change of one of these values makes nodo skip
# the published boxes of that type, so change a value only as a decision.
PUBLISHED_R4 = {
    "celaut-node":
        "f1be4d86e0ea08ca2b7eea156832ad040e80c47f830d07281e4598ad7450eb3d",
    "celaut-node-fault":
        "17de0472a5ba1f25b19c6c94b4010dc65c5dfa96c778e5e9d33ee708c4db0706",
    "celaut-node-locator":
        "5d37e9f1405561aaac4a36b2d7e7883124d4d0cb536f1f27039608946874d9a6",
    "descriptor-subset":
        "75a5da9874989623fce255d6719076a0ab73e7f2e97e2e0cb1f107fa5b5890eb",
    "descriptor-synonym":
        "9476a5620a399004dae5d4a4984ab24d5b4e87578560b4f15053720ab68f6185",
    "plain-text":
        "5df22cbd24de2b70baaf9b34d0bd8583a361ef152bae261cf9535066a177d169",
}


def test_the_r4_of_each_type_is_the_published_one():
    assert {name: r4.hex() for name, r4 in opinion_types.R4_OF_TYPE.items()} == PUBLISHED_R4


KEY = bytes(range(32))


@pytest.mark.parametrize("name", ["celaut-node", "celaut-node-fault", "celaut-node-locator"])
def test_r5_of_a_node_is_the_bytes_of_its_public_key(name):
    peer_id = KEY.hex()
    assert opinion_types.object_to_bytes(name, peer_id) == KEY
    assert opinion_types.object_of_bytes(name, KEY) == peer_id


def test_r5_of_a_node_is_never_the_utf8_of_the_text():
    # The old contract wrote the raw bytes only when the text looked like base 16 digits.
    peer_id = KEY.hex()
    assert opinion_types.object_to_bytes("celaut-node", peer_id) != peer_id.encode()
    with pytest.raises(ValueError):
        opinion_types.object_to_bytes("celaut-node", "not hex")


def test_r5_of_a_plain_text_is_its_utf8_bytes_even_if_it_looks_like_base_16():
    # "ab" and "6162" are two objects: they do not give the same R5.
    assert opinion_types.object_to_bytes("plain-text", "ab") == b"ab"
    assert opinion_types.object_to_bytes("plain-text", "6162") == b"6162"
    assert opinion_types.object_to_bytes("plain-text", "señal") == "señal".encode("utf-8")
    assert opinion_types.object_of_bytes("plain-text", "señal".encode("utf-8")) == "señal"
    assert opinion_types.object_of_bytes("plain-text", b"\xff\xfe") is None
