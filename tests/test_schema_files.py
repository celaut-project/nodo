"""The schema files (contract/descriptors/schemas/REASON.md) and the documents of the
extracts of the proto: the files hold what contract/scripts/schemas.py writes, each
document that a schema names exists, and no file is stale."""
import os
import unittest

from src.utils import descriptor_file as df
from contract.scripts import schemas as script

ROOT = os.path.abspath(df.ROOT)


def _is_schema(rel: str) -> bool:
    return rel.startswith(script.SCHEMAS + "/") and rel.endswith(df.SUFFIX)


def _is_extract(rel: str) -> bool:
    return (rel.startswith(df.DOCUMENTS + "/") and rel.endswith(df.SUFFIX)
            and "-proto-" in os.path.basename(rel))


def _committed(keep) -> set:
    found = set()
    for base, _, names in os.walk(ROOT):
        for name in names:
            rel = os.path.relpath(os.path.join(base, name), ROOT)
            if keep(rel):
                found.add(rel)
    return found


class SchemaFilesTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.generated = script.files()

    def test_each_file_is_current(self):
        for rel, data in sorted(self.generated.items()):
            with self.subTest(file=rel):
                path = os.path.join(ROOT, rel)
                self.assertTrue(os.path.exists(path),
                                f"{rel} is missing: run python -m contract.scripts.schemas")
                with open(path, "rb") as f:
                    self.assertEqual(f.read(), data,
                                     "run: python -m contract.scripts.schemas")

    def test_each_type_has_a_schema_file(self):
        for type_name in script.TYPES:
            with self.subTest(type=type_name):
                rel = f"{script.SCHEMAS}/{type_name}{df.SUFFIX}"
                self.assertIn(rel, self.generated)
                self.assertTrue(os.path.exists(os.path.join(ROOT, rel)))

    def test_no_file_is_stale(self):
        expected = set(self.generated)
        self.assertEqual(_committed(_is_schema) - expected, set())
        self.assertEqual(_committed(_is_extract) - expected, set())

    def test_each_document_of_a_schema_exists(self):
        for type_name in script.TYPES:
            with self.subTest(type=type_name):
                formal = df.read(os.path.join(
                    ROOT, script.SCHEMAS, type_name + df.SUFFIX)).formal
                ids = df.formal_value(formal, "documents").split(",")
                self.assertTrue(ids)
                for fid in ids:
                    self.assertIsNotNone(df.resolve(fid), f"no document for {fid}")

    def test_the_stone_in_each_schema_is_the_stone_of_the_repository(self):
        stone = df.file_id(script.STONE_DOCUMENT)
        for type_name in script.TYPES:
            with self.subTest(type=type_name):
                formal = df.read(os.path.join(
                    ROOT, script.SCHEMAS, type_name + df.SUFFIX)).formal
                self.assertEqual(df.formal_value(formal, "base"), stone)

    def test_each_extract_ends_with_the_stone(self):
        stone = df.file_id(script.STONE_DOCUMENT)
        for rel in sorted(_committed(_is_extract)):
            with self.subTest(file=rel):
                formal = df.read(os.path.join(ROOT, rel)).formal
                self.assertTrue(formal.endswith(b"\nrefs=" + stone.encode()))


if __name__ == "__main__":
    unittest.main()
