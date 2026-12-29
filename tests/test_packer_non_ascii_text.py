"""A service with text that is not ASCII is packed as its exact bytes (#809).

Protobuf writes a ``string`` field as UTF-8. bee-rpc 0.0.5 counted the characters of the text and
not its bytes. Each position after the text was then wrong, and the packer stored bytes that
cannot be parsed, or stopped with an exception.

The build is skipped, because it needs BuildKit. The image is a folder that this test writes in the
place where the build leaves it. ``parseContainer`` and ``save`` are the real ones.
"""
import os
import shutil
import tempfile
import unittest
from unittest.mock import patch

from tests.config_bootstrap import load_example_config

load_example_config()

from bee_rpc.reader import read_block, read_multiblock_directory  # noqa: E402
from bee_rpc.utils import Enviroment, block_id_from_pointer, modify_env  # noqa: E402
from bee_rpc import buffer_pb2  # noqa: E402

from protos import celaut_pb2 as celaut  # noqa: E402
from protos import pack_pb2, registry_pb2  # noqa: E402
from src.packers import zip_with_dockerfile as packer_module  # noqa: E402
from src.utils import descriptor_blocks, service_canonical  # noqa: E402
from src.utils.filesystem_xattrs import FilesystemNodeMetadata  # noqa: E402
from src.utils.hashing import HASH_SPECS, SHA3_256_ID, hash_stream  # noqa: E402

BIG = b"0123456789abcdef" * 4096


def _metadata(mode: int) -> FilesystemNodeMetadata:
    return FilesystemNodeMetadata(mode=mode, uid=0, gid=0, mtime_ns=0, device_major=0,
                                  device_minor=0, device_is_block=False)


class PackerNonAsciiTextTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="packer-non-ascii-")
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        cache, blocks = (os.path.join(self.root, name) + os.sep for name in ("cache", "blocks"))
        os.makedirs(cache)
        os.makedirs(blocks)
        saved = (Enviroment.cache_dir, Enviroment.block_dir, Enviroment.block_depth)
        self.addCleanup(lambda: (setattr(Enviroment, "cache_dir", saved[0]),
                                 setattr(Enviroment, "block_dir", saved[1]),
                                 setattr(Enviroment, "block_depth", saved[2])))
        modify_env(cache_dir=cache, block_dir=blocks, block_depth=10)
        for name, value in (("CACHE", cache), ("BLOCKDIR", blocks),
                            ("MIN_BUFFER_BLOCK_SIZE", 32768),
                            ("get_configured_hash_spec", lambda _: HASH_SPECS[SHA3_256_ID])):
            patcher = patch.object(packer_module, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        policy = patch.object(service_canonical, "policy", return_value="refuse")
        policy.start()
        self.addCleanup(policy.stop)

    def _pack(self, prose: str, file: str, folder: str, link: str):
        """Pack an image with ``folder/file`` (small), ``folder/big-file`` (a block) and
        ``link`` -> ``folder/file``. The result is that of ``save``."""
        image = os.path.join(self.root, "cache", "aux", "filesystem")
        os.makedirs(os.path.join(image, folder))
        with open(os.path.join(image, folder, file), "wb") as f:
            f.write(b"data")
        with open(os.path.join(image, folder, "big-" + file), "wb") as f:
            f.write(BIG)
        os.symlink(f"{folder}/{file}", os.path.join(image, link))

        packer = object.__new__(packer_module.ZipContainerPacker)
        packer.blocks = []
        packer.service = pack_pb2.Service(prose=prose)
        packer.full_descriptors = {}
        packer.root_filesystem = None
        packer.nested_blocks = descriptor_blocks.NestedBlocks()
        packer.metadata = registry_pb2.Metadata()
        packer.json = {"entrypoint": f"/{folder}/{file}"}
        packer.aux_id = "aux"
        packer.tag = None
        packer.target_arch = "linux/arm64"
        packer._tar_metadata_by_path = {
            folder: _metadata(0o40755),
            f"{folder}/{file}": _metadata(0o100644),
            f"{folder}/big-{file}": _metadata(0o100644),
            link: _metadata(0o120777),
        }
        # A fixed order of the entries gives the same id in each run.
        listdir = os.listdir
        with patch.object(packer_module.os, "listdir", side_effect=lambda p: sorted(listdir(p))):
            packer.parseContainer()
        return packer.save()

    def _check(self, prose: str, file: str, folder: str, link: str) -> str:
        service_id, _, directory = self._pack(prose, file, folder, link)

        # What is stored parses, and is canonical.
        with open(service_canonical.spec_file(directory), "rb") as f:
            stored = celaut.Service.FromString(f.read())
        self.assertEqual(stored.prose, prose)
        service_canonical.enforce_spec_path(directory)

        # The filesystem block has the names, and the pointer to the big file.
        pointer = buffer_pb2.Buffer.Block.FromString(stored.container.filesystem)
        filesystem = celaut.Service.Container.Filesystem.FromString(
            b"".join(read_block(block_id=block_id_from_pointer(pointer), ignore_blocks=True)))
        entries = {branch.name: branch for branch in filesystem.branch}
        self.assertEqual(set(entries), {folder, link})
        self.assertEqual((entries[link].link.src, entries[link].link.dst),
                         (f"{folder}/{file}", f"/{link}"))
        self.assertEqual({b.name: b.file for b in entries[folder].filesystem.branch},
                         {file: b"data", "big-" + file: BIG})

        # The id is the hash of the message with each block in its place.
        stored = descriptor_blocks.expand_bibliographies(descriptor_blocks.read_stored(directory))
        stored.container.filesystem = filesystem.SerializeToString()
        expanded = b"".join(read_multiblock_directory(directory, ignore_blocks=True))
        self.assertEqual(expanded, stored.SerializeToString())
        self.assertEqual(service_id, hash_stream([expanded], HASH_SPECS[SHA3_256_ID]).hex())
        return service_id

    def test_text_that_is_not_ascii_in_the_service_and_in_its_image(self):
        self._check("héllo ñ", "niño.txt", "año", "enlace-ñ")

    def test_text_that_is_not_ascii_only_in_the_service(self):
        self._check("héllo ñ", "nino.txt", "ano", "enlace")

    def test_text_that_is_not_ascii_only_in_the_image(self):
        self._check("hello n", "niño.txt", "año", "enlace-ñ")

    def test_text_that_is_only_ascii(self):
        self._check("hello n", "nino.txt", "ano", "enlace")


if __name__ == "__main__":
    unittest.main()
