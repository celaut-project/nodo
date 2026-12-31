"""The node reads the settings of a service that the packer made (#861).

The packer changes each reference of the formals of the ``Service`` to an index in
``Service.bibliography``. A reader of those formals must use that bibliography. This includes the
formals of the filesystem.

The build is skipped, because it needs BuildKit. The image is a folder that this test writes in the
place where the build leaves it. ``parseContainer`` and ``save`` are the real ones.
"""
import unittest

from tests import test_packer_non_ascii_text as packer_test

import os  # noqa: E402

from protos import pack_pb2, registry_pb2  # noqa: E402
from src.commands import service_message  # noqa: E402
from src.utils import config_file, descriptor_blocks, descriptor_file, policies  # noqa: E402
from src.utils.shared_filesystems import declarations_for_service  # noqa: E402


class PackedInitSettingsTests(unittest.TestCase):
    # The same folders and patches as the packer test of #809.
    setUp = packer_test.PackerNonAsciiTextTests.setUp

    def _pack(self, **service_json):
        """The stored service of an image with the directory ``/data``."""
        os.makedirs(os.path.join(self.root, "cache", "aux", "filesystem", "data"))
        packer = object.__new__(packer_test.packer_module.ZipContainerPacker)
        packer.blocks = []
        packer.service = pack_pb2.Service()
        packer.full_descriptors = {}
        packer.root_filesystem = None
        packer.nested_blocks = descriptor_blocks.NestedBlocks()
        packer.metadata = registry_pb2.Metadata()
        packer.json = {"entrypoint": "/data", **service_json}
        packer.aux_id = "aux"
        packer.tag = None
        packer.target_arch = "linux/arm64"
        packer._tar_metadata_by_path = {"data": packer_test._metadata(0o40755)}
        packer.parseContainer()
        _, _, directory = packer.save()
        return descriptor_blocks.expand_bibliographies(descriptor_blocks.read_stored(directory))

    def _check(self, *names, **service_json):
        service = self._pack(**service_json)
        bibliography = descriptor_file.bibliography_of(service)
        found = policies.check_list(
            service.container.init.policies, policies.PLACE_INIT, "init", bibliography)
        self.assertEqual(set(found), set(names))
        # What a start and `nodo inspect` call.
        declarations = declarations_for_service(service)
        # What `nodo inspect --message` says.
        failed = [c for c in service_message.verdict(service)["checks"]
                  if c["ok"] is False and c["path"].startswith("container.")
                  and c["path"] != "container.architecture"]
        self.assertEqual(failed, [])
        return service, declarations

    def test_config_file(self):
        service, _ = self._check(policies.CONFIG_FILE, config_file=True)
        self.assertEqual(config_file.path_of(service), config_file.PATH)

    def test_notice(self):
        self._check(policies.NOTICE, notice=True)

    def test_config_file_notice_and_a_share(self):
        _, declarations = self._check(
            policies.CONFIG_FILE, policies.NOTICE, config_file=True, notice=True,
            shared_filesystems=[{"path": "/data", "role": "shared", "size": 1048576}],
            resources={"at_init": {"disk_space": 2097152}})
        self.assertEqual([d.path for d in declarations], ["/data"])


if __name__ == "__main__":
    unittest.main()
