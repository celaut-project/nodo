"""``Service.schema``: the packer writes the schema of the message ``Service`` (#712).

Field 1 of ``Service`` is the schema of the message ``Service`` itself (``schemas/REASON.md``).
Its formal names the stone, and the bibliography of the service holds the full closure: the
documents of the language and the stone.
"""
import os
import shutil
import tempfile
import unittest
from unittest.mock import patch

from tests.config_bootstrap import load_example_config

load_example_config()

from bee_rpc import block_builder  # noqa: E402
from bee_rpc.utils import modify_env  # noqa: E402

from protos import celaut_pb2 as celaut  # noqa: E402
from protos import registry_pb2  # noqa: E402
from src.identity import schemas  # noqa: E402
from src.packers import zip_with_dockerfile as packer_module  # noqa: E402
from src.utils import descriptor_file  # noqa: E402


def _id(rel: str) -> str:
    return descriptor_file.formal_id(
        descriptor_file.read(os.path.join(descriptor_file.ROOT, rel)).formal
    )


class ThePackerWritesTheSchemaOfService(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        for name in ("cache", "blocks"):
            os.makedirs(os.path.join(self.root, name))
        modify_env(cache_dir=os.path.join(self.root, "cache") + "/",
                   block_dir=os.path.join(self.root, "blocks") + "/", block_depth=10)
        self.spec = None
        real = block_builder.build_multiblock

        def build(pf_object_with_block_pointers, blocks):
            self.spec = celaut.Service()
            self.spec.CopyFrom(pf_object_with_block_pointers)
            return real(pf_object_with_block_pointers=pf_object_with_block_pointers, blocks=[])

        patcher = patch.object(packer_module.block_builder, "build_multiblock", side_effect=build)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _save(self):
        packer = object.__new__(packer_module.ZipContainerPacker)
        packer.service = packer_module.pack_pb2.Service(prose="hello")
        packer.filesystem_block = bytes(range(32))
        packer.metadata = registry_pb2.Metadata()
        packer.tag = None
        packer.full_descriptors = {}
        packer.root_filesystem = None
        packer.save()
        return self.spec

    def test_the_service_has_the_schema_of_the_message_service(self):
        schema = self._save().schema
        self.assertEqual(list(schema.tags), ["celaut.Service"])
        self.assertTrue(schema.formal)
        self.assertEqual(bytes(schema.formal), bytes(schemas.schema("celaut.Service").formal))

    def test_the_formal_names_the_stone_the_language_the_type_and_the_definition(self):
        formal = bytes(self._save().schema.formal)
        self.assertEqual(descriptor_file.formal_value(formal, "base"), _id(schemas.STONE_DOCUMENT))
        keys = [line.split("=", 1)[0] for line in formal.decode().split("\n")]
        self.assertEqual(keys, ["base", "class", "documents", "language", "type"])
        self.assertEqual(descriptor_file.formal_value(formal, "type"), "celaut.Service")

    def test_the_bibliography_reaches_the_stone_the_language_and_the_definition(self):
        spec = self._save()
        by_id = {descriptor_file.formal_id(bytes(d.formal)): d for d in spec.bibliography}
        self.assertIn(_id(schemas.STONE_DOCUMENT), by_id)
        for rel in schemas.LANGUAGE_DOCUMENTS:
            self.assertIn(_id(rel), by_id)
        ids = descriptor_file.formal_value(bytes(spec.schema.formal), "documents").split(",")
        self.assertEqual(len(ids), 1)
        self.assertIn(ids[0], by_id)
        text = bytes(by_id[ids[0]].formal).decode("utf-8")
        self.assertIn("message Service {", text)
        self.assertNotIn("message Peer {", text)


if __name__ == "__main__":
    unittest.main()
