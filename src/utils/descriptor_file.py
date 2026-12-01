"""Read a descriptor file of ``contract/descriptors/`` (see ``contract/descriptors/REASON.md``).

A descriptor file holds one ``celaut.Descriptor``: a ``tags:`` line, the prose, and the
formal after the first line ``=== formal``. The formal is the bytes after that line, up to
the end of the file, without the last newline. Only these bytes are the identity of the
descriptor: a change to the tags or to the prose does not change its id. A descriptor does
not hold the descriptors that its formal names by their ids: the bibliography of the message
holds them (``Service.bibliography``, ``Signed.Body.bibliography``, REASON 2.9).
``bibliography`` gives the files that a writer puts in it.

The formal of a document (folder ``documents/``) is the exact bytes of the document. It
is not ``key=value`` lines, and it can hold any byte.

Each folder holds the descriptors of one use: one place, or a group of places, of
``celaut.proto``. The ``REASON.md`` of a folder gives its class in a line ``Class: `x```.

Run this module to write the generated part of ``contract/descriptors/INDEX.md``:
``python -m src.utils.descriptor_file``. With ``--cascade``, it first replaces the old
id of each formal that changed since ``HEAD`` with its new id, in all the files.
"""
import hashlib
import os
import re
from typing import Dict, Iterable, List, NamedTuple, Optional, Tuple

SUFFIX = ".descriptor"
TAGS_PREFIX = b"tags:"
MARKER = b"\n=== formal\n"
ROOT = os.path.join(os.path.dirname(__file__), "..", "..", "contract", "descriptors")
INDEX = "INDEX.md"
FOLDER_RULES = "REASON.md"
CLASS_LINE = re.compile(r"^Class: `([a-z-]+)`\.?$", re.MULTILINE)
BEGIN = "<!-- BEGIN GENERATED: python -m src.utils.descriptor_file -->"
END = "<!-- END GENERATED -->"


class DescriptorFileError(ValueError):
    """The bytes of a file do not follow the format of a descriptor file."""


class DescriptorFile(NamedTuple):
    tags: List[str]
    prose: str
    formal: bytes


def parse(data: bytes) -> DescriptorFile:
    """The tags, the prose and the formal of the bytes of a descriptor file."""
    if not data.endswith(b"\n"):
        raise DescriptorFileError("the file must end with a newline")
    if not data.startswith(TAGS_PREFIX):
        raise DescriptorFileError("the first line must start with 'tags:'")
    if MARKER not in data:
        raise DescriptorFileError("the file has no line '=== formal'")
    head, formal = data.split(MARKER, 1)
    formal = formal[:-1]
    if b"\r" in head:
        raise DescriptorFileError("the tags or the prose have a carriage return: use LF only")
    if not formal:
        raise DescriptorFileError("the formal is empty")
    try:
        text = head.decode("utf-8")
    except UnicodeDecodeError as e:
        raise DescriptorFileError(f"the tags and the prose are not UTF-8: {e}") from None
    first, _, prose = text.partition("\n")
    tags = [t.strip() for t in first[len("tags:"):].split(",") if t.strip()]
    return DescriptorFile(tags=tags, prose=prose.strip("\n"), formal=formal)


def read(path: str) -> DescriptorFile:
    """The descriptor in the file at ``path``."""
    with open(path, "rb") as f:
        return parse(f.read())


def hash_type() -> str:
    """The type of the hash of an id: the digest of the empty input (REASON 6.3)."""
    return hashlib.blake2b(b"", digest_size=32).hexdigest()


def _blake2b_256(data: bytes) -> str:
    return hashlib.blake2b(data, digest_size=32).hexdigest()


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# The algorithms that this module can check, by their type.
ALGORITHMS = {f(b""): f for f in (_blake2b_256, _sha256)}
ID = re.compile(rb"\b([0-9a-f]{64}):([0-9a-f]{64})\b")
DOCUMENTS = "documents"


def is_document(rel: str) -> bool:
    """True if the file at ``rel`` is a document: its formal is the bytes of the document."""
    return rel.split(os.sep)[0] == DOCUMENTS


def references(formal: bytes) -> List[str]:
    """The ids in a formal of ``key=value`` lines, in the order of their first occurrence.

    The bibliography of the message holds one descriptor for each of them (REASON 2.9).
    Do not use it on a document: its bytes are not a formal of ``key=value`` lines, and a
    document names no descriptor.
    """
    out: List[str] = []
    for m in ID.finditer(formal):
        fid = m.group(0).decode()
        if fid not in out:
            out.append(fid)
    return out


def bibliography(formals: Iterable[bytes], root: str = ROOT) -> List[Tuple[str, str]]:
    """The full bibliography that nodo writes for a message whose descriptors have
    ``formals``, so that the message is self-contained (REASON 2.9).

    It is the closure: each file whose id is in one of ``formals``, or in the formal of a
    file of the closure. The formal of a document names no file. The result has one
    ``(id, file)`` pair for each file, with the first id that names it, sorted by the bytes
    of the formals. The contract does not fix the order: this one is the choice of nodo,
    so that the same formals give the same bibliography (a reproducible build).

    It raises ``KeyError`` with the id, for an id that no file of ``root`` has, or whose
    type is not an algorithm of ``ALGORITHMS``.
    """
    contents = {rel: read(os.path.join(root, rel)).formal for rel in files(root)}
    digests: Dict[str, Dict[str, str]] = {}

    def find(fid: str) -> str:
        typ, digest = fid.split(":")
        algorithm = ALGORITHMS.get(typ)
        if algorithm is None:
            raise KeyError(fid)
        if typ not in digests:
            digests[typ] = {}
            for rel, f in contents.items():
                digests[typ].setdefault(algorithm(f), rel)
        if digest not in digests[typ]:
            raise KeyError(fid)
        return digests[typ][digest]

    found: Dict[str, str] = {}
    todo = list(formals)
    while todo:
        for fid in references(todo.pop()):
            rel = find(fid)
            if rel not in found:
                found[rel] = fid
                if not is_document(rel):
                    todo.append(contents[rel])
    return sorted(((fid, rel) for rel, fid in found.items()), key=lambda e: contents[e[1]])


def formal_value(formal: bytes, key: str) -> str:
    """The value of the line ``key=value`` of a formal of ``key=value`` lines.

    Raises DescriptorFileError if the formal has no such line or has more than one.
    """
    prefix = key.encode("utf-8") + b"="
    values = [line[len(prefix):] for line in formal.split(b"\n") if line.startswith(prefix)]
    if len(values) != 1:
        raise DescriptorFileError(f"the formal must have one line '{key}=', and it has {len(values)}")
    return values[0].decode("utf-8")


def formal_id(formal: bytes) -> str:
    """The id of a formal, ``<type>:<digest>``, with the algorithm that nodo uses."""
    return f"{hash_type()}:{hashlib.blake2b(formal, digest_size=32).hexdigest()}"


def files(root: str = ROOT) -> List[str]:
    """The paths of all the descriptor files under ``root``, relative and sorted."""
    out = []
    for folder, _, names in os.walk(root):
        for name in names:
            if name.endswith(SUFFIX):
                out.append(os.path.relpath(os.path.join(folder, name), root))
    return sorted(out)


def folders(root: str = ROOT) -> List[str]:
    """The folders under ``root`` that have their own rules file, relative and sorted."""
    out = []
    for folder, _, names in os.walk(root):
        if FOLDER_RULES in names and os.path.abspath(folder) != os.path.abspath(root):
            out.append(os.path.relpath(folder, root))
    return sorted(out)


def folder_class(folder: str, root: str = ROOT) -> Optional[str]:
    """The class that the rules file of ``folder`` gives, or None for a group folder."""
    with open(os.path.join(root, folder, FOLDER_RULES), encoding="utf-8") as f:
        m = CLASS_LINE.search(f.read())
    return m.group(1) if m else None


def index_rows(root: str = ROOT) -> List[Tuple[str, str, str]]:
    """One row for each file: the path, the tags and the id of the formal."""
    rows = []
    for rel in files(root):
        d = read(os.path.join(root, rel))
        rows.append((rel, ", ".join(d.tags), formal_id(d.formal)))
    return rows


def render_generated(root: str = ROOT) -> str:
    """The generated part of ``INDEX.md``, between its two marker lines."""
    lines = [
        BEGIN,
        "",
        "The id is `<type>:<digest>` of the formal (REASON 6.3), with blake2b-256: the",
        "algorithm that nodo uses. Another algorithm gives other ids for the same bytes.",
        "",
        "| File | Tags | Id |",
        "| --- | --- | --- |",
    ]
    for rel, tags, fid in index_rows(root):
        lines.append(f"| [`{rel}`]({rel}) | {tags} | `{fid}` |")
    lines += ["", END]
    return "\n".join(lines)


def generated_part(text: str) -> str:
    """The part of ``text`` between the two marker lines, with the markers."""
    start, end = text.find(BEGIN), text.find(END)
    if start < 0 or end < start:
        raise ValueError(f"{INDEX} has no generated part")
    return text[start:end + len(END)]


def cascade(base: str = "HEAD", root: str = ROOT) -> List[str]:
    """Replace the old id of each changed formal with its new id, in all the files.

    A formal names another by its id (REASON 3.7), so a change of one formal changes the
    id that other formals hold, and so their ids too. This compares each file with its
    version at the git revision ``base`` and repeats until nothing changes. It returns the
    files that it changed.
    """
    import subprocess

    def old_id(rel):
        path = os.path.relpath(os.path.join(root, rel), _repo_root(root))
        done = subprocess.run(["git", "show", f"{base}:{path}"], capture_output=True)
        return formal_id(parse(done.stdout).formal) if done.returncode == 0 else None

    old = {rel: old_id(rel) for rel in files(root)}
    changed: List[str] = []
    while True:
        mapping = {}
        for rel in files(root):
            new = formal_id(read(os.path.join(root, rel)).formal)
            if old.get(rel) and old[rel] != new:
                mapping[old[rel].encode()] = new.encode()
        step = False
        for rel in files(root):
            path = os.path.join(root, rel)
            with open(path, "rb") as f:
                data = f.read()
            new_data = data
            for before, after in mapping.items():
                new_data = new_data.replace(before, after)
            if new_data != data:
                with open(path, "wb") as f:
                    f.write(new_data)
                step = True
                if rel not in changed:
                    changed.append(rel)
        if not step:
            return changed


def _repo_root(path: str) -> str:
    import subprocess

    done = subprocess.run(
        ["git", "-C", path, "rev-parse", "--show-toplevel"], capture_output=True, text=True, check=True
    )
    return done.stdout.strip()


def main() -> None:
    import sys

    if "--cascade" in sys.argv:
        for rel in cascade():
            print(f"updated {rel}")
    path = os.path.join(ROOT, INDEX)
    with open(path, encoding="utf-8") as f:
        text = f.read()
    text = text.replace(generated_part(text), render_generated())
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


if __name__ == "__main__":
    main()
