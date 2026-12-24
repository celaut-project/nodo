"""What a revive needs to know about how an instance was launched (issue #594).

An instance that is started again from its own disk has, on that disk, everything the
guest reads: the configuration, the entrypoint, the environment. What it does not have
is what the *host* decided at launch and wrote nowhere else: which host ports were
assigned to its slots, whether it is published on the host at all, and which peers its
firewall let it reach.

That is kept in a file in the instance's runtime directory, next to the rootfs, and
not in the database, for two reasons. It lives and dies with the disk it describes: a
kill, a burn or the end of a grace period removes the directory and the spec with it,
and nothing has to remember to clean a row. And it holds nothing secret -- the launcher
keeps secrets out of the database on purpose (``_serialize_envs``), and the configuration
that carries them stays where it already was, on the disk.
"""
import base64
import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from protos import celaut_pb2 as celaut
from src.utils import descriptor_file

SPEC_NAME = "launch_spec.json"


@dataclass
class LaunchSpec:
    assigment_ports: Dict[int, int] = field(default_factory=dict)
    by_local: bool = True
    # The bibliography of each one is as in ``rootfs.build_network_resolution``.
    network_resolution: List[celaut.ConfigurationFile.NetworkResolution] = field(default_factory=list)
    # False only in a spec written before the shares were kept here (issue #690): such an
    # instance has a share that a revive cannot rebuild, and it stays not revivable.
    revivable: bool = True
    # The shares of the launch, one dict per mount (the fields of ``virtiofs.SharedMount``).
    # A revive brings them up again from these and does not ask for the authorization
    # again: the exporter can be gone, and a guest does not need it to wake.
    shares: List[dict] = field(default_factory=list)


def spec_path(runtime_dir: Path) -> Path:
    return Path(runtime_dir) / SPEC_NAME


def write(runtime_dir: Path, spec: LaunchSpec) -> None:
    """Write the spec, readable by this user only. Never raises: a launch is not
    failed for a revive that may never be needed -- without the file the instance is
    simply not revivable."""
    from src.utils import logger as log

    try:
        # The digest form, as in the file of the guest: a bibliography has many megabytes.
        envelope = celaut.ConfigurationFile(network_resolution=map(
            descriptor_file.digest_form, spec.network_resolution))
        payload = {
            "assigment_ports": {str(internal): int(external)
                                for internal, external in spec.assigment_ports.items()},
            "by_local": bool(spec.by_local),
            "network_resolution": base64.b64encode(envelope.SerializeToString()).decode("ascii"),
            "revivable": bool(spec.revivable),
            "shares": list(spec.shares),
        }
        path = spec_path(runtime_dir)
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as f:
            json.dump(payload, f)
    except Exception as e:
        log.LOGGER(f"Could not write the launch spec in {runtime_dir}: {e}")


def read(runtime_dir: Path) -> Optional[LaunchSpec]:
    """The spec of the instance whose directory this is, or None if there is none or it
    cannot be read -- which means the instance cannot be revived."""
    try:
        with open(spec_path(runtime_dir), "r", encoding="utf-8") as f:
            payload = json.load(f)
        envelope = celaut.ConfigurationFile()
        envelope.ParseFromString(base64.b64decode(payload.get("network_resolution") or ""))
        for resolution in envelope.network_resolution:
            descriptor_file.known_from_digests(resolution)
        return LaunchSpec(
            assigment_ports={int(internal): int(external)
                             for internal, external in (payload.get("assigment_ports") or {}).items()},
            by_local=bool(payload.get("by_local", True)),
            network_resolution=list(envelope.network_resolution),
            revivable=bool(payload.get("revivable", False)),
            shares=[dict(m) for m in (payload.get("shares") or [])],
        )
    except (OSError, ValueError, TypeError, KeyError):
        return None
    except Exception:
        return None


def record_launch(runtime_dir: Path, assigment_ports: Optional[Dict[int, int]], by_local: bool,
                  network_resolution, shares) -> None:
    """Write the spec of a launch that has just decided all of it.

    A launch with shares keeps them in the spec: a revive brings them up again from
    there (issue #690). Shared by both backends so they agree on what that means.
    """
    write(runtime_dir, LaunchSpec(
        assigment_ports=dict(assigment_ports or {}),
        by_local=by_local,
        network_resolution=list(network_resolution),
        revivable=True,
        shares=[m._asdict() for m in shares.mounts],
    ))


def spec_shares(runtime_dir: Path) -> List[dict]:
    """The shares that the launch of the instance in ``runtime_dir`` recorded (``[]`` if none).

    What a hibernated instance still holds: its runtime state is gone, the spec is not.
    """
    spec = read(runtime_dir)
    return list(spec.shares) if spec else []


def load_for_revive(runtime_dir: Path, rootfs_path: Path, rootfs_read_only: bool,
                    vmachine_id: str) -> Tuple[LaunchSpec, Optional[Path]]:
    """What a revive starts from: the spec, and the metadata disk of a read-only rootfs.

    Raises ``MicroVMError`` if the instance cannot be started again -- no spec, one that
    says it cannot be, or a disk that is not there -- and the caller leaves the directory
    alone: it is all the instance has. Shared by both backends so their checks cannot
    drift apart.
    """
    from src.virtualizers.microvm import rootfs
    from src.virtualizers.microvm.errors import MicroVMError

    spec = read(runtime_dir)
    if spec is None or not spec.revivable:
        raise MicroVMError(f"Instance {vmachine_id} has no launch spec to revive it from.")
    if not Path(rootfs_path).exists():
        raise MicroVMError(f"Instance {vmachine_id} has no disk to revive: {rootfs_path}")
    metadata_disk_path = None
    if rootfs_read_only:
        metadata_disk_path = Path(runtime_dir) / rootfs.METADATA_DISK_NAME
        if not metadata_disk_path.exists():
            raise MicroVMError(
                f"Instance {vmachine_id} has no metadata disk to revive: {metadata_disk_path}")
    return spec, metadata_disk_path
