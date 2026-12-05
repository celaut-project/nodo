"""``src/`` holds no copy of the bytes of a descriptor of ``contract/descriptors/`` (#699).

The code reads the files of the contract. A copy of a formal, of a long line of a formal,
of the prose, or of the id of a formal in ``src/`` is a second source that can differ
from the contract.
"""
import hashlib
import os
import unittest

from src.utils import descriptor_file as df

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
_SUFFIXES = (".py", ".rs", ".json", ".toml", ".sh", ".txt", ".md", ".yaml", ".es")


def _sources():
    out = {}
    for d, dirs, files in os.walk(os.path.join(_REPO, "src")):
        dirs[:] = [x for x in dirs if x not in ("target", "__pycache__")]
        for f in files:
            if f.endswith(_SUFFIXES):
                p = os.path.join(d, f)
                with open(p, "rb") as fh:
                    out[os.path.relpath(p, _REPO)] = fh.read()
    return out


class SrcHoldsNoDescriptorBytesTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.sources = _sources()
        cls.descriptors = [
            (rel, df.read(os.path.join(df.ROOT, rel)))
            for rel in df.files(df.ROOT) if not df.is_document(rel)
        ]

    def _found(self, needle: bytes):
        return [p for p, data in self.sources.items() if needle in data]

    def test_no_formal_and_no_prose_is_copied(self):
        for rel, d in self.descriptors:
            with self.subTest(rel=rel):
                if len(d.formal) >= 24:
                    self.assertEqual(self._found(d.formal), [], "formal")
                if len(d.prose) >= 40:
                    self.assertEqual(self._found(d.prose.encode("utf-8")[:200]), [], "prose")

    def test_no_long_line_of_a_formal_is_copied(self):
        for rel, d in self.descriptors:
            for line in d.formal.split(b"\n"):
                if len(line) >= 48 and (b"=" in line or b":" in line):
                    with self.subTest(rel=rel, line=line[:60]):
                        self.assertEqual(self._found(line), [])

    def test_no_id_of_a_formal_is_written_in_the_code(self):
        text = {p: data.decode("utf-8", "ignore").lower() for p, data in self.sources.items()}
        for rel, d in self.descriptors:
            for digest in (hashlib.blake2b(d.formal, digest_size=32).hexdigest(),
                           hashlib.sha256(d.formal).hexdigest()):
                with self.subTest(rel=rel):
                    self.assertEqual([p for p, t in text.items() if digest in t], [])


if __name__ == "__main__":
    unittest.main()
