"""QEMU (TCG) execution backend: run a service whose architecture differs from
the host, under software emulation.

This is the emulated sibling of :mod:`src.virtualizers.ch.execute`. Cloud
Hypervisor boots a service as a microVM under KVM, which can only run a guest of
the host's own architecture. When a request targets a foreign arch (the driving
case: an ``arm64`` service on an ``x86_64`` node), there is no KVM path -- so this
backend boots the same rootfs/kernel/initramfs under ``qemu-system-<arch>`` with
``-accel tcg``.

What is here is only what is QEMU's: the emulator binary and machine type per
architecture, the command line, the QMP control socket, and the balloon that
holds the boot headroom. Everything else a locally booted Linux microVM needs it
takes from ``src.virtualizers.microvm``, the same code CH uses -- and *has* to
take from there rather than copy, because those things are single host resources:
one bridge, one subnet, one IP/MAC allocator that reads every VM's runtime state,
one runtime-state store the janitor enumerates. Two backends allocating out of
stores they cannot see each other's entries in would hand out colliding
addresses.

That sharing used to be spelled ``from src.virtualizers.ch import execute as
ch_exec`` followed by twenty-two symbols, twenty of them private, which made this
backend a client of the other one and the dependency between them bidirectional.
See ``docs/BACKENDS.md``.
"""
from __future__ import annotations
import math
import os
import shutil
import subprocess
import time
import traceback
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from protos import celaut_pb2 as celaut
from protos import registry_pb2
from src.database.sql_connection import SQLConnection
from src.manager.modify_resources import modify_sysreq
from src.utils import descriptor_file, logger as log, notice
from src.utils.config import ConfigManager
from src.virtualizers.architecture import NoUsableBackend, UnsupportedArchitectureException
from src.virtualizers.microvm import bundle as microvm_bundle
from src.virtualizers.microvm import launch_spec, limits, network, paths, rootfs, serial
from src.virtualizers.microvm.host import ensure_private_dir
from src.virtualizers.microvm.bundle_formats import (
    ROOTFS_FORMAT_EXT4,
    ROOTFS_IMAGE_NAMES,
    is_read_only_format,
)
from src.virtualizers.microvm.cgroups import (
    apply_cpu_limit,
    apply_memory_limit,
    ensure_vm_cgroup,
    leave_delegated_base,
)
from src.virtualizers.microvm.errors import HostFailure, MicroVMError
from src.virtualizers.microvm.kill import stop_child
from src.virtualizers.microvm.members import QEMU as QEMU_HYPERVISOR
from src.virtualizers.microvm.process import generate_vmachine_id
from src.virtualizers.microvm.runtime_state import (
    save_runtime_state,
    record_unstopped_guest,
    save_booting_state,
    delete_runtime_state,
)
from src.virtualizers.microvm.shares import (
    NO_SHARES,
    materialize_shares,
    restore_shares,
    network_share_bytes,
    network_share_ids,
    release_shares,
    require_daemons_running,
    stopped_daemons_report,
)
from src.virtualizers.microvm.virtiofs import share_bytes, shared_fs_base_dir
from src.virtualizers.qemu.config import (
    QEMU_CONSOLE_BY_ARCH,
    QEMU_MACHINE_BY_ARCH,
    qemu_initramfs_path,
    qemu_kernel_path,
    qemu_system_binary,
)
from src.virtualizers.qemu.hotplug import settle_boot_balloon
from src.utils.firewall import policy as fw_policy
from src.utils.privileges import without_capabilities
from src.virtualizers.firewall import resolve_slot_transport_protocols

env_manager = ConfigManager()
sc = SQLConnection()

QEMU_CPU_MODEL = env_manager.get("virtualizers.qemu.CPU_MODEL", "max")
# TCG is slow to reach console; give the guest more time than the KVM default.
QEMU_NETWORK_READY_TIMEOUT_S = env_manager.get(
    "virtualizers.qemu.GUEST_NETWORK_READY_TIMEOUT_S",
    120,
)


def _qmp_socket_path(vmachine_id: str) -> Path:
    return QEMU_HYPERVISOR.control_socket(vmachine_id)


# --------------------------------------------------------------------------- #
# Pure builders — unit-tested directly, no side effects.
# --------------------------------------------------------------------------- #

def build_kernel_cmdline(
    arch: str,
    vm_ip: str,
    netmask: str,
    rootfs_format: str = ROOTFS_FORMAT_EXT4,
) -> str:
    """Guest kernel cmdline for an emulated boot.

    Takes the family's ``ip=`` autoconfig token (same bridge, same gateway,
    whichever hypervisor boots the guest) and ``root=/dev/vda`` (virtio-blk), but
    pins ``console=`` to the arch's serial device so init output reaches the
    captured serial log -- ``ttyAMA0`` for the arm64 ``virt`` PL011, ``ttyS0`` for
    the x86 16550.

    ``rootfstype=`` and ``ro``/``rw`` come from the bundle the same way CH's do,
    and have to: QEMU boots the bundles the microVM builder wrote, including a
    read-only one, and the /init reading these tokens is the same /init.
    """
    ip_param = network.guest_ip_cmdline_token(vm_ip=vm_ip, netmask=netmask)
    console = QEMU_CONSOLE_BY_ARCH.get(arch, "ttyS0")
    access = "ro" if is_read_only_format(rootfs_format) else "rw"
    return " ".join(
        [
            "root=/dev/vda",
            access,
            f"rootfstype={rootfs_format}",
            ip_param,
            f"console={console}",
        ]
    )


def build_virtiofs_args(
    mounts_state: List[dict],
    mem_mib: int,
) -> List[str]:
    """QEMU device args for the shared filesystems in ``mounts_state``.

    vhost-user-fs requires the guest memory to be a shared backend, so when any
    share is present the VM's RAM is provided via ``memory-backend-memfd`` +
    ``-numa node`` and each virtiofsd socket is attached as a
    ``vhost-user-fs-pci`` device. With no shares this returns ``[]`` and the
    caller uses a plain ``-m <mib>M`` (the common path). Only exercised for
    services that declare shared/guest directories.
    """
    if not mounts_state:
        return []

    args: List[str] = [
        "-object",
        f"memory-backend-memfd,id=mem,size={mem_mib}M,share=on",
        "-numa",
        "node,memdev=mem",
    ]
    for index, backend in enumerate(mounts_state):
        socket_path = backend["socket"]
        tag = backend["tag"]
        args.extend(
            [
                "-chardev",
                f"socket,id=vfs{index},path={socket_path}",
                "-device",
                f"vhost-user-fs-pci,queue-size=1024,chardev=vfs{index},tag={tag}",
            ]
        )
    return args


# Names the stats polling interval may go by, most likely first. Every QEMU
# checked spells it `guest-stats-polling-interval` (6.2 on Ubuntu 22.04 through
# 8.2); `stats-polling-interval` is carried only as a fallback for a build that
# does not, and is never assumed. The list exists because naming a property the
# binary does not have is fatal at launch rather than ignored -- an emulator that
# exits with "Property ... not found" takes the whole instance with it -- so the
# name is picked from what the binary advertises, never guessed.
_BALLOON_STATS_INTERVAL_PROPERTIES = (
    "guest-stats-polling-interval",
    "stats-polling-interval",
)

# Polling seconds. Only needs to be frequent enough that a resize arriving after
# boot sees a fresh reading.
_BALLOON_STATS_INTERVAL_SECONDS = 2


@lru_cache(maxsize=8)
def _balloon_properties(qemu_binary: str) -> frozenset:
    """Property names this QEMU's ``virtio-balloon-pci`` accepts.

    Asked once per binary and cached: the answer cannot change under a running
    node, and every guest launch would otherwise pay for the probe.
    """
    try:
        proc = subprocess.run(
            [qemu_binary, "-machine", "virt", "-device", "virtio-balloon-pci,help"],
            capture_output=True,
            text=True,
            timeout=20,
        )
    except Exception:
        return frozenset()

    names = set()
    for line in (proc.stdout or "").splitlines() + (proc.stderr or "").splitlines():
        line = line.strip()
        if "=" not in line:
            continue
        name = line.split("=", 1)[0].strip()
        if name:
            names.add(name)
    return frozenset(names)


def _balloon_device_arg(qemu_binary: str) -> str:
    """``-device`` argument for the balloon, using only properties this QEMU has.

    ``id`` is fixed so hotplug can address the device by QOM path. Two optional
    extras are added when present:

    * a stats polling interval is what lets the guest report its free memory, so
      a resize can be clamped to what the guest can actually spare instead of
      OOM-panicking it;
    * ``free-page-reporting`` lets the guest hand back pages it frees on its own.
      It changes no total the node has promised anyone -- the guest may fault
      those pages straight back in -- so it is a free win, not a reclaim.

    ``deflate-on-oom`` is deliberately **not** among them, though QEMU offers it.
    It lets a guest under its own memory pressure take balloon pages back, which
    would silently void a reclaim the node has already recorded and charged for:
    the row would say 64 MiB while the guest ran on 954 MiB, and nothing would
    ever notice, since QEMU raises no event when it happens. That matters for
    every guest here, not only a resized one -- the balloon holds the headroom
    between ``at_init`` and ``at_most`` from boot
    (:func:`src.virtualizers.qemu.hotplug.settle_boot_balloon`), so a guest
    allowed to deflate on its own would quietly take back memory it was never
    granted. The protection it offers -- surviving a target below the working
    set -- is :func:`src.virtualizers.qemu.hotplug._safe_balloon_target`'s job
    instead, and it does it before the guest is ever squeezed rather than after.
    Leaving it off is also QEMU's own default. A guest that then
    over-commits itself OOMs inside its own allocation, which is contained and
    shows up in its serial log, rather than quietly reclaiming memory off the
    books.

    Each property is included only when this QEMU advertises it, because an
    unknown property is a launch failure, not a warning.
    """
    available = _balloon_properties(qemu_binary)
    parts = ["virtio-balloon-pci", "id=nodo-balloon"]

    for prop in _BALLOON_STATS_INTERVAL_PROPERTIES:
        if prop in available:
            parts.append(f"{prop}={_BALLOON_STATS_INTERVAL_SECONDS}")
            break

    if "free-page-reporting" in available:
        parts.append("free-page-reporting=on")

    return ",".join(parts)


def build_qemu_command(
    *,
    qemu_binary: str,
    arch: str,
    kernel_path: str,
    initramfs_path: str,
    rootfs_path: Path,
    vcpus: int,
    mem_mib: int,
    tap_name: str,
    mac: str,
    cmdline: str,
    serial_log_path: Path,
    virtiofs_args: Optional[List[str]] = None,
    has_shared_mem: bool = False,
    qmp_socket_path: Optional[str] = None,
    rootfs_read_only: bool = False,
    metadata_disk_path: Optional[Path] = None,
    notice_socket_path: Optional[str] = None,
) -> List[str]:
    """Full ``qemu-system-<arch>`` argv for one emulated guest.

    Emulation (``-accel tcg``) is explicit: this path exists precisely because
    KVM cannot run a foreign arch. The disk is virtio-blk (``/dev/vda``), the NIC
    a virtio-net-pci on the pre-created host TAP (``script=no``: nodo owns bridge
    attachment), and serial is redirected to a file for boot diagnostics.
    """
    machine = QEMU_MACHINE_BY_ARCH.get(arch, "q35")
    command: List[str] = [
        qemu_binary,
        "-machine",
        machine,
        "-accel",
        "tcg",
        "-cpu",
        QEMU_CPU_MODEL,
        "-smp",
        str(vcpus),
    ]

    # Memory: a shared memfd backend is required as soon as virtiofs is attached;
    # otherwise a plain size flag.
    if has_shared_mem:
        # `-object memory-backend-memfd` (added by build_virtiofs_args) provides
        # the RAM; -m still declares the size to the machine.
        command.extend(["-m", str(mem_mib)])
    else:
        command.extend(["-m", f"{mem_mib}M"])

    command.extend(
        [
            "-kernel",
            str(kernel_path),
            "-initrd",
            str(initramfs_path),
            "-append",
            cmdline,
            "-drive",
            # readonly=on for a squashfs/erofs image, for the same reason CH is
            # told: the guest mounts it read-only either way, and this keeps the
            # service's content-addressed bytes from being writable through the
            # emulator.
            f"if=virtio,file={rootfs_path},format=raw"
            + (",readonly=on" if rootfs_read_only else ""),
            "-netdev",
            f"tap,id=net0,ifname={tap_name},script=no,downscript=no",
            "-device",
            f"virtio-net-pci,netdev=net0,mac={mac},romfile=",
            "-display",
            "none",
            "-monitor",
            "none",
            "-serial",
            f"file:{serial_log_path}",
            "-no-reboot",
        ]
    )

    # The metadata disk, when the rootfs is read-only: this instance's __config__,
    # entrypoint and (if any) virtiofs plan, which cannot be written into a
    # squashfs/erofs image. Declared after the rootfs so it lands as /dev/vdb,
    # which is where /init looks for it.
    if metadata_disk_path is not None:
        command.extend(
            ["-drive", f"if=virtio,file={metadata_disk_path},format=raw,readonly=on"]
        )

    # virtio-balloon + QMP control socket: the live memory-resize path. Memory
    # hotplug drives the balloon over this socket (src/virtualizers/qemu/hotplug.py)
    # so the guest actually returns pages, instead of the cgroup squeezing the
    # qemu process into swap/OOM. Harmless when hotplug is never called.
    command.extend(["-device", _balloon_device_arg(qemu_binary)])
    if qmp_socket_path:
        command.extend(["-qmp", f"unix:{qmp_socket_path},server=on,wait=off"])

    # The notice of the node to the service (#645): a virtio console on a socket, next to
    # the serial port. The guest reads it from /dev/hvc0. The kernel console stays on the
    # serial port, so hvc0 is not a second copy of the log.
    if notice_socket_path:
        command.extend(
            [
                "-chardev",
                f"socket,id=notice0,path={notice_socket_path},server=on,wait=off",
                "-device",
                "virtio-serial-pci,id=noticeserial0",
                "-device",
                "virtconsole,chardev=notice0",
            ]
        )

    if virtiofs_args:
        command.extend(virtiofs_args)

    return command


def _build_process_args(start_command: List[str], vmachine_id: str) -> List[str]:
    """Rename the emulator process so a recycled PID cannot impersonate this VM.

    ``argv[0]`` becomes the VM's visible name while ``executable=`` still points
    at the real binary; the name is recorded in the runtime state and every later
    reader matches it (see ``microvm.process``).
    """
    visible_name = QEMU_HYPERVISOR.process_name(vmachine_id)
    return [visible_name, *start_command[1:]] if start_command else [visible_name]


# --------------------------------------------------------------------------- #
# Launch
# --------------------------------------------------------------------------- #

def execute(
    assigment_ports: Optional[Dict[int, int]],
    by_local: bool,
    service_id: str,
    service: celaut.Service,
    config: Optional[celaut.Configuration],
    system_resources: registry_pb2.Resources,
    father_id: str,
    register_instance: Optional[Callable[[str, str, registry_pb2.Sysresources], None]] = None,
    revive_id: Optional[str] = None,
    on_guest: Optional[Callable[[], None]] = None,
) -> Tuple[str, str, registry_pb2.Sysresources]:
    """Emulated counterpart of :func:`src.virtualizers.ch.execute.execute`.

    ``revive_id`` starts that existing instance again from its own disk (issue #594),
    exactly as it does there: same id, address, MAC and tap; no new rootfs and no
    injection; the ports and firewall peers from the launch spec kept beside the disk;
    and a failure that never removes the disk.

    Same contract: build the guest from its bundle, wire host networking and
    firewall, boot it, wait for the guest to come up, and return
    ``(vmachine_id, vm_ip, resolved_resources)``. Only the hypervisor process
    differs -- including ``register_instance``, which is called the instant the
    emulator process exists so the node can identify the guest by its address
    before the guest calls in.

    **Memory is the one resource resolved differently from CH.** ``-m`` is fixed for
    the life of a QEMU process: neither the balloon nor the cgroup can take a guest
    above the allocation it booted with, so a guest booted at ``at_init`` can never
    be grown into the ``at_most`` its manifest declared, and the grow half of every
    resize is a no-op. The guest is therefore booted with -- and its cgroup ceiling
    pinned at -- the declared ceiling, and the balloon takes the difference back as
    soon as the guest is up, so what the guest *holds* is still ``at_init``.

    vCPUs are sized from ``at_init`` instead. ``-smp`` is as fixed at boot as ``-m``
    is, so a CPU grow past ``at_init`` runs into the same wall, but there is no
    balloon to park the difference in: the only way to reserve the ceiling would be
    to boot the guest with every vCPU it might ever be granted and leave the extra
    threads throttled by ``cpu.max``, which is a different trade from parking unused
    pages in a balloon and is not made here.
    """
    initial_system_resources = system_resources.at_init
    reviving = revive_id is not None
    vmachine_id = revive_id or generate_vmachine_id()
    log_prefix = QEMU_HYPERVISOR.prefix(vmachine_id)
    runtime_dir = paths.runtime_vm_dir(vmachine_id)
    cleanup_rules: List[List[str]] = []
    tap_name: Optional[str] = None
    process: Optional[subprocess.Popen] = None
    # Renamed for the format once the bundle is loaded; this is only so the
    # failure paths have a path to name before that.
    rootfs_path = runtime_dir / ROOTFS_IMAGE_NAMES[ROOTFS_FORMAT_EXT4]
    config_host_path = runtime_dir / "__config__"
    entrypoint_host_path = runtime_dir / ".__nodo_entrypoint"
    envs_host_path = runtime_dir / ".__nodo_envs"
    stdout_path = runtime_dir / "qemu.stdout.log"
    stderr_path = runtime_dir / "qemu.stderr.log"
    serial_log_path = runtime_dir / "qemu.serial.log"
    qmp_socket_path = _qmp_socket_path(vmachine_id)
    resolved_entrypoint: Optional[str] = None
    # What the failure path gives back if the launch fails after shares are up.
    shares = NO_SHARES

    try:
        log.LOGGER(f"[QEMU][{vmachine_id}] event=start")
        log.LOGGER(
            f"[QEMU][{vmachine_id}] execute start: service_id={service_id}, father_id={father_id}, "
            f"by_local={by_local}, assignment_ports={assigment_ports}, cache={paths.cache_root()}"
        )

        guest_network = network.preflight()
        log.LOGGER(f"[QEMU][{vmachine_id}] network preflight ok: {guest_network.with_prefixlen}")

        arch = microvm_bundle.resolve_service_arch(service_id=service_id, service=service)
        qemu_binary = qemu_system_binary(arch)
        if not qemu_binary:
            raise NoUsableBackend(arch=arch)
        log.LOGGER(f"[QEMU][{vmachine_id}] emulator resolved: {qemu_binary} (arch={arch})")

        # Kernel/initramfs: a QEMU override first, else the bundle's own assets.
        # Loading the bundle still validates that they exist for this arch.
        bundle = microvm_bundle.load_bundle(service_id=service_id, arch=arch)
        kernel_path = qemu_kernel_path(arch) or bundle["kernel_path"]
        initramfs_path = qemu_initramfs_path(arch) or bundle["initramfs_path"]
        rootfs_format = bundle["rootfs_format"]
        rootfs_read_only = is_read_only_format(rootfs_format)
        rootfs_path = runtime_dir / ROOTFS_IMAGE_NAMES[rootfs_format]
        if not os.path.isfile(kernel_path):
            raise HostFailure(f"QEMU guest kernel not found for {arch}: {kernel_path}")
        if not os.path.isfile(initramfs_path):
            raise HostFailure(f"QEMU guest initramfs not found for {arch}: {initramfs_path}")
        log.LOGGER(
            f"[QEMU][{vmachine_id}] bundle loaded: arch={arch}, rootfs={bundle['rootfs_path']}, "
            f"kernel={kernel_path}, initramfs={initramfs_path}"
        )
        microvm_bundle.validate_custom_initramfs(initramfs_path)

        resolved_entrypoint = microvm_bundle.validate_entrypoint_strict(service=service)
        log.LOGGER(f"[QEMU][{vmachine_id}] validated strict entrypoint: {resolved_entrypoint}")

        vm_ip, mac = network.deterministic_ip_and_mac(vmachine_id)
        log.LOGGER(f"[QEMU][{vmachine_id}] deterministic networking: ip={vm_ip}, mac={mac}")

        runtime_dir.mkdir(parents=True, exist_ok=True)
        ensure_private_dir(qmp_socket_path.parent)
        log.LOGGER(f"[QEMU][{vmachine_id}] QMP socket dir prepared: {qmp_socket_path.parent}")

        # One result for the configuration file, the machine and the cgroup.
        vcpus, init_mem_b, cpu_quota, cpu_period = limits.resolve_initial_resources(initial_system_resources)

        if reviving:
            # The disk is the instance: nothing below may replace it. What the guest
            # reads from it -- configuration, entrypoint, environment -- is already
            # there, so none of it is injected again.
            spec, metadata_disk_path = launch_spec.load_for_revive(
                runtime_dir, rootfs_path, rootfs_read_only, vmachine_id)
            assigment_ports = dict(spec.assigment_ports)
            by_local = spec.by_local
            network_resolution = spec.network_resolution
            shares = restore_shares(
                shares=spec.shares, vmachine_id=vmachine_id, log_prefix=log_prefix)
            log.LOGGER(f"[QEMU][{vmachine_id}] reviving on its own disk: {rootfs_path}")
        else:
            shutil.copy2(bundle["rootfs_path"], rootfs_path)
            rootfs.record_service_disk(rootfs_path, bundle)
            log.LOGGER(f"[QEMU][{vmachine_id}] rootfs copied to runtime image: {rootfs_path}")

            network_resolution = rootfs.build_network_resolution(
                service=service, father_id=father_id, config=config
            )
            cfg = rootfs.build_configuration_file(
                config=config,
                # What the node gives (issue #810): `runtime_disk_bytes`. The disk of
                # the row also counts the shares that this launch creates later.
                resources=registry_pb2.Sysresources(
                    cpu_period=cpu_period,
                    cpu_quota=cpu_quota,
                    mem_limit=init_mem_b,
                    disk_space=rootfs.runtime_disk_bytes(
                        log_prefix=log_prefix, rootfs_path=rootfs_path),
                ),
                network_resolution=network_resolution,
                uses_gateway=rootfs.service_uses_gateway(service),
            )
            with open(config_host_path, "wb") as f:
                f.write(cfg.SerializeToString())

            # Same carrier choice as CH: the image when it is writable, a metadata
            # disk when it is not. See rootfs.GuestMetadata.
            guest_metadata = rootfs.GuestMetadata(
                image_path=rootfs_path,
                runtime_dir=runtime_dir,
                read_only=rootfs_read_only,
            )

            for target_path in rootfs.guest_config_targets(
                    service=service, read_only=rootfs_read_only):
                guest_metadata.put(host_file=config_host_path, guest_target=target_path)

            with open(entrypoint_host_path, "w", encoding="utf-8") as f:
                f.write(f"{resolved_entrypoint}\n")
            guest_metadata.put(
                host_file=entrypoint_host_path,
                guest_target=rootfs.GUEST_ENTRYPOINT_PATH,
            )
            # No /etc/hosts nor /etc/resolv.conf: name resolution is not the node's to
            # install in someone else's filesystem. See the note in
            # src/virtualizers/microvm/network.py.
            log.LOGGER(f"[QEMU][{vmachine_id}] guest metadata injected (config/entrypoint)")

            # Environment variables also delivered as real Linux env vars (#405), on
            # top of the ones already inside __config__.config.environment_variables
            # unconditionally. Optional: no file at all when none of the declared
            # variables survives src.utils.guest_env.linux_env_vars.
            rootfs.inject_guest_envs(
                config=config,
                envs_host_path=envs_host_path,
                guest_metadata=guest_metadata,
                log_prefix=log_prefix,
            )

            # Shared filesystems (parent -> child inheritance). Identical semantics to
            # CH, and the same materialization: only the guest device wiring
            # (vhost-user-fs vs CH's --fs) is this backend's own, built below from
            # the mount state.
            shares = materialize_shares(
                service=service,
                config=config,
                vmachine_id=vmachine_id,
                father_id=father_id,
                rootfs_path=rootfs_path,
                runtime_dir=runtime_dir,
                log_prefix=log_prefix,
                metadata=guest_metadata,
            )

            metadata_disk_path = guest_metadata.finalize()
            if metadata_disk_path is not None:
                log.LOGGER(
                    f"[QEMU][{vmachine_id}] metadata disk built for read-only rootfs: "
                    f"{metadata_disk_path}"
                )

            # What a revive will need, written once the launch has decided it.
            launch_spec.record_launch(
                runtime_dir, assigment_ports, by_local, network_resolution, shares)

        tap_name = network.create_tap(vmachine_id, vm_ip, mac)
        log.LOGGER(f"[QEMU][{vmachine_id}] TAP created and attached: {tap_name}")

        # Committed before the guest exists, not after it starts pinging. See
        # src/virtualizers/microvm/network.py for why: none of this needs the guest
        # to be alive, and the tap above is already forwarding-capable.
        network.configure_guest_firewall_policy(
            log_prefix=log_prefix,
            vmachine_id=vmachine_id,
            vm_ip=vm_ip,
            network_resolution=network_resolution,
            uses_gateway=rootfs.service_uses_gateway(service),
        )

        # The ceiling the *service* may reach, rather than its initial allocation:
        # `-m` is fixed for the life of the process, so a guest not booted with room
        # for `at_most` can never be grown into it. The balloon gives the difference
        # back below, once there is a guest to ask.
        usable_ceiling_b = limits.resolve_boot_mem_bytes(system_resources)
        # `-m` sits *above* that ceiling. The guest kernel's own footprint comes out
        # of the VM's RAM before init runs, so booting at the declared figure hands
        # the service less than its manifest promised. Only the boot allocation
        # grows: every figure the node records or prices stays in usable bytes, so
        # the node absorbs the kernel rather than billing the client for it.
        #
        # `arch` is the GUEST's, which on this backend is by definition not the
        # host's: this is the emulated path. The reserve is a property of the guest
        # kernel, so an arm64 guest on an x86_64 node must be sized by arm64's figure
        # -- passing the host's would be wrong on every launch this backend makes.
        boot_mem_b = limits.guest_boot_memory_bytes(usable_ceiling_b, arch=arch)
        # Fixed for the life of the guest: the kernel sized its `struct page` array
        # for the whole of `-m` at boot, and a balloon inflating later hands none of
        # it back. It is the constant that converts between the two units in play --
        # a guest *allocation*, which is what QEMU and the cgroup speak, and the
        # *usable* bytes a row records. Carried in the runtime state below because
        # every later resize has to use the same figure this boot did; re-deriving it
        # from config would drift the moment an operator edits the reserve.
        guest_kernel_reserve_b = boot_mem_b - usable_ceiling_b
        disk_b = rootfs.runtime_disk_bytes(log_prefix=log_prefix, rootfs_path=rootfs_path)
        # A share the instance exports is its own storage: seeded from its image, at
        # the path it declared, and only it can be there for as long as the share
        # is. So the disk it is registered with -- what the host's ceiling adds up
        # and what it is charged for -- covers the directory as well as the image
        # from the first tick, rather than only from the first time the
        # maintenance sweep re-derives it.
        disk_b += share_bytes(
            str(shared_fs_base_dir(paths.cache_root())), shares.exported_share_ids
        )
        # A network share has no owner: this instance is counted its part of it.
        disk_b += network_share_bytes(network_share_ids(shares.mounts_state))
        # Registered at the usable ceiling, not at `at_init`: until the balloon has
        # actually taken the headroom back, the guest holds all of it, and an
        # instance is priced by what it holds. The correction below is a *shrink* of
        # the recorded figure, which `modify_sysreq` can never refuse for want of
        # pool memory -- recording `at_init` first and correcting upwards could be
        # refused, and would leave the guest holding memory nothing bills for.
        #
        # The guest kernel reserve is deliberately *not* in this figure. It is the
        # node's cost, not the client's.
        resolved_resources = registry_pb2.Sysresources(
            cpu_period=cpu_period,
            cpu_quota=cpu_quota,
            mem_limit=usable_ceiling_b,
            disk_space=disk_b,
        )
        mem_mib = math.ceil(boot_mem_b / (1024 * 1024))
        netmask = str(guest_network.netmask)
        cmdline = build_kernel_cmdline(
            arch=arch, vm_ip=vm_ip, netmask=netmask, rootfs_format=rootfs_format
        )

        has_shared_mem = shares.any
        virtiofs_args = build_virtiofs_args(shares.mounts_state, mem_mib) if has_shared_mem else []

        # The service declared a notice: the VM gets the console that carries it (#645).
        notice_socket = None
        if notice.is_declared(service):
            ensure_private_dir(Path(notice.socket_path(vmachine_id)).parent)
            notice.remove_socket(vmachine_id)
            notice_socket = notice.socket_path(vmachine_id)

        start_command = build_qemu_command(
            qemu_binary=qemu_binary,
            arch=arch,
            kernel_path=kernel_path,
            initramfs_path=initramfs_path,
            rootfs_path=rootfs_path,
            vcpus=vcpus,
            mem_mib=mem_mib,
            tap_name=tap_name,
            mac=mac,
            cmdline=cmdline,
            serial_log_path=serial_log_path,
            virtiofs_args=virtiofs_args,
            has_shared_mem=has_shared_mem,
            qmp_socket_path=str(qmp_socket_path),
            rootfs_read_only=rootfs_read_only,
            metadata_disk_path=metadata_disk_path,
            notice_socket_path=notice_socket,
        )
        log.LOGGER(
            f"[QEMU][{vmachine_id}] VM resources: vcpus={vcpus}, mem_mib={mem_mib} "
            f"(usable ceiling {math.ceil(usable_ceiling_b / (1024 * 1024))} MiB + "
            f"{math.ceil(guest_kernel_reserve_b / (1024 * 1024))} MiB {arch} guest kernel "
            f"reserve; at_init is {init_mem_b} bytes), cmdline={cmdline}"
        )
        log.LOGGER(f"[QEMU][{vmachine_id}] launching qemu: {' '.join(start_command)}")

        process_args = _build_process_args(start_command=start_command, vmachine_id=vmachine_id)
        with open(stdout_path, "w", encoding="utf-8") as stdout_file, open(
            stderr_path, "w", encoding="utf-8"
        ) as stderr_file:
            # Before the VM exists, as in src/virtualizers/ch/execute.py.
            leave_delegated_base()
            args, executable = without_capabilities(process_args, qemu_binary)
            process = subprocess.Popen(
                args,
                executable=executable,
                stdout=stdout_file,
                stderr=stderr_file,
            )
            # The guest runs from here, before any record of it (#904).
            if on_guest is not None:
                on_guest()
        log.LOGGER(
            f"[QEMU][{vmachine_id}] process started: pid={process.pid}, visible_name={process_args[0]}"
        )

        # The guest is running from here; record it before it can call the node.
        # See src/virtualizers/ch/execute.py for why this is not left to the end.
        save_booting_state(
            vmachine_id,
            hypervisor=QEMU_HYPERVISOR,
            service_id=service_id,
            pid=process.pid,
            ip=vm_ip,
            mac=mac,
            tap=tap_name,
            bridge=network.NETWORK_BRIDGE_NAME,
            cleanup_rules=cleanup_rules,
            rule_comment_prefix=fw_policy.vm_comment_prefix(vmachine_id),
            virtiofs=shares.mounts_state,
            exported_shares=shares.exported_share_ids,
        )
        registered = False
        if register_instance:
            register_instance(vmachine_id, vm_ip, resolved_resources)
            registered = True
            log.LOGGER(f"[QEMU][{vmachine_id}] instance registered before the guest could call in")

        time.sleep(1.0)
        if process.poll() is not None:
            raise MicroVMError(
                f"qemu process exited early with code {process.returncode}. "
                f"See {stderr_path}. stderr tail: {serial.tail_file(stderr_path)}"
            )

        vm_cgroup: Path = ensure_vm_cgroup(vmachine_id=vmachine_id, pid=process.pid)
        # The allocation the process was booted with, never the guest's current one
        # nor the usable figure a row records: memory.max below what qemu has mapped
        # is what OOM-kills it (nodo#274), and the guest kernel reserve is mapped.
        # The balloon, not this, is what makes the guest give RAM back.
        apply_memory_limit(vm_cgroup=vm_cgroup, mem_limit=boot_mem_b)
        apply_cpu_limit(vm_cgroup=vm_cgroup, cpu_quota=cpu_quota, cpu_period=cpu_period)

        network_timeout_s = float(QEMU_NETWORK_READY_TIMEOUT_S)
        log.LOGGER(
            f"[QEMU][{vmachine_id}] waiting guest network readiness: vm_ip={vm_ip}, timeout={network_timeout_s}s"
        )
        network.wait_guest_network_ready(
            log_prefix=log_prefix,
            vm_ip=vm_ip,
            timeout_s=network_timeout_s,
            serial_log_path=serial_log_path,
            check_host=lambda: require_daemons_running(vmachine_id, shares.mounts_state),
        )
        log.LOGGER(f"[QEMU][{vmachine_id}] event=ready")

        # The guest was booted with room for its declared ceiling; now that there is
        # a guest to ask, the balloon takes back everything above what the service
        # was actually granted. Deliberately after the guest is up rather than at
        # launch: a target the guest cannot meet OOM-panics it (#296), and only a
        # running guest can say what it can spare.
        #
        # The target is a guest *allocation*, so `at_init` alone is the wrong figure
        # to ask for: the kernel's footprint was sized for the whole of `-m` and does
        # not shrink with the balloon, so squeezing the guest to exactly `at_init`
        # would leave the service `at_init` minus that footprint -- the very shortfall
        # this reserve exists to close, reintroduced one step later.
        held_mem_b = settle_boot_balloon(
            vmachine_id=vmachine_id,
            qmp_socket=str(qmp_socket_path),
            boot_mem_bytes=boot_mem_b,
            target_bytes=init_mem_b + guest_kernel_reserve_b,
        )
        # Back into usable bytes, the unit every row and every price is written in.
        held_usable_b = max(0, held_mem_b - guest_kernel_reserve_b)
        if held_usable_b != int(resolved_resources.mem_limit):
            # The row was registered at the usable ceiling, so this only ever walks
            # it *down* to what the guest kept -- which `modify_sysreq` cannot refuse.
            resolved_resources.mem_limit = held_usable_b
            if registered and not modify_sysreq(
                id=vmachine_id, sys_req=registry_pb2.Sysresources(mem_limit=held_usable_b)
            ):
                log.LOGGER(
                    f"[QEMU][{vmachine_id}] could not record the settled memory "
                    f"({held_usable_b} usable bytes); the row still prices the "
                    f"{usable_ceiling_b} byte usable ceiling"
                )

        dnat_rules_state: List[Dict[str, object]] = []
        if not by_local and assigment_ports:
            slot_by_port = {slot.port: slot for slot in service.api.slot}
            for internal_port, external_port in assigment_ports.items():
                slot = slot_by_port.get(internal_port)
                if not slot:
                    continue
                protocol = resolve_slot_transport_protocols(
                    slot, logger_fn=log.LOGGER, context=f"[QEMU][{vmachine_id}]",
                    bibliography=descriptor_file.bibliography_of(service),
                )
                if not protocol:
                    continue
                network.add_dnat_rule(
                    vmachine_id=vmachine_id,
                    protocol=protocol.value,
                    external_port=external_port,
                    vm_ip=vm_ip,
                    internal_port=internal_port,
                )
                dnat_rules_state.append(
                    {
                        "protocol": protocol.value,
                        "external_port": external_port,
                        "internal_port": internal_port,
                        "destination_ip": vm_ip,
                    }
                )
                log.LOGGER(
                    f"[QEMU][{vmachine_id}] DNAT rule added: {protocol.value} "
                    f"host:{external_port} -> guest:{vm_ip}:{internal_port}"
                )

        save_runtime_state(
            vmachine_id,
            {
                "vmachine_id": vmachine_id,
                "virtualizer": QEMU_HYPERVISOR.name,
                "process_name": QEMU_HYPERVISOR.process_name(vmachine_id),
                "service_id": service_id,
                "arch": arch,
                "pid": process.pid,
                "tap": tap_name,
                "ip": vm_ip,
                "mac": mac,
                "rootfs_path": str(rootfs_path),
                "entrypoint": resolved_entrypoint,
                "dnat_rules": dnat_rules_state,
                "cleanup_rules": cleanup_rules,
                "rule_comment_prefix": fw_policy.vm_comment_prefix(vmachine_id),
                "cgroup_path": vm_cgroup.as_posix(),
                # The socket whose disappearance means the emulator is gone, and
                # the one hotplug issues its balloon resize over: for QEMU those are
                # the same QMP socket.
                "control_socket": str(qmp_socket_path),
                # The `-m` the process was started with: the declared `at_most`
                # plus the guest kernel reserve, and the hard ceiling every later
                # resize is bounded by. Recording the guest's current allocation
                # here instead would cap every grow at whatever the balloon
                # happened to be holding.
                "boot_mem_bytes": boot_mem_b,
                # What separates that allocation from the usable bytes a resize
                # request is expressed in. Hotplug adds it back to turn a target
                # into a guest allocation, so a grow to the declared ceiling really
                # leaves the service that much to allocate.
                "guest_kernel_reserve_bytes": guest_kernel_reserve_b,
                "virtiofs": shares.mounts_state,
                "exported_shares": shares.exported_share_ids,
                "bridge": network.NETWORK_BRIDGE_NAME,
                "serial_log": str(serial_log_path),
                "stdout_log": str(stdout_path),
                "stderr_log": str(stderr_path),
                "created_at": datetime.now(timezone.utc).isoformat(),
            },
        )

        log.LOGGER(
            f"QEMU VM started: {vmachine_id} ({vm_ip}), arch={arch}, runtime_dir={runtime_dir}"
        )
        return vmachine_id, vm_ip, resolved_resources

    except Exception as e:
        log.LOGGER(f"[QEMU][{vmachine_id}] execute failed: {type(e).__name__}: {e}")
        log.LOGGER(f"[QEMU][{vmachine_id}] traceback:\n{traceback.format_exc()}")
        log.LOGGER(f"[QEMU][{vmachine_id}] stderr tail ({stderr_path}): {serial.tail_file(stderr_path)}")
        log.LOGGER(
            f"[QEMU][{vmachine_id}] serial tail ({serial_log_path}): "
            f"{serial.tail_file(serial_log_path)}"
        )

        # Read before the hypervisor stops: its daemons stop when it does.
        daemons = stopped_daemons_report(vmachine_id, shares.mounts_state)
        failure = f"{e}. {daemons}" if daemons and daemons not in str(e) else str(e)
        if daemons:
            log.LOGGER(f"[QEMU][{vmachine_id}] {daemons}")

        # The guest stops before anything that protects the host from it goes (#949).
        if not stop_child(process, f"[QEMU][{vmachine_id}]"):
            record_unstopped_guest(
                vmachine_id, hypervisor=QEMU_HYPERVISOR, service_id=service_id, pid=process.pid,
                ip=vm_ip, mac=mac, tap=tap_name, bridge=network.NETWORK_BRIDGE_NAME,
                cleanup_rules=cleanup_rules,
                rule_comment_prefix=fw_policy.vm_comment_prefix(vmachine_id),
                virtiofs=shares.mounts_state, exported_shares=shares.exported_share_ids,
            )
            raise MicroVMError(
                f"{failure}. The VM of this start did not stop (pid {process.pid}); it keeps "
                f"its firewall rules, disk and shares until the node can stop it."
            ) from e

        network.replay_legacy_cleanup_rules(cleanup_rules)
        # Whatever was applied before the failure carries this VM's prefix.
        try:
            from src.virtualizers.firewall import remove_vm_rules

            remove_vm_rules(vmachine_id=vmachine_id)
        except Exception as e:
            log.LOGGER(f"[QEMU][{vmachine_id}] could not remove this VM's firewall rules: {e}")

        # The process is gone, so its daemons have no client left: release this VM's
        # shares, which no runtime state will hand to a kill.
        release_shares(vmachine_id, shares, f"[QEMU][{vmachine_id}]", keep=reviving)

        if tap_name:
            network.delete_tap(tap_name, vm_ip)

        delete_runtime_state(vmachine_id)

        if reviving:
            # Not the disk: it is all this instance has, and it can be tried again.
            log.LOGGER(f"[QEMU][{vmachine_id}] revive failed; keeping the runtime directory: {runtime_dir}")
        elif runtime_dir.exists():
            shutil.rmtree(runtime_dir, ignore_errors=True)

        if isinstance(e, (MicroVMError, UnsupportedArchitectureException)) and failure == str(e):
            raise
        raise MicroVMError(failure) from e
    finally:
        # Recorded by now (runtime state) or failed: the reservation has done its job.
        network.release_ip(vmachine_id)
