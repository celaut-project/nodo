"""The stone (contract/REASON.md rule 2.10): the file holds what contract/scripts/stone.py
writes, each fact is true, and each program agrees with the document that defines the same
thing."""
import hashlib
import os
import random
import unittest

from src.utils import descriptor_file as df
from contract.scripts import stone


class StoneTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.facts = stone.facts()
        cls.formal = stone.build()

    def test_the_file_is_current(self):
        with open(stone.PATH, "rb") as f:
            self.assertEqual(f.read(), stone.file_bytes(),
                             "run: python -m contract.scripts.stone")

    def test_the_formal_is_the_two_parts(self):
        formal = df.read(stone.PATH).formal
        raw = stone.raw_part()
        self.assertTrue(formal.startswith(raw))
        # Part 2 is field 1, repeated, and each entry is one fact.
        fields = stone._decode(formal[len(raw):])
        self.assertEqual(len(fields), 4 * len(self.facts))
        for i, fact in enumerate(self.facts):
            field, wire, pos, n = fields[4 * i:4 * i + 4]
            self.assertEqual((field, wire), (1, 2))
            self.assertEqual(formal[len(raw) + pos:len(raw) + pos + n], stone.encode(fact))

    def test_each_fact_is_true(self):
        for i, fact in enumerate(self.facts):
            if fact.op == "means":
                continue
            with self.subTest(i=i, op=fact.op):
                self.assertIn(fact.op, ("eq", "not", "lt"))
                self.assertIs(stone.evaluate(fact, self.formal), True)

    def test_each_symbol_is_used(self):
        used = set()

        def walk(t):
            if isinstance(t, stone.App):
                used.add(t.op)
                for a in t.args:
                    walk(a)

        for fact in self.facts:
            walk(fact)
        self.assertEqual(used, set(stone.NUMBER))

    def test_the_stone_gives_its_first_bytes_and_its_length(self):
        formal = df.read(stone.PATH).formal
        self.assertEqual(formal, self.formal)
        # The three facts before the last fact (base) give which bytes stone() is.
        first, count, length = self.facts[-4:-1]
        this = stone.App("stone", ())
        self.assertEqual(first, stone.App("eq", (
            stone.App("part", (this, 0, 8)), bytes.fromhex("0103070f1f3f7fff"))))
        self.assertEqual(count, stone.App("eq", (
            stone.App("part", (this, 8, 256)), bytes(range(256)))))
        self.assertEqual(length, stone.App("eq", (stone.App("len", (this,)), len(formal))))
        self.assertEqual(formal[:8], bytes.fromhex("0103070f1f3f7fff"))
        self.assertEqual(formal[8:264], bytes(range(256)))
        for fact in (first, count, length):
            self.assertIs(stone.evaluate(fact, formal), True)
        self.assertEqual(self.facts[-1].args[0], b"base")

    def test_the_programs_define_their_symbols(self):
        means = {f.args[0].op: f.args[1] for f in self.facts
                 if f.op == "means" and isinstance(f.args[0], stone.App)
                 and f.args[0].op in stone.DEFINED_BY_PROGRAM}
        self.assertEqual(set(means), set(stone.DEFINED_BY_PROGRAM))
        for name, make in stone.DEFINED_BY_PROGRAM.items():
            self.assertEqual(means[name], stone.program(make()))

    def test_the_hash_program_is_blake2b_256(self):
        code = stone.blake2b_program()
        rnd = random.Random(7)
        for n in (0, 1, 3, 127, 128, 129, 255, 256, 257, 300):
            data = bytes(rnd.randrange(256) for _ in range(n))
            with self.subTest(n=n):
                self.assertEqual(bytes(stone.run(code, data)),
                                 hashlib.blake2b(data, digest_size=32).digest())

    def test_the_hash_of_the_empty_input_is_the_type_of_the_ids(self):
        self.assertIn(bytes(stone.run(stone.blake2b_program(), b"")).hex(), df.ALGORITHMS)

    def test_the_protobuf_program_decodes_the_stone(self):
        code = stone.protobuf_program()
        samples = [stone.encode(f) for f in self.facts[:200:7]]
        samples.append(b"".join(stone.encode_fact(f) for f in self.facts[:300]))
        for data in samples:
            self.assertEqual(stone.run(code, data), stone._decode(data))

    def test_the_utf8_program_is_utf8(self):
        code = stone.utf8_program()
        rnd = random.Random(11)
        chars = [chr(c) for c in list(range(32, 127)) + [0xE9, 0x3B1, 0x20AC, 0xFFFD, 0x1F600]]
        for _ in range(30):
            text = "".join(rnd.choice(chars) for _ in range(rnd.randrange(20)))
            self.assertEqual(stone.run(code, text.encode()), tuple(map(ord, text)))

    def test_the_step_and_the_run_agree(self):
        for make in (stone.protobuf_program, stone.utf8_program):
            code = make()
            data = stone.encode(self.facts[0]) if make is stone.protobuf_program else b"a\xc3\xa9"
            self.assertEqual(stone.trace(code, data)[-1].output, stone.run(code, data))

    def test_the_stone_is_in_the_index(self):
        index = open(os.path.join(df.ROOT, df.INDEX), encoding="utf-8").read()
        self.assertIn(df.formal_id(df.read(stone.PATH).formal), index)


if __name__ == "__main__":
    unittest.main()
