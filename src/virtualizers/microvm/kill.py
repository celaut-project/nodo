"""Tear down one microVM and everything the host is holding on its behalf.

One implementation for the whole family. It was two -- ``ch/kill.py`` and
``qemu/kill.py``, identical but for the log prefix, the socket's filename and
which module's process matcher was called -- and the copy is what made a QEMU
guest torn down by CH's teardown leave the emulator running with its socket
behind (#295).

Everything this touches is recorded in the VM's runtime state, so the sequence
does not depend on which hypervisor booted it: signal the process (only after
confirming the PID is still that process), drop the firewall rules by this VM's
comment prefix, delete the tap and
the neighbour entry, remove the cgroup, unlink the control socket,
remove the runtime directory, release the virtiofs shares, and only then delete
the state file -- last, so an interrupted teardown is still visible to the
janitor rather than becoming an invisible directory holding a rootfs image.

The hypervisor goes first, and nothing else goes until it is confirmed gone (#949):
a guest that runs keeps its firewall rules, its tap and its state.

Never raises: a teardown that gave up halfway on the first error it met would
leak everything after that point. Each step logs its own failure and the next one
runs.
"""
import os
import shutil
import signal
import subprocess
import time
from pathlib import Path
from typing import List, Optional

from src.utils import dead_instances, notice
from src.utils import logger as log
from src.virtualizers.microvm import launch_spec, network, paths
from src.virtualizers.microvm.cgroups import remove_vm_cgroup
from src.virtualizers.microvm.host import run
from src.virtualizers.microvm.hypervisor import Hypervisor
from src.virtualizers.microvm.process import pid_matches
from src.virtualizers.microvm.runtime_state import (
    delete_runtime_state,
    load_runtime_state,
    recorded_process_name,
)
from src.virtualizers.microvm.virtiofs import (
    shared_fs_base_dir,
    hibernate_virtiofs_for_vm,
    teardown_virtiofs_for_vm,
)


def _runtime_dir(vmachine_id: str) -> Optional[Path]:
    try:
        return paths.runtime_vm_dir(vmachine_id)
    except Exception:
        return None


# How long a signalled hypervisor has to leave before the node says it did not stop.
STOP_TIMEOUT_S = 10.0
TERMINATE_GRACE_S = 0.5


def stop_child(process: Optional[subprocess.Popen], log_prefix: str) -> bool:
    """Stop the hypervisor that a launch started. True if it is confirmed gone.

    For the failure path of a launch, before anything that protects the host from the
    guest is removed. Never raises.
    """
    if process is None or process.poll() is not None:
        return True
    for stop, timeout_s in ((process.terminate, TERMINATE_GRACE_S), (process.kill, STOP_TIMEOUT_S)):
        try:
            log.LOGGER(f"{log_prefix} {stop.__name__} hypervisor process pid={process.pid}")
            stop()
            process.wait(timeout=timeout_s)
            return True
        except Exception as e:
            log.LOGGER(f"{log_prefix} hypervisor pid={process.pid} did not stop: {e}")
    return process.poll() is not None


def _kill_pid(hypervisor: Hypervisor, vmachine_id: str, pid: int, process_name: str) -> bool:
    """SIGKILL the hypervisor of this VM. True if it is confirmed gone."""
    if pid <= 0:
        return True
    if not pid_matches(pid=pid, process_name=process_name):
        log.LOGGER(hypervisor.log(
            vmachine_id,
            f"skip SIGKILL for pid={pid}: process is missing or no longer matches this VM",
        ))
        return True
    try:
        os.kill(pid, signal.SIGKILL)
        log.LOGGER(hypervisor.log(vmachine_id, f"SIGKILL sent to pid={pid}"))
    except ProcessLookupError:
        log.LOGGER(hypervisor.log(vmachine_id, f"pid already dead: {pid}"))
        return True
    except Exception as e:
        log.LOGGER(hypervisor.log(vmachine_id, f"failed to kill pid={pid}: {e}"))
        return False
    # The signal is not the end of the process. A zombie has no cmdline, so no match.
    deadline = time.monotonic() + STOP_TIMEOUT_S
    while pid_matches(pid=pid, process_name=process_name):
        if time.monotonic() >= deadline:
            log.LOGGER(hypervisor.log(vmachine_id, f"pid={pid} is still there after SIGKILL"))
            return False
        time.sleep(0.05)
    return True


def _cleanup_vm_firewall_rules(hypervisor: Hypervisor, vmachine_id: str) -> None:
    """Delete every rule nodo wrote for this VM, by its comment prefix."""
    try:
        from src.virtualizers.firewall import remove_vm_rules

        removed = remove_vm_rules(vmachine_id=vmachine_id)
        if removed:
            log.LOGGER(hypervisor.log(vmachine_id, f"removed {removed} firewall rule(s)"))
    except Exception as e:
        log.LOGGER(hypervisor.log(vmachine_id, f"error removing firewall rules: {e}"))


def _cleanup_tap(hypervisor: Hypervisor, vmachine_id: str, tap_name: Optional[str]) -> None:
    if not tap_name:
        return
    try:
        run(["ip", "link", "del", str(tap_name)])
        log.LOGGER(hypervisor.log(vmachine_id, f"cleanup tap attempted: {tap_name}"))
    except Exception as e:
        log.LOGGER(hypervisor.log(vmachine_id, f"error cleaning tap {tap_name}: {e}"))


def _cleanup_neighbor(hypervisor: Hypervisor, vmachine_id: str, vm_ip: Optional[str]) -> None:
    if not vm_ip:
        return
    try:
        network.release_neighbor(str(vm_ip))
    except Exception as e:
        log.LOGGER(hypervisor.log(vmachine_id, f"error removing the neighbour entry of {vm_ip}: {e}"))


def kill(hypervisor: Hypervisor, vmachine_id: str, archive: bool = False,
         keep_disk: bool = False) -> bool:
    """Tear down one microVM. If ``archive`` is true, save its logs first.

    False if the hypervisor could not be stopped. Then nothing is removed, so that the
    guest stays isolated and a later call can try again.

    Only an instance with a row in the database sets ``archive``. An orphan guest
    has no row, so nobody can read its archive.

    ``keep_disk`` stops the guest and gives back everything the host held for it --
    process, firewall rules, tap, cgroup, socket, shares -- but leaves the runtime
    directory, and the rootfs image in it, where it is (issue #594: a suspended
    instance is started again from that disk). Its state file goes, since it
    describes a process that no longer exists: left behind it would read as a dead
    guest to the janitor. Only an instance with a row, suspended, may ask for this:
    the directory is then not an orphan, and ``nodo prune`` knows to leave it. The logs
    of the run that ended are moved to ``<log>.1``, so that the next boot does not
    write over what made it fail; they are archived with the rest when it dies.
    """
    state = load_runtime_state(vmachine_id) or {}
    pid = int(state.get("pid") or 0)
    tap_name = str(state.get("tap") or "")
    cleanup_rules: List[List[str]] = state.get("cleanup_rules") or []
    cgroup_path = str(state.get("cgroup_path") or "")
    runtime_dir = _runtime_dir(vmachine_id)
    control_socket = str(state.get("control_socket") or "").strip()
    process_name = recorded_process_name(state) or hypervisor.process_name(vmachine_id)

    log.LOGGER(hypervisor.log(vmachine_id, "event=kill requested"))
    if not _kill_pid(
        hypervisor=hypervisor, vmachine_id=vmachine_id, pid=pid, process_name=process_name
    ):
        log.LOGGER(hypervisor.log(vmachine_id, "event=kill failed reason=guest_still_runs"))
        return False
    # Two paths on purpose. cleanup_rules is what pre-nftables versions recorded
    # and is empty for anything this version launched; the prefix sweep is what
    # removes the rules by the comment they carry, so a teardown cannot leave an
    # orphan DNAT behind because the recorded command no longer matches.
    network.replay_legacy_cleanup_rules(
        cleanup_rules, log_prefix=hypervisor.prefix(vmachine_id)
    )
    _cleanup_vm_firewall_rules(hypervisor=hypervisor, vmachine_id=vmachine_id)
    _cleanup_tap(hypervisor=hypervisor, vmachine_id=vmachine_id, tap_name=tap_name)
    _cleanup_neighbor(hypervisor=hypervisor, vmachine_id=vmachine_id, vm_ip=state.get("ip"))
    remove_vm_cgroup(vmachine_id=vmachine_id, cgroup_path=cgroup_path)

    # The control socket lives in the short, flat socket directory rather than in
    # the runtime dir (an AF_UNIX path cannot hold the full id under CACHE), so
    # removing the runtime dir does not take it with it: unlink it explicitly. The
    # recorded path wins; the derived one covers a state file written before the
    # socket existed.
    socket_path = Path(control_socket) if control_socket else hypervisor.control_socket(vmachine_id)
    try:
        socket_path.unlink(missing_ok=True)
        log.LOGGER(hypervisor.log(vmachine_id, f"event=cleanup control_socket_removed={socket_path}"))
    except Exception as e:
        log.LOGGER(hypervisor.log(vmachine_id, f"failed removing control socket {socket_path}: {e}"))

    # The notice socket (#645) is in the same directory, for the same reason.
    notice.remove_socket(vmachine_id)

    # The guest process is dead here, so its logs are complete. Save them before the
    # runtime directory goes: it holds the only copy. A suspended instance has no state
    # file any more, and its logs are found by their names in the directory it kept.
    if archive and not keep_disk:
        archived = state
        if not archived and runtime_dir and runtime_dir.exists():
            archived = dead_instances.logs_left_in(runtime_dir)
        dead_instances.archive_runtime(vmachine_id, archived)
    if keep_disk:
        dead_instances.keep_previous_logs(state)

    # The shares of the instance. A hibernated one has no runtime state: its launch spec,
    # in the directory that a stop is about to remove, is what says what it holds.
    virtiofs_mounts = state.get("virtiofs") or []
    if not virtiofs_mounts and runtime_dir:
        virtiofs_mounts = launch_spec.spec_shares(runtime_dir)
    # A share is kept for a revive only if the spec can bring it back. A spec written
    # before #690 has no shares and is not revivable: its shares end as they always did,
    # or nothing would release them when the instance is stopped later.
    spec = launch_spec.read(runtime_dir) if (keep_disk and runtime_dir) else None
    keep_shares = bool(spec and spec.revivable)

    try:
        if runtime_dir and runtime_dir.exists() and not keep_disk:
            shutil.rmtree(runtime_dir, ignore_errors=True)
            log.LOGGER(hypervisor.log(vmachine_id, f"event=cleanup runtime_dir_removed={runtime_dir}"))
    except Exception as e:
        log.LOGGER(hypervisor.log(vmachine_id, f"failed removing runtime directory: {e}"))

    # Release the shared filesystems this VM used. With ``keep_disk`` the instance is
    # hibernated or suspended and will be revived: only its daemons stop, and the share
    # stays with its reservation (issue #690). Otherwise the state of each share
    # decides if the share ends: it ends when its exporter leaves, also if guests
    # still use it, or when its last user leaves. When a share ends, its daemon
    # stops and its directory is removed. A guest that leaves while the exporter
    # runs changes nothing.
    if virtiofs_mounts:
        try:
            (hibernate_virtiofs_for_vm if keep_shares else teardown_virtiofs_for_vm)(
                vmachine_id=vmachine_id,
                mounts_state=virtiofs_mounts,
                base_dir=str(shared_fs_base_dir(paths.cache_root())),
                logger_fn=log.LOGGER,
            )
        except Exception as e:
            log.LOGGER(hypervisor.log(vmachine_id, f"virtiofs teardown error: {e}"))

    delete_runtime_state(vmachine_id)
    log.LOGGER(hypervisor.log(vmachine_id, "event=cleanup runtime_state_removed"))
    log.LOGGER(hypervisor.log(vmachine_id, "event=kill completed"))

    return True
