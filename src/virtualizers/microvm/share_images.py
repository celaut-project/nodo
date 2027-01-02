"""The ext4 image of a shared directory, and its mount on the host (#970).

A share has a size, and the size is a physical limit: the directory that virtiofsd serves
is the root of an ext4 image that gives that many bytes, so a write to a full share fails
with "no space left" in the guest. The build makes one seed image per share
(``build._build_share_seeds``), with no privilege. The first use of a share copies the
seed, and the mount needs root (``share_mount_helper``).

A rundev sandbox's directory is the developer's own: it has no image and no limit.
"""
import os
import subprocess
import sys
from pathlib import Path

from src.utils.node_failure import NodeFailure
from src.utils.privileges import CAP_SYS_ADMIN, has_capability
from src.virtualizers.microvm import share_mount_helper as helper
from src.virtualizers.microvm.virtiofsd import VirtiofsdUnavailable


class ShareMountUnavailable(VirtiofsdUnavailable, NodeFailure):
    """This node cannot mount the image of a share. It is a fault of the node, and it
    stops the same launches as a missing virtiofsd."""


def image_path(base_dir: str, share_id_hex: str) -> Path:
    return Path(base_dir) / share_id_hex / helper.IMAGE_NAME


def create(seed: Path, dest: Path) -> None:
    """``dest`` as a copy of the seed image, whole or not at all. The holes stay holes."""
    partial = dest.with_suffix(".tmp")
    try:
        subprocess.run(["cp", "--sparse=always", "--reflink=auto", str(seed), str(partial)],
                       check=True, capture_output=True)
        os.chmod(partial, 0o600)
        partial.replace(dest)
    finally:
        partial.unlink(missing_ok=True)


def _command(base_dir: str, *arguments: str) -> list:
    if has_capability(CAP_SYS_ADMIN):
        return [sys.executable, "-I", helper.__file__, "--base", os.path.realpath(base_dir),
                *arguments]
    return ["sudo", "-n", helper.INSTALLED_PATH, *arguments]


def _run(base_dir: str, *arguments: str) -> None:
    try:
        result = subprocess.run(_command(base_dir, *arguments), capture_output=True, text=True,
                                timeout=60)
    except (OSError, subprocess.SubprocessError) as e:
        raise ShareMountUnavailable(f"the node cannot {arguments[0]} a share: {e}") from e
    if result.returncode != 0:
        raise ShareMountUnavailable(
            f"the node cannot {arguments[0]} a share: "
            f"{(result.stderr or result.stdout).strip() or result.returncode}")


def mount(base_dir: str, share_id_hex: str) -> None:
    """Mount the image of the share. Nothing to do if it is mounted."""
    _run(base_dir, "mount", share_id_hex)


def umount(base_dir: str, share_id_hex: str) -> None:
    """Unmount the image of the share. Nothing to do if it is not mounted."""
    _run(base_dir, "umount", share_id_hex)


def require_mountable(base_dir: str) -> None:
    """Raise :class:`ShareMountUnavailable` if this node cannot mount a share. Asked before
    a launch charges anything."""
    Path(base_dir).mkdir(parents=True, exist_ok=True)
    try:
        _run(base_dir, "check")
    except ShareMountUnavailable as e:
        raise ShareMountUnavailable(
            f"this service declares shared directories, which this node mounts as images. "
            f"{e}. A node that does not run as root needs the helper that the installer "
            f"puts at {helper.INSTALLED_PATH}: run the installer again. "
            f"See docs/SHARED_FILESYSTEMS.md.") from e
