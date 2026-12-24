"""Where the texts of the catalogue are, for bee-rpc: blocks with no second copy (#803).

The files of ``contract/descriptors/`` hold the texts that most messages carry. bee-rpc finds
a block as a file of the block directory, or with the function ``resolve_block``. That
function is ``location``: it gives the file of the catalogue, the offset and the length of a
text. Thus the node asks a peer to skip a text, and sends it, with no copy of it in the block
directory. ``use`` sets the function in a process.

The index has each text of ``MIN_INDEXED_TEXT`` bytes or more, and the sender makes blocks of
``descriptor_blocks.MIN_BLOCK_TEXT`` bytes or more. The node can thus also skip the blocks of
a sender with a lower limit than its own.

The table ``descriptor_block`` has a row for each text of each file, also for a small one, with
the size and the time of change of the file. If these are the same for all the files, ``build``
reads no file. If not, it calculates the hash of the texts of the files that changed.

``location`` checks the size and the time too, so a file that changed or that is absent gives
no location. If a range has other bytes with the same size and time, bee-rpc finds it: it
compares the range with the id of the block at each read, and the read fails with no byte.

**The descriptor store.** The index also has the texts of the files of
``${main.STORAGE}/descriptors/`` (src/utils/descriptor_store.py). The content of such a file
does not change, because its name is its hash. A new write of the same descriptor changes
only its time, so the index compares the size only, and the ``mtime_ns`` of its row is 0.
``add_file`` adds a file that this process writes, and ``remove_file`` takes out a file that
it deletes. The next ``build`` writes these changes to the table. A file that another process
writes is in the index after the next ``build``.

A block of the block directory that is also in the store stays where it is: a stored service
can need it.
"""
from __future__ import annotations

import os
import re
import threading
from itertools import chain
from typing import Dict, Iterator, List, NamedTuple, Optional, Tuple

from bee_rpc.utils import BlockLocation, Enviroment, modify_env

from src.utils import descriptor_file, formal_parts
from src.utils.logger import LOGGER

MIN_INDEXED_TEXT = 512

# The documents that the scripts of ``contract/scripts/`` write: the stone (``stone.py``) and
# the extracts of the ``.proto`` files (``schemas.py``). Their text changes with the contract.
_WRITTEN_DOCUMENT = re.compile(r"(?:stone|(?:celaut|chat|observe|succession)-proto-.+)\.descriptor")


class Row(NamedTuple):
    """One text: the columns of the table ``descriptor_block``."""
    block_id: str
    path: str
    offset: int
    length: int
    size: int
    mtime_ns: int


# One build at a time. A call of ``location`` for an unknown block waits for it.
_lock = threading.Lock()
_built = False
_rows: Dict[str, Row] = {}
# The texts of the store files that this process wrote. A build does not change them.
_added: Dict[str, Row] = {}


def use() -> None:
    """Set the index in the bee-rpc of this process. Call it in each process that sends,
    receives or reads blocks."""
    modify_env(resolve_block=location)


def location(block_id: str) -> Optional[BlockLocation]:
    """The place of the block ``block_id`` in a file of the catalogue or of the store, or
    None.

    The first call in a process loads the index. A call during ``build`` gets a text of a file
    that did not change at once. For another block it waits for the end of the build: a stored
    service can name a text that is not in the index yet.
    """
    found = _valid(_rows.get(block_id)) or _valid(_added.get(block_id))
    if found is None and not _built:
        new = None
        with _lock:
            if not _built:
                new = _build()
        _store(new)
        found = _valid(_rows.get(block_id))
    return found


def is_published_document(block_id: str) -> bool:
    """True if the index has the block in a file of a published document, for example an RFC.
    The project does not write its text. The project writes the text of each other file of the
    catalogue, also of some files of ``documents/`` (the stone), and it can change."""
    found = location(block_id)
    return found is not None and _is_published(found.path)


def add_file(path: str) -> None:
    """Add the texts of the store file at ``path``. It raises nothing: without the row, the
    node writes the block in the block directory."""
    try:
        for row in _store_texts(path):
            if row.length >= MIN_INDEXED_TEXT:
                _added[row.block_id] = row
    except Exception as e:
        LOGGER(f"The descriptor file {path} was not indexed: {e}")


def remove_file(path: str) -> None:
    """Take out the texts of the store file at ``path``."""
    for rows in (_rows, _added):
        for block_id, row in list(rows.items()):
            if row.path == path:
                rows.pop(block_id, None)


def store_rows() -> Dict[str, List[Row]]:
    """A row for each text of each file of the store, by its path. A file that has a row in
    the table with the same size is not hashed again. Raises if a file cannot be read."""
    return _store_files(_load(), strict=True)


def build() -> int:
    """Make the index of the files as they are now. Return its number of blocks."""
    with _lock:
        new, count = _build(), len(_rows)
    _store(new)
    return count


def _is_published(path: str) -> bool:
    return (descriptor_file.is_document(os.path.relpath(path, _root()))
            and not _WRITTEN_DOCUMENT.fullmatch(os.path.basename(path)))


def _root() -> str:
    return os.path.abspath(descriptor_file.ROOT)


def _valid(row: Optional[Row]) -> Optional[BlockLocation]:
    if row is None:
        return None
    try:
        st = os.stat(row.path)
    except OSError:
        return None
    # A row of the store has no time of change (see the module docstring).
    if st.st_size != row.size or row.mtime_ns and st.st_mtime_ns != row.mtime_ns:
        return None
    return BlockLocation(path=row.path, offset=row.offset, length=row.length)


def _build() -> Optional[List[Row]]:
    """``build``, with the lock. Return the rows if the table does not have them. The caller
    writes them after it releases the lock: the database can be busy, and a request must not
    wait for it. It raises nothing: a node with no index writes its blocks in the block
    directory, and each message is still valid."""
    global _built, _rows
    try:
        stored = _load()
        if not _rows:
            _rows = _index(stored)
        catalogue = [row for row in stored if row.mtime_ns]
        old_store = [row for row in stored if not row.mtime_ns]
        stamps = _stamps()
        changed = {row.path: (row.size, row.mtime_ns) for row in catalogue} != stamps
        if changed:
            catalogue = list(_texts(stamps, {row[1:]: row.block_id for row in catalogue}))
        try:
            store = list(chain.from_iterable(_store_files(old_store).values()))
        except Exception as e:
            LOGGER(f"The descriptor store was not indexed: {e}")
            store = old_store
        rows = catalogue + store
        _rows = _index(rows)
        return rows if changed or sorted(store) != sorted(old_store) else None
    except Exception as e:
        LOGGER(f"The index of the blocks was not made: {e}")
        return None
    finally:
        _built = True


def _index(rows: List[Row]) -> Dict[str, Row]:
    """The rows by block. If two files hold a text, the row of a published document is
    used, so ``is_published_document`` does not depend on the order of the files."""
    out: Dict[str, Row] = {}
    for row in rows:
        if row.length >= MIN_INDEXED_TEXT and (
                row.block_id not in out or _is_published(row.path)):
            out[row.block_id] = row
    return out


def _stamps() -> Dict[str, Tuple[int, int]]:
    """The size and the time of change of each file of the catalogue, by its path."""
    root = _root()
    out: Dict[str, Tuple[int, int]] = {}
    for rel in descriptor_file.files(root):
        path = os.path.join(root, rel)
        st = os.stat(path)
        out[path] = (st.st_size, st.st_mtime_ns)
    return out


def _store_texts(path: str, known: Optional[Dict[Tuple[int, int], str]] = None) -> List[Row]:
    """A row for each text of the store file at ``path``. ``known`` has block ids by offset
    and length: these texts are not hashed again."""
    with open(path, "rb") as f:
        size = os.fstat(f.fileno()).st_size
        ranges = [(offset, length) for kind, offset, length in formal_parts.scan(f)
                  if kind == formal_parts.TEXT]
    return [Row((known or {}).get((offset, length)) or descriptor_file.hash_range(
                path, offset, length, [Enviroment.hash_factory])[0],
                path, offset, length, size, 0)
            for offset, length in ranges]


def _store_files(stored: List[Row], strict: bool = False) -> Dict[str, List[Row]]:
    """``_store_texts`` of each file of the store, by its path. ``stored`` has rows of
    before. A file that cannot be read raises with ``strict``, and else it is not in the
    result."""
    # Here, not above: descriptor_store imports this module.
    from src.utils import descriptor_store

    known: Dict[str, Dict[Tuple[int, int], str]] = {}
    sizes: Dict[str, int] = {}
    for row in stored:
        if not row.mtime_ns:
            known.setdefault(row.path, {})[(row.offset, row.length)] = row.block_id
            sizes[row.path] = row.size
    out: Dict[str, List[Row]] = {}
    for path in descriptor_store.files():
        try:
            same = sizes.get(path) == os.stat(path).st_size
            out[path] = _store_texts(path, known.get(path) if same else None)
        except Exception as e:
            if strict:
                raise ValueError(f"The descriptor file {path} cannot be read: {e}") from e
            LOGGER(f"The descriptor file {path} was not indexed: {e}")
    return out


def _texts(stamps: Dict[str, Tuple[int, int]],
           known: Dict[Tuple[str, int, int, int, int], str]) -> Iterator[Row]:
    """A row for each text of the files of ``stamps``. ``known`` has the block id of each row
    of the last build, by its other columns: these texts are not hashed again. ``stamps`` is
    older than the first read, so ``location`` sees a file that changes after that."""
    root = _root()
    rels: List[str] = []
    for path in stamps:
        try:
            descriptor_file.formal_range(path)
        except Exception as e:
            LOGGER(f"The descriptor file {path} was not read: {e}")
            continue
        rels.append(os.path.relpath(path, root))
    # The end of a text depends on the ids that the other files have, so one file that
    # changed can move the texts of another one. Thus the parser reads all the files.
    catalog = descriptor_file._Catalog(root, rels)
    for i, rel in enumerate(rels):
        path = os.path.join(root, rel)
        for offset, length in catalog.text_ranges(i):
            place = (path, offset, length, *stamps[path])
            block_id = known.get(place) or descriptor_file.hash_range(
                path, offset, length, [Enviroment.hash_factory])[0]
            yield Row(block_id, *place)


def _load() -> List[Row]:
    try:
        from src.database.sql_connection import SQLConnection
        return [Row(*row) for row in SQLConnection().get_descriptor_blocks()]
    except Exception as e:
        LOGGER(f"The table of the blocks of the catalogue was not read: {e}")
        return []


def _store(rows: Optional[List[Row]]) -> None:
    if rows is None:
        return
    try:
        from src.database.sql_connection import SQLConnection
        SQLConnection().replace_descriptor_blocks(rows)
    except Exception as e:
        # The index in memory is complete. The next process makes it again.
        LOGGER(f"The table of the blocks of the catalogue was not written: {e}")
