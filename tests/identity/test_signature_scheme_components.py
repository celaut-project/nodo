"""The signature scheme of a signed message (REASON 6.2).

The contract has no ``Peer.SignatureScheme`` and no list of components. The scheme of
a signature is one ``Descriptor`` in ``Signed.Body.scheme``. A node compares it by the
bytes of its formal, never by its tags or its prose: a scheme that this node does not
know reads as not signed (``Signed.signature``).
"""
import unittest

IMPORT_ERROR = None
try:
    from cryptography.hazmat.primitives.asymmetric import ed25519
    from protos import celaut_pb2 as celaut
    from src.identity import node_identity as ni
    from src.identity import signed
    from src.utils import descriptor_file
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc


def _key():
    return ed25519.Ed25519PrivateKey.from_private_bytes(bytes(range(32)))


def _signed_with_scheme(scheme):
    """A Signed Amount of the vector key, with ``scheme`` in its body."""
    body = signed.body_for(celaut.Amount(n="1"), signed.public_bytes(_key()))
    body.scheme.CopyFrom(scheme)
    data = body.SerializeToString()
    return celaut.Signed(body=data, signature=_key().sign(data))


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class TheSchemeIsOneDescriptorTests(unittest.TestCase):

    def test_the_contract_has_no_scheme_in_the_peer(self):
        self.assertFalse(hasattr(celaut.Peer, "SignatureScheme"))
        self.assertNotIn("signature_scheme", celaut.Peer.DESCRIPTOR.fields_by_name)

    def test_the_node_reads_its_scheme_from_the_file_of_the_contract(self):
        scheme = signed.signature_scheme()
        on_disk = descriptor_file.load_message(signed.ED25519_REL)
        self.assertEqual(bytes(scheme.formal), bytes(on_disk.formal))
        self.assertTrue(scheme.formal)

    def test_the_formal_states_its_parameters(self):
        parsed = ni.parse_component_formal(bytes(signed.signature_scheme().formal))
        self.assertEqual(parsed["curve"], "edwards25519")
        self.assertEqual(parsed["spec"], "RFC8032")

    def test_each_signed_body_names_the_scheme(self):
        body = celaut.Signed.Body.FromString(signed.wrap_with(celaut.Amount(n="1"), _key()).body)
        self.assertEqual(body.scheme, signed.signature_scheme())

    def test_the_old_comparison_of_components_is_gone(self):
        for name in ("node_signature_scheme", "declare_signature_scheme",
                     "same_signature_scheme", "speaks_our_signature_scheme",
                     "SIGNATURE_SCHEME_COMPONENTS"):
            self.assertFalse(hasattr(ni, name), name)


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class TheFormalDecidesTests(unittest.TestCase):

    def test_our_scheme_is_known(self):
        self.assertTrue(signed.knows_scheme(signed.signature_scheme()))
        self.assertTrue(signed.verify(_signed_with_scheme(signed.signature_scheme())))

    def test_other_tags_and_prose_do_not_change_the_scheme(self):
        scheme = signed.signature_scheme()
        scheme.tags[:] = ["another-name"]
        scheme.prose = "another text"
        self.assertTrue(signed.knows_scheme(scheme))
        self.assertTrue(signed.verify(_signed_with_scheme(scheme)))

    def test_our_tags_with_another_formal_are_another_scheme(self):
        scheme = signed.signature_scheme()
        scheme.formal = bytes(scheme.formal) + b"prehash=sha512\n"
        self.assertFalse(signed.knows_scheme(scheme))
        self.assertFalse(signed.verify(_signed_with_scheme(scheme)))

    def test_tags_with_no_formal_are_not_a_scheme(self):
        scheme = celaut.Descriptor(tags=list(signed.signature_scheme().tags))
        self.assertFalse(signed.knows_scheme(scheme))
        self.assertFalse(signed.verify(_signed_with_scheme(scheme)))

    def test_no_scheme_is_not_signed(self):
        self.assertFalse(signed.verify(_signed_with_scheme(celaut.Descriptor())))


if __name__ == "__main__":
    unittest.main()
