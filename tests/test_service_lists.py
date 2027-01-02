"""No two slots of a service have one port, and no two entries of a directory have one name
(contract/celaut.proto, #1000). The order of a list is not a reason to refuse it.
"""
import os
import tempfile
import unittest
from unittest import mock

IMPORT_ERROR = None
try:
    from tests.config_bootstrap import load_example_config
    load_example_config()
    from protos import celaut_pb2 as celaut
    from protos import registry_pb2
    from src.commands import import_bee
    from src.gateway.iterables import abstract_input_service_iterable as receiving
    from src.packers import service_json, zip_with_dockerfile
    from src.utils import descriptor_blocks, service_lists
    from src.utils.shared_filesystems import declarations_for_service
    from src.virtualizers.microvm import build as microvm_build
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc


def _service(ports=(), names=(), names_below=()):
    service = celaut.Service()
    for port in ports:
        service.api.slot.add(port=port)
    tree = celaut.Service.Container.Filesystem()
    for name in names:
        tree.branch.add(name=name).file = b"x"
    if names_below:
        below = tree.branch.add(name="etc").filesystem.branch.add(name="app").filesystem
        for name in names_below:
            below.branch.add(name=name).file = b"x"
    service.container.filesystem = tree.SerializeToString()
    return service


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class ReaderTests(unittest.TestCase):
    TWO_PORTS = dict(ports=(80, 443, 80))
    TWO_NAMES = dict(names_below=("a", "b", "a"))

    def refused(self, call):
        for wrong, reason in ((self.TWO_PORTS, "two slots with the port 80"),
                              (self.TWO_NAMES, "two entries with the name 'a' in '/etc/app'")):
            with self.subTest(reason=reason):
                with self.assertRaisesRegex(service_lists.DuplicateEntry, reason):
                    call(_service(**wrong))

    def test_the_validation(self):
        self.refused(service_lists.check_service)

    def test_the_launch(self):
        # `launch_service` reads the declarations before it charges or asks a peer.
        self.refused(declarations_for_service)

    def test_the_build_refuses_before_it_writes_a_file(self):
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(microvm_build, "get_arch_tag", return_value="x86_64"), \
                mock.patch.object(microvm_build, "_is_service_built_for_arch",
                                  return_value=False), \
                mock.patch.object(microvm_build, "_validate_guest_assets",
                                  return_value=("k", "i")), \
                mock.patch.object(microvm_build, "_bundle_dir",
                                  return_value=microvm_build.Path(tmp)), \
                mock.patch.object(microvm_build, "_write_fs") as write:
            self.refused(lambda service: microvm_build.build(
                service, registry_pb2.Metadata(), service_id="svc"))
            write.assert_not_called()

    def test_a_partial_service_is_checked_without_its_tree(self):
        with mock.patch.object(service_lists, "load_container_filesystem",
                               side_effect=service_lists.FilesystemNotStored("partial")):
            service_lists.check_service(_service(**self.TWO_NAMES))
            with self.assertRaises(service_lists.DuplicateEntry):
                service_lists.check_service(_service(**self.TWO_PORTS))

    def test_another_order_and_one_name_in_two_directories_are_accepted(self):
        service = _service(ports=(443, 80), names=("z", "a", "b"), names_below=("b", "a"))
        service_lists.check_service(service)
        self.assertEqual(declarations_for_service(service), [])


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class StoreTests(unittest.TestCase):
    """The two places where a service comes in: an import, and a request with a service."""

    def stored(self, service):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = os.path.join(folder.name, "service")
        with open(path, "wb") as f:
            f.write(service.SerializeToString())
        return path

    def test_the_check_of_a_stored_service(self):
        for wrong in (ReaderTests.TWO_PORTS, ReaderTests.TWO_NAMES):
            with self.subTest(wrong=wrong), \
                    self.assertRaisesRegex(service_lists.DuplicateEntry, "to import has two"):
                service_lists.check_service_path(
                    self.stored(_service(**wrong)), "The service to import")
        service_lists.check_service_path(self.stored(_service(ports=(443, 80))))

    def test_an_import_stores_nothing(self):
        bee = mock.Mock(side_effect=lambda **_: iter([
            mock.Mock(dir=self.stored(registry_pb2.Metadata())),
            mock.Mock(dir=self.stored(_service(**ReaderTests.TWO_PORTS)))]))
        with mock.patch.object(import_bee, "read_from_file", bee), \
                mock.patch.object(import_bee.partial_service, "store_service") as store, \
                mock.patch.object(import_bee, "_block_names", return_value=set()), \
                mock.patch.object(import_bee, "_discard") as discard, \
                mock.patch("builtins.print") as said:
            self.assertIsNone(import_bee._import("x.celaut.bee", None, False, False))
        store.assert_not_called()
        discard.assert_called_once()
        self.assertIn("two slots with the port 80", str(said.call_args_list))

    def test_a_received_service_is_not_stored(self):
        iterable = object.__new__(receiving.AbstractInputServiceIterable)
        iterable.service_hash, iterable.hashes = "a" * 64, set()
        received = mock.Mock(type=celaut.Service,
                             dir=self.stored(_service(**ReaderTests.TWO_NAMES)))
        with mock.patch.object(receiving, "service_canonical"), \
                mock.patch.object(receiving, "save_service") as save, \
                self.assertRaisesRegex(service_lists.DuplicateEntry, "two entries"):
            iterable._AbstractInputServiceIterable__receive_service(received)
        save.assert_not_called()


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class PackerTests(unittest.TestCase):
    def packer(self, **document):
        packer = object.__new__(zip_with_dockerfile.ZipContainerPacker)
        packer.json, packer.service = document, celaut.Service()
        packer.aux_id, packer.blocks, packer._tar_metadata_by_path = "pack", [], {}
        packer.root_filesystem, packer.metadata = None, registry_pb2.Metadata()
        packer.nested_blocks = descriptor_blocks.NestedBlocks()
        packer.target_arch = "linux/amd64"
        return packer

    def test_the_slots_are_sorted_by_port(self):
        packer = self.packer(api=[{"port": 8080}, {"port": 80}, {"port": 443}])
        packer.parseApi()
        self.assertEqual([slot.port for slot in packer.service.api.slot], [80, 443, 8080])

    def test_two_slots_with_one_port_are_refused(self):
        with self.assertRaisesRegex(ValueError, "two slots with the port 80"):
            self.packer(api=[{"port": 80}, {"port": 443}, {"port": 80}]).parseApi()

    def tree(self, order):
        """The tree of one directory, when the file system lists its names in ``order``."""
        real = os.listdir
        with tempfile.TemporaryDirectory() as tmp:
            below = os.path.join(tmp, "pack", "filesystem", "etc")
            os.makedirs(below)
            for name in ("b", "a", "B", "\u00e9", "\uffee", "\U0001f600"):
                for directory in (below, os.path.dirname(below)):
                    path = os.path.join(directory, name)
                    with open(path, "w", encoding="utf-8"):
                        pass
                    os.utime(path, ns=(0, 0))
            for directory in (below, os.path.dirname(below)):
                os.utime(directory, ns=(0, 0))
            packer = self.packer(architecture="linux/amd64", init={"entry_path": ["/a"]})
            with mock.patch.object(zip_with_dockerfile, "CACHE", tmp + "/"), \
                    mock.patch.object(zip_with_dockerfile.os, "listdir",
                                      side_effect=lambda path: order(real(path))):
                packer.parseContainer()
            return packer.root_filesystem

    def test_the_entries_are_sorted_by_the_bytes_of_the_name(self):
        tree = self.tree(lambda names: sorted(names, reverse=True))
        below = next(branch for branch in tree.branch if branch.name == "etc").filesystem
        for directory in (tree, below):
            names = [branch.name.encode() for branch in directory.branch]
            self.assertGreater(len(names), 5)
            self.assertEqual(names, sorted(names))

    def test_two_packs_of_one_directory_are_equal(self):
        one = self.tree(sorted)
        two = self.tree(lambda names: sorted(names, reverse=True))
        self.assertEqual(one.SerializeToString(), two.SerializeToString())

    def test_the_hashes_of_a_dependency_are_sorted_by_type(self):
        names = ("sha3_256", "sha2_256", "blake2b_256")
        orders = []
        for given in (names, names[::-1]):
            target = celaut.Service.Workload.Dependency()
            service_json._populate_dependency(
                target, {"hash": [{"type": name, "value": "ab" * 32}
                                 for name in given]},
                descriptor_blocks.NestedBlocks(), "dependency")
            orders.append([bytes(h.type) for h in target.hash])
        self.assertEqual(orders[0], sorted(orders[0]))
        self.assertEqual(orders[0], orders[1])


if __name__ == "__main__":
    unittest.main()
