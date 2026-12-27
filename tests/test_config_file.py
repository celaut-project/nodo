"""The setting ``config-file`` (#712): where the node writes the configuration file.

A service has the setting ``config-file`` (the policy ``policies/container_init/config-file``
in ``Container.Init.policies``) only when ``service.json`` asks for it with
``"config_file": true``. The value is the path of the file. There is no default, and the
old key ``config_declaration`` is ignored.
"""
import os
import unittest

from tests.config_bootstrap import load_example_config

load_example_config()

from protos import celaut_pb2, pack_pb2  # noqa: E402
from src.packers.zip_with_dockerfile import ZipContainerPacker  # noqa: E402
from src.utils import config_file, descriptor_file, policies  # noqa: E402


def _pack(json_keys):
    """The ``pack.Service`` that the packer builds for these keys of ``service.json``."""
    packer = ZipContainerPacker.__new__(ZipContainerPacker)
    packer.json = dict(json_keys)
    packer.service = pack_pb2.Service()
    packer.parseConfigFile()
    return packer.service


class SettingTests(unittest.TestCase):
    def test_the_formal_is_the_one_of_the_descriptor_file(self):
        formal = descriptor_file.read(os.path.join(
            descriptor_file.ROOT, "policies/container_init/config-file.descriptor")).formal
        self.assertEqual(policies.CONFIG_FILE_FORMAL, formal)
        self.assertEqual(descriptor_file.formal_text(config_file.policy().descriptor), formal)

    def test_the_value_is_the_path(self):
        self.assertEqual(bytes(config_file.policy().value), b"/__config__")
        self.assertEqual(config_file.PATH, "/__config__")

    def test_the_setting_is_valid_on_the_init_only(self):
        found = policies.check_list([config_file.policy()], policies.PLACE_INIT, "init", None)
        self.assertEqual(found, {policies.CONFIG_FILE: "/__config__"})
        with self.assertRaisesRegex(policies.PolicyError, "not valid in this place"):
            policies.check_list([config_file.policy()], policies.PLACE_ROOT, "root filesystem", None)

    def test_a_path_is_a_slash_and_then_names(self):
        for good in ("/__config__", "/etc/app/config.pb", "/a", "/a b/c", "/.hidden", "/a/..b"):
            with self.subTest(good=good):
                self.assertEqual(policies.parse_path_value(good.encode()), good)

    def test_a_value_that_is_not_a_path_is_refused(self):
        for bad in (b"", b"/", b"__config__", b"a/b", b"//a", b"/a//b", b"/a/", b"/./a",
                    b"/a/..", b"/..", b"/a\x00b", b"/\xff"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                policies.parse_path_value(bad)

    def test_a_service_with_a_bad_path_is_refused(self):
        setting = config_file.policy()
        setting.value = b"/a/../b"
        with self.assertRaisesRegex(policies.PolicyError, "not valid for 'config-file'"):
            policies.check_list([setting], policies.PLACE_INIT, "init", None)

    def test_the_container_has_no_config_declaration(self):
        fields = {f.name for f in celaut_pb2.Service.Container.DESCRIPTOR.fields}
        self.assertNotIn("config_declaration", fields)


class PackerTests(unittest.TestCase):
    def test_no_key_writes_no_setting(self):
        """There is no default."""
        self.assertEqual(len(_pack({}).container.init.policies), 0)

    def test_false_writes_no_setting(self):
        self.assertEqual(len(_pack({"config_file": False}).container.init.policies), 0)

    def test_true_writes_the_setting_with_the_path(self):
        settings = _pack({"config_file": True}).container.init.policies
        self.assertEqual(len(settings), 1)
        self.assertEqual(descriptor_file.formal_text(settings[0].descriptor), policies.CONFIG_FILE_FORMAL)
        self.assertEqual(bytes(settings[0].value), b"/__config__")

    def test_the_setting_goes_to_the_stored_service(self):
        stored = celaut_pb2.Service()
        stored.ParseFromString(_pack({"config_file": True}).SerializeToString())
        self.assertEqual(
            policies.check_list(stored.container.init.policies, policies.PLACE_INIT, "init", None),
            {policies.CONFIG_FILE: "/__config__"})

    def test_it_goes_with_the_other_settings_of_the_init(self):
        packer = ZipContainerPacker.__new__(ZipContainerPacker)
        packer.json = {"config_file": True, "notice": True}
        packer.service = pack_pb2.Service()
        packer.parseConfigFile()
        packer.parseNotice()
        found = policies.check_list(packer.service.container.init.policies, policies.PLACE_INIT, "init", None)
        self.assertEqual(set(found), {policies.CONFIG_FILE, policies.NOTICE})

    def test_the_removed_key_config_declaration_is_ignored(self):
        """The old key does nothing: no setting, and no error."""
        for old in ({"path": ["__config__"]}, {"path": ["etc", "app", "config"]}, {}, False):
            with self.subTest(old=old):
                self.assertEqual(len(_pack({"config_declaration": old}).container.init.policies), 0)

    def test_the_old_key_does_not_change_the_new_one(self):
        settings = _pack({"config_declaration": {"path": ["etc", "app"]}, "config_file": True}).container.init.policies
        self.assertEqual(len(settings), 1)
        self.assertEqual(bytes(settings[0].value), b"/__config__")

    def test_a_wrong_shape_is_refused(self):
        for bad in ("yes", "true", "/__config__", 5, 1, 0, [], {}, {"path": "/__config__"}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                _pack({"config_file": bad})


if __name__ == "__main__":
    unittest.main()
