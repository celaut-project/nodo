"""Two starts of one service at the same time make one image (#963).

The images here are real and small: `mkfs.ext4` needs no root.
"""
import json
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

IMPORT_ERROR = None
try:
    from tests.config_bootstrap import load_example_config
    load_example_config()
    from protos import celaut_pb2, registry_pb2
    from src.virtualizers.microvm import build as microvm_build
    from src.virtualizers.microvm import bundle as microvm_bundle
    from src.virtualizers.microvm import paths
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc

SERVICE = "a" * 64
ARCH = "linux/amd64"


def _service():
    service = celaut_pb2.Service()
    service.container.init.entry_path.append("/app")
    filesystem = celaut_pb2.Service.Container.Filesystem()
    filesystem.branch.add(name="app").file = b"#!/bin/sh\n"
    service.container.filesystem = filesystem.SerializeToString()
    return service


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
@unittest.skipUnless(shutil.which("mkfs.ext4"), "mkfs.ext4 is not installed")
class ConcurrentBuildTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        kernel, initramfs = self.root / "kernel", self.root / "initramfs"
        kernel.touch()
        initramfs.touch()
        for target, name, value in (
                (paths, "cache_root", mock.Mock(return_value=str(self.root / "cache"))),
                (microvm_build, "CACHE", str(self.root / "cache")),
                (microvm_build, "get_arch_tag", mock.Mock(return_value=ARCH)),
                (microvm_build, "_validate_guest_assets",
                 mock.Mock(return_value=(str(kernel), str(initramfs))))):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.made = []
        real = microvm_build._run_mkfs_ext4

        def slow_mkfs(*args, **kwargs):
            self.made.append(args)
            result = real(*args, **kwargs)
            time.sleep(0.3)
            return result

        patch = mock.patch.object(microvm_build, "_run_mkfs_ext4", side_effect=slow_mkfs)
        patch.start()
        self.addCleanup(patch.stop)

    def bundle_dir(self):
        return paths.bundle_dir(SERVICE, ARCH)

    def build(self):
        return microvm_build.build(_service(), registry_pb2.Metadata(), service_id=SERVICE)

    def images_made(self):
        return len(self.made)

    def assert_one_whole_bundle(self):
        self.assertEqual(sorted(p.name for p in self.bundle_dir().iterdir()),
                         ["bundle.json", "rootfs.ext4"])
        bundle = json.loads((self.bundle_dir() / "bundle.json").read_text())
        self.assertEqual(bundle["rootfs_path"], str(self.bundle_dir() / "rootfs.ext4"))
        self.assertTrue(microvm_build.is_service_built(SERVICE))

    def test_two_starts_use_one_image(self):
        results, images = [], []

        def start():
            try:
                results.append(self.build())
                images.append((self.bundle_dir() / "rootfs.ext4").stat().st_ino)
            except Exception as e:
                results.append(e)

        threads = [threading.Thread(target=start) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(60)
        self.assertEqual(results, [SERVICE, SERVICE])
        self.assertEqual(self.images_made(), 1)
        self.assertEqual(len(set(images)), 1)
        self.assert_one_whole_bundle()

    def test_a_build_waits_for_the_build_of_another_process(self):
        with microvm_build._build_lock(SERVICE, ARCH):
            pass  # It makes the file.
        lock, = paths.build_locks_root().iterdir()
        holder = subprocess.Popen(
            [sys.executable, "-c",
             "import fcntl, sys; f = open(sys.argv[1], 'a'); fcntl.flock(f, fcntl.LOCK_EX); "
             "print('held', flush=True); sys.stdin.read()", str(lock)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        try:
            self.assertEqual(holder.stdout.readline(), "held\n")
            waiting = threading.Thread(target=self.build)
            waiting.start()
            waiting.join(0.5)
            self.assertTrue(waiting.is_alive())
            self.assertEqual(self.images_made(), 0)
        finally:
            holder.communicate("")
        waiting.join(60)
        self.assertEqual(self.images_made(), 1)
        self.assert_one_whole_bundle()

    def test_a_build_that_fails_leaves_nothing_and_the_next_one_builds(self):
        with mock.patch.object(microvm_build, "_mkfs_ext4", side_effect=RuntimeError("no")), \
                self.assertRaises(RuntimeError):
            self.build()
        self.assertEqual(list(self.bundle_dir().iterdir()), [])
        self.assertFalse(microvm_build.is_service_built(SERVICE))
        self.build()
        self.assert_one_whole_bundle()

    def test_an_image_is_in_its_place_only_when_it_is_whole(self):
        seen = []
        real = microvm_build._run_mkfs_ext4.side_effect

        def mkfs(*args, **kwargs):
            result = real(*args, **kwargs)
            seen.append((self.bundle_dir() / "rootfs.ext4").exists())
            return result

        with mock.patch.object(microvm_build, "_run_mkfs_ext4", side_effect=mkfs):
            self.build()
        self.assertEqual(seen, [False])
        self.assert_one_whole_bundle()

    def test_the_locks_are_not_a_service(self):
        self.build()
        with self.assertRaises(ValueError):
            microvm_build.remove_built_service(paths.build_locks_root().name)


if __name__ == "__main__":
    unittest.main()
