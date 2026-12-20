"""Claims of synonym and of subset between a remote descriptor and a local one (#758).

A claim links a remote id to the id of a local formal. Its ``kind`` tells the relation:
``equal``, ``remote_subset`` or ``local_subset``. A claim has one or more sources. The
sources are rows of ``descriptor_claim_source``. The module holds the rules. The SQL is
in ``SQLConnection``.

Rules:

* the ``trust`` of a claim is the highest grade of its sources;
* a claim with no source does not exist, so the last removal of a source removes it;
* a remote id never links two different local formals that are equal to it. That would
  make the two local formals equal. The node refuses the claim, for any source;
* a synonym with a derivation needs no trust. The verifier (``verify_derivation``) makes
  the other formal from the first one, and each pair of ids of the derivation must be a
  pair that the node accepts. A pair that the node does not accept yet makes the claim
  wait in memory. The node verifies it again after each new claim;
* the basis of a derived claim is a list of claims. If the node removes one of them, it
  removes the derived claims that need it (``cascade``). Then it verifies again the
  derivations that it built, because another claim can give the same basis.
"""
from __future__ import annotations

import re
import threading
import time
from collections import OrderedDict
from typing import Dict, List, Optional, Sequence, Tuple

from src.database.sql_connection import SQLConnection
from src.utils import descriptor_file, formal_parts

EQUAL = "equal"
REMOTE_SUBSET = "remote_subset"
LOCAL_SUBSET = "local_subset"
KINDS = (EQUAL, REMOTE_SUBSET, LOCAL_SUBSET)

OPERATOR = "operator"
OPINION = "opinion"
DERIVATION = "derivation"
SERVICE = "service"
SOURCES = (OPERATOR, OPINION, DERIVATION, SERVICE)

ROOT = "root"
REPUTATION = "reputation"
DERIVED = "derived"

# From the strongest grade to the weakest.
GRADES = (ROOT, REPUTATION, DERIVED)

# The grade that each source gives. A claim of a service is a declared claim.
GRADE_OF_SOURCE: Dict[str, str] = {
    OPERATOR: ROOT,
    OPINION: REPUTATION,
    SERVICE: REPUTATION,
    DERIVATION: DERIVED,
}

# The comparison of formals reads the table often. It reads this copy, for CACHE_SECONDS.
# Each write and each tick of the indexer clear it (``forget_cached_claims``).
CACHE_SECONDS = 60
_CACHE: Dict[str, object] = {"at": 0.0, "value": None}

# One writer at a time: the check of a merge and the write must not be split.
_LOCK = threading.RLock()


class ClaimRefused(ValueError):
    """The node does not accept the claim."""


def highest_grade(sources: List[str]) -> Optional[str]:
    """Give the highest grade of the names of sources. ``None`` if the list is empty."""
    grades = {GRADE_OF_SOURCE[name] for name in sources if name in GRADE_OF_SOURCE}
    for grade in GRADES:
        if grade in grades:
            return grade
    return None


def _check_ids(remote_id: str, local_id: str, kind: str, source: Optional[str] = None) -> None:
    if kind not in KINDS:
        raise ClaimRefused(f"unknown kind: {kind!r}")
    if source is not None and source not in SOURCES:
        raise ClaimRefused(f"unknown source: {source!r}")
    for name, value in (("remote_id", remote_id), ("local_id", local_id)):
        if not isinstance(value, str) or ":" not in value:
            raise ClaimRefused(f"{name} must be a full id <type>:<digest>")


def equal_locals(remote_id: str, extra: Optional[tuple] = None,
                 sql: Optional[SQLConnection] = None) -> set:
    """Give the local ids that the remote id makes equal to it: a claim ``equal``, or
    the two subset claims of the same local id. ``extra`` is one more claim
    ``(local_id, kind)`` that is not stored yet."""
    sql = sql or SQLConnection()
    kinds: Dict[str, set] = {}
    for row in sql.get_descriptor_claims_by_remote(remote_id):
        kinds.setdefault(row["local_id"], set()).add(row["kind"])
    if extra is not None:
        kinds.setdefault(extra[0], set()).add(extra[1])
    return {local for local, found in kinds.items()
            if EQUAL in found or {REMOTE_SUBSET, LOCAL_SUBSET} <= found}


def add_claim(remote_id: str, local_id: str, kind: str, source: str,
              note: Optional[str] = None, reputation: Optional[float] = None,
              sql: Optional[SQLConnection] = None, retry: bool = True) -> dict:
    """Add a claim with one source, or add the source to a claim that exists. Give the
    claim with its new ``trust``. Raise ``ClaimRefused`` if the claim is not valid, or
    if it would make two local formals equal. A refused claim changes nothing.
    A new claim can end the wait of a derivation, so this function calls
    ``retry_waiting`` at the end, unless ``retry`` is false."""
    _check_ids(remote_id, local_id, kind, source)
    sql = sql or SQLConnection()
    with _LOCK:
        after = equal_locals(remote_id, (local_id, kind), sql)
        others = after - {local_id}
        if local_id in after and others:
            raise ClaimRefused(
                f"{remote_id} is equal to {sorted(others)[0]}: it cannot be equal to "
                f"{local_id} too")
        grade = GRADE_OF_SOURCE[source]
        if not sql.insert_descriptor_claim(remote_id, local_id, kind, grade, reputation):
            raise ClaimRefused("the claim could not be stored")
        if not sql.put_descriptor_claim_source(remote_id, local_id, kind, source, note):
            _drop_if_empty(remote_id, local_id, kind, sql)
            raise ClaimRefused("the source could not be stored")
        claim = _refresh(remote_id, local_id, kind, reputation, sql)
        if retry:
            retry_waiting(sql)
        return claim


def cached_claims() -> Dict[str, List[dict]]:
    """``{remote_id: [claim, ...]}`` of the table, cached for ``CACHE_SECONDS``. Give an
    empty dictionary if the table cannot be read, and do not cache it."""
    with _LOCK:
        cached = _CACHE["value"]
        if cached is not None and time.monotonic() - float(_CACHE["at"]) < CACHE_SECONDS:
            return cached  # type: ignore[return-value]
    try:
        rows = SQLConnection().list_descriptor_claims()
    except Exception:
        return {}
    value: Dict[str, List[dict]] = {}
    for row in rows:
        value.setdefault(row["remote_id"], []).append(row)
    with _LOCK:
        _CACHE.update(at=time.monotonic(), value=value)
    return value


def forget_cached_claims() -> None:
    """Clear the copy of the table. The next read of ``cached_claims`` reads it again."""
    with _LOCK:
        _CACHE.update(at=0.0, value=None)


def _refresh(remote_id: str, local_id: str, kind: str, reputation: Optional[float],
             sql: SQLConnection) -> Optional[dict]:
    """Compute ``trust`` and ``updated_at`` again from the sources. Remove the claim if
    it has no source. Give the claim, or ``None`` if it is removed."""
    forget_cached_claims()
    names = [row["source"] for row in sql.get_descriptor_claim_sources(
        remote_id, local_id, kind)]
    grade = highest_grade(names)
    if grade is None:
        sql.delete_descriptor_claim(remote_id, local_id, kind)
        return None
    sql.update_descriptor_claim(remote_id, local_id, kind, grade, reputation)
    return sql.get_descriptor_claim(remote_id, local_id, kind)


def _drop_if_empty(remote_id: str, local_id: str, kind: str, sql: SQLConnection) -> None:
    if not sql.get_descriptor_claim_sources(remote_id, local_id, kind):
        sql.delete_descriptor_claim(remote_id, local_id, kind)


def remove_source(remote_id: str, local_id: str, kind: str, source: str,
                  sql: Optional[SQLConnection] = None) -> Optional[dict]:
    """Remove one source of a claim. Give the claim that stays, or ``None`` if it had no
    other source and the node removed it too, or if there was nothing to remove. If the
    node removed the claim, it removes the claims that need it too (``cascade``)."""
    sql = sql or SQLConnection()
    with _LOCK:
        removed, claim = _remove_source(remote_id, local_id, kind, source, sql)
        if removed:
            cascade([(remote_id, local_id, kind)], sql)
        return claim


def _remove_source(remote_id: str, local_id: str, kind: str, source: str,
                   sql: SQLConnection) -> Tuple[bool, Optional[dict]]:
    """Remove one source with no cascade. Give ``(claim removed, claim that stays)``."""
    _check_ids(remote_id, local_id, kind, source)
    if not sql.delete_descriptor_claim_source(remote_id, local_id, kind, source):
        return False, sql.get_descriptor_claim(remote_id, local_id, kind)
    claim = _refresh(remote_id, local_id, kind, None, sql)
    return claim is None, claim


def remove_claim(remote_id: str, local_id: str, kind: str,
                 sql: Optional[SQLConnection] = None) -> bool:
    """Remove a claim with all its sources, and the claims that need it (``cascade``).
    ``True`` if the claim existed."""
    _check_ids(remote_id, local_id, kind)
    sql = sql or SQLConnection()
    with _LOCK:
        existed = sql.get_descriptor_claim(remote_id, local_id, kind) is not None
        sql.delete_descriptor_claim(remote_id, local_id, kind)
        forget_cached_claims()
        if existed:
            cascade([(remote_id, local_id, kind)], sql)
        return existed


def cascade(removed: Sequence[Tuple[str, str, str]],
            sql: Optional[SQLConnection] = None) -> List[Tuple[str, str, str]]:
    """Remove the derived claims that need a removed claim. ``removed`` are keys
    ``(remote_id, local_id, kind)`` of claims that are not in the table any more.

    A claim that needs a removed claim loses its basis rows and its source
    ``derivation``. It stays if it has another source. Else the node removes it, and then
    the claims that need it, and so on. After that, the node verifies again the
    derivations that it built for these claims. A derivation that has another basis
    passes. The others wait. Give the keys of the claims that the cascade removed."""
    sql = sql or SQLConnection()
    gone: List[Tuple[str, str, str]] = []
    with _LOCK:
        queue = list(removed)
        touched = set()
        while queue:
            remote, local, kind = queue.pop()
            for row in sql.get_descriptor_claims_needing(remote, local, kind):
                key = (row["remote_id"], row["local_id"], row["kind"])
                touched.add((key[0], key[1]))
                sql.delete_descriptor_claim_basis(*key)
                if _remove_source(*key, DERIVATION, sql)[0]:
                    gone.append(key)
                    queue.append(key)
        for key, value in list(_BUILT.items()):
            first, second, _, _, local_ids = value
            local_id, remote_id = (first, second) if first in local_ids else (second, first)
            if (remote_id, local_id) in touched:
                _BUILT.pop(key, None)
                _WAITING[key] = value
        forget_cached_claims()
        retry_waiting(sql)
    return gone


def claims_of_remote(remote_id: str, sql: Optional[SQLConnection] = None) -> List[dict]:
    """The claims of one remote id."""
    return (sql or SQLConnection()).get_descriptor_claims_by_remote(remote_id)


def list_claims(sql: Optional[SQLConnection] = None) -> Dict[str, List[dict]]:
    """The three tables: ``claims``, ``basis`` and ``sources``."""
    sql = sql or SQLConnection()
    return {
        "claims": sql.list_descriptor_claims(),
        "basis": sql.list_descriptor_claim_basis(),
        "sources": sql.list_descriptor_claim_sources(),
    }


# --- Verifier of the derivation ---------------------------------------------------------

VERIFIED = "verified"
WAITING = "waiting"
REFUSED = "refused"
NO_DERIVATION = "no_derivation"

_ID = r"[0-9a-f]{64}:[0-9a-f]{64}"
_FROM_LINE = re.compile(rf"from=({_ID})")
_PAIR_LINE = re.compile(rf"({_ID})=({_ID})")
_ID_IN_BYTES = re.compile(rb"[0-9a-f]{64}:[0-9a-f]{64}")

# A claim that waits for a pair stays in memory. The oldest one leaves if the list is full.
MAX_WAITING = 256
_WAITING: "OrderedDict[tuple, tuple]" = OrderedDict()
# The derivations that passed stay in memory too, so that the cascade can build them
# again. They are the same tuples as the ones of ``_WAITING``.
_BUILT: "OrderedDict[tuple, tuple]" = OrderedDict()


def parse_derivation(content: bytes) -> Optional[Tuple[str, List[Tuple[str, str]]]]:
    """Read the ``content`` of a synonym: the id of ``from`` and the pairs
    ``(old id, new id)``. Give ``None`` if the content breaks the rule: other bytes, a
    first line that is not ``from=<id>``, lines that are not sorted or that repeat, or an
    id with another hash type."""
    try:
        lines = bytes(content).decode("ascii").split("\n")
    except UnicodeDecodeError:
        return None
    start = _FROM_LINE.fullmatch(lines[0])
    if start is None:
        return None
    origin = start.group(1)
    kind = origin.split(":")[0]
    rest = lines[1:]
    if rest != sorted(set(rest)):
        return None
    pairs = []
    for line in rest:
        found = _PAIR_LINE.fullmatch(line)
        if found is None:
            return None
        old, new = found.groups()
        if old.split(":")[0] != kind or new.split(":")[0] != kind:
            return None
        pairs.append((old, new))
    if len({old for old, _ in pairs}) != len(pairs):
        return None
    return origin, pairs


def formals_of(bibliography: Sequence) -> Dict[str, Tuple[bytes, object]]:
    """``{id: (formal, descriptor)}`` of the entries of a bibliography. The formal is the
    text of the entry, with each reference replaced by the id of its entry. Give an
    empty dictionary if the bibliography breaks a rule (for example a cycle)."""
    try:
        formal_parts.check_acyclic(bibliography)
        out: Dict[str, Tuple[bytes, object]] = {}
        for entry in bibliography:
            formal = formal_parts.from_parts(entry, bibliography, check=False)
            out[descriptor_file.formal_id(formal)] = (formal, entry)
        return out
    except (formal_parts.FormalPartsError, KeyError, IndexError):
        return {}


def apply_pairs(formal: bytes, pairs: List[Tuple[str, str]]) -> bytes:
    """Replace each old id of ``pairs`` by its new id in ``formal``, in all places and in
    one pass. No other byte changes. A new id is not replaced again."""
    table = {old.encode(): new.encode() for old, new in pairs}
    if not table:
        return bytes(formal)
    return _ID_IN_BYTES.sub(lambda m: table.get(m.group(0), m.group(0)), bytes(formal))


def _equal_by_structure(old: str, new: str, found: Dict[str, Tuple[bytes, object]],
                        bibliography: Sequence) -> bool:
    if old == new:
        return True
    if old not in found or new not in found:
        return False
    try:
        return descriptor_file.equal(
            found[old][1], bibliography, found[new][1], bibliography)
    except formal_parts.FormalPartsError:
        return False


def _basis_of_pair(old: str, new: str, sql: SQLConnection) -> Optional[List[tuple]]:
    """The claims of the table that accept the pair ``old = new``, as keys
    ``(remote_id, local_id, kind)``. ``None`` if the table does not accept it."""
    for remote, local in ((old, new), (new, old)):
        if local not in equal_locals(remote, sql=sql):
            continue
        kinds = {row["kind"] for row in sql.get_descriptor_claims_by_remote(remote)
                 if row["local_id"] == local}
        wanted = [EQUAL] if EQUAL in kinds else [REMOTE_SUBSET, LOCAL_SUBSET]
        return [(remote, local, kind) for kind in wanted]
    return None


def verify_derivation(first: str, second: str, content: bytes, bibliography: Sequence,
                      local: set, sql: Optional[SQLConnection] = None,
                      retry: bool = True) -> str:
    """Check the derivation of a positive synonym claim of ``first`` and ``second``.

    ``bibliography`` is the one of the ``Signed`` that holds the proof. ``local`` is the
    set of the ids of the local formals. Give:

    * ``VERIFIED``: the node wrote the claims ``equal``, ``remote_subset`` and
      ``local_subset``, each with the source ``derivation`` and with its basis rows;
    * ``WAITING``: the formals are right, but a pair is not accepted yet. The claim stays
      in memory. The node verifies it again after each new claim;
    * ``REFUSED``: the claim breaks a rule. The node does not keep it;
    * ``NO_DERIVATION``: the content is empty. The claim needs trust.
    """
    if not content:
        return NO_DERIVATION
    sql = sql or SQLConnection()
    key = (first, second, bytes(content))
    status = _verify(first, second, bytes(content), bibliography, local, sql)
    with _LOCK:
        if status == VERIFIED:
            _keep_built(key, (first, second, bytes(content), bibliography, set(local)))
        if status == WAITING:
            _WAITING[key] = (first, second, bytes(content), bibliography, set(local))
            _WAITING.move_to_end(key)
            while len(_WAITING) > MAX_WAITING:
                _WAITING.popitem(last=False)
        else:
            _WAITING.pop(key, None)
        if status == VERIFIED and retry:
            retry_waiting(sql)
    return status


def _keep_built(key: tuple, value: tuple) -> None:
    _BUILT[key] = value
    _BUILT.move_to_end(key)
    while len(_BUILT) > MAX_WAITING:
        _BUILT.popitem(last=False)


def _verify(first: str, second: str, content: bytes, bibliography: Sequence,
            local: set, sql: SQLConnection) -> str:
    parsed = parse_derivation(content)
    if parsed is None or first == second:
        return REFUSED
    origin, pairs = parsed
    if origin not in (first, second) or first.split(":")[0] != origin.split(":")[0]:
        return REFUSED
    target_id = second if origin == first else first
    # Only one id is a local formal: the other one is the remote id.
    if (first in local) == (second in local):
        return REFUSED
    local_id, remote_id = (first, second) if first in local else (second, first)
    found = formals_of(bibliography)
    if origin not in found or target_id not in found:
        return REFUSED
    if apply_pairs(found[origin][0], pairs) != found[target_id][0]:
        return REFUSED
    basis: List[tuple] = []
    waits = False
    for old, new in pairs:
        if _equal_by_structure(old, new, found, bibliography):
            continue
        keys = _basis_of_pair(old, new, sql)
        if keys is None:
            waits = True
        else:
            basis.append((old, new, keys))
    if waits:
        return WAITING
    with _LOCK:
        try:
            for kind in (EQUAL, REMOTE_SUBSET, LOCAL_SUBSET):
                add_claim(remote_id, local_id, kind, DERIVATION, sql=sql, retry=False)
                for _, _, keys in basis:
                    for pair in keys:
                        if not sql.put_descriptor_claim_basis(
                                (remote_id, local_id, kind), pair):
                            raise ClaimRefused("the node could not store a basis row")
        except ClaimRefused:
            # Do not keep a derived claim without its full basis.
            for kind in (EQUAL, REMOTE_SUBSET, LOCAL_SUBSET):
                _remove_source(remote_id, local_id, kind, DERIVATION, sql)
            return REFUSED
    return VERIFIED


def retry_waiting(sql: Optional[SQLConnection] = None) -> int:
    """Verify again the claims that wait. Repeat while one of them passes, because a new
    claim can end the wait of another. Give the number of claims that passed."""
    sql = sql or SQLConnection()
    passed = 0
    with _LOCK:
        progress = True
        while progress and _WAITING:
            progress = False
            for key, (first, second, content, bibliography, local) in list(_WAITING.items()):
                status = _verify(first, second, content, bibliography, local, sql)
                if status == WAITING:
                    continue
                value = _WAITING.pop(key, None)
                if status == VERIFIED:
                    _keep_built(key, value)
                    passed += 1
                    progress = True
    return passed


def waiting_claims() -> List[Tuple[str, str]]:
    """The pairs of ids of the claims that wait for a pair."""
    with _LOCK:
        return [(first, second) for first, second, *_ in _WAITING.values()]
