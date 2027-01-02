"""VirtioFS backend for shared filesystems (parent -> child, and network shares).

The *semantics* of shared filesystems live in ``src/utils/shared_filesystems.py``
and their *authorization* in ``src/manager/shares.py``. This module is the
**backend**: it wires a virtio-fs mount for a microVM guest so a child instance
reaches a directory exported by the parent that launched it. It decides nothing
about who may reach what -- it is handed the shares that were already
authorized.

For each share (identified by ``shared_filesystems.share_id``) it provides:

1. **A daemon per guest.** virtiofsd exports the share's host directory over a
   Unix socket keyed by the share id *and* the VM. A virtiofsd serves exactly one
   vhost-user client: a second VM that connects to the same socket is queued by
   the kernel and never answered, so its hypervisor waits in the handshake and the
   guest never boots; and the daemon exits when its one client disconnects. So
   every VM that takes part in a share -- the exporting parent and each child that
   inherits it -- gets a daemon of its own, all of them exporting the one host
   directory (#480).
2. **A device per guest.** A ``--fs tag=<…>,socket=<…>`` device (cloud-hypervisor)
   or the same socket wired as ``vhost-user-fs`` (QEMU), so the guest can
   ``mount -t virtiofs <tag> <declared-path>``. A child that asked for
   ``access=ro`` mounts with ``-o ro``, and its daemon runs ``--readonly`` so the
   host refuses its writes too: a guest is root in its own VM and could remount
   the device read-write.
3. **Seeding.** The first time an export is materialized its directory is filled
   with what the exporter packaged at that path, so the mount does not hide the
   content the service shipped. A network share has no exporter: its first member
   seeds it, under the share's lock, so two members that start together cannot
   both seed it.
4. **Lifecycle by reservation.** A share's own state file records who is using it,
   written *before* the VM that will use it is built. Ownership lives there and
   not in the state of whichever VM happens to leave last, so neither of the two
   ways a share used to be lost can happen: a parent tearing down while its child
   is still starting, or a directory outliving everyone with nobody left to
   delete it.
5. **Security.** Each daemon is confined to its own directory (``--sandbox
   chroot`` by default): deny-by-default, no cross-share access.

VirtioFS is purely an implementation detail here; the service spec never mentions
it. The pure builders are unit-tested directly; this host cannot run microVMs, so
the spawn/teardown orchestration is dependency-injected and exercised with fakes.
"""
import json
import os
import shutil
import signal
import subprocess
import threading
import time
from pathlib import Path
from typing import Callable, Dict, Iterable, List, NamedTuple, Optional, Union

from src.utils.privileges import without_capabilities
from src.utils.shared_filesystems import ShareRef
from src.virtualizers.microvm import paths, share_images
from src.virtualizers.microvm.errors import MicroVMError, ShareStateUnreadable
from src.virtualizers.microvm.host import ensure_private_dir

# Guest metadata file injected into the rootfs: a JSON list of the virtiofs
# mounts the guest init should perform ({tag, path, ro}). Kept alongside the
# other guest-injected metadata.
GUEST_MOUNT_PLAN_PATH = "/.__nodo_virtiofs"

_STATE_LOCKS: Dict[str, threading.Lock] = {}
_LOCK_GUARD = threading.Lock()


class ShareGone(MicroVMError):
    """A guest is revived, and the share it mounts ended with its exporter.

    This failure is permanent. It is a ``MicroVMError``, so a launch does not change it
    into another error and the caller can know it."""


class SharedMount(NamedTuple):
    """One shared-filesystem mount a VM participates in."""
    share_id_hex: str    # identity of the share (see shared_filesystems.share_id)
    tag: str             # virtio-fs tag (CH --fs tag= / guest mount tag)
    readonly: bool       # mount read-only in this guest
    guest_path: str      # where the directory is mounted inside the guest
    host_dir: str        # the host directory backing the share
    exported: bool = False  # this VM is the share's exporter, not a guest of it
    external: bool = False  # the host directory is someone else's (rundev): never
                            # seeded, never deleted
    network: bool = False   # a network share (#268): no owner, seeded by its
                            # first member, removed with its last
    size: int = 0           # bytes of the share: its directory is the root of an image
                            # of that size (#970). 0 for a guest, which mounts the image
                            # of its exporter, and for an external directory


# --------------------------------------------------------------------------- #
# Pure helpers (no side effects) — directly unit-tested.
# --------------------------------------------------------------------------- #

def shared_fs_base_dir(cache: str) -> Path:
    """Host directory that backs every share on this node.

    A single location so the launcher (which materializes shares) and the killer
    (which releases them) always agree. ``cache`` is taken as an argument rather
    than read from config so callers that already hold a temporary root -- the
    tests, and any caller working off a copy -- can point the whole share tree
    somewhere else.
    """
    return Path(cache) / paths.FAMILY_DIR_NAME / "shared_fs"


def virtiofs_tag(share_id_hex: str) -> str:
    """Stable, short virtio-fs tag derived from the share id."""
    return f"vfs-{share_id_hex[:16]}"


def share_state_dir(base_dir: str, share_id_hex: str) -> Path:
    """Per-share host directory: holds the exported data + the share's state."""
    return Path(base_dir) / share_id_hex


def shared_dir(base_dir: str, share_id_hex: str) -> Path:
    """The host directory exported to the guests of a share."""
    return share_state_dir(base_dir, share_id_hex) / "shared"


def share_state_path(base_dir: str, share_id_hex: str) -> Path:
    return share_state_dir(base_dir, share_id_hex) / "share.json"


def share_domain_path(base_dir: str, share_id_hex: str) -> Path:
    """What a network share is (a serialized ``ShareLocationRequest``), beside its state."""
    return share_state_dir(base_dir, share_id_hex) / "domain.pb"


def virtiofs_socket_path(socket_dir: str, share_id_hex: str, vmachine_id: str) -> Path:
    """The socket of the virtiofsd that serves ``vmachine_id`` for this share.

    One per VM and share, since a virtiofsd answers a single client. Kept in the
    (short) control socket dir, and the ids shortened, to stay under the AF_UNIX
    SUN_LEN limit.
    """
    return Path(socket_dir) / f"vfs-{share_id_hex[:12]}-{vmachine_id[:12]}.sock"


def virtiofsd_log_path(base_dir: str, share_id_hex: str, vmachine_id: str) -> Path:
    """Log of the virtiofsd that serves ``vmachine_id`` for this share."""
    return share_state_dir(base_dir, share_id_hex) / f"virtiofsd-{vmachine_id[:12]}.log"


def mount_for(
    ref: ShareRef,
    base_dir: str,
    *,
    exported: bool,
    host_dir: Optional[str] = None,
    network: bool = False,
    read_only_image: bool = False,
) -> SharedMount:
    """The mount that realizes one authorized share for this VM.

    An exporter always mounts read-write, whatever the declaration asked for:
    writes have to land on the host directory its children will read. ``host_dir``
    overrides where the share lives, which is how a rundev sandbox hands over a
    directory of the developer's own. A member of a network share mounts it the
    way it declared. An instance whose image is read-only (``read_mode=ro``) mounts
    every share read-only, exporter included: it can see what the others write, and
    only an instance that is not read-only can write.
    """
    return SharedMount(
        share_id_hex=ref.share_id,
        tag=virtiofs_tag(ref.share_id),
        readonly=read_only_image or (False if exported else ref.readonly),
        guest_path=ref.path,
        host_dir=host_dir or str(shared_dir(base_dir, ref.share_id)),
        exported=exported,
        external=bool(host_dir),
        network=network,
        size=ref.size,
    )


def mount_from_record(record: dict) -> SharedMount:
    """The mount that a launch spec kept (the fields of :class:`SharedMount`).

    A spec of an older version also has ``ids``, the digests of a network share by
    algorithm. The node does not use them: the key is ignored.
    """
    return SharedMount(**{key: value for key, value in record.items() if key != "ids"})


def build_fs_device_arg(
    tag: str, socket_path: os.PathLike, *, num_queues: int = 1, queue_size: int = 1024
) -> str:
    """Value for cloud-hypervisor ``--fs`` (one virtio-fs device)."""
    return f"tag={tag},socket={socket_path},num_queues={num_queues},queue_size={queue_size}"


def build_virtiofsd_command(
    binary: str,
    socket_path: os.PathLike,
    export_dir: os.PathLike,
    *,
    sandbox: str = "chroot",
    cache: str = "auto",
    readonly: bool = False,
) -> List[str]:
    """Command line for the rust ``virtiofsd`` daemon exporting ``export_dir``.

    The daemon is confined to ``export_dir`` via ``--sandbox`` (deny-by-default).
    ``readonly`` starts it with ``--readonly``, for a guest that asked for
    ``access=ro``. The guest also mounts the device ``-o ro``, but that is the
    guest's own choice: it is root in its VM and can remount it read-write, so the
    daemon is what actually keeps it from writing. Each guest has a daemon of its
    own, so making one read-only takes nothing from the others.
    """
    command = [
        binary,
        "--socket-path", str(socket_path),
        "--shared-dir", str(export_dir),
        "--sandbox", sandbox,
        "--cache", cache,
    ]
    if readonly:
        command.append("--readonly")
    return command


def build_guest_mount_plan(mounts: List[SharedMount]) -> str:
    """JSON the guest init consumes to mount each shared filesystem."""
    return json.dumps(
        [
            {"tag": m.tag, "path": m.guest_path, "ro": m.readonly}
            for m in mounts
        ],
        sort_keys=True,
    )


# --------------------------------------------------------------------------- #
# Share state: who is using a share, recorded in the share's own file.
# --------------------------------------------------------------------------- #

def _lock_for(path: Path) -> threading.Lock:
    key = str(path)
    with _LOCK_GUARD:
        if key not in _STATE_LOCKS:
            _STATE_LOCKS[key] = threading.Lock()
        return _STATE_LOCKS[key]


def read_share_state(base_dir: str, share_id_hex: str) -> Optional[dict]:
    """The state of a share, or None if the share has no state file.

    Raises ``ShareStateUnreadable`` if the file is there and the node cannot read or parse
    it. Use this where "no state" and "cannot tell" must not be the same answer, which is
    everywhere that can write or remove something."""
    path = share_state_path(base_dir, share_id_hex)
    try:
        with open(path, "r", encoding="utf-8") as f:
            state = json.load(f)
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as e:
        raise ShareStateUnreadable(f"cannot read the state of share {share_id_hex}: {e}") from e
    if not isinstance(state, dict):
        raise ShareStateUnreadable(f"the state of share {share_id_hex} is not valid")
    return state


def load_share_state(base_dir: str, share_id_hex: str) -> Optional[dict]:
    """:func:`read_share_state`, with None also for a state that cannot be read."""
    try:
        return read_share_state(base_dir, share_id_hex)
    except ShareStateUnreadable:
        return None


def _save_share_state(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, sort_keys=True)
        f.flush()
        # On the disk before the rename, and the rename too: after a power cut the file
        # holds the old state or the new one, never nothing (#966).
        os.fsync(f.fileno())
    tmp.replace(path)
    directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def load_share_domain(base_dir: str, share_id_hex: str) -> Optional[bytes]:
    """The bytes that describe the network share, or None if the node did not keep them."""
    try:
        return share_domain_path(base_dir, share_id_hex).read_bytes()
    except FileNotFoundError:
        return None


def _keep_share_domain(path: Path, record: Callable[[], Union[bytes, Iterable[bytes]]]) -> None:
    """Write ``record()`` (bytes, or pieces of them) to ``path`` if the file is not there."""
    if path.is_file():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    data = record()
    with open(tmp, "wb") as f:
        f.writelines([data] if isinstance(data, bytes) else data)
    tmp.replace(path)


def reserve_share(
    base_dir: str, mount: SharedMount, vmachine_id: str
) -> dict:
    """Record that ``vmachine_id`` is using this share, and return its state.

    Called while the VM is still being built, before its hypervisor process
    exists. That is the point: a child that reserved its share cannot have the
    directory pulled out from under it by a parent that tears down in the
    meantime, which is what happened while the reference count was derived from
    the live VMs -- a starting child was in none of them yet.
    """
    path = share_state_path(base_dir, mount.share_id_hex)
    with _lock_for(path):
        return _reserve_locked(path, base_dir, mount, vmachine_id)


def _reserve_locked(
    path: Path, base_dir: str, mount: SharedMount, vmachine_id: str,
    record: Optional[Callable[[], bytes]] = None,
) -> dict:
    """:func:`reserve_share` for a caller that already holds the share's lock.

    ``record`` gives the description of a network share. It is kept when the first member
    joins, or when a member joins a share that has none.

    Raises ``ShareStateUnreadable``, and writes nothing, if the state cannot be read: a
    new state over it would lose the owner and the users."""
    stored = read_share_state(base_dir, mount.share_id_hex)
    if mount.network and record:
        _keep_share_domain(share_domain_path(base_dir, mount.share_id_hex), record)
    state = stored or {
        "share_id_hex": mount.share_id_hex,
        "users": [],
        "external": mount.external,
        "host_dir": mount.host_dir,
    }
    users = [u for u in state.get("users") or [] if u != vmachine_id]
    users.append(vmachine_id)
    state["users"] = users
    if mount.exported:
        state["owner"] = vmachine_id
    if mount.network:
        state["network"] = True
    # For a member that declares no size: the oldest share of its name, and its size.
    state.setdefault("created", time.time())
    if mount.size:
        state["size"] = mount.size
    _save_share_state(path, state)
    return state


def holds_network_share(base_dir: str, share_id_hex: str) -> bool:
    """Whether this node holds the network share ``share_id_hex`` now.

    Held means a state file that marks it as a network share and lists at least
    one user. A parent share is never reported: its id is the parent's business,
    and no instance on another node can join it.

    A state that cannot be read is "held" (#966): the directory is here, and "not held"
    lets another node create a second, empty share. A join of it here fails.
    """
    try:
        state = read_share_state(base_dir, share_id_hex) or {}
    except ShareStateUnreadable:
        return True
    return bool(state.get("network")) and bool(state.get("users"))


def unreadable_share_dirs(base_dir: str) -> List[str]:
    """The directories of the shares whose state is there and cannot be read (#966)."""
    try:
        entries = sorted(Path(base_dir).iterdir())
    except FileNotFoundError:
        return []
    found = []
    for entry in entries:
        try:
            read_share_state(base_dir, entry.name)
        except ShareStateUnreadable:
            if entry.is_dir():
                found.append(str(entry))
    return found


def release_share(base_dir: str, share_id_hex: str, vmachine_id: str) -> dict:
    """Drop ``vmachine_id`` from a share's users and say whether the share is over.

    Returns the state with a ``spent`` flag: true when the share has to be taken
    down, which happens on either of two events.

    **Its exporter left.** A share is part of the instance that created it: its
    directory is that instance's storage, seeded from its own image, counted in
    its disk and charged to it. Nothing is left to hold it up or pay for it once
    that instance is gone, so it goes with it -- children that were guests of it
    lose the directory, which is the whole of what being a guest means.

    **Or its last user left.** The exporter may have gone first, in which case
    what remains is a directory nobody owns; it is removed when the last VM
    holding it departs so nothing outlives everyone.

    The daemon that served ``vmachine_id`` is taken out of the state and returned
    as ``released``: it served that VM alone, so it goes with it either way. When
    the share is spent, ``daemons`` still lists the ones serving the guests that
    remain, which go too.

    A state that cannot be read does not say who uses the share: it is not spent, the
    files stay as they are, and ``unreadable`` has the reason.
    """
    path = share_state_path(base_dir, share_id_hex)
    with _lock_for(path):
        try:
            state = read_share_state(base_dir, share_id_hex) or {"users": []}
        except ShareStateUnreadable as e:
            return {"released": None, "spent": False, "unreadable": str(e)}
        users = [u for u in state.get("users") or [] if u != vmachine_id]
        state["users"] = users
        daemons = dict(state.get("daemons") or {})
        state["released"] = daemons.pop(vmachine_id, None)
        state["daemons"] = daemons
        state["spent"] = (state.get("owner") == vmachine_id) or not users
        if state["spent"]:
            try:
                path.unlink(missing_ok=True)
                share_domain_path(base_dir, share_id_hex).unlink(missing_ok=True)
            except OSError:
                pass
        else:
            _save_share_state(
                path, {k: v for k, v in state.items() if k not in ("released", "spent")}
            )
        return state


# --------------------------------------------------------------------------- #
# Orchestration (side effects) — dependency-injected for testability.
# --------------------------------------------------------------------------- #

def _default_pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _default_spawn(command: List[str], log_path: Path) -> int:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with open(log_path, "ab") as logf:
        args, _ = without_capabilities(command)
        proc = subprocess.Popen(args, stdout=logf, stderr=logf)
    return proc.pid


def ensure_share_backend(
    mount: SharedMount,
    vmachine_id: str,
    *,
    base_dir: str,
    socket_dir: str,
    virtiofsd_binary: str,
    sandbox: str = "chroot",
    spawn_fn: Callable[[List[str], Path], int] = _default_spawn,
    pid_alive_fn: Callable[[int], bool] = _default_pid_alive,
    seed_fn: Optional[Callable[[SharedMount, Path], None]] = None,
    logger_fn: Callable[[str], None] = lambda _m: None,
    keep: bool = False,
    record: Optional[Callable[[], bytes]] = None,
    kill_fn: Callable[[int], None] = lambda pid: os.kill(pid, signal.SIGTERM),
    mount_fn: Callable[[str, str], None] = share_images.mount,
) -> Dict[str, object]:
    """Reserve ``mount``'s share for this VM, start the daemon that serves it, and
    return the state needed to attach the guest and, later, release it.

    Every VM gets a daemon of its own for each share it takes part in -- a
    virtiofsd answers one client -- and all of them export the same host
    directory. Idempotent for the same VM: its daemon, alive with its socket
    present, is reused.

    ``seed_fn(mount, dest)`` fills the share the first time an export
    is materialized: ``dest`` is the image of a share with a size, else the
    directory. It runs before the daemon binds, only for the exporter -- or,
    for a network share, for the member that materializes it first -- and never
    for a directory the node does not own (a rundev sandbox's).

    ``mount_fn(base_dir, share_id)`` mounts the image of a share that has one, also
    for a guest and for a wake, before anything reads the directory.

    For a network share, the check for a first materialization, the seed and the
    reservation run under the share's lock. Two members that start together would
    otherwise both see no directory and both seed it, and a member that starts
    while the last one stops could reserve a directory that is then removed.
    ``record`` gives the description of a network share (``_reserve_locked``).
    """
    sid = mount.share_id_hex
    export_dir = Path(mount.host_dir)
    socket_path = virtiofs_socket_path(socket_dir, sid, vmachine_id)
    path = share_state_path(base_dir, sid)

    image = share_images.image_path(base_dir, sid)
    sized = bool(mount.size) and not mount.external

    def materialize() -> bool:
        """Make the directory, and say whether the share has no content yet."""
        first = not (image if sized else export_dir).exists()
        export_dir.mkdir(parents=True, exist_ok=True)
        if not mount.external:
            os.chmod(share_state_dir(base_dir, sid), 0o700)
            if not image.exists():  # The root of a mounted image has its own mode.
                os.chmod(export_dir, 0o700)
        return first

    def seed() -> None:
        seed_fn(mount, image if sized else export_dir)

    def mount_image() -> None:
        if not mount.external and image.exists():
            mount_fn(base_dir, sid)

    ensure_private_dir(socket_dir)
    if keep and not mount.exported and not mount.network:
        # A guest that wakes (issue #690). Its share must still have its exporter,
        # running or hibernated: if the exporter was stopped, the share ended with
        # it, and recreating it would give the guest an empty directory that no one
        # pays for. Checked and reserved under the share's lock, so the exporter
        # cannot end it in between.
        with _lock_for(path):
            if mount.external:
                # A directory of the developer (rundev): no exporter reserves it, so
                # its state has no owner and cannot say that the share ended. The
                # directory must be there: the node does not make an empty one.
                if not export_dir.is_dir():
                    raise MicroVMError(
                        f"the developer directory {export_dir} of share {sid} is not "
                        f"there; vm={vmachine_id} cannot mount it")
            elif not (read_share_state(base_dir, sid) or {}).get("owner"):
                raise ShareGone(
                    f"share {sid} ended with its exporter; vm={vmachine_id} cannot mount it again"
                )
            materialize()
            mount_image()
            state = _reserve_locked(path, base_dir, mount, vmachine_id)
    elif mount.network:
        with _lock_for(path):
            # Before the seed: a seed that fails removes the directory of the share.
            read_share_state(base_dir, sid)
            if materialize() and not mount.external and seed_fn:
                logger_fn(
                    f"[virtiofs] share={sid} first member; seeding from its packaged "
                    f"{mount.guest_path}"
                )
                try:
                    seed()
                except Exception:
                    # A half-seeded directory would be taken as seeded by the next
                    # member. Remove it so the next one seeds it again.
                    shutil.rmtree(share_state_dir(base_dir, sid), ignore_errors=True)
                    raise
            mount_image()
            state = _reserve_locked(path, base_dir, mount, vmachine_id, record)
    else:
        first_materialization = materialize()
        if first_materialization and mount.exported and not mount.external and seed_fn:
            logger_fn(f"[virtiofs] share={sid} seeding from packaged {mount.guest_path}")
            seed()
        mount_image()
        state = reserve_share(base_dir, mount, vmachine_id)
    attached = {
        "share_id_hex": sid,
        "tag": mount.tag,
        "socket": str(socket_path),
        "host_dir": str(export_dir),
        "readonly": mount.readonly,
        "guest_path": mount.guest_path,
        "external": mount.external,
        "network": mount.network,
        "exported": mount.exported,
        "size": mount.size or int(state.get("size") or 0),
    }

    # This VM's daemon, if it is already running (the same VM ensured twice).
    mine = (state.get("daemons") or {}).get(vmachine_id) or {}
    pid = int(mine.get("pid") or 0)
    if pid and pid_alive_fn(pid) and socket_path.exists():
        logger_fn(f"[virtiofs] share={sid} vm={vmachine_id} reusing its daemon pid={pid}")
        return {**attached, "pid": pid}

    # Stale socket from a dead daemon would block bind — clear it.
    try:
        socket_path.unlink(missing_ok=True)
    except OSError:
        pass

    command = build_virtiofsd_command(
        virtiofsd_binary, socket_path, export_dir, sandbox=sandbox, readonly=mount.readonly
    )
    log_path = virtiofsd_log_path(base_dir, sid, vmachine_id)
    logger_fn(f"[virtiofs] share={sid} vm={vmachine_id} starting daemon: {' '.join(command)}")
    try:
        pid = spawn_fn(command, log_path)
    except Exception:
        # Reserved above but never served: give the reservation back, since the
        # caller gets no state for this share to release later. A revive (``keep``)
        # does not: the instance is hibernated still and holds the share.
        if not keep:
            release_share(base_dir, sid, vmachine_id)
        raise

    with _lock_for(path):
        try:
            stored = read_share_state(base_dir, sid) or state
        except ShareStateUnreadable:
            # The caller gets no record of this daemon, so it stops here.
            _stop_daemon(sid, {"pid": pid, "socket": str(socket_path)},
                         f"vm={vmachine_id}", kill_fn, logger_fn)
            raise
        daemons = dict(stored.get("daemons") or {})
        daemons[vmachine_id] = {"pid": pid, "socket": str(socket_path)}
        stored["daemons"] = daemons
        _save_share_state(path, stored)
    return {**attached, "pid": pid}


def attach_virtiofs_backends(
    mounts: List[SharedMount],
    vmachine_id: str,
    *,
    base_dir: str,
    socket_dir: str,
    virtiofsd_binary: str,
    sandbox: str = "chroot",
    spawn_fn: Callable[[List[str], Path], int] = _default_spawn,
    pid_alive_fn: Callable[[int], bool] = _default_pid_alive,
    seed_fn: Optional[Callable[[SharedMount, Path], None]] = None,
    logger_fn: Callable[[str], None] = lambda _m: None,
    kill_fn: Callable[[int], None] = lambda pid: os.kill(pid, signal.SIGTERM),
    keep: bool = False,
    records: Optional[Dict[str, Callable[[], bytes]]] = None,
    mount_fn: Callable[[str, str], None] = share_images.mount,
):
    """Ensure every shared filesystem in ``mounts`` has a running backend.

    ``keep`` is for a revive: if a share fails, the ones already up only stop their
    daemons, and no share or reservation is removed (issue #690). ``records`` gives the
    description of each network share by its id (``ensure_share_backend``).

    Returns ``(fs_device_args, mounts_state)``:
      * ``fs_device_args``: flat argv to splice into the cloud-hypervisor command
        (``["--fs", "<arg>", "<arg>", …]``): one ``--fs`` followed by one value per
        share. cloud-hypervisor declares ``--fs <fs>...`` as a single option taking
        several values and refuses it repeated ("cannot be used multiple times"), so a
        guest with two shares cannot be started with ``--fs a --fs b``.
      * ``mounts_state``: JSON-serializable list persisted in the VM runtime
        state, which is what its teardown later releases.

    A VM with no shared filesystems yields empty lists — a complete no-op for
    ordinary services.

    If one share fails, the ones already brought up for this VM are released
    before the error propagates: the caller never got their state, so nothing
    else would give back their reservations or stop their daemons.
    """
    fs_device_values: List[str] = []
    mounts_state: List[Dict[str, object]] = []
    try:
        for mount in mounts:
            backend = ensure_share_backend(
                mount,
                vmachine_id,
                base_dir=base_dir,
                socket_dir=socket_dir,
                virtiofsd_binary=virtiofsd_binary,
                sandbox=sandbox,
                spawn_fn=spawn_fn,
                pid_alive_fn=pid_alive_fn,
                seed_fn=seed_fn,
                logger_fn=logger_fn,
                keep=keep,
                record=(records or {}).get(mount.share_id_hex),
                kill_fn=kill_fn,
                mount_fn=mount_fn,
            )
            fs_device_values.append(build_fs_device_arg(mount.tag, backend["socket"]))
            mounts_state.append(backend)
    except Exception:
        (hibernate_virtiofs_for_vm if keep else teardown_virtiofs_for_vm)(
            vmachine_id, mounts_state, base_dir=base_dir, kill_fn=kill_fn, logger_fn=logger_fn,
        )
        raise
    fs_device_args = ["--fs", *fs_device_values] if fs_device_values else []
    return fs_device_args, mounts_state


def _stop_daemon(sid: str, daemon: Optional[dict], whose: str,
                 kill_fn: Callable[[int], None], logger_fn: Callable[[str], None]) -> None:
    """Stop one virtiofsd and remove its socket files."""
    pid = int((daemon or {}).get("pid") or 0)
    socket_path = (daemon or {}).get("socket")
    if pid > 0:
        try:
            kill_fn(pid)
            logger_fn(f"[virtiofs] share={sid} {whose} daemon pid={pid} stopped.")
        except ProcessLookupError:
            logger_fn(f"[virtiofs] share={sid} {whose} daemon pid={pid} already gone.")
        except Exception as e:  # noqa: BLE001 - best-effort cleanup
            logger_fn(f"[virtiofs] share={sid} error stopping {whose} daemon pid={pid}: {e}")
    if socket_path:
        # virtiofsd keeps a `<socket>.pid` lock file beside its socket and leaves
        # it behind; with a daemon per guest, one would pile up per launch.
        for leftover in (Path(socket_path), Path(f"{socket_path}.pid")):
            try:
                leftover.unlink(missing_ok=True)
            except OSError as e:
                logger_fn(f"[virtiofs] share={sid} error removing {leftover}: {e}")


def hibernate_virtiofs_for_vm(
    vmachine_id: str,
    mounts_state: List[dict],
    *,
    base_dir: str,
    kill_fn: Callable[[int], None] = lambda pid: os.kill(pid, signal.SIGTERM),
    logger_fn: Callable[[str], None] = lambda _m: None,
) -> None:
    """Release what a hibernated VM runs, and keep what it holds (issue #690).

    Only the daemon that served this VM stops. Its reservation stays in the share's
    users, the share is never marked as spent and its directory is never removed, also
    for the exporter and for the last member of a network share: the guests keep their
    access, and a hibernated member still counts in the part of the share that each
    member pays. The share goes when the instance is really stopped
    (:func:`teardown_virtiofs_for_vm`).
    """
    for mount in mounts_state or []:
        sid = mount.get("share_id_hex")
        if not sid:
            continue
        path = share_state_path(base_dir, sid)
        with _lock_for(path):
            state = load_share_state(base_dir, sid)
            own = None
            if state is not None:
                daemons = dict(state.get("daemons") or {})
                own = daemons.pop(vmachine_id, None)
                state["daemons"] = daemons
                _save_share_state(path, state)
        if own is None:
            own = {"pid": mount.get("pid"), "socket": mount.get("socket")}
        _stop_daemon(sid, own, f"vm={vmachine_id}", kill_fn, logger_fn)
        logger_fn(f"[virtiofs] share={sid} kept for the hibernated vm={vmachine_id}.")


def teardown_virtiofs_for_vm(
    vmachine_id: str,
    mounts_state: List[dict],
    *,
    base_dir: str,
    kill_fn: Callable[[int], None] = lambda pid: os.kill(pid, signal.SIGTERM),
    logger_fn: Callable[[str], None] = lambda _m: None,
    umount_fn: Callable[[str, str], None] = share_images.umount,
) -> None:
    """Release the shares a VM used, taking down the ones that are over.

    The daemon that served this VM goes with it in every case: it served no one
    else. Beyond that, the share's own state decides, and a share ends when its
    **exporter** leaves -- it is part of that instance's storage, so nothing is
    left to hold it or pay for it -- or, if the exporter is already gone, when its
    last user does. Ending it stops the daemons of the guests that remain, which
    lose the directory. A directory the node does not own (a rundev sandbox's) is
    released but never deleted. A share whose state cannot be read is kept as it is:
    only the daemon of this VM stops.
    """
    def stop(sid: str, daemon: Optional[dict], whose: str) -> None:
        _stop_daemon(sid, daemon, whose, kill_fn, logger_fn)

    for mount in mounts_state or []:
        sid = mount.get("share_id_hex")
        if not sid:
            continue
        state = release_share(base_dir, sid, vmachine_id)

        # This VM's own daemon. The mount's record covers a share whose state file
        # is gone.
        own = state.get("released")
        if own is None:
            own = {"pid": mount.get("pid"), "socket": mount.get("socket")}
        stop(sid, own, f"vm={vmachine_id}")

        if state.get("unreadable"):
            logger_fn(
                f"[virtiofs] share={sid} {state['unreadable']}. The node keeps "
                f"{share_state_dir(base_dir, sid)}; remove it by hand."
            )
            continue
        if not state.get("spent"):
            logger_fn(
                f"[virtiofs] share={sid} still used by "
                f"{len(state.get('users') or [])} VM(s); keeping it."
            )
            continue
        if state.get("users"):
            logger_fn(
                f"[virtiofs] share={sid} exporter left; taking it down with "
                f"{len(state['users'])} guest(s) still running, which lose the directory."
            )
        for other, daemon in (state.get("daemons") or {}).items():
            stop(sid, daemon, f"vm={other}")

        if state.get("external") or mount.get("external"):
            logger_fn(f"[virtiofs] share={sid} released; external directory kept.")
            continue
        disk_dir = share_state_dir(base_dir, sid)
        # Under the share's lock, and only if nobody reserved it again after it was
        # spent: a network share can get a new member at any time, and that member
        # must not lose the directory it just reserved.
        with _lock_for(share_state_path(base_dir, sid)):
            try:
                users = (read_share_state(base_dir, sid) or {}).get("users")
            except ShareStateUnreadable as e:
                logger_fn(f"[virtiofs] share={sid} {e}. The node keeps {disk_dir}.")
                continue
            if users:
                logger_fn(
                    f"[virtiofs] share={sid} reserved again before its removal; keeping it."
                )
                continue
            if share_images.image_path(base_dir, sid).exists():
                try:
                    umount_fn(base_dir, sid)
                except share_images.ShareMountUnavailable as e:
                    logger_fn(f"[virtiofs] share={sid} {e}. The node keeps {disk_dir}.")
                    continue
            try:
                shutil.rmtree(disk_dir, ignore_errors=False)
                logger_fn(f"[virtiofs] share={sid} directory removed ({disk_dir}).")
            except FileNotFoundError:
                pass
            except OSError as e:
                logger_fn(f"[virtiofs] share={sid} error removing directory {disk_dir}: {e}")


def share_users(base_dir: str, share_id_hex: str) -> int:
    """How many VMs use the share now, from its state file (0 if it has none).

    Raises ``ShareStateUnreadable``: the part of a member is not known then."""
    return len((read_share_state(base_dir, share_id_hex) or {}).get("users") or [])
