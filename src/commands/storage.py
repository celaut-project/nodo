import contextlib
import io
import os
import shutil
from typing import List, NamedTuple, Optional, Set

from bee_rpc.block_driver import WITHOUT_BLOCK_POINTERS_FILE_NAME

from src.utils import descriptor_blocks, descriptor_store, partial_service
from src.utils.config import ConfigManager

env_manager = ConfigManager()

REGISTRY = env_manager.get("REGISTRY")
BLOCKDIR = env_manager.get("BLOCKDIR")


def _live_service_ids() -> Set[str]:
    """The services with a local instance that is not dead.

    A node that revives an instance builds it again from the filesystem of its service.
    If the database cannot be read, every service counts as live: nothing is dropped.
    """
    try:
        from src.database.sql_connection import SQLConnection

        return set(SQLConnection().get_live_local_service_ids())
    except Exception as e:
        print(f"Could not read the live instances ({e}). No filesystem is dropped.")
        return set(partial_service.complete_service_ids(REGISTRY))


class Garbage(NamedTuple):
    """What a removal would take. ``filesystems`` are the services that lose theirs."""
    services: int
    filesystems: List[str]
    blocks: List[str]
    named: int
    used: Set[str]  # The keys of the store that stay.
    descriptors: List[str]


class Unreadable(Exception):
    """A service cannot be read: nothing can be removed."""


def _filesystems_to_drop() -> List[str]:
    """The services that lose their filesystem, only with ``misc.OMIT_FS``. A service with a
    live instance stays complete, and so does one that has no block (its filesystem is in its
    specification)."""
    if not partial_service.omit_fs_enabled():
        return []
    live = _live_service_ids()
    dropping: List[str] = []
    for service_id in partial_service.complete_service_ids(REGISTRY):
        if service_id in live:
            print(f"Service {service_id[:6]} has a live instance: its filesystem stays.")
            continue
        if partial_service.filesystem_blocks(service_id, REGISTRY, BLOCKDIR):
            dropping.append(service_id)
    return dropping


def _database_keys() -> Set[str]:
    """The descriptors that the rows of the database name."""
    from src.database.sql_connection import SQLConnection

    return SQLConnection().descriptor_references()


def _garbage() -> Garbage:
    """What no service of the registry and no row of the database needs. It removes nothing.
    Raises if the registry, a service, the database, a row or the store cannot be read."""
    partial_service.service_names(REGISTRY)  # Raises: an empty list would free each block.
    services = partial_service.all_service_ids(REGISTRY)
    filesystems = _filesystems_to_drop()
    # The blocks that a service that stays complete needs stay, whoever else names them. A
    # block of a filesystem can have other blocks in it, at any depth.
    needed = partial_service.blocks_in_use(
        exclude=filesystems, registry=REGISTRY, blockdir=BLOCKDIR)

    unreadable = partial_service.unreadable_services(REGISTRY, BLOCKDIR)
    # The specification of a partial service is all that says which documents it needs.
    for service_id in services:
        if partial_service.is_partial(service_id, REGISTRY) and not os.path.isfile(os.path.join(
                REGISTRY, service_id, WITHOUT_BLOCK_POINTERS_FILE_NAME)):
            unreadable.setdefault(service_id, [])
    if unreadable:
        raise Unreadable("\n".join(
            f"The service {service_id} cannot be read. "
            + (f"This node does not hold its blocks {', '.join(absent)}." if absent
               else "Its blocks are not known.")
            for service_id, absent in unreadable.items()))

    named = _database_keys()
    held: Set[str] = set()
    for service_id in services:
        held.update(descriptor_blocks.service_blocks(os.path.join(REGISTRY, service_id)))
    for service_id in partial_service.complete_service_ids(REGISTRY):
        held.update(partial_service.filesystem_blocks(service_id, REGISTRY, BLOCKDIR))
    used = named | descriptor_store.keys_holding(held)

    return Garbage(
        services=len(services),
        filesystems=filesystems,
        blocks=sorted(set(os.listdir(BLOCKDIR)) - needed),
        named=len(named),
        used=used,
        descriptors=descriptor_store.garbage(used),
    )


def _size(path: str) -> int:
    """The bytes of a file or a folder. An entry that is not there now counts as zero."""
    if os.path.isdir(path):
        return sum(_size(os.path.join(folder, name))
                   for folder, _, names in os.walk(path) for name in names)
    try:
        return os.path.getsize(path)
    except FileNotFoundError:
        return 0  # Another process removed or renamed it after the scan.


def _report(found: Garbage) -> None:
    print(f"Read {found.services} service(s) of the registry. The rows of the database name "
          f"{found.named} descriptor(s).")
    for service_id in found.filesystems:
        print(f"Would drop the filesystem of the service {service_id}")
    total = 0
    for kind, folder, names in (("block", BLOCKDIR, found.blocks),
                                ("descriptor", descriptor_store.store_dir(), found.descriptors)):
        for name in names:
            size = _size(os.path.join(folder, name))
            total += size
            print(f"Would delete the {kind} {name} ({size} bytes)")
    print(f"Would delete {len(found.blocks)} block(s) and {len(found.descriptors)} "
          f"descriptor(s), {total} bytes. Nothing was removed.")
    if found.filesystems or found.blocks or found.descriptors:
        print("To remove them: nodo storage:prune_blocks --remove")


def _remove(found: Garbage) -> None:
    # Each marker is written before the first block is removed, so an interrupted run leaves
    # a service that the next run finishes.
    for service_id in found.filesystems:
        partial_service.mark_partial(service_id, REGISTRY)
    if found.filesystems:
        print(f"{len(found.filesystems)} service(s) are partial now.")

    for block in found.blocks:
        block_path = os.path.join(BLOCKDIR, block)
        try:
            if os.path.isdir(block_path):
                shutil.rmtree(block_path)
            else:
                os.remove(block_path)
        except FileNotFoundError:
            continue  # Another process removed or renamed it after the scan.
        print(f"Block {block[:6]} deleted")

    # It reads the age of each file again: a writer touches a file before it writes its row.
    removed = descriptor_store.collect_garbage(found.used)
    if removed:
        print(f"{removed} descriptor(s) deleted")


def prune_blocks(remove: bool = False) -> bool:
    """Report the blocks and the stored descriptors that nothing needs. With ``remove``,
    delete them. Return False if something cannot be read: then nothing is removed.

    A service needs the blocks that its ``_.json`` names and the blocks that
    those blocks name, at any depth (see ``block_tree``). A service that is one
    file names no blocks. A block can be one file or a multiblock directory.
    A service that the node keeps without its filesystem (``.nofs``) needs no block of
    its filesystem, but it needs the documents that its specification points to.

    A published document of ``contract/descriptors/documents/`` (not the stone) needs no copy in
    the block directory, also if a service points to it: the node reads it from its file
    (``src/utils/descriptor_block_index.py``). A removal deletes the copies that an older
    version of the node wrote.

    The database holds no block pointer: it names descriptors. A file of the descriptor
    store (``src/utils/descriptor_store.py``) stays if a row names it, if it holds a text
    that a service points to, or if such a file names it.

    With ``misc.OMIT_FS`` on, a removal also drops the filesystem of each complete service
    with no live instance. With it off, it does not change a service.
    """
    # No store runs during the removal: a prune must see each service that a store moves.
    # The messages are written after the lock: an output that is blocked must not stop a store.
    messages = io.StringIO()
    failure: Optional[str] = None
    try:
        with partial_service.registry_lock(REGISTRY), contextlib.redirect_stdout(messages):
            try:
                found = _garbage()
            except (Unreadable, descriptor_store.DescriptorStoreError) as e:
                failure = str(e)
            except Exception as e:
                failure = f"{type(e).__name__}: {e}"
            else:
                (_remove if remove else _report)(found)
    finally:
        print(messages.getvalue(), end="")
    if failure:
        print(f"{failure}\nNothing was removed.")
    return failure is None
