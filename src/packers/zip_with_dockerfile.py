from __future__ import annotations
import base64
import fcntl
import posixpath
import stat
import zipfile
from typing import Generator, List, Tuple

from src.utils import rates
from src.utils import integer_text
from src.utils import network_domain
from src.utils import quantities
from src.utils import logger as log
import json
import os, shutil, subprocess, platform, sys, uuid
import src.manager.resources as resources
from bee_rpc import client as grpcbb
from bee_rpc.utils import Enviroment, modify_env, block_pointer, hash_types_for_packing
from bee_rpc import buffer_pb2, block_builder
from protos import celaut_pb2 as celaut, pack_pb2, gateway_bee
from protos import registry_pb2
from src.utils.config import ConfigManager
from src.packers.service_json import (
    WORKLOAD_FIELDS, benchmark_at_most_message, populate_environment_workloads)
from src.utils import config_file, keyvalue, notice
from src.identity import schemas, transport_stack
from src.utils.benchmark import parse_benchmark, unrecognised_keys
from src.utils.hashing import (
    BLAKE2B_ID, HASH_SPECS, SHA3_256_ID, get_configured_hash_spec, hash_stream_many,
)
from src.utils.arch_guard import ensure_native_arch
# PACKER_SUPPORTED_ARCHITECTURES lives in the container-free architectures module.
# BUILDCTL_COMMAND/BUILDKIT_ENV point this worker at nodo's own rootless BuildKit
# builder and come from the buildkit_env helper (no container library import), so
# importing this worker never drags a builder into the CH-only runtime.
from src.utils.architectures import PACKER_SUPPORTED_ARCHITECTURES
from src.utils import architecture_match, descriptor_blocks, descriptor_file
from src.utils.buildkit_env import BUILDCTL_COMMAND, BUILDKIT_ENV
from src.utils.filesystem_xattrs import (
    READ_MODE_RO,
    assert_complete_filesystem_metadata,
    describe_mode_type,
    filesystem_metadata_xattrs,
    implicit_directory_metadata,
    is_supported_filesystem_entry_mode,
    metadata_from_lstat,
    metadata_from_tarinfo,
)
from src.utils import policies
from src.utils.shared_filesystems import (
    counts_in_disk,
    declarations_for_filesystem,
    require_room_for_the_image,
)
from src.utils import service_canonical, service_lists
from src.utils.verify import calculate_hashes_by_stream
from src.utils.config import ConfigManager
from src.manager.resources import IOBigData
from src.utils.formal_parts import parts_of

env_manager = ConfigManager()

CACHE = env_manager.get("CACHE")
BLOCKDIR = env_manager.get("BLOCKDIR")
# Defaults keep the local packer working on configs that predate these keys
# (e.g. nodes upgraded from a Docker-free build) — packer.local is opt-in and its
# config section may not exist yet.
# Measured, not guessed. Peak memory has three parts, and the reservation needs
# all three because the block threshold decides which one dominates:
#   * the inlined bytes, at ~5.9x (a real 1.2 GB image: 886 MB inlined, 4950 MB
#     peak). Against the *total* exported size the same measurements ranged from
#     0.6x to 6.3x, which is why nothing here is proportional to that;
#   * ~7 kB per block, which is what a low threshold turns almost every file
#     into (100/400/1600 blocks with nothing inlined: 4.1/6.7/14.4 MB);
#   * a fixed ~30 MB, the worker interpreter itself.
PACKER_MEMORY_SIZE_FACTOR = env_manager.get("PACKER_MEMORY_SIZE_FACTOR", 6.0) or 6.0
PACKER_MEMORY_PER_BLOCK = env_manager.get("PACKER_MEMORY_PER_BLOCK", 10_000) or 10_000
PACKER_MEMORY_OVERHEAD = env_manager.get("PACKER_MEMORY_OVERHEAD", 40_000_000) or 40_000_000
# How long a pack waits for that memory before giving up.
WAIT_FOR_UNLOCK_MEMORY = env_manager.get("packer.WAIT_FOR_UNLOCK_MEMORY", 300) or 300
SAVE_ALL = env_manager.get("SAVE_ALL", False)
MIN_BUFFER_BLOCK_SIZE = env_manager.get("packer.MIN_BUFFER_BLOCK_SIZE")
# Name of the Dockerfile inside the project directory. BuildKit's dockerfile
# frontend defaults to "Dockerfile" too; this only exists to make it overridable.
DOCKERFILE_NAME = env_manager.get("packer.buildkit.DOCKERFILE_NAME", "Dockerfile") or "Dockerfile"

# `service.json` property that asks for a read-only rootfs. Named for what the
# author declares (this service needs nothing writable beyond /tmp), not for the
# xattr it becomes: which image format the node builds is a node-local choice,
# and the manifest deliberately does not reach it. See docs/PACKING.md.
READ_ONLY_FILESYSTEM_KEY = "read_only_filesystem"

# `service.json` property that declares shared filesystems: a list of
# {path, role, tag?, env?, access?, network?}. It becomes the `share` policy
# (src/utils/policies.py) on the directory's ItemBranch. See docs/PACKING.md.
SHARED_FILESYSTEMS_KEY = "shared_filesystems"
_SHARED_ROLES = (policies.ROLE_SHARED, policies.ROLE_GUEST)
_NETWORK_ROLE = policies.ROLE_NETWORK
_SHARED_ENTRY_FIELDS = {"path", "role", "tag", "env", "access", "network", "size"}

# Ensure bee_rpc uses the configured cache and block directories.
if CACHE:
    os.makedirs(CACHE, exist_ok=True)
if BLOCKDIR:
    os.makedirs(BLOCKDIR, exist_ok=True)
    modify_env(cache_dir=CACHE, block_dir=BLOCKDIR)


def _normalize_tar_member_path(name: str) -> str:
    # Tar member names are posix paths, sometimes "./bin/bash", sometimes
    # "bin/bash", sometimes "bin/" for a directory. Normalize to the same
    # "bin/bash" shape recursive_parsing's own (directory + b_name) builds, so
    # a lookup by path always hits. The root entry ("." or "./") normalizes to
    # "" and is filtered out by the caller — it has no corresponding branch.
    normalized = posixpath.normpath(name).lstrip("/")
    return "" if normalized == "." else normalized


class ImageLinkEscapeError(RuntimeError):
    """A symlink of the image points outside the image root."""


def _link_escapes_image(image_path: str, target: str) -> bool:
    # Resolve the target by its text alone, against the image root: an absolute
    # target starts at that root, a relative one at the link's own directory.
    # It escapes if a ".." climbs above the root. Nothing on the packing host
    # is read, so the answer is the same on every host.
    if target.startswith("/"):
        parts = []
    else:
        parts = [p for p in posixpath.dirname(image_path).split("/") if p]
    for segment in target.split("/"):
        if segment in ("", "."):
            continue
        if segment == "..":
            if not parts:
                return True
            parts.pop()
        else:
            parts.append(segment)
    return False


def image_link_target(host_path: str, image_path: str) -> str:
    # The link text exactly as the image has it. The guest resolves it against
    # its own root at run time. Do not resolve it here: realpath follows an
    # absolute target through the packing host's root, so the guest got the
    # host's /etc/alternatives choices (awk -> gawk) and the host's usrmerge
    # (/lib64/ld-linux-x86-64.so.2 -> /usr/lib/...), and the service id
    # changed with the packing host (#485).
    #
    # A link whose target leaves the image root stops the pack: the service
    # must not depend on, or point at, anything outside its own filesystem.
    target = os.readlink(host_path)
    if _link_escapes_image(image_path, target):
        raise ImageLinkEscapeError(
            f"Symlink '{image_path}' -> '{target}' points outside the image root."
        )
    return target


# Every service carries these digests regardless of `hashing.HASH`, so any
# node -- whatever algorithm it is configured with -- can resolve or verify a
# service it did not pack itself (get_service_hex_main_hash falls back to
# SHA3_256; a peer whose hashing.HASH is BLAKE2B needs that entry the same
# way). SHA3_256 is bee-rpc's own block-addressing hash (Enviroment.hash_type)
# and hashing.py's DEFAULT_HASH_NAME; BLAKE2B joins it for the same reason
# verify.py's calculate_hashes does -- so a service stays resolvable if some
# node's hashing.HASH is ever set to it, without a repack.
COMPANION_HASH_IDS = (SHA3_256_ID, BLAKE2B_ID)


def packing_memory_estimate(inline_len: int, block_count: int = 0) -> int:
    """RAM to reserve for a pack, from what it will actually hold.

    An inlined byte is expensive: the filesystem message, its serializations and
    the buffer built from them all coexist at the peak, so each one costs
    several times over. A file stored as a block is streamed to disk and costs
    only its bookkeeping. So an image of mostly large files packs in a fraction
    of what its size suggests, and one of mostly small files in several times
    it -- which is why neither the exported size nor a single factor over it
    predicts anything.

    Both terms are needed because packer.MIN_BUFFER_BLOCK_SIZE decides which one
    dominates: raise it and almost everything is inlined, lower it and almost
    everything is a block.
    """
    return (
        int(float(PACKER_MEMORY_SIZE_FACTOR) * inline_len)
        + int(PACKER_MEMORY_PER_BLOCK) * block_count
        + int(PACKER_MEMORY_OVERHEAD)
    )


def _install_as_block(block_id: bytes, directory: str) -> bytes:
    """Move a freshly built multiblock directory into the block registry.

    Blocks are content-addressed, so an identical filesystem packed twice lands
    on a name that is already there and the second copy is simply dropped. The
    move goes through a temporary name inside the registry so the block appears
    under its own id only once every part of it is in place: a reader that found
    a half-moved directory would expand it into short content with no error.
    """
    destination: str = os.path.join(BLOCKDIR, block_id.hex())
    source: str = directory.rstrip(os.sep)

    if os.path.exists(destination):
        shutil.rmtree(source, ignore_errors=True)
        return block_id

    staging: str = destination + '.tmp-' + uuid.uuid4().hex
    shutil.move(source, staging)
    try:
        os.rename(staging, destination)
    except OSError:
        # Lost the race against another packer storing the same filesystem.
        shutil.rmtree(staging, ignore_errors=True)
        if not os.path.exists(destination):
            raise
    return block_id


class ZipContainerPacker:
    def __init__(self, path, aux_id):
        self.blocks: List[bytes] = []
        # The block the container filesystem is stored as; see parseFilesys.
        self.filesystem_block: bytes = b''
        self.buffer_len: int = 0
        self.inline_len: int = 0
        self.block_count: int = 0
        self.service = pack_pb2.Service()
        # The tree of the container. The bibliography of the service also covers its
        # descriptors (REASON 2.9), so ``save`` stores it as a block after it builds the
        # bibliography.
        self.root_filesystem = None
        # The blocks of the big texts of the dependency services of the workloads.
        self.nested_blocks = descriptor_blocks.NestedBlocks()
        # The HashTag of the metadata that gets the hashes of that block.
        self.filesystem_tag = None
        self.metadata = registry_pb2.Metadata()
        self.path = path
        # `json_object_hook` remembers a key an object repeats, so the objects that
        # become key/value lists can refuse it instead of silently taking the last.
        self.json = json.load(
            open(self.path + "service.json", "r"),
            object_pairs_hook=keyvalue.json_object_hook,
        )
        self.aux_id = aux_id
        self.error_msg = None
        self._tar_metadata_by_path = {}
        self._validate_service_json_shape()

        arch = None
        for a in PACKER_SUPPORTED_ARCHITECTURES:
            if self.json.get('architecture') in a: arch = a[0]

        if not arch: raise Exception("Can't pack this service, not supported architecture.")

        # 1. Architecture detection
        host_arch = platform.machine().lower()
        target_arch = arch
        self.target_arch = arch
        ensure_native_arch(target_arch, context="packer build")

        # 2. Prepare output path
        dest_path = os.path.join(CACHE, self.aux_id, "filesystem")
        os.makedirs(dest_path, exist_ok=True)
        tar_path = os.path.join(CACHE, self.aux_id, "filesystem.tar")

        # 3. Construct secure command
        # BuildKit is driven directly instead of through `docker buildx`: buildx is
        # only a front end for it, and the standalone daemon runs rootless as our
        # own user, so no step of a pack needs sudo. There is no builder to create
        # or bootstrap either — nodo starts buildkitd around the pack
        # (bash/start_buildkit_daemon.sh) with the host network, which is what the
        # old `--network host` buildx builder existed to provide.
        build_cmd = BUILDCTL_COMMAND + [
            "build",
            "--frontend", "dockerfile.v0",
            "--local", f"context={self.path}",
            "--local", f"dockerfile={self.path}",
            "--opt", f"filename={DOCKERFILE_NAME}",
            "--opt", f"platform={target_arch}",
            "--progress", "plain",
            "--no-cache",
            "--output", f"type=tar,dest={tar_path}",
        ]

        # 4. Secure execution
        try:
            log.LOGGER(f"Starting build {target_arch} on host {host_arch}...")
            
            process = subprocess.Popen(
                build_cmd, 
                cwd=self.path, 
                stdout=subprocess.PIPE, 
                stderr=subprocess.STDOUT, 
                text=True,
                env=BUILDKIT_ENV,
                bufsize=1,
                universal_newlines=True
            )

            # TODO yield the logs and show on commands/packer
            full_output = []
            for line in iter(process.stdout.readline, ""):
                line_str = line.strip()
                if line_str:
                    log.LOGGER(line_str)
                    full_output.append(line_str)
            
            process.wait()
            if process.returncode != 0:
                self.error_msg = f"Critical build error: Command {build_cmd} returned non-zero exit status {process.returncode}.\n"
                self.error_msg += "\n".join(full_output)
                log.LOGGER(self.error_msg)
                return

            log.LOGGER(f"Extracting {tar_path} to {dest_path}...")
            import tarfile
            with tarfile.open(tar_path) as tar:
                members = tar.getmembers()
                tar.extractall(path=dest_path, members=members)
                # `tarfile.extractall` only chowns to the tar's uid/gid when run as
                # root; unprivileged (our case, always, now that the builder is
                # rootless) every entry lands owned by us regardless of what the
                # tar says. Those uid/gid values feed the content-addressed service
                # hash, so hashing what's on disk after extraction would make the
                # id depend on who ran the pack. Keep the tar's own metadata
                # instead, keyed by the path as parseContainer will look it up.
                self._tar_metadata_by_path = {
                    _normalize_tar_member_path(member.name): metadata_from_tarinfo(member)
                    for member in members
                    if _normalize_tar_member_path(member.name)
                }
            os.remove(tar_path)

            log.LOGGER("Filesystem export completed successfully.")
            
            # Two sizes, because they answer different questions. `buffer_len`
            # is everything the image holds; `inline_len` is only the part that
            # ends up inside the filesystem message, which is what the pack
            # costs in memory. A file at or over MIN_BUFFER_BLOCK_SIZE is
            # streamed into a block on disk by parseFilesys and never held.
            total_size = 0
            inline_size = 0
            block_count = 0
            for dirpath, _, filenames in os.walk(dest_path):
                for f in filenames:
                    fp = os.path.join(dirpath, f)
                    if not os.path.islink(fp):
                        size = os.path.getsize(fp)
                        total_size += size
                        if size < MIN_BUFFER_BLOCK_SIZE:
                            inline_size += size
                        else:
                            block_count += 1
            self.buffer_len = total_size
            self.inline_len = inline_size
            self.block_count = block_count

        except Exception as e:
            self.error_msg = f"Unexpected error during build: {str(e)}"
            log.LOGGER(self.error_msg)
            return

        # Check first tag for use as name
        self.tag = self.json.get("tag")

    def _validate_service_json_shape(self) -> None:
        resources = self.json.get("resources", {})
        # Read for its side effect: a malformed declaration must be refused here,
        # in __init__, rather than after BuildKit has built the whole image.
        self._read_only_filesystem_requested()
        self._shared_filesystems_declared()
        self._benchmarks()
        # Same reason, and one more: a `pow:` network's `formal` is parsed by the
        # very code that will read it at launch, so an ask that cannot resolve is
        # a pack failure rather than an instance that boots and reaches nothing.
        self._parsed_networks()
        # A transport or a protocol that the node does not know.
        for item in self.json.get('api') or []:
            self._parse_api_layers(item, item.get('port'))

    # ------------------------------------------------------------------ #
    # resources.*.benchmark
    # ------------------------------------------------------------------ #

    def _benchmarks(self) -> dict:
        """``resources.at_init.benchmark``: the per-core minimum the service requires.

        Optional. Only ``at_init`` holds one: ``benchmark`` is a floor, and a floor is
        what ``at_init`` says, so that is the half admission reads (see
        Sysresources.benchmark in contract/celaut.proto). Under ``at_most`` it would carry
        no meaning, so it is refused rather than packed into the service's hash to be
        ignored by every node -- and so is the field's old name.
        """
        res = self.json.get("resources", {})
        for end in ("at_init", "at_most"):
            # Refused rather than ignored: a requirement silently dropped is a service
            # admitted on hardware its author said it cannot run on (#459).
            if "min_benchmark" in (res.get(end) or {}):
                raise ValueError(
                    f"service.json resources.{end}.min_benchmark was renamed to "
                    "resources.at_init.benchmark."
                )
        if "benchmark" in (res.get("at_most") or {}):
            raise ValueError(benchmark_at_most_message("resources"))
        return parse_benchmark(
            (res.get("at_init") or {}).get("benchmark"), "resources.at_init.benchmark"
        )

    # ------------------------------------------------------------------ #
    # read_only_filesystem
    # ------------------------------------------------------------------ #
    def _shared_filesystems_declared(self) -> list:
        """``service.json`` ``shared_filesystems``, type-checked, as a list of dicts.

        Absent or empty is an empty list. Each entry is an object with a string
        ``path`` (absolute, not ``/``) and a ``role`` of ``shared``, ``guest`` or
        ``network``; ``tag``, ``env`` and ``access`` are optional strings. A
        ``network`` role requires a ``network``, the position of the network in the
        ``Service.network`` that this service packs (a JSON integer, or its base 10 text),
        and no other role takes one. ``size``, the bytes of the share, is a JSON integer:
        mandatory for ``shared``, optional for ``network``. One entry of ``network`` with several tags gives one
        network for each tag, so the position counts the networks, not the entries. Nothing is coerced
        and unknown fields are refused: a misspelt ``acces`` silently dropped
        would pack a share with the wrong mode.
        """
        if SHARED_FILESYSTEMS_KEY not in self.json:
            return []

        declared = self.json[SHARED_FILESYSTEMS_KEY]
        where = f"service.json: '{SHARED_FILESYSTEMS_KEY}'"
        if not isinstance(declared, list):
            raise ValueError(
                f"{where} must be a list of objects, got {type(declared).__name__} {declared!r}."
            )

        entries, seen_paths = [], set()
        for index, entry in enumerate(declared):
            at = f"{where}[{index}]"
            if not isinstance(entry, dict):
                raise ValueError(f"{at} must be an object, got {type(entry).__name__} {entry!r}.")
            unknown = sorted(set(entry) - _SHARED_ENTRY_FIELDS)
            if unknown:
                raise ValueError(
                    f"{at} has unknown field(s) {unknown}; "
                    f"allowed: {sorted(_SHARED_ENTRY_FIELDS)}."
                )
            for field in ("tag", "env", "access", "path", "role"):
                if field in entry and not isinstance(entry[field], str):
                    raise ValueError(
                        f"{at}.{field} must be a string, got "
                        f"{type(entry[field]).__name__} {entry[field]!r}."
                    )
            if "path" not in entry or "role" not in entry:
                raise ValueError(f"{at} requires both 'path' and 'role'.")
            if entry["role"] not in (*_SHARED_ROLES, _NETWORK_ROLE):
                raise ValueError(
                    f"{at}.role must be 'shared', 'guest' or 'network', got {entry['role']!r}."
                )
            if entry["role"] == _NETWORK_ROLE:
                if "network" not in entry:
                    raise ValueError(
                        f"{at} has role 'network' and requires a 'network': the position "
                        f"of the service network that scopes the share."
                    )
                entry = {**entry, "network": self._share_network_position(at, entry["network"])}
            elif "network" in entry:
                raise ValueError(
                    f"{at}.network is only valid with role 'network', got role "
                    f"{entry['role']!r}."
                )
            if "size" in entry:
                size = entry["size"]
                if isinstance(size, bool) or not (
                        isinstance(size, int)
                        or (isinstance(size, str) and policies.SIZE_PATTERN.fullmatch(size))) \
                        or not policies.SIZE_PATTERN.fullmatch(str(size)):
                    raise ValueError(
                        f"{at}.size must be the bytes of the share: a base 10 integer larger "
                        f"than 0, got {size!r}."
                    )
                entry = {**entry, "size": int(size)}
            path = posixpath.normpath(entry["path"])
            if not entry["path"].startswith("/") or path in ("/", "//"):
                raise ValueError(
                    f"{at}.path must be an absolute path to a directory other than "
                    f"the root, got {entry['path']!r}."
                )
            if path in seen_paths:
                raise ValueError(f"{at}.path {path!r} is declared twice.")
            seen_paths.add(path)
            entries.append({**entry, "path": path})
        return entries

    def _share_network_position(self, at: str, value) -> int:
        """The ``network`` of a shared filesystem as a position in ``Service.network``.

        A JSON integer, or its base 10 text with no sign and no leading zero. The service
        must have a network at that position: a network share is a channel inside that
        network, so the service must declare it.
        """
        if isinstance(value, bool) or not (
                isinstance(value, int)
                or (isinstance(value, str) and policies.POSITION_PATTERN.fullmatch(value))):
            raise ValueError(
                f"{at}.network must be the position of a network of the service: a base 10 "
                f"integer with no sign and no leading zero, got {value!r}."
            )
        position = int(value)
        if position < 0 or not policies.POSITION_PATTERN.fullmatch(str(position)):
            raise ValueError(
                f"{at}.network must be the position of a network of the service: a base 10 "
                f"integer with no sign and no leading zero, got {value!r}."
            )
        count = len(self._parsed_networks())
        if position >= count:
            raise ValueError(
                f"{at}.network {position} is not the position of a network of the service: "
                f"it packs {count} network(s), numbered from 0 (one entry of 'network' gives one "
                f"network for each of its tags). A network share is a channel inside that "
                f"network, so the service must declare it."
            )
        return position

    def _apply_shared_filesystems(
        self,
        root_filesystem: celaut.Service.Container.Filesystem,
    ) -> None:
        """Translate ``shared_filesystems`` into ``share`` policies on the directories' branches.

        The directory must already exist in the image: it is not created here, so
        the author decides its owner, mode and content in the Dockerfile. Absent or
        empty writes nothing, so no existing service gets a new id.

        The result goes through ``declarations_for_filesystem`` so every rule of
        ``src/utils/shared_filesystems.py`` (exclusivity, no nesting, unique names,
        tag and env formats) applies unchanged.
        """
        entries = self._shared_filesystems_declared()
        if not entries:
            return

        for entry in entries:
            filesystem, branch = root_filesystem, None
            for name in entry["path"].strip("/").split("/"):
                branch = next((b for b in filesystem.branch if b.name == name), None)
                if branch is None or not branch.HasField("filesystem"):
                    raise ValueError(
                        f"service.json: '{SHARED_FILESYSTEMS_KEY}' path {entry['path']!r} "
                        f"is not a directory in the image. Create it in the Dockerfile "
                        f"(e.g. RUN mkdir -p {entry['path']}); the packer does not."
                    )
                filesystem = branch.filesystem

            value = policies.share_value(
                role=entry["role"],
                access=entry["access"].strip().lower() if "access" in entry else None,
                tag=entry["tag"].strip() if "tag" in entry else None,
                env=entry["env"].strip() if "env" in entry else None,
                network=entry["network"] if "network" in entry else None,
                size=entry["size"] if "size" in entry else None,
            )
            policies.set_policy(branch.policies, policies.make(policies.SHARE, value))

        try:
            declarations_for_filesystem(root_filesystem, None)
        except ValueError as e:
            raise ValueError(f"service.json: invalid shared-filesystem declaration: {e}") from e

    def _read_only_filesystem_requested(self) -> bool:
        """Whether ``service.json`` asked for a read-only rootfs.

        The declaration is a plain boolean, and only a boolean. A string
        ``"true"`` is the shape most likely to be written by hand or emitted by a
        templating layer, and JSON can express the real thing, so accepting it
        would mean quietly accepting ``"false"`` as truthy too -- building a
        service the opposite way round from the one its author declared, which is
        the exact failure ``read_mode``'s own strictness exists to prevent (see
        ``src/utils/filesystem_xattrs.read_mode``).
        """
        if READ_ONLY_FILESYSTEM_KEY not in self.json:
            return False

        value = self.json[READ_ONLY_FILESYSTEM_KEY]
        if not isinstance(value, bool):
            raise ValueError(
                f"service.json: '{READ_ONLY_FILESYSTEM_KEY}' must be a JSON boolean "
                f"(true or false), got {type(value).__name__} {value!r}. It decides "
                f"whether the node builds a writable ext4 or an immutable image, so "
                f"it is not inferred from a truthy value."
            )
        return value

    @staticmethod
    def _apply_entry_metadata(
        root_filesystem: celaut.Service.Container.Filesystem,
    ) -> None:
        """Declare ``entry_metadata`` on the **root** ``Filesystem``, always.

        The principle of ``read_mode`` ("absent writes nothing") does not apply here.
        The packer always writes the seven metadata keys on every entry
        (``filesystem_metadata_xattrs`` in ``recursive_parsing``), and a node reads
        xattrs only when the root declares the setting. So the policy is always
        written: without it the node would ignore the keys, and refuse the service.
        The value is empty. Nested filesystems get no policy: the setting is for the
        root only.
        """
        policies.set_policy(
            root_filesystem.policies,
            policies.make(policies.ENTRY_METADATA, b""),
        )

    def _apply_read_only_filesystem(
        self,
        root_filesystem: celaut.Service.Container.Filesystem,
    ) -> None:
        """Translate ``read_only_filesystem: true`` into the tree's ``read_mode`` policy.

        Set on the **root** ``Filesystem`` only -- the one ``Container.filesystem``
        points at. A nested ``Filesystem`` (a subdirectory, reached through
        ``ItemBranch.item.filesystem``) is not separately mounted, and the proto
        comment added in 84e9974c says a ``read_mode`` on one describes nothing;
        ``src/virtualizers/microvm/build.py`` reads the root's and ignores the rest.
        Writing it deeper would be inert at best and misleading at worst.

        Absent or false writes **nothing**, rather than ``read_mode="rw"``. Absent
        already means ``rw`` everywhere that reads it, and the tree is hashed into
        the service id -- so writing the default would give every existing service a
        new id on its next repack, for no change in meaning.
        """
        if not self._read_only_filesystem_requested():
            return

        # A read-only service may take part in shares, in each role: the build makes
        # the seed image of a share from the staged tree, and the service mounts its
        # shares read-only.

        # Per-entry metadata is mandatory for ro (assert_complete_filesystem_metadata
        # in src/utils/filesystem_xattrs.py refuses the build otherwise). Nothing to
        # emit here: _apply_entry_metadata has declared the setting, and recursive_parsing already calls
        # filesystem_metadata_xattrs on every branch it creates, root and
        # nested alike, and that writes all of FILESYSTEM_METADATA_KEYS at once. The
        # gate exists for trees from other packers, and for services packed before
        # the metadata contract. Asserted here anyway, so that if that ever stops
        # being true the packer says so instead of shipping a service every node
        # will refuse.
        try:
            assert_complete_filesystem_metadata(root_filesystem, None)
        except ValueError as e:
            raise ValueError(
                f"service.json: '{READ_ONLY_FILESYSTEM_KEY}' is true but the packed "
                f"tree is missing required per-entry filesystem metadata: {e}"
            ) from e

        policies.set_policy(
            root_filesystem.policies,
            policies.make(policies.READ_MODE, READ_MODE_RO.encode("utf-8")),
        )

    def _write_architecture(self) -> None:
        """Write the formal of the most general architecture that the binaries meet (REASON.md
        of ``contract/descriptors/architectures``). A node matches it with the formals that it
        announces. For AArch64 it is the one that reads the page size when it runs."""
        self.service.container.architecture.CopyFrom(
            architecture_match.most_general_descriptor(self.target_arch))

    @staticmethod
    def _refuse_init_xattrs(init: dict) -> None:
        """``init.xattrs`` was removed (#670): the node never read it, and a setting of
        the start is a policy now. Refused, not ignored, so an operator who set one
        learns that it is not written."""
        if "xattrs" in init:
            raise ValueError(
                "service.json: 'init.xattrs' was removed. The node never read it. A "
                "setting of the start is a policy, and no such setting is defined yet."
            )

    def _refuse_config_file_entry(self, root_filesystem) -> None:
        """The setting config-file is in the init by now (``parseConfigFile``). The image must
        not have an entry at its path: a node refuses that service."""
        try:
            config_file.reject_entry(
                config_file.path_of_policies(self.service.container.init.policies),
                root_filesystem)
        except ValueError as e:
            raise ValueError(f"service.json: {e}") from e

    def parseConfigFile(self):
        """The setting ``config-file`` (#712): where the node writes the configuration file.

        There is no default. ``service.json`` asks for it with ``"config_file": true``; no
        key, or ``false``, writes no setting, and the node gives the instance no
        configuration file. The packer writes the value ``/__config__``. The key
        ``config_declaration`` was removed: the packer ignores it.
        """
        setting = config_file.setting_from_json(self.json.get(config_file.JSON_KEY))
        if setting is not None:
            policies.set_policy(self.service.container.init.policies, setting)

    def parseNotice(self):
        """The setting ``notice`` (#645): where the service reads the notices of the node.

        There is no default. ``service.json`` asks for it with ``"notice": true``; no key, or
        ``false``, writes no setting. A service with the setting that never reads
        ``/dev/hvc0`` makes the node wait at each stop. The key ``notice_declaration`` was
        removed: it is refused, not ignored, so an author who set it learns that it is not
        written.
        """
        if notice.REMOVED_JSON_KEY in self.json:
            raise ValueError(
                f"service.json: '{notice.REMOVED_JSON_KEY}' was removed. Use "
                f"'{notice.JSON_KEY}': true to ask for the notice."
            )
        setting = notice.setting_from_json(self.json.get(notice.JSON_KEY))
        if setting is not None:
            policies.set_policy(self.service.container.init.policies, setting)

    def parseNodeProtocolStack(self):
        """The protocols that the service expects from the node (#648).

        ``service.json`` gives ``uses_gateway``, a boolean. With ``true``, the packer
        writes the stack of the gateway (http2, grpc, bee-rpc, celaut-gateway). This
        declares that the service can use all the RPCs. With no key or ``false``, the
        stack is empty: the service does not use the gateway of the node, so it does
        not modify its resources and does not request a dependency execution. The node
        gives it no access to the gateway.
        """
        if 'node_protocol_stack' in self.json:
            raise ValueError(
                "service.json: 'node_protocol_stack' is not a key. Use 'uses_gateway': "
                "true or false."
            )
        uses_gateway = self.json.get('uses_gateway', False)
        if not isinstance(uses_gateway, bool):
            raise ValueError(
                f"service.json: 'uses_gateway' must be true or false, got "
                f"{type(uses_gateway).__name__} {uses_gateway!r}."
            )
        if uses_gateway:
            self.service.container.node_protocol.extend(
                transport_stack.layers_of_stack(transport_stack.gateway_protocol_stack())
            )

    def parseContainer(self):
        def _normalize_path_segments(raw_path):
            if isinstance(raw_path, str):
                raw_items = [raw_path]
            else:
                raw_items = [str(item) for item in raw_path]

            normalized = []
            for item in raw_items:
                for segment in item.split("/"):
                    clean = segment.strip()
                    if clean:
                        normalized.append(clean)
            return normalized

        def parseFilesys() -> None:
            # File system is already exported to filesystem/ by BuildKit
            # Add filesystem data to filesystem buffer object.
            def recursive_parsing(directory: str) -> celaut.Service.Container.Filesystem:
                host_dir = CACHE + self.aux_id + "/filesystem"
                filesystem = celaut.Service.Container.Filesystem()
                # Sorted by the bytes of the name (contract/celaut.proto): the order of the
                # file system must not change the id.
                for b_name in sorted(os.listdir(host_dir + directory), key=os.fsencode):
                    if b_name == '.wh..wh..opq':
                        # https://github.com/opencontainers/image-spec/blob/master/layer.md#opaque-whiteout
                        continue
                    branch = celaut.Service.Container.Filesystem.ItemBranch()
                    branch.name = os.path.basename(b_name)
                    branch_host_path = host_dir + directory + b_name
                    try:
                        branch_stat = os.lstat(branch_host_path)
                    except OSError as e:
                        raise RuntimeError(
                            f"Unable to read filesystem metadata for '{directory + b_name}': {e}"
                        ) from e

                    if not is_supported_filesystem_entry_mode(branch_stat.st_mode):
                        raise RuntimeError(
                            "Unsupported filesystem entry type for "
                            f"'{directory + b_name}': "
                            f"{describe_mode_type(branch_stat.st_mode)} "
                            f"(mode={oct(branch_stat.st_mode)})"
                        )
                    # Prefer the tar's own record of this entry over the extracted
                    # copy on disk: extractall only restores uid/gid from the tar
                    # when run as root, so an unprivileged extraction (always, now
                    # that the builder is rootless) would otherwise stamp the
                    # content-addressed hash with the packer's own uid/gid instead
                    # of the image's. A directory tarfile only created implicitly,
                    # as a deeper entry's parent, has no member of its own; every
                    # packer fabricates the same synthetic metadata for it. Anything
                    # else missing from the tar (there should be nothing) falls back
                    # to the previous, best-effort behavior.
                    tar_metadata = self._tar_metadata_by_path.get((directory + b_name).lstrip("/"))
                    if tar_metadata is not None:
                        branch_metadata = tar_metadata
                    elif stat.S_ISDIR(branch_stat.st_mode):
                        branch_metadata = implicit_directory_metadata()
                    else:
                        branch_metadata = metadata_from_lstat(branch_stat)
                    keyvalue.from_dict(
                        branch.xattrs, filesystem_metadata_xattrs(branch_metadata)
                    )

                    # It's a link.
                    if os.path.islink(branch_host_path):
                        branch.link.dst = directory + b_name
                        branch.link.src = image_link_target(
                            branch_host_path, directory + b_name
                        )
                    # Device node (block/char): represent as file placeholder and recover via xattrs in CH build.
                    elif branch_metadata.is_device:
                        branch.file = b""
                    # It's a file.
                    elif os.path.isfile(branch_host_path):
                        if os.path.getsize(branch_host_path) < MIN_BUFFER_BLOCK_SIZE:
                            with open(branch_host_path, 'rb') as file:
                                branch.file = file.read()
                        else:
                            block_hash, _ = block_builder.create_block(
                                file_path=branch_host_path,
                                copy=True
                            )
                            # No hash type in the pointer: the filesystem is stored as
                            # a block of its own, so these sit one level down and take
                            # their types from the pointer that names it. An image of
                            # a few thousand large files would otherwise repeat the
                            # same 32 bytes a few thousand times for no information.
                            branch.file = block_pointer(
                                block_id=block_hash, omit_types=True
                            ).SerializeToString()
                            if block_hash not in self.blocks:
                                self.blocks.append(block_hash)
                    # It's a folder.
                    elif os.path.isdir(branch_host_path):
                        branch.filesystem.CopyFrom(
                            recursive_parsing(directory=directory + b_name + '/')
                        )
                    else:
                        raise RuntimeError(
                            "Unsupported filesystem entry kind for "
                            f"'{directory + b_name}' after metadata capture."
                        )
                    filesystem.branch.append(branch)
                return filesystem
            root_filesystem = recursive_parsing(directory="/")
            # Before read_only: its refusal of an exported share reads these policies.
            self._apply_shared_filesystems(root_filesystem)
            # Before read_only: its assert_complete_filesystem_metadata needs it.
            self._apply_entry_metadata(root_filesystem)
            self._apply_read_only_filesystem(root_filesystem)
            # The same reader as the node's: the packer does not pack a service that a
            # node refuses (#670).
            try:
                declarations_for_filesystem(root_filesystem, None)
            except ValueError as e:
                raise ValueError(f"service.json: invalid policy: {e}") from e
            self._refuse_config_file_entry(root_filesystem)

            self.root_filesystem = root_filesystem

        res = self.json.get('resources', {})

        # 0 is considered as no limit.

        # Extract at_init and at_most resource configurations
        at_init = res.get("at_init", {})
        at_most = res.get("at_most", {})

        # Extract initial values with defaults
        init_blkio_weight = int(at_init.get("blkio_weight", 0))
        init_cpu_period   = int(at_init.get("cpu_period", 0))
        init_cpu_quota    = int(at_init.get("cpu_quota", 0))
        init_mem_limit    = int(at_init.get("mem_limit", 10_000_000))       # 10MB by default
        init_disk_space   = int(at_init.get("disk_space", 2_000_000_000))   # 2GB by default

        # Ensure at_most values are at least as high as at_init
        most_blkio_weight = max(init_blkio_weight, int(at_most.get("blkio_weight", 0)))
        most_cpu_period   = max(init_cpu_period, int(at_most.get("cpu_period", 0)))
        most_cpu_quota    = max(init_cpu_quota, int(at_most.get("cpu_quota", 0)))
        most_mem_limit    = max(init_mem_limit, int(at_most.get("mem_limit", 10_000_000)))       # 10MB by default
        most_disk_space   = max(init_disk_space, int(at_most.get("disk_space", 2_000_000_000)))   # 2GB by default

        # The resources in the local shape, then as repeated Quantity (the formals of
        # contract/descriptors/quantities/). blkio_weight has no formal in the
        # contract, so it does not go into the service.
        r = registry_pb2.Resources()
        r.at_init.cpu_period = init_cpu_period
        r.at_init.cpu_quota = init_cpu_quota
        r.at_init.mem_limit = init_mem_limit
        r.at_init.disk_space = init_disk_space

        r.at_most.cpu_period = most_cpu_period
        r.at_most.cpu_quota = most_cpu_quota
        r.at_most.mem_limit = most_mem_limit
        r.at_most.disk_space = most_disk_space
        if init_blkio_weight or most_blkio_weight:
            log.LOGGER("service.json resources.*.blkio_weight has no formal in the contract; "
                       "it is not in the service.")

        # Minimum per-core benchmark scores. A score is a Quantity with the formal of
        # its benchmark, so a key with no formal cannot be written: it is refused.
        init_benchmark = self._benchmarks()
        unknown = sorted(k for k in init_benchmark if k not in quantities.BENCHMARK_FORMALS)
        if unknown:
            raise ValueError(
                "service.json resources.at_init.benchmark declares primitive(s) that have "
                f"no formal of a benchmark: {', '.join(unknown)}.")
        keyvalue.from_dict(r.at_init.benchmark, init_benchmark)
        # A service with shares takes the disk descriptor with shares, and its shares
        # are a part of at_init.disk_space (#970).
        declarations = [] if self.root_filesystem is None else declarations_for_filesystem(
            self.root_filesystem, None)
        shares = any(map(counts_in_disk, declarations))
        if shares:
            require_room_for_the_image(declarations, r.at_init.disk_space)
        quantities.set_container(
            self.service.container.resources, r.at_init, r.at_most, shares=shares)

        # Descendant workloads, in conjunctive normal form (an AND of clauses, each an
        # OR of groups). `initial_environment_workload` is the load the service needs to
        # start: admission and cost. `possible_environment_workload` is what it can ask
        # for later: admission only. Interpreted at launch time by
        # src.utils.cost_functions.workload_admission and priced by
        # src.utils.cost_functions.start_funding, not here -- this only serializes the
        # declaration.
        for field, _camel_case in WORKLOAD_FIELDS:
            populate_environment_workloads(
                getattr(self.service, field),
                self.json.get(field, []),
                self.nested_blocks,
                field,
            )


        # Entrypoint
        init = self.json.get("init", {})
        if not isinstance(init, dict):
            init = {}

        entry_path = _normalize_path_segments(init.get("entry_path", []))
        if not entry_path and self.json.get("entrypoint"):
            # Legacy compatibility: map service.json entrypoint -> container.init.entry_path
            entry_path = _normalize_path_segments(self.json.get("entrypoint"))
        self.service.container.init.entry_path.extend(entry_path)
        self._refuse_init_xattrs(init)
        
        # Arch
        
        self._write_architecture()
        self.parseConfigFile()
        self.parseNotice()
        self.parseNodeProtocolStack()

        # `envs` names the variables the service asks for, each with the format "any"
        # (contract/descriptors/environment_formats/any.descriptor): a format is a
        # Descriptor with a part, never an empty one. It is a list of names, or an object
        # {name: description}: the description says to a person what the variable is for.
        envs = self.json.get('envs') or []
        if isinstance(envs, list):
            descriptions = dict.fromkeys(envs, "") if all(
                isinstance(name, str) for name in envs) else None
        elif isinstance(envs, dict):
            keyvalue.check_json_object(envs, 'envs')
            descriptions = dict(envs)
        else:
            descriptions = None
        if descriptions is None or not all(
                name and isinstance(text, str) for name, text in descriptions.items()):
            raise ValueError(
                "service.json 'envs' must be a list of non-empty variable names, or an "
                "object {name: description}.")
        keyvalue.from_dict(
            self.service.container.environment_variables,
            {name: descriptor_file.load_message("environment_formats/any.descriptor")
             for name in descriptions},
        )
        for entry in self.service.container.environment_variables:
            entry.description = descriptions[entry.key]
        
        # Expected Gateway.
        
        parseFilesys()
        # Add container metadata to the global metadata. ``save`` writes the hashes of the
        # filesystem: the block does not exist yet.
        container_tag = self.metadata.hashtag.attr_hashtag.add(
            key=celaut.Service.DESCRIPTOR.fields_by_name["container"].number)
        self.filesystem_tag = container_tag.value.add().attr_hashtag.add(
            key=celaut.Service.Container.DESCRIPTOR.fields_by_name["filesystem"].number
        ).value.add()

    def parseApi(self):

        if not self.json.get('api'): return
        
        for item in self.json.get('api'):  # iterate slots.
            slot = celaut.Service.Api.Slot()
            slot.port = item.get('port')
            # The transport is the root of the tree of the slot, and the stack of the
            # application is one path above it (Service.Api.Slot.protocol).
            slot.protocol.extend(transport_stack.layers_of_stack(
                self._parse_api_layers(item, slot.port)))
            # `gas_amount_per_call` was renamed to `mu_per_call` with the pricing
            # rework. Rejecting the old key rather than ignoring it is deliberate: a
            # service.json that still uses it would otherwise pack with no per-call
            # price at all, i.e. silently free.
            if "gas_amount_per_call" in item:
                raise ValueError(
                    f"service.json api slot port={slot.port}: 'gas_amount_per_call' was "
                    "renamed to 'mu_per_call' (amounts in MU, the node's unit of account). "
                    "See docs/PRICING.md."
                )
            keyvalue.check_json_object(item.get("mu_per_call"), f"api[{slot.port}].mu_per_call")
            # Each price is a Rate of the formal `call` (prices/service/call): its
            # scope is the name of the method, its target the path of the slot.
            rates.set_call_rates(slot, {
                method: str(amount_mu)
                for method, amount_mu in item.get("mu_per_call", {}).items()
            })
            self._parse_slot_policies(item, slot)
            self.service.api.slot.append(slot)
        service_lists.check_ports(self.service.api.slot, "service.json api")
        self.service.api.slot.sort(key=lambda slot: slot.port)

    def _parse_slot_policies(self, item, slot):
        """The ``policies`` object of an api slot -> the policies of the slot (#669).

        ``{"access": "any", "tunnel_auth": "address", "wake": "on_tunnel"}``: only these
        keys. The result is judged by the same reader as the node, so the packer cannot
        write a slot that a node refuses.
        """
        declared = item.get("policies")
        if declared is None:
            return
        where = f"service.json api slot port={slot.port}: 'policies'"
        if not isinstance(declared, dict):
            raise ValueError(f"{where} must be an object.")
        unknown = sorted(set(declared) - {policies.ACCESS, policies.TUNNEL_AUTH, policies.WAKE})
        if unknown:
            raise ValueError(f"{where} has unknown key(s) {unknown}.")
        for name, value in declared.items():
            if not isinstance(value, str):
                raise ValueError(f"{where}: '{name}' must be a string.")
            policies.set_policy(slot.policies, policies.make(name, value.encode("utf-8")))
        try:
            policies.slot_access(slot)
        except policies.PolicyError as e:
            raise ValueError(f"service.json {e}") from None

    def _parse_api_layers(self, item, port) -> list:
        """All the protocols of an api slot, from the transport to the top layer."""
        return [self._parse_api_transport(item, port),
                *self._parse_api_protocol_stack(item, port)]

    def _parse_api_transport(self, item, port):
        """An api slot's ``transport`` -> its descriptor. The default is ``tcp``. A transport
        with no formal names nothing, so a name that the node does not know is refused."""
        names = item.get("transport")
        if names is None:
            names = ["tcp"]
        if isinstance(names, str):
            names = [names]
        if not isinstance(names, list) or not names:
            raise ValueError(
                f"service.json api slot port={port}: 'transport' must be a non-empty string or list of strings."
            )
        names = [str(name) for name in names if str(name).strip()]
        if len(names) > 1:
            raise ValueError(
                f"service.json api slot port={port}: 'transport' names more than "
                "one transport. One port is one transport."
            )
        if not names:
            raise ValueError(
                f"service.json api slot port={port}: 'transport' contains no valid tags."
            )
        transport = transport_stack.transport_descriptor(names[0])
        if not len(parts_of(transport)):
            raise ValueError(
                f"service.json api slot port={port}: the node knows no transport "
                f"{names[0]!r}. Use tcp or udp."
            )
        return transport

    def _parse_api_protocol_stack(self, item, port):
        """An api slot's ``protocol`` or ``protocol_stack`` -> the protocols above its
        transport, from the bottom layer to the top.

        ``protocol`` is one declaration (:meth:`_parse_protocol`). ``protocol_stack`` is a
        list of them, read like a network's ``protocol_stack``: a slot whose layers are not
        all in the catalogue needs it. A slot declares one key or the other, not both. A
        slot with none says only its transport.
        """
        if 'protocol_stack' not in item:
            if item.get('protocol') is None:
                return []
            return self._parse_protocol(item['protocol'], f"api slot port={port}: 'protocol'")
        if 'protocol' in item:
            raise ValueError(
                f"service.json api slot port={port}: declare 'protocol' or "
                "'protocol_stack', not both."
            )
        stack = item['protocol_stack']
        if not isinstance(stack, list) or not stack:
            raise ValueError(
                f"service.json api slot port={port}: 'protocol_stack' must be a "
                "non-empty list of protocol descriptors (bottom layer first)."
            )
        return [
            protocol for index, declaration in enumerate(stack)
            for protocol in self._parse_protocol(
                declaration, f"api slot port={port}: 'protocol_stack'[{index}]")
        ]

    # ------------------------------------------------------------------ #
    # network
    # ------------------------------------------------------------------ #
    def _parse_protocol(self, declaration, where: str) -> list:
        """One declaration of a protocol -> its ``celaut.Descriptor`` list, from the bottom
        layer to the top (``transport_stack.layers_of_stack`` makes the ``Layer`` tree).

        The same declaration is a network's ``protocol_stack`` entry and an api slot's, so
        one function reads the two. It has one of these forms:

        - A list of names (``["http2", "grpc"]``): one layer for each name, with the
          formal of its file in ``contract/descriptors/protocols/``.
        - An object (``{"formal": {...}}``): one layer, for a
          protocol that the catalogue does not have.

        A protocol with no formal names nothing, so the packer refuses it: a name that the
        catalogue does not have, and an object with no ``formal``.
        """
        if isinstance(declaration, dict):
            return [self._parse_protocol_descriptor(declaration, where)]
        if not isinstance(declaration, list) or not declaration:
            raise ValueError(
                f"service.json {where}: must be a non-empty list of names, or an object "
                f"with 'formal', got {type(declaration).__name__} {declaration!r}."
            )
        return [self._catalogue_protocol(name, where) for name in declaration]

    def _catalogue_protocol(self, name, where: str):
        try:
            return transport_stack.catalogue_protocol(name)
        except KeyError:
            raise ValueError(
                f"service.json {where}: the catalogue has no protocol {name!r} "
                "(contract/descriptors/protocols/). Use a name of the catalogue, or an "
                "object with the 'formal' of the protocol."
            ) from None

    def _parse_protocol_descriptor(self, declaration, where: str):
        """The object form of a protocol -> one ``celaut.Descriptor``."""
        unsent = sorted(key for key in ('tags', 'prose') if key in declaration)
        if unsent:
            raise ValueError(
                f"service.json {where}: {', '.join(repr(k) for k in unsent)} are not sent: a "
                "protocol is its 'formal' only. Remove them."
            )
        if not declaration.get('formal'):
            raise ValueError(
                f"service.json {where}: the object has no 'formal'. The formal says what the "
                "protocol is."
            )
        protocol = celaut.Descriptor()

        # The authoring text becomes parts, in catalog form: the bibliography of the
        # service is written for them in ``save``.
        written = self._parse_formal(declaration['formal'], f"{where}: 'formal'")
        parts_of(protocol).extend(parts_of(descriptor_file.as_message(
            descriptor_file.DescriptorFile([], "", written))))

        return protocol

    def _parse_formal(self, declaration, where: str) -> bytes:
        """A flat ``{key: value}`` object -> the ``formal`` bytes every reader expects.

        Written by ``node_identity.component_formal`` rather than joined here: that
        function sorts the keys, and a ``formal`` is compared by its text (as parts) by
        everything that reads one (``descriptor_file.equal``, `match_networks`), so two
        service.json files declaring the same parameters in a different key order
        have to pack to the same bytes. Building them anywhere else would be a
        second encoder to keep in step with the comparison.

        Values are strings and only strings. JSON can hold a number, and a
        cumulative-difficulty value stopped fitting in an IEEE double long ago --
        accepting `1.2e19` here would mean packing a rounded requirement that no
        peer can satisfy, with nothing in the spec showing where the digits went.
        Quoting the value costs the author one pair of quotes and keeps what was
        written and what was packed the same string.

        The result is read back with ``parse_component_formal`` before it is
        returned: that is the function every consumer will use on these bytes, so a
        key carrying an ``=`` or a newline is caught while the author is still
        looking at their service.json rather than at a launch that fails.
        """
        from src.identity.node_identity import (
            ComponentFormalError,
            component_formal,
            parse_component_formal,
        )

        if not isinstance(declaration, dict):
            raise ValueError(
                f"service.json {where}: must be an object of string key/value pairs, "
                f"got {type(declaration).__name__} {declaration!r}."
            )

        for key, value in declaration.items():
            if not isinstance(key, str) or not key:
                raise ValueError(
                    f"service.json {where}: keys must be non-empty strings, got {key!r}."
                )
            if not isinstance(value, str):
                raise ValueError(
                    f"service.json {where}: value of {key!r} must be a string, got "
                    f"{type(value).__name__} {value!r}. A formal body is text "
                    f"(key=value lines); a JSON number would be re-spelled on the way "
                    f"in, and large integers -- cumulative work, for one -- do not "
                    f"survive that intact."
                )

        formal = component_formal(declaration)
        try:
            parse_component_formal(formal)
        except ComponentFormalError as e:
            raise ValueError(
                f"service.json {where}: not a readable key=value body: {e}"
            ) from None
        return formal

    def _parsed_networks(self) -> List[celaut.Service.Network]:
        """``service.json``'s ``network`` entries as ``Service.Network`` messages.

        Pure: called once from ``_validate_service_json_shape`` (so a malformed
        declaration is refused in ``__init__``, before BuildKit spends minutes
        building an image for a service that cannot be published) and again from
        ``parseNetwork`` for the messages themselves.

        ``tags`` is read ``[]``-style, so its absence raises ``KeyError`` -- only
        earlier. The packer reads no other text of an entry.

        A `formal` this does **not** understand is still packed: the vocabulary of a
        communication domain belongs to the domain, not to the packer, and #366's
        contract is that unrecognized keys are preserved and enforced by nobody. The
        one vocabulary it does read is ``pow.``, and only when a ``pow:`` tag is
        present *and* a ``formal`` was declared: an empty ``formal`` under a ``pow:``
        tag is the legitimate "any peer on this chain" an ancestor declares when it
        grants a whole chain rather than one instance of it, so refusing it here
        would refuse the parents of the very services this exists for.
        """
        networks: List[celaut.Service.Network] = []
        if not self.json.get('network'):
            return networks

        for index, json_network in enumerate(self.json.get("network", [])):
            if not isinstance(json_network, dict):
                raise ValueError(
                    f"service.json network[{index}]: each entry must be an object, got "
                    f"{type(json_network).__name__} {json_network!r}."
                )
            tags = json_network['tags']
            self._refuse_wildcard_hostnames(tags, index)
            formal = b""

            # Absent `formal` writes nothing -- not empty bytes, which is what an
            # unconditional assignment would leave. Both are the same on the wire
            # for a proto3 scalar, and this keeps it that way by construction: the
            # spec is hashed into the service id, and a service that did not
            # declare one must keep the id it has.
            if 'formal' in json_network:
                formal = self._parse_formal(
                    json_network['formal'], f"network[{index}]: 'formal'"
                )
                self._validate_formal_templates(formal, index)

            stack = [
                protocol for stack_index, declaration in enumerate(
                    json_network.get('protocol_stack', []) or [])
                for protocol in self._parse_protocol(
                    declaration, f"network[{index}]: 'protocol_stack'[{stack_index}]")
            ]

            # One tag is one domain (celaut.proto, Service.Network.domain): an entry
            # with more tags gives one network for each tag, with the same formal and
            # the same protocol.
            for tag in tags:
                if not str(tag).strip():
                    # An empty tag names no destination. Refuse it here, where the author
                    # reads service.json, and not as a name of a celaut instance.
                    raise ValueError(
                        f"service.json network[{index}]: tag {tag!r} is empty. A tag names "
                        "a destination: '*', 'pow:<chain>', a host name or a name."
                    )
                network = celaut.Service.Network()
                try:
                    network.domain.CopyFrom(network_domain.from_service_json(
                        str(tag), formal, first_block=network_domain.first_block_of(str(tag))))
                except ValueError as e:
                    raise ValueError(f"service.json network[{index}] (tag {tag!r}): {e}") from None
                # The tree starts at the transport, as the tree of a slot does.
                if stack:
                    network.protocol.extend(transport_stack.layers_of_stack(
                        [transport_stack.transport_descriptor("tcp"), *stack]))
                keys = network_domain.template_keys_of_value(network.domain.value)
                if keys:
                    network.policies.append(network_domain.template_setting(keys))
                self._validate_pow_network(network, index, has_formal='formal' in json_network)
                self._validate_network_ports(network, index)
                networks.append(network)

        return networks

    def _refuse_wildcard_hostnames(self, tags, index: int) -> None:
        """A tag shaped ``*.example.com`` is a glob, and the resolver has no globs (#391).

        Refused here, where the author is looking at the text, rather than at launch:
        such a tag is lowercase and dotted, so it passed the hostname heuristic in
        ``resolve_network`` and reached the resolver, which raised ``Cannot resolve
        domain: *.example.com`` -- a DNS error naming a host nobody meant literally,
        surfacing from a failed launch on some other node. The declaration is in
        ``service.json``; that is where the refusal belongs.

        Only the ``*.`` shape (and a bare ``*`` followed by anything) is a glob. The
        wildcard ``*`` on its own is open egress and stays legal; a tag with an
        embedded ``*`` elsewhere is not a hostname and is skipped by the resolver
        like any other non-hostname tag, so it needs no refusing.
        """
        for tag in tags:
            if isinstance(tag, str) and tag.startswith("*") and len(tag) > 1:
                raise ValueError(
                    f"service.json network[{index}]: tag {tag!r} is a wildcard hostname, "
                    "which the resolver does not support. Declare each concrete host as "
                    "its own tag, or '*' for open egress and narrow inside the service."
                )

    def _validate_network_ports(self, network: celaut.Service.Network, index: int) -> None:
        """Refuse a ``formal`` whose ``port`` a node could not honour (#389).

        A hostname tag is opened on the port its entry states -- and only a hostname
        tag: every other peer this node resolves is an instance published on the port
        the node running it assigned, which no declaration gets to choose
        (``networks.hostname_ports``). The one an entry may state is the standard port
        of the service its name answers to, written ``port=<n>`` in the entry's
        ``formal``.

        Refused for the reason :meth:`_validate_pow_network` refuses a malformed ask:
        the value is a property of the text in front of the author, and a node reading
        it later grants nothing for the tag, which a guest reports exactly the way it
        reports a host it was never meant to reach. A ``${VAR}`` port is not malformed
        -- it is a selection key the instantiator fills (#385), checked once filled.

        The port is read as ``networks.hostname_ports`` reads it: ASCII digits only
        (``integer_text.integer_of``, rule 5.2 of ``contract/descriptors/REASON.md``).
        """
        from src.identity.node_identity import parse_component_formal
        from src.manager.network_templates import find_placeholders

        if network_domain.kind_of(network) != network_domain.HOST_NAME:
            return
        if "port" in find_placeholders(network.domain.value):
            return
        value = parse_component_formal(network.domain.value).get("port")
        if value is None:
            return
        port = integer_text.integer_of(value)
        if port is None or not 0 < port < 65536:
            raise ValueError(
                f"service.json network[{index}]: declares port={value!r}, which is not "
                "a port number (1-65535)."
            )

    def _validate_pow_network(self, network: celaut.Service.Network, index: int,
                              has_formal: bool = True) -> None:
        """Run a ``pow:`` ask through the parser that will read it at launch.

        Imported where it is used rather than at module import: this worker is
        deliberately kept light (see the BuildKit note above), and ``pow_networks``
        pulls in the HTTP client it resolves peers with, which a pack that declares
        no ``pow:`` network has no use for.

        Validation only -- nothing here contacts a peer. What it catches is the ask
        being malformed: a missing ``pow.block_id``, a difficulty that is not a
        base-10 integer, a ``pow:ergo`` tag whose body says ``pow.chain=bitcoin``.
        Every one of those is a property of the text in front of the author, and
        every one of them would otherwise first be reported by a node launching the
        published service.

        ``${VAR}`` selection keys pass (``allow_templates=True``, #385). A key the
        author deliberately left for the instantiator to fill is not a malformed
        value, and refusing it here is what made a service either pin one chain state
        at pack time or say nothing about which chain it meant. Everything else about
        the body is still checked, so a templated ask that is *also* missing
        ``pow.chain``, or that templates ``pow.chain`` itself, still fails the pack.
        """
        if not has_formal or not network_domain.is_pow(network):
            return
        from src.manager.pow_networks import (
            PowFormalError,
            parse_pow_formal,
        )
        tag = network_domain.name_of(network)
        try:
            parse_pow_formal(network.domain.value, tag=tag, allow_templates=True)
        except PowFormalError as e:
            raise ValueError(
                f"service.json network[{index}] (tag {tag!r}): {e}"
            ) from None

    def _validate_formal_templates(self, formal: bytes, index: int) -> None:
        """Refuse a value that is *partly* a ``${VAR}``, e.g. ``abc${X}`` (#385).

        The grammar is "a value is either entirely a placeholder or contains none",
        and this is where it is enforced, because the author is the only person who
        can fix it and this is the only moment they are looking at the file. A node
        that meets one later cannot report it to anybody -- it defers the network and
        says so in its own log, which the author will never read.

        Why the grammar forbids concatenation at all: a ``formal`` value is compared
        byte for byte by ``match_networks``, and the ``ResolveNetwork`` subset check
        (``networks.check_network_request``) has to classify each key as "fixed by
        the author" or "left to the caller". A half-fixed value is neither, and there
        is no defensible answer to "may the caller change the ``abc``?". Gluing a
        caller-supplied string into a structured document is also the classic shape
        of an injection, and this field's structure -- newline-separated pairs -- is
        exactly the kind that can be forged by concatenation.

        Applies to every network's ``formal``, not only a ``pow:`` one: the grammar
        belongs to the field, and a domain this packer has never heard of gets the
        same guarantee about what its own values mean.
        """
        from src.manager.network_templates import find_partial_placeholders

        partial = find_partial_placeholders(formal)
        if partial:
            raise ValueError(
                f"service.json network[{index}]: 'formal' value(s) "
                f"{', '.join(repr(k) for k in partial)} mix a ${{VAR}} placeholder "
                "with literal text. A formal value is either entirely a placeholder "
                "('${MIN_DIFF}') or contains none -- it is compared byte for byte, "
                "and half of a value cannot be said to be fixed by the author or "
                "left to the instantiator."
            )

    def parseNetwork(self):
        for network in self._parsed_networks():
            self.service.network.append(network)

    def _store_filesystem(self) -> None:
        """Store ``root_filesystem`` as a block, and write its hashes in the metadata.

        Call it after the bibliography of the service exists: the references of the tree
        are then indexes of ``Service.bibliography``, and the block holds those indexes.
        """
        # The filesystem is stored as one block of its own rather than
        # inlined into the spec, so that reading the spec -- to answer what
        # ports it exposes, what it costs, whether it needs a parent-exported
        # directory -- does not mean reading the whole rootfs. Only the build
        # expands it. Both shapes expand to the same bytes, so this does not
        # change the service id (see src/utils/container_filesystem.py).
        #
        # The multiblock directory built here is the one that used to be
        # built purely to hash the filesystem and then thrown away
        # (delete_directory=True): its id already *is* that hash, so keeping
        # it costs nothing. A filesystem with no file over the block
        # threshold takes this path
        # too -- with no blocks to substitute, the object's id is the plain
        # sha3_256 of its serialization, exactly what the old
        # `calculate_hashes` branch produced.
        # `inherited` tells the builder what the pointers above leave unsaid, so
        # it can read them at all. It does not change what this block expands to
        # -- a pointer is replaced by its block's content either way -- so the
        # filesystem block's id, and the service id above it, are the same as
        # they would be with every type spelled out.
        self.filesystem_block = _install_as_block(
            *block_builder.build_multiblock(
                pf_object_with_block_pointers=self.root_filesystem,
                blocks=self.blocks,
                inherited=hash_types_for_packing()
            )
        )
        # The id of the service covers the bytes of this block, so the packer does not
        # store a filesystem that has another encoding than the canonical one
        # (docs/CANONICAL_ENCODING.md).
        service_canonical.enforce_filesystem_block(self.filesystem_block.hex(), BLOCKDIR)

        self.filesystem_tag.hash.extend(calculate_hashes_by_stream(
            value=grpcbb.read_block(
                block_id=self.filesystem_block.hex(),
                ignore_blocks=True
            )
        ))

    def save(self) -> Tuple[str, registry_pb2.Metadata, str]:
        # What gets stored is a `celaut.Service`, the schema every reader of a
        # packed service already uses. `pack.Service` exists so that bee-rpc can
        # see *into* the filesystem while it is being built -- a message field is
        # walked for the block pointers of individual large files, an opaque
        # bytes field is not. That visibility is what the filesystem block needed
        # one level down, in parseFilesys; here the opposite is required, since
        # the spec must carry the filesystem as a pointer and bee-rpc only treats
        # a whole `bytes` field as one. The two schemas are wire-compatible, so
        # this re-reads the same bytes under the schema that says `bytes`.
        spec = celaut.Service()
        spec.ParseFromString(self.service.SerializeToString())
        # Field 1 is the schema of the message Service itself (#712): a reader reads it
        # first. Its formal names the stone and the document of the definition of Service,
        # so the bibliography below holds both.
        spec.schema.CopyFrom(schemas.schema(spec.DESCRIPTOR.full_name))
        # The bibliography makes the service self-contained (REASON 2.9). It is a part of
        # the bytes of the service, so the id covers it.
        spec.ClearField("bibliography")
        # The documents of the schema are not files of the contract: they are built from the
        # definitions of Service, so they go in as extras (a reference past the files).
        # The big documents are block pointers from the start: the packer does not read
        # them into memory.
        # This call writes into each reference, of the service and of the tree, the index of
        # its entry. So the filesystem is stored after it.
        text_blocks: List[bytes] = []
        spec.bibliography.extend(descriptor_blocks.blocked_bibliography(
            [spec] + ([self.root_filesystem] if self.root_filesystem is not None else []),
            text_blocks,
            extras=schemas.documents(spec.DESCRIPTOR.full_name),
        ))
        if self.root_filesystem is not None:
            self._store_filesystem()
        blocks = [self.filesystem_block]
        blocks += [block for block in text_blocks + self.nested_blocks.blocks
                   if block not in blocks]
        # The top of what gets written to disk, so it states the hash type outright:
        # there is nothing above it to inherit from, and this is the pointer another
        # node has to be able to read without sharing this one's configuration.
        # Everything below it -- the per-file pointers in parseFilesys -- inherits
        # from here and leaves the type out.
        spec.container.filesystem = block_pointer(
            block_id=self.filesystem_block
        ).SerializeToString()

        # Each other big text is a block too: of the extras, and of the bibliography of each
        # service in a workload. The id does not change (src/utils/descriptor_blocks.py).
        descriptor_blocks.block_texts(spec, blocks)

        # Always build a multiblock directory so the service is returned as a path.
        _, service_directory = block_builder.build_multiblock(
            pf_object_with_block_pointers=spec,
            blocks=blocks
        )
        # What is stored is checked, and not the message in memory: its id is the hash of
        # these bytes (docs/CANONICAL_ENCODING.md).
        try:
            service_canonical.enforce_spec_path(service_directory, "The specification that the packer made")
        except service_canonical.ServiceNotCanonical:
            shutil.rmtree(service_directory, ignore_errors=True)
            raise

        # Every digest this node has to record, hashed here from the service's
        # expanded content rather than taken from the id build_multiblock
        # returns. That id is always sha3_256 -- bee-rpc has no notion of the
        # `hashing.HASH` this node is configured with -- so borrowing it as a
        # companion entry below only happened to be right, and would have gone
        # on looking right while labelling whatever the library hashed with.
        # The content is the whole service, so it is read once and fed to
        # every hasher this needs -- the configured algorithm plus whichever
        # companions it is not already one of.
        hash_spec = get_configured_hash_spec(env_manager)
        required_specs = {hash_spec.id_bytes: hash_spec}
        for companion_id in COMPANION_HASH_IDS:
            required_specs.setdefault(companion_id, HASH_SPECS[companion_id])
        digests = hash_stream_many(
            grpcbb.read_multiblock_directory(directory=service_directory),
            list(required_specs.values())
        )
        configured_digest = digests[hash_spec.id_bytes]
        service_id: str = configured_digest.hex()

        updated = False
        for item in self.metadata.hashtag.hash:
            if item.type == hash_spec.id_bytes:
                item.value = configured_digest
                updated = True
                break
        if not updated:
            self.metadata.hashtag.hash.extend(
                [celaut.Hash(
                    type=hash_spec.id_bytes,
                    value=configured_digest
                )]
            )

        for companion_id in COMPANION_HASH_IDS:
            if (
                companion_id != hash_spec.id_bytes
                and not any(item.type == companion_id for item in self.metadata.hashtag.hash)
            ):
                self.metadata.hashtag.hash.extend(
                    [celaut.Hash(
                        type=companion_id,
                        value=digests[companion_id]
                    )]
                )

        service = service_directory
        # Add the tag attribute as the first tag or tag list in the metadata. This could be used as the name of the service for better human identification.
        if self.tag and type(self.tag) is str: 
            self.metadata.hashtag.tag.extend([self.tag])
        elif self.tag and type(self.tag) is list: 
            self.metadata.hashtag.tag.extend(self.tag)

        # Metadata integrity validation.
        metadata_integrity_validation = [hash.type for hash in self.metadata.hashtag.hash]
        if len(metadata_integrity_validation) != len(set(metadata_integrity_validation)):
            _msg = "Metadata integrity validation exception.\n"
            for hash in list(self.metadata.hashtag.hash):
                _msg += f"-  {hash.type.hex()}: {hash.value.hex()}\n"
            log.LOGGER(_msg)
            raise Exception(_msg)
            
        return service_id, self.metadata, service

def ok(path, aux_id) -> Tuple[str, registry_pb2.Metadata, str]:
    spec_file = ZipContainerPacker(path=path, aux_id=aux_id)
    
    # Check if there was an error during initialization
    if spec_file.error_msg:
        return "", None, spec_file.error_msg

    iobd = IOBigData()
    iobd.log_snapshot(context=f"pack-worker:start aux_id={aux_id}")
    _memory = packing_memory_estimate(
        inline_len=spec_file.inline_len, block_count=spec_file.block_count)
    log.LOGGER(
        f"Try to lock {_memory / (1024**2):.2f} MB of RAM for packing process "
        f"(inlined: {spec_file.inline_len / (1024**2):.2f} MB of "
        f"{spec_file.buffer_len / (1024**2):.2f} MB exported, in "
        f"{spec_file.block_count} blocks). "
        f"RAM avaliable before locking: {iobd.get_ram_avaliable() / (1024**2):.2f} MB"
    )
    try:
        with resources.mem_manager(len=_memory, timeout=WAIT_FOR_UNLOCK_MEMORY):
            iobd.log_snapshot(context=f"pack-worker:after-lock aux_id={aux_id} requested={_memory}")
            log.LOGGER(f"RAM locked successfully for packing process. RAM avaliable after locking: {iobd.get_ram_avaliable() / (1024**2):.2f} MB")
            spec_file.parseContainer()
            spec_file.parseApi()
            spec_file.parseNetwork()

            identifier, metadata, service = spec_file.save()
            iobd.log_snapshot(context=f"pack-worker:before-unlock aux_id={aux_id} service_id={identifier}")
    except TimeoutError:
        # Without a deadline this waited forever, and a pack that never returns
        # is indistinguishable from one that is still working: the parent's
        # subprocess.run() simply never comes back. Say so instead.
        message = (
            f"Timed out after {WAIT_FOR_UNLOCK_MEMORY}s waiting for "
            f"{_memory / (1024**2):.2f} MB of RAM to pack this service."
        )
        log.LOGGER(message)
        iobd.log_snapshot(context=f"pack-worker:timeout aux_id={aux_id} requested={_memory}")
        shutil.rmtree(os.path.join(CACHE, aux_id), ignore_errors=True)
        return "", None, message

    iobd.log_snapshot(context=f"pack-worker:after-unlock aux_id={aux_id} service_id={identifier}")
    shutil.rmtree(os.path.join(CACHE, aux_id), ignore_errors=True)
    return identifier, metadata, service


class ZipExtractionError(Exception):
    """A service zip could not be unpacked. Names the zip and the cause."""


def _zip_member_destination(member_name: str, dest_root: str, zip_path: str) -> str:
    """Resolve a zip member name to an absolute path proven to be inside ``dest_root``.

    Nothing in ``zipfile`` guarantees this for the member-by-member API used below:
    a member named ``../../etc/cron.d/x`` or ``/etc/passwd`` lands wherever it
    points. Member names are '/'-separated by the spec regardless of the host, so
    they are split on '/' and re-joined with the host separator, then resolved with
    ``realpath`` and checked for containment.

    Both halves are deliberate. The textual ``..``/absolute check refuses the
    obvious payloads with an error that names the offending member; the ``realpath``
    containment check is the one that actually holds, because it also resolves any
    symlink along the path.
    """
    if not member_name or member_name.startswith(('/', '\\')):
        raise ZipExtractionError(
            f"Refusing to unpack '{zip_path}': member '{member_name}' has an absolute path."
        )

    parts = [p for p in member_name.split('/') if p not in ('', '.')]
    if not parts or '..' in parts:
        raise ZipExtractionError(
            f"Refusing to unpack '{zip_path}': member '{member_name}' escapes the "
            f"destination directory."
        )

    target = os.path.realpath(os.path.join(dest_root, *parts))
    if target != dest_root and not target.startswith(dest_root + os.sep):
        raise ZipExtractionError(
            f"Refusing to unpack '{zip_path}': member '{member_name}' resolves outside "
            f"the destination directory."
        )
    return target


def _extract_zip(zip_path: str, dest: str) -> None:
    """Unpack ``zip_path`` into ``dest`` with the stdlib ``zipfile``.

    This was ``os.system('unzip ' + zip + ' -d ' + dest)``, which had three faults
    at once. ``unzip`` is a separate Debian/Ubuntu package that nodo never declared
    (the ``zip`` package does not provide it, and INSTALL.md installs only ``zip``).
    ``os.system`` discards the exit status, so a host without ``unzip`` -- or a
    corrupt archive -- produced an *empty* directory that the packer then tried to
    pack, surfacing one layer away as a missing ``service.json``, with the zip
    already deleted. And the unquoted interpolation broke on any cache path
    containing a space. The stdlib requires nothing on PATH and raises. Same
    reasoning as ``src/virtualizers/microvm/initramfs.py``, which reads the
    initramfs with a declared ``cpio`` instead of whichever inspector the distro
    happens to brand.

    ``ZipFile.extractall`` is not used, because it silently drops two things a
    service tree depends on:

    * **Unix permission bits**, which live in the high 16 bits of ``external_attr``.
      A service whose entrypoint was committed executable would reach BuildKit
      non-executable and the build would fail at ``RUN ./entrypoint.sh``. They are
      restored here, for directories too -- in a second pass, so that a directory
      mode denying write to its owner cannot block the files still to be written
      into it.
    * **Symlinks**, which it materialises as regular files holding the link *text*.

    Symlink members are refused rather than recreated. Nothing nodo ships can
    produce one: ``generate_service_zip`` builds the archive with ``zip -r``
    *without* ``-y``, which dereferences, over a tree assembled by
    ``shutil.copytree``/``copy2``, which dereference too (verified -- a symlink in a
    packed project arrives as a regular file entry, mode ``0o100xxx``). So a symlink
    here means an archive built by something other than nodo's client, feeding a
    directory that is about to become a BuildKit build context. Refusing is the
    honest answer: recreating them would mean carrying a link-escape check that is
    only sound as long as no later member is written *through* an earlier link, to
    support an input shape that is unreachable and untested.
    """
    dest_root = os.path.realpath(dest)
    # (directory, mode) fixups, applied once every file has been written.
    directory_modes: List[Tuple[str, int]] = []

    try:
        archive = zipfile.ZipFile(zip_path)
    except (zipfile.BadZipFile, OSError) as e:
        raise ZipExtractionError(f"Could not open service zip '{zip_path}': {e}") from e

    with archive:
        for info in archive.infolist():
            target = _zip_member_destination(info.filename, dest_root, zip_path)
            mode = (info.external_attr >> 16) & 0xFFFF
            permissions = mode & 0o7777

            if stat.S_ISLNK(mode):
                raise ZipExtractionError(
                    f"Refusing to unpack '{zip_path}': member '{info.filename}' is a "
                    f"symbolic link. Service archives are built with their contents "
                    f"dereferenced, so a link here means the archive was not produced "
                    f"by nodo's packer client."
                )

            # is_dir() only looks at the trailing '/'. Some writers record a
            # directory by mode alone, so both are honoured.
            if info.is_dir() or stat.S_ISDIR(mode):
                os.makedirs(target, exist_ok=True)
                if permissions:
                    directory_modes.append((target, permissions))
                continue

            if mode and not stat.S_ISREG(mode):
                raise ZipExtractionError(
                    f"Refusing to unpack '{zip_path}': member '{info.filename}' is "
                    f"neither a regular file nor a directory "
                    f"(mode {stat.filemode(mode)})."
                )

            os.makedirs(os.path.dirname(target), exist_ok=True)

            try:
                # Streamed, and read to EOF -- which is what makes ZipExtFile verify
                # the member's CRC, so a corrupt archive raises here instead of
                # leaving a truncated file for BuildKit to build.
                with archive.open(info) as source, open(target, 'wb') as out:
                    shutil.copyfileobj(source, out)
            except (zipfile.BadZipFile, OSError, EOFError) as e:
                raise ZipExtractionError(
                    f"Could not extract '{info.filename}' from '{zip_path}': {e}"
                ) from e

            if permissions:
                os.chmod(target, permissions)

    # Deepest first, so restoring a restrictive mode on a parent cannot stop us
    # reaching its children.
    for directory, permissions in reversed(directory_modes):
        try:
            os.chmod(directory, permissions)
        except OSError as e:
            raise ZipExtractionError(
                f"Could not restore permissions on '{directory}' from '{zip_path}': {e}"
            ) from e


def zipfile_ok(zip: str) -> Tuple[str, registry_pb2.Metadata, str]:
    # uuid4().hex, not str(random.random()): this names a directory under a cache
    # shared by every concurrent pack, and `random` is a Mersenne twister seeded per
    # process. Nothing parses aux_id -- it is only ever joined into paths and
    # interpolated into log lines (ZipContainerPacker, ok()) -- so the change of
    # shape from '0.123...' to hex costs nothing.
    aux_id = uuid.uuid4().hex
    aux_dir = os.path.join(CACHE, aux_id)
    build_dir = os.path.join(aux_dir, 'for_build')
    # exist_ok=False: a collision would mean two packs sharing a build directory,
    # which deserves an exception rather than a silent merge.
    os.makedirs(build_dir, exist_ok=False)

    try:
        _extract_zip(zip, build_dir)
    except Exception:
        # The zip stays where it is. It is the only copy of what the operator asked
        # us to pack, and the old code deleted it unconditionally one line after
        # ignoring unzip's exit status -- destroying the evidence needed to work out
        # why the unpack failed. Only the half-written destination is cleaned up.
        shutil.rmtree(aux_dir, ignore_errors=True)
        raise

    # Deleted only now that its contents are safely on disk.
    os.remove(zip)

    return ok(
        path=build_dir + os.sep,
        aux_id=aux_id
    )  # Specification file


def pack_zip(zip: str, saveit: bool = SAVE_ALL) -> Generator[buffer_pb2.Buffer, None, None]:
    log.LOGGER('Compiling zip ' + str(zip))
    IOBigData().log_snapshot(context=f"pack-daemon:before-worker zip={zip}")
    lock_file = _acquire_pack_lock()
    try:
        result_path = os.path.join(CACHE, f"pack_result_{uuid.uuid4().hex}.json")
        main_dir = env_manager.get("MAIN_DIR") or os.getcwd()
        cmd = [
            sys.executable, "-m", "src.packers.zip_with_dockerfile",
            "--worker", zip, result_path
        ]
        proc = subprocess.run(cmd, cwd=main_dir)
        IOBigData().log_snapshot(
            context=f"pack-daemon:after-worker zip={zip} returncode={proc.returncode}"
        )

        if proc.returncode != 0:
            yield from grpcbb.serialize_to_buffer(
                message_iterator=[
                    pack_pb2.PackOutputError(
                        message=f"Subprocess pack failed with exit code {proc.returncode}."
                    )
                ],
                indices=gateway_bee.PackOutput_indices
            )
            return

        if not os.path.exists(result_path):
            yield from grpcbb.serialize_to_buffer(
                message_iterator=[
                    pack_pb2.PackOutputError(
                        message=f"Subprocess pack did not produce result file: {result_path}"
                    )
                ],
                indices=gateway_bee.PackOutput_indices
            )
            return

        with open(result_path, "r") as f:
            result = json.load(f)
        os.remove(result_path)
        
        error_msg = result.get("error")
        if error_msg:
            service_id, metadata, service = None, None, error_msg
        else:
            service_id = result.get("service_id")
            metadata_b64 = result.get("metadata_b64")
            metadata = registry_pb2.Metadata.FromString(base64.b64decode(metadata_b64)) if metadata_b64 else None
            service = result.get("service_dir")
            if service is None:
                service_id, metadata, service = None, None, "Worker did not return service directory."
    finally:
        _release_pack_lock(lock_file)
    
    if not service_id and not metadata and service:
        error_msg = service
        yield from grpcbb.serialize_to_buffer(
            message_iterator=[
                pack_pb2.PackOutputError(
                    message=error_msg
                )
            ],
            indices=gateway_bee.PackOutput_indices
        )
        
    else:
        # The packer stored the service with its big texts as blocks (``save``).
        yield from grpcbb.serialize_to_buffer(
                message_iterator=[
                    pack_pb2.PackOutputServiceId(
                        id=bytes.fromhex(service_id)
                    ),
                    metadata,
                    grpcbb.Dir(dir=service, _type=pack_pb2.Service)
                    if type(service) is str else service
                ],
                indices=gateway_bee.PackOutput_indices
        )

    # shutil.rmtree(service_with_meta.name)
    # TODO if saveit: convert dirs to local partition model and save it into the registry.


def _acquire_pack_lock():
    lock_path = os.path.join(CACHE, "pack.lock")
    os.makedirs(os.path.dirname(lock_path), exist_ok=True)
    lock_file = open(lock_path, "w")
    fcntl.flock(lock_file, fcntl.LOCK_EX)
    return lock_file


def _release_pack_lock(lock_file) -> None:
    try:
        fcntl.flock(lock_file, fcntl.LOCK_UN)
    finally:
        lock_file.close()


def _write_pack_result(result_path: str, data: dict) -> None:
    os.makedirs(os.path.dirname(result_path), exist_ok=True)
    with open(result_path, "w") as f:
        json.dump(data, f)


def _worker_main() -> None:
    argv = sys.argv[1:]
    if not argv or argv[0] != "--worker":
        return

    if len(argv) != 3:
        print("Usage: --worker <zip> <result_path>", file=sys.stderr)
        sys.exit(2)

    _, zip_path, result_path = argv
    from src.utils import descriptor_block_index
    descriptor_block_index.use()

    try:
        service_id, metadata, service = zipfile_ok(zip=zip_path)

        if not service_id and not metadata and service:
            _write_pack_result(result_path, {"error": service})
        else:
            metadata_b64 = base64.b64encode(metadata.SerializeToString()).decode("ascii") if metadata else None
            if not isinstance(service, str):
                _write_pack_result(result_path, {"error": "Worker expected service directory, got protobuf."})
            else:
                _write_pack_result(result_path, {
                    "service_id": service_id,
                    "metadata_b64": metadata_b64,
                    "service_dir": service
                })
    except Exception as e:
        _write_pack_result(result_path, {"error": f"Worker exception: {str(e)}"})


if __name__ == "__main__":
    _worker_main()
