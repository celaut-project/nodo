"""The one place both hypervisors materialize a guest's shared filesystems.

Whatever a backend does with the result afterwards -- cloud-hypervisor splices
the `--fs` arguments in, QEMU builds vhost-user-fs devices off the mount state --
the resolving, granting, seeding and mount-plan injection happen here, once.
"""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

try:
    from protos import celaut_pb2 as celaut
    from tests.bibliography_helper import with_filesystem
    from tests.share_policies import add_share
    from src.manager.shares import ShareAuthorizationError
    from src.utils.shared_filesystems import ShareRef, exported_refs
    from src.virtualizers.microvm import shares
    IMPORT_ERROR = None
except Exception as exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = exc
    celaut = shares = ShareRef = exported_refs = ShareAuthorizationError = None


def _dir(name, xattrs=None, children=None):
    b = celaut.Service.Container.Filesystem.ItemBranch(name=name)
    b.filesystem.SetInParent()
    for c in (children or []):
        b.filesystem.branch.append(c)
    add_share(b, xattrs)
    return b


def _service(*branches):
    s = celaut.Service()
    fs = celaut.Service.Container.Filesystem()
    for b in branches:
        fs.branch.append(b)
    return with_filesystem(s, fs)


@unittest.skipIf(IMPORT_ERROR, f"imports unavailable: {IMPORT_ERROR}")
class MaterializeSharesTest(unittest.TestCase):
    def _run(self, service, father_id="", granted=None, config=None, metadata=None):
        """Call materialize_shares with the host side stubbed out, and report
        what it asked the backend and the image to do.

        ``granted`` is what authorization returned; whether it *should* have is
        tests/test_manager_shares.py's subject, not this one's.
        """
        seen = {}

        def fake_attach(mounts, vmachine_id, **kwargs):
            seen["mounts"] = mounts
            seen["vmachine_id"] = vmachine_id
            seen["seed_fn"] = kwargs["seed_fn"]
            return ["--fs", "device"], [
                {"share_id_hex": m.share_id_hex} for m in mounts
            ]

        with tempfile.TemporaryDirectory() as runtime_dir:
            with patch.object(shares, "attach_virtiofs_backends", side_effect=fake_attach), \
                 patch.object(shares, "authorize_shares", return_value=granted or []), \
                 patch.object(shares, "rundev_host_dirs", return_value={}), \
                 patch.object(shares.rootfs, "debugfs_write") as write, \
                 patch.object(shares.paths, "cache_root", return_value=runtime_dir):
                setup = shares.materialize_shares(
                    service=service,
                    config=config,
                    vmachine_id="vm-self",
                    father_id=father_id,
                    rootfs_path=Path(runtime_dir) / "rootfs.ext4",
                    runtime_dir=Path(runtime_dir),
                    log_prefix="[TEST][vm-self]",
                    metadata=metadata,
                )
                seen["injection"] = write.call_args
                plan = Path(runtime_dir) / shares.GUEST_MOUNT_PLAN_PATH.lstrip("/")
                seen["plan"] = json.loads(plan.read_text()) if plan.is_file() else None
        return setup, seen

    def test_an_ordinary_service_is_a_complete_no_op(self):
        setup, seen = self._run(_service(_dir("mnt", children=[_dir("photos")])))
        self.assertEqual(setup, shares.NO_SHARES)
        self.assertFalse(setup.any)
        self.assertNotIn("mounts", seen)      # no backend was started
        self.assertIsNone(seen["injection"])  # nothing written into the image
        self.assertIsNone(seen["plan"])

    def test_an_exporter_gets_devices_a_mount_plan_and_owns_the_share(self):
        setup, seen = self._run(_service(_dir("data", {"shared": b"true"})))
        self.assertEqual(setup.fs_device_args, ["--fs", "device"])
        self.assertTrue(setup.any)
        # It owns what it exports, which is what lets its teardown remove the data.
        self.assertEqual(
            setup.exported_share_ids, [m["share_id_hex"] for m in setup.mounts_state]
        )
        self.assertEqual(seen["plan"], [{"tag": seen["mounts"][0].tag, "path": "/data", "ro": False}])
        self.assertEqual(
            seen["injection"].kwargs["guest_target"], shares.GUEST_MOUNT_PLAN_PATH
        )
        # The seed is the image that the build made of what the exporter packaged there.
        with patch.object(shares.share_images, "create") as create:
            shares._copy_seed({"/data": "/bundle/share-0.ext4"}, seen["mounts"][0], Path("/dest"))
        create.assert_called_once_with(Path("/bundle/share-0.ext4"), Path("/dest"))

    def test_a_read_only_image_exports_and_mounts_read_only(self):
        metadata = MagicMock(read_only=True)
        setup, seen = self._run(
            _service(_dir("data", {"shared": b"true"})), metadata=metadata
        )
        self.assertTrue(setup.any)
        self.assertTrue(seen["mounts"][0].readonly)
        self.assertEqual(seen["plan"][0]["ro"], True)

    def test_an_inherited_share_is_mounted_where_the_child_declared_it(self):
        # The coordinator exports /data as `hdfs-data`; the datanode mounts that
        # same share at /mnt/hdfs.
        exporter = _service(_dir("data", {"shared": b"true", "share_tag": b"hdfs-data"}))
        parent_setup, _ = self._run(exporter)
        [export_ref] = exported_refs(exporter, "vm-self")

        child = _service(_dir("mnt", children=[
            _dir("hdfs", {"guest": b"true", "share_tag": b"hdfs-data"})
        ]))
        inherited = ShareRef(
            share_id=export_ref.share_id, name="hdfs-data", env="", discriminator="",
            path="/mnt/hdfs", readonly=True,
        )
        setup, seen = self._run(child, father_id="vm-parent", granted=[inherited])

        self.assertEqual(
            [m["share_id_hex"] for m in setup.mounts_state], parent_setup.exported_share_ids
        )
        self.assertEqual(seen["plan"], [
            {"tag": seen["mounts"][0].tag, "path": "/mnt/hdfs", "ro": True}
        ])
        # A guest of a share never exports it, so its teardown never owns it.
        self.assertEqual(setup.exported_share_ids, [])

    def test_the_reserving_vm_is_the_one_being_built(self):
        # The share is reserved under this VM's id before its process exists,
        # which is what stops a parent's teardown from deleting it mid-boot.
        _setup, seen = self._run(_service(_dir("data", {"shared": b"true"})))
        self.assertEqual(seen["vmachine_id"], "vm-self")

    def test_a_refused_share_stops_the_launch_instead_of_starting_bare(self):
        # `guest` is an execution precondition: authorization raising is the
        # whole answer, and nothing is materialized.
        child = _service(_dir("data", {"guest": b"true"}))
        with tempfile.TemporaryDirectory() as runtime_dir:
            with patch.object(shares, "authorize_shares",
                              side_effect=ShareAuthorizationError("not exported")), \
                 patch.object(shares, "attach_virtiofs_backends",
                              side_effect=AssertionError("must not attach")), \
                 patch.object(shares.paths, "cache_root", return_value=runtime_dir):
                with self.assertRaises(ShareAuthorizationError):
                    shares.materialize_shares(
                        service=child, config=None, vmachine_id="vm-self",
                        father_id="vm-parent",
                        rootfs_path=Path(runtime_dir) / "rootfs.ext4",
                        runtime_dir=Path(runtime_dir), log_prefix="[TEST]",
                    )


if __name__ == "__main__":
    unittest.main()


@unittest.skipIf(IMPORT_ERROR, f"imports unavailable: {IMPORT_ERROR}")
class FailedLaunchReleaseTest(unittest.TestCase):
    """A VM that fails to start keeps no runtime state for a kill to read its shares
    from, so the launcher gives them back itself (release_shares)."""

    def test_nothing_to_release_for_an_ordinary_service(self):
        with patch.object(shares, "teardown_virtiofs_for_vm") as teardown:
            shares.release_shares("vm-1", shares.NO_SHARES, "[t]")
        teardown.assert_not_called()

    def test_the_shares_of_a_failed_launch_are_released(self):
        mounts_state = [{"share_id_hex": "a" * 64, "pid": 7}]
        setup = shares.ShareSetup([], mounts_state, [])
        with tempfile.TemporaryDirectory() as root, \
             patch.object(shares.paths, "cache_root", return_value=root), \
             patch.object(shares, "teardown_virtiofs_for_vm") as teardown:
            shares.release_shares("vm-1", setup, "[t]")
        teardown.assert_called_once()
        self.assertEqual(teardown.call_args.kwargs["vmachine_id"], "vm-1")
        self.assertEqual(teardown.call_args.kwargs["mounts_state"], mounts_state)

    def test_a_release_that_fails_does_not_mask_the_launch_error(self):
        setup = shares.ShareSetup([], [{"share_id_hex": "a" * 64}], [])
        with tempfile.TemporaryDirectory() as root, \
             patch.object(shares.paths, "cache_root", return_value=root), \
             patch.object(shares, "teardown_virtiofs_for_vm", side_effect=OSError("boom")):
            shares.release_shares("vm-1", setup, "[t]")   # must not raise

