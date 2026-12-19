"""The signature schemes of the identity of a node: ed25519 and ml-dsa-87 (issue #729).

One table of schemes (``src/identity/schemes.py``), one ``Signed`` for both, and the
configuration ``identity.SCHEME``, ``identity.ACCEPT_SCHEMES`` and ``identity.MIN_SCHEME``.
"""
import contextlib
import hashlib
import json
import os
import unittest
import unittest.mock

IMPORT_ERROR = None
try:
    from tests.config_bootstrap import load_example_config
    load_example_config()
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ed25519
    from mnemonic import Mnemonic
    from protos import celaut_pb2 as celaut
    from src.identity import node_identity as ni
    from src.identity import schemes, signed
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc

try:
    from cryptography.hazmat.primitives.asymmetric import mldsa
except ImportError:  # pragma: no cover - old library
    mldsa = None

VECTORS = os.path.join(os.path.dirname(__file__), "ml_dsa_87_vectors.json")
MNEMONIC = "legal winner thank year wave sausage worth useful legal winner thank yellow"


@contextlib.contextmanager
def configured(**values):
    """The values of ``identity.*`` for the block: ``configured(SCHEME="ml-dsa-87")``."""
    table = {f"identity.{key}": value for key, value in values.items()}
    with unittest.mock.patch.object(
            schemes, "_config", side_effect=lambda key, default=None: table.get(key, default)):
        yield


def _peer():
    return celaut.Peer(ts=7)


def _keys():
    """``{scheme id: private key}`` for each scheme, from the same mnemonic."""
    return {s.id: ni._keypair(MNEMONIC, s.id)[1] for s in schemes.SCHEMES.values()}


@unittest.skipIf(IMPORT_ERROR is not None, f"environment: {IMPORT_ERROR}")
@unittest.skipIf(mldsa is None, "this cryptography has no ML-DSA")
class TheTableTests(unittest.TestCase):
    def test_the_sizes_are_those_of_the_schemes(self):
        self.assertEqual(
            (32, 64), (schemes.get("ed25519").public_key_bytes, schemes.get("ed25519").signature_bytes))
        self.assertEqual(
            (2592, 4627),
            (schemes.get("ml-dsa-87").public_key_bytes, schemes.get("ml-dsa-87").signature_bytes))
        self.assertEqual((64, 5184), schemes.PUBLIC_KEY_HEX_LENGTHS)

    def test_the_size_of_a_key_names_its_scheme(self):
        self.assertEqual("ed25519", schemes.of_public_key(bytes(32)).id)
        self.assertEqual("ml-dsa-87", schemes.of_public_key(bytes(2592)).id)
        self.assertIsNone(schemes.of_public_key(bytes(33)))

    def test_an_unknown_name_raises(self):
        with self.assertRaises(schemes.UnknownScheme):
            schemes.get("rsa")

    def test_each_descriptor_is_its_scheme_and_not_the_other(self):
        for scheme in schemes.SCHEMES.values():
            descriptor = schemes.descriptor_of(scheme)
            self.assertIs(scheme, schemes.of_descriptor(descriptor, None))
        self.assertEqual(2, len({schemes.descriptor_of(s).SerializeToString() for s in schemes.SCHEMES.values()}))

    def test_the_formal_of_a_scheme_says_the_sizes_of_the_table(self):
        from src.utils import descriptor_file
        for scheme in schemes.SCHEMES.values():
            text = descriptor_file.formal_text(schemes.descriptor_of(scheme), None).decode()
            self.assertIn(f"public_key_bytes={scheme.public_key_bytes}\n", text + "\n")
            self.assertIn(f"signature_bytes={scheme.signature_bytes}\n", text + "\n")


@unittest.skipIf(IMPORT_ERROR is not None, f"environment: {IMPORT_ERROR}")
@unittest.skipIf(mldsa is None, "this cryptography has no ML-DSA")
class Fips204VectorTests(unittest.TestCase):
    """Known answers of NIST (ACVP-Server) for the set ML-DSA-87."""

    @classmethod
    def setUpClass(cls):
        with open(VECTORS, "r", encoding="utf-8") as f:
            cls.vectors = json.load(f)

    def test_the_key_generation_gives_the_public_key_of_fips_204(self):
        scheme = schemes.get("ml-dsa-87")
        for vector in self.vectors["keygen"]:
            public = scheme.public_bytes(scheme.private_from_seed(bytes.fromhex(vector["seed"])))
            self.assertEqual(2592, len(public))
            self.assertEqual(vector["public_key_head"], public.hex()[:64])
            self.assertEqual(vector["public_key_sha256"], hashlib.sha256(public).hexdigest())

    def test_the_library_gives_the_verdict_of_fips_204_for_each_vector(self):
        for vector in self.vectors["sigver"]:
            public = mldsa.MLDSA87PublicKey.from_public_bytes(bytes.fromhex(vector["public_key"]))
            try:
                public.verify(bytes.fromhex(vector["signature"]), bytes.fromhex(vector["message"]),
                              bytes.fromhex(vector["context"]))
                verdict = True
            except Exception:
                verdict = False
            self.assertEqual(vector["valid"], verdict)

    def test_a_signature_with_a_context_is_not_one_of_this_node(self):
        # The scheme signs with a context string of 0 bytes: a valid vector with another
        # context does not verify.
        scheme = schemes.get("ml-dsa-87")
        valid = [v for v in self.vectors["sigver"] if v["valid"] and v["context"]]
        self.assertTrue(valid)
        for vector in valid:
            self.assertFalse(scheme.verify(
                bytes.fromhex(vector["public_key"]), bytes.fromhex(vector["signature"]),
                bytes.fromhex(vector["message"])))


@unittest.skipIf(IMPORT_ERROR is not None, f"environment: {IMPORT_ERROR}")
@unittest.skipIf(mldsa is None, "this cryptography has no ML-DSA")
class TheKeyDerivationTests(unittest.TestCase):
    def test_the_ed25519_key_is_the_one_that_it_always_was(self):
        digest = hashes.Hash(hashes.BLAKE2b(64))
        digest.update(b"celaut-id" + Mnemonic("english").to_seed(MNEMONIC, passphrase=""))
        expected = ed25519.Ed25519PrivateKey.from_private_bytes(digest.finalize()[:32])
        expected_hex = schemes.get("ed25519").public_bytes(expected).hex()
        self.assertEqual(expected_hex, ni._keypair(MNEMONIC, "ed25519")[0])
        with configured():
            self.assertEqual(expected_hex, ni._cached_keypair(MNEMONIC)[0])

    def test_the_two_keys_of_one_mnemonic_are_not_related(self):
        ed = ni._keypair(MNEMONIC, "ed25519")[0]
        ml = ni._keypair(MNEMONIC, "ml-dsa-87")[0]
        self.assertEqual(64, len(ed))
        self.assertEqual(5184, len(ml))
        self.assertNotEqual(ed, ml[:64])

    def test_the_personalisation_of_each_scheme_is_its_own(self):
        values = [s.personalisation for s in schemes.SCHEMES.values()]
        self.assertEqual(len(values), len(set(values)))

    def test_the_node_derives_the_key_of_the_scheme_that_the_operator_selects(self):
        with configured(SCHEME="ml-dsa-87"), unittest.mock.patch.object(
                ni, "get_identity_mnemonic", return_value=MNEMONIC):
            self.assertEqual(5184, len(ni.get_node_public_key_hex()))
        with configured(SCHEME="ed25519"), unittest.mock.patch.object(
                ni, "get_identity_mnemonic", return_value=MNEMONIC):
            self.assertEqual(64, len(ni.get_node_public_key_hex()))

    def test_the_short_form_of_a_key_has_the_same_length_in_each_scheme(self):
        shorts = {len(ni.short_key(ni._keypair(MNEMONIC, s.id)[0])) for s in schemes.SCHEMES.values()}
        self.assertEqual({ni.SHORT_KEY_LENGTH}, shorts)


@unittest.skipIf(IMPORT_ERROR is not None, f"environment: {IMPORT_ERROR}")
@unittest.skipIf(mldsa is None, "this cryptography has no ML-DSA")
class ThePeerIdTests(unittest.TestCase):
    def test_a_key_of_each_scheme_is_a_canonical_peer_id(self):
        for scheme in schemes.SCHEMES.values():
            key = ni._keypair(MNEMONIC, scheme.id)[0]
            self.assertEqual(key, ni.normalize_public_key_hex(key))
            self.assertEqual(key, ni.normalize_public_key_hex(key.upper()))
            self.assertIs(scheme, ni.scheme_of_public_key_hex(key))

    def test_a_key_of_another_size_is_not_a_peer_id(self):
        self.assertIsNone(ni.normalize_public_key_hex("ab" * 33))
        self.assertIsNone(ni.normalize_public_key_hex("ab" * 2591))
        self.assertIsNone(ni.scheme_of_public_key_hex("AB" * 32))

    def test_the_payload_of_a_peer_verifies_for_each_scheme(self):
        for scheme in schemes.SCHEMES.values():
            key, private = ni._keypair(MNEMONIC, scheme.id)
            signature = scheme.sign(private, b"payload").hex()
            with configured():
                self.assertTrue(ni.verify_peer_payload(key, "payload", signature))
                self.assertFalse(ni.verify_peer_payload(key, "other", signature))
                self.assertFalse(ni.verify_peer_payload(key, "payload", "00" * scheme.signature_bytes))
                self.assertFalse(ni.verify_peer_payload(key, "payload", signature[:-2]))
                self.assertFalse(ni.verify_peer_payload(key, "payload", "not hex"))

    def test_a_scheme_that_is_not_accepted_does_not_verify_the_payload(self):
        key, private = ni._keypair(MNEMONIC, "ml-dsa-87")
        signature = schemes.get("ml-dsa-87").sign(private, b"payload").hex()
        with configured(SCHEME="ed25519", ACCEPT_SCHEMES=["ed25519"]):
            self.assertFalse(ni.verify_peer_payload(key, "payload", signature))


@unittest.skipIf(IMPORT_ERROR is not None, f"environment: {IMPORT_ERROR}")
@unittest.skipIf(mldsa is None, "this cryptography has no ML-DSA")
class TheSignedTests(unittest.TestCase):
    def test_a_signed_of_each_scheme_opens(self):
        for scheme_id, private in _keys().items():
            with configured():
                message = signed.wrap_with(_peer(), private)
                body = celaut.Signed.Body.FromString(message.body)
                self.assertEqual(schemes.get(scheme_id).public_key_bytes, len(body.signer))
                self.assertEqual(schemes.get(scheme_id).signature_bytes, len(message.signature))
                self.assertIs(schemes.get(scheme_id), signed.scheme_of(body.scheme, body.bibliography))
                self.assertTrue(signed.verify(message))
                opened = signed.open_signed(message, celaut.Peer)
                self.assertIsNotNone(opened)
                self.assertEqual(7, opened.content.ts)
                self.assertEqual(bytes(body.signer).hex(), opened.signer_hex)

    def test_the_node_signs_in_the_scheme_that_the_operator_selects(self):
        for scheme_id in schemes.SCHEMES:
            with configured(SCHEME=scheme_id), unittest.mock.patch.object(
                    ni, "get_identity_mnemonic", return_value=MNEMONIC):
                message = signed.wrap(_peer())
                self.assertEqual(
                    schemes.get(scheme_id).signature_bytes, len(message.signature))
                self.assertEqual(ni.get_node_public_key_hex(), signed.signer_hex(message))
                self.assertTrue(signed.verify(message))

    def test_a_signed_with_a_bad_signature_does_not_verify(self):
        for private in _keys().values():
            with configured():
                message = signed.wrap_with(_peer(), private)
                message.signature = bytes([message.signature[0] ^ 1]) + message.signature[1:]
                self.assertFalse(signed.verify(message))
                self.assertIsNone(signed.open_signed(message, celaut.Peer))

    def test_a_signed_with_a_changed_body_does_not_verify(self):
        for private in _keys().values():
            with configured():
                message = signed.wrap_with(_peer(), private)
                body = celaut.Signed.Body.FromString(message.body)
                body.content = celaut.Peer(ts=8).SerializeToString()
                forged = celaut.Signed(body=body.SerializeToString(), signature=message.signature)
                self.assertFalse(signed.verify(forged))

    def test_a_signature_of_one_scheme_is_not_valid_under_the_name_of_the_other(self):
        keys = _keys()
        with configured():
            message = signed.wrap_with(_peer(), keys["ml-dsa-87"])
            body = celaut.Signed.Body.FromString(message.body)
            # The body says ed25519, but the signer has the size of an ml-dsa-87 key.
            body.scheme.CopyFrom(signed.signature_scheme(bytes(32)))
            lying = celaut.Signed(body=body.SerializeToString(), signature=message.signature)
            self.assertFalse(signed.verify(lying))

    def test_a_scheme_that_is_not_in_accept_schemes_reads_as_not_signed(self):
        keys = _keys()
        with configured():
            ml = signed.wrap_with(_peer(), keys["ml-dsa-87"])
            ed = signed.wrap_with(_peer(), keys["ed25519"])
        with configured(SCHEME="ed25519", ACCEPT_SCHEMES=["ed25519"]):
            self.assertFalse(signed.verify(ml))
            self.assertIsNone(signed.open_signed(ml, celaut.Peer))
            self.assertTrue(signed.verify(ed))
        with configured(SCHEME="ml-dsa-87", ACCEPT_SCHEMES=["ml-dsa-87"]):
            self.assertTrue(signed.verify(ml))
            # The scheme of the node itself is always accepted. The other one is not.
            self.assertFalse(signed.verify(ed))

    def test_both_schemes_are_accepted_by_default(self):
        keys = _keys()
        with configured():
            for private in keys.values():
                self.assertTrue(signed.verify(signed.wrap_with(_peer(), private)))

    def test_an_unknown_scheme_reads_as_not_signed(self):
        keys = _keys()
        with configured():
            message = signed.wrap_with(_peer(), keys["ed25519"])
            body = celaut.Signed.Body.FromString(message.body)
            body.scheme.formal.clear()
            unknown = celaut.Signed(body=body.SerializeToString(), signature=message.signature)
            self.assertFalse(signed.verify(unknown))
            other = celaut.Signed.Body()
            other.CopyFrom(celaut.Signed.Body.FromString(message.body))
            other.scheme.tags[:] = ["rsa"]
            other.scheme.prose = "rsa"
            other.scheme.formal.clear()
            self.assertFalse(signed.verify(celaut.Signed(
                body=other.SerializeToString(), signature=message.signature)))

    def test_the_minimum_scheme_refuses_a_weaker_scheme(self):
        keys = _keys()
        with configured():
            ml = signed.wrap_with(_peer(), keys["ml-dsa-87"])
            ed = signed.wrap_with(_peer(), keys["ed25519"])
        with configured(SCHEME="ml-dsa-87", MIN_SCHEME="ml-dsa-87"):
            self.assertTrue(signed.verify(ml))
            self.assertFalse(signed.verify(ed))
        with configured(SCHEME="ml-dsa-87", MIN_SCHEME="ed25519"):
            self.assertTrue(signed.verify(ml))
            self.assertTrue(signed.verify(ed))

    def test_a_minimum_that_is_stronger_than_the_scheme_of_the_node_raises(self):
        with configured(SCHEME="ed25519", MIN_SCHEME="ml-dsa-87"):
            with self.assertRaises(schemes.UnknownScheme):
                schemes.accepted()

    def test_a_peer_of_each_scheme_has_its_peer_id_as_signer(self):
        for scheme_id, private in _keys().items():
            with configured():
                message = signed.wrap_with(_peer(), private)
                self.assertEqual(ni._keypair(MNEMONIC, scheme_id)[0], signed.signer_hex(message))


@unittest.skipIf(IMPORT_ERROR is not None, f"environment: {IMPORT_ERROR}")
@unittest.skipIf(mldsa is None, "this cryptography has no ML-DSA")
class TheTlsCertificateTests(unittest.TestCase):
    """The certificate holds the whole public key and the signature, in each scheme."""

    def test_a_certificate_proves_the_peer_id_in_each_scheme(self):
        from cryptography import x509
        from cryptography.hazmat.primitives import serialization
        from src.identity import tls_identity
        for scheme_id in schemes.SCHEMES:
            with configured(SCHEME=scheme_id), unittest.mock.patch.object(
                    ni, "get_identity_mnemonic", return_value=MNEMONIC):
                key_hex = ni.get_node_public_key_hex()
                certificate_pem, _ = tls_identity._build_certificate(key_hex)
                der = x509.load_pem_x509_certificate(certificate_pem).public_bytes(
                    serialization.Encoding.DER)
                self.assertEqual(key_hex, tls_identity.peer_id_from_certificate(der))

    def test_a_certificate_of_a_scheme_that_is_not_accepted_is_refused(self):
        from cryptography import x509
        from cryptography.hazmat.primitives import serialization
        from src.identity import tls_identity
        with configured(SCHEME="ml-dsa-87"), unittest.mock.patch.object(
                ni, "get_identity_mnemonic", return_value=MNEMONIC):
            certificate_pem, _ = tls_identity._build_certificate(ni.get_node_public_key_hex())
        der = x509.load_pem_x509_certificate(certificate_pem).public_bytes(serialization.Encoding.DER)
        with configured(SCHEME="ed25519", ACCEPT_SCHEMES=["ed25519"]):
            with self.assertRaises(tls_identity.CertificateError):
                tls_identity.peer_id_from_certificate(der)


if __name__ == "__main__":
    unittest.main()
