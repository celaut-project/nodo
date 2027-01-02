"""The identity of the reputation proof contract: ``envs.py`` reads the ErgoTree from its
protocol descriptor and derives the address from it.

This test reads the descriptor again with its own code and compares.
``tests/ergo_contract/run.sh`` checks that the script of the descriptor compiles to this ErgoTree.
"""
import os
import re

from src.reputation_system import envs
from src.utils import descriptor_file
from src.utils.ergo_address import base58_encode, p2s_address

DESCRIPTOR = os.path.join(
    descriptor_file.ROOT, "contracts", "reputation", "ergo-reputation-proof.descriptor"
)

# The address of the old contract, and its ErgoTree, as they were in the
# code before the new one (git show HEAD:src/reputation_system/envs.py). The derivation of the
# address in pure Python must give this address from this tree.
OLD_ERGO_TREE = (
    "19ea061c0400040004000400040004000400040004020402050004000500040004020402050005000500"
    "05000e20ceea52651b6b206381ea28a2e59f775367cef567c0c2f089dc7e09356b64ef61040004000101"
    "0100040204000100d803d601c6a7070ed602e47201d603b5a5d9010363eded93c27203c2a791b1db6308"
    "72037300938cb2db63087203730100018cb2db6308a773020001d1ec95aea4d901046393c272047202d8"
    "07d604cbc2a7d605b2db6308a7730300d6068c720501d607b5a4d9010763edededededed93cbc2720772"
    "0491b1db630872077304938cb2db6308720773050001720693e4c67207070e7202e6c67207040ee6c672"
    "07050ee6c672070801d608b5a5d9010863edededededed93cbc27208720491b1db630872087306938cb2"
    "db6308720873070001720693e4c67208070e7202e6c67208040ee6c67208050ee6c672080801d609dc0c"
    "0f720701d9010963d802d60bdb63087209d60cb1720b9591720c7308b4720b7309720c83004d0ed60ae4"
    "c6a7040eededed93b07207730ad9010b41639a8c720b018cb2db63088c720b02730b0002b07208730cd9"
    "010b41639a8c720b018cb2db63088c720b02730d0002edafb0720983000ed9010b3c1a4d0ed802d60d8c"
    "720b01d60e8c8c720b020195ae720dd9010f0e93720f720e720db3720d83010e720ed9010b0e92b0b5dc"
    "0c0f720801d9010d63d802d60fdb6308720dd610b1720f95917210730eb4720f730f721083004d0ed901"
    "0d4d0e938c720d01720b7310d9010d414d0e9a8c720d018c8c720d0202b0b57209d9010d4d0e938c720d"
    "01720b7311d9010d414d0e9a8c720d018c8c720d020292b072087312d9010b41639a8c720b01c18c720b"
    "02b072077313d9010b41639a8c720b01c18c720b02aeadb5db6501fed9010b63ed93cbc2720b73148f8c"
    "c7720b01a3d9010b638cb2db6308720b73150001d9010b0e93720b720a95e4c6a70601ae7208d9010b63"
    "edededed928cb2db6308720b731600028c72050293e4c6720b040e720a93e4c6720b050ee4c6a7050ee4"
    "c6720b060193e4c6720b090ee4c6a7090e731773189593b172037319d801d604b27203731a00edededed"
    "ededed93c67204040ec6a7040e93c67204050ec6a7050e93c672040601c6a7060193c67204070e720193"
    "c672040801c6a7080193c67204090ec6a7090e93db63087204db6308a792c17204c1a7731b"
)
OLD_ADDRESS = (
    "6axptaZbz6n5h3MUjsWMf4ptPTFjqF6BKoyqsrN4VNTs1impDs2DbLzcL12u8mPqDSm6sauaabcnyVoaxW7f"
    "cqqZdMisMRFwTgGcgkQrCWdsoRmvCGGynHMtMb6Ygp51BT6WF2GkezH95xzBCmpYPuTcoSBqbSacHhSJuUaT"
    "LLfR5j5q4Gnfeej7UFDJdvrXURpg6pF2EJjYNwFumeNobppRGuAbnVchWcVrPTRwuGZKjNwUaPwKZnDSA7mx"
    "m5kKBro5JEXCS2o9LaPr5kks26Qt3fdmmci3V44dwbE8FBnuMA3vUHzxHBia1bsLR862ykfAddtzP8XAt2NM"
    "a7aaJpXf5cMyK4gFqAdwnHLjsTeZnR6zQHL2UvNWujmaooZMZ26tvV4YvPQnbynACNVe5tUpRfFyrPb4WFKk"
    "6C4oby7R9aELDD2MpiZ2Yq4picCvUXPiCw6Dvd4JbGxayVSTNsa3c7EF88NvFuKbfmkCGGrozhqBokg1zmc2"
    "iGSi5ucjA2yWJ5F29gJWuEwUXrm1qrzw9ZxUbpZm37AJswhU9g1dnHSaXHSniQPxdrwysn838A8tS2KyCFfk"
    "3tAfsD2eQDjhYpRLMVEuJXGy7QMnnUMvbMF6zNCwASuRAGVRLyyYY6MLzrus1VxcWFS3vi7zjTMBoTgWdKRZ"
    "Tw5VJ5QrxEQgXDXB8kD94RWh5dmgAXBfGDCFKZoFVM7W1c6xqsfwduFWQApnvqQXedapoqCxs7qERarqfPa6"
    "ykRPkJpzrcXppof2YiG8d7oVnZndJgHTixkGUaSKrXmF6V9mvqJ48kLfjzBMbjyPeohk6e6v8Td1YQbFjWL8"
    "9ocDUfdDtxCTQ67NiaU3T53fwivHukYrSz4EVah7PLjjC9PvZdgGs5CQoMBNqpHMz5WaefUcGEovZf9G9t2L"
    "m96pjufto58DGPu8M2TvRjUwLqkCwc8VdkpHhcyuvrFNUoQtfX7m3oMJVvcWhrVujtMpiyByATK9939XFuZU"
    "e92fkpbyTKhEcGdeJhDXjgJgvKi6jMEpvgcHRtrqm5kykb19iHWnDeCH5T78GZpShYWCuFJpTEFSdRzptUfg"
    "uXQiRVz8p38H71PMtG8sxYyCDTLrBD8Lf4cSELUKxscVj8Z4Pxjmsg1v88DS2Z3H4avf81iNGMme7eJfjtsH"
    "ScH3jX623WKy3N6wVgvHpqzcdjGR"
)


def descriptor_formal_line(key: str) -> str:
    formal = descriptor_file.read(DESCRIPTOR).formal.decode("utf-8")
    values = [line.split("=", 1)[1] for line in formal.split("\n") if line.startswith(key + "=")]
    assert len(values) == 1, key
    return values[0]


def test_the_address_derivation_gives_the_address_of_the_old_contract_from_its_tree():
    # The proof that the function is right: the tree and the address of the old contract
    # were compiled by the JVM, and the pure function gives the same address.
    assert p2s_address(OLD_ERGO_TREE) == OLD_ADDRESS


def test_base58_uses_the_alphabet_of_bitcoin_and_keeps_leading_zero_bytes():
    assert base58_encode(b"") == ""
    assert base58_encode(b"\x00\x00\x01") == "112"
    assert base58_encode(b"hello world") == "StV1DL6CwTryKyV"


def test_the_tree_is_the_tree_of_the_descriptor():
    assert envs.REPUTATION_PROOF_ERGO_TREE == descriptor_formal_line("contract.ergo_tree")
    assert envs.REPUTATION_PROOF_ERGO_TREE != OLD_ERGO_TREE
    assert re.fullmatch(r"[0-9a-f]+", envs.REPUTATION_PROOF_ERGO_TREE)
    # An ErgoTree of version 1 with constants segregated.
    assert envs.REPUTATION_PROOF_ERGO_TREE.startswith("19")


def test_the_address_is_the_address_of_the_tree_of_the_descriptor():
    expected = p2s_address(descriptor_formal_line("contract.ergo_tree"))
    assert envs.REPUTATION_PROOF_ADDRESS == expected
    assert envs.REPUTATION_PROOF_ADDRESS.startswith("9mfwc4rAiu8zmuHXtcxK9aSuFs2JyFZTQHg4DqyxoMXJHALX")
    assert envs.REPUTATION_PROOF_ADDRESS != OLD_ADDRESS


def test_the_removed_values_of_the_old_contract_are_gone():
    assert not hasattr(envs, "DIGITAL_PUBLIC_GOOD_SCRIPT_HASH")


def test_a_descriptor_without_an_ergotree_stops_the_node_with_a_clear_error(tmp_path, monkeypatch):
    import pytest
    bare = tmp_path / "ergo-reputation-proof.descriptor"
    bare.write_bytes(b"tags: x\n\nprose\n\n=== formal\nname=ergo-reputation-proof\n")
    monkeypatch.setattr(envs, "PROTOCOL_DESCRIPTOR", str(bare))
    with pytest.raises(RuntimeError, match="contract.ergo_tree"):
        envs._read_ergo_tree()
    monkeypatch.setattr(envs, "PROTOCOL_DESCRIPTOR", str(tmp_path / "missing.descriptor"))
    with pytest.raises(RuntimeError, match="Cannot read the ErgoTree"):
        envs._read_ergo_tree()
