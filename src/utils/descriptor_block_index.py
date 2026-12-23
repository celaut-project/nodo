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

Only the catalogue is in the index. The descriptors of ``${main.STORAGE}/descriptors/`` are the
other source that #803 asks for: ``_stamps`` is the place to add them.
"""
from __future__ import annotations

import os
import threading
from typing import Dict, Iterator, List, NamedTuple, Optional, Tuple

from bee_rpc.utils import BlockLocation, Enviroment, modify_env

from src.utils import descriptor_file
from src.utils.logger import LOGGER

MIN_INDEXED_TEXT = 512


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


def use() -> None:
    """Set the index in the bee-rpc of this process. Call it in each process that sends,
    receives or reads blocks."""
    modify_env(resolve_block=location)


def location(block_id: str) -> Optional[BlockLocation]:
    """The place of the block ``block_id`` in a file of the catalogue, or None.

    The first call in a process loads the index. A call during ``build`` gets a text of a file
    that did not change at once. For another block it waits for the end of the build: a stored
    service can name a text that is not in the index yet.
    """
    found = _valid(_rows.get(block_id))
    if found is None and not _built:
        with _lock:
            if not _built:
                _build()
        found = _valid(_rows.get(block_id))
    return found


def is_document(block_id: str) -> bool:
    """True if the index has the block in a file of the folder ``documents/``: the bytes of a
    published document. An author does not change them. The text of another file of the
    catalogue changes often."""
    found = location(block_id)
    return found is not None and _is_document_path(found.path)


def build() -> int:
    """Make the index of the files as they are now. Return its number of blocks."""
    with _lock:
        _build()
        return len(_rows)


def _is_document_path(path: str) -> bool:
    return descriptor_file.is_document(os.path.relpath(path, _root()))


def _root() -> str:
    return os.path.abspath(descriptor_file.ROOT)


def _valid(row: Optional[Row]) -> Optional[BlockLocation]:
    if row is None:
        return None
    try:
        st = os.stat(row.path)
    except OSError:
        return None
    if (st.st_size, st.st_mtime_ns) != (row.size, row.mtime_ns):
        return None
    return BlockLocation(path=row.path, offset=row.offset, length=row.length)


def _build() -> None:
    """``build``, with the lock. It raises nothing: a node with no index writes its blocks in
    the block directory, and each message is still valid."""
    global _built, _rows
    try:
        stored = _load()
        if not _rows:
            _rows = _index(stored)
        stamps = _stamps()
        rows = stored
        if {row.path: (row.size, row.mtime_ns) for row in stored} != stamps:
            rows = list(_texts(stamps, {row[1:]: row.block_id for row in stored}))
            _store(rows)
        _rows = _index(rows)
    except Exception as e:
        LOGGER(f"The index of the blocks of the catalogue was not made: {e}")
    finally:
        _built = True


def _index(rows: List[Row]) -> Dict[str, Row]:
    """The rows by block. If two files hold a text, the row of a document is used, so
    ``is_document`` does not depend on the order of the files."""
    out: Dict[str, Row] = {}
    for row in rows:
        if row.length >= MIN_INDEXED_TEXT and (
                row.block_id not in out or _is_document_path(row.path)):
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


def _store(rows: List[Row]) -> None:
    try:
        from src.database.sql_connection import SQLConnection
        SQLConnection().replace_descriptor_blocks(rows)
    except Exception as e:
        # The index in memory is complete. The next process makes it again.
        LOGGER(f"The table of the blocks of the catalogue was not written: {e}")
