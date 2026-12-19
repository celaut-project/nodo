"""A formal as a list of parts: src/utils/formal_parts.py (REASON 2.2, 2.9, 3.15)."""
import unittest

from src.utils import formal_parts as fp
from src.utils.formal_parts import FormalPartsError, REF, TEXT

A = "0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:" + "ab" * 32
B = "0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:" + "cd" * 32


def t(data: bytes):
    return (TEXT, data)


def r(index: int):
    return (REF, index)


class ToPartsTests(unittest.TestCase):

    def test_an_id_becomes_a_reference_and_the_text_around_it_stays(self):
        parts, ids = fp.to_parts(f"class={A}\nname=x\nuses={B} and {A}".encode())
        self.assertEqual(ids, [A, B])
        self.assertEqual(parts, [t(b"class="), r(0), t(b"\nname=x\nuses="), r(1), t(b" and "), r(0)])

    def test_a_formal_with_no_id_is_one_text_part(self):
        self.assertEqual(fp.to_parts(b"a=1\nb=2"), ([t(b"a=1\nb=2")], []))

    def test_two_ids_with_a_newline_between_have_one_text_part(self):
        parts, ids = fp.to_parts(f"{A}\n{B}".encode())
        self.assertEqual(parts, [r(0), t(b"\n"), r(1)])
        self.assertEqual(ids, [A, B])

    def test_a_document_is_the_exact_bytes_and_the_stone(self):
        body = b"line 1\n\nline with " + A.encode() + b"\n"
        parts, ids = fp.to_parts(body + B.encode(), is_document=True)
        self.assertEqual(parts, [t(body), r(0)])
        self.assertEqual(ids, [B])

    def test_the_text_of_a_document_is_not_read_for_ids(self):
        parts, ids = fp.to_parts(A.encode() + B.encode(), is_document=True)
        self.assertEqual((parts, ids), ([t(A.encode()), r(0)], [B]))

    def test_a_document_with_no_id_at_its_end_is_one_text_part(self):
        self.assertEqual(fp.to_parts(b"abc", is_document=True), ([t(b"abc")], []))
        # The old form, with a line refs, ends with an id too: it is read by its length.
        old = b"abc\nrefs=" + B.encode()
        self.assertEqual(fp.to_parts(old, is_document=True), ([t(b"abc\nrefs="), r(0)], [B]))

    def test_the_result_is_in_normal_form(self):
        parts, _ = fp.to_parts(f"{A}".encode())
        fp.check_normal_form(parts)


class NormalFormTests(unittest.TestCase):

    def test_normalize_drops_empty_text_and_merges_texts(self):
        self.assertEqual(fp.normalize([t(b""), t(b"a"), t(b"b"), r(0), t(b""), t(b"c")]),
                         [t(b"ab"), r(0), t(b"c")])

    def test_the_check_refuses_an_empty_text_and_two_texts_in_a_row(self):
        with self.assertRaises(FormalPartsError):
            fp.check_normal_form([t(b"")])
        with self.assertRaises(FormalPartsError):
            fp.check_normal_form([t(b"a"), t(b"b")])
        fp.check_normal_form([t(b"a"), r(0), t(b"b")])


class ValidateTests(unittest.TestCase):

    def test_a_valid_artifact(self):
        fp.validate([[t(b"a"), r(0)]], [[t(b"x"), r(1)], [t(b"y")]])

    def test_a_reference_out_of_range(self):
        with self.assertRaises(FormalPartsError):
            fp.validate([[r(2)]], [[t(b"x")], [t(b"y")]])
        with self.assertRaises(FormalPartsError):
            fp.validate([], [[r(1)]])

    def test_a_cycle(self):
        with self.assertRaises(FormalPartsError):
            fp.validate([], [[r(1)], [r(0)]])
        with self.assertRaises(FormalPartsError):
            fp.validate([], [[r(0)]])

    def test_a_shared_entry_is_not_a_cycle(self):
        fp.validate([], [[r(1), t(b"-"), r(1)], [t(b"z")]])

    def test_a_deep_graph_does_not_break_the_stack(self):
        depth = 20000
        bibliography = [[t(b"x"), r(i + 1)] for i in range(depth)] + [[t(b"end")]]
        fp.validate([[r(0)]], bibliography)
        self.assertTrue(fp.equal([r(0)], bibliography, [r(0)], list(bibliography)))
        self.assertEqual(len(fp.local_hash([r(0)], bibliography)), 64)


class EqualTests(unittest.TestCase):

    def test_the_order_of_the_bibliography_does_not_matter(self):
        b1 = [[t(b"x"), r(1)], [t(b"y")]]
        b2 = [[t(b"y")], [t(b"x"), r(0)]]
        self.assertTrue(fp.equal([t(b"a="), r(0)], b1, [t(b"a="), r(1)], b2))

    def test_different_text_or_different_reference_is_not_equal(self):
        b = [[t(b"x")], [t(b"y")]]
        self.assertFalse(fp.equal([r(0)], b, [r(1)], b))
        self.assertFalse(fp.equal([t(b"a")], b, [t(b"b")], b))
        self.assertFalse(fp.equal([t(b"a")], b, [t(b"a"), t(b"")], b))
        self.assertFalse(fp.equal([t(b"a")], b, [r(0)], b))

    def test_the_tags_and_the_prose_do_not_count(self):
        from protos import celaut_pb2
        one = celaut_pb2.Descriptor(tags=["a"], prose="one")
        one.formal.add().text = b"x"
        two = celaut_pb2.Descriptor(tags=["b"], prose="two")
        two.formal.add().text = b"x"
        self.assertTrue(fp.equal(one, [], two, []))

    def test_a_graph_with_many_paths_is_compared_with_a_memory(self):
        # A diamond chain: 2**40 paths, 80 entries. Without a memory this never ends.
        n = 40
        bibliography = []
        for i in range(n):
            bibliography.append([r(2 * i + 2), r(2 * i + 3)])
            bibliography.append([r(2 * i + 2), r(2 * i + 3)])
        bibliography += [[t(b"end")], [t(b"end")]]
        self.assertTrue(fp.equal([r(0)], bibliography, [r(1)], bibliography))


class FromPartsTests(unittest.TestCase):

    def test_it_writes_the_authoring_formal_back(self):
        inner = b"class=x\nname=inner"
        inner_id = fp.authoring_id(inner)
        outer = f"class=y\nuses={inner_id}".encode()
        parts, ids = fp.to_parts(outer)
        self.assertEqual(ids, [inner_id])
        self.assertEqual(fp.from_parts(parts, [[t(inner)]]), outer)

    def test_a_document_gets_the_id_of_its_stone_back_at_its_end(self):
        # Rule 3.13 (#747): the wire does not say what a document is, and it need not.
        stone = b"the stone"
        stone_id = fp.authoring_id(stone)
        parts = [t(b"abc\n"), r(0)]
        self.assertEqual(fp.from_parts(parts, [[t(stone)]]), b"abc\n" + stone_id.encode())
        outer = [t(b"uses="), r(1)]
        self.assertEqual(fp.from_parts(outer, [[t(stone)], parts]),
                         b"uses=" + fp.authoring_id(b"abc\n" + stone_id.encode()).encode())

    def test_a_ref_out_of_range_is_refused(self):
        with self.assertRaises(FormalPartsError):
            fp.from_parts([r(0)], [])


class LocalHashTests(unittest.TestCase):

    def test_equal_descriptors_have_equal_hashes_in_any_bibliography(self):
        b1 = [[t(b"x"), r(1)], [t(b"y")]]
        b2 = [[t(b"y")], [t(b"x"), r(0)]]
        for algo in ("blake2b-256", "sha256"):
            self.assertEqual(fp.local_hash([t(b"a="), r(0)], b1, algo),
                             fp.local_hash([t(b"a="), r(1)], b2, algo))
        self.assertNotEqual(fp.local_hash([r(0)], b1), fp.local_hash([r(1)], b1))

    def test_an_unknown_algorithm_is_refused(self):
        with self.assertRaises(FormalPartsError):
            fp.local_hash([t(b"a")], [], "md5")


if __name__ == "__main__":
    unittest.main()
