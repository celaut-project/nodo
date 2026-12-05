import os
import stat
import tempfile
import unittest
import importlib
import json
from pathlib import Path
from unittest.mock import patch

from src.utils.filesystem_xattrs import filesystem_metadata_xattrs, FilesystemNodeMetadata

IMPORT_ERROR = None
try:
    # Before anything that builds a ConfigManager at import: the shipped example
    # points STORAGE at /nodo, which only exists on an installed node.
    from tests.config_bootstrap import load_example_config
    load_example_config()

    from tests.share_policies import declare_entry_metadata
    from protos import celaut_pb2 as celaut
    from protos import registry_pb2
    from src.utils import keyvalue, quantities
    from src.utils.hashing import SHA3_256_ID
    ch_build = importlib.import_module("src.virtualizers.microvm.build")
    ch_limits = importlib.import_module("src.virtualizers.microvm.limits")
    microvm_paths = importlib.import_module("src.virtualizers.microvm.paths")
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc
    celaut = None  # type: ignore[assignment]
    ch_build = None  # type: ignore[assignment]
    ch_limits = None  # type: ignore[assignment]


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class CloudHypervisorBuildMetadataTests(unittest.TestCase):
    def _security_context(
        self,
        *,
        service_id: str = "svc",
        policy: str = "deny",
        trusted: bool = False,
        require_trusted: bool = True,
        allowlist=(),
        path_confinement: bool = True,
    ):
        return ch_build._BuildSecurityContext(
            service_id=service_id,
            path_confinement=path_confinement,
            device_nodes_policy=policy,
            require_trusted_service_for_devices=require_trusted,
            service_is_trusted_for_devices=trusted,
            device_allowlist=tuple(allowlist),
        )

    def test_validate_branch_name_rejects_dangerous_segments(self):
        with self.assertRaisesRegex(RuntimeError, "empty names"):
            ch_build._validate_branch_name("", "/")
        with self.assertRaisesRegex(RuntimeError, "not allowed"):
            ch_build._validate_branch_name("..", "/")
        with self.assertRaisesRegex(RuntimeError, "'/' is not allowed"):
            ch_build._validate_branch_name("a/b", "/")

    def test_normalize_guest_path_rejects_path_traversal(self):
        with self.assertRaisesRegex(RuntimeError, "path traversal"):
            ch_build._normalize_guest_path("../etc/passwd", "test", allow_root=False)

    def test_safe_rootfs_path_rejects_escape_via_symlink_parent(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir) / "rootfs"
            outside = Path(tmpdir) / "outside"
            root.mkdir()
            outside.mkdir()
            (root / "dir").mkdir()
            os.symlink(str(outside), root / "dir" / "evil")

            ctx = self._security_context()
            with self.assertRaisesRegex(RuntimeError, "escapes rootfs confinement"):
                ch_build._safe_rootfs_path(root, "/dir/evil/target", ctx)

    def test_decode_branch_metadata_rejects_partial_contract(self):
        branch = celaut.Service.Container.Filesystem.ItemBranch()
        branch.name = "file.txt"
        branch.file = b"hello"
        keyvalue.set_value(branch.xattrs, "mode", str(stat.S_IFREG | 0o644).encode("utf-8"))

        with self.assertRaisesRegex(RuntimeError, "Invalid filesystem metadata xattrs"):
            ch_build._decode_branch_metadata(branch, "/file.txt", entry_metadata=True)

    def test_decode_branch_metadata_reads_nothing_without_the_setting(self):
        branch = celaut.Service.Container.Filesystem.ItemBranch()
        branch.name = "file.txt"
        branch.file = b"hello"
        keyvalue.set_value(branch.xattrs, "mode", str(stat.S_IFREG | 0o644).encode("utf-8"))

        # Not even a partial contract is an error: no xattr is read.
        self.assertIsNone(
            ch_build._decode_branch_metadata(branch, "/file.txt", entry_metadata=False)
        )

    def _tree_with_keys(self, declared):
        branch = celaut.Service.Container.Filesystem.ItemBranch()
        branch.name = "app"
        branch.file = b"x"
        keyvalue.update(branch.xattrs, filesystem_metadata_xattrs(FilesystemNodeMetadata(
            mode=stat.S_IFREG | 0o755, uid=0, gid=0, mtime_ns=0,
            device_major=0, device_minor=0, device_is_block=False,
        )))
        fs = celaut.Service.Container.Filesystem()
        fs.branch.append(branch)
        if declared:
            declare_entry_metadata(fs)
        return fs

    def test_build_refuses_keys_without_the_setting_before_building(self):
        service = celaut.Service(container=celaut.Service.Container(
            filesystem=self._tree_with_keys(declared=False).SerializeToString()))
        with tempfile.TemporaryDirectory() as tmpdir, \
                patch.object(ch_build, "get_arch_tag", return_value="x86_64"), \
                patch.object(ch_build, "_is_service_built_for_arch", return_value=False), \
                patch.object(ch_build, "_validate_guest_assets", return_value=("k", "i")), \
                patch.object(ch_build, "_bundle_dir", return_value=Path(tmpdir)), \
                patch.object(ch_build, "_write_fs") as write_fs:
            with self.assertRaisesRegex(RuntimeError, "Pack the service again"):
                ch_build.build(service, registry_pb2.Metadata(), service_id="svc")
            write_fs.assert_not_called()

    def test_a_tree_with_the_setting_is_written_with_its_metadata(self):
        fs = self._tree_with_keys(declared=True)
        with tempfile.TemporaryDirectory() as tmpdir:
            symlinks = []
            legacy = set()
            with patch.object(ch_build, "copy_block_if_exists", return_value=False), \
                    patch.object(ch_build.os, "lchown"), patch.object(ch_build.os, "utime"):
                ch_build._write_fs(
                    fs_element=fs, root_dir=Path(tmpdir), parent_rel_path="/",
                    symlinks=symlinks, legacy_regular_files=legacy,
                    security_context=self._security_context(), entry_metadata=True,
                )
            written = Path(tmpdir) / "app"
            self.assertTrue(written.is_file())
            self.assertEqual(stat.S_IMODE(written.stat().st_mode), 0o755)
            self.assertNotIn(written, legacy)

    def test_write_item_legacy_file_tracks_fallback_candidates(self):
        branch = celaut.Service.Container.Filesystem.ItemBranch()
        branch.name = "legacy.bin"
        branch.file = b"legacy"

        with tempfile.TemporaryDirectory() as tmpdir:
            symlinks = []
            legacy_regular_files = set()
            with patch.object(ch_build, "copy_block_if_exists", return_value=False):
                ch_build._write_item(
                    branch=branch,
                    root_dir=Path(tmpdir),
                    parent_rel_path="/",
                    symlinks=symlinks,
                    legacy_regular_files=legacy_regular_files,
                    security_context=self._security_context(),
                    entry_metadata=False,
                )

            written = Path(tmpdir) / "legacy.bin"
            self.assertTrue(written.is_file())
            self.assertEqual(symlinks, [])
            self.assertIn(written, legacy_regular_files)

    # A 74-byte file of the onnx 1.17.0 wheel
    # (onnx/backend/test/data/node/test_sequence_map_add_2_sequences/
    # test_data_set_0/input_0.pb). It parses as a Buffer.Block with no usable hash.
    ONNX_INPUT_PB = bytes.fromhex(
        "0a02783010011a1e080610014a1853a25b3f7de5583fdfa11f3faecdc43e7556983ede4b"
        "683d1a0a080110014a049b998b3e1a16080410014a108690f43e4aea4f3f91bff53e171bc93e"
    )

    def test_write_item_writes_inline_bytes_that_parse_as_a_block_with_no_hash(self):
        # #488: this file stopped the build with "Block reconstruction failed.
        # block_id=''", so the service could never start.
        branch = celaut.Service.Container.Filesystem.ItemBranch()
        branch.name = "input_0.pb"
        branch.file = self.ONNX_INPUT_PB

        with tempfile.TemporaryDirectory() as tmpdir:
            ch_build._write_item(
                branch=branch,
                root_dir=Path(tmpdir),
                parent_rel_path="/",
                symlinks=[],
                legacy_regular_files=set(),
                security_context=self._security_context(),
                hash_types=(SHA3_256_ID,),
                entry_metadata=False,
            )

            self.assertEqual((Path(tmpdir) / "input_0.pb").read_bytes(), self.ONNX_INPUT_PB)

    def test_write_item_still_refuses_a_pointer_to_a_missing_block(self):
        # The guard of #131 stays: a real pointer whose block is not in the
        # registry must not be written as the file.
        pointer = ch_build.buffer_pb2.Buffer.Block()
        pointer_hash = pointer.hashes.add()
        pointer_hash.type = b""
        pointer_hash.value = bytes(range(32))
        branch = celaut.Service.Container.Filesystem.ItemBranch()
        branch.name = "big.bin"
        branch.file = pointer.SerializeToString()

        with tempfile.TemporaryDirectory() as tmpdir:
            with patch.object(ch_build, "copy_block_if_exists", return_value=False):
                with self.assertRaisesRegex(RuntimeError, "Block reconstruction failed"):
                    ch_build._write_item(
                        branch=branch,
                        root_dir=Path(tmpdir),
                        parent_rel_path="/",
                        symlinks=[],
                        legacy_regular_files=set(),
                        security_context=self._security_context(),
                        entry_metadata=False,
                    )

    def test_write_item_rejects_mismatched_link_dst(self):
        branch = celaut.Service.Container.Filesystem.ItemBranch()
        branch.name = "safe-link"
        branch.link.src = "/bin/sh"
        branch.link.dst = "/tmp/other"
        metadata = FilesystemNodeMetadata(
            mode=stat.S_IFLNK | 0o777,
            uid=os.getuid(),
            gid=os.getgid(),
            mtime_ns=1,
            device_major=0,
            device_minor=0,
            device_is_block=False,
        )
        keyvalue.update(branch.xattrs, filesystem_metadata_xattrs(metadata))

        with tempfile.TemporaryDirectory() as tmpdir:
            with self.assertRaisesRegex(RuntimeError, "Invalid link.dst"):
                ch_build._write_item(
                    branch=branch,
                    root_dir=Path(tmpdir),
                    parent_rel_path="/",
                    symlinks=[],
                    entry_metadata=True,
                    legacy_regular_files=set(),
                    security_context=self._security_context(),
                )

    def test_create_device_node_calls_mknod_with_expected_mode_and_dev(self):
        metadata = FilesystemNodeMetadata(
            mode=stat.S_IFCHR | 0o660,
            uid=0,
            gid=0,
            mtime_ns=0,
            device_major=1,
            device_minor=3,
            device_is_block=False,
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            dev_path = Path(tmpdir) / "dev-null"
            with patch.object(ch_build.os, "mknod") as mock_mknod:
                ch_build._create_device_node(
                    dev_path,
                    metadata,
                    "/dev-null",
                    self._security_context(
                        policy="allowlist",
                        trusted=True,
                        require_trusted=True,
                        allowlist=[
                            ch_build._DeviceAllowlistEntry(
                                path="/dev-null",
                                is_block=False,
                                major=1,
                                minor=3,
                                mode=0o660,
                            )
                        ],
                    ),
                )

            expected_dev = os.makedev(1, 3)
            mock_mknod.assert_called_once_with(dev_path, metadata.mode, expected_dev)

    def test_authorize_device_node_denies_by_default_policy(self):
        metadata = FilesystemNodeMetadata(
            mode=stat.S_IFCHR | 0o660,
            uid=0,
            gid=0,
            mtime_ns=0,
            device_major=1,
            device_minor=3,
            device_is_block=False,
        )
        with self.assertRaisesRegex(RuntimeError, "denied by policy"):
            ch_build._authorize_device_node(
                metadata=metadata,
                rel_path="/dev/null",
                security_context=self._security_context(policy="deny"),
            )

    def test_authorize_device_node_requires_trusted_service_when_enabled(self):
        metadata = FilesystemNodeMetadata(
            mode=stat.S_IFCHR | 0o660,
            uid=0,
            gid=0,
            mtime_ns=0,
            device_major=1,
            device_minor=3,
            device_is_block=False,
        )
        allow_entry = ch_build._DeviceAllowlistEntry(
            path="/dev/null",
            is_block=False,
            major=1,
            minor=3,
            mode=0o660,
        )
        with self.assertRaisesRegex(RuntimeError, "untrusted service"):
            ch_build._authorize_device_node(
                metadata=metadata,
                rel_path="/dev/null",
                security_context=self._security_context(
                    policy="allowlist",
                    trusted=False,
                    require_trusted=True,
                    allowlist=[allow_entry],
                ),
            )

    def test_authorize_device_node_blocks_dangerous_mode_bits(self):
        metadata = FilesystemNodeMetadata(
            mode=stat.S_IFCHR | 0o4660,  # setuid
            uid=0,
            gid=0,
            mtime_ns=0,
            device_major=1,
            device_minor=3,
            device_is_block=False,
        )
        allow_entry = ch_build._DeviceAllowlistEntry(
            path="/dev/null",
            is_block=False,
            major=1,
            minor=3,
            mode=0o660,
        )
        with self.assertRaisesRegex(RuntimeError, "forbidden mode bits"):
            ch_build._authorize_device_node(
                metadata=metadata,
                rel_path="/dev/null",
                security_context=self._security_context(
                    policy="allowlist",
                    trusted=True,
                    require_trusted=True,
                    allowlist=[allow_entry],
                ),
            )

    def test_apply_regular_metadata_fails_strictly_on_chown_error(self):
        with tempfile.NamedTemporaryFile() as tmp:
            path = Path(tmp.name)
            metadata = FilesystemNodeMetadata(
                mode=stat.S_IFREG | 0o644,
                uid=os.getuid() + 1,
                gid=os.getgid(),
                mtime_ns=int(path.stat().st_mtime_ns),
                device_major=0,
                device_minor=0,
                device_is_block=False,
            )

            with patch.object(ch_build.os, "lchown", side_effect=PermissionError("denied")):
                with self.assertRaisesRegex(RuntimeError, "Failed to apply ownership"):
                    ch_build._apply_regular_metadata(path, metadata, "/tmp-file")

    def test_apply_chmod_fails_when_secure_nofollow_not_supported(self):
        with tempfile.NamedTemporaryFile() as tmp:
            path = Path(tmp.name)
            with patch.object(ch_build.os, "chmod", side_effect=TypeError("no-follow unsupported")):
                with self.assertRaisesRegex(RuntimeError, "secure no-follow chmod is not supported"):
                    ch_build._apply_chmod(path, stat.S_IFREG | 0o644, "/tmp-file")

    def test_apply_symlink_preserves_metadata_when_available(self):
        branch = celaut.Service.Container.Filesystem.ItemBranch()
        branch.name = "app-link"
        branch.link.src = "/bin/app"
        branch.link.dst = "/app-link"
        metadata = FilesystemNodeMetadata(
            mode=stat.S_IFLNK | 0o777,
            uid=os.getuid(),
            gid=os.getgid(),
            mtime_ns=1712000000000000000,
            device_major=0,
            device_minor=0,
            device_is_block=False,
        )
        keyvalue.update(branch.xattrs, filesystem_metadata_xattrs(metadata))

        with tempfile.TemporaryDirectory() as tmpdir:
            root_dir = Path(tmpdir)
            symlinks = []
            legacy_regular_files = set()
            ch_build._write_item(
                branch=branch,
                root_dir=root_dir,
                parent_rel_path="/",
                symlinks=symlinks,
                legacy_regular_files=legacy_regular_files,
                security_context=self._security_context(),
                entry_metadata=True,
            )

            with patch.object(ch_build.os, "chown"), patch.object(ch_build.os, "utime"):
                ch_build._apply_symlinks(
                    symlinks=symlinks,
                    root_dir=root_dir,
                    security_context=self._security_context(),
                )

            self.assertTrue((root_dir / "app-link").is_symlink())

    def test_resolve_initial_rootfs_size_bytes_respects_requested_disk_space(self):
        requested = 2 * ch_limits.MIN_ROOTFS_BYTES
        service = celaut.Service(
            container=celaut.Service.Container(
                resources=quantities.container_resources(registry_pb2.Resources(
                    at_init=registry_pb2.Sysresources(disk_space=requested),
                    at_most=registry_pb2.Sysresources(disk_space=4 * requested),
                ))
            )
        )

        size_bytes = ch_limits.initial_rootfs_size_bytes(
            service=service,
            total_bytes=1024,
        )

        # The declared at_init figure, once it is above the image floor.
        self.assertEqual(size_bytes, requested)

    def test_resolve_initial_rootfs_size_bytes_keeps_filesystem_overhead_floor(self):
        service = celaut.Service(
            container=celaut.Service.Container(
                resources=quantities.container_resources(registry_pb2.Resources(
                    at_most=registry_pb2.Sysresources(disk_space=1024),
                ))
            )
        )

        # Big enough that the tree plus the overhead is what sets the size, not the floor.
        total_bytes = ch_limits.MIN_ROOTFS_BYTES
        size_bytes = ch_limits.initial_rootfs_size_bytes(
            service=service,
            total_bytes=total_bytes,
        )

        self.assertEqual(size_bytes, total_bytes + ch_limits.OVERHEAD_BYTES)

    def test_is_service_built_for_arch_rejects_bundle_smaller_than_requested_disk(self):
        service = celaut.Service(
            container=celaut.Service.Container(
                resources=quantities.container_resources(registry_pb2.Resources(
                    at_most=registry_pb2.Sysresources(disk_space=4096),
                ))
            )
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            bundle_dir = Path(tmpdir) / microvm_paths.FAMILY_DIR_NAME / "svc" / "x86_64"
            bundle_dir.mkdir(parents=True)
            (bundle_dir / "rootfs.ext4").write_bytes(b"x" * 2048)
            with open(bundle_dir / "bundle.json", "w", encoding="utf-8") as f:
                json.dump({"rootfs_size_bytes": 2048}, f)

            with patch.object(microvm_paths, "cache_root", return_value=tmpdir), \
                 patch.object(ch_build, "CACHE", tmpdir):
                self.assertFalse(
                    ch_build._is_service_built_for_arch("svc", "x86_64", service=service)
                )

    def test_is_service_built_for_arch_accepts_bundle_large_enough_for_requested_disk(self):
        service = celaut.Service(
            container=celaut.Service.Container(
                resources=quantities.container_resources(registry_pb2.Resources(
                    at_most=registry_pb2.Sysresources(disk_space=4096),
                ))
            )
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            bundle_dir = Path(tmpdir) / microvm_paths.FAMILY_DIR_NAME / "svc" / "x86_64"
            bundle_dir.mkdir(parents=True)
            (bundle_dir / "rootfs.ext4").write_bytes(b"x" * 8192)
            with open(bundle_dir / "bundle.json", "w", encoding="utf-8") as f:
                json.dump({"rootfs_size_bytes": 8192}, f)

            with patch.object(microvm_paths, "cache_root", return_value=tmpdir), \
                 patch.object(ch_build, "CACHE", tmpdir):
                self.assertTrue(
                    ch_build._is_service_built_for_arch("svc", "x86_64", service=service)
                )


if __name__ == "__main__":
    unittest.main()
