"""Putting the node's data inside the guest's own filesystem, offline.

Every read of and write into a guest image goes through ``debugfs``, never a loop
mount: that is what lets a node build and launch guests without root and without
``CAP_SYS_ADMIN`` (see ``docs/ROOTLESS.md``). Both hypervisors inject the same
three things into the same image the same way -- the serialized
``ConfigurationFile`` at the path the service declared, the resolved entrypoint,
and (when there are shares) the virtiofs mount plan -- and pull a share's seed
data back out of it the same way, so this is one implementation, not a convention
two backends each re-implement.
"""
from __future__ import annotations
import base64
import posixpath
import shutil
import tempfile
from pathlib import Path
from typing import Dict, List, Optional

from src.utils import descriptor_file, network_domain
from protos import celaut_pb2 as celaut
from protos import registry_pb2
from src.database.sql_connection import SQLConnection
from src.identity import transport_stack
from src.gateway.utils import generate_node_peer_info, peer_gateway_instance
from src.manager.network_templates import Missing, substitute
from src.manager.networks import (
    filled_form,
    filter_networks_with_ancestors,
    given_at_start,
    resolve_network,
)
from src.manager.pow_networks import narrow_instances_for_local_grant
from src.utils import guest_env
from src.utils import keyvalue
from src.utils import logger as log
from src.utils import quantities
from src.utils.network_policy import enforce_hidden_mode, enforce_network_policy
from src.virtualizers.microvm.bundle_formats import (
    ROOTFS_FORMAT_EROFS,
    ROOTFS_FORMAT_SQUASHFS,
    ROOTFS_IMAGE_NAMES,
)
from src.utils import config_file
from src.virtualizers.microvm.errors import MicroVMError
from src.virtualizers.microvm.host import run
from src.virtualizers.microvm.network import NETWORK_BRIDGE_NAME

sc = SQLConnection()

# The serialized configuration goes to the path that the setting `config-file` gives, and
# only for a service that has the setting (#712).
#
# A read-only rootfs gets it on the metadata disk, and the guest's own /init copies the
# file with this name to the root of the filesystem. So the only path that a read-only
# rootfs can take is "/" and this name; a service with another path is refused there.
METADATA_CONFIG_NAME = "__config__"

GUEST_ENTRYPOINT_PATH = "/.__nodo_entrypoint"

# Optional (#405): present only when at least one declared environment variable
# passes src.utils.guest_env.linux_env_vars. Absent means an ordinary service --
# no envs declared, or none of them survived validation -- and /init does
# nothing with it, the same way it treats a missing .__nodo_virtiofs.
GUEST_ENVS_PATH = "/.__nodo_envs"

# The metadata disk: a second virtio-blk device carrying exactly the per-instance
# files the node would otherwise write into the rootfs image itself.
#
# It exists because those writes are offline ext4 writes (``debugfs_write``), and
# a ``read_mode=ro`` service's image is squashfs or erofs -- formats with no
# writer at all, in debugfs or anywhere else. The content is unchanged and so are
# the paths the guest reads them at; only the carrier differs, and only for ro.
#
# ext4 rather than a second squashfs/erofs: this image is written per launch, by
# ``mkfs.ext4 -d``, which is the one image tool the node already requires of every
# host for the ordinary path (and which ``nodo doctor`` already checks for). A ro
# service must not additionally require the host to have a read-only mkfs tool for
# something the node generates itself.
METADATA_DISK_NAME = "metadata.ext4"
GUEST_METADATA_MOUNT = "/.__nodo_meta"

# Sized for a handful of small files: a serialized ConfigurationFile, one line of
# entrypoint, and a virtiofs mount plan. 4 MiB is far above any of them and still
# below the noise floor of a guest's memory, and the image is sparse besides.
#
# .__nodo_envs (#405) is the one entry whose size is not fixed: each variable
# src.utils.guest_env keeps is capped individually, but not their number, so a
# service declaring enough of them can still approach this budget. Left
# unchecked, that overflow would surface as ``mkfs.ext4 -d`` failing with an
# opaque "No space left on device"; the check below turns it into a clear error
# naming the actual byte counts instead.
METADATA_DISK_BYTES = 4 * 1024 * 1024

# ext4's own bookkeeping (superblock, group descriptors, inode table, root and
# lost+found) is not available to the files staged into it; reserving a slice
# for it up front keeps the check below from being any looser than ``mkfs.ext4``
# itself would be.
METADATA_DISK_OVERHEAD_BYTES = 512 * 1024


def guest_config_targets(service: celaut.Service, read_only: bool = False) -> List[str]:
    """The paths in the guest where the node writes the configuration file: the value of the
    setting ``config-file`` of the service, or none if the service has no setting.

    Raises ``MicroVMError`` for a read-only rootfs and a path that the metadata disk does
    not carry (see ``METADATA_CONFIG_NAME``).
    """
    path = config_file.path_of(service)
    if path is None:
        return []
    if read_only and path != "/" + METADATA_CONFIG_NAME:
        raise MicroVMError(
            f"the setting config-file gives the path '{path}', and a read-only rootfs "
            f"carries the configuration file only at '/{METADATA_CONFIG_NAME}'"
        )
    return [path]


class GuestMetadata:
    """Where this launch's per-instance files go, for either kind of rootfs.

    The node delivers three things to every guest -- the serialized
    ``ConfigurationFile``, the resolved entrypoint, and (when there are shares) the
    virtiofs mount plan -- and the guest reads all three at fixed absolute paths.
    Those paths do not change here. Only the carrier does:

    * a **writable** rootfs takes them the way it always has, written into the
      offline ext4 image with ``debugfs``;
    * a **read-only** one cannot be written at all, by debugfs or anything else,
      so they are packed into a small ext4 metadata disk attached as a second
      virtio-blk device and copied onto the guest's overlay by ``/init``.

    One object so the launch path states each file once and neither backend grows
    an ``if read_only`` around every injection.
    """

    def __init__(self, image_path: Path, runtime_dir: Path, read_only: bool):
        self._image_path = image_path
        self._runtime_dir = runtime_dir
        self._read_only = read_only
        self._staged: Dict[str, Path] = {}

    @property
    def read_only(self) -> bool:
        return self._read_only

    def put(self, host_file: Path, guest_target: str) -> None:
        """Deliver ``host_file`` to the guest at ``guest_target``."""
        if self._read_only:
            self._staged[guest_target] = host_file
            return
        debugfs_write(
            image_path=self._image_path,
            host_file=host_file,
            guest_target=guest_target,
        )

    def finalize(self) -> Optional[Path]:
        """Build the metadata disk, or ``None`` when the image took the files.

        Called once, after every ``put``, because the disk is written whole: it is
        an ext4 image populated by ``mkfs.ext4 -d`` from a staging directory, not a
        filesystem appended to.
        """
        if not self._read_only:
            return None
        return build_metadata_disk(self._runtime_dir, self._staged)


def build_metadata_disk(runtime_dir: Path, entries: Dict[str, Path]) -> Path:
    """Pack ``entries`` (guest path -> host file) into this VM's metadata disk.

    Replaces the ``debugfs_write`` calls for a read-only rootfs, and nothing else:
    the guest still finds ``/__config__`` at ``/__config__``, because /init copies
    what lands here onto the overlay before ``switch_root`` (see
    ``bash/build_ch_initramfs.sh``).

    Rebuilt from scratch on every call rather than updated, since it is a launch
    artifact in the VM's own runtime directory and there is never a previous one
    worth keeping.
    """
    image_path = runtime_dir / METADATA_DISK_NAME
    if image_path.exists():
        image_path.unlink()

    budget = METADATA_DISK_BYTES - METADATA_DISK_OVERHEAD_BYTES
    total_bytes = sum(host_file.stat().st_size for host_file in entries.values())
    if total_bytes > budget:
        raise MicroVMError(
            f"metadata disk entries total {total_bytes} bytes, over the "
            f"{budget}-byte budget of the {METADATA_DISK_BYTES}-byte metadata "
            "disk -- declare fewer or smaller environment variables"
        )

    with tempfile.TemporaryDirectory(dir=str(runtime_dir)) as staging:
        staging_dir = Path(staging)
        for guest_path, host_file in entries.items():
            # Flat by construction: every guest path this carries is a file at the
            # root of the guest filesystem, and keeping it flat means no path
            # arithmetic on a string that came from a service specification.
            name = posixpath.basename(guest_path)
            if not name or name != guest_path.lstrip("/"):
                raise MicroVMError(
                    f"metadata disk entries must be files at the guest root, got '{guest_path}'"
                )
            shutil.copyfile(host_file, staging_dir / name)

        run(
            [
                "mkfs.ext4",
                "-b",
                "4096",
                "-m",
                "0",
                "-d",
                str(staging_dir),
                str(image_path),
                str(METADATA_DISK_BYTES // 4096),
            ]
        )

    return image_path


def debugfs_write(image_path: Path, host_file: Path, guest_target: str) -> None:
    """Write ``host_file`` into an offline ext4 image at ``guest_target``.

    Parent directories are created one level at a time because ``debugfs mkdir``
    has no ``-p``; an existing directory is not an error. The target is removed
    before the write so a second injection replaces rather than appends.
    """
    guest_target = guest_target if guest_target.startswith("/") else f"/{guest_target}"
    target_dir = posixpath.dirname(guest_target)

    directory_parts = [part for part in target_dir.split("/") if part]
    current = ""
    for part in directory_parts:
        current = f"{current}/{part}"
        mkdir_result = run(
            ["debugfs", "-w", "-R", f"mkdir {current}", str(image_path)],
            check=False,
        )
        _assert_debugfs_had_room(mkdir_result, current, image_path)
        if mkdir_result.returncode != 0:
            stderr = (mkdir_result.stderr or "").strip().lower()
            if "file exists" not in stderr:
                raise MicroVMError(
                    f"debugfs mkdir failed for {current}: {mkdir_result.stderr or mkdir_result.stdout or ''}"
                )

    run(["debugfs", "-w", "-R", f"rm {guest_target}", str(image_path)], check=False)

    write_cmd = f"write {host_file} {guest_target}"
    result = run(["debugfs", "-w", "-R", write_cmd, str(image_path)])
    _assert_debugfs_had_room(result, guest_target, image_path)


def _assert_debugfs_had_room(result, guest_target: str, image_path: Path) -> None:
    """debugfs exits 0 when the image is full, and leaves the file cut short."""
    stderr = result.stderr or ""
    if "could not allocate" in stderr.lower():
        raise MicroVMError(
            f"no room in {image_path} for {guest_target}: {stderr.strip()}"
        )


def debugfs_rdump(image_path: Path, guest_dir: str, host_dest: Path) -> bool:
    """Copy the offline image's ``guest_dir`` subtree out onto ``host_dest``.

    The read half of ``debugfs_write``, and rootless for the same reason: no loop
    mount, no ``CAP_SYS_ADMIN``. Used to seed a shared filesystem's host
    directory with what the exporting service packaged at that path, so mounting
    the share over it does not hide the packaged content.

    ``debugfs rdump`` writes the source *directory* into its destination, so it
    dumps into a staging directory next to the target and the entries are then
    moved across. What landed in the staging directory is discovered by reading
    it, never by deriving a name from ``guest_dir``: that string comes from the
    service specification, and a path arithmetic on it is a path arithmetic on
    someone else's input. Returns False (having logged) when the image has
    nothing at that path, which is an empty share, not an error.
    """
    host_dest.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=host_dest.parent) as staging:
        result = run(
            ["debugfs", "-R", f"rdump {guest_dir} {staging}", str(image_path)],
            check=False,
        )
        dumped = next((p for p in Path(staging).iterdir() if p.is_dir()), None)
        if dumped is None:
            log.LOGGER(
                f"nothing to seed from {image_path}:{guest_dir} "
                f"({(result.stderr or result.stdout or '').strip()})"
            )
            return False
        for entry in dumped.iterdir():
            shutil.move(str(entry), str(host_dest / entry.name))
    return True


def _stage_subtree(staging: Path, guest_dir: str, host_dest: Path) -> bool:
    """Move what an extractor left under ``staging`` onto ``host_dest``.

    Extractors keep the hierarchy of the path they were asked for, so the subtree
    is ``staging/<guest_dir>``. Some versions put its content straight into
    ``staging`` instead; that is taken when the hierarchy is not there. Returns
    False when nothing was extracted.
    """
    parts = [p for p in posixpath.normpath(guest_dir).split("/") if p]
    if ".." in parts or not staging.is_dir():
        return False
    source = staging.joinpath(*parts)
    if not source.is_dir():
        source = staging
    entries = list(source.iterdir())
    if not entries:
        return False
    for entry in entries:
        shutil.move(str(entry), str(host_dest / entry.name))
    return True


def _extract_read_only(image_path: Path, guest_dir: str, host_dest: Path, command) -> bool:
    host_dest.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=host_dest.parent) as staging:
        result = run(command(staging), check=False)
        if not _stage_subtree(Path(staging) / "out", guest_dir, host_dest):
            log.LOGGER(
                f"nothing to seed from {image_path}:{guest_dir} "
                f"({(result.stderr or result.stdout or '').strip()})"
            )
            return False
    return True


def rdump(image_path: Path, guest_dir: str, host_dest: Path) -> bool:
    """Copy the image's ``guest_dir`` subtree onto ``host_dest``, whatever its format.

    An ext4 image is read with ``debugfs``; a squashfs one with ``unsquashfs`` and
    an erofs one with ``fsck.erofs``. None of them needs a mount or privileges.
    The format is the one the image's name says (``bundle_formats``). Returns
    False when the image has nothing at that path, which is an empty share.
    """
    name = Path(image_path).name
    if name == ROOTFS_IMAGE_NAMES[ROOTFS_FORMAT_SQUASHFS]:
        return _extract_read_only(
            image_path, guest_dir, host_dest,
            lambda staging: [
                "unsquashfs", "-no-progress", "-d", str(Path(staging) / "out"),
                str(image_path), guest_dir,
            ],
        )
    if name == ROOTFS_IMAGE_NAMES[ROOTFS_FORMAT_EROFS]:
        return _extract_read_only(
            image_path, guest_dir, host_dest,
            lambda staging: [
                "fsck.erofs", f"--extract={Path(staging) / 'out'}",
                f"--path={guest_dir}", str(image_path),
            ],
        )
    return debugfs_rdump(image_path, guest_dir, host_dest)


@descriptor_file.one_memory_wait()
def build_network_resolution(
    service: celaut.Service,
    father_id: str,
    config: Optional[celaut.Configuration] = None,
) -> List[celaut.ConfigurationFile.NetworkResolution]:
    """The peers this instance may reach, per declared communication domain.

    Three filters, in this order, and the order is the argument:

    1. **the ancestor chain** narrows what was declared to what every generation
       above authorized (``filter_networks_with_ancestors``);
    2. **the operator's policy** judges what survived that, and is the only thing
       here that can abort the launch (``enforce_network_policy``);
    3. **template completion** (#385) decides, per network, whether this node has
       enough information to resolve it *now*.

    Step 3 is a decision about timing and never about permission. A network whose
    ``formal`` carries a ``${VAR}`` the launcher did not answer is not refused --
    it is left unresolved and omitted from the returned list, so the guest boots
    with a ``__config__`` that is short that entry and can ask for it later over
    ``Gateway.ResolveNetwork``. That is the point of declaring a template: an
    author who writes ``pow.block_id=${ERGO_BLOCK_ID}`` is saying the instantiator
    picks the chain, and a node that guessed one on its behalf -- resolving
    ``pow:ergo`` against whatever Ergo-shaped peers it could find -- would be
    answering a question nobody asked it.

    Policy is deliberately judged *before* this, on the declared network, so that
    whether a launch is refused does not depend on which variables happened to be
    set. An operator who blacklists ``pow:*`` refuses it templated or filled.
    """
    # The requesting instance's own environment values feed `${VAR}` selection
    # keys in a network's `formal` (#385).
    env = keyvalue.to_dict(config.environment_variables) if config else {}

    bibliography = descriptor_file.bibliography_of(service)
    networks = filter_networks_with_ancestors(
        networks=service.network, father_id=father_id, bibliography=bibliography,
        concrete_of=filled_form(env, bibliography), given_of=given_at_start(env, bibliography))

    # Defence in depth for the operator's network policy (#280). The launcher and the
    # cost path already refuse a service whose declaration the policy rejects, so
    # what is judged here is the narrower set that survived the ancestor chain --
    # what is actually about to be opened. It aborts the launch instead of dropping
    # the network, because reaching this line at all means an earlier check did not
    # run, and a guest silently started without the egress it asked for is the
    # unexplained rejection this policy exists to replace.
    enforce_network_policy(networks=networks, subject="this instance",
                           bibliography=descriptor_file.bibliography_of(service))
    # And hidden mode (routing.HIDDEN): the launcher skips this node for such a service,
    # so reaching this line means it did not.
    enforce_hidden_mode(networks=networks, subject="this instance",
                        bibliography=descriptor_file.bibliography_of(service))

    resolutions: List[celaut.ConfigurationFile.NetworkResolution] = []
    for declared in networks:
        # The references of the declaration index the service. From here, the network and its
        # peers are in catalog form. ``extras`` holds what is not a file of the contract.
        extras: list = []
        network = network_domain.local_form(
            declared, descriptor_file.bibliography_of(service), extras)
        if not network_domain.names_of(network):
            continue

        # `${VAR}` selection keys (#385). A network whose formal carries none is
        # untouched -- `substitute` hands back the same bytes -- so every service
        # that existed before templating resolves exactly as it did.
        resolved_formal = (substitute(network.domain.value, env)
                           if network_domain.template_keys(network) else network.domain.value)
        if isinstance(resolved_formal, Missing):
            # Deferred, not failed. The instantiator did not say which instance of
            # this protocol it meant, so the node does not pick one for it: the
            # network is omitted from __config__ and the guest may ask for it later
            # over `Gateway.ResolveNetwork`, by which time it may know.
            #
            # Omitting an entry is a shape the rest of the launch already handles:
            # `configure_guest_firewall_policy` walks the resolutions it is given,
            # so a network that is not in the list simply has no rule written for
            # it -- the guest gets default-deny toward those peers, which is the
            # correct posture for a domain nobody has decided on yet. It is the same
            # position a declared network in which no peer qualifies is already in.
            #
            # Logged once per network, naming the variables, because this is the
            # one outcome that looks like a bug from inside the guest: it starts
            # fine and finds `__config__` short an entry it declared.
            log.LOGGER(
                f"[NETWORKS] deferring {network_domain.names_of(network)}: {resolved_formal}. "
                "It is omitted from __config__; resolve it later over "
                "Gateway.ResolveNetwork."
            )
            continue

        if resolved_formal != network.domain.value:
            # Resolve against the completed ask, never the templated one: the whole
            # point is that `${MIN_DIFF}` is not a block id. `network` is a copy, so the
            # service spec this node stores does not change --
            # `filter_networks_with_ancestors` compares ancestor specs against what
            # was *declared*.
            network.domain.value = resolved_formal
            del network.policies[:]

        # Narrowed to the slots this guest's own declaration actually asked for --
        # harmless, a no-op scan, for any domain whose slots never speak ergo-rest.
        # A pow:ergo peer's Instance carries both its P2P and its REST slot
        # (resolve_pow_network), because a remote node asking as a peer opens
        # nothing on the strength of either; this guest is about to have a firewall
        # rule written per uri below (configure_guest_firewall_policy), and a bare
        # pow:ergo declaration asked for a chain peer, not a REST hole granted next
        # to it (#78).
        instances = narrow_instances_for_local_grant(
            resolve_network(network, extras=extras), network
        )
        resolution = celaut.ConfigurationFile.NetworkResolution(
            network=network, peer_instances=instances)
        # This resolution does not travel: only this node reads it, and the file of the guest
        # has no bibliography. It stays in catalog form, which loads no document, unless it
        # can name an extra.
        if extras:
            resolution.bibliography.extend(
                descriptor_file.message_bibliography([resolution], extras=extras))
        resolutions.append(resolution)

    return resolutions


def service_uses_gateway(service: celaut.Service) -> bool:
    """True if the service declares the ``celaut-gateway`` layer (#648), or a part of it.
    The formal of the layer decides, read with the bibliography of the service.

    An empty ``node_protocol`` declares that the service does not modify its
    resources and does not request a dependency execution, so the node gives it no
    access to its gateway. The packer writes the layer when ``service.json`` has
    ``uses_gateway: true``. The layer lists all the RPCs.

    TODO: The layer gives all the RPCs now. The ``rpc.*`` keys of its ``formal`` field
    can name a part of them. Then the spec alone tells if the service will modify its
    resources and if it will request a dependency execution. The node can give each
    service only the part of the gateway that it declares, and refuse a stack that it
    does not understand.
    """
    return transport_stack.declares_gateway_layer_tree(
        service.container.node_protocol, descriptor_file.bibliography_of(service))


def build_configuration_file(
    config: Optional[celaut.Configuration],
    resources: registry_pb2.Sysresources,
    network_resolution: List[celaut.ConfigurationFile.NetworkResolution],
    uses_gateway: bool = True,
) -> celaut.ConfigurationFile:
    """The file for the guest, in digest form (the setting ``config-file``).

    Each part goes to digest form before it goes in the file. ``config`` and the
    resolutions can have a bibliography of many megabytes, and the file has none, so this
    function makes no copy of them.
    """
    cfg = celaut.ConfigurationFile()
    # A service with an empty node_protocol does not use the gateway (#648):
    # it is not told where the gateway is.
    if uses_gateway:
        local_peer = generate_node_peer_info(network=NETWORK_BRIDGE_NAME)
        cfg.gateway.CopyFrom(descriptor_file.digest_form(peer_gateway_instance(local_peer)))

    if config:
        cfg.config.CopyFrom(descriptor_file.digest_form(config))

    cfg.network_resolution.extend(map(descriptor_file.digest_form, network_resolution))

    if resources:
        cfg.initial_resources.extend(map(
            descriptor_file.digest_form, quantities.resource_quantities(resources)))

    return cfg


def build_guest_envs_file(config: Optional[celaut.Configuration]) -> Optional[bytes]:
    """The ``.__nodo_envs`` file contents, or ``None`` when there is nothing to deliver.

    One line per kept variable, ``NAME BASE64VALUE``: the value is base64
    rather than raw so a byte string that happens to contain a newline (legal
    in ``Configuration.environment_variables``, a list of ``bytes`` values) stays
    on its own line, and so ``bash/build_ch_initramfs.sh`` -- which has no
    ``sed``/``awk`` to lean on -- never has to parse anything more than
    whitespace-separated fields. ``NAME`` is already restricted to
    ``guest_env.NAME_RE`` by :func:`src.utils.guest_env.linux_env_vars`, so it
    is never itself base64 and never contains a space.

    ``None`` (not an empty file) when nothing survives validation, so callers
    can skip writing and injecting a file that would do nothing -- the same
    shape as ``.__nodo_virtiofs`` for a service that declares no shares.
    """
    if not config:
        return None

    kept = guest_env.linux_env_vars(keyvalue.to_dict(config.environment_variables))
    if not kept:
        return None

    lines = [
        f"{name} {base64.b64encode(value).decode('ascii')}"
        for name, value in sorted(kept.items())
    ]
    return ("\n".join(lines) + "\n").encode("ascii")


def inject_guest_envs(
    config: Optional[celaut.Configuration],
    envs_host_path: Path,
    guest_metadata: "GuestMetadata",
    log_prefix: str,
) -> None:
    """Build ``.__nodo_envs`` (if there is anything to put in it) and deliver it.

    The one step of the launch sequence CH and QEMU would otherwise each
    reimplement: both call this the same way, right after the entrypoint
    metadata is staged, so a future change to the sequence (error handling,
    logging, ordering) is made once. A no-op, writing nothing and injecting
    nothing, when :func:`build_guest_envs_file` returns ``None``.
    """
    envs_file_bytes = build_guest_envs_file(config=config)
    if envs_file_bytes is None:
        return
    with open(envs_host_path, "wb") as f:
        f.write(envs_file_bytes)
    guest_metadata.put(host_file=envs_host_path, guest_target=GUEST_ENVS_PATH)
    log.LOGGER(f"{log_prefix} guest env vars injected: {GUEST_ENVS_PATH}")


# Beside the runtime image of an instance: the disk that the instance has, when its
# image is larger than that (#831).
SERVICE_DISK_FILE = "service_disk_bytes"


def record_service_disk(rootfs_path: Path, bundle: dict) -> None:
    """Keep beside the runtime image the disk that the instance has, as ``bundle`` says."""
    value = bundle.get("service_disk_bytes")
    if value:
        (rootfs_path.parent / SERVICE_DISK_FILE).write_text(f"{int(value)}\n", encoding="utf-8")


def runtime_disk_bytes(log_prefix: str, rootfs_path: Path) -> int:
    """Bytes of disk that this instance has, the figure that it is billed for.

    For a service with ``at_init.disk_space`` it is that figure (#831): the image is
    larger by what the node adds. Else it is the size of its own copy of the image.

    Returns 0 if neither can be read, which the launcher reads as "the
    virtualizer did not resolve disk" and falls back to the manifest for -- never
    persisting a zero, since that would bill the instance no disk at all.
    """
    try:
        recorded = rootfs_path.parent / SERVICE_DISK_FILE
        if recorded.is_file():
            return int(recorded.read_text(encoding="utf-8"))
        return int(rootfs_path.stat().st_size)
    except (OSError, ValueError) as e:
        log.LOGGER(
            f"{log_prefix} could not read the disk of the runtime rootfs {rootfs_path} "
            f"({e}); leaving disk_space unresolved."
        )
        return 0
