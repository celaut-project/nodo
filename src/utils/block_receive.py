"""The calls that receive blocks, and the removal of the blocks of a refused service.

bee-rpc does not write a block that is in the block directory. Thus a call can need a block
that another call wrote, before a service of the registry names it. A removal of that block
makes the store of the first call fail (``MissingBlocksError``).

A call that receives a service holds a :class:`Receive` from before the first block until
its service is in the registry, or until it drops the service: ``nodo import``, the gateway
request, the download from a peer and the local pack. The lock is shared, between the
threads and between the processes. The removal of this module needs it exclusive, so it
does not run while one of these calls holds it. Other calls that receive or write blocks
do not take it, and neither do ``storage:prune_blocks`` and the removal of the descriptor
store.

A refused import writes the ids of its blocks in a file (:func:`remove_later`), and each
:class:`Receive` that ends tries the removal (:func:`remove_pending`). The removal waits for
no lock. If a lock is held, the file stays for a later try.

The lock and the files are in the folder ``<block directory>.receiving``, next to the block
directory: each entry in the block directory is a block for ``storage:prune_blocks``. If the
node cannot make or open this folder, a call receives with no lock, and its refused blocks
stay.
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
    It makes the block directory if it is not there, so that the first call holds the lock
    too. It does not raise ``OSError``: if a folder cannot be made, or the lock cannot be
    taken, it logs that and holds no lock.
    """

    def __init__(self, registry: Optional[str] = None, blockdir: Optional[str] = None):
        self._registry, self._blockdir = registry, blockdir or Enviroment.block_dir
        self._fd: Optional[int] = None
        try:
            os.makedirs(self._blockdir, exist_ok=True)
            folder = _folder(self._blockdir)
            os.makedirs(folder, exist_ok=True)
            fd = os.open(folder, os.O_RDONLY)
            try:
                fcntl.flock(fd, fcntl.LOCK_SH)  # It waits for a removal in progress.
            except BaseException:
                os.close(fd)
                raise
            self._fd = fd
        except OSError as e:
            LOGGER(f"The blocks are received with no lock, and none is removed: {e}")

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
    """Remove the recorded blocks, if no :class:`Receive` is held. It waits for no lock,
    and it does not raise. If the blocks of a service of the registry cannot be read, no
    block is removed, and the records stay."""
    blockdir = blockdir or Enviroment.block_dir
    folder = _folder(blockdir)
    try:
        if not any(name.endswith(_PENDING) for name in os.listdir(folder)):
            return
    except OSError:
        return
    try:
        fd = os.open(folder, os.O_RDONLY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            _remove(folder, registry or partial_service.REGISTRY, blockdir)
        except BlockingIOError:
            pass  # A lock is held. A later call tries again.
        finally:
            os.close(fd)
    except Exception as e:
        LOGGER(f"The blocks of the refused service are kept: {e}")


def _recorded(path: str) -> Set[str]:
    """The block ids of the record at ``path``; none if it is not a list of them."""
    try:
        with open(path) as f:
            ids = json.load(f)
    except ValueError:
        ids = None
    if not isinstance(ids, list) or not all(isinstance(b, str) for b in ids):
        LOGGER(f"The record {path} of blocks to remove is not a list of ids. It is removed.")
        return set()
    return {b for b in ids if BLOCK_ID.fullmatch(b)}


def _remove(folder: str, registry: str, blockdir: str) -> None:
    records, blocks = [], set()
    for name in os.listdir(folder):
        if not name.endswith(_PENDING):
            continue
        path = os.path.join(folder, name)
        try:
            blocks.update(_recorded(path))
        except OSError as e:
            LOGGER(f"The record {path} of blocks to remove cannot be read: {e}")
            continue
        records.append(path)

    # No store runs during the removal: a service that a store moves can need a block. The
    # exclusive lock is held, so this does not wait: each new call would wait too.
    with partial_service.registry_lock(registry, blocking=False):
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
