"""The bibliography that the packer writes, and the formal at a repeated place (REASON 2.9, #697)."""
import unittest

from protos import celaut_pb2 as celaut
from src.utils import descriptor_file as df
from src.utils import policies
from src.utils.ledger_descriptors import bitcoin_payment_ledger


def _filesystem(entries: int) -> celaut.Service.Container.Filesystem:
    fs = celaut.Service.Container.Filesystem()
    for i in range(entries):
        branch = fs.branch.add(name=f"f{i}", file=b"x")
        branch.policies.append(policies.make(policies.READ_MODE, b"ro"))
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
            self.assertEqual(bytes(d.formal), bytes(full_before.formal))
            self.assertEqual(list(d.tags), [])
            self.assertEqual(d.prose, "")
        self.assertEqual(list(full), [bytes(full_before.formal)])
        self.assertEqual(full[bytes(full_before.formal)], full_before)

    def test_a_descriptor_at_one_place_does_not_change(self):
        fs = _filesystem(1)
        before = fs.SerializeToString()
        full = {}
        df.keep_formal_of_repeated(fs, full)
        self.assertEqual(fs.SerializeToString(), before)
        self.assertEqual(full, {})

    def test_the_bibliography_holds_the_full_descriptor_one_time(self):
        fs = _filesystem(4)
        full = {}
        df.keep_formal_of_repeated(fs, full)
        entries = df.message_bibliography([fs], full)
        formal = next(iter(full))
        same = [e for e in entries if bytes(e.formal) == formal]
        self.assertEqual(same, [full[formal]])
        formals = [bytes(e.formal) for e in entries]
        self.assertEqual(formals, sorted(set(formals)))

    def test_the_bibliography_of_a_service_is_the_full_closure_with_the_documents(self):
        # A contract on the Bitcoin ledger: the closure of the ledger has documents.
        contract = celaut.Contract(ledger=bitcoin_payment_ledger())
        formal = bytes(contract.ledger.formal)
        entries = df.message_bibliography([contract])
        rels = [r for _f, r in df.bibliography([formal], strict=False)]
        self.assertEqual([bytes(e.formal) for e in entries],
                         [bytes(df.load_message(r).formal) for r in rels])
        self.assertTrue(any(df.is_document(r) for r in rels))

    def test_without_documents_the_bibliography_has_no_document(self):
        fs = _filesystem(1)
        formal = bytes(fs.branch[0].policies[0].descriptor.formal)
        entries = df.message_bibliography([fs], documents=False)
        rels = [r for _f, r in df.bibliography([formal], documents=False, strict=False)]
        self.assertEqual(len(entries), len(rels))
        self.assertFalse(any(df.is_document(r) for r in rels))

    def test_the_same_service_gives_the_same_bibliography(self):
        one = df.message_bibliography([_filesystem(2)])
        two = df.message_bibliography([_filesystem(2)])
        self.assertEqual([e.SerializeToString() for e in one],
                         [e.SerializeToString() for e in two])

    def test_the_bibliography_field_is_not_a_place(self):
        service = celaut.Service()
        service.bibliography.add().CopyFrom(policies.make(policies.READ_MODE, b"ro").descriptor)
        self.assertEqual(list(df.descriptor_places(service)), [])


if __name__ == "__main__":
    unittest.main()
