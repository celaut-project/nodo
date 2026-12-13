"""The line ``language`` of a schema names documents by their ids (``schemas/REASON.md``)."""
import unittest

from src.identity import schemas
from src.utils import descriptor_file


class SchemaLanguageTests(unittest.TestCase):
    def test_the_language_is_the_ids_of_two_documents(self):
        bibliography = descriptor_file.catalog_view(extras=schemas.documents("celaut.Peer"))
        value = descriptor_file.formal_value(
            descriptor_file.formal_text(schemas.schema("celaut.Peer"), bibliography), "language")
        ids = value.split(",")
        self.assertEqual(len(ids), 2)
        self.assertEqual(ids, sorted(ids))
        found = {descriptor_file.resolve(fid) for fid in ids}
        self.assertEqual(found, set(schemas.LANGUAGE_DOCUMENTS))
        for rel in found:
            self.assertTrue(descriptor_file.is_document(rel))


if __name__ == "__main__":
    unittest.main()
