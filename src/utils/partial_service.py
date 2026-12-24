"""Services that the node keeps without their filesystem (``misc.OMIT_FS``).

A partial service is a registry entry with its specification, its metadata and the
blocks that are not part of the filesystem, and with no filesystem. The empty file
``.nofs`` next to ``_.json`` marks it. A service without this file is complete. The
marker is the only source of the state: every part of the node asks this module.

A partial service cannot run on this node and cannot be sent to a peer or exported. It
can still be priced and delegated, because a delegation sends hashes only.
"""
import fcntl
import os
import shutil
import threading
import uuid
from contextlib import contextmanager
from typing import Dict, Generator, Iterable, List, Optional, Set

from bee_rpc.reader import block_exists

from src.utils import descriptor_block_index, descriptor_blocks
from src.utils.block_tree import (
    BLOCK_ID, MANIFEST, MissingManifestError, block_tree, copy_block, manifest_block_ids,
)
from src.utils.config import ConfigManager
from src.utils.logger import LOGGER

env_manager = ConfigManager()

REGISTRY = env_manager.get("REGISTRY")
BLOCKDIR = env_manager.get("BLOCKDIR")

NOFS_MARKER = ".nofs"
# The start of the names in the registry that are not a service: ``store_service`` uses them.
STAGING_PREFIX = ".tmp-"
# Before the id in the name of an entry that ``store_service`` replaces.
OLD_PREFIX = f"{STAGING_PREFIX}old-"
OMIT_FS_KEY = "OMIT_FS"


class PartialServiceError(Exception):
    """The operation needs the filesystem of a service that this node does not keep."""


class MissingBlocksError(Exception):
    """A service needs blocks that this node does not hold."""


def omit_fs_enabled() -> bool:
    """Whether the node keeps no filesystem of the services that it gets (``misc.OMIT_FS``)."""
    return env_manager.get(OMIT_FS_KEY, False) is True


# ``registry`` and ``blockdir`` of the functions below are for a caller that keeps its own
# copy of the setting (a test, a command that is given another registry). They default to
# the ones of the node.

def service_dir(service_id: str, registry: Optional[str] = None) -> str:
    return os.path.join(registry or REGISTRY, service_id)


def marker_path(service_id: str, registry: Optional[str] = None) -> str:
    return os.path.join(service_dir(service_id, registry), NOFS_MARKER)


def is_partial(service_id: Optional[str], registry: Optional[str] = None) -> bool:
    """Whether the registry holds ``service_id`` without its filesystem."""
    return bool(service_id) and os.path.isfile(marker_path(service_id, registry))


def mark_partial(service_id: str, registry: Optional[str] = None) -> None:
    """Write the marker. The caller removes the blocks after this."""
    with open(marker_path(service_id, registry), "wb"):
        pass


def require_complete(service_id: str, action: str) -> None:
    """Raise ``PartialServiceError`` if ``service_id`` is partial. ``action`` says what was asked."""
    if is_partial(service_id):
        raise PartialServiceError(
            f"The service {service_id} is partial: this node does not keep its filesystem, so "
            f"it cannot {action}. Get the complete service with `nodo download`, with "
            f"misc.OMIT_FS off."
        )


def filesystem_blocks(
        service_id: str, registry: Optional[str] = None, blockdir: Optional[str] = None,
) -> List[str]:
    """The blocks of the filesystem of a service: every block that its ``_.json`` names,
    except the big texts of its bibliographies (its own and each nested one), and each block
    that these name, at any depth.

    The packer stores the filesystem as one block (and, in the older inline shape, as one
    block for each large file). A peer can send the documents of the bibliography as
    blocks too (``descriptor_blocks``). They are not part of the filesystem: the
    specification points to them, and a partial service keeps them. A service that is one
    file, or has no ``_.json``, has no block.
    """
    return _filesystem_blocks(service_dir(service_id, registry), blockdir or BLOCKDIR)


def _filesystem_blocks(directory: str, blockdir: str) -> List[str]:
    if not os.path.isdir(directory):
        return []
    return block_tree(directory, blockdir, without=descriptor_blocks.service_blocks(directory))


def keep_blocks(directory: str, blockdir: Optional[str] = None) -> List[str]:
    """Give the service the form of the registry (``descriptor_blocks.store_texts_as_blocks``),
    and write in the block directory the blocks that only a file of the catalogue holds and
    that must not go away with that file. Return their ids.

    Call it when the node stores a service. ``directory`` is the one of the service, before
    or after the move to the registry. An update of the node can change or remove a file of
    the catalogue, and the service then needs its own copy of the text. These blocks are:

    - a block of the filesystem: a file of the service can have the bytes of a text.
    - a text that the project writes: the stone, an extract of a ``.proto`` file, and each
      file that is not in ``documents/``. These change with the contract, and are small.

    The other texts of a service are published documents (about 96 MB for a service of
    linux/arm64). They do not change, so the node keeps no second copy. If an update removes
    one, ``unreadable_services`` reports the service.
    """
    blockdir = blockdir or BLOCKDIR
    descriptor_blocks.store_texts_as_blocks(directory)
    if not os.path.isfile(os.path.join(directory, MANIFEST)):
        return []
    wanted = _filesystem_blocks(directory, blockdir)
    wanted += [b for b in descriptor_blocks.service_blocks(directory)
               if not descriptor_block_index.is_published_document(b)]
    kept = []
    for block in dict.fromkeys(wanted):
        if not os.path.exists(os.path.join(blockdir, block)) and block_exists(block):
            copy_block(blockdir, block, blockdir)
            kept.append(block)
    return kept


def _absent_blocks(directory: str, partial: bool, blockdir: str) -> List[str]:
    """The blocks that the service at ``directory`` needs and that this node does not hold.
    A partial service does not need the blocks of its filesystem. Raises if the blocks of
    the service cannot be known."""
    blocks = descriptor_blocks.service_blocks(directory)
    if not partial:
        blocks = blocks + _filesystem_blocks(directory, blockdir)
    return [b for b in dict.fromkeys(blocks) if not block_exists(b)]


def _remove(path: str) -> None:
    if os.path.isdir(path):
        shutil.rmtree(path, ignore_errors=True)
    elif os.path.exists(path):
        os.remove(path)


_held = threading.local()


@contextmanager
def registry_lock(
        registry: Optional[str] = None, blocking: bool = True) -> Generator[None, None, None]:
    """One store or one removal of blocks at a time in ``registry``, between the threads and
    between the processes. It is not reentrant. With ``blocking`` off it does not wait: it
    raises ``BlockingIOError`` if the lock is held.

    With the lock, no store runs, so each staging name is from a store that stopped before its
    end (for example, at a power failure). Put back the entry that such a store moved away
    and did not replace. Then remove the other staging names.
    """
    registry = registry or REGISTRY
    fd = os.open(registry, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX if blocking else fcntl.LOCK_EX | fcntl.LOCK_NB)
        _held.depth = getattr(_held, "depth", 0) + 1
        for name in os.listdir(registry):
            if name.startswith(OLD_PREFIX):
                entry = service_dir(name[len(OLD_PREFIX):], registry)
                if os.path.exists(entry):
                    # A stop during the removal must not leave a name that is put back.
                    entry = os.path.join(registry, f"{STAGING_PREFIX}{uuid.uuid4().hex}")
                os.rename(os.path.join(registry, name), entry)
        for name in os.listdir(registry):
            if name.startswith(STAGING_PREFIX):
                _remove(os.path.join(registry, name))
        try:
            yield
        finally:
            _held.depth -= 1
    finally:
        os.close(fd)


def registry_lock_held() -> bool:
    """True if this thread holds a :func:`registry_lock`."""
    return getattr(_held, "depth", 0) > 0


def store_service(
        service_id: str, directory: str, partial: bool = False,
        registry: Optional[str] = None, blockdir: Optional[str] = None,
) -> bool:
    """Move the service at ``directory`` (a directory or one file) into the registry.

    ``partial``: ``directory`` has no filesystem. True if the registry has the new service.
    False if the registry had one that is as good: the id is the same, so the content is the
    same, and ``directory`` is removed. A complete service replaces a partial one: the two can
    name different blocks for the same bytes. The caller checks the id before the call.

    It never writes inside an entry. The service gets its id as name only when it is complete
    on the file system of the registry, with its blocks (``keep_blocks``) and its marker.
    Raises if the service cannot be stored, also if the node does not hold a block that it
    needs (``MissingBlocksError``): the caller writes the blocks before this call, without the
    lock, so a prune can remove them. The entry of before then stays.
    """
    registry = registry or REGISTRY
    source = directory.rstrip(os.sep)
    entry = service_dir(service_id, registry)
    with registry_lock(registry):
        if os.path.exists(entry) and (partial or not is_partial(service_id, registry)):
            _remove(source)
            return False

        keep_blocks(source, blockdir)
        # No prune runs now, so a block that is here stays until the entry names it.
        absent = _absent_blocks(source, partial, blockdir or BLOCKDIR)
        if absent:
            raise MissingBlocksError(
                f"The service {service_id} was not stored: this node does not hold its blocks "
                f"{', '.join(absent)}. A prune can remove them during the store. Try again.")
        staging_name = f"{STAGING_PREFIX}{uuid.uuid4().hex}"
        staging = os.path.join(registry, staging_name)
        old = os.path.join(registry, f"{OLD_PREFIX}{service_id}")
        try:
            # A copy, if the source is on another file system.
            shutil.move(source, staging)
            if partial:
                mark_partial(staging_name, registry)
            if os.path.exists(entry):
                os.rename(entry, old)
            try:
                os.rename(staging, entry)
            except BaseException:
                if os.path.exists(old):
                    os.rename(old, entry)
                raise
        finally:
            _remove(staging)
        if os.path.exists(old):
            # A stop during the removal must not leave a name that the next lock puts back.
            os.rename(old, staging)
            _remove(staging)
        return True


def unreadable_services(
        registry: Optional[str] = None, blockdir: Optional[str] = None,
) -> Dict[str, List[str]]:
    """The services that name a block that this node does not hold, with the ids of the
    blocks. A partial service does not need the blocks of its filesystem. A service whose
    blocks are not known has an empty list."""
    out: Dict[str, List[str]] = {}
    for service_id in all_service_ids(registry):
        directory = service_dir(service_id, registry)
        try:
            absent = _absent_blocks(
                directory, is_partial(service_id, registry), blockdir or BLOCKDIR)
        except Exception:
            out[service_id] = []
            continue
        if absent:
            out[service_id] = absent
    return out


def remove_unreadable_blocks(registry: Optional[str] = None, blockdir: Optional[str] = None) -> int:
    """Remove each multiblock that names a block that this node does not hold, if no service
    needs it. Return the number that it removed.

    The body of a ``Signed`` that a peer sent is such a block after an update removes a text
    of the catalogue. bee-rpc sees the directory and asks the peer to skip the body, and then
    it cannot read it. Without the directory, the peer sends the body again. A block that
    names a removed block is then unreadable too, so the search is repeated.
    """
    blockdir = blockdir or BLOCKDIR
    used = blocks_in_use(registry=registry, blockdir=blockdir)
    names = {
        name for name in os.listdir(blockdir)
        if name not in used and BLOCK_ID.fullmatch(name)
        and os.path.isdir(os.path.join(blockdir, name))
    }
    removed = 0
    while True:
        unreadable = {
            name for name in names
            if not all(block_exists(b) for b in manifest_block_ids(os.path.join(blockdir, name)))
        }
        if not unreadable:
            return removed
        for name in unreadable:
            shutil.rmtree(os.path.join(blockdir, name), ignore_errors=True)
        removed += len(unreadable)
        names -= unreadable


def check_blocks() -> None:
    """The check of the start, after the index of the catalogue is ready: an update can
    remove a text. Report each service that this node cannot read, and remove the blocks
    that it cannot read and does not need."""
    failure = None
    with registry_lock():  # It also puts back the entry of a store that stopped.
        unreadable = unreadable_services()
        try:
            remove_unreadable_blocks()
        except Exception as e:
            failure = e
    # The log is after the lock: an output that is blocked must not stop a store.
    for service_id, absent in unreadable.items():
        LOGGER(f"The service {service_id} is in the registry but cannot be read. "
               + (f"This node does not hold its blocks {', '.join(absent)}: an update can remove a "
                  "document of contract/descriptors/. " if absent else "Its blocks are not known. ")
               + "Import the service again, or put the file back.")
    if failure:
        LOGGER(f"The blocks that cannot be read were not removed: {failure}")


def service_names(registry: Optional[str] = None) -> List[str]:
    """The names of the entries of the registry, without the ones that ``store_service``
    uses while it works. Raises ``OSError`` if the registry cannot be read."""
    return [name for name in os.listdir(registry or REGISTRY)
            if not name.startswith(STAGING_PREFIX)]


def all_service_ids(registry: Optional[str] = None) -> List[str]:
    """The ids of the services in the registry that are a directory, complete or partial."""
    registry = registry or REGISTRY
    try:
        names = service_names(registry)
    except OSError:
        return []
    return [name for name in names if os.path.isdir(os.path.join(registry, name))]


def complete_service_ids(registry: Optional[str] = None) -> List[str]:
    """The ids of the services in the registry that are complete and are a directory."""
    registry = registry or REGISTRY
    try:
        names = service_names(registry)
    except OSError:
        return []
    return [
        name for name in names
        if os.path.isdir(os.path.join(registry, name)) and not is_partial(name, registry)
    ]


def blocks_in_use(
        exclude: Iterable[str] = (), registry: Optional[str] = None, blockdir: Optional[str] = None,
) -> Set[str]:
    """The blocks of the block directory that the complete services need, except those of
    ``exclude``, and the documents that the specification of any service points to.

    A partial service does not need a block of its filesystem: it does not use it. It
    needs its documents, because its specification points to them (the bytes of the
    service are the expanded ones). But a published document that a file of the catalogue
    holds is not in the result: no service needs a copy of it (see ``keep_blocks``). Raises
    ``MissingManifestError``, ``InvalidBlockIdError`` or ``StoredFormError`` if a service
    cannot be read, and the caller must then remove nothing.
    """
    skipped = set(exclude)
    used: Set[str] = set()
    for service_id in complete_service_ids(registry):
        if service_id in skipped:
            continue
        used.update(filesystem_blocks(service_id, registry, blockdir))
    for service_id in all_service_ids(registry):
        used.update(b for b in descriptor_blocks.service_blocks(service_dir(service_id, registry))
                    if not descriptor_block_index.is_published_document(b))
    return used


__all__ = [
    "MissingBlocksError",
    "MissingManifestError",
    "NOFS_MARKER",
    "PartialServiceError",
    "blocks_in_use",
    "check_blocks",
    "all_service_ids",
    "complete_service_ids",
    "filesystem_blocks",
    "is_partial",
    "keep_blocks",
    "mark_partial",
    "omit_fs_enabled",
    "registry_lock",
    "remove_unreadable_blocks",
    "require_complete",
    "service_names",
    "store_service",
    "unreadable_services",
]
