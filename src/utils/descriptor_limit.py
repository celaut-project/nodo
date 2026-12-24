"""The optional limit to the disk space of the stored descriptors (#819).

``main.MAX_DESCRIPTOR_STORE_SIZE`` is in bytes. With no value there is no limit, and this
module changes nothing.

**What counts.** Each file of the descriptor store (src/utils/descriptor_store.py), and each
entry of the block directory that is not a block of the filesystem of a service of the
registry. A block with a text that a file of the store has is not counted a second time.
The files of ``contract/descriptors/`` do not count.

**The check.** :func:`admit` is around each write that the node does for a descriptor: a file
of the store, a block of a text, and the block of a message with its texts. A lock between
the threads and the processes is held from the check to the end of the write, so these writes
do not pass the limit together. Other writers are not checked: the blocks that bee-rpc
receives, the copies of ``partial_service.keep_blocks`` and the filesystem blocks of an
import or a pack. The next check counts what they wrote.

**The locks.** The order is: the lock of the registry, the lock of the limit, the lock of
the database. The removal and the block index read the database with the lock of the limit
held. Thus no thread takes the lock of the limit inside a transaction of the database
(:func:`admit` raises): a write to the store comes before the transaction. A write with
only descriptors of the contract adds no file and takes no lock.

**The removal.** When new bytes do not fit, the node removes what nothing needs, the oldest
first, until they fit. It does not remove an entry that changed in the last
``descriptor_store.GARBAGE_AGE_SECONDS`` (a write in progress, or a use now), nor what such
an entry names, nor a staging entry. It removes nothing if the registry, a service, the
database, a row or a store file cannot be read, or during a store of a service in this
thread.
"""
from __future__ import annotations

import contextlib
import fcntl
import os
import shutil
import time
from typing import Callable, Iterable, List, NamedTuple, Optional, Set, Tuple

from bee_rpc.block_driver import WITHOUT_BLOCK_POINTERS_FILE_NAME
from bee_rpc.reader import block_exists
from bee_rpc.utils import Enviroment

from src.utils.block_tree import BLOCK_ID, block_tree, manifest_block_ids
from src.utils.config import ConfigManager
from src.utils.config_validation import DESCRIPTOR_STORE_SIZE_KEY, config_count
from src.utils.logger import LOGGER


class Unreadable(Exception):
    """What the node needs is not known: nothing can be removed."""


class Needed(NamedTuple):
    blocks: Set[str]  # The blocks of the block directory that stay.
    used: Set[str]  # The keys of the store that stay.
    services: int
    named: int  # The keys that the rows of the database name.


def max_bytes() -> Optional[int]:
    """The limit, or None for no limit."""
    return config_count(ConfigManager().get(DESCRIPTOR_STORE_SIZE_KEY),
                        DESCRIPTOR_STORE_SIZE_KEY, minimum=0)


def _database_keys() -> Set[str]:
    """The descriptors that the rows of the database name."""
    from src.database.sql_connection import SQLConnection

    return SQLConnection().descriptor_references()


def needed(registry: str, blockdir: str, database_keys: Callable[[], Set[str]],
           filesystems: Iterable[str] = (), held_more: Iterable[str] = ()) -> Needed:
    """What the services of ``registry`` and the rows of the database need. It removes
    nothing. ``filesystems`` are the services that lose theirs. ``held_more`` has more
    blocks that stay, and the files of the store with their texts stay too. Raises if the
    registry, a service, the database, a row or the store cannot be read."""
    from src.utils import descriptor_blocks, descriptor_store, partial_service

    partial_service.service_names(registry)  # Raises: an empty list would free each block.
    services = partial_service.all_service_ids(registry)
    held_more = set(held_more)
    # The blocks that a service that stays complete needs stay, whoever else names them. A
    # block of a filesystem can have other blocks in it, at any depth.
    blocks = partial_service.blocks_in_use(
        exclude=filesystems, registry=registry, blockdir=blockdir) | held_more

    unreadable = partial_service.unreadable_services(registry, blockdir)
    # The specification of a partial service is all that says which documents it needs.
    for service_id in services:
        if partial_service.is_partial(service_id, registry) and not os.path.isfile(os.path.join(
                registry, service_id, WITHOUT_BLOCK_POINTERS_FILE_NAME)):
            unreadable.setdefault(service_id, [])
    if unreadable:
        raise Unreadable("\n".join(
            f"The service {service_id} cannot be read. "
            + (f"This node does not hold its blocks {', '.join(absent)}." if absent
               else "Its blocks are not known.")
            for service_id, absent in unreadable.items()))

    named = database_keys()
    held = set(held_more)
    for service_id in services:
        held.update(descriptor_blocks.service_blocks(os.path.join(registry, service_id)))
    for service_id in partial_service.complete_service_ids(registry):
        held.update(partial_service.filesystem_blocks(service_id, registry, blockdir))
    used = named | descriptor_store.keys_holding(held)
    return Needed(blocks=blocks, used=used, services=len(services), named=len(named))


def size_of(path: str) -> int:
    """The bytes of a file or a folder. An entry that is not there now counts as zero."""
    if os.path.isdir(path):
        return sum(size_of(os.path.join(folder, name))
                   for folder, _, names in os.walk(path) for name in names)
    try:
        return os.path.getsize(path)
    except FileNotFoundError:
        return 0  # Another process removed or renamed it after the scan.


def touch(path: str) -> None:
    """The entry at ``path`` is used now: a removal must wait."""
    with contextlib.suppress(OSError):
        os.utime(path)


def _names(folder: str) -> List[str]:
    try:
        return os.listdir(folder)
    except FileNotFoundError:
        return []


def _filesystems(registry: str, blockdir: str) -> Set[str]:
    """The blocks of the filesystems of the services. The blocks of a service that cannot
    be read are not known, so they count."""
    from src.utils import partial_service

    out: Set[str] = set()
    for service_id in partial_service.complete_service_ids(registry):
        try:
            out.update(partial_service.filesystem_blocks(service_id, registry, blockdir))
        except Exception as e:
            LOGGER(f"The filesystem blocks of the service {service_id} are not known: {e}")
    return out


def _entries() -> List[Tuple[str, str, int]]:
    """``(name, path, bytes)`` of each thing that counts."""
    from src.utils import descriptor_block_index, descriptor_store, partial_service

    store, blockdir = descriptor_store.store_dir(), Enviroment.block_dir
    out = [(name, os.path.join(store, name), size_of(os.path.join(store, name)))
           for name in _names(store)]
    filesystems = _filesystems(partial_service.REGISTRY, blockdir)
    in_store = os.path.join(store, "")
    for name in _names(blockdir):
        if name in filesystems:
            continue
        path = os.path.join(blockdir, name)
        if os.path.isfile(path):
            place = descriptor_block_index.location(name)
            if place is not None and place.path.startswith(in_store):
                continue  # A file of the store has this text, and it counts there.
        out.append((name, path, size_of(path)))
    return out


def usage() -> int:
    """The bytes that count against the limit."""
    return sum(size for _, _, size in _entries())


def _stamp(path: str) -> Tuple[float, float]:
    """``(time of change of the content, time of the last change of any kind)``. A move or
    a copy can keep an old first time, so the age of an entry is from the second."""
    st = os.stat(path)
    return st.st_mtime, max(st.st_mtime, st.st_ctime)


def _removable() -> List[Tuple[float, str, str]]:
    """``(time, kind, path)`` of each entry that nothing needs and that is old, the oldest
    first. Raises if what the node needs cannot be known."""
    from src.utils import descriptor_store, partial_service

    store, blockdir = descriptor_store.store_dir(), Enviroment.block_dir
    old_before = time.time() - descriptor_store.GARBAGE_AGE_SECONDS
    old, young = [], set()
    for name in _names(blockdir):
        if not BLOCK_ID.fullmatch(name):
            continue  # A staging entry: a write can be in progress.
        path = os.path.join(blockdir, name)
        try:
            written, changed = _stamp(path)
        except FileNotFoundError:
            continue
        if changed <= old_before:
            old.append((written, "block", path))
        else:
            young.add(name)
            if os.path.isdir(path):
                young.update(block_tree(path, blockdir))

    keep = needed(partial_service.REGISTRY, blockdir, _database_keys, held_more=young)
    out = [entry for entry in old if os.path.basename(entry[2]) not in keep.blocks]
    for name in _names(store):
        if name in keep.used or not BLOCK_ID.fullmatch(name):
            continue
        path = os.path.join(store, name)
        try:
            written, changed = _stamp(path)
        except FileNotFoundError:
            continue
        if changed <= old_before:
            out.append((written, "descriptor", path))
    return sorted(out)


def _delete(kind: str, path: str) -> None:
    from src.utils import descriptor_block_index

    try:
        if os.path.isdir(path):
            shutil.rmtree(path)
        else:
            os.remove(path)
    except FileNotFoundError:
        return
    if kind == "descriptor":
        descriptor_block_index.remove_file(path)
    LOGGER(f"The {kind} {os.path.basename(path)} was removed: the descriptor store is full.")


def _free(target: int) -> None:
    """Remove what nothing needs, the oldest first, until at most ``target`` bytes count."""
    while True:
        counted = {path: size for _, path, size in _entries()}
        total = sum(counted.values())
        if total <= target:
            return
        removed = False
        for _, kind, path in _removable():
            if total <= target:
                break
            if not counted.get(path):
                continue  # A filesystem block, or a copy of a text of the store.
            _delete(kind, path)
            total -= counted[path]
            removed = True
        if not removed:
            return
        # A multiblock that names a removed block cannot be read. bee-rpc would ask a peer
        # to skip it, so it goes too. A copy of a removed store file counts now: thus the
        # loop counts again.
        _remove_broken()


def _remove_broken() -> None:
    blockdir = Enviroment.block_dir
    while True:
        broken = [
            path for _, kind, path in _removable()
            if kind == "block" and os.path.isdir(path)
            and not all(block_exists(name) for name in manifest_block_ids(path))
        ]
        if not broken:
            return
        for path in broken:
            _delete("block", path)


@contextlib.contextmanager
def _lock():
    """One check and write at a time, between the threads and between the processes."""
    os.makedirs(Enviroment.block_dir, exist_ok=True)
    fd = os.open(Enviroment.block_dir, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def admit(missing: Callable[[], int], write: Callable[[], None]) -> None:
    """Call ``write`` if the limit has room for the bytes that ``missing`` returns, and
    else raise ``descriptor_store.DescriptorStoreFull`` with nothing written.

    ``missing`` returns the bytes that ``write`` adds, and touches each entry that the
    caller uses and that is there already. It is not called when there is no limit.
    """
    from src.database.sql_connection import in_transaction
    from src.utils import descriptor_store, partial_service

    limit = max_bytes()
    if limit is None:
        write()
        return
    if in_transaction():
        raise RuntimeError(
            "A descriptor write inside a database transaction would deadlock with a removal.")
    with _lock():
        size = missing()
        if not size or usage() + size <= limit:
            write()
            return

    # A removal needs the lock of the registry, so that no store moves a service now. It
    # is always taken before the lock of the limit. A store of this thread holds it: the
    # service of that store is not in the registry yet, so nothing is removed.
    inside_store = partial_service.registry_lock_held()
    registry = contextlib.nullcontext()
    if not inside_store and size <= limit:
        registry = partial_service.registry_lock()
    with registry, _lock():
        size = missing()
        if size and size <= limit and not inside_store:
            try:
                _free(limit - size)
            except Exception as e:
                LOGGER(f"Nothing more was removed from the descriptor store: "
                       f"{type(e).__name__}: {e}")
        if size and usage() + size > limit:
            raise descriptor_store.DescriptorStoreFull(
                f"The descriptor store of this node is full: {size} bytes of descriptors "
                f"do not fit in {DESCRIPTOR_STORE_SIZE_KEY} ({limit} bytes).")
        write()
