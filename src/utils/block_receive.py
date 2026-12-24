"""The calls that receive blocks, and the removal of the blocks of a refused service.

bee-rpc does not write a block that is in the block directory. Thus a call can need a block
that another call wrote, before a service of the registry names it. A removal of that block
makes the store of the first call fail (``MissingBlocksError``).

Each call that receives the blocks of a service holds a :class:`Receive` from before the
first block until its service is in the registry, or until it drops the service. The lock is
shared, between the threads and between the processes. A removal needs it exclusive, and it
does not wait: thus it takes no block that a call in progress uses.

A removal that cannot run is not lost. A refused import writes the ids of its blocks in a
file (:func:`remove_later`), and each :class:`Receive` that ends tries the removal. So the
blocks go when the last call that overlaps ends.

The lock and the files are in the folder ``<block directory>.receiving``, next to the block
directory: each entry in the block directory is a block for ``storage:prune_blocks``.

``storage:prune_blocks`` and the removal of the descriptor store do not take this lock.

The lock is outside every other lock: do not make a :class:`Receive` with the lock of the
registry held.
"""
import fcntl
import json
import os
import shutil
import uuid
from typing import Iterable, Optional, Set

from bee_rpc.utils import Enviroment

from src.utils import partial_service
from src.utils.block_tree import BLOCK_ID, block_tree
from src.utils.logger import LOGGER

_SUFFIX = ".receiving"
_PENDING = ".json"


def _folder(blockdir: Optional[str]) -> str:
    return os.path.normpath(blockdir or Enviroment.block_dir) + _SUFFIX


class Receive:
    """One call that receives blocks, from its creation to :meth:`release`.

    ``registry`` and ``blockdir`` are for a caller that keeps its own copy of the setting.
    With no block directory there is no block to keep, and this holds no lock.
    """

    def __init__(self, registry: Optional[str] = None, blockdir: Optional[str] = None):
        self._registry, self._blockdir = registry, blockdir or Enviroment.block_dir
        self._fd: Optional[int] = None
        if not os.path.isdir(self._blockdir):
            return
        folder = _folder(self._blockdir)
        os.makedirs(folder, exist_ok=True)
        fd = os.open(folder, os.O_RDONLY)
        try:
            fcntl.flock(fd, fcntl.LOCK_SH)  # It waits for a removal in progress.
        except BaseException:
            os.close(fd)
            raise
        self._fd = fd

    def release(self) -> None:
        """The call needs no block that only it names. A second call does nothing."""
        if self._fd is None:
            return
        fd, self._fd = self._fd, None
        os.close(fd)
        remove_pending(self._registry, self._blockdir)

    def __enter__(self) -> "Receive":
        return self

    def __exit__(self, *_) -> None:
        self.release()


def remove_later(blocks: Iterable[str], blockdir: Optional[str] = None) -> None:
    """Record blocks that a refused import added. :func:`remove_pending` removes the ones
    that no service of the registry needs, when no call receives blocks. The caller holds a
    :class:`Receive`, and its release makes the first try."""
    blocks = list(blocks)
    if not blocks:
        return
    name = os.path.join(_folder(blockdir), uuid.uuid4().hex)
    with open(name + ".tmp", "w") as f:
        json.dump(blocks, f)
    os.replace(name + ".tmp", name + _PENDING)


def remove_pending(registry: Optional[str] = None, blockdir: Optional[str] = None) -> None:
    """Remove the recorded blocks, if no call receives blocks now. It does not wait for
    one, and it does not raise. If the blocks of a service of the registry cannot be read,
    no block is removed, and the record stays."""
    blockdir = blockdir or Enviroment.block_dir
    folder = _folder(blockdir)
    try:
        if not any(name.endswith(_PENDING) for name in os.listdir(folder)):
            return
    except OSError:
        return
    # A generator that the garbage collector closes can end a Receive in any thread. The
    # lock of the registry is not reentrant.
    if partial_service.registry_lock_held():
        return
    try:
        fd = os.open(folder, os.O_RDONLY)
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return  # The call that holds the lock tries again when it ends.
            _remove(folder, registry or partial_service.REGISTRY, blockdir)
        finally:
            os.close(fd)
    except Exception as e:
        LOGGER(f"The blocks of the refused service are kept: {e}")


def _remove(folder: str, registry: str, blockdir: str) -> None:
    records, blocks = [], set()
    for name in os.listdir(folder):
        if not name.endswith(_PENDING):
            continue
        path = os.path.join(folder, name)
        try:
            with open(path) as f:
                blocks.update(b for b in json.load(f) if BLOCK_ID.fullmatch(b))
        except ValueError:
            LOGGER(f"The record {path} of blocks to remove cannot be read.")
        records.append(path)

    # No store runs during the removal: a service that a store moves can need a block.
    with partial_service.registry_lock(registry):
        used: Set[str] = set()
        for service in partial_service.service_names(registry):
            path = os.path.join(registry, service)
            if os.path.isdir(path):
                used.update(block_tree(path, blockdir))
        for block in blocks - used:
            _delete(os.path.join(blockdir, block))
    for path in records:
        _delete(path)


def _delete(path: str) -> None:
    try:
        if os.path.isdir(path):
            shutil.rmtree(path)
        else:
            os.remove(path)
    except FileNotFoundError:
        pass  # A prune removed it.
