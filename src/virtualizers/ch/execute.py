"""Cloud Hypervisor execution backend: boot a native-arch service under KVM.

The default path, and the reason the node's performance baseline is what it is: a
guest of the host's own architecture runs on hardware virtualization with no
emulation anywhere in it.

What is here is only what is CH's: resolving its binary, its ``--api-socket``
control channel, its ``--serial``/``--console`` stream arguments, the cmdline it
hands the guest, and the process invocation. Everything else a locally booted
Linux microVM needs -- the bundle, the rootfs injections, the tap and the
firewall, the cgroup, the runtime state, liveness, teardown, the janitor -- lives
in ``src.virtualizers.microvm`` and is shared with QEMU, which boots the same
bundles under emulation. See ``docs/BACKENDS.md`` for why that split is drawn
where it is.
"""
from __future__ import annotations
import math
import os
import shutil
import subprocess
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from protos import celaut_pb2 as celaut
from protos import registry_pb2
from src.utils import descriptor_file, logger as log, notice
from src.utils.config import ConfigManager
from src.utils.firewall import policy as fw_policy
from src.utils.privileges import without_capabilities
from src.virtualizers.ch import vgic
from src.virtualizers.firewall import resolve_slot_transport_protocols, remove_vm_rules as vm_remove_vm_rules
from src.virtualizers.microvm import bundle as microvm_bundle
from src.virtualizers.microvm import guest as microvm_guest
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
from src.virtualizers.microvm.members import CH
from src.virtualizers.microvm.process import generate_vmachine_id
from src.virtualizers.microvm.runtime_state import (
    delete_runtime_state,
    record_unstopped_guest,
    save_booting_state,
    save_runtime_state,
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

env_manager = ConfigManager()

CH_BINARY_PATH = env_manager.get("virtualizers.ch.BINARY_PATH")
# No console here: the cmdline builder derives it from the architecture.
# Defaulting it to console=ttyS0 is what made arm64 guests panic before /init
# printed anything.
KERNEL_CMDLINE_EXTRA = env_manager.get("virtualizers.ch.KERNEL_CMDLINE_EXTRA", "")
# Where a guest's serial output lands inside its own runtime directory. Not a config
# key: see _resolve_ch_stream_args.
SERIAL_LOG_NAME = "cloud-hypervisor.serial.log"
GUEST_NETWORK_READY_TIMEOUT_S = env_manager.get(
    "virtualizers.ch.GUEST_NETWORK_READY_TIMEOUT_S",
    8,
)
CONSERVE_RUNTIME_DIR_ON_FAILURE = env_manager.get("virtualizers.ch.CONSERVE_RUNTIME_DIR_ON_FAILURE", False)

def _api_socket_path(vmachine_id: str) -> Path:
    return CH.control_socket(vmachine_id)


def _resolve_ch_binary() -> str:
    if CH_BINARY_PATH:
        if os.path.isfile(CH_BINARY_PATH) and os.access(CH_BINARY_PATH, os.X_OK):
            return CH_BINARY_PATH
        raise HostFailure(
            f"Configured cloud-hypervisor binary is invalid or not executable: {CH_BINARY_PATH}"
        )

    resolved = shutil.which("cloud-hypervisor")
    if not resolved:
        raise HostFailure(
            "cloud-hypervisor binary not found. Set virtualizers.ch.BINARY_PATH or install it in PATH."
        )
    return resolved


def _resolve_ch_stream_args(
    runtime_dir: Path, notice_console: bool = False
) -> Tuple[List[str], Optional[Path]]:
    """CH's stream arguments, and the file the guest's serial output lands in.

    Fixed rather than configurable, and QEMU pins the same shape on its side. The
    serial log is evidence, not convenience output: ``guest_panic_line`` reads it to
    decide whether a guest panicked, and the maintenance tick kills that VM and
    penalises its instance -100 INSTANCE_LOST. Both ways of configuring it were
    therefore ways of breaking it -- a chosen path was one file for every VM on the
    node, so one guest's panic read as every guest's (issue #322), and ``off`` left the
    check with nothing to read, silently retiring the reaping of panicked guests.

    The virtio console stays off because it would be a second copy of the same output:
    the cmdline points the kernel at ttyS0, which is what ``--serial`` captures.

    With ``notice_console`` it is a pty instead (#645): the service declared a notice,
    and the node writes its ``STOP`` or ``HIBERNATE`` line to the pty. The guest reads
    it from ``/dev/hvc0``. Cloud Hypervisor v51.1 has no ``socket=`` for the console
    (``No socket option support for console device``), so a pty it is. CH writes the
    path of the pty in ``vm.info``, and the node reads it there at each notice
    (``notice.ch_console_pty``): nothing is kept, and a restart of the node finds it
    again. The kernel ``console=`` stays on the serial port, so ``hvc0`` is not a second
    copy of the log.
    """
    serial_log_path = runtime_dir / SERIAL_LOG_NAME
    console = notice.CH_CONSOLE_PTY if notice_console else "off"
    return ["--serial", f"file={serial_log_path}", "--console", console], serial_log_path


def _kernel_cmdline(vm_ip: str, netmask: str, rootfs_format: str = ROOTFS_FORMAT_EXT4) -> str:
    """The guest's cmdline: family addressing, architecture-determined console.

    ``rootfs_format`` is the format the build actually produced, read off
    bundle.json. Two tokens come from it, and both have to, because the guest
    cannot work either out for itself: ``ro``/``rw``, and ``rootfstype=``, which
    is what tells /init whether to say ``-t ext4``, ``-t squashfs`` or ``-t
    erofs``. /init reads it from /proc/cmdline the same way it already reads
    ``ip=``.

    ``rootfstype=`` rather than a nodo-specific key: it is the name the kernel
    itself uses for exactly this, so a guest kernel that ever mounts its own root
    reads the same token, and an operator who knows Linux already knows what it
    means.
    """
    ip_param = network.guest_ip_cmdline_token(vm_ip=vm_ip, netmask=netmask)

    # The console is derived, never configured. It is determined by the
    # architecture (see microvm.guest.serial_device), and naming the wrong one
    # does not degrade the guest, it kills it: /init's first statement redirects
    # to /dev/console, so on arm64 a console=ttyS0 panics PID 1 before it prints
    # anything.
    #
    # A console= in KERNEL_CMDLINE_EXTRA is therefore dropped rather than
    # honoured. config.example.yaml shipped console=ttyS0 with a comment telling
    # operators to keep it, so it is in the config of every node installed before
    # this, and those nodes cannot launch anything until it stops taking effect.
    console = microvm_guest.serial_device()
    # A squashfs/erofs image has no writable implementation in the kernel at all,
    # so `rw` on the cmdline is not a preference the kernel would quietly ignore:
    # it is a mount that fails, inside the initramfs, before anything reaches the
    # console that would explain it.
    access = "ro" if is_read_only_format(rootfs_format) else "rw"
    cmdline_parts = [
        "root=/dev/vda",
        access,
        f"rootfstype={rootfs_format}",
        ip_param,
        f"console={console}",
    ]

    extra = str(KERNEL_CMDLINE_EXTRA).strip() if KERNEL_CMDLINE_EXTRA is not None else ""
    if extra:
        kept = [tok for tok in extra.split() if not tok.startswith("console=")]
        dropped = [tok for tok in extra.split() if tok.startswith("console=")]
        for tok in dropped:
            if tok != f"console={console}":
                log.LOGGER(
                    f"[CH] ignoring '{tok}' from virtualizers.ch.KERNEL_CMDLINE_EXTRA: "
                    f"this architecture's guest console is {console}."
                )
        if kept:
            cmdline_parts.extend(kept)

    return " ".join(cmdline_parts)


def _ch_memory_arg(mem_mib: int, shared: bool) -> str:
    """Value for cloud-hypervisor ``--memory``.

    A guest with a virtio-fs device talks to its virtiofsd over vhost-user, which
    shares the guest's memory with that process, and cloud-hypervisor refuses to start
    one without ``shared=on`` ("Using vhost-user requires using shared memory or huge
    pages"). Only guests that have shares pay for shared memory.
    """
    return f"size={mem_mib}M,shared=on" if shared else f"size={mem_mib}M"


def _ch_disk_args(rootfs_arg: str, metadata_disk_path: Optional[Path]) -> List[str]:
    """cloud-hypervisor ``--disk`` argv: one option, then one value per disk.

    cloud-hypervisor declares ``--disk <disk>...`` as one option with many
    values, and refuses it when it is given two times ("cannot be used multiple
    times"), as with ``--fs`` (#479). The rootfs comes first, so it is
    /dev/vda. The metadata disk comes second, so it is /dev/vdb. /init mounts
    it there, copies the three files onto the overlay, and unmounts it before
    switch_root, so the service never sees this device.
    """
    values = [rootfs_arg]
    if metadata_disk_path is not None:
        values.append(f"path={metadata_disk_path},image_type=raw,readonly=on")
    return ["--disk", *values]


def _build_ch_process_args(start_command: List[str], vmachine_id: str) -> List[str]:
    """Rename the hypervisor process so a recycled PID cannot impersonate this VM.

    ``argv[0]`` becomes the VM's visible name while ``executable=`` still points at
    the real binary; every later reader matches that name (see
    ``microvm.process``) rather than trusting the PID alone.
    """
    visible_name = CH.process_name(vmachine_id)
    return [visible_name, *start_command[1:]] if start_command else [visible_name]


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
    """Boot ``service`` as a microVM and return (vmachine_id, vm_ip, resolved).

    ``revive_id`` starts instance ``revive_id`` again from the disk it already has
    (issue #594) instead of building a new one: same id, so the same address, MAC and
    tap; no copy of the rootfs, which would throw away what the guest wrote; and no
    injection of the configuration, entrypoint or environment, which are already on
    that disk. What the host decided at the first launch -- the ports it assigned, the
    peers its firewall allowed -- comes from the launch spec kept beside the disk.
    ``system_resources.at_init`` is then what the instance holds *now*, not what its
    manifest declared. A failed revive tears the guest down but never touches the disk:
    the instance is still there to be tried again, and the disk is all it has.

    ``register_instance`` is called once, with those same three values, the instant
    the hypervisor process exists -- not when this function returns. A guest starts
    running code while the rest of this function is still waiting for its network,
    applying firewall rules and recording DNAT, and a service's first act is often
    a call back to the node: an observed one asked for ModifyServiceSystemResources
    less than a second after boot. Everything the node knows about a caller it looks
    up by source address, so an instance it has not recorded yet is a caller it
    cannot identify -- and it answered that first call with
    ``Error charging for the resource change of <ip>``, because the charge is where
    the missing row was first noticed. Hence the callback here rather than at the
    call site: only the backend knows when the guest becomes able to speak.

    Only the ``at_init`` end of ``system_resources`` is read here. CH resizes a guest
    by moving its cgroup, which can be raised at any point in the instance's life, so
    there is nothing about the declared ceiling this backend needs to reserve while
    booting -- unlike QEMU, whose ``-m`` is fixed once the process exists.
    """
    initial_system_resources = system_resources.at_init
    reviving = revive_id is not None
    vmachine_id = revive_id or generate_vmachine_id()
    log_prefix = CH.prefix(vmachine_id)
    runtime_dir = paths.runtime_vm_dir(vmachine_id)
    cleanup_rules: List[List[str]] = []
    tap_name: Optional[str] = None
    process: Optional[subprocess.Popen] = None
    # Named for the format the bundle turns out to hold; resolved once the bundle
    # is loaded, below. `rootfs.ext4` until then only so the failure paths have a
    # path to name.
    rootfs_path = runtime_dir / ROOTFS_IMAGE_NAMES[ROOTFS_FORMAT_EXT4]
    api_socket_path = _api_socket_path(vmachine_id)
    config_host_path = runtime_dir / "__config__"
    entrypoint_host_path = runtime_dir / ".__nodo_entrypoint"
    envs_host_path = runtime_dir / ".__nodo_envs"
    stdout_path = runtime_dir / "cloud-hypervisor.stdout.log"
    stderr_path = runtime_dir / "cloud-hypervisor.stderr.log"
    serial_log_path: Optional[Path] = None
    resolved_entrypoint: Optional[str] = None
    # What the failure path gives back if the launch fails after shares are up.
    shares = NO_SHARES

    try:
        log.LOGGER(f"[CH][{vmachine_id}] event=start")
        log.LOGGER(
            f"[CH][{vmachine_id}] execute start: service_id={service_id}, father_id={father_id}, "
            f"by_local={by_local}, assignment_ports={assigment_ports}, cache={paths.cache_root()}, "
            f"bridge={network.NETWORK_BRIDGE_NAME}, subnet={network.NETWORK_SUBNET}, "
            f"gateway={network.NETWORK_GATEWAY_IP}"
        )

        log.LOGGER(f"[CH][{vmachine_id}] running network preflight")
        guest_network = network.preflight()
        log.LOGGER(f"[CH][{vmachine_id}] network preflight ok: {guest_network.with_prefixlen}")

        ch_binary = _resolve_ch_binary()
        log.LOGGER(f"[CH][{vmachine_id}] cloud-hypervisor binary resolved: {ch_binary}")

        arch = microvm_bundle.resolve_service_arch(service_id=service_id, service=service)
        bundle = microvm_bundle.load_bundle(service_id=service_id, arch=arch)
        log.LOGGER(
            f"[CH][{vmachine_id}] bundle loaded: arch={bundle['arch']}, "
            f"rootfs={bundle['rootfs_path']}, kernel={bundle['kernel_path']}, "
            f"initramfs={bundle['initramfs_path']}"
        )
        rootfs_format = bundle["rootfs_format"]
        rootfs_read_only = is_read_only_format(rootfs_format)
        rootfs_path = runtime_dir / ROOTFS_IMAGE_NAMES[rootfs_format]
        log.LOGGER(
            f"[CH][{vmachine_id}] rootfs format: {rootfs_format} "
            f"({'read-only' if rootfs_read_only else 'writable'})"
        )
        microvm_bundle.validate_custom_initramfs(bundle["initramfs_path"])
        log.LOGGER(f"[CH][{vmachine_id}] initramfs validation passed for {bundle['initramfs_path']}")

        resolved_entrypoint = microvm_bundle.validate_entrypoint_strict(service=service)
        log.LOGGER(f"[CH][{vmachine_id}] validated strict entrypoint: {resolved_entrypoint}")

        vm_ip, mac = network.deterministic_ip_and_mac(vmachine_id)
        log.LOGGER(f"[CH][{vmachine_id}] deterministic networking: ip={vm_ip}, mac={mac}")

        runtime_dir.mkdir(parents=True, exist_ok=True)
        log.LOGGER(f"[CH][{vmachine_id}] runtime dir prepared: {runtime_dir}")
        ensure_private_dir(api_socket_path.parent)
        log.LOGGER(f"[CH][{vmachine_id}] API socket dir prepared: {api_socket_path.parent}")

        try:
            api_socket_path.unlink(missing_ok=True)
        except Exception as e:
            raise MicroVMError(
                f"Unable to prepare API socket path {api_socket_path}: {e}"
            ) from e

        # One result for the configuration file, the machine, the cgroup and the row.
        vcpus, mem_b, cpu_quota, cpu_period = limits.resolve_initial_resources(initial_system_resources)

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
            log.LOGGER(f"[CH][{vmachine_id}] reviving on its own disk: {rootfs_path}")
        else:
            shutil.copy2(bundle["rootfs_path"], rootfs_path)
            rootfs.record_service_disk(rootfs_path, bundle)
            log.LOGGER(f"[CH][{vmachine_id}] rootfs copied to runtime image: {rootfs_path}")

            network_resolution = rootfs.build_network_resolution(service=service, father_id=father_id, config=config)
            log.LOGGER(f"[CH][{vmachine_id}] network resolution entries: {len(network_resolution)}")
            cfg = rootfs.build_configuration_file(
                config=config,
                # What the node gives (issue #810): `runtime_disk_bytes`. The disk of
                # the row also counts the shares that this launch creates later.
                resources=registry_pb2.Sysresources(
                    cpu_period=cpu_period,
                    cpu_quota=cpu_quota,
                    mem_limit=mem_b,
                    disk_space=rootfs.runtime_disk_bytes(
                        log_prefix=log_prefix, rootfs_path=rootfs_path),
                ),
                network_resolution=network_resolution,
                uses_gateway=rootfs.service_uses_gateway(service),
            )

            with open(config_host_path, "wb") as f:
                f.write(cfg.SerializeToString())
            log.LOGGER(
                f"[CH][{vmachine_id}] config serialized: {config_host_path} "
                f"({config_host_path.stat().st_size} bytes)"
            )

            # Where this instance's own files go. The image for a writable rootfs, a
            # separate metadata disk for a read-only one -- same guest paths either
            # way, so nothing below has to know which it is.
            guest_metadata = rootfs.GuestMetadata(
                image_path=rootfs_path,
                runtime_dir=runtime_dir,
                read_only=rootfs_read_only,
            )

            config_targets = rootfs.guest_config_targets(
                service=service, read_only=rootfs_read_only)
            log.LOGGER(
                f"[CH][{vmachine_id}] guest config targets={config_targets}"
                + ("" if config_targets else " (the service has no setting config-file)")
            )
            for target_path in config_targets:
                log.LOGGER(f"[CH][{vmachine_id}] injecting config into guest target: {target_path}")
                guest_metadata.put(host_file=config_host_path, guest_target=target_path)
            log.LOGGER(f"[CH][{vmachine_id}] guest config injection completed for {len(config_targets)} target(s)")

            with open(entrypoint_host_path, "w", encoding="utf-8") as f:
                f.write(f"{resolved_entrypoint}\n")
            log.LOGGER(f"[CH][{vmachine_id}] entrypoint metadata serialized: {entrypoint_host_path}")
            guest_metadata.put(
                host_file=entrypoint_host_path,
                guest_target=rootfs.GUEST_ENTRYPOINT_PATH,
            )
            log.LOGGER(
                f"[CH][{vmachine_id}] guest entrypoint injection completed: "
                f"{rootfs.GUEST_ENTRYPOINT_PATH}"
            )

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

            # Shared filesystems (parent -> child inheritance), whose whole model
            # lives in src/utils/shared_filesystems.py and is materialized the same
            # way for both hypervisors. VirtioFS is the backend only -- the service
            # spec never mentions it -- and an ordinary service that declares no
            # share gets an empty setup here.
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

            # Written once, after every put: the metadata disk is populated whole by
            # `mkfs.ext4 -d`, not appended to. None on the writable path, where the
            # files went into the image itself.
            metadata_disk_path = guest_metadata.finalize()
            if metadata_disk_path is not None:
                log.LOGGER(
                    f"[CH][{vmachine_id}] metadata disk built for read-only rootfs: "
                    f"{metadata_disk_path}"
                )

            # What a revive will need, written once the launch has decided it.
            launch_spec.record_launch(
                runtime_dir, assigment_ports, by_local, network_resolution, shares)

        tap_name = network.create_tap(vmachine_id, vm_ip, mac)
        log.LOGGER(f"[CH][{vmachine_id}] TAP created and attached: {tap_name}")
        network.log_host_network_probe(log_prefix=log_prefix, vm_ip=vm_ip, tap_name=tap_name)

        # Committed to the FORWARD chain before the guest exists, not after it
        # starts pinging. Nothing this needs -- vm_ip, the gateway's address and
        # port, network_resolution -- depends on the guest being alive; every one
        # of them was already resolved above, to build this VM's own config. The
        # tap is enslaved to the bridge as of the line above, so it is already
        # forwarding-capable: a policy applied any later (this used to run after
        # `_wait_guest_network_ready`, seconds from now) left a real window in
        # which a booting guest's traffic answered only to the host's own default
        # FORWARD policy -- unrestricted on a plain install -- instead of nodo's
        # allow-list. This is that policy's only chance to be in place before a
        # single packet could have been forwarded.
        network.configure_guest_firewall_policy(
            log_prefix=log_prefix,
            vmachine_id=vmachine_id,
            vm_ip=vm_ip,
            network_resolution=network_resolution,
            uses_gateway=rootfs.service_uses_gateway(service),
        )

        # The row must record what was resolved here -- the values actually enforced
        # on the guest (cgroup cpu.max + VM memory size) below -- not what the
        # manifest requested. Persisting the manifest is what billed instances for
        # what they asked rather than for what they hold (#249).
        #
        # Disk is `runtime_disk_bytes`: `at_init.disk_space` (#831), and for a
        # read-only rootfs the size of its image.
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
        resolved_resources = registry_pb2.Sysresources(
            cpu_period=cpu_period,
            cpu_quota=cpu_quota,
            mem_limit=mem_b,
            disk_space=disk_b,
        )
        # The VM is booted larger than the figure above: `mem_b` is memory the
        # *service* may use, and the guest kernel's own footprint (text, percpu, one
        # struct page per frame) comes out of the VM's RAM before init runs. Sizing
        # the VM at `mem_b` hands the service less than its manifest declared and
        # OOM-kills it below its own ceiling. Only the boot argument grows; the row
        # and the price stay at `mem_b`, so the node absorbs the kernel rather than
        # billing the client for it.
        #
        # The reserve is per-architecture: `arch` here is the guest's, resolved above
        # from the service's own manifest, not the host's. On the CH path they are
        # always the same (KVM cannot run a foreign guest), but passing it explicitly
        # keeps the two backends reading the same figure from the same place.
        boot_mem_b = limits.guest_boot_memory_bytes(mem_b, arch=arch)
        # What separates the VM's RAM size from the usable bytes the row records.
        # Persisted in the runtime state below: this backend's resize knob is the
        # cgroup, so every later memory change has to add the same figure back to
        # keep bounding the boot allocation rather than the usable one.
        guest_kernel_reserve_b = boot_mem_b - mem_b
        mem_mib = math.ceil(boot_mem_b / (1024 * 1024))
        netmask = str(guest_network.netmask)
        kernel_cmdline = _kernel_cmdline(
            vm_ip=vm_ip, netmask=netmask, rootfs_format=rootfs_format
        )
        log.LOGGER(
            f"[CH][{vmachine_id}] VM resources: vcpus={vcpus}, mem_mib={mem_mib} "
            f"(usable target {math.ceil(mem_b / (1024 * 1024))} MiB + "
            f"{math.ceil(guest_kernel_reserve_b / (1024 * 1024))} MiB {arch} guest kernel reserve), "
            f"guest_net_device={network.GUEST_NET_DEVICE}, kernel_cmdline={kernel_cmdline}"
        )

        # The service declared a notice: the VM gets the console that carries it, a pty.
        notice_console = notice.is_declared(service)
        stream_args, serial_log_path = _resolve_ch_stream_args(
            runtime_dir=runtime_dir, notice_console=notice_console
        )
        if serial_log_path:
            log.LOGGER(f"[CH][{vmachine_id}] guest serial log path: {serial_log_path}")
        if stream_args:
            log.LOGGER(f"[CH][{vmachine_id}] cloud-hypervisor stream args: {' '.join(stream_args)}")

        # Explicitly declare raw image type to avoid CH autodetection safeguards
        # that can mark sector-0 writes as read-only and break ext4 rw mounts.
        disk_arg = f"path={rootfs_path},image_type=raw"
        if rootfs_read_only:
            # Told to CH as well as to the guest. The guest mounts it read-only
            # either way, but a hypervisor that believes the disk is writable will
            # happily let anything else on this host write through it, and the
            # image is the service's content-addressed bytes.
            disk_arg += ",readonly=on"
        start_command = [
            ch_binary,
            "--api-socket",
            str(api_socket_path),
            "--kernel",
            bundle["kernel_path"],
            "--initramfs",
            bundle["initramfs_path"],
            *_ch_disk_args(disk_arg, metadata_disk_path),
            "--cpus",
            f"boot={vcpus}",
            "--memory",
            _ch_memory_arg(mem_mib, shared=bool(shares.fs_device_args)),
            "--net",
            f"tap={tap_name},mac={mac}",
            "--cmdline",
            kernel_cmdline,
        ]
        start_command.extend(shares.fs_device_args)
        start_command.extend(stream_args)
        log.LOGGER(f"[CH][{vmachine_id}] launching cloud-hypervisor: {' '.join(start_command)}")

        process_args = _build_ch_process_args(
            start_command=start_command,
            vmachine_id=vmachine_id,
        )

        with open(stdout_path, "w", encoding="utf-8") as stdout_file, open(
            stderr_path, "w", encoding="utf-8"
        ) as stderr_file:
            # Leave the delegated base before the VM exists: on x86 KVM puts a
            # kernel thread of each new VM in the cgroup of the process that
            # creates it, and nothing can move it out. Born in the base, it would
            # keep the base from giving its children controllers (EBUSY).
            leave_delegated_base()
            args, executable = without_capabilities(process_args, ch_binary)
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
            f"[CH][{vmachine_id}] process started: pid={process.pid}, visible_name={process_args[0]}, "
            f"api_socket={api_socket_path}, "
            f"stdout={stdout_path}, stderr={stderr_path}"
        )

        # From here the guest is running: the kernel is booting and the service on
        # it can reach the gateway before this function does anything else. So the
        # node's two records of it are written now, before the health check's own
        # second of sleep, and not at the end of the launch.
        save_booting_state(
            vmachine_id,
            hypervisor=CH,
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
        if register_instance:
            register_instance(vmachine_id, vm_ip, resolved_resources)
            log.LOGGER(f"[CH][{vmachine_id}] instance registered before the guest could call in")

        time.sleep(1.0)
        if process.poll() is not None:
            stderr_tail = serial.tail_file(stderr_path)
            raise MicroVMError(
                f"cloud-hypervisor process exited early with code {process.returncode}. "
                + (f"{vgic.GUIDANCE} " if vgic.is_vgic_failure(stderr_tail) else "")
                + f"See {stderr_path}. stderr tail: {stderr_tail}"
            )
        log.LOGGER(f"[CH][{vmachine_id}] process health check passed after 1s")

        # Set cgroup limits
        vm_cgroup: Path = ensure_vm_cgroup(vmachine_id=vmachine_id, pid=process.pid)
        # The cgroup caps the hypervisor *process*, so it has to bound what the VM
        # was actually booted with. Capping it at `mem_b` while the guest holds
        # `boot_mem_b` would have the host kill the VM for using the RAM the node
        # itself gave it.
        apply_memory_limit(vm_cgroup=vm_cgroup, mem_limit=boot_mem_b)
        apply_cpu_limit(vm_cgroup=vm_cgroup, cpu_quota=cpu_quota, cpu_period=cpu_period)

        # Network
        network_timeout_s = network.ready_timeout_seconds(GUEST_NETWORK_READY_TIMEOUT_S)
        log.LOGGER(
            f"[CH][{vmachine_id}] waiting guest network readiness: vm_ip={vm_ip}, timeout={network_timeout_s}s"
        )
        network.wait_guest_network_ready(
            log_prefix=log_prefix,
            vm_ip=vm_ip,
            timeout_s=network_timeout_s,
            serial_log_path=serial_log_path,
            check_host=lambda: require_daemons_running(vmachine_id, shares.mounts_state),
        )
        log.LOGGER(f"[CH][{vmachine_id}] event=ready")
        network.log_host_network_probe(log_prefix=log_prefix, vm_ip=vm_ip, tap_name=tap_name)

        dnat_rules_state: List[Dict[str, object]] = []
        if not by_local and assigment_ports:
            slot_by_port = {slot.port: slot for slot in service.api.slot}
            for internal_port, external_port in assigment_ports.items():
                slot = slot_by_port.get(internal_port)
                if not slot:
                    log.LOGGER(
                        f"[CH][{vmachine_id}] skipping DNAT for internal_port={internal_port}: "
                        "slot not found in service.api.slot"
                    )
                    continue

                protocol = resolve_slot_transport_protocols(
                    slot,
                    logger_fn=log.LOGGER,
                    context=f"[CH][{vmachine_id}]",
                    bibliography=descriptor_file.bibliography_of(service),
                )
                if not protocol:
                    log.LOGGER(
                        f"[CH][{vmachine_id}] skipping DNAT for internal_port={internal_port}: "
                        "no host-supported transport at the roots of slot.protocol"
                    )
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
                    f"[CH][{vmachine_id}] DNAT rule added: {protocol.value} "
                    f"host:{external_port} -> guest:{vm_ip}:{internal_port}"
                )

        save_runtime_state(
            vmachine_id,
            {
                "vmachine_id": vmachine_id,
                # The index the janitor and the health check read. Written again
                # here and not only in the booting state: this write replaces that
                # one wholesale, and a final state that dropped `virtualizer`
                # left every later reader guessing which backend owned the guest
                # -- which is the guess that reaped a healthy VM (#295).
                "virtualizer": CH.name,
                "process_name": CH.process_name(vmachine_id),
                "service_id": service_id,
                "arch": bundle["arch"],
                "pid": process.pid,
                "control_socket": str(api_socket_path),
                # The console of the notice (#645): "pty", or absent. The path of the
                # pty is not kept here: the node reads it from vm.info at each notice.
                **({"notice_console": notice.CH_CONSOLE_PTY} if notice_console else {}),
                "tap": tap_name,
                "ip": vm_ip,
                "mac": mac,
                "rootfs_path": str(rootfs_path),
                "entrypoint": resolved_entrypoint,
                "dnat_rules": dnat_rules_state,
                "cleanup_rules": cleanup_rules,
                "rule_comment_prefix": fw_policy.vm_comment_prefix(vmachine_id),
                "cgroup_path": vm_cgroup.as_posix(),
                # The guest kernel's footprint inside this VM's RAM size, measured at
                # boot. A memory resize adds it back to the usable figure it is asked
                # for, so memory.max keeps bounding what the VM was booted with.
                # Absent on an instance launched before the reserve existed, which was
                # booted at exactly its usable figure and so has none.
                "guest_kernel_reserve_bytes": guest_kernel_reserve_b,
                "virtiofs": shares.mounts_state,
                "exported_shares": shares.exported_share_ids,
                "bridge": network.NETWORK_BRIDGE_NAME,
                "serial_log": str(serial_log_path) if serial_log_path else "",
                "stdout_log": str(stdout_path),
                "stderr_log": str(stderr_path),
                "created_at": datetime.now(timezone.utc).isoformat(),
            },
        )
        log.LOGGER(
            f"[CH][{vmachine_id}] runtime state persisted: "
            f"{paths.runtime_state_file(vmachine_id)}"
        )

        log.LOGGER(
            f"Cloud Hypervisor VM started: {vmachine_id} ({vm_ip}), runtime_dir={runtime_dir}"
        )
        return vmachine_id, vm_ip, resolved_resources

    except Exception as e:
        log.LOGGER(f"[CH][{vmachine_id}] execute failed: {type(e).__name__}: {e}")
        log.LOGGER(f"[CH][{vmachine_id}] traceback:\n{traceback.format_exc()}")
        if process:
            log.LOGGER(
                f"[CH][{vmachine_id}] process state at failure: pid={process.pid}, poll={process.poll()}"
            )
        log.LOGGER(f"[CH][{vmachine_id}] stdout tail ({stdout_path}): {serial.tail_file(stdout_path)}")
        log.LOGGER(f"[CH][{vmachine_id}] stderr tail ({stderr_path}): {serial.tail_file(stderr_path)}")
        if serial_log_path:
            log.LOGGER(
                f"[CH][{vmachine_id}] serial tail ({serial_log_path}): "
                f"{serial.tail_file(serial_log_path)}"
            )

        # Read before the hypervisor stops: its daemons stop when it does.
        daemons = stopped_daemons_report(vmachine_id, shares.mounts_state)
        failure = f"{e}. {daemons}" if daemons and daemons not in str(e) else str(e)
        if daemons:
            log.LOGGER(f"[CH][{vmachine_id}] {daemons}")

        # The guest stops before anything that protects the host from it goes (#949).
        if not stop_child(process, log_prefix):
            record_unstopped_guest(
                vmachine_id, hypervisor=CH, service_id=service_id, pid=process.pid,
                ip=vm_ip, mac=mac, tap=tap_name, bridge=network.NETWORK_BRIDGE_NAME,
                cleanup_rules=cleanup_rules,
                rule_comment_prefix=fw_policy.vm_comment_prefix(vmachine_id),
                virtiofs=shares.mounts_state, exported_shares=shares.exported_share_ids,
            )
            raise MicroVMError(
                f"{failure}. The VM of this start did not stop (pid {process.pid}); it keeps "
                f"its firewall rules, disk and shares until the node can stop it."
            ) from e

        if cleanup_rules:
            log.LOGGER(f"[CH][{vmachine_id}] removing {len(cleanup_rules)} cleanup firewall rules")
        network.replay_legacy_cleanup_rules(cleanup_rules)
        # Whatever was applied before the failure carries this VM's prefix.
        try:
            vm_remove_vm_rules(vmachine_id)
        except Exception as e:
            log.LOGGER(f"[CH][{vmachine_id}] could not remove this VM's firewall rules: {e}")

        # The process is gone, so its daemons have no client left: release this VM's
        # shares, which no runtime state will hand to a kill.
        release_shares(vmachine_id, shares, log_prefix, keep=reviving)

        if tap_name:
            log.LOGGER(f"[CH][{vmachine_id}] deleting TAP interface: {tap_name}")
            network.delete_tap(tap_name, vm_ip)

        log.LOGGER(f"[CH][{vmachine_id}] deleting runtime state entry")
        delete_runtime_state(vmachine_id)

        if reviving:
            # Not the disk: it is all this instance has, and it can be tried again.
            log.LOGGER(f"[CH][{vmachine_id}] revive failed; keeping the runtime directory: {runtime_dir}")
        elif runtime_dir.exists():
            if CONSERVE_RUNTIME_DIR_ON_FAILURE:

                log.LOGGER(f"[CH][{vmachine_id}] preserving runtime directory for debugging: {runtime_dir}")
                failures_dir = paths.failures_root()
                failures_dir.mkdir(parents=True, exist_ok=True)
                
                target = failures_dir / vmachine_id
                shutil.move(str(runtime_dir), str(target))

                with open(target / "error.txt", "w") as f:
                    f.write(failure)
                    f.write("\n\n")
                    f.write(traceback.format_exc())

            else:
                log.LOGGER(f"[CH][{vmachine_id}] removing runtime directory: {runtime_dir}")
                shutil.rmtree(runtime_dir, ignore_errors=True)

        if isinstance(e, MicroVMError) and failure == str(e):
            raise
        raise MicroVMError(failure) from e
    finally:
        # Recorded by now (runtime state) or failed: the reservation has done its job.
        network.release_ip(vmachine_id)
