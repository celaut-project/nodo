"""The descriptor files of contract/descriptors/ follow contract/descriptors/REASON.md."""
import os
import re
import unittest

from src.utils import descriptor_file as df

ROOT = df.ROOT
# The formals that do not pass the test of the probe yet (contract/TODO.md, section 2),
# so no bibliography can hold what they name. No file is in it now.
NOT_IN_BIBLIOGRAPHY: set = set()
KEY = re.compile(r"^[A-Za-z0-9_.+-]+$")


def STONE_ID() -> str:
    return df.formal_id(df.read(os.path.join(ROOT, df.DOCUMENTS, "stone" + df.SUFFIX)).formal)


def _lines(formal: bytes):
    return formal.decode("utf-8").split("\n")


class FileFormatTests(unittest.TestCase):

    def test_each_document_but_the_stone_ends_with_the_reference_to_the_stone(self):
        # Rule 3.13: each branch of the graph ends at the stone.
        tail = f"\nrefs={STONE_ID()}".encode()
        for rel in df.files():
            if df.is_document(rel) and os.path.basename(rel) != "stone" + df.SUFFIX:
                with self.subTest(rel):
                    self.assertTrue(df.read(os.path.join(ROOT, rel)).formal.endswith(tail))

    def test_each_file_has_the_format_of_a_descriptor_file(self):
        self.assertTrue(df.files(), "no descriptor file found")
        for rel in df.files():
            with self.subTest(rel):
                df.read(os.path.join(ROOT, rel))

    def test_the_reader_refuses_a_file_without_one_marker(self):
        for data in (
            b"tags: a\n\nprose\n",
            b"tags: a\n\n=== formal\nx=1",
            b"prose\n\n=== formal\nx=1\n",
            b"tags: a\r\n\n=== formal\nx=1\n",
            b"tags: a\n\n=== formal\n\n",
        ):
            with self.subTest(data):
                with self.assertRaises(df.DescriptorFileError):
                    df.parse(data)

    def test_the_formal_is_the_bytes_after_the_marker(self):
        d = df.parse(b"tags: memory, ram\n\nThe memory.\n\n=== formal\nclass=resource\nname=memory\n")
        self.assertEqual(d.tags, ["memory", "ram"])
        self.assertEqual(d.prose, "The memory.")
        self.assertEqual(d.formal, b"class=resource\nname=memory")

    def test_the_formal_of_a_document_can_hold_any_byte(self):
        d = df.parse(b"tags: a\n\nA file.\n\n=== formal\nline\r\n\n=== formal\n\x00\n\n")
        self.assertEqual(d.formal, b"line\r\n\n=== formal\n\x00\n")


class FormalRulesTests(unittest.TestCase):

    def test_the_lines_are_sorted_keys_with_no_repeat(self):
        for rel in df.files():
            if df.is_document(rel):
                continue
            with self.subTest(rel):
                self.assertNotIn(b"\r", df.read(os.path.join(ROOT, rel)).formal)
                lines = _lines(df.read(os.path.join(ROOT, rel)).formal)
                keys = []
                for line in lines:
                    key, sep, _ = line.partition("=")
                    self.assertEqual(sep, "=", f"not a key=value line: {line!r}")
                    self.assertRegex(key, KEY)
                    keys.append(key.encode())
                self.assertEqual(keys, sorted(set(keys)))

    def test_each_file_is_in_a_folder_of_its_class(self):
        for rel in df.files():
            folder = os.path.dirname(rel)
            with self.subTest(rel):
                self.assertIn(folder, df.folders(), f"{folder} has no {df.FOLDER_RULES}")
                self.assertIsNotNone(df.folder_class(folder), f"{folder} gives no class")

    def test_a_new_file_has_its_class_and_its_name(self):
        for rel in df.files():
            if df.is_document(rel):
                continue
            with self.subTest(rel):
                pairs = dict(
                    line.split("=", 1) for line in _lines(df.read(os.path.join(ROOT, rel)).formal)
                )
                if df.is_class(rel):
                    self.assertNotIn("class", pairs, "a class descriptor has no line class")
                else:
                    # The line class is the id of the class descriptor of the folder.
                    self.assertEqual(pairs.get("class"), df.folder_class_id(os.path.dirname(rel)))
                if os.path.dirname(rel) == "schemas":
                    # schemas/REASON.md: the ids of the documents tell two schemas apart,
                    # so a schema has no line name (an exception to rule 3.3).
                    self.assertNotIn("name", pairs)
                    continue
                self.assertEqual(os.path.basename(rel), f"{pairs.get('name')}{df.SUFFIX}")

    def test_a_class_descriptor_gives_its_places_and_its_lines(self):
        # classes/REASON.md: the lines name and place, and line.<key> lines whose value
        # starts with must: or can: (the comment of Descriptor in celaut.proto).
        found = [rel for rel in df.files() if df.is_class(rel)]
        self.assertTrue(found)
        for rel in found:
            with self.subTest(rel):
                pairs = dict(
                    line.split("=", 1) for line in _lines(df.read(os.path.join(ROOT, rel)).formal)
                )
                self.assertTrue(pairs.get("place"), "a class descriptor gives its places")
                lines = {k: v for k, v in pairs.items() if k.startswith("line.")}
                self.assertTrue(lines)
                self.assertLessEqual({"name", "place", "refs"}, set(pairs) - set(lines))
                # The line other_lines is the only other line (classes/REASON.md).
                self.assertLessEqual(set(pairs) - set(lines), {"name", "place", "refs", "other_lines"})
                if "other_lines" in pairs:
                    self.assertRegex(pairs["other_lines"], r"^can: \S")
                # The stone, and the lexicons that the words need (classes/REASON.md). The
                # class lexicon names only the stone: a lexicon names it in its line class.
                named_ids = pairs["refs"].split("; ")
                self.assertIn(STONE_ID(), named_ids)
                if rel == os.path.join(df.CLASSES, "lexicon" + df.SUFFIX):
                    self.assertEqual(named_ids, [STONE_ID()])
                for fid in named_ids:
                    if fid != STONE_ID():
                        self.assertTrue(df.is_lexicon(df.resolve(fid) or ""), fid)
                for key, value in lines.items():
                    self.assertRegex(key, r"^line\.[A-Za-z0-9_.+-]+$")
                    self.assertRegex(value, r"^(must|can): \S", key)
                # It names only documents, class descriptors and lexicons (classes/REASON.md).
                for fid in df.references(df.read(os.path.join(ROOT, rel)).formal):
                    named = df.resolve(fid)
                    self.assertTrue(named and (df.is_document(named) or df.is_class(named)
                                               or df.is_lexicon(named)), fid)

    def test_each_formal_has_the_lines_that_its_class_descriptor_says_it_must_have(self):
        must = {}
        for rel in df.files():
            if df.is_class(rel):
                pairs = dict(
                    line.split("=", 1) for line in _lines(df.read(os.path.join(ROOT, rel)).formal)
                )
                must[pairs["name"]] = {
                    k[len("line."):] for k, v in pairs.items()
                    if k.startswith("line.") and v.startswith("must:")
                }
        for rel in df.files():
            if df.is_document(rel) or df.is_class(rel):
                continue
            with self.subTest(rel):
                keys = {line.split("=", 1)[0] for line in _lines(df.read(os.path.join(ROOT, rel)).formal)}
                self.assertLessEqual(must[df.folder_class(os.path.dirname(rel))], keys)

    def test_each_class_with_a_line_class_has_one_class_descriptor(self):
        # The classes document and class have none: their formals have no line class.
        used = {df.folder_class(folder) for folder in df.folders()} - {None, "document", "class"}
        held = {
            os.path.basename(rel)[:-len(df.SUFFIX)] for rel in df.files() if df.is_class(rel)
        }
        self.assertEqual(held, used)
        for name in used:
            with self.subTest(name):
                self.assertEqual(
                    df.class_id(name),
                    df.formal_id(df.read(os.path.join(ROOT, df.CLASSES, name + df.SUFFIX)).formal),
                )

    def test_each_folder_gives_a_known_class_or_is_a_group(self):
        classes = set(re.findall(r"^\| `([a-z-]+)` \|", open(
            os.path.join(ROOT, "REASON.md"), encoding="utf-8").read(), re.MULTILINE))
        self.assertTrue(classes)
        for folder in df.folders():
            cls = df.folder_class(folder)
            if cls is not None:
                with self.subTest(folder):
                    self.assertIn(cls, classes)

    def test_two_files_have_different_formals_unless_they_are_one_descriptor_in_two_places(self):
        # A descriptor that is valid in two places has one file in each folder (REASON 2.1).
        # The bytes are equal, so the file has the same name in another folder.
        seen = {}
        for rel in df.files():
            formal = df.read(os.path.join(ROOT, rel)).formal
            if formal in seen:
                other = seen[formal]
                self.assertEqual(os.path.basename(rel), os.path.basename(other), f"{rel} has the formal of {other}")
                self.assertNotEqual(os.path.dirname(rel), os.path.dirname(other))
            seen[formal] = rel

    def test_each_reference_resolves_to_a_file(self):
        # REASON 2.9: the bibliography of a message holds the formal of each id in its
        # formals, at all depths. So each id must be the digest of a formal of this folder,
        # with the algorithm of its type.
        for rel in df.files():
            if df.is_document(rel) or rel in NOT_IN_BIBLIOGRAPHY:
                continue
            with self.subTest(rel):
                df.bibliography([df.read(os.path.join(ROOT, rel)).formal])

    def test_the_exceptions_still_fail(self):
        for rel in NOT_IN_BIBLIOGRAPHY:
            with self.subTest(rel):
                with self.assertRaises(KeyError):
                    df.bibliography([df.read(os.path.join(ROOT, rel)).formal])

    def test_the_bibliography_of_nodo_is_a_post_order_with_no_repeat_and_closed(self):
        # The contract does not fix the order or require the closure (REASON 2.9): this is
        # what nodo writes, so that its services are self-contained and its builds give
        # the same bibliography from the same source.
        formals = [
            df.read(os.path.join(ROOT, rel)).formal
            for rel in df.files()
            if not df.is_document(rel) and rel not in NOT_IN_BIBLIOGRAPHY
        ]
        entries = df.bibliography(formals)
        self.assertTrue(entries)
        rels = [rel for _, rel in entries]
        self.assertEqual(len(rels), len(set(rels)))
        # Each entry is the descriptor of its id.
        for fid, rel in entries:
            self.assertEqual(df.resolve(fid), rel)
        # Closed, and a post-order: each id of each formal that is not a document names an
        # entry, and that entry is before the formal.
        position = {rel: i for i, rel in enumerate(rels)}
        named = set()
        for formal in formals:
            named |= {df.resolve(fid) for fid in df.references(formal)}
        for rel in rels:
            if df.is_document(rel):
                continue
            for fid in df.references(df.read(os.path.join(ROOT, rel)).formal):
                target = df.resolve(fid)
                named.add(target)
                self.assertLess(position[target], position[rel])
        self.assertEqual(named, set(rels))
        # The order of the formals does not change the bibliography.
        self.assertEqual(df.bibliography(list(reversed(formals))), entries)

    def test_a_bibliography_cannot_leave_out_the_documents(self):
        with self.assertRaises(ValueError):
            df.bibliography([], documents=False)

    def test_the_bibliography_holds_one_entry_for_two_occurrences(self):
        sub = next(
            rel for rel in df.files()
            if not df.is_document(rel) and rel not in NOT_IN_BIBLIOGRAPHY
            and df.references(df.read(os.path.join(ROOT, rel)).formal)
        )
        formal = df.read(os.path.join(ROOT, sub)).formal
        self.assertEqual(df.bibliography([formal, formal]), df.bibliography([formal]))

    def test_the_references_follow_the_first_occurrence(self):
        a, b = df.formal_id(b"a"), df.formal_id(b"b")
        self.assertEqual(df.references(f"x={b} {a}\ny={a}".encode()), [b, a])


class IndexTests(unittest.TestCase):

    def test_the_index_is_current(self):
        with open(os.path.join(ROOT, df.INDEX), encoding="utf-8") as f:
            self.assertEqual(
                df.generated_part(f.read()), df.render_generated(),
                "run: python -m src.utils.descriptor_file",
            )

    def test_the_type_of_an_id_is_the_digest_of_the_empty_input(self):
        fid = df.formal_id(b"x")
        self.assertTrue(fid.startswith(df.hash_type() + ":"))
        self.assertEqual(len(fid.split(":")[1]), 64)


if __name__ == "__main__":
    unittest.main()
