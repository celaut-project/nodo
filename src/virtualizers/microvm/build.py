from __future__ import annotations
import contextlib
import fcntl
import json
import math
import os
import stat
import shutil
import subprocess
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, Optional, List, Sequence, Set, Tuple
import tempfile

import warnings
from google.protobuf.message import DecodeError
from bee_rpc import buffer_pb2
from bee_rpc.client import copy_block_if_exists, get_hash_from_block
from bee_rpc.utils import block_id_from_pointer

from protos import celaut_pb2
from protos import registry_pb2
from src.utils.config import ConfigManager
from src.utils.container_filesystem import load_container_filesystem, filesystem_hash_types
from src.utils import keyvalue, service_lists
from src.utils.filesystem_xattrs import (
    FilesystemNodeMetadata,
    READ_MODE_RO,
    assert_complete_filesystem_metadata,
    assert_no_undeclared_metadata,
    entry_metadata_declared,
    parse_filesystem_metadata_xattrs,
    read_mode,
)
from src.utils.logger import LOGGER as logger
from src.utils.shared_filesystems import (
    SharedDir, check_disk_descriptor, counts_in_disk, declarations_for_service,
    declared_share_bytes,
)
from src.utils.verify import get_service_hex_main_hash
from src.virtualizers.architecture import get_arch_tag, UnsupportedArchitectureException
# Image floors and the sizing they feed. Shared with the pricing side, so a quote is
# computed from the same numbers the image is formatted at (see `limits`).
from src.virtualizers.microvm import limits, paths
from src.virtualizers.microvm.errors import HostFailure
# What a built bundle can hold, declared where it is read back rather than where
# it is written: both launch paths need it and neither should import this module.
from src.virtualizers.microvm.bundle_formats import (
    ROOTFS_FORMAT_EROFS,
    ROOTFS_FORMAT_EXT4,
    ROOTFS_FORMAT_SQUASHFS,
    ROOTFS_IMAGE_NAMES,
    rootfs_format_of,
)

env_manager = ConfigManager()

CACHE = env_manager.get("CACHE")
KERNEL_PATHS = env_manager.get("virtualizers.ch.KERNEL_PATHS") or {}
INITRAMFS_PATHS = env_manager.get("virtualizers.ch.INITRAMFS_PATHS") or {}
SECURITY_CONFIG = env_manager.get("virtualizers.ch.SECURITY", {}) or {}

BLOCK_SIZE = 4096
MKFS_MAX_ATTEMPTS = 3
MKFS_FIT_ATTEMPTS = 10
# Inodes of an image made for at_init.disk_space: the ratios of ext4 (mke2fs.conf), a
# floor for a small disk, and room for the files of the node and the inodes that ext4 reserves.
INODE_BYTES = 256
INODE_RATIO = 16384
SMALL_INODE_RATIO = 4096
SMALL_DISK_BYTES = 512 * 1024 * 1024
MIN_SPARE_INODES = 1024
NODE_INODES = 64

# Preference order when the service asked for a read-only image and said nothing
# about how to build one -- which is deliberate: the format is a node-local build
# detail (see #369), not something the manifest pins. erofs first because it is
# the kernel's own current read-only format, mounts without a decompression
# thread per read, and produces a smaller image than squashfs on a Debian-derived
# tree; squashfs second because erofs-utils is the newer package and a host may
# only have squashfs-tools.
READ_ONLY_FORMAT_PREFERENCE = (ROOTFS_FORMAT_EROFS, ROOTFS_FORMAT_SQUASHFS)
_EXEC_BITS = stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH
_DANGEROUS_MODE_BITS = stat.S_ISUID | stat.S_ISGID | stat.S_ISVTX


def _as_bool(value: Any, default: bool) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in {"1", "true", "yes", "on"}:
            return True
        if normalized in {"0", "false", "no", "off"}:
            return False
    return bool(value)


PATH_CONFINEMENT = _as_bool(SECURITY_CONFIG.get("PATH_CONFINEMENT"), True)
DEVICE_NODES_POLICY = str(SECURITY_CONFIG.get("DEVICE_NODES_POLICY", "deny")).strip().lower()
DEVICE_NODE_ALLOWLIST_RAW = SECURITY_CONFIG.get("DEVICE_NODE_ALLOWLIST", []) or []
REQUIRE_TRUSTED_SERVICE_FOR_DEVICES = _as_bool(
    SECURITY_CONFIG.get("REQUIRE_TRUSTED_SERVICE_FOR_DEVICES"), True
)
TRUSTED_SERVICE_IDS = {
    str(service_id).strip()
    for service_id in (SECURITY_CONFIG.get("TRUSTED_SERVICE_IDS", []) or [])
    if str(service_id).strip()
}
ROOTFS_BUILD_SANDBOX = str(
    SECURITY_CONFIG.get("ROOTFS_BUILD_SANDBOX", "none")
).strip().lower()
# Which tool builds the image of a `read_mode=ro` service. "auto" takes the first
# of READ_ONLY_FORMAT_PREFERENCE the host actually has, which is what an operator
# who has not thought about it wants; naming one pins it, and a node whose pinned
# tool is missing says so instead of quietly building the other.
ROOTFS_READ_ONLY_FORMAT = str(
    env_manager.get("virtualizers.ch.ROOTFS_READ_ONLY_FORMAT", "auto") or "auto"
).strip().lower()


@dataclass(frozen=True)
class _PendingSymlink:
    src: str
    dst: str
    rel_path: str
    metadata: Optional[FilesystemNodeMetadata]


@dataclass(frozen=True)
class _DeviceAllowlistEntry:
    path: str
    is_block: bool
    major: int
    minor: int
    mode: Optional[int]


@dataclass(frozen=True)
class _BuildSecurityContext:
    service_id: str
    path_confinement: bool
    device_nodes_policy: str
    require_trusted_service_for_devices: bool
    service_is_trusted_for_devices: bool
    device_allowlist: Tuple[_DeviceAllowlistEntry, ...]


def _bundle_dir(service_id: str, arch: str) -> Path:
    return paths.bundle_dir(service_id, arch)


def remove_built_service(service_id: str) -> int:
    """Delete every architecture bundle built for ``service_id``; return bytes freed.

    A bundle is the rootfs image a guest boots from -- gigabytes for a real service
    -- and nothing ever removed one: `nodo remove` cleared the registry and the
    metadata entry, and the build stayed in the cache until somebody deleted
    __cache__ by hand.

    Removing it while instances of the service are running is safe: ``execute``
    copies the image into each instance's own runtime directory at launch, so a
    running guest does not read the bundle again. The next launch rebuilds it.

    Returns 0 when the service has no bundle here. Raises ValueError for anything
    that is not a single bundle directory -- an empty id (which resolves to the
    whole cache), a traversal, or one of ``paths.NON_BUNDLE_ENTRIES``.
    """
    if not CACHE:
        raise RuntimeError("CACHE path is not configured.")

    bundles_root = paths.family_root().resolve()
    target = (bundles_root / service_id).resolve()
    if target.parent != bundles_root or target.name in paths.NON_BUNDLE_ENTRIES:
        raise ValueError(
            f"{service_id!r} does not name a service bundle under {bundles_root}; "
            "refusing to delete it."
        )

    if not target.is_dir():
        logger(f"[build][{service_id}] no built bundle to remove ({target}).")
        return 0

    freed = _dir_size_bytes(target)
    shutil.rmtree(target, ignore_errors=True)
    if target.exists():
        logger(f"[build][{service_id}] bundle removal left files behind: {target}")
        return max(0, freed - _dir_size_bytes(target))

    logger(f"[build][{service_id}] event=remove mode=bundle bundle_removed={target} freed_bytes={freed}")
    return freed


def _validate_guest_assets(arch: str) -> tuple[str, str]:
    kernel_path = KERNEL_PATHS.get(arch)
    initramfs_path = INITRAMFS_PATHS.get(arch)

    if not kernel_path:
        available = ", ".join(sorted(KERNEL_PATHS.keys())) or "none"
        raise HostFailure(
            f"No kernel path configured for arch '{arch}'. "
            f"Available KERNEL_PATHS: {available}."
        )
    if not os.path.isfile(kernel_path):
        raise HostFailure(
            f"Cloud Hypervisor kernel not found at '{kernel_path}'."
        )

    if not initramfs_path:
        available = ", ".join(sorted(INITRAMFS_PATHS.keys())) or "none"
        raise HostFailure(
            f"No initramfs path configured for arch '{arch}'. "
            f"Available INITRAMFS_PATHS: {available}."
        )
    if not os.path.isfile(initramfs_path):
        raise HostFailure(
            f"Cloud Hypervisor initramfs not found at '{initramfs_path}'."
        )

    return kernel_path, initramfs_path


def _validate_branch_name(name: str, parent_rel_path: str) -> str:
    if not isinstance(name, str):
        raise RuntimeError(
            f"Invalid branch.name at '{parent_rel_path}': expected string, got {type(name).__name__}."
        )
    if "\x00" in name:
        raise RuntimeError(
            f"Invalid branch.name at '{parent_rel_path}': NUL byte is not allowed."
        )
    if name == "":
        raise RuntimeError(
            f"Invalid branch.name at '{parent_rel_path}': empty names are not allowed."
        )
    if name in {".", ".."}:
        raise RuntimeError(
            f"Invalid branch.name at '{parent_rel_path}': '{name}' is not allowed."
        )
    if "/" in name:
        raise RuntimeError(
            f"Invalid branch.name at '{parent_rel_path}': '/' is not allowed."
        )
    return name


def _normalize_guest_path(path: str, field_name: str, *, allow_root: bool) -> str:
    if not isinstance(path, str):
        raise RuntimeError(f"Invalid {field_name}: expected string, got {type(path).__name__}.")
    if "\x00" in path:
        raise RuntimeError(f"Invalid {field_name}: NUL byte is not allowed.")

    candidate = path
    if candidate == "":
        raise RuntimeError(f"Invalid {field_name}: path cannot be empty.")

    parts: List[str] = []
    for part in candidate.split("/"):
        if part == "":
            continue
        if part in {".", ".."}:
            raise RuntimeError(
                f"Invalid {field_name}: path traversal segment '{part}' is not allowed."
            )
        parts.append(part)

    normalized = "/" + "/".join(parts)
    if normalized == "/" and not allow_root:
        raise RuntimeError(f"Invalid {field_name}: root path '/' is not allowed here.")
    return normalized


def _join_relative_path(parent: str, name: str) -> str:
    clean_parent = _normalize_guest_path(parent, "parent path", allow_root=True)
    clean_name = _validate_branch_name(name, clean_parent)
    if clean_parent == "/":
        return f"/{clean_name}"
    return f"{clean_parent}/{clean_name}"


def _safe_rootfs_path(
    rootfs_dir: Path,
    guest_path: str,
    security_context: _BuildSecurityContext,
    *,
    allow_root: bool = False,
) -> Path:
    normalized_guest_path = _normalize_guest_path(
        guest_path, "guest path", allow_root=allow_root
    )
    rootfs_real = rootfs_dir.resolve(strict=False)
    target = (rootfs_real / normalized_guest_path.lstrip("/")).resolve(strict=False)

    if security_context.path_confinement:
        if target != rootfs_real and rootfs_real not in target.parents:
            raise RuntimeError(
                f"Path escapes rootfs confinement: guest_path='{normalized_guest_path}', "
                f"target='{target}', rootfs='{rootfs_real}'."
            )

    return target


def _parse_int_literal(value: Any, field_name: str) -> int:
    if isinstance(value, bool):
        raise RuntimeError(f"Invalid {field_name}: booleans are not allowed.")
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        text = value.strip().lower()
        if not text:
            raise RuntimeError(f"Invalid {field_name}: empty value.")
        if text.startswith("0o"):
            return int(text, 8)
        if text.startswith("0x"):
            return int(text, 16)
        if text.startswith("0") and text.isdigit() and len(text) > 1:
            return int(text, 8)
        return int(text, 10)
    raise RuntimeError(
        f"Invalid {field_name}: expected int or string, got {type(value).__name__}."
    )


def _parse_non_negative_int(value: Any, field_name: str) -> int:
    parsed = _parse_int_literal(value, field_name)
    if parsed < 0:
        raise RuntimeError(f"Invalid {field_name}: must be >= 0.")
    return parsed


def _parse_allowlist_mode(value: Any, field_name: str) -> Optional[int]:
    if value is None:
        return None
    parsed_mode = _parse_int_literal(value, field_name)
    if parsed_mode < 0:
        raise RuntimeError(f"Invalid {field_name}: mode must be >= 0.")
    if parsed_mode & _DANGEROUS_MODE_BITS:
        raise RuntimeError(
            f"Invalid {field_name}: setuid/setgid/sticky bits are forbidden in device modes."
        )
    return stat.S_IMODE(parsed_mode)


def _parse_device_allowlist(raw_allowlist: Any) -> Tuple[_DeviceAllowlistEntry, ...]:
    if raw_allowlist is None:
        return tuple()
    if not isinstance(raw_allowlist, list):
        raise RuntimeError(
            "Invalid DEVICE_NODE_ALLOWLIST: expected list of entries."
        )

    entries: List[_DeviceAllowlistEntry] = []
    for index, raw_entry in enumerate(raw_allowlist):
        if not isinstance(raw_entry, dict):
            raise RuntimeError(
                f"Invalid DEVICE_NODE_ALLOWLIST[{index}]: expected object/dict."
            )
        field_prefix = f"DEVICE_NODE_ALLOWLIST[{index}]"
        path = _normalize_guest_path(
            str(raw_entry.get("path", "")), f"{field_prefix}.path", allow_root=False
        )
        if not path.startswith("/dev/"):
            raise RuntimeError(
                f"Invalid {field_prefix}.path: device nodes are only allowed under '/dev/'."
            )

        node_type = str(raw_entry.get("type", "")).strip().lower()
        if node_type not in {"char", "block"}:
            raise RuntimeError(
                f"Invalid {field_prefix}.type: expected 'char' or 'block'."
            )
        major = _parse_non_negative_int(raw_entry.get("major"), f"{field_prefix}.major")
        minor = _parse_non_negative_int(raw_entry.get("minor"), f"{field_prefix}.minor")
        mode = _parse_allowlist_mode(raw_entry.get("mode"), f"{field_prefix}.mode")
        entries.append(
            _DeviceAllowlistEntry(
                path=path,
                is_block=node_type == "block",
                major=major,
                minor=minor,
                mode=mode,
            )
        )

    return tuple(entries)


def _is_service_trusted_for_device_nodes(service_id: str) -> bool:
    return service_id in TRUSTED_SERVICE_IDS


def _build_security_context(service_id: str) -> _BuildSecurityContext:
    """The security configuration of this node. The service decides nothing here, so a
    failure is the node's own (#923)."""
    try:
        return _security_context(service_id)
    except Exception as e:
        raise HostFailure(str(e)) from e


def _security_context(service_id: str) -> _BuildSecurityContext:
    policy = DEVICE_NODES_POLICY or "deny"
    if policy not in {"deny", "allowlist"}:
        raise RuntimeError(
            f"Invalid DEVICE_NODES_POLICY '{DEVICE_NODES_POLICY}'. Supported values: deny, allowlist."
        )
    allowlist = _parse_device_allowlist(DEVICE_NODE_ALLOWLIST_RAW)
    return _BuildSecurityContext(
        service_id=service_id,
        path_confinement=PATH_CONFINEMENT,
        device_nodes_policy=policy,
        require_trusted_service_for_devices=REQUIRE_TRUSTED_SERVICE_FOR_DEVICES,
        service_is_trusted_for_devices=_is_service_trusted_for_device_nodes(service_id),
        device_allowlist=allowlist,
    )


def _audit_device_node(
    security_context: _BuildSecurityContext,
    rel_path: str,
    metadata: FilesystemNodeMetadata,
    decision: str,
    reason: str,
) -> None:
    node_type = "block" if metadata.device_is_block else "char"
    logger(
        f"[SECURITY][DEVNODE][{security_context.service_id}] {decision} "
        f"path={rel_path} type={node_type} major={metadata.device_major} "
        f"minor={metadata.device_minor} mode={oct(metadata.mode)} reason={reason}"
    )


def _decode_branch_metadata(
    branch: celaut_pb2.Service.Container.Filesystem.ItemBranch,
    rel_path: str,
    entry_metadata: bool,
) -> Optional[FilesystemNodeMetadata]:
    """The metadata of an entry, or ``None``.

    Only a root that declares ``entry_metadata`` has xattrs that the node reads:
    without the setting no xattr is read, and the entry takes the legacy path.
    """
    if not entry_metadata:
        return None
    try:
        return parse_filesystem_metadata_xattrs(keyvalue.to_dict(branch.xattrs))
    except ValueError as e:
        raise RuntimeError(
            f"Invalid filesystem metadata xattrs at '{rel_path}': {e}"
        ) from e


def _ensure_metadata_matches_branch(
    metadata: Optional[FilesystemNodeMetadata],
    branch: celaut_pb2.Service.Container.Filesystem.ItemBranch,
    rel_path: str,
) -> None:
    if metadata is None:
        return

    if metadata.is_device:
        if not branch.HasField("file"):
            raise RuntimeError(
                f"Device metadata at '{rel_path}' requires file branch placeholder."
            )
        return

    if branch.HasField("filesystem") and not stat.S_ISDIR(metadata.mode):
        raise RuntimeError(
            f"Mode/type mismatch at '{rel_path}': branch is directory but mode is {oct(metadata.mode)}."
        )
    if branch.HasField("file") and not stat.S_ISREG(metadata.mode):
        raise RuntimeError(
            f"Mode/type mismatch at '{rel_path}': branch is file but mode is {oct(metadata.mode)}."
        )
    if branch.HasField("link") and not stat.S_ISLNK(metadata.mode):
        raise RuntimeError(
            f"Mode/type mismatch at '{rel_path}': branch is symlink but mode is {oct(metadata.mode)}."
        )


def _authorize_device_node(
    metadata: FilesystemNodeMetadata,
    rel_path: str,
    security_context: _BuildSecurityContext,
) -> None:
    if metadata.mode & _DANGEROUS_MODE_BITS:
        _audit_device_node(
            security_context=security_context,
            rel_path=rel_path,
            metadata=metadata,
            decision="DENY",
            reason="dangerous mode bits (setuid/setgid/sticky) are forbidden",
        )
        raise RuntimeError(
            f"Device node '{rel_path}' uses forbidden mode bits in mode={oct(metadata.mode)}."
        )

    if security_context.device_nodes_policy == "deny":
        _audit_device_node(
            security_context=security_context,
            rel_path=rel_path,
            metadata=metadata,
            decision="DENY",
            reason="device nodes policy is deny",
        )
        raise RuntimeError(
            f"Device node creation denied by policy for '{rel_path}'."
        )

    if security_context.require_trusted_service_for_devices and not security_context.service_is_trusted_for_devices:
        _audit_device_node(
            security_context=security_context,
            rel_path=rel_path,
            metadata=metadata,
            decision="DENY",
            reason="service is not trusted for device node creation",
        )
        raise RuntimeError(
            f"Device node creation denied for untrusted service at '{rel_path}'."
        )

    expected_perm_mode = stat.S_IMODE(metadata.mode)
    for entry in security_context.device_allowlist:
        if entry.path != rel_path:
            continue
        if entry.is_block != metadata.device_is_block:
            continue
        if entry.major != metadata.device_major or entry.minor != metadata.device_minor:
            continue
        if entry.mode is not None and entry.mode != expected_perm_mode:
            continue
        _audit_device_node(
            security_context=security_context,
            rel_path=rel_path,
            metadata=metadata,
            decision="ALLOW",
            reason="matches configured device node allowlist",
        )
        return

    _audit_device_node(
        security_context=security_context,
        rel_path=rel_path,
        metadata=metadata,
        decision="DENY",
        reason="device node is not in allowlist",
    )
    raise RuntimeError(
        f"Device node '{rel_path}' is not allowed by DEVICE_NODE_ALLOWLIST."
    )


def _assert_inode_matches_metadata_type(
    path: Path,
    metadata: FilesystemNodeMetadata,
    rel_path: str,
) -> None:
    try:
        inode_mode = os.lstat(path).st_mode
    except OSError as e:
        raise RuntimeError(f"Failed to lstat '{rel_path}' before metadata apply: {e}") from e

    if stat.S_IFMT(inode_mode) != stat.S_IFMT(metadata.mode):
        raise RuntimeError(
            f"Inode type changed unexpectedly at '{rel_path}': "
            f"inode={oct(inode_mode)} metadata={oct(metadata.mode)}."
        )


def _apply_chown(path: Path, uid: int, gid: int, follow_symlinks: bool, rel_path: str) -> None:
    deferred = _DEFERRED_OWNERS.get()
    if deferred is not None:
        deferred[os.fspath(path)] = (uid, gid)
        return

    try:
        current = os.stat(path) if follow_symlinks else os.lstat(path)
    except OSError as e:
        raise RuntimeError(f"Failed to stat '{rel_path}' before chown: {e}") from e

    if current.st_uid == uid and current.st_gid == gid:
        return

    try:
        if follow_symlinks:
            os.chown(path, uid, gid)
            return

        if hasattr(os, "lchown"):
            os.lchown(path, uid, gid)
            return

        supports_follow = getattr(os, "supports_follow_symlinks", set())
        if os.chown in supports_follow:
            os.chown(path, uid, gid, follow_symlinks=False)
            return

        raise RuntimeError(
            "secure no-follow chown is not supported on this platform"
        )
    except OSError as e:
        raise RuntimeError(
            f"Failed to apply ownership to '{rel_path}': uid={uid}, gid={gid}, error={e}"
        ) from e


def _apply_chmod(path: Path, mode: int, rel_path: str) -> None:
    chmod_mode = stat.S_IMODE(mode)
    try:
        current_mode = stat.S_IMODE(os.lstat(path).st_mode)
    except OSError as e:
        raise RuntimeError(f"Failed to stat '{rel_path}' before chmod: {e}") from e

    if current_mode == chmod_mode:
        return

    try:
        os.chmod(path, chmod_mode, follow_symlinks=False)
    except TypeError as e:
        raise RuntimeError(
            f"Failed to apply mode to '{rel_path}': secure no-follow chmod is not supported ({e})."
        ) from e
    except OSError as e:
        raise RuntimeError(
            f"Failed to apply mode to '{rel_path}': mode={oct(mode)}, error={e}"
        ) from e


def _apply_mtime(path: Path, mtime_ns: int, follow_symlinks: bool, rel_path: str) -> None:
    try:
        current = os.stat(path) if follow_symlinks else os.lstat(path)
    except OSError as e:
        raise RuntimeError(f"Failed to stat '{rel_path}' before utime: {e}") from e

    if current.st_mtime_ns == mtime_ns:
        return

    try:
        os.utime(path, ns=(mtime_ns, mtime_ns), follow_symlinks=follow_symlinks)
    except TypeError as e:
        raise RuntimeError(
            "Failed to apply mtime to "
            f"'{rel_path}': follow_symlinks={follow_symlinks} is not supported, error={e}"
        ) from e
    except OSError as e:
        raise RuntimeError(
            f"Failed to apply mtime to '{rel_path}': mtime_ns={mtime_ns}, error={e}"
        ) from e


def _create_device_node(
    path: Path,
    metadata: FilesystemNodeMetadata,
    rel_path: str,
    security_context: _BuildSecurityContext,
) -> None:
    if metadata.device_is_block and not stat.S_ISBLK(metadata.mode):
        raise RuntimeError(
            f"Device metadata mismatch at '{rel_path}': mode={oct(metadata.mode)} is not block device."
        )
    if not metadata.device_is_block and not stat.S_ISCHR(metadata.mode):
        raise RuntimeError(
            f"Device metadata mismatch at '{rel_path}': mode={oct(metadata.mode)} is not char device."
        )

    _authorize_device_node(
        metadata=metadata,
        rel_path=rel_path,
        security_context=security_context,
    )

    dev = os.makedev(metadata.device_major, metadata.device_minor)
    try:
        os.mknod(path, metadata.mode, dev)
    except OSError as e:
        raise RuntimeError(
            "Failed to create device node at "
            f"'{rel_path}': major={metadata.device_major}, minor={metadata.device_minor}, "
            f"is_block={int(metadata.device_is_block)}, error={e}"
        ) from e


def _apply_regular_metadata(path: Path, metadata: FilesystemNodeMetadata, rel_path: str) -> None:
    _assert_inode_matches_metadata_type(path=path, metadata=metadata, rel_path=rel_path)
    _apply_chown(path, metadata.uid, metadata.gid, follow_symlinks=False, rel_path=rel_path)
    _apply_chmod(path, metadata.mode, rel_path=rel_path)
    _apply_mtime(path, metadata.mtime_ns, follow_symlinks=False, rel_path=rel_path)


def _apply_symlink_metadata(path: Path, metadata: FilesystemNodeMetadata, rel_path: str) -> None:
    _assert_inode_matches_metadata_type(path=path, metadata=metadata, rel_path=rel_path)
    _apply_chown(path, metadata.uid, metadata.gid, follow_symlinks=False, rel_path=rel_path)
    _apply_mtime(path, metadata.mtime_ns, follow_symlinks=False, rel_path=rel_path)


def _write_item(
    branch: celaut_pb2.Service.Container.Filesystem.ItemBranch,
    root_dir: Path,
    parent_rel_path: str,
    symlinks: List[_PendingSymlink],
    legacy_regular_files: Set[Path],
    security_context: _BuildSecurityContext,
    hash_types: Optional[Sequence[bytes]] = None,
    *,
    entry_metadata: bool,
) -> None:
    """`entry_metadata` is whether the root declares the setting of that name: it is
    computed once per build and decides if the xattrs are read.
    `hash_types` is the context this tree's block pointers sit in -- what a
    pointer that leaves its hash types out inherits. See container_filesystem."""
    rel_path = _join_relative_path(parent_rel_path, branch.name)
    metadata = _decode_branch_metadata(
        branch=branch, rel_path=rel_path, entry_metadata=entry_metadata
    )
    _ensure_metadata_matches_branch(metadata=metadata, branch=branch, rel_path=rel_path)
    target_path = _safe_rootfs_path(
        rootfs_dir=root_dir,
        guest_path=rel_path,
        security_context=security_context,
    )

    if branch.HasField("filesystem"):
        target_path.mkdir(parents=True, exist_ok=True)
        _write_fs(
            fs_element=branch.filesystem,
            root_dir=root_dir,
            parent_rel_path=rel_path,
            symlinks=symlinks,
            legacy_regular_files=legacy_regular_files,
            security_context=security_context,
            hash_types=hash_types,
            entry_metadata=entry_metadata,
        )
        if metadata is not None:
            _apply_regular_metadata(path=target_path, metadata=metadata, rel_path=rel_path)
        return

    if branch.HasField("file"):
        target_path.parent.mkdir(parents=True, exist_ok=True)
        if metadata is not None and metadata.is_device:
            _create_device_node(
                path=target_path,
                metadata=metadata,
                rel_path=rel_path,
                security_context=security_context,
            )
            _apply_regular_metadata(path=target_path, metadata=metadata, rel_path=rel_path)
            return

        if not copy_block_if_exists(buffer=branch.file, directory=str(target_path),
                                    inherited=hash_types):
            # copy_block_if_exists returns False in two very different cases:
            #   (1) branch.file is genuine inline content (small files)   -> writing it is correct
            #   (2) branch.file is a block *pointer* (large files) whose block copy failed
            #       (missing / partial / unsupported multiblock block in the local registry)
            # Case (2) MUST NOT fall through to the inline write: branch.file is then only the
            # 36-byte Buffer.Block pointer, and writing it as the file silently corrupts large
            # binaries (dockerd -> "line 2: D: command not found"; libpython -> "invalid ELF
            # header"). Distinguish them with the same detection copy_block_if_exists uses, and
            # fail closed on a real block instead of writing garbage.
            _is_block_pointer = False
            block_id = None
            _blk = None
            try:
                _blk = buffer_pb2.Buffer.Block()
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore", category=RuntimeWarning)
                    _blk.ParseFromString(branch.file)
                # Match copy_block_if_exists' own resolution, context and all: a
                # pointer in a filesystem stored as its own block may leave its hash
                # types out and inherit them, and this guard has to fire for those
                # too. The legacy empty-type form is the second try there as well.
                block_id = (
                    block_id_from_pointer(block=_blk, inherited=hash_types)
                    or get_hash_from_block(block=_blk, internal_block=True)
                )
                # Both resolutions return '' for a message with no usable hash.
                # That is inline content whose bytes happen to parse as a
                # Buffer.Block (a small protobuf data file does), not a pointer,
                # and copy_block_if_exists already treated it as inline (#488).
                _is_block_pointer = bool(block_id)
            except DecodeError:
                _is_block_pointer = False

            if _is_block_pointer:  #  Si llega aqui, copy_block_if_exists tuvo que retornar el último False.

                # Ambas resoluciones en el mensaje de error, para depurar: la del
                # esquema de tipos de hash (con el contexto que hereda este árbol) y
                # la legacy del tipo vacío.
                resolved = block_id_from_pointer(block=_blk, inherited=hash_types)
                legacy = get_hash_from_block(_blk, internal_block=True)

                raise RuntimeError(
                    f"""
                Block reconstruction failed.

                block_id={block_id!r}
                type(block_id)={type(block_id)}
                _is_block_pointer={_is_block_pointer}

                inherited hash types={hash_types!r}
                resolved={resolved!r} ({type(resolved)})
                legacy (empty type)={legacy!r} ({type(legacy)})
                block_id={block_id!r}
                
                Parsed block:
                {_blk}

                Raw bytes:
                {branch.file!r}
                """
                )
            
            # At this point, is not a block pointer, so we can write the inline content to the file.
            with open(target_path, "wb") as f:
                f.write(branch.file)
        
        if metadata is not None:
            _apply_regular_metadata(path=target_path, metadata=metadata, rel_path=rel_path)
        else:
            legacy_regular_files.add(target_path)
        return

    if branch.HasField("link"):
        normalized_link_dst = _normalize_guest_path(
            branch.link.dst,
            field_name=f"link.dst at '{rel_path}'",
            allow_root=False,
        )
        if normalized_link_dst != rel_path:
            raise RuntimeError(
                f"Invalid link.dst at '{rel_path}': expected '{rel_path}', got '{normalized_link_dst}'."
            )
        if not isinstance(branch.link.src, str) or not branch.link.src:
            raise RuntimeError(f"Invalid link.src at '{rel_path}': empty source is not allowed.")
        if "\x00" in branch.link.src:
            raise RuntimeError(f"Invalid link.src at '{rel_path}': NUL byte is not allowed.")
        symlinks.append(
            _PendingSymlink(
                src=branch.link.src,
                dst=normalized_link_dst,
                rel_path=rel_path,
                metadata=metadata,
            )
        )
        return

    raise RuntimeError(f"Filesystem branch '{rel_path}' does not define an item.")


def _write_fs(
    fs_element: celaut_pb2.Service.Container.Filesystem,
    root_dir: Path,
    parent_rel_path: str,
    symlinks: List[_PendingSymlink],
    legacy_regular_files: Set[Path],
    security_context: _BuildSecurityContext,
    hash_types: Optional[Sequence[bytes]] = None,
    *,
    entry_metadata: bool,
) -> None:
    for branch in fs_element.branch:
        _write_item(
            branch=branch,
            root_dir=root_dir,
            parent_rel_path=parent_rel_path,
            symlinks=symlinks,
            legacy_regular_files=legacy_regular_files,
            security_context=security_context,
            hash_types=hash_types,
            entry_metadata=entry_metadata,
        )


def _apply_symlinks(
    symlinks: List[_PendingSymlink],
    root_dir: Path,
    security_context: _BuildSecurityContext,
) -> None:
    for symlink in symlinks:
        if not symlink.dst:
            continue
        dst_path = _safe_rootfs_path(
            rootfs_dir=root_dir,
            guest_path=symlink.dst,
            security_context=security_context,
        )
        dst_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            if dst_path.exists() or dst_path.is_symlink():
                dst_path.unlink()
        except FileNotFoundError:
            pass
        try:
            os.symlink(symlink.src, dst_path)
        except OSError as e:
            raise RuntimeError(
                f"Failed to create symlink '{symlink.rel_path}' -> '{symlink.src}': {e}"
            ) from e
        if symlink.metadata is not None:
            _apply_symlink_metadata(
                path=dst_path, metadata=symlink.metadata, rel_path=symlink.rel_path
            )


def _dir_size_bytes(path: Path) -> int:
    total = 0
    for root, _, files in os.walk(path):
        for name in files:
            file_path = Path(root) / name
            try:
                # lstat: a link of the tree points into the guest, not into this host.
                total += file_path.lstat().st_size
            except FileNotFoundError:
                continue
    return total


def _occupied_bytes(path: Path) -> int:
    """What the tree occupies in a writable ext4: whole blocks, directories included."""
    total = 0
    for root, dirs, files in os.walk(path):
        entries = 0
        for name in dirs + files:
            # An ext4 directory entry: 8 bytes and the name, in steps of 4.
            entries += 8 + (len(os.fsencode(name)) + 3) // 4 * 4
        # The root directory is in every file system, also in an empty one.
        if Path(root) != path:
            total += max(1, math.ceil(entries / BLOCK_SIZE)) * BLOCK_SIZE
        for name in files + [d for d in dirs if (Path(root) / d).is_symlink()]:
            try:
                info = (Path(root) / name).lstat()
            except FileNotFoundError:
                continue
            # A short link is kept in its inode, with no block.
            if stat.S_ISLNK(info.st_mode) and info.st_size < 60:
                continue
            if stat.S_ISREG(info.st_mode) or stat.S_ISLNK(info.st_mode):
                total += math.ceil(info.st_size / BLOCK_SIZE) * BLOCK_SIZE
    return total


def _looks_executable_file(path: Path) -> bool:
    try:
        with open(path, "rb") as f:
            header = f.read(4)
    except OSError:
        return False
    return header.startswith(b"#!") or header == b"\x7fELF"


def _chmod_add_exec(path: Path) -> None:
    try:
        mode = os.lstat(path).st_mode
    except OSError:
        return
    if not stat.S_ISREG(mode):
        return
    if mode & _EXEC_BITS:
        return
    try:
        os.chmod(path, mode | _EXEC_BITS, follow_symlinks=False)
    except TypeError as e:
        raise RuntimeError(
            f"Failed to set executable bit on '{path}': secure no-follow chmod is not supported ({e})."
        ) from e


def _apply_executable_permissions(
    rootfs_dir: Path,
    entrypoint: Optional[str],
    candidate_files: Optional[Set[Path]] = None,
    force_entrypoint: bool = False,
) -> None:
    entrypoint_host_path: Optional[Path] = None
    if entrypoint and entrypoint.startswith("/"):
        entrypoint_host_path = rootfs_dir / entrypoint.lstrip("/")

    if candidate_files is None:
        files_to_inspect: List[Path] = []
        for root, _, files in os.walk(rootfs_dir):
            root_path = Path(root)
            for filename in files:
                files_to_inspect.append(root_path / filename)
    else:
        files_to_inspect = sorted(candidate_files, key=lambda p: str(p))

    for file_path in files_to_inspect:
        if not file_path.exists() or file_path.is_symlink():
            continue
        if force_entrypoint and entrypoint_host_path and file_path == entrypoint_host_path:
            _chmod_add_exec(file_path)
            continue
        if _looks_executable_file(file_path):
            _chmod_add_exec(file_path)


def _is_mkfs_out_of_space_error(stderr: str, stdout: str) -> bool:
    output = f"{stderr}\n{stdout}".lower()
    return (
        "could not allocate block in ext2 filesystem" in output
        or "could not allocate inode in ext2 filesystem" in output
        or "not enough space to build proposed filesystem" in output
        or "no space left on device" in output
    )


def _run_mkfs_ext4(
    rootfs_dir: Path, image_path: Path, size_bytes: int, inodes: int = 0
) -> Optional[str]:
    """One mkfs.ext4 of ``rootfs_dir``. None on success, else the output of an
    out-of-space error. The image of a failed run is removed."""
    try:
        subprocess.run(
            [
                "mkfs.ext4",
                "-b",
                str(BLOCK_SIZE),
                "-m",
                "0",
                *(["-I", str(INODE_BYTES), "-N", str(inodes)] if inodes else []),
                "-d",
                str(rootfs_dir),
                str(image_path),
                str(math.ceil(size_bytes / BLOCK_SIZE)),
            ],
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        return None
    except FileNotFoundError as e:
        raise HostFailure("mkfs.ext4 not found in PATH.") from e
    except subprocess.CalledProcessError as e:
        stderr = e.stderr.strip() if e.stderr else ""
        stdout = e.stdout.strip() if e.stdout else ""
        image_path.unlink(missing_ok=True)
        if _is_mkfs_out_of_space_error(stderr=stderr, stdout=stdout):
            return stderr or stdout
        raise RuntimeError(
            f"mkfs.ext4 failed: {stderr or stdout or 'unknown error'}"
        ) from e


def _mkfs_ext4(
    rootfs_dir: Path,
    image_path: Path,
    size_bytes: int,
    max_bytes: int = 0,
) -> int:
    """Image of a service with no ``at_init.disk_space``: grow on out of space, up to
    ``max_bytes`` (its ``at_most.disk_space``; 0 for no limit)."""
    current_size = size_bytes
    error = ""

    for attempt in range(1, MKFS_MAX_ATTEMPTS + 1):
        error = _run_mkfs_ext4(rootfs_dir, image_path, current_size)
        if error is None:
            return current_size
        if max_bytes and current_size >= max_bytes:
            raise RuntimeError(
                f"The service does not fit in the {max_bytes} bytes of its "
                f"at_most.disk_space: {error}"
            )
        current_size = int(current_size * limits.MKFS_GROWTH_FACTOR)
        if max_bytes:
            current_size = min(current_size, max_bytes)
        if attempt < MKFS_MAX_ATTEMPTS:
            logger(
                "mkfs.ext4 ran out of space while populating rootfs. "
                f"Retrying with larger image ({current_size} bytes)."
            )

    raise RuntimeError(f"mkfs.ext4 failed after exhausting retries: {error}")


def _ext4_counts(image_path: Path) -> Tuple[int, int, int]:
    """(blocks, free blocks, free inodes) of an ext4 image, as its superblock says."""
    try:
        output = subprocess.run(
            ["dumpe2fs", "-h", str(image_path)],
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        ).stdout
    except FileNotFoundError as e:
        raise HostFailure("dumpe2fs not found in PATH.") from e
    fields = dict(line.split(":", 1) for line in output.splitlines() if ":" in line)
    return int(fields["Block count"]), int(fields["Free blocks"]), int(fields["Free inodes"])


def _mkfs_ext4_for_service(
    rootfs_dir: Path,
    image_path: Path,
    disk_bytes: int,
    content_bytes: int,
    entries: int,
    extra_bytes: Optional[int] = None,
) -> int:
    """Image that gives ``disk_bytes`` (``at_init.disk_space``) to the service (#831).

    The free space of the image must hold what the service can still write
    (``disk_bytes`` less its files), the files that the node writes at the start and
    what the guest kernel keeps for itself. The structures of ext4 are on top, and
    their size depends on the size of the image, so it is measured: make the image,
    read its free blocks, and make it larger until they are enough.

    The number of inodes is given, so that it does not depend on the size of the
    image: the ``entries`` of the tree, and one for each INODE_RATIO bytes of the
    disk for what the service writes. ``content_bytes`` is what the tree occupies.
    ``extra_bytes`` is what the image holds above ``disk_bytes``: the files that the
    node writes at the start (``limits.LAUNCH_FILES_BYTES``), or nothing for a share.
    """
    extra = limits.LAUNCH_FILES_BYTES if extra_bytes is None else extra_bytes
    ratio = SMALL_INODE_RATIO if disk_bytes < SMALL_DISK_BYTES else INODE_RATIO
    spare = max(MIN_SPARE_INODES, disk_bytes // ratio)
    inodes = entries + spare + NODE_INODES
    needed = max(0, disk_bytes - content_bytes) + extra
    size = disk_bytes + extra + inodes * INODE_BYTES
    error = ""
    for _ in range(MKFS_FIT_ATTEMPTS):
        size = math.ceil(size / BLOCK_SIZE) * BLOCK_SIZE
        error = _run_mkfs_ext4(rootfs_dir, image_path, size, inodes)
        if error is not None:
            size += max(size // 8, 2 * limits.LAUNCH_FILES_BYTES)
            continue
        blocks, free, free_inodes = _ext4_counts(image_path)
        if free_inodes < spare:
            error = f"{free_inodes} free inodes, {spare} are necessary"
            break
        # ext4 keeps 2% of the blocks, at most 4096, that writes cannot use
        # (`ext4_calculate_resv_clusters` in the kernel).
        short = needed + min(blocks // 50, 4096) * BLOCK_SIZE - free * BLOCK_SIZE
        if short <= 0:
            return size
        error = f"{short} bytes short of free space"
        size += short + short // 16 + BLOCK_SIZE

    image_path.unlink(missing_ok=True)
    raise RuntimeError(
        f"Cannot make an image that gives {disk_bytes} bytes (at_init.disk_space) to a "
        f"service of {content_bytes} bytes: {error}"
    )


def _build_share_seeds(
    rootfs_dir: Path, bundle_dir: Path, declarations: List[SharedDir]
) -> Dict[str, str]:
    """Take the content of the shared directories out of the staged tree, and make the
    seed image of each share that this service can create (#970).

    Each directory stays, empty, as the mount point of its share: the mount hides what
    is below it. A share with a size gets an ext4 image of that size with what the
    service packaged there, and the result is ``{guest path: file name}`` of those
    images. Raises ``RuntimeError`` for content that is larger than its share.
    """
    seeds: Dict[str, str] = {}
    for position, declaration in enumerate(declarations):
        directory = rootfs_dir / declaration.path.lstrip("/")
        if not directory.is_dir() or directory.is_symlink():
            raise RuntimeError(f"the shared path {declaration.path} is not a directory")
        if counts_in_disk(declaration) and declaration.size:
            content = _occupied_bytes(directory)
            if content > declaration.size:
                raise RuntimeError(
                    f"the files of the share {declaration.path} occupy {content} bytes, "
                    f"above its size of {declaration.size} bytes")
            name = f"share-{position}.ext4"
            image = bundle_dir / name
            image.unlink(missing_ok=True)
            entries = sum(len(dirs) + len(files) for _, dirs, files in os.walk(directory))
            _mkfs_ext4_for_service(
                directory, image, disk_bytes=declaration.size, content_bytes=content,
                entries=entries, extra_bytes=0)
            _prepare_share_root(image)
            seeds[declaration.path] = name
        for child in directory.iterdir():
            if child.is_dir() and not child.is_symlink():
                shutil.rmtree(child)
            else:
                child.unlink()
    return seeds


def _prepare_share_root(image: Path) -> None:
    """The root of a share: of the user of the node, closed to the others, and with no
    ``lost+found``, which the service did not pack."""
    commands = (
        "rmdir lost+found",
        'sif "/" mode 040700',
        f'sif "/" uid {os.geteuid()}',
        f'sif "/" gid {os.getegid()}',
    )
    for command in commands:
        try:
            subprocess.run(["debugfs", "-w", "-R", command, str(image)], check=True,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        except FileNotFoundError as e:
            raise HostFailure("debugfs not found in PATH.") from e


# `mkfs.ext4 -d` writes the uid/gid it finds on each staged file straight into the
# image's inodes, whoever runs it -- it is not creating files through the kernel,
# it is writing a filesystem's bytes. `mksquashfs` and `mkfs.erofs` do the same
# thing for the same reason, so a tree staged by `_write_fs` (which has already
# applied every declared uid/gid/mode/mtime and created every declared device node,
# through `_apply_regular_metadata` and `_create_device_node`) comes out of all
# three tools with its declared ownership intact. That is the whole of what keeps
# these interchangeable, and it is why point 2 of the plan refuses `ro` for a tree
# whose metadata is not fully declared: the staged tree IS the contract.
#
# So: no `-all-root`. It would rewrite every uid/gid to 0 and throw away exactly
# the thing the metadata gate was added to guarantee. And no fakeroot: the node
# builds rootless on purpose (docs/ROOTLESS.md -- `mkfs.ext4 -d` plus `debugfs`,
# never a loop mount), and these two tools need no more privilege than that one.
#
# Except for one step: staging a declared uid/gid is a chown, and chown to another
# user needs root (CAP_CHOWN). A daemon that runs as a service user (docs/
# ROOTLESS.md) stages every node as itself instead, records the owner each one
# should have -- the declared one, or root for a node that declares none, which
# is what a root build leaves it with -- and writes those owners into the image
# once it is built: `debugfs sif` for ext4, and for squashfs a pseudo-file `m`
# line for every node plus `-root-uid`/`-root-gid` for the root inode (not
# `-all-root`, which overrides the `m` owners). The result is the same image a
# root build makes. mkfs.erofs has no per-file override, so such a build picks
# squashfs.

# Set by `build` when this process is not root: staged path -> declared (uid, gid).
_DEFERRED_OWNERS: ContextVar[Optional[Dict[str, Tuple[int, int]]]] = ContextVar(
    "_DEFERRED_OWNERS", default=None
)


def _owners_are_deferred() -> bool:
    return os.geteuid() != 0


def _staged_owners(
    rootfs_dir: Path, declared: Dict[str, Tuple[int, int]]
) -> List[Tuple[str, int, int, int]]:
    """``(guest path, uid, gid, lstat mode)`` for every node of the staged tree."""
    nodes = [rootfs_dir]
    for dirpath, dirnames, filenames in os.walk(rootfs_dir):
        nodes.extend(Path(dirpath) / name for name in dirnames + filenames)
    entries = []
    for node in nodes:
        uid, gid = declared.get(os.fspath(node), (0, 0))
        guest_path = "/" if node == rootfs_dir else "/" + node.relative_to(rootfs_dir).as_posix()
        entries.append((guest_path, uid, gid, os.lstat(node).st_mode))
    return entries


def _write_owners_ext4(image_path: Path, entries: List[Tuple[str, int, int, int]]) -> None:
    """Give each inode of a built ext4 image its recorded owner, with ``debugfs sif``."""
    me = (os.geteuid(), os.getegid())
    commands = []
    for guest_path, uid, gid, _mode in entries:
        if (uid, gid) == me:
            continue
        if '"' in guest_path or "\n" in guest_path:
            raise RuntimeError(
                f"Cannot set the owner of {guest_path!r} without root: debugfs cannot "
                "quote that name."
            )
        commands.append(f'sif "{guest_path}" uid {uid}')
        commands.append(f'sif "{guest_path}" gid {gid}')
    if not commands:
        return
    with tempfile.NamedTemporaryFile("w", suffix=".debugfs", delete=False) as script:
        script.write("\n".join(commands) + "\n")
    try:
        proc = subprocess.run(
            ["debugfs", "-w", "-f", script.name, str(image_path)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
    except FileNotFoundError as e:
        raise HostFailure("debugfs not found in PATH.") from e
    finally:
        os.unlink(script.name)
    # debugfs exits 0 when a command inside the script fails; its errors are the
    # stderr lines other than the version banner.
    errors = [
        line for line in (proc.stderr or "").splitlines()
        if line.strip() and not line.startswith("debugfs ")
    ]
    if proc.returncode != 0 or errors:
        raise RuntimeError(
            "debugfs could not set the owners in the rootfs image: "
            + "; ".join(errors[:5] or [f"exit {proc.returncode}"])
        )


def _squashfs_owner_pseudo_file(entries: List[Tuple[str, int, int, int]]) -> str:
    """Pseudo-file ``m`` lines (mode and owner) for every node but the root."""
    lines = []
    for guest_path, uid, gid, mode in entries:
        if guest_path == "/":
            continue
        name = guest_path.lstrip("/").replace("\\", "\\\\").replace('"', '\\"')
        lines.append(f'"{name}" m {stat.S_IMODE(mode):o} {uid} {gid}')
    return "\n".join(lines) + ("\n" if lines else "")


def _mksquashfs(
    rootfs_dir: Path,
    image_path: Path,
    owners: Optional[List[Tuple[str, int, int, int]]] = None,
) -> int:
    """Build an immutable squashfs image of ``rootfs_dir``; return its size.

    No size argument, which is the point of the read-only path: the image is
    exactly as large as what went into it, compressed, with no slack to reserve
    and nothing to retry when a fixed size turns out too small.

    ``owners`` is given by a build that could not stage them (not root): see the
    note above ``_DEFERRED_OWNERS``.
    """
    command = [
        "mksquashfs",
        str(rootfs_dir),
        str(image_path),
        # A fresh image every time. Without it mksquashfs APPENDS to an
        # existing file, so a rebuild over a stale path produces an image
        # holding both trees.
        "-noappend",
        # The recovery file is a crash-safety artifact for the append case
        # this build never takes, written next to the image and left behind
        # in the bundle directory.
        "-no-recovery",
    ]
    pseudo_path = None
    if owners is not None:
        with tempfile.NamedTemporaryFile("w", suffix=".pseudo", delete=False) as pseudo:
            pseudo.write(_squashfs_owner_pseudo_file(owners))
        pseudo_path = pseudo.name
        command += ["-pf", pseudo_path]
        root_uid, root_gid = next(
            ((uid, gid) for path, uid, gid, _ in owners if path == "/"), (0, 0)
        )
        command += ["-root-uid", str(root_uid), "-root-gid", str(root_gid)]
    try:
        proc = subprocess.run(
            command,
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
    except FileNotFoundError as e:
        raise HostFailure(
            "mksquashfs not found in PATH. A read_mode=ro service needs "
            "squashfs-tools (or erofs-utils for mkfs.erofs)."
        ) from e
    except subprocess.CalledProcessError as e:
        stderr = e.stderr.strip() if e.stderr else ""
        stdout = e.stdout.strip() if e.stdout else ""
        raise RuntimeError(
            f"mksquashfs failed: {stderr or stdout or 'unknown error'}"
        ) from e
    finally:
        if pseudo_path:
            os.unlink(pseudo_path)

    # mksquashfs skips a pseudo-file line it cannot apply and still exits 0.
    ignored = [line for line in (proc.stderr or "").splitlines() if "Ignoring" in line]
    if pseudo_path and ignored:
        raise RuntimeError(
            "mksquashfs could not set the owners in the rootfs image: " + "; ".join(ignored[:5])
        )

    return int(image_path.stat().st_size)


def _mkfs_erofs(rootfs_dir: Path, image_path: Path) -> int:
    """Build an immutable erofs image of ``rootfs_dir``; return its size.

    Sized to its contents for the same reason :func:`_mksquashfs` is, and preferred
    over it by default: erofs is the kernel's current read-only format and reads
    without squashfs's per-read decompression thread.
    """
    try:
        subprocess.run(
            [
                "mkfs.erofs",
                # lz4hc, not zstd: lz4 is erofs-utils' own default compressor and
                # is in every build of it, while zstd is a configure-time option
                # that naming here would break on hosts whose package was built
                # without it. Not passing -z at all would leave the image
                # uncompressed, which forfeits most of what issue #369 measured.
                "-zlz4hc",
                str(image_path),
                str(rootfs_dir),
            ],
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
    except FileNotFoundError as e:
        raise HostFailure(
            "mkfs.erofs not found in PATH. A read_mode=ro service needs "
            "erofs-utils (or squashfs-tools for mksquashfs)."
        ) from e
    except subprocess.CalledProcessError as e:
        stderr = e.stderr.strip() if e.stderr else ""
        stdout = e.stdout.strip() if e.stdout else ""
        raise RuntimeError(
            f"mkfs.erofs failed: {stderr or stdout or 'unknown error'}"
        ) from e

    return int(image_path.stat().st_size)


_READ_ONLY_BUILDERS = {
    ROOTFS_FORMAT_EROFS: ("mkfs.erofs", _mkfs_erofs),
    ROOTFS_FORMAT_SQUASHFS: ("mksquashfs", _mksquashfs),
}


def _select_read_only_format() -> str:
    """Which read-only format this host can actually build, as a node-local choice.

    Not a manifest field, deliberately. The service hash covers the declared tree,
    not the image bytes built from it, so which of the two formats a node picks is
    unobservable from inside the guest -- while pinning one in the manifest would
    make a node that lacks that one package reject a service it is perfectly able
    to run.
    """
    if _owners_are_deferred():
        # Only squashfs can take the owners of a tree staged without root.
        if ROOTFS_READ_ONLY_FORMAT not in ("auto", "", ROOTFS_FORMAT_SQUASHFS):
            raise HostFailure(
                f"virtualizers.ch.ROOTFS_READ_ONLY_FORMAT is '{ROOTFS_READ_ONLY_FORMAT}', "
                "but this node does not run as root and only squashfs can carry the "
                "declared owners of a tree staged without root. Use 'auto' or "
                f"'{ROOTFS_FORMAT_SQUASHFS}'."
            )
        if shutil.which(_READ_ONLY_BUILDERS[ROOTFS_FORMAT_SQUASHFS][0]):
            return ROOTFS_FORMAT_SQUASHFS
        raise HostFailure(
            "This service declares read_mode=ro and this node does not run as root, "
            "which needs mksquashfs (squashfs-tools) to build the read-only rootfs."
        )

    if ROOTFS_READ_ONLY_FORMAT not in ("auto", ""):
        if ROOTFS_READ_ONLY_FORMAT not in _READ_ONLY_BUILDERS:
            raise HostFailure(
                f"Unsupported virtualizers.ch.ROOTFS_READ_ONLY_FORMAT "
                f"'{ROOTFS_READ_ONLY_FORMAT}'. Supported values are 'auto', "
                + ", ".join(f"'{name}'" for name in READ_ONLY_FORMAT_PREFERENCE)
                + "."
            )
        return ROOTFS_READ_ONLY_FORMAT

    for fmt in READ_ONLY_FORMAT_PREFERENCE:
        binary, _ = _READ_ONLY_BUILDERS[fmt]
        if shutil.which(binary):
            return fmt

    raise HostFailure(
        "This service declares read_mode=ro, and neither tool that can build a "
        "read-only rootfs is in PATH: mkfs.erofs (erofs-utils) or mksquashfs "
        "(squashfs-tools). Install one of them, or pin the other with "
        "virtualizers.ch.ROOTFS_READ_ONLY_FORMAT."
    )


def _build_read_only_rootfs(
    rootfs_dir: Path,
    bundle_dir: Path,
    rootfs_format: str,
    owners: Optional[List[Tuple[str, int, int, int]]] = None,
) -> Tuple[Path, int]:
    """Write the read-only image for ``rootfs_format``; return its path and size."""
    _, builder = _READ_ONLY_BUILDERS[rootfs_format]
    image_path = bundle_dir / ROOTFS_IMAGE_NAMES[rootfs_format]
    if image_path.exists():
        image_path.unlink()
    if owners is not None:
        if rootfs_format != ROOTFS_FORMAT_SQUASHFS:
            raise RuntimeError(f"{rootfs_format} cannot carry owners staged without root.")
        return image_path, _mksquashfs(rootfs_dir, image_path, owners)
    return image_path, builder(rootfs_dir, image_path)


def _bundle_rootfs_image(bundle_dir: Path) -> Optional[Path]:
    """The image file in this bundle, whatever format it was built in.

    Read from bundle.json rather than guessed from the directory listing: the
    manifest is what records what was built, and a directory holding a stale image
    from a previous format would otherwise answer for it.
    """
    bundle_path = bundle_dir / "bundle.json"
    if not bundle_path.is_file():
        return None
    try:
        with open(bundle_path, "r", encoding="utf-8") as f:
            bundle = json.load(f)
    except Exception:
        return None

    image_name = ROOTFS_IMAGE_NAMES.get(rootfs_format_of(bundle))
    if not image_name:
        return None
    image_path = bundle_dir / image_name
    return image_path if image_path.is_file() else None


def _read_built_rootfs_size_bytes(bundle_dir: Path) -> Optional[int]:
    bundle_path = bundle_dir / "bundle.json"
    rootfs_path = _bundle_rootfs_image(bundle_dir)
    if not bundle_path.is_file() or rootfs_path is None:
        return None

    try:
        with open(bundle_path, "r", encoding="utf-8") as f:
            bundle = json.load(f)
        rootfs_size_bytes = int(bundle.get("rootfs_size_bytes") or 0)
        if rootfs_size_bytes > 0:
            return rootfs_size_bytes
    except Exception:
        pass

    try:
        return int(rootfs_path.stat().st_size)
    except Exception:
        return None


def _is_service_built_for_arch(
    service_hash: str,
    arch: str,
    service: Optional[celaut_pb2.Service] = None,
) -> bool:
    if not CACHE:
        return False
    bundle_dir = paths.bundle_dir(service_hash, arch)
    if _bundle_rootfs_image(bundle_dir) is None or not (bundle_dir / "bundle.json").is_file():
        return False

    if service is None:
        return True

    # A read-only image is smaller than the declared figure by construction, and the
    # build checked it against that figure.
    try:
        with open(bundle_dir / "bundle.json", "r", encoding="utf-8") as f:
            bundle = json.load(f)
    except Exception:
        return False
    if any(not (bundle_dir / name).is_file()
           for name in (bundle.get("share_seeds") or {}).values()):
        return False
    if rootfs_format_of(bundle) != ROOTFS_FORMAT_EXT4:
        return True

    at_init, at_most = limits.declared_disk_bytes(service)
    if at_init:
        # The image must be one that was made for this figure (#831).
        return bundle.get("service_disk_bytes") == at_init
    if not at_most:
        return True
    built_rootfs_size_bytes = _read_built_rootfs_size_bytes(bundle_dir)
    return built_rootfs_size_bytes is not None and built_rootfs_size_bytes <= at_most


def is_service_built(service_hash: str) -> bool:
    if not CACHE:
        return False
    base_dir = paths.service_root(service_hash)
    if not base_dir.exists() or not base_dir.is_dir():
        return False

    for bundle_path in base_dir.rglob("bundle.json"):
        if bundle_path.is_file() and _bundle_rootfs_image(bundle_path.parent) is not None:
            return True
    return False


def built_rootfs_size_bytes(service_hash: str) -> Optional[int]:
    """Size of the rootfs image an already-built service would hand an instance.

    This is the disk figure the maintenance tick will price the instance by (#262),
    so a quote issued for a built service can be exact instead of a floor. None when
    the service is not built here, which leaves the caller with the floor.

    Takes the largest image across the built architectures rather than resolving
    which one will run: pricing a client above what it will be charged refuses a
    request, pricing it below gives the node's disk away, and only the first of those
    is recoverable.
    """
    if not CACHE:
        return None
    base_dir = paths.service_root(service_hash)
    if not base_dir.is_dir():
        return None

    sizes = []
    for bundle_path in base_dir.rglob("bundle.json"):
        if not bundle_path.is_file():
            continue
        size = _read_built_rootfs_size_bytes(bundle_path.parent)
        if size:
            sizes.append(size)

    return max(sizes) if sizes else None


def build(
    service: celaut_pb2.Service,
    metadata: registry_pb2.Metadata,
    service_id: Optional[str] = None,
) -> str:
    if not service_id:
        service_id = get_service_hex_main_hash(metadata=metadata)

    arch = get_arch_tag(service=service)
    if not arch:
        raise UnsupportedArchitectureException(arch=str(metadata))

    if _is_service_built_for_arch(service_id, arch, service=service):
        return service_id

    with _build_lock(service_id, arch):
        # Another start can have built it while this one waited.
        if not _is_service_built_for_arch(service_id, arch, service=service):
            _build_and_publish(service, service_id, arch)
    return service_id


@contextlib.contextmanager
def _build_lock(service_id: str, arch: str) -> Iterator[None]:
    """One build of a service at a time, between threads and between processes (#963).

    The file is not in the directory of the service: a removal of the service would
    delete it while a build holds it."""
    path = paths.build_locks_root() / f"{service_id}.{arch.replace('/', '_')}.lock"
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield


def _build_and_publish(service: celaut_pb2.Service, service_id: str, arch: str) -> None:
    """Build in a directory of this build, then move the whole files to their place. The
    manifest goes last: without it the service is not built."""
    final_dir = _bundle_dir(service_id, arch)
    final_dir.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix="_build.", dir=str(final_dir)))
    try:
        bundle = _build_bundle(service, service_id, arch, staging)
        image_name = Path(bundle["rootfs_path"]).name
        bundle["rootfs_path"] = str(final_dir / image_name)
        manifest = staging / "manifest.tmp"
        with open(manifest, "w", encoding="utf-8") as f:
            json.dump(bundle, f, indent=2, sort_keys=True)
        # A bundle that no longer fits its service is replaced: its manifest goes first.
        (final_dir / "bundle.json").unlink(missing_ok=True)
        for name in (image_name, *bundle["share_seeds"].values()):
            (staging / name).replace(final_dir / name)
        manifest.replace(final_dir / "bundle.json")
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    logger(f"Cloud Hypervisor build completed for {service_id} ({arch}).")


def _build_bundle(
    service: celaut_pb2.Service, service_id: str, arch: str, bundle_dir: Path
) -> Dict[str, Any]:
    """Make the images of the service in ``bundle_dir`` and return their manifest."""
    security_context = _build_security_context(service_id=service_id)
    if not security_context.path_confinement:
        logger(
            f"[SECURITY][{service_id}] WARNING: PATH_CONFINEMENT is disabled."
        )
    if ROOTFS_BUILD_SANDBOX != "none":
        raise HostFailure(
            f"Unsupported ROOTFS_BUILD_SANDBOX mode '{ROOTFS_BUILD_SANDBOX}'. "
            "Currently supported value is 'none'."
        )

    kernel_path, initramfs_path = _validate_guest_assets(arch)

    rootfs_dir = Path(tempfile.mkdtemp(prefix="_rootfs.", dir=str(bundle_dir)))
    os.chmod(rootfs_dir, 0o700)

    fs = load_container_filesystem(service)
    service_lists.check_ports(service.api.slot)
    service_lists.check_names(fs)
    # What the tree's pointers inherit: nothing when the filesystem is inline in
    # the spec, the filesystem pointer's own types when it is a block of its own.
    fs_hash_types = filesystem_hash_types(service)

    # Read once, from the ROOT Filesystem -- the one `container.filesystem` points
    # at. A nested Filesystem is a subdirectory and is not separately mounted, so it
    # can have no policy: the launch refuses a service that has one (#670).
    #
    # Read here rather than at the mkfs call because it decides two things before
    # that: whether the metadata contract is mandatory for this tree, and how the
    # image is sized.
    try:
        service_read_mode = read_mode(fs, service.bibliography)
    except ValueError as e:
        raise RuntimeError(f"Invalid filesystem read_mode: {e}") from e
    read_only = service_read_mode == READ_MODE_RO

    # Before any heavy work: a tree with the metadata keys and no `entry_metadata`
    # was packed before the setting existed, and the node would build it wrong.
    try:
        assert_no_undeclared_metadata(fs, service.bibliography)
        declares_entry_metadata = entry_metadata_declared(fs, service.bibliography)
    except ValueError as e:
        raise RuntimeError(
            f"Refusing to build service {service_id}: {e}"
        ) from e

    if read_only:
        # The legacy executable-sniffing fallback (`_apply_executable_permissions`
        # over `legacy_regular_files`) stays available to rw services packed before
        # the metadata contract existed. It is refused here: it guesses an exec bit
        # from a shebang or ELF magic and knows nothing about uid, gid or device
        # nodes, and an image with no writable escape hatch cannot have any of that
        # corrected afterwards from inside the guest.
        try:
            assert_complete_filesystem_metadata(fs, service.bibliography)
        except ValueError as e:
            raise RuntimeError(
                f"Refusing to build read_mode=ro service {service_id}: {e}"
            ) from e

    symlinks: List[_PendingSymlink] = []
    legacy_regular_files: Set[Path] = set()
    deferred_owners: Optional[Dict[str, Tuple[int, int]]] = (
        {} if _owners_are_deferred() else None
    )
    deferring = _DEFERRED_OWNERS.set(deferred_owners)
    try:
        _write_fs(
            fs_element=fs,
            root_dir=rootfs_dir,
            parent_rel_path="/",
            symlinks=symlinks,
            legacy_regular_files=legacy_regular_files,
            security_context=security_context,
            hash_types=fs_hash_types,
            entry_metadata=declares_entry_metadata,
        )
        _apply_symlinks(symlinks, rootfs_dir, security_context)
    finally:
        _DEFERRED_OWNERS.reset(deferring)
    entrypoint = (
        service.container.init.entry_path[0]
        if len(service.container.init.entry_path) == 1
        else None
    )
    legacy_entrypoint = bool(
        entrypoint
        and entrypoint.startswith("/")
        and (rootfs_dir / entrypoint.lstrip("/")) in legacy_regular_files
    )
    _apply_executable_permissions(
        rootfs_dir=rootfs_dir,
        entrypoint=entrypoint,
        candidate_files=legacy_regular_files,
        force_entrypoint=legacy_entrypoint,
    )

    try:
        declarations = declarations_for_service(service)
        check_disk_descriptor(service)
        share_seeds = _build_share_seeds(rootfs_dir, bundle_dir, declarations)
    except (ValueError, RuntimeError) as e:
        shutil.rmtree(rootfs_dir, ignore_errors=True)
        raise RuntimeError(f"[build][{service_id}] {e}") from e
    # The shares are a part of at_init.disk_space: the image has the rest (#970).
    share_bytes = declared_share_bytes(declarations)
    disk_shares = any(map(counts_in_disk, declarations))

    total_bytes = _dir_size_bytes(rootfs_dir)
    # What the tree takes from the disk of a writable instance.
    content_bytes = total_bytes if read_only else _occupied_bytes(rootfs_dir)
    entries = sum(len(dirs) + len(files) for _, dirs, files in os.walk(rootfs_dir))
    requested_disk_space_bytes = limits.requested_disk_space_bytes(service)
    owners = (
        _staged_owners(rootfs_dir, deferred_owners) if deferred_owners is not None else None
    )

    # The disk of an instance, when the image is made for it. None: the image itself
    # is what the instance holds.
    service_disk_bytes = None
    try:
        # at_init.disk_space is the most that the service can occupy at the start (#831).
        try:
            limits.assert_within_disk_space_ceiling(
                service=service, total_bytes=content_bytes, share_bytes=share_bytes
            )
        except ValueError as e:
            raise RuntimeError(f"[build][{service_id}] {e}") from e
        at_init, at_most = limits.declared_disk_bytes(service)

        if read_only:
            rootfs_format = _select_read_only_format()
            rootfs_path, size_bytes = _build_read_only_rootfs(
                rootfs_dir=rootfs_dir,
                bundle_dir=bundle_dir,
                rootfs_format=rootfs_format,
                owners=owners,
            )
            ceiling = at_init or at_most
            if disk_shares:
                ceiling -= share_bytes
                service_disk_bytes = at_init
            if ceiling and size_bytes > ceiling:
                rootfs_path.unlink(missing_ok=True)
                raise RuntimeError(
                    f"[build][{service_id}] the read-only image is {size_bytes} bytes, "
                    f"above the {ceiling} bytes of the declared disk_space."
                )
            logger(
                f"[build][{service_id}] read_mode=ro: built {rootfs_format} image of "
                f"{size_bytes} bytes from a {total_bytes} byte tree."
            )
        else:
            rootfs_format = ROOTFS_FORMAT_EXT4
            rootfs_path = bundle_dir / ROOTFS_IMAGE_NAMES[ROOTFS_FORMAT_EXT4]
            if rootfs_path.exists():
                rootfs_path.unlink()
            if at_init:
                size_bytes = _mkfs_ext4_for_service(
                    rootfs_dir, rootfs_path, disk_bytes=at_init - share_bytes,
                    content_bytes=content_bytes, entries=entries,
                )
                service_disk_bytes = at_init
                logger(
                    f"[build][{service_id}] image of {size_bytes} bytes gives "
                    f"{at_init - share_bytes} bytes to the service; its shares take "
                    f"{share_bytes} of the {at_init} bytes of at_init.disk_space."
                )
            else:
                size_bytes = _mkfs_ext4(
                    rootfs_dir,
                    rootfs_path,
                    limits.initial_rootfs_size_bytes(
                        service=service, total_bytes=total_bytes
                    ),
                    # Whole blocks, so that the image is not above the figure.
                    max_bytes=at_most // BLOCK_SIZE * BLOCK_SIZE,
                )
            if owners is not None:
                _write_owners_ext4(rootfs_path, owners)
    finally:
        shutil.rmtree(rootfs_dir, ignore_errors=True)

    return {
        "service_id": service_id,
        "arch": arch,
        "rootfs_path": str(rootfs_path),
        "rootfs_format": rootfs_format,
        "kernel_path": kernel_path,
        "initramfs_path": initramfs_path,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "requested_disk_space_bytes": requested_disk_space_bytes,
        "rootfs_size_bytes": size_bytes,
        "service_disk_bytes": service_disk_bytes,
        "share_seeds": share_seeds,
    }
