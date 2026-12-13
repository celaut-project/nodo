"""The bibliography of a ``Signed.Body`` (REASON 2.9) and the rule of the reader.

A descriptor on the wire has a formal that is a list of parts. A reference part is an index
into ``Signed.Body.bibliography``, and it holds no digest. The writer chooses the order of
the entries and the order has no meaning. The reader compares a descriptor by structure.

The bibliography is in the signed bytes. A reader opens a body only if the references of
the context, of the scheme and of each descriptor of the content have an entry, the entries
have no cycle, and each formal is in normal form.
"""
import unittest

IMPORT_ERROR = None
try:
    from tests.config_bootstrap import load_example_config
    load_example_config()
    from cryptography.hazmat.primitives.asymmetric import ed25519
    from protos import celaut_pb2 as celaut
    from src.identity import schemas, signed
    from src.utils import descriptor_file
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc

LIMIT = "limits/"


def _key():
    return ed25519.Ed25519PrivateKey.from_private_bytes(bytes(range(32)))


def _limit_file():
    rel = next(r for r in descriptor_file.files() if r.startswith(LIMIT))
    return rel


def _peer():
    """A ``Peer`` with one limit whose descriptor is a file of the contract (catalog form)."""
    peer = celaut.Peer(ts=7)
    limit = peer.limits.add(value=10)
    limit.descriptor.CopyFrom(descriptor_file.load_message(_limit_file()))
    return peer


def _body(signed_message):
    return celaut.Signed.Body.FromString(signed_message.body)


def _resign(body):
    data = body.SerializeToString()
    return celaut.Signed(body=data, signature=_key().sign(data))


def _refs(descriptor):
    return [p.ref for p in descriptor.formal if p.WhichOneof("part") == "ref"]


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class TheWriterTests(unittest.TestCase):

    def test_the_body_holds_what_the_descriptors_name(self):
        body = _body(signed.wrap_with(_peer(), _key()))
        self.assertGreater(len(body.bibliography), 0)
        # Each reference of the context, the scheme and the content has an entry.
        content = celaut.Peer.FromString(body.content)
        places = [body.context, body.scheme] + signed.descriptors_in(content)
        for descriptor in places:
            for ref in _refs(descriptor):
                self.assertLess(ref, len(body.bibliography))

    def test_a_descriptor_of_the_content_is_equal_to_its_file_behind_the_bibliography(self):
        body = _body(signed.wrap_with(_peer(), _key()))
        read = celaut.Peer.FromString(body.content).limits[0].descriptor
        expected = descriptor_file.load_message(_limit_file())
        self.assertTrue(descriptor_file.equal(read, body.bibliography, expected, None))

    def test_the_wire_form_has_no_digest(self):
        body = _body(signed.wrap_with(_peer(), _key()))
        for entry in body.bibliography:
            for part in entry.formal:
                self.assertIn(part.WhichOneof("part"), ("text", "ref"))
        # A reference is an index: a small number, not an id.
        self.assertTrue(all(ref < len(body.bibliography)
                            for d in body.bibliography for ref in _refs(d)))

    def test_each_entry_is_there_one_time(self):
        body = _body(signed.wrap_with(_peer(), _key()))
        keys = [descriptor_file.local_hash(d, body.bibliography) for d in body.bibliography]
        self.assertEqual(len(keys), len(set(keys)))

    def test_the_same_content_gives_the_same_bytes(self):
        self.assertEqual(signed.wrap_with(_peer(), _key()).body,
                         signed.wrap_with(_peer(), _key()).body)

    def test_the_content_of_the_caller_does_not_change(self):
        peer = _peer()
        before = peer.SerializeToString()
        signed.wrap_with(peer, _key())
        self.assertEqual(peer.SerializeToString(), before)

    def test_the_documents_of_the_schema_are_in_the_bibliography(self):
        body = _body(signed.wrap_with(_peer(), _key()))
        texts = [bytes(d.formal[0].text) for d in body.bibliography
                 if len(d.formal) == 2 and d.formal[0].WhichOneof("part") == "text"]
        for _rel, text in schemas._extracts("celaut.Peer"):
            self.assertIn(text, texts)


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class TheReaderTests(unittest.TestCase):

    def test_a_body_with_its_bibliography_opens(self):
        opened = signed.open_signed(signed.wrap_with(_peer(), _key()), celaut.Peer)
        self.assertIsNotNone(opened)
        self.assertEqual(opened.content.ts, 7)

    def test_the_other_type_does_not_open(self):
        self.assertIsNone(signed.open_signed(signed.wrap_with(_peer(), _key()), celaut.Client))

    def test_a_copy_without_the_bibliography_does_not_verify(self):
        original = signed.wrap_with(_peer(), _key())
        body = _body(original)
        del body.bibliography[:]
        stripped = celaut.Signed(body=body.SerializeToString(), signature=original.signature)
        self.assertFalse(signed.verify(stripped))

    def test_a_body_signed_with_no_bibliography_is_not_a_peer(self):
        body = _body(signed.wrap_with(_peer(), _key()))
        del body.bibliography[:]
        again = _resign(body)
        # The scheme names an entry, and there is none: the scheme is unknown.
        self.assertFalse(signed.verify(again))
        self.assertIsNone(signed.open_signed(again, celaut.Peer))

    def test_the_order_of_the_entries_has_no_meaning(self):
        body = _body(signed.wrap_with(_peer(), _key()))
        size = len(body.bibliography)
        where = {old: size - 1 - old for old in range(size)}
        entries = []
        for entry in reversed(list(body.bibliography)):
            copy = celaut.Descriptor.FromString(entry.SerializeToString())
            for part in copy.formal:
                if part.WhichOneof("part") == "ref":
                    part.ref = where[part.ref]
            entries.append(copy)
        for descriptor in (body.context, body.scheme):
            for part in descriptor.formal:
                if part.WhichOneof("part") == "ref":
                    part.ref = where[part.ref]
        content = celaut.Peer.FromString(body.content)
        for descriptor in signed.descriptors_in(content):
            for part in descriptor.formal:
                if part.WhichOneof("part") == "ref":
                    part.ref = where[part.ref]
        body.content = content.SerializeToString()
        del body.bibliography[:]
        body.bibliography.extend(entries)
        opened = signed.open_signed(_resign(body), celaut.Peer)
        self.assertIsNotNone(opened)

    def _with_content_part(self, change):
        body = _body(signed.wrap_with(_peer(), _key()))
        content = celaut.Peer.FromString(body.content)
        change(content.limits[0].descriptor, body)
        body.content = content.SerializeToString()
        return _resign(body)

    def test_a_ref_out_of_range_is_refused(self):
        def change(descriptor, body):
            descriptor.formal.add().ref = len(body.bibliography)
        self.assertIsNone(signed.open_signed(self._with_content_part(change), celaut.Peer))

    def test_an_empty_text_part_is_refused(self):
        def change(descriptor, body):
            descriptor.formal.add().text = b""
        self.assertIsNone(signed.open_signed(self._with_content_part(change), celaut.Peer))

    def test_two_text_parts_in_a_row_are_refused(self):
        def change(descriptor, body):
            del descriptor.formal[:]
            descriptor.formal.add().text = b"a"
            descriptor.formal.add().text = b"b"
        self.assertIsNone(signed.open_signed(self._with_content_part(change), celaut.Peer))

    def test_a_cycle_in_the_bibliography_is_refused(self):
        body = _body(signed.wrap_with(_peer(), _key()))
        # The first entry names itself.
        body.bibliography[0].formal.add().ref = 0
        self.assertIsNone(signed.open_signed(_resign(body), celaut.Peer))

    def test_a_descriptor_of_another_text_is_not_the_scheme(self):
        body = _body(signed.wrap_with(_peer(), _key()))
        del body.scheme.formal[:]
        body.scheme.formal.add().text = b"name=another"
        self.assertFalse(signed.verify(_resign(body)))


if __name__ == "__main__":
    unittest.main()
