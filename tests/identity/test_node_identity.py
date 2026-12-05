"""Node identity keypair and the signed payload of a peer (#236)."""
import sys as _sys
_stub = _sys.modules.get("mnemonic")
if _stub is not None and not hasattr(getattr(_stub, "Mnemonic", None), "to_seed"):
    del _sys.modules["mnemonic"]
    for _n in [n for n in list(_sys.modules) if n.startswith("src.reputation_system.")]:
        del _sys.modules[_n]
import unittest
import unittest.mock

from mnemonic import Mnemonic

from src.identity import node_identity as ni
from src.reputation_system.bip_wallet_verification import bip_schnorr_sign, derive_compressed_pubkey

MNEMONIC = Mnemonic("english").generate(strength=128)
OTHER_MNEMONIC = Mnemonic("english").generate(strength=128)


def _identity(mnemonic):
    """``(public key hex, signer)`` for a mnemonic, the way the node derives its own."""
    public_key_hex, private_key = ni._cached_keypair(mnemonic)
    return public_key_hex, lambda payload: private_key.sign(payload.encode("utf-8")).hex()


class NormalizePublicKeyTests(unittest.TestCase):
    def test_accepts_canonical_lowercase_hex(self):
        key = "ab" * 32
        self.assertEqual(ni.normalize_public_key_hex(key), key)

    def test_lowercases_and_strips(self):
        key = "AB" * 32
        self.assertEqual(ni.normalize_public_key_hex("  " + key + " "), key.lower())

    def test_rejects_wrong_length_and_non_hex(self):
        # bytes.fromhex would accept the embedded space; a peer_id must not.
        self.assertIsNone(ni.normalize_public_key_hex("ab " + "ab" * 31))
        self.assertIsNone(ni.normalize_public_key_hex("02ab"))
        self.assertIsNone(ni.normalize_public_key_hex("zz" * 32))
        self.assertIsNone(ni.normalize_public_key_hex(""))

    def test_rejects_a_secp256k1_key(self):
        # The identity is Ed25519, so the 33-byte compressed key an Ergo wallet uses is
        # not a peer_id -- announcing one is announcing a key in the wrong scheme.
        self.assertIsNone(
            ni.normalize_public_key_hex(derive_compressed_pubkey(MNEMONIC).hex())
        )


class CanonicalPayloadTests(unittest.TestCase):
    def test_differs_on_any_field(self):
        digest = "ab" * 32
        base = ni.canonical_peer_payload("ab", 1, digest)
        self.assertNotEqual(base, ni.canonical_peer_payload("cd", 1, digest))
        self.assertNotEqual(base, ni.canonical_peer_payload("ab", 9, digest))
        self.assertNotEqual(base, ni.canonical_peer_payload("ab", 1, "deadbeef"))


class SignAndVerifyTests(unittest.TestCase):
    def setUp(self):
        self.pubkey_hex, self.sign = _identity(MNEMONIC)
        self.digest = "ab" * 32
        self.payload = ni.canonical_peer_payload(self.pubkey_hex, 100, self.digest)
        self.signature = self.sign(self.payload)

    def test_valid_signature_verifies(self):
        self.assertTrue(ni.verify_peer_payload(self.pubkey_hex, self.payload, self.signature))

    def test_tampered_payload_fails(self):
        self.assertFalse(ni.verify_peer_payload(self.pubkey_hex, self.payload + "x", self.signature))

    def test_wrong_public_key_fails(self):
        other, _ = _identity(OTHER_MNEMONIC)
        self.assertFalse(ni.verify_peer_payload(other, self.payload, self.signature))

    def test_non_canonical_public_key_is_refused(self):
        self.assertFalse(
            ni.verify_peer_payload(self.pubkey_hex.upper(), self.payload, self.signature)
        )

    def test_malformed_or_empty_inputs_fail_closed(self):
        self.assertFalse(ni.verify_peer_payload("not-hex", self.payload, self.signature))
        self.assertFalse(ni.verify_peer_payload("", self.payload, self.signature))
        self.assertFalse(ni.verify_peer_payload(self.pubkey_hex, self.payload, ""))

    def test_the_identity_key_is_not_a_wallet_key(self):
        # The whole point of the split: one mnemonic yields a name and a wallet that
        # are different keys, so neither can be mistaken for the other.
        self.assertNotEqual(self.pubkey_hex, derive_compressed_pubkey(MNEMONIC).hex())


if __name__ == "__main__":
    unittest.main()
