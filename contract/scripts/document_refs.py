"""Add the reference to the stone to each document and to each class descriptor (rule 3.13
of ``contract/descriptors/REASON.md``).

Each path of the graph of descriptors must end at the stone (rule 3.12). A document names no
descriptor in its own bytes, and a class descriptor names only documents, other class
descriptors and lexicons, so each of them holds a line ``refs`` with the id of the stone, with
no name (the alien does not know what a stone is):

- the formal of a document is its exact bytes, then the trailer
  ``\\nrefs=<id of the stone>``;
- the formal of a class descriptor has the id of the stone in its line ``refs``, in its
  place by the order of the keys (rule 3.1). The other ids of the line (the lexicons of
  ``classes/REASON.md``) stay.

The line is part of the formal, so it is part of the id.

Run ``python -m contract.scripts.document_refs`` from the root of the repository, then
``python -m src.utils.descriptor_file --cascade`` to write the new ids in the other files.
The script does nothing for a document that already has the trailer.
"""
import os

from src.utils import descriptor_file as df

STONE = "stone"
PREFIX = b"\nrefs="


def trailer(stone_id: str) -> bytes:
    return PREFIX + stone_id.encode()


def stone_id(root: str = df.ROOT) -> str:
    return df.formal_id(df.read(os.path.join(root, df.DOCUMENTS, STONE + df.SUFFIX)).formal)


def _with_line(formal: bytes, line: bytes) -> bytes:
    """The lines of a formal of key=value lines, with the ids of ``line`` (``refs=<ids>``) in
    its line ``refs``. The other ids of that line stay. The ids are sorted, the lines are
    sorted by key."""
    lines = formal.split(b"\n")
    old = [l for l in lines if l.startswith(b"refs=")]
    items = old[0][len(b"refs="):].split(b"; ") if old else []
    for item in line[len(b"refs="):].split(b"; "):
        if item not in items:
            items.append(item)
    lines = [l for l in lines if not l.startswith(b"refs=")] + [b"refs=" + b"; ".join(sorted(items))]
    return b"\n".join(sorted(lines, key=lambda l: l.split(b"=", 1)[0]))


def add(root: str = df.ROOT) -> list:
    """Add the reference to the stone to each document and class descriptor (not the stone).
    Return the files that changed."""
    tail = trailer(stone_id(root))
    changed = []
    for rel in df.files(root):
        is_doc = df.is_document(rel)
        if not (is_doc or df.is_class(rel)) or os.path.basename(rel) == STONE + df.SUFFIX:
            continue
        path = os.path.join(root, rel)
        with open(path, "rb") as f:
            data = f.read()
        head, formal = data.split(df.MARKER, 1)
        formal = formal[:-1]
        if is_doc:
            # The first form of the trailer had a name: drop it.
            old = b"\nrefs=the stone is " + tail[len(PREFIX):]
            base = formal[: -len(old)] if formal.endswith(old) else formal
            new = base if base.endswith(tail) else base + tail
        else:
            new = _with_line(formal, tail[1:])
        if new == formal:
            continue
        with open(path, "wb") as f:
            f.write(head + df.MARKER + new + b"\n")
        changed.append(rel)
    return changed


if __name__ == "__main__":
    for r in add():
        print(f"updated {r}")
