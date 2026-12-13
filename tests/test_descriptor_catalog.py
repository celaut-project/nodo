"""The helpers of ``descriptor_file`` that a consumer of a wire descriptor uses.

``equal`` compares two descriptors by structure, each in its own bibliography. ``None`` is the
bibliography of a descriptor in catalog form (a reference indexes ``files()``). ``extras``
puts descriptors that are not files into a bibliography. ``formal_text`` gives the authoring
text back, and ``local_hash`` is a key of this node, not a part of the contract.
"""
import os
import unittest

from tests.config_bootstrap import load_example_config

load_example_config()

from protos import celaut_pb2 as celaut  # noqa: E402
from src.utils import descriptor_file, formal_parts  # noqa: E402

SETTING = "classes/setting.descriptor"
GATEWAY = "protocols/address/celaut-gateway.descriptor"


def _text(text):
    descriptor = celaut.Descriptor()
    descriptor.formal.add().text = text
    return descriptor


def _wire(rel):
    """The file ``rel`` as a descriptor behind a bibliography of its own."""
    holder = celaut.Signed.Body(context=descriptor_file.load_message(rel))
    entries = descriptor_file.message_bibliography([holder])
    return holder.context, entries


class CatalogViewTests(unittest.TestCase):
    def test_an_entry_is_the_file_with_the_same_index(self):
        view = descriptor_file.catalog_view()
        self.assertEqual(len(view), len(descriptor_file.files()))
        i = view.rels.index(SETTING)
        self.assertEqual(view[i], descriptor_file.load_message(SETTING))

    def test_an_index_out_of_range_is_an_error(self):
        view = descriptor_file.catalog_view()
        with self.assertRaises(IndexError):
            view[len(view)]
        with self.assertRaises(IndexError):
            view[-1]

    def test_the_extras_come_after_the_files(self):
        extra = _text(b"made-up")
        view = descriptor_file.catalog_view(extras=[extra])
        self.assertEqual(len(view), len(descriptor_file.files()) + 1)
        self.assertEqual(view[len(view) - 1], extra)

    def test_the_documents_are_the_files_of_the_folder_and_the_extras_of_its_form(self):
        document = celaut.Descriptor()
        document.formal.add().text = b"text"
        document.formal.add().ref = 0
        view = descriptor_file.catalog_view(extras=[document, _text(b"x")])
        found = view.documents()
        self.assertIn(len(view) - 2, found)
        self.assertNotIn(len(view) - 1, found)
        for i, rel in enumerate(view.rels):
            self.assertEqual(i in found, descriptor_file.is_document(rel), rel)


class EqualTests(unittest.TestCase):
    def test_a_file_is_equal_to_itself_in_catalog_form_and_behind_a_bibliography(self):
        catalog = descriptor_file.load_message(GATEWAY)
        wire, entries = _wire(GATEWAY)
        self.assertNotEqual(list(catalog.formal), list(wire.formal))
        self.assertTrue(descriptor_file.equal(wire, entries, catalog, None))
        self.assertTrue(descriptor_file.equal(catalog, None, wire, entries))

    def test_tags_and_prose_do_not_count(self):
        a, entries = _wire(SETTING)
        b = celaut.Descriptor()
        b.CopyFrom(a)
        b.tags[:] = ["other"]
        b.prose = "other"
        self.assertTrue(descriptor_file.equal(a, entries, b, entries))

    def test_one_other_byte_is_not_equal(self):
        a, entries = _wire(GATEWAY)
        b = celaut.Descriptor()
        b.CopyFrom(a)
        text = next(p for p in reversed(b.formal) if p.WhichOneof("part") == "text")
        text.text = text.text + b"x"
        self.assertFalse(descriptor_file.equal(a, entries, b, entries))

    def test_a_text_is_not_equal_to_a_reference_with_the_same_text_behind_it(self):
        _wire_setting, entries = _wire(SETTING)
        inline = _text(formal_parts.from_parts(_wire_setting, entries))
        self.assertFalse(descriptor_file.equal(_wire_setting, entries, inline, []))

    def test_the_bibliography_decides_what_a_reference_names(self):
        a = celaut.Descriptor()
        a.formal.add().ref = 0
        one, two = [_text(b"one")], [_text(b"two")]
        self.assertTrue(descriptor_file.equal(a, one, a, one))
        self.assertFalse(descriptor_file.equal(a, one, a, two))

    def test_a_reference_with_no_entry_raises(self):
        a = celaut.Descriptor()
        a.formal.add().ref = 0
        with self.assertRaises(formal_parts.FormalPartsError):
            descriptor_file.equal(a, [], a, [])


class ExtrasTests(unittest.TestCase):
    def test_an_extra_that_a_place_names_goes_in_the_bibliography(self):
        first_extra = len(descriptor_file.files())
        document = celaut.Descriptor(tags=["made-up"])
        document.formal.add().text = b"a document"
        place = celaut.Descriptor()
        place.formal.add().text = b"see="
        place.formal.add().ref = first_extra
        body = celaut.Signed.Body(context=place)
        entries = descriptor_file.message_bibliography([body], extras=[document])
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0].tags, ["made-up"])
        self.assertEqual(bytes(entries[0].formal[0].text), b"a document")
        self.assertEqual(body.context.formal[1].ref, 0)

    def test_an_extra_that_nothing_names_is_left_out(self):
        document = _text(b"a document")
        body = celaut.Signed.Body(context=descriptor_file.load_message(SETTING))
        entries = descriptor_file.message_bibliography([body], extras=[document])
        self.assertNotIn(b"a document", [bytes(e.formal[0].text) for e in entries])

    def test_a_reference_past_the_extras_is_an_error(self):
        place = celaut.Descriptor()
        place.formal.add().ref = len(descriptor_file.files()) + 1
        with self.assertRaises(descriptor_file.DescriptorFileError):
            descriptor_file.message_bibliography([celaut.Signed.Body(context=place)], extras=[_text(b"x")])


class TextAndHashTests(unittest.TestCase):
    def test_the_text_of_a_file_is_its_formal_in_both_forms(self):
        for rel in (SETTING, GATEWAY, "documents/stone.descriptor"):
            with self.subTest(rel):
                formal = descriptor_file.read(os.path.join(descriptor_file.ROOT, rel)).formal
                self.assertEqual(descriptor_file.formal_text(descriptor_file.load_message(rel)), formal)
        wire, entries = _wire(GATEWAY)
        formal = descriptor_file.read(os.path.join(descriptor_file.ROOT, GATEWAY)).formal
        self.assertEqual(descriptor_file.formal_text(wire, entries), formal)

    def test_equal_descriptors_have_one_local_hash_in_any_bibliography(self):
        wire, entries = _wire(GATEWAY)
        catalog = descriptor_file.load_message(GATEWAY)
        self.assertEqual(descriptor_file.local_hash(wire, entries),
                         descriptor_file.local_hash(catalog, None))
        self.assertNotEqual(descriptor_file.local_hash(wire, entries),
                            descriptor_file.local_hash(descriptor_file.load_message(SETTING), None))


if __name__ == "__main__":
    unittest.main()
