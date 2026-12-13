"""A formal as a list of parts (REASON 2.2, 2.9): equality, validation, authoring form, local hash."""
import os
import random
import time
import unittest

from src.utils import descriptor_file as df
from src.utils import formal_parts as fp

T, R = fp.TEXT, fp.REF


def _chain(depth: int, leaf: bytes = b"leaf", twice: bool = True):
    """A bibliography where each node names the next one two times (a deep graph).

    Entry ``i`` names entry ``i + 1``. The last entry is one text part. The expanded
    formal of entry 0 has 2**depth leaves.
    """
    bib = []
    for i in range(depth):
        parts = [(T, b"a"), (R, i + 1)]
        if twice:
            parts += [(T, b"b"), (R, i + 1)]
        bib.append(parts)
    bib.append([(T, leaf)])
    return bib


def _shuffled(descriptor, bib, seed: int = 1):
    """The same descriptor and graph, with the entries of the bibliography in another order."""
    order = list(range(len(bib)))
    random.Random(seed).shuffle(order)
    where = {old: new for new, old in enumerate(order)}

    def remap(parts):
        return [(k, where[v] if k == R else v) for k, v in (fp.unpack(p) for p in parts)]

    return remap(descriptor), [remap(bib[old]) for old in order]


class EqualityTests(unittest.TestCase):

    def test_the_same_descriptor_with_another_order_of_the_bibliography_is_equal(self):
        bib = [
            [(T, b"one "), (R, 1), (T, b" two "), (R, 2)],
            [(T, b"x")],
            [(T, b"y "), (R, 1)],
        ]
        top = [(T, b"top "), (R, 0), (R, 2)]
        for seed in range(6):
            top2, bib2 = _shuffled(top, bib, seed)
            with self.subTest(seed=seed):
                self.assertTrue(fp.equal(top, bib, top2, bib2))
                self.assertTrue(fp.equal(top2, bib2, top, bib))

    def test_two_formals_that_differ_in_one_deep_leaf_are_not_equal(self):
        a = _chain(12, b"leaf-1")
        b = _chain(12, b"leaf-2")
        self.assertTrue(fp.equal([(R, 0)], a, [(R, 0)], _chain(12, b"leaf-1")))
        self.assertFalse(fp.equal([(R, 0)], a, [(R, 0)], b))

    def test_a_text_and_a_ref_are_not_equal(self):
        self.assertFalse(fp.equal([(T, b"x")], [], [(R, 0)], [[(T, b"x")]]))

    def test_the_part_lists_must_have_the_same_length(self):
        bib = [[(T, b"x")]]
        self.assertFalse(fp.equal([(T, b"y "), (R, 0)], bib, [(T, b"y "), (R, 0), (R, 0)], bib))

    def test_the_tags_and_the_prose_do_not_count(self):
        from protos import celaut_pb2 as celaut
        one = celaut.Descriptor(tags=["a"], prose="first")
        two = celaut.Descriptor(tags=["b"], prose="second")
        one.formal.add().text = b"same"
        two.formal.add().text = b"same"
        self.assertTrue(fp.equal(one, [], two, []))

    def test_an_exponential_graph_compares_in_well_under_a_second(self):
        # Entry 0 expands to 2**40 leaves. A memo of the pairs makes the work linear.
        depth = 40
        a = _chain(depth)
        top2, b = _shuffled([(R, 0)], _chain(depth), seed=3)
        start = time.monotonic()
        self.assertTrue(fp.equal([(R, 0)], a, top2, b))
        fp.validate([[(R, 0)]], a)
        self.assertLess(time.monotonic() - start, 1.0)
        c = _chain(depth, b"other")
        start = time.monotonic()
        self.assertFalse(fp.equal([(R, 0)], a, [(R, 0)], c))
        self.assertLess(time.monotonic() - start, 1.0)


class ValidationTests(unittest.TestCase):

    def test_a_valid_artifact_passes(self):
        fp.validate([[(T, b"a"), (R, 0)]], [[(T, b"x"), (R, 1)], [(T, b"y")]])

    def test_a_cycle_is_rejected(self):
        with self.assertRaises(fp.FormalPartsError):
            fp.validate([], [[(T, b"a"), (R, 1)], [(T, b"b"), (R, 0)]])
        with self.assertRaises(fp.FormalPartsError):
            fp.validate([], [[(T, b"a"), (R, 0)]])

    def test_a_ref_out_of_range_is_rejected(self):
        with self.assertRaises(fp.FormalPartsError):
            fp.validate([], [[(T, b"a"), (R, 1)]])
        with self.assertRaises(fp.FormalPartsError):
            fp.validate([[(R, 5)]], [[(T, b"a")]])

    def test_an_empty_text_part_is_rejected(self):
        with self.assertRaises(fp.FormalPartsError):
            fp.validate([[(T, b""), (R, 0)]], [[(T, b"a")]])

    def test_two_text_parts_in_a_row_are_rejected(self):
        with self.assertRaises(fp.FormalPartsError):
            fp.validate([], [[(T, b"a"), (T, b"b")]])

    def test_the_messages_follow_the_same_rules(self):
        from protos import celaut_pb2 as celaut
        d = celaut.Descriptor()
        d.formal.add().text = b"a"
        d.formal.add().text = b"b"
        with self.assertRaises(fp.FormalPartsError):
            fp.validate([], [d])

    def test_the_normal_form_merges_texts_and_drops_empty_ones(self):
        self.assertEqual(
            fp.normalize([(T, b"a"), (T, b""), (T, b"b"), (R, 0), (T, b""), (T, b"c")]),
            [(T, b"ab"), (R, 0), (T, b"c")],
        )


class AuthoringFormTests(unittest.TestCase):

    def test_a_document_is_the_exact_bytes_and_a_ref_to_the_stone(self):
        rel = next(r for r in df.files() if df.is_document(r) and not r.endswith("stone" + df.SUFFIX))
        formal = df.read(os.path.join(df.ROOT, rel)).formal
        match = fp.TRAILER.search(formal)
        self.assertIsNotNone(match, rel)
        parts, ids = fp.to_parts(formal, is_document=True)
        self.assertEqual(parts, [(T, formal[:match.start()]), (R, 0)])
        self.assertEqual(ids, [match.group(1).decode()])
        self.assertFalse(parts[0][1].endswith(b"\n" + b"refs="))
        # The same through the message of the catalog.
        message = df.load_message(rel)
        self.assertEqual(len(message.formal), 2)
        self.assertEqual(message.formal[0].text, formal[:match.start()])
        self.assertEqual(message.formal[1].WhichOneof("part"), "ref")

    def test_the_text_of_a_document_has_no_trailer(self):
        body = b"line one\nline two\n"
        stone = df.formal_id(b"stone")
        parts, ids = fp.to_parts(body + b"\nrefs=" + stone.encode(), is_document=True)
        self.assertEqual(parts, [(T, body), (R, 0)])
        self.assertEqual(ids, [stone])

    def test_a_class_formal_gets_one_ref_for_each_id_and_text_around_it(self):
        a, b = df.formal_id(b"a"), df.formal_id(b"b")
        formal = f"x={a}\ny={b}\nz={a}\n".encode()
        parts, ids = fp.to_parts(formal)
        self.assertEqual(ids, [a, b])
        self.assertEqual(parts, [(T, b"x="), (R, 0), (T, b"\ny="), (R, 1), (T, b"\nz="), (R, 0), (T, b"\n")])

    def test_to_parts_then_from_parts_returns_the_authoring_text(self):
        # Entries are built from real ids, so that from_parts can compute them again.
        leaf = b"leaf text"
        leaf_id = fp.authoring_id(leaf)
        mid = f"mid={leaf_id}\n".encode()
        mid_id = fp.authoring_id(mid)
        top = f"a={mid_id}\nb={leaf_id}\n".encode()
        top_parts, ids = fp.to_parts(top)
        self.assertEqual(ids, [mid_id, leaf_id])
        # ids[0] names bib[0] and ids[1] names bib[1]. The ref of mid names the leaf: bib[1].
        bib = [[(T, b"mid="), (R, 1), (T, b"\n")], [(T, leaf)]]
        self.assertEqual(fp.to_parts(mid)[0], bib[0][:1] + [(R, 0)] + bib[0][2:])
        self.assertEqual(fp.from_parts(top_parts, bib), top)
        top2, bib2 = _shuffled(top_parts, bib, seed=2)
        self.assertEqual(fp.from_parts(top2, bib2), top)

    def test_a_round_trip_of_each_file_returns_its_formal(self):
        # The bibliography is the closure that nodo writes for the formal. The top parts name
        # its entries by index. from_parts must return the authoring text of the file.
        checked = 0
        for rel in df.files():
            if df.is_document(rel):
                continue
            formal = df.read(os.path.join(df.ROOT, rel)).formal
            try:
                entries = df.bibliography([formal])
                bib = df.bibliography_messages([formal])
            except KeyError:
                continue  # the formal names an id that is not a file
            parts, ids = fp.to_parts(formal)
            where = {fid: i for i, (fid, _rel) in enumerate(entries)}
            top = [(k, where[ids[v]] if k == R else v) for k, v in parts]
            documents = frozenset(i for i, (_fid, r) in enumerate(entries) if df.is_document(r))
            with self.subTest(rel):
                fp.validate([top], bib)
                self.assertEqual(fp.from_parts(top, bib, documents=documents), formal)
            checked += 1
        self.assertTrue(checked)


class RepositoryTests(unittest.TestCase):

    def test_the_bibliography_of_nodo_is_valid_on_the_wire(self):
        formals = [df.read(os.path.join(df.ROOT, r)).formal for r in df.files() if not df.is_document(r)]
        try:
            bib = df.bibliography_messages(formals, strict=False)
        except KeyError as e:
            self.fail(f"unknown id {e}")
        self.assertTrue(bib)
        fp.validate([], bib)


class LocalHashTests(unittest.TestCase):

    def test_the_local_hash_does_not_depend_on_the_order_of_the_bibliography(self):
        bib = _chain(10)
        top = [(T, b"top "), (R, 0)]
        for algo in ("blake2b-256", "sha256"):
            expected = fp.local_hash(top, bib, algo)
            for seed in range(5):
                top2, bib2 = _shuffled(top, bib, seed)
                with self.subTest(algo=algo, seed=seed):
                    self.assertEqual(fp.local_hash(top2, bib2, algo), expected)

    def test_the_local_hash_changes_with_a_deep_leaf(self):
        top = [(R, 0)]
        self.assertNotEqual(fp.local_hash(top, _chain(10, b"a")), fp.local_hash(top, _chain(10, b"b")))

    def test_the_algorithm_is_the_only_difference_between_the_hashes(self):
        bib = _chain(5)
        top = [(T, b"top "), (R, 0)]
        one = fp.local_hash(top, bib, "blake2b-256")
        two = fp.local_hash(top, bib, "sha256")
        self.assertNotEqual(one, two)
        self.assertEqual(len(one), len(two))
        # The same structure in the same algorithm: the same hash.
        self.assertEqual(fp.local_hash(top, _chain(5), "sha256"), two)

    def test_an_unknown_algorithm_is_rejected(self):
        with self.assertRaises(fp.FormalPartsError):
            fp.local_hash([(T, b"x")], [], "md0")

    def test_a_deep_graph_hashes_in_well_under_a_second(self):
        start = time.monotonic()
        fp.local_hash([(R, 0)], _chain(40))
        self.assertLess(time.monotonic() - start, 1.0)


if __name__ == "__main__":
    unittest.main()
