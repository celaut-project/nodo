"""The P2S address of an ErgoTree, in pure Python (no JVM).

An address is the text of one network byte, the bytes of the content, and a checksum.
For a pay-to-script (P2S) address, the head byte is the network prefix (0x00 for the
mainnet) plus the type 0x03, and the content is the serialized ErgoTree. The checksum
is the first 4 bytes of the blake2b-256 digest of the head byte and the content. The
text is the base 58 form of all these bytes, with the alphabet of Bitcoin.
"""
import hashlib

MAINNET_PREFIX = 0x00
TESTNET_PREFIX = 0x10
P2S_TYPE = 0x03
CHECKSUM_BYTES = 4
_ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"


def base58_encode(data: bytes) -> str:
    """The base 58 text of ``data``, with the alphabet of Bitcoin."""
    zeros = len(data) - len(data.lstrip(b"\x00"))
    number = int.from_bytes(data, "big")
    digits = []
    while number:
        number, rest = divmod(number, 58)
        digits.append(_ALPHABET[rest])
    return _ALPHABET[0] * zeros + "".join(reversed(digits))


def p2s_address(ergo_tree_hex: str, mainnet: bool = True) -> str:
    """The P2S address of the ErgoTree ``ergo_tree_hex``."""
    tree = bytes.fromhex(ergo_tree_hex)
    head = bytes([(MAINNET_PREFIX if mainnet else TESTNET_PREFIX) | P2S_TYPE])
    checksum = hashlib.blake2b(head + tree, digest_size=32).digest()[:CHECKSUM_BYTES]
    return base58_encode(head + tree + checksum)
