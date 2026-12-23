"""``descriptor_file.into_catalog_form``: a message goes from any bibliography to catalog form."""
import unittest

from protos import celaut_pb2 as celaut
from src.utils import descriptor_file as df
from src.utils.formal_parts import FormalPartsError
from tests.bibliography_helper import broken, reversed_bibliography, with_bibliography

HOPS = "policies/tunnel_request/remaining-hops.descriptor"
TCP = "protocols/address/tcp.descriptor"


def _guard(*descriptors, bibliography=()):
    return celaut.RecursionGuard(
        policies=[celaut.Policy(descriptor=d) for d in descriptors], bibliography=bibliography)


def _foreign():
    """A guard of another node: its one formal names a descriptor that this node has not,
    and that one names a file of the contract."""
    tcp = celaut.RecursionGuard(policies=[celaut.Policy(descriptor=df.load_message(TCP))])
    entries = df.message_bibliography([tcp])
    entries.append(tcp.policies[0].descriptor)
    foreign = celaut.Descriptor(tags=["foreign"])
    foreign.formal.add().text = b"over "
    foreign.formal.add().ref = len(entries) - 1
    entries.append(foreign)
    place = celaut.Descriptor()
    place.formal.add().text = b"mine "
    place.formal.add().ref = len(entries) - 1
    return _guard(place, bibliography=entries)


class IntoCatalogFormTests(unittest.TestCase):

    def test_a_file_of_the_contract_gets_its_catalog_form_from_each_order(self):
        expected = _guard(df.load_message(HOPS), df.load_message(TCP))
        sent = with_bibliography(_guard(df.load_message(HOPS), df.load_message(TCP)))
        for message in (sent, reversed_bibliography(sent)):
            extras = []
            df.into_catalog_form(message, message.bibliography, extras)
            self.assertEqual(list(message.policies), list(expected.policies))
            self.assertEqual(extras, [])

    def test_catalog_form_does_not_change(self):
        message = _guard(df.load_message(HOPS))
        for bibliography in (None, df.catalog_view()):
            df.into_catalog_form(message, bibliography)
            self.assertEqual(message, _guard(df.load_message(HOPS)))

    def test_an_entry_that_is_not_a_file_is_kept_in_the_extras(self):
        sent = _foreign()
        for message in (sent, reversed_bibliography(sent)):
            extras = []
            out = _guard(message.policies[0].descriptor, message.policies[0].descriptor)
            df.into_catalog_form(out, message.bibliography, extras)
            # The same entry of another artifact is not a second extra.
            again = _guard(sent.policies[0].descriptor)
            df.into_catalog_form(again, sent.bibliography, extras)
            self.assertEqual(again.policies[0], out.policies[0])
            self.assertEqual([list(e.tags) for e in extras], [["foreign"]])
            out.bibliography.extend(df.message_bibliography([out], extras=extras))
            df.validate(out)
            self.assertTrue(df.equal(out.policies[1].descriptor, out.bibliography,
                                     sent.policies[0].descriptor, sent.bibliography))

    def test_with_no_extras_a_formal_with_no_place_is_unknown_and_not_another_one(self):
        sent = _foreign()
        extras = []
        in_view = _guard(sent.policies[0].descriptor)
        df.into_catalog_form(in_view, sent.bibliography, extras)
        view = df.catalog_view(extras=extras)
        direct = _guard(sent.policies[0].descriptor)
        df.into_catalog_form(direct, sent.bibliography)
        df.into_catalog_form(in_view, view)
        self.assertEqual(direct.policies[0], in_view.policies[0])
        self.assertTrue(direct.policies[0].descriptor.formal[0].text.startswith(b"unknown formal "))
        self.assertEqual(len(direct.policies[0].descriptor.formal), 1)

    def test_a_formal_with_no_reference_stays_as_it_is(self):
        text = celaut.Descriptor()
        text.formal.add().text = b"a protocol of the author"
        message = _guard(text)
        df.into_catalog_form(message, [])
        self.assertEqual(message.policies[0].descriptor, text)

    def test_a_bibliography_that_is_not_valid_is_refused(self):
        for name, bad in broken(with_bibliography(_guard(df.load_message(HOPS)))):
            with self.subTest(name), self.assertRaises(FormalPartsError):
                df.into_catalog_form(bad, bad.bibliography, [])


if __name__ == "__main__":
    unittest.main()
