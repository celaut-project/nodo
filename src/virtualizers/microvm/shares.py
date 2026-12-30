"""Materializing a guest's shared filesystems, for whichever hypervisor boots it.

Both backends do the same thing with a service's ``shared``/``guest``/
``role=network`` declarations -- resolve which shares this instance takes part in, reserve and
start their backends, seed a new export from the image, and inject the guest's
mount plan -- and differ only in how the resulting devices reach the guest:
cloud-hypervisor takes the ``--fs`` arguments built here, QEMU builds its own
``vhost-user-fs`` wiring from the same mount state. So the work lives here once
and each backend takes what it needs out of :class:`ShareSetup`.

Authorization is **not** decided here. ``src/manager/shares.py`` already refused
the launch if the parent does not export what the service asks for, before any MU
was spent; it is asked again on this path, from the same records, because a share
is a communication channel and a backend that simply trusts what it is handed is
a single point of failure for the one rule the node alone can enforce.

This sits above ``virtiofs.py`` on purpose. That module stays free of the node's
database and of the rootfs image, so its mounts and lifecycle can be unit-tested
on their own; the pieces that read the parent's records and the guest's image are
here.
"""
import os
from pathlib import Path
from typing import Dict, List, NamedTuple, Optional, Sequence, Tuple

from protos import celaut_pb2 as celaut
from src.manager.shares import (
    authorize_network_shares,
    authorize_shares,
    rundev_host_dirs,
)
from src.utils import descriptor_blocks, logger as log
from src.utils import keyvalue
from src.utils.config import ConfigManager
from src.virtualizers.microvm.errors import MicroVMError, ShareStateUnreadable
from src.utils.shared_filesystems import NetworkShare, exported_refs, same_share
from src.virtualizers.microvm import launch_spec, paths, rootfs, serial
from src.virtualizers.microvm.process import proc_state
from src.virtualizers.microvm.runtime_state import load_runtime_state
from src.virtualizers.microvm.virtiofs import (
    SharedMount,
    GUEST_MOUNT_PLAN_PATH,
    attach_virtiofs_backends,
    build_guest_mount_plan,
    read_share_state,
    holds_network_share,
    hibernate_virtiofs_for_vm,
    load_share_domain,
    mount_for,
    mount_from_record,
    share_bytes,
    share_users,
    shared_fs_base_dir,
    teardown_virtiofs_for_vm,
    unreadable_share_dirs,
    virtiofsd_log_path,
)

# Read under the `ch` key for both backends: it names the one virtiofsd binary
# the host has, not a per-hypervisor choice.
VIRTIOFSD_BINARY = ConfigManager().get("virtualizers.ch.VIRTIOFSD_BINARY", "virtiofsd")
VIRTIOFSD_SANDBOX = ConfigManager().get("virtualizers.ch.VIRTIOFSD_SANDBOX", "auto")
VIRTIOFSD_SANDBOX_MODES = ("chroot", "namespace", "none")


def virtiofsd_sandbox(configured=None) -> str:
    """The ``--sandbox`` mode virtiofsd gets: ``chroot`` under root, else ``namespace``.

    ``chroot`` is virtiofsd's tightest mode and the only one root needs, but it
    refuses to start as any other user ("can only be used by root"). A daemon
    that runs as a service user confines virtiofsd with a user and mount
    namespace instead, which needs ``newuidmap``/``newgidmap`` (package
    ``uidmap``) and a ``/etc/subuid`` range for that user. ``none`` is accepted
    when set explicitly, never chosen: it does not confine virtiofsd at all.
    """
    mode = str(VIRTIOFSD_SANDBOX if configured is None else configured).strip().lower() or "auto"
    if mode == "auto":
        return "chroot" if os.geteuid() == 0 else "namespace"
    if mode not in VIRTIOFSD_SANDBOX_MODES:
        raise MicroVMError(
            f"virtualizers.ch.VIRTIOFSD_SANDBOX is {mode!r}; use auto, "
            + ", ".join(VIRTIOFSD_SANDBOX_MODES) + "."
        )
    return mode


class ShareSetup(NamedTuple):
    """What a VM's shared filesystems leave behind for its launch to use."""
    fs_device_args: List[str]                 # cloud-hypervisor `--fs` argv
    mounts_state: List[Dict[str, object]]     # persisted as runtime state `virtiofs`
    exported_share_ids: List[str]             # the shares this VM exports
    mounts: List[SharedMount] = []            # what the launch spec keeps, to revive them

    @property
    def any(self) -> bool:
        return bool(self.mounts_state)


NO_SHARES = ShareSetup([], [], [], [])


def materialize_shares(
    *,
    service: celaut.Service,
    config: Optional[celaut.Configuration],
    vmachine_id: str,
    father_id: str,
    rootfs_path: Path,
    runtime_dir: Path,
    log_prefix: str,
    metadata: Optional[rootfs.GuestMetadata] = None,
) -> ShareSetup:
    """Bring up every shared filesystem this instance takes part in.

    A service exports its ``shared=true`` directories to the children it launches,
    and inherits its parent's exports for its own ``guest=true`` directories. Both
    sides derive a share's id from the same parent instance id, the name the
    declaration gives it, and the name and value of its ``share_env`` variable.

    Raises ``ShareAuthorizationError`` if an inherited directory is not granted:
    ``guest`` is an execution precondition, so there is no partial start.

    Ordinary services declare neither and get :data:`NO_SHARES` -- a complete
    no-op, with nothing spawned and nothing injected into the image.

    ``metadata`` is where the guest's mount plan is delivered; it is the image
    itself for a writable rootfs and the metadata disk for a read-only one. See
    :class:`rootfs.GuestMetadata`.
    """
    base_dir = str(shared_fs_base_dir(paths.cache_root()))
    env_values = keyvalue.to_dict(config.environment_variables) if config else {}

    exports = exported_refs(service, vmachine_id, env_values)
    inherited = authorize_shares(service=service, father_id=father_id, config=config)
    in_network = authorize_network_shares(
        service=service, father_id=father_id, config=config
    )
    if not exports and not inherited and not in_network:
        return NO_SHARES

    # A rundev sandbox exports directories of the developer's own rather than
    # anything this node materialized; they are mounted where they are.
    host_dirs = rundev_host_dirs(father_id)
    ro = metadata is not None and metadata.read_only
    mounts = (
        [mount_for(ref, base_dir, exported=True, read_only_image=ro) for ref in exports]
        + [
            mount_for(
                ref, base_dir, exported=False,
                host_dir=host_dirs.get(ref.share_id), read_only_image=ro,
            )
            for ref in inherited
        ]
        + [
            mount_for(ref, base_dir, exported=False, network=True, read_only_image=ro)
            for ref in in_network
        ]
    )

    log.LOGGER(
        f"{log_prefix} shared filesystems: {len(exports)} exported, "
        f"{len(inherited)} inherited from father={father_id}, "
        f"{len(in_network)} shared in a network"
    )
    fs_device_args, mounts_state = attach_virtiofs_backends(
        mounts,
        vmachine_id,
        base_dir=base_dir,
        socket_dir=str(paths.control_socket_dir()),
        virtiofsd_binary=VIRTIOFSD_BINARY,
        sandbox=virtiofsd_sandbox(),
        # A new export, or a network share's first member, starts out holding
        # what that instance packaged at that path, read straight out of its own
        # image, so the mount does not hide the content the service shipped.
        seed_fn=lambda mount, dest: rootfs.rdump(
            rootfs_path, mount.guest_path, dest
        ),
        logger_fn=log.LOGGER,
        # Called only if the share has no description yet.
        records={
            ref.share_id: lambda share=ref.network_share:
                descriptor_blocks.pieces(share.to_request())
            for ref in in_network if ref.network_share is not None
        },
    )

    plan_host_path = runtime_dir / GUEST_MOUNT_PLAN_PATH.lstrip("/")
    with open(plan_host_path, "w", encoding="utf-8") as f:
        f.write(build_guest_mount_plan(mounts))
    if metadata is not None:
        metadata.put(host_file=plan_host_path, guest_target=GUEST_MOUNT_PLAN_PATH)
    else:
        rootfs.debugfs_write(
            image_path=rootfs_path,
            host_file=plan_host_path,
            guest_target=GUEST_MOUNT_PLAN_PATH,
        )
    log.LOGGER(
        f"{log_prefix} virtiofs devices attached: {len(mounts)}; "
        f"guest mount plan injected: {GUEST_MOUNT_PLAN_PATH}"
    )
    return ShareSetup(
        fs_device_args=fs_device_args,
        mounts_state=mounts_state,
        exported_share_ids=[ref.share_id for ref in exports],
        mounts=mounts,
    )


def restore_shares(*, shares: List[dict], vmachine_id: str, log_prefix: str) -> ShareSetup:
    """Bring up again the shares that a launch recorded, for a revive (issue #690).

    The directory of a share is kept while its instances are hibernated, so nothing is
    seeded: the content is what the guests wrote. The authorization is not asked again
    either. It was decided at launch, the exporter may be gone, and a guest must be able
    to wake without it. The guest mount plan is already on the disk.
    """
    if not shares:
        return NO_SHARES
    mounts = [mount_from_record(m) for m in shares]
    base_dir = str(shared_fs_base_dir(paths.cache_root()))
    fs_device_args, mounts_state = attach_virtiofs_backends(
        mounts,
        vmachine_id,
        base_dir=base_dir,
        socket_dir=str(paths.control_socket_dir()),
        virtiofsd_binary=VIRTIOFSD_BINARY,
        sandbox=virtiofsd_sandbox(),
        seed_fn=None,
        logger_fn=log.LOGGER,
        keep=True,
    )
    log.LOGGER(f"{log_prefix} shares brought up again: {len(mounts)}")
    return ShareSetup(
        fs_device_args=fs_device_args,
        mounts_state=mounts_state,
        exported_share_ids=[m.share_id_hex for m in mounts if m.exported],
        mounts=mounts,
    )


def ended_shares(vmachine_id: str) -> List[str]:
    """The shares that a hibernated guest mounts and that ended with their exporter.

    Read from the launch spec, so it is for an instance with no runtime state. A share
    of a guest ends when its exporter is stopped for ever; the node then refuses each
    wake of the guest and does not make the share again (promise ``share-lifetime``).
    A network share has no exporter and is never in this list. A share whose state cannot
    be read is not in it either (#966): the node does not know that it ended, and the wake
    fails at ``restore_shares``.
    """
    base_dir = str(shared_fs_base_dir(paths.cache_root()))
    held = launch_spec.spec_shares(paths.runtime_vm_dir(vmachine_id))

    def ended(share_id: str) -> bool:
        try:
            return not (read_share_state(base_dir, share_id) or {}).get("owner")
        except ShareStateUnreadable:
            return False

    return [
        str(m["share_id_hex"]) for m in held
        if not m.get("exported") and not m.get("network") and ended(str(m["share_id_hex"]))
    ]


def unreadable_shares(vmachine_id: str) -> List[str]:
    """The shares of this instance whose state cannot be read (#966).

    Read from the launch spec, so it is for an instance with no runtime state. None of
    its revives can work while there is one.
    """
    base_dir = str(shared_fs_base_dir(paths.cache_root()))
    found = []
    for mount in launch_spec.spec_shares(paths.runtime_vm_dir(vmachine_id)):
        try:
            read_share_state(base_dir, str(mount["share_id_hex"]))
        except ShareStateUnreadable:
            found.append(str(mount["share_id_hex"]))
    return found


def release_shares(vmachine_id: str, setup: ShareSetup, log_prefix: str,
                   keep: bool = False) -> None:
    """Give back the shares a launch materialized, when that launch fails.

    A VM that fails to start never keeps the runtime state its kill would read its
    shares from, so without this its reservation stays in each share -- a guest
    that never ran, still counted as a user -- and the daemons started for it keep
    running. Call it once the hypervisor process is gone. Never raises: it runs on
    a failure path that has its own error to report.

    ``keep`` is for a revive that failed: the instance is hibernated still, so its
    share stays and only its daemons stop.
    """
    if not setup.any:
        return
    try:
        (hibernate_virtiofs_for_vm if keep else teardown_virtiofs_for_vm)(
            vmachine_id=vmachine_id,
            mounts_state=setup.mounts_state,
            base_dir=str(shared_fs_base_dir(paths.cache_root())),
            logger_fn=log.LOGGER,
        )
    except Exception as e:  # noqa: BLE001 - best effort on a failure path
        log.LOGGER(f"{log_prefix} could not release shared filesystems: {e}")


def report_unreadable_shares(left_running: Sequence[str] = ()) -> None:
    """Write the operator notice of the shares whose state cannot be read, or remove it
    when there are none (#966). ``nodo info`` and the TUI show the notice.

    ``left_running`` are the writers that the node did not suspend, because it could not
    start them again.
    """
    ConfigManager().set_share_state_notice(
        unreadable_share_dirs(str(shared_fs_base_dir(paths.cache_root()))),
        sorted(left_running))


def exported_disk_bytes(vmachine_id: str) -> int:
    """Bytes the shares this VM **exports** hold on the host, or 0 if it exports none.

    A share is part of the instance that created it. Its directory is seeded from
    that instance's own image, at the path that instance declared, and only that
    instance can be there for as long as the share is -- so the storage is its
    storage, and none of it is a guest's. A guest is exactly that: it uses the
    directory while it lasts, declares no ceiling for it, and loses it when the
    exporter goes.

    That makes the whole figure the exporter's, undivided. See
    :func:`resolved_disk_bytes` for where it lands.
    """
    state = load_runtime_state(vmachine_id) or {}
    exported = state.get("exported_shares") or []
    if not exported:
        return 0
    return share_bytes(str(shared_fs_base_dir(paths.cache_root())), exported)


def guests_of(vmachine_id: str) -> List[str]:
    """The other VMs that use a share that this VM exports: the ones that write to its
    shares and that it does not run itself (``[]`` if it exports none).

    Raises ``ShareStateUnreadable``: "no guests" is not the answer for a share whose
    state cannot be read."""
    state = load_runtime_state(vmachine_id) or {}
    base_dir = str(shared_fs_base_dir(paths.cache_root()))
    guests: List[str] = []
    for share_id in state.get("exported_shares") or []:
        for user in (read_share_state(base_dir, share_id) or {}).get("users") or []:
            if user != vmachine_id and user not in guests:
                guests.append(user)
    return guests


def _held_mounts(vmachine_id: str) -> Tuple[List[dict], List[str]]:
    """The mounts and the exported shares of a VM: from its runtime state, or from its
    launch spec when it has none (it is suspended)."""
    state = load_runtime_state(vmachine_id)
    if state:
        return state.get("virtiofs") or [], [str(s) for s in state.get("exported_shares") or []]
    mounts = launch_spec.spec_shares(paths.runtime_vm_dir(vmachine_id))
    return mounts, [str(m["share_id_hex"]) for m in mounts
                    if m.get("exported") and not m.get("external")]


def exports_of(vmachine_id: str) -> List[str]:
    """The shares that this VM exports."""
    return _held_mounts(vmachine_id)[1]


def mounts_any(vmachine_id: str, share_ids: List[str]) -> bool:
    """Whether this VM mounts one of ``share_ids``."""
    return any(str(m.get("share_id_hex")) in share_ids
               for m in _held_mounts(vmachine_id)[0])


def holds_network_share_locally(share_id_hex: str) -> bool:
    """Whether this node holds the network share now (see ``LocateShare``)."""
    return holds_network_share(str(shared_fs_base_dir(paths.cache_root())), share_id_hex)


def holds_same_network_share(share: NetworkShare) -> bool:
    """Whether this node holds ``share``, a share that a peer asks for (``LocateShare``).

    The local key finds the candidate. The description that the node kept decides. A share
    with no description (made before the node kept one) is found by its key alone.
    """
    base_dir = str(shared_fs_base_dir(paths.cache_root()))
    key = share.local_key()
    if not holds_network_share(base_dir, key):
        return False
    try:
        record = load_share_domain(base_dir, key)
        if record is None:
            return True
        held = NetworkShare.from_request(celaut.ShareLocationRequest.FromString(record))
    except Exception as e:  # noqa: BLE001 - a damaged file is as no file
        log.LOGGER(f"[SHARES] the description of share {key[:12]} was not read: {e}")
        return True
    return same_share(held, share)


def network_share_ids(mounts_state: List[Dict[str, object]]) -> List[str]:
    """The network shares in a VM's mount state."""
    return [
        str(m["share_id_hex"]) for m in mounts_state or []
        if m.get("network") and m.get("share_id_hex")
    ]


def network_share_bytes(share_ids: List[str]) -> int:
    """This VM's part of the bytes its network shares hold.

    A network share has no owner, so no single member's storage is the whole of
    it. Each member is counted an equal part of it, from the users the share has
    now: the parts of the current members add up to the directory, so the host's
    disk ceiling sees it once, not once per member. The part changes when members
    join or leave, and the maintenance sweep re-derives it.

    Raises ``ShareStateUnreadable``: without the users there is no part to count.
    """
    base_dir = str(shared_fs_base_dir(paths.cache_root()))
    total = 0
    for sid in share_ids or []:
        users = max(share_users(base_dir, sid), 1)
        total += share_bytes(base_dir, [sid]) // users
    return total


def resolved_disk_bytes(vmachine_id: str) -> Optional[int]:
    """The disk of this instance with its shares: ``runtime_disk_bytes`` plus them.

    ``None`` for an instance that exports nothing and is a member of no network
    share, which is the ordinary case and
    the one that must cost nothing to ask about -- its recorded disk is already
    exactly its image.

    A share's directory grows after the launch resolved the instance's disk, and
    an image cannot: it is a fixed-size file. So this is the one figure that has
    to be re-derived rather than trusted, and it is re-derived from the two things
    that are true right now -- the disk of its image and the size of the
    directories. Keeping the instance's row on it is what makes the share count
    everywhere a row counts: in what the maintenance tick charges, in what the
    host's disk ceiling adds up (``host_limits.committed``), and in what the next
    launch is admitted against.

    ``None`` also when the state of a network share of the instance cannot be read
    (#966): the row keeps the last figure, so the instance is not counted the whole
    share, and it does not get the part that it paid for free.
    """
    state = load_runtime_state(vmachine_id) or {}
    exported = state.get("exported_shares") or []
    in_network = network_share_ids(state.get("virtiofs") or [])
    rootfs_path = state.get("rootfs_path")
    if not state:
        # A hibernated instance has no runtime state (issue #690): its launch spec says
        # which shares it holds, and its image is in the directory it kept.
        try:
            runtime_dir = paths.runtime_vm_dir(vmachine_id)
            held = launch_spec.spec_shares(runtime_dir)
            images = sorted(runtime_dir.glob("rootfs.*"))
        except Exception:
            return None
        exported = [m["share_id_hex"] for m in held if m.get("exported") and not m.get("external")]
        in_network = network_share_ids(held)
        rootfs_path = images[0] if images else None
    if not exported and not in_network:
        return None
    if not rootfs_path:
        return None
    rootfs_bytes = rootfs.runtime_disk_bytes("[shares]", Path(str(rootfs_path)))
    if not rootfs_bytes:
        return None
    try:
        network_bytes = network_share_bytes(in_network)
    except ShareStateUnreadable as e:
        log.LOGGER(f"[SHARES] the disk of {vmachine_id} stays as recorded: {e}")
        return None
    return (
        rootfs_bytes
        + share_bytes(str(shared_fs_base_dir(paths.cache_root())), exported)
        + network_bytes
    )


def stopped_daemons_report(vmachine_id: str, mounts_state: List[dict]) -> str:
    """What to say about the virtiofsd daemons of a starting VM that stopped, or ``""``.

    Each entry carries the end of the daemon's log, which is read now because the
    release of the shares removes it (#937).
    """
    reports = []
    for mount in mounts_state or []:
        pid = int(mount.get("pid") or 0)
        # A daemon is a child of this process, so one that stopped can be a zombie.
        if pid <= 0 or proc_state(pid) not in ("", "Z"):
            continue
        log_path = virtiofsd_log_path(
            str(shared_fs_base_dir(paths.cache_root())), mount["share_id_hex"], vmachine_id)
        reports.append(
            f"virtiofsd for the share at {mount.get('guest_path')} stopped. "
            f"Its log ({log_path}): {serial.tail_file(log_path, max_lines=10)}"
        )
    return " ".join(reports)


def require_daemons_running(vmachine_id: str, mounts_state: List[dict]) -> None:
    """Raise if a virtiofsd daemon of this starting VM stopped."""
    report = stopped_daemons_report(vmachine_id, mounts_state)
    if report:
        raise MicroVMError(report)
