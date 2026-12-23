"""`at_init.disk_space` is the disk that the service has at its start, and its price (#831).

The images here are real and small: `mkfs.ext4` and `debugfs` need no root.
"""
import importlib
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

IMPORT_ERROR = None
try:
    from tests.config_bootstrap import load_example_config
    load_example_config()

    from protos import celaut_pb2 as celaut
    from protos import registry_pb2
    from src.utils import quantities
    ch_build = importlib.import_module("src.virtualizers.microvm.build")
    limits = importlib.import_module("src.virtualizers.microvm.limits")
    rootfs = importlib.import_module("src.virtualizers.microvm.rootfs")
    shares = importlib.import_module("src.virtualizers.microvm.shares")
    microvm_paths = importlib.import_module("src.virtualizers.microvm.paths")
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc

MIB = 1024 * 1024


def _service(files, at_init=None, at_most=None):
    filesystem = celaut.Service.Container.Filesystem()
    for name, content in files.items():
        branch = filesystem.branch.add()
        branch.name = name
        branch.file = content
    container = celaut.Service.Container(filesystem=filesystem.SerializeToString())
    scopes = {}
    if at_init is not None:
        scopes["at_init"] = registry_pb2.Sysresources(disk_space=at_init)
    if at_most is not None:
        scopes["at_most"] = registry_pb2.Sysresources(disk_space=at_most)
    if scopes:
        quantities.set_container(container.resources, **scopes)
    return celaut.Service(container=container)


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class DiskAtInitTests(unittest.TestCase):

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def _build(self, service):
        bundle_dir = self.tmp / microvm_paths.FAMILY_DIR_NAME / "svc" / "x86_64"
        with patch.object(ch_build, "get_arch_tag", return_value="x86_64"), \
                patch.object(ch_build, "_is_service_built_for_arch", return_value=False), \
                patch.object(ch_build, "_validate_guest_assets", return_value=("k", "i")), \
                patch.object(ch_build, "_bundle_dir", return_value=bundle_dir):
            ch_build.build(service, registry_pb2.Metadata(), service_id="svc")
        with open(bundle_dir / "bundle.json", encoding="utf-8") as f:
            return bundle_dir, json.load(f)

    def _assert_gives(self, bundle, at_init, content):
        image = Path(bundle["rootfs_path"])
        self.assertEqual(image.stat().st_size, bundle["rootfs_size_bytes"])
        self.assertEqual(bundle["service_disk_bytes"], at_init)
        _, free = ch_build._ext4_blocks(image)
        self.assertGreaterEqual(free * 4096, at_init - content + limits.LAUNCH_FILES_BYTES)

    def _launch_files_fit(self, image):
        runtime = self.tmp / "runtime"
        runtime.mkdir()
        copy = runtime / image.name
        shutil.copy2(image, copy)
        for name, size in (("__config__", 64 * 1024), (".__nodo_entrypoint", 64),
                           (".__nodo_virtiofs", 4096), (".__nodo_envs", MIB)):
            source = self.tmp / f"src{name}"
            source.write_bytes(os.urandom(size))
            rootfs.debugfs_write(copy, source, f"/{name}")
            back = self.tmp / f"back{name}"
            subprocess.run(["debugfs", "-R", f"dump /{name} {back}", str(copy)],
                           check=True, capture_output=True)
            self.assertEqual(back.read_bytes(), source.read_bytes(), name)

    def test_content_close_to_at_init_builds_and_takes_the_launch_files(self):
        at_init = 8 * MIB
        content = at_init - 4096
        _, bundle = self._build(_service({"data": os.urandom(content)}, at_init=at_init))
        self._assert_gives(bundle, at_init, content)
        self._launch_files_fit(Path(bundle["rootfs_path"]))

    def test_small_disk_gets_no_floor(self):
        _, bundle = self._build(_service({"a": b"x"}, at_init=16 * MIB))
        self._assert_gives(bundle, 16 * MIB, 1)
        self.assertLess(bundle["rootfs_size_bytes"], 32 * MIB)

    def test_larger_disk_pays_the_structures_on_top(self):
        _, bundle = self._build(_service({"a": b"x"}, at_init=300 * MIB))
        self._assert_gives(bundle, 300 * MIB, 1)
        self.assertGreater(bundle["rootfs_size_bytes"], 300 * MIB)
        self.assertLess(bundle["rootfs_size_bytes"], 360 * MIB)

    def test_many_small_files_use_more_blocks_than_bytes_and_still_build(self):
        files = {f"f{i}": b"x" for i in range(1500)}
        _, bundle = self._build(_service(files, at_init=MIB))
        self._assert_gives(bundle, MIB, len(files))

    def test_content_above_at_init_is_refused_with_both_figures(self):
        service = _service({"data": b"x" * (2 * MIB)}, at_init=MIB)
        with self.assertRaisesRegex(RuntimeError, rf"{2 * MIB}.*{MIB}.*at_init\.disk_space"):
            self._build(service)
        self.assertEqual(list(self.tmp.rglob("rootfs.ext4")), [])

    def test_at_init_above_at_most_is_refused(self):
        with self.assertRaisesRegex(RuntimeError, "above the .* of at_most.disk_space"):
            self._build(_service({"a": b"x"}, at_init=2 * MIB, at_most=MIB))

    def test_with_no_at_init_the_image_is_not_above_at_most(self):
        _, bundle = self._build(_service({"a": b"x" * MIB}, at_most=16 * MIB))
        self.assertEqual(bundle["rootfs_size_bytes"], 16 * MIB)
        self.assertIsNone(bundle["service_disk_bytes"])

    def test_links_into_the_host_are_not_content(self):
        (self.tmp / "tree").mkdir()
        os.symlink("/bin/sh", self.tmp / "tree" / "sh")
        self.assertEqual(ch_build._dir_size_bytes(self.tmp / "tree"), len("/bin/sh"))

    def test_a_write_into_a_full_image_fails(self):
        image = self.tmp / "full.ext4"
        subprocess.run(["mkfs.ext4", "-b", "4096", "-m", "0", str(image), "512"],
                       check=True, capture_output=True)
        big = self.tmp / "big"
        big.write_bytes(os.urandom(4 * MIB))
        with self.assertRaisesRegex(rootfs.MicroVMError, "no room"):
            rootfs.debugfs_write(image, big, "/__config__")

    def test_offer_instance_and_tick_have_the_figure_of_at_init(self):
        at_init = 16 * MIB
        service = _service({"a": b"x"}, at_init=at_init, at_most=64 * MIB)
        declared = quantities.local_resources(service.container.resources).at_init
        offered = limits.billable_resources(declared).disk_space
        bundle_dir, bundle = self._build(service)

        runtime = self.tmp / "vm"
        runtime.mkdir()
        image = runtime / "rootfs.ext4"
        shutil.copy2(bundle["rootfs_path"], image)
        rootfs.record_service_disk(image, bundle)

        self.assertGreater(image.stat().st_size, at_init)
        self.assertEqual(offered, at_init)
        self.assertEqual(rootfs.runtime_disk_bytes("[t]", image), at_init)
        self.assertEqual(
            limits.billable_resources(
                declared, built_rootfs_size_bytes=bundle["rootfs_size_bytes"]).disk_space,
            at_init)
        state = {"exported_shares": ["s"], "rootfs_path": str(image)}
        with patch.object(shares, "load_runtime_state", return_value=state), \
                patch.object(shares, "share_bytes", return_value=1000):
            self.assertEqual(shares.resolved_disk_bytes("vm"), at_init + 1000)

    def test_only_an_image_made_for_at_init_is_built(self):
        service = _service({"a": b"x"}, at_init=16 * MIB)
        bundle_dir, bundle = self._build(service)
        with patch.object(microvm_paths, "cache_root", return_value=str(self.tmp)), \
                patch.object(ch_build, "CACHE", str(self.tmp)):
            self.assertTrue(ch_build._is_service_built_for_arch("svc", "x86_64", service=service))
            bundle.pop("service_disk_bytes")
            (bundle_dir / "bundle.json").write_text(json.dumps(bundle))
            self.assertFalse(ch_build._is_service_built_for_arch("svc", "x86_64", service=service))


if __name__ == "__main__":
    unittest.main()
