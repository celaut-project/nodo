"""The signature scheme of a signed message (REASON 6.2).

The contract has no ``Peer.SignatureScheme`` and no list of components. The scheme of
a signature is one ``Descriptor`` in ``Signed.Body.scheme``. A node compares it by the
structure of its formal (equality with the scheme of ed25519, behind the references of the
bibliography of the body), never by its tags or its prose: a scheme that this node does not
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


def _text(descriptor, bibliography=None):
    return descriptor_file.formal_text(descriptor, bibliography)


def _set_text(descriptor, text):
    """Give ``descriptor`` the formal ``text``, with a reference for each id of a file."""
    parts = descriptor_file.as_message(descriptor_file.DescriptorFile([], "", bytes(text))).formal
    del descriptor.formal[:]
    descriptor.formal.extend(parts)


def _signed_with_scheme(scheme):
    """A Signed Amount of the vector key, with ``scheme`` (in catalog form) in its body.

    The body has the bibliography that holds what the scheme names.
    """
    probe = celaut.Signed.Body(scheme=scheme)
    entries = descriptor_file.message_bibliography([probe])
    body = signed.body_for(celaut.Amount(n="1"), signed.public_bytes(_key()))
    body.scheme.CopyFrom(probe.scheme)
    del body.bibliography[:]
    body.bibliography.extend(entries)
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
        self.assertEqual(scheme, on_disk)
        self.assertEqual(_text(scheme), descriptor_file.read(
            descriptor_file.ROOT + "/" + signed.ED25519_REL).formal)
        self.assertTrue(scheme.formal)

    def test_the_formal_states_its_parameters(self):
        parsed = ni.parse_component_formal(_text(signed.signature_scheme()))
        self.assertEqual(parsed["public_key_bytes"], "32")
        self.assertEqual(parsed["signature_bytes"], "64")
        for key in ("private_key", "public_key", "sign", "verify"):
            self.assertIn(key, parsed)

    def test_each_signed_body_names_the_scheme(self):
        body = celaut.Signed.Body.FromString(signed.wrap_with(celaut.Amount(n="1"), _key()).body)
        # The scheme in the body has the references of the bibliography of the body.
        self.assertTrue(signed.knows_scheme(body.scheme, body.bibliography))
        self.assertEqual(_text(body.scheme, body.bibliography), _text(signed.signature_scheme()))

    def test_the_old_comparison_of_components_is_gone(self):
        for name in ("node_signature_scheme", "declare_signature_scheme",
                     "same_signature_scheme", "speaks_our_signature_scheme",
                     "SIGNATURE_SCHEME_COMPONENTS"):
            self.assertFalse(hasattr(ni, name), name)


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class TheFormalDecidesTests(unittest.TestCase):

    def test_our_scheme_is_known(self):
        self.assertTrue(signed.knows_scheme(signed.signature_scheme(), None))
        self.assertTrue(signed.verify(_signed_with_scheme(signed.signature_scheme())))

    def test_other_tags_and_prose_do_not_change_the_scheme(self):
        scheme = signed.signature_scheme()
        scheme.tags[:] = ["another-name"]
        scheme.prose = "another text"
        self.assertTrue(signed.knows_scheme(scheme, None))
        self.assertTrue(signed.verify(_signed_with_scheme(scheme)))

    def test_our_tags_with_another_formal_are_another_scheme(self):
        scheme = signed.signature_scheme()
        _set_text(scheme, _text(scheme) + b"\nprehash=sha512")
        self.assertFalse(signed.knows_scheme(scheme, None))
        self.assertFalse(signed.verify(_signed_with_scheme(scheme)))

    def test_tags_with_no_formal_are_not_a_scheme(self):
        scheme = celaut.Descriptor(tags=list(signed.signature_scheme().tags))
        self.assertFalse(signed.knows_scheme(scheme, None))
        self.assertFalse(signed.verify(_signed_with_scheme(scheme)))

    def test_a_scheme_with_a_reference_and_no_bibliography_is_unknown(self):
        scheme = signed.signature_scheme()
        self.assertTrue(any(p.WhichOneof("part") == "ref" for p in scheme.formal))
        self.assertFalse(signed.knows_scheme(scheme))
        self.assertFalse(signed.knows_scheme(scheme, []))

    def test_the_scheme_is_the_same_with_the_entries_in_another_order(self):
        probe = celaut.Signed.Body(scheme=signed.signature_scheme())
        entries = list(descriptor_file.message_bibliography([probe]))
        self.assertGreater(len(entries), 1)
        size = len(entries)
        # Reverse the entries and rewrite each reference: the same scheme.
        reversed_entries = []
        for entry in reversed(entries):
            copy = celaut.Descriptor()
            copy.CopyFrom(entry)
            for part in copy.formal:
                if part.WhichOneof("part") == "ref":
                    part.ref = size - 1 - part.ref
            reversed_entries.append(copy)
        for part in probe.scheme.formal:
            if part.WhichOneof("part") == "ref":
                part.ref = size - 1 - part.ref
        self.assertTrue(signed.knows_scheme(probe.scheme, reversed_entries))

    def test_no_scheme_is_not_signed(self):
        self.assertFalse(signed.verify(_signed_with_scheme(celaut.Descriptor())))


if __name__ == "__main__":
    unittest.main()
