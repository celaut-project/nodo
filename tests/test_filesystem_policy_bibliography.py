"""The formals of the policies of a filesystem are indexes of ``Service.bibliography`` (#862).

The packer stores the filesystem as a block of its own. It stores it after it builds the
bibliography, so the references in the block are indexes of that list and not of the files
of the contract (rule 2.9: a service is self-contained). A node that has other files reads
the same settings.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

import tests.test_packer_non_ascii_text as packer_test
from tests import node_isolation

from tests.bibliography_helper import reversed_bibliography, with_filesystem
from tests.share_policies import add_share, declare_entry_metadata

from bee_rpc.client import read_multiblock_directory  # noqa: E402

from protos import celaut_pb2 as celaut  # noqa: E402
from protos import pack_pb2  # noqa: E402
from protos import registry_pb2  # noqa: E402
from src.utils import descriptor_blocks, descriptor_file, policies  # noqa: E402
from src.utils.container_filesystem import load_container_filesystem  # noqa: E402
from src.utils.filesystem_xattrs import (  # noqa: E402
    assert_complete_filesystem_metadata, read_mode)
from src.utils.formal_parts import parts_of  # noqa: E402
from src.utils.shared_filesystems import declarations_for_service  # noqa: E402
from src.virtualizers.microvm import limits  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _tree():
    """A root with ``entry_metadata`` and ``read_mode=ro``, and a shared directory."""
    tree = celaut.Service.Container.Filesystem()
    declare_entry_metadata(tree)
    policies.set_policy(tree.policies, policies.make(policies.READ_MODE, b"ro"))
    branch = tree.branch.add(name="data")
    branch.filesystem.SetInParent()
    add_share(branch, {"shared": b"true", "share_tag": b"photos"})
    return tree


def _refs_of(tree):
    """The references of each policy of the tree, in a fixed order."""
    return [[part.ref for part in parts_of(d) if part.WhichOneof("part") == "ref"]
            for d in descriptor_file.descriptor_places(tree)]


def _reordered(service):
    """``service`` with its bibliography in the opposite order, also for the tree."""
    last = len(service.bibliography) - 1
    tree = load_container_filesystem(service)
    for descriptor in descriptor_file.descriptor_places(tree):
        for part in parts_of(descriptor):
            if part.WhichOneof("part") == "ref":
                part.ref = last - part.ref
    out = reversed_bibliography(service)
    out.container.filesystem = tree.SerializeToString()
    return out


def _meaning(service):
    """What this node reads in the policies of the filesystem of ``service``."""
    tree = load_container_filesystem(service)
    assert_complete_filesystem_metadata(celaut.Service.Container.Filesystem(
        policies=tree.policies), service.bibliography)
    return {
        "read_mode": read_mode(tree, service.bibliography),
        "read_only": limits.is_read_only_service(service),
        "shares": [[d.path, d.shared, d.tag] for d in declarations_for_service(service)],
    }


EXPECTED = {"read_mode": "ro", "read_only": True, "shares": [["/data", True, "photos"]]}


class AStoredTreeIsReadWithTheBibliography(unittest.TestCase):

    def test_the_references_are_indexes_of_the_bibliography(self):
        catalog = _refs_of(_tree())
        service = with_filesystem(celaut.Service(), _tree())
        stored = _refs_of(load_container_filesystem(service))
        self.assertNotEqual(stored, catalog)
        self.assertTrue(all(ref < len(service.bibliography) for refs in stored for ref in refs))
        self.assertEqual(_meaning(service), EXPECTED)

    def test_the_order_of_the_bibliography_has_no_meaning(self):
        service = with_filesystem(celaut.Service(), _tree())
        other = _reordered(service)
        self.assertNotEqual(_refs_of(load_container_filesystem(other)),
                            _refs_of(load_container_filesystem(service)))
        self.assertEqual(_meaning(other), EXPECTED)

    def test_a_tree_with_no_bibliography_is_not_read_with_the_files_of_the_node(self):
        service = celaut.Service()
        service.container.filesystem = _tree().SerializeToString()
        with self.assertRaises(policies.PolicyError):
            declarations_for_service(service)
        self.assertFalse(limits.is_read_only_service(service))

    def test_a_reference_out_of_range_is_refused(self):
        service = with_filesystem(celaut.Service(), _tree())
        del service.bibliography[1:]
        with self.assertRaises(ValueError):
            declarations_for_service(service)


# A node with other files: it reads the stored service and says what it means.
_OTHER_NODE = """
import json, sys
from tests.config_bootstrap import load_example_config
load_example_config()
from protos import celaut_pb2 as celaut
from src.utils import descriptor_file
from src.utils.filesystem_xattrs import read_mode
from src.utils.container_filesystem import load_container_filesystem
from src.utils.shared_filesystems import declarations_for_service
service = celaut.Service.FromString(open(sys.argv[1], "rb").read())
tree = load_container_filesystem(service)
print(json.dumps({
    "files": descriptor_file.files(),
    "read_mode": read_mode(tree, service.bibliography),
    "shares": [[d.path, d.shared, d.tag] for d in declarations_for_service(service)],
}))
"""


class ANodeWithOtherFiles(unittest.TestCase):
    """The indexes of the files of the contract change when a file is added or renamed."""

    def test_a_stored_service_means_the_same(self):
        service = with_filesystem(celaut.Service(), _tree())
        with tempfile.TemporaryDirectory() as root:
            for folder in ("contract", "protos", "src"):
                shutil.copytree(os.path.join(REPO, folder), os.path.join(root, folder),
                                ignore=shutil.ignore_patterns("tui", "__pycache__"))
            os.makedirs(os.path.join(root, "tests"))
            for name in ("__init__.py", "config_bootstrap.py"):
                if os.path.exists(os.path.join(REPO, "tests", name)):
                    shutil.copy(os.path.join(REPO, "tests", name), os.path.join(root, "tests"))
            shutil.copy(os.path.join(REPO, "config.example.yaml"), root)
            files = os.path.join(root, "contract", "descriptors")
            # A new file that sorts first moves the index of each other file.
            with open(os.path.join(files, "0.descriptor"), "w") as f:
                f.write("tags: added\n\nA file that this test adds.\n\n=== formal\nname=added\n")
            # And a file with a new name moves to another index.
            os.rename(os.path.join(files, "environment_formats", "any.descriptor"),
                      os.path.join(files, "environment_formats", "zzz.descriptor"))
            stored = os.path.join(root, "service.bin")
            with open(stored, "wb") as f:
                f.write(service.SerializeToString())
            done = subprocess.run(
                [sys.executable, "-B", "-c", _OTHER_NODE, stored], cwd=root,
                env={**os.environ, "PYTHONPATH": node_isolation.python_path(root)},
                capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        result = json.loads(done.stdout.strip().splitlines()[-1])
        files = result.pop("files")
        self.assertNotEqual(files, descriptor_file.files())
        self.assertEqual(files[0], "0.descriptor")
        self.assertEqual(result, {"read_mode": "ro", "shares": EXPECTED["shares"]})


class ThePackerStoresTheTreeAfterTheBibliography(unittest.TestCase):
    # The same folders and patches as the packer test of #809.
    setUp = packer_test.PackerNonAsciiTextTests.setUp

    def test_the_stored_block_has_indexes_of_the_bibliography(self):
        os.makedirs(os.path.join(self.root, "cache", "aux", "filesystem", "data"))
        packer = object.__new__(packer_test.packer_module.ZipContainerPacker)
        packer.blocks = []
        packer.service = pack_pb2.Service()
        packer.root_filesystem = None
        packer.nested_blocks = descriptor_blocks.NestedBlocks()
        packer.filesystem_tag = None
        packer.metadata = registry_pb2.Metadata()
        packer.json = {"entrypoint": "/data", "read_only_filesystem": True,
                       "shared_filesystems": [{"path": "/data", "role": "shared", "size": 10, "tag": "photos"}]}
        packer.aux_id = "aux"
        packer.tag = None
        packer.target_arch = "linux/arm64"
        packer._tar_metadata_by_path = {"data": packer_test._metadata(0o40755)}
        packer.parseContainer()
        _, metadata, directory = packer.save()
        service = descriptor_blocks.expand_bibliographies(descriptor_blocks.read_stored(directory))

        # The price reads an inline tree only, and this one is a block: it says "rw".
        self.assertEqual(_meaning(service), {**EXPECTED, "read_only": False})
        # _reordered gives an inline tree.
        self.assertEqual(_meaning(_reordered(service)), EXPECTED)
        # The metadata has the hash of the block that was stored.
        block = b"".join(read_multiblock_directory(
            os.path.join(packer_test.packer_module.BLOCKDIR, packer.filesystem_block.hex()),
            ignore_blocks=True))
        [container] = metadata.hashtag.attr_hashtag
        [filesystem] = container.value[0].attr_hashtag
        self.assertIn(packer.filesystem_block, [h.value for h in filesystem.value[0].hash])
        self.assertTrue(block)


if __name__ == "__main__":
    unittest.main()
