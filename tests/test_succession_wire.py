"""A ``Succession`` as one object with the bodies of its two ``Signed`` as blocks (#730)."""
import os
import shutil
import tempfile
import unittest

IMPORT_ERROR = None
try:
    from tests.config_bootstrap import load_example_config
    load_example_config()
    from bee_rpc.client import Dir
    from bee_rpc.utils import Enviroment, modify_env
    from cryptography.hazmat.primitives.asymmetric import ed25519, mldsa
    from protos import celaut_pb2 as celaut, succession_pb2
    from src.identity import succession as succession_mod
    from src.utils import descriptor_blocks, succession_wire
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc


def _ed():
    return ed25519.Ed25519PrivateKey.generate()


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class SuccessionWireTests(unittest.TestCase):
    def setUp(self):
        saved = (Enviroment.cache_dir, Enviroment.block_dir, Enviroment.block_depth)
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        # Cleanups run last to first: the folders go back before they are removed.
        self.addCleanup(lambda: (setattr(Enviroment, "cache_dir", saved[0]),
                                 setattr(Enviroment, "block_dir", saved[1]),
                                 setattr(Enviroment, "block_depth", saved[2])))
        for name in ("cache", "blocks"):
            os.makedirs(os.path.join(root, name))
        modify_env(cache_dir=os.path.join(root, "cache") + "/",
                   block_dir=os.path.join(root, "blocks") + "/", block_depth=10)

    def _roundtrip(self, succession):
        made = succession_wire.to_dir(succession)
        self.assertIsNotNone(made)
        self.assertTrue(os.path.isdir(str(made.dir)))
        return made, descriptor_blocks.read_message(Dir(dir=made.dir, _type=made.type))

    def test_the_form_expands_to_the_bytes_of_the_succession_and_it_verifies(self):
        for new in (_ed(), mldsa.MLDSA87PrivateKey.generate()):
            with self.subTest(type(new).__name__):
                succession = succession_mod.make(_ed(), new)
                _, back = self._roundtrip(succession)
                self.assertEqual(back.SerializeToString(), succession.SerializeToString())
                self.assertIsNone(succession_mod.check(back)[1])

    def test_the_bodies_are_blocks_and_the_documents_are_blocks_inside_them(self):
        succession = succession_mod.make(_ed(), _ed())
        made = succession_wire.to_dir(succession)
        # The directory holds the signatures and two pointers, not the documents.
        size = sum(os.path.getsize(os.path.join(str(made.dir), f))
                   for f in os.listdir(str(made.dir)) if f.isdigit())
        self.assertLess(size, succession.ByteSize() / 20)
        shutil.rmtree(str(made.dir), ignore_errors=True)

    def test_two_keys_of_one_scheme_share_the_blocks_of_their_documents(self):
        for item in (succession_mod.make(_ed(), _ed()),):
            shutil.rmtree(str(succession_wire.to_dir(item).dir), ignore_errors=True)
        after_first = set(os.listdir(Enviroment.block_dir))
        self.assertTrue(after_first)
        second = succession_mod.make(_ed(), _ed())
        shutil.rmtree(str(succession_wire.to_dir(second).dir), ignore_errors=True)
        # The documents of Ed25519 are the same blocks whatever the keys are. Only the blocks
        # of the two new bodies are new.
        new_blocks = set(os.listdir(Enviroment.block_dir)) - after_first
        self.assertLessEqual(len(new_blocks), 2)

    def test_a_succession_with_no_document_goes_as_it_is(self):
        plain = succession_pb2.Succession(
            by_old=celaut.Signed(signature=b"s", body=b"b"),
            by_new=celaut.Signed(signature=b"t", body=b"c"))
        self.assertIsNone(succession_wire.to_dir(plain))
        self.assertEqual(list(succession_wire.wire([plain])), [plain])

    def test_a_succession_with_only_one_signed_still_goes(self):
        # The check refuses it later, with its own reason: it is not a problem of the wire.
        whole = succession_mod.make(_ed(), _ed())
        half = succession_pb2.Succession(by_old=whole.by_old)
        made, back = self._roundtrip(half)
        self.assertEqual(back.SerializeToString(), half.SerializeToString())

    def test_wire_removes_the_directory_after_the_sender_reads_it(self):
        succession = succession_mod.make(_ed(), _ed())
        items = succession_wire.wire([succession, celaut.Client(client_id="c")])
        first = next(items)
        self.assertIsInstance(first, Dir)
        directory = str(first.dir)
        self.assertTrue(os.path.isdir(directory))
        self.assertEqual(next(items), celaut.Client(client_id="c"))
        self.assertFalse(os.path.exists(directory))

    def test_other_items_are_not_touched(self):
        client = celaut.Client(client_id="c")
        self.assertEqual(list(succession_wire.wire([client])), [client])


if __name__ == "__main__":
    unittest.main()
