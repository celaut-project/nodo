"""The bibliography that the packer writes, and the formal at a repeated place (REASON 2.9, #697)."""
import os
import unittest

from protos import celaut_pb2 as celaut
from src.utils import descriptor_file as df
from src.utils import formal_parts as fp

READ_MODE = "policies/filesystem_root/read_mode.descriptor"
WAKE = "policies/api_slot/wake.descriptor"
MEMORY = "quantities/resources/memory.descriptor"


def _policy(rel: str, value: bytes = b"ro") -> celaut.Policy:
    return celaut.Policy(descriptor=df.load_message(rel), value=value)


def _filesystem(entries: int) -> celaut.Service.Container.Filesystem:
    fs = celaut.Service.Container.Filesystem()
    for i in range(entries):
        branch = fs.branch.add(name=f"f{i}", file=b"x")
        branch.policies.append(_policy(READ_MODE))
    return fs


class KeepFormalOfRepeatedTests(unittest.TestCase):

    def test_a_repeated_descriptor_keeps_only_its_formal_and_one_full_copy(self):
        fs = _filesystem(3)
        full_before = celaut.Descriptor()
        full_before.CopyFrom(fs.branch[0].policies[0].descriptor)
        self.assertTrue(full_before.prose)
        full = {}
        df.keep_formal_of_repeated(fs, full)
        for branch in fs.branch:
            d = branch.policies[0].descriptor
            self.assertEqual(list(d.formal), list(full_before.formal))
            self.assertEqual(list(d.tags), [])
            self.assertEqual(d.prose, "")
        self.assertEqual(list(full), [df.formal_key(full_before)])
        self.assertEqual(full[df.formal_key(full_before)], full_before)

    def test_a_descriptor_at_one_place_does_not_change(self):
        fs = _filesystem(1)
        before = fs.SerializeToString()
        full = {}
        df.keep_formal_of_repeated(fs, full)
        self.assertEqual(fs.SerializeToString(), before)
        self.assertEqual(full, {})


class MessageBibliographyTests(unittest.TestCase):

    def test_the_full_descriptor_is_in_the_bibliography_one_time(self):
        fs = _filesystem(4)
        full = {}
        df.keep_formal_of_repeated(fs, full)
        entries = df.message_bibliography([fs], full)
        places = list(df.descriptor_places(fs))
        fp.validate([p for p in places], entries)
        same = [e for e in entries if fp.equal(e, entries, places[0], entries)]
        self.assertEqual(len(same), 1)
        self.assertTrue(same[0].prose)
        # Each place is equal to its entry, by structure.
        for place in places:
            self.assertTrue(fp.equal(place, entries, same[0], entries))

    def test_the_bibliography_is_a_valid_closed_post_order_with_the_documents(self):
        policy = _policy(MEMORY)
        formal = df.read(os.path.join(df.ROOT, MEMORY)).formal
        rels = [r for _f, r in df.bibliography([formal])]
        entries = df.message_bibliography([policy])
        fp.validate([policy.descriptor], entries)
        self.assertEqual(len(entries), len(rels))
        self.assertTrue(any(df.is_document(r) for r in rels))
        # Same order as ``bibliography``: each entry holds the file of its position.
        for entry, rel in zip(entries, rels):
            expected = df.read(os.path.join(df.ROOT, rel))
            self.assertEqual(list(entry.tags), expected.tags)
        # A ref points to an entry before the one that holds it.
        for position, entry in enumerate(entries):
            for part in entry.formal:
                if part.WhichOneof("part") == "ref":
                    self.assertLess(part.ref, position)

    def test_the_authoring_formal_comes_back_from_the_wire_form(self):
        for rel in (MEMORY, WAKE, "classes/setting.descriptor"):
            with self.subTest(rel):
                original = df.read(os.path.join(df.ROOT, rel)).formal
                policy = _policy(rel)
                entries = df.message_bibliography([policy])
                back = fp.from_parts(policy.descriptor.formal, entries)
                self.assertEqual(back, original)

    def test_a_list_bibliography_gives_each_entry_the_id_of_its_file(self):
        # #747: the wire does not say which entry is a document, and it need not. A layer
        # that names a descriptor that reaches a document has the text of its file.
        for rel in (MEMORY, "protocols/address/celaut-gateway.descriptor"):
            with self.subTest(rel):
                policy = _policy(rel)
                entries = df.message_bibliography([policy])
                rels = [r for _f, r in df.bibliography([df.read(os.path.join(df.ROOT, rel)).formal])]
                self.assertTrue(any(df.is_document(r) for r in rels))
                self.assertEqual(df.formal_text(policy.descriptor, entries),
                                 df.read(os.path.join(df.ROOT, rel)).formal)
                for entry, entry_rel in zip(entries, rels):
                    self.assertEqual(df.formal_text(entry, entries),
                                     df.read(os.path.join(df.ROOT, entry_rel)).formal)

    def test_a_loaded_document_is_the_exact_bytes_and_the_stone(self):
        rel = next(r for r in df.files() if df.is_document(r) and not r.endswith("stone.descriptor"))
        d = df.read(os.path.join(df.ROOT, rel))
        message = df.load_message(rel)
        self.assertEqual(len(message.formal), 2)
        self.assertEqual(message.formal[0].text, d.formal[:-129])
        self.assertEqual(message.formal[1].WhichOneof("part"), "ref")

    def test_the_same_service_gives_the_same_bibliography(self):
        one = df.message_bibliography([_filesystem(2)])
        two = df.message_bibliography([_filesystem(2)])
        self.assertEqual([e.SerializeToString() for e in one],
                         [e.SerializeToString() for e in two])

    def test_the_places_get_the_indexes_of_the_bibliography(self):
        policy = _policy(WAKE)
        entries = df.message_bibliography([policy])
        refs = [p.ref for p in policy.descriptor.formal if p.WhichOneof("part") == "ref"]
        self.assertTrue(refs)
        self.assertTrue(all(0 <= i < len(entries) for i in refs))

    def test_the_bibliography_cannot_leave_out_documents(self):
        with self.assertRaises(ValueError):
            df.message_bibliography([_filesystem(1)], documents=False)
        with self.assertRaises(ValueError):
            df.bibliography_messages([], documents=False)

    def test_the_bibliography_field_is_not_a_place(self):
        service = celaut.Service()
        service.bibliography.add().CopyFrom(df.load_message(READ_MODE))
        self.assertEqual(list(df.descriptor_places(service)), [])

    def test_bibliography_messages_have_valid_references(self):
        formal = df.read(os.path.join(df.ROOT, MEMORY)).formal
        entries = df.bibliography_messages([formal])
        fp.validate([], entries)
        self.assertEqual(len(entries), len(df.bibliography([formal])))

    def test_an_id_with_no_file_stays_text_and_a_strict_bibliography_refuses_it(self):
        named = "0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:" + "ab" * 32
        d = df.DescriptorFile(["x"], "p", f"class=x\nnote={named}".encode())
        message = df.as_message(d)
        self.assertEqual([p.WhichOneof("part") for p in message.formal], ["text"])
        self.assertEqual(df.bibliography_messages([d.formal], strict=False), [])
        with self.assertRaises(KeyError):
            df.bibliography([d.formal])


if __name__ == "__main__":
    unittest.main()
