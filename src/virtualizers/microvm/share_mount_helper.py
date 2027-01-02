#!/usr/bin/python3 -I
"""Mount and unmount the ext4 image of a shared directory (#970). This runs as root.

Each share is ``<base>/<share id>/image.ext4``, mounted on a loop device at
``<base>/<share id>/shared``. A mount needs root. A daemon that runs as root runs this
file from its own checkout. A daemon that runs as a service user runs the root-owned copy
at ``INSTALLED_PATH`` with sudo (``bash/setup_service_user.sh``).

The service user owns ``<base>``, so nothing that is below it is trusted:

* the copy takes ``<base>`` from a file of root (``BASE_RECORD``), never from its caller;
* each directory of the path is opened with ``O_NOFOLLOW``, and the loop device and the
  mount take those open files, not their names;
* the image is a regular file with one name, and it is mounted ``nosuid,nodev``.

Standard library only: the installed copy runs with no part of nodo.
"""
import ctypes
import errno
import fcntl
import os
import re
import stat
import struct
import sys

INSTALLED_PATH = "/usr/local/libexec/nodo/share-mount"
BASE_RECORD = "/etc/nodo/shares-dir"
IMAGE_NAME = "image.ext4"
MOUNT_NAME = "shared"

_SHARE_ID = re.compile(r"[0-9a-f]{64}")
_LOOP_SET_FD = 0x4C00
_LOOP_SET_STATUS64 = 0x4C04
_LOOP_CTL_GET_FREE = 0x4C82
_LO_FLAGS_AUTOCLEAR = 4
_MS_NOSUID = 2
_MS_NODEV = 4
_MNT_DETACH = 2
_UMOUNT_NOFOLLOW = 8
_DIR = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW


def _open_path(path: str) -> int:
    """``path`` (absolute) as an open directory, with no link in any part of it."""
    if not os.path.isabs(path) or os.path.normpath(path) != path:
        raise SystemExit(f"share-mount: {path!r} is not a normal absolute path")
    fd = os.open("/", _DIR)
    for name in path.strip("/").split("/"):
        try:
            child = os.open(name, _DIR, dir_fd=fd)
        finally:
            os.close(fd)
        fd = child
    return fd


def _is_mount(share_fd: int) -> bool:
    mount = os.stat(MOUNT_NAME, dir_fd=share_fd, follow_symlinks=False)
    return mount.st_dev != os.fstat(share_fd).st_dev


def _attach_loop(image_fd: int) -> "tuple[str, int]":
    """A loop device over ``image_fd`` that goes away with its last user."""
    control = os.open("/dev/loop-control", os.O_RDWR)
    try:
        # Held until the close: two mounts of the node do not take the same free device.
        # Another program of the host takes no lock, so EBUSY is still possible.
        fcntl.flock(control, fcntl.LOCK_EX)
        for _ in range(32):
            path = f"/dev/loop{fcntl.ioctl(control, _LOOP_CTL_GET_FREE)}"
            loop = os.open(path, os.O_RDWR)
            try:
                fcntl.ioctl(loop, _LOOP_SET_FD, image_fd)
            except OSError as e:
                os.close(loop)
                if e.errno != errno.EBUSY:  # Another process took it first.
                    raise
                continue
            info = struct.pack("=5Q4I64s64s32s2Q", 0, 0, 0, 0, 0, 0, 0, 0,
                               _LO_FLAGS_AUTOCLEAR, b"nodo-share", b"", b"", 0, 0)
            fcntl.ioctl(loop, _LOOP_SET_STATUS64, info)
            return path, loop
        raise SystemExit("share-mount: no free loop device")
    finally:
        os.close(control)


def mount(share_fd: int) -> None:
    if _is_mount(share_fd):
        return
    target = os.open(MOUNT_NAME, _DIR, dir_fd=share_fd)
    image = os.open(IMAGE_NAME, os.O_RDWR | os.O_NOFOLLOW, dir_fd=share_fd)
    info = os.fstat(image)
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise SystemExit("share-mount: the image is not a regular file with one name")
    device, loop = _attach_loop(image)
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.mount(device.encode(), f"/proc/self/fd/{target}".encode(), b"ext4",
                  _MS_NOSUID | _MS_NODEV, b"errors=remount-ro"):
        number = ctypes.get_errno()
        raise SystemExit(f"share-mount: mount failed: {os.strerror(number)}")
    os.close(loop)  # The mount holds the device now.


def umount(share_fd: int) -> None:
    try:
        if not _is_mount(share_fd):
            return
    except FileNotFoundError:
        return
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.umount2(f"/proc/self/fd/{share_fd}/{MOUNT_NAME}".encode(),
                    _MNT_DETACH | _UMOUNT_NOFOLLOW):
        number = ctypes.get_errno()
        raise SystemExit(f"share-mount: umount failed: {os.strerror(number)}")


def _recorded_base() -> str:
    info = os.lstat(BASE_RECORD)
    if not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022:
        raise SystemExit(f"share-mount: {BASE_RECORD} is not a file of root")
    with open(BASE_RECORD, encoding="utf-8") as record:
        return record.read().strip()


def main(argv: "list[str]") -> None:
    base = None
    # The installed copy takes no base from its caller: its caller is not root.
    # Both paths are resolved: /usr/local can be a symbolic link.
    installed = os.path.realpath(__file__) == os.path.realpath(INSTALLED_PATH)
    if argv[:1] == ["--base"] and not installed:
        base, argv = argv[1], argv[2:]
    base = base or _recorded_base()
    if argv == ["check"]:
        os.close(_open_path(base))
        return
    if len(argv) != 2 or argv[0] not in ("mount", "umount"):
        raise SystemExit("usage: share-mount check | mount <share id> | umount <share id>")
    verb, share_id = argv
    if not _SHARE_ID.fullmatch(share_id):
        raise SystemExit("share-mount: not a share id")
    base_fd = _open_path(base)
    try:
        share_fd = os.open(share_id, _DIR, dir_fd=base_fd)
    except FileNotFoundError:
        if verb == "umount":
            return
        raise
    (mount if verb == "mount" else umount)(share_fd)


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except OSError as error:
        raise SystemExit(f"share-mount: {error}")
