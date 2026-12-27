"""The node writes the configuration file only with the setting ``config-file`` (#712).

The setting gives the path of the file. A service with no setting gets no file. The node
refuses a path that is already an entry of the filesystem of the service (the line
``refuse`` of the formal).
"""
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tests.config_bootstrap import load_example_config

load_example_config()

from protos import celaut_pb2 as celaut  # noqa: E402
from protos import pack_pb2  # noqa: E402
from src.packers.zip_with_dockerfile import ZipContainerPacker  # noqa: E402
from src.utils import config_file, policies  # noqa: E402
from src.utils.shared_filesystems import declarations_for_service  # noqa: E402
from tests.bibliography_helper import with_filesystem  # noqa: E402
from src.virtualizers.microvm import rootfs  # noqa: E402
from src.virtualizers.microvm.errors import MicroVMError  # noqa: E402

ITEM = celaut.Service.Container.Filesystem.ItemBranch


def _dir(name, *children):
    branch = ITEM(name=name)
    branch.filesystem.CopyFrom(celaut.Service.Container.Filesystem())
    for child in children:
        branch.filesystem.branch.append(child)
    return branch


def _file(name):
    return ITEM(name=name, file=b"x")


def _link(name):
    branch = ITEM(name=name)
    branch.link.CopyFrom(ITEM.Link(dst="/somewhere"))
    return branch


def _tree(*branches):
    filesystem = celaut.Service.Container.Filesystem()
    for branch in branches:
        filesystem.branch.append(branch)
    return filesystem


def _service(path=None, *branches):
    """A service with the setting ``config-file`` of ``path`` (none: no setting) and a
    filesystem with ``branches``."""
    service = celaut.Service()
    if path is not None:
        setting = config_file.policy()
        setting.value = path.encode()
        service.container.init.policies.append(setting)
    return with_filesystem(service, _tree(*branches))


class TheNodeWritesTheFileOnlyWithTheSetting(unittest.TestCase):
    def test_a_service_with_no_setting_has_no_target(self):
        for read_only in (False, True):
            with self.subTest(read_only=read_only):
                self.assertEqual(rootfs.guest_config_targets(_service(), read_only=read_only), [])

    def test_a_service_with_the_setting_has_the_path_of_its_value(self):
        self.assertEqual(rootfs.guest_config_targets(_service("/__config__")), ["/__config__"])
        self.assertEqual(rootfs.guest_config_targets(_service("/etc/app/config.pb")),
                         ["/etc/app/config.pb"])

    def test_the_path_is_the_value_and_not_a_fixed_one(self):
        self.assertEqual(rootfs.guest_config_targets(_service("/run/node.pb")), ["/run/node.pb"])

    def test_a_read_only_rootfs_carries_only_the_path_that_the_guest_init_copies(self):
        self.assertEqual(rootfs.guest_config_targets(_service("/__config__"), read_only=True),
                         ["/__config__"])
        for path in ("/config", "/etc/app/config.pb"):
            with self.subTest(path=path), self.assertRaisesRegex(MicroVMError, "read-only rootfs"):
                rootfs.guest_config_targets(_service(path), read_only=True)

    def test_the_file_goes_to_the_image_at_its_path(self):
        """The launch loop of the two virtualizers: one ``put`` for each target."""
        with tempfile.TemporaryDirectory() as directory, \
                patch.object(rootfs, "debugfs_write") as write:
            host_file = Path(directory) / "__config__"
            host_file.write_bytes(b"config")
            metadata = rootfs.GuestMetadata(Path(directory) / "rootfs.ext4", Path(directory), False)
            for target in rootfs.guest_config_targets(_service("/etc/app/config.pb")):
                metadata.put(host_file=host_file, guest_target=target)
        self.assertEqual(write.call_args.kwargs["guest_target"], "/etc/app/config.pb")

    def test_a_service_with_no_setting_gets_no_file(self):
        with tempfile.TemporaryDirectory() as directory, \
                patch.object(rootfs, "debugfs_write") as write:
            host_file = Path(directory) / "__config__"
            host_file.write_bytes(b"config")
            metadata = rootfs.GuestMetadata(Path(directory) / "rootfs.ext4", Path(directory), False)
            for target in rootfs.guest_config_targets(_service()):
                metadata.put(host_file=host_file, guest_target=target)
        write.assert_not_called()

    def test_a_read_only_rootfs_stages_the_file_for_the_metadata_disk(self):
        with tempfile.TemporaryDirectory() as directory:
            host_file = Path(directory) / "__config__"
            host_file.write_bytes(b"config")
            metadata = rootfs.GuestMetadata(Path(directory) / "rootfs.squashfs", Path(directory), True)
            for target in rootfs.guest_config_targets(_service("/__config__"), read_only=True):
                metadata.put(host_file=host_file, guest_target=target)
            self.assertEqual(metadata._staged, {"/__config__": host_file})


class AnEntryOfTheFilesystemIsRefused(unittest.TestCase):
    def test_is_entry(self):
        tree = _tree(_file("__config__"), _dir("etc", _dir("app", _file("config.pb")), _link("alias")))
        for path in ("/__config__", "/etc", "/etc/app", "/etc/app/config.pb", "/etc/alias"):
            with self.subTest(path=path):
                self.assertTrue(config_file.is_entry(tree, path))
        for path in ("/other", "/etc/other", "/etc/app/other", "/etc/app/config.pb/below",
                     "/etc/alias/below", "/__config__/below"):
            with self.subTest(path=path):
                self.assertFalse(config_file.is_entry(tree, path))

    def test_a_file_a_directory_and_a_link_at_the_path_are_entries(self):
        for kind, entry in (("file", _file("__config__")), ("directory", _dir("__config__")),
                            ("link", _link("__config__"))):
            with self.subTest(kind=kind), self.assertRaisesRegex(ValueError, "already an entry"):
                config_file.reject_entry("/__config__", _tree(entry))

    def test_no_path_no_check(self):
        config_file.reject_entry(None, _tree(_file("__config__")))

    def test_the_node_refuses_the_service(self):
        service = _service("/__config__", _file("__config__"))
        with self.assertRaisesRegex(ValueError, "'/__config__'.*already an entry"):
            declarations_for_service(service)

    def test_a_nested_path_is_refused_too(self):
        service = _service("/etc/app/config.pb", _dir("etc", _dir("app", _file("config.pb"))))
        with self.assertRaisesRegex(ValueError, "already an entry"):
            declarations_for_service(service)

    def test_a_free_path_is_accepted(self):
        service = _service("/__config__", _file("other"), _dir("etc"))
        self.assertEqual(declarations_for_service(service), [])

    def test_a_service_with_no_setting_is_not_checked(self):
        service = _service(None, _file("__config__"))
        self.assertEqual(declarations_for_service(service), [])

    def test_a_value_that_is_not_a_path_is_refused_as_a_policy(self):
        service = _service("/a/../b")
        with self.assertRaises(policies.PolicyError):
            declarations_for_service(service)


class ThePackerRefusesWhatTheNodeRefuses(unittest.TestCase):
    def _packer(self, json_keys):
        packer = ZipContainerPacker.__new__(ZipContainerPacker)
        packer.json = json_keys
        packer.service = pack_pb2.Service()
        packer.parseConfigFile()
        return packer

    def test_an_image_with_an_entry_at_the_path_is_refused(self):
        packer = self._packer({"config_file": True})
        with self.assertRaisesRegex(ValueError, "service.json: .*'/__config__'.*already an entry"):
            packer._refuse_config_file_entry(_tree(_file("__config__")))

    def test_an_image_with_no_entry_at_the_path_is_packed(self):
        self._packer({"config_file": True})._refuse_config_file_entry(_tree(_file("other")))

    def test_with_no_setting_the_image_is_not_checked(self):
        self._packer({})._refuse_config_file_entry(_tree(_file("__config__")))


class TheSourceHasNoFixedPathOrOldField(unittest.TestCase):
    """Acceptance of #712: the path of the file is the value that the packer writes, and
    nothing in ``src/`` uses ``config_declaration``."""

    @staticmethod
    def _sources():
        root = Path(__file__).resolve().parent.parent / "src"
        return {p: p.read_text(encoding="utf-8") for p in root.rglob("*.py")}

    def test_the_path_is_written_in_one_place(self):
        found = {p.name for p, text in self._sources().items()
                 if re.search(r"""["']/__config__["']""", text)}
        self.assertEqual(found, {"config_file.py"})

    def test_no_code_uses_config_declaration(self):
        found = {p.name for p, text in self._sources().items()
                 if re.search(r"""\.config_declaration\b|["']config_declaration["']""", text)}
        self.assertEqual(found, set())


if __name__ == "__main__":
    unittest.main()
