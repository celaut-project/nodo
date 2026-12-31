"""Claims of synonym and of subset between a remote descriptor and a local one (#758).

A claim links a remote descriptor to a local one. The id of each side is its local hash
(``formal_parts.local_hash``): it is the same for a descriptor in catalog form and for the
same descriptor in an artifact. The ``kind`` of a claim tells the relation:
``equal``, ``remote_subset`` or ``local_subset``. A claim has one or more sources. The
sources are rows of ``descriptor_claim_source``. The module holds the rules. The SQL is
in ``SQLConnection``.

Rules:

* the ``trust`` of a claim is the highest grade of its sources;
* a claim with no source does not exist, so the last removal of a source removes it;
* a remote id never links two different local formals that are equal to it. That would
  make the two local formals equal. The node refuses the claim, for any source. The
  operator wins over reputation: if the new source is ``operator``, a claim in conflict
  that has only the sources ``opinion`` and ``service`` loses them. A claim in conflict
  with another source stays, and the node refuses the new claim;
* a synonym with a derivation needs no trust. The verifier (``verify_derivation``) makes
  the second descriptor from the first one, and each pair of the derivation must be a
  pair that the node accepts. A pair that the node does not accept yet makes the claim
  wait in memory. The node verifies it again after each new claim;
* the basis of a derived claim is a list of claims. If the node removes one of them, it
  removes the derived claims that need it (``cascade``). Then it verifies again the
  derivations that it built, because another claim can give the same basis;
* the ``reputation`` of a claim whose ``trust`` is ``derived`` is the one of the weakest
  claim of its basis (``score_derived``). A ``root`` claim of a basis counts 1. So a
  derived claim never counts more than a claim that it needs.
"""
from __future__ import annotations

import re
import threading
import time
from collections import OrderedDict
from typing import Dict, List, Optional, Sequence, Tuple

from google.protobuf.message import DecodeError

from protos import celaut_pb2
from src.database.sql_connection import SQLConnection
from src.utils import formal_parts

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

_HASH = re.compile(r"[0-9a-f]{64}")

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
        if not isinstance(value, str) or not _HASH.fullmatch(value):
            raise ClaimRefused(f"{name} must be a local hash: 64 characters of base 16")


def require_local_side(remote_id: str, local_id: str) -> None:
    """Raise ``ClaimRefused`` unless ``local_id`` is a descriptor of the local catalogue and
    ``remote_id`` is not. For a claim that a person writes: an opinion and a derivation
    have this check in their own path."""
    from src.reputation_system.offchain_proof import local_formal_ids

    local = local_formal_ids()
    if local_id not in local:
        raise ClaimRefused(f"{local_id} is not a local descriptor: it cannot be the local_id")
    if remote_id in local:
        raise ClaimRefused(f"{remote_id} is a local descriptor: it cannot be the remote_id")


def equal_locals(remote_id: str, extra: Optional[tuple] = None,
                 sql: Optional[SQLConnection] = None,
                 rows: Optional[Sequence[dict]] = None) -> set:
    """Give the local ids that the remote id makes equal to it: a claim ``equal``, or
    the two subset claims of the same local id. ``extra`` is one more claim
    ``(local_id, kind)`` that is not stored yet. ``rows`` are the claims of the remote id,
    for a caller that already has them; ``None`` reads the table."""
    if rows is None:
        rows = (sql or SQLConnection()).get_descriptor_claims_by_remote(remote_id)
    kinds: Dict[str, set] = {}
    for row in rows:
        kinds.setdefault(row["local_id"], set()).add(row["kind"])
    if extra is not None:
        kinds.setdefault(extra[0], set()).add(extra[1])
    return {local for local, found in kinds.items()
            if EQUAL in found or {REMOTE_SUBSET, LOCAL_SUBSET} <= found}


def _claims_the_operator_replaces(remote_id: str, local_id: str, kind: str,
                                  sql: SQLConnection) -> List[Tuple[str, str, List[str]]]:
    """Give ``(local_id, kind, sources)`` of each claim that must go before the operator can
    add this one. Empty if they are not sufficient: another claim in conflict stays."""
    rows = sql.get_descriptor_claims_by_remote(remote_id)
    kinds: Dict[str, set] = {}
    for row in rows:
        kinds.setdefault(row["local_id"], set()).add(row["kind"])
    replaced = []
    for other in equal_locals(remote_id, rows=rows) - {local_id}:
        in_conflict = kinds[other] & {EQUAL}
        if {REMOTE_SUBSET, LOCAL_SUBSET} <= kinds[other]:
            in_conflict |= {REMOTE_SUBSET, LOCAL_SUBSET}
        for other_kind in sorted(in_conflict):
            names = [row["source"] for row in sql.get_descriptor_claim_sources(
                remote_id, other, other_kind)]
            if set(names) <= {OPINION, SERVICE}:
                replaced.append((other, other_kind, names))
    gone = {(other, other_kind) for other, other_kind, _ in replaced}
    stay = [row for row in rows if (row["local_id"], row["kind"]) not in gone]
    if equal_locals(remote_id, (local_id, kind), rows=stay) - {local_id}:
        return []
    return replaced


def add_claim(remote_id: str, local_id: str, kind: str, source: str,
              note: Optional[str] = None, reputation: Optional[float] = None,
              sql: Optional[SQLConnection] = None, retry: bool = True) -> dict:
    """Add a claim with one source, or add the source to a claim that exists. Give the
    claim with its new ``trust``. Raise ``ClaimRefused`` if the claim is not valid, or
    if it would make two local formals equal. A refused claim changes nothing. A claim of
    the operator first removes the claims in conflict that have only the sources
    ``opinion`` and ``service``, with the cascade.
    A new claim can end the wait of a derivation, so this function calls
    ``retry_waiting`` at the end, unless ``retry`` is false."""
    _check_ids(remote_id, local_id, kind, source)
    sql = sql or SQLConnection()
    with _LOCK:
        after = equal_locals(remote_id, (local_id, kind), sql)
        others = after - {local_id}
        replaced = []
        if local_id in after and others and source == OPERATOR:
            replaced = _claims_the_operator_replaces(remote_id, local_id, kind, sql)
        if local_id in after and others and not replaced:
            raise ClaimRefused(
                f"{remote_id} is equal to {sorted(others)[0]}: it cannot be equal to "
                f"{local_id} too")
        for other, other_kind, names in replaced:
            for name in names:
                _remove_source(remote_id, other, other_kind, name, sql)
        grade = GRADE_OF_SOURCE[source]
        if not sql.insert_descriptor_claim(remote_id, local_id, kind, grade, reputation):
            raise ClaimRefused("the claim could not be stored")
        if not sql.put_descriptor_claim_source(remote_id, local_id, kind, source, note):
            _drop_if_empty(remote_id, local_id, kind, sql)
            raise ClaimRefused("the source could not be stored")
        claim = _refresh(remote_id, local_id, kind, reputation, sql)
        if replaced:
            # After the new claim is stored: the cascade verifies derivations again.
            cascade([(remote_id, other, other_kind) for other, other_kind, _ in replaced], sql)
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
        elif claim is not None:
            # A claim that stays can count less now, and so can the claims that need it.
            score_derived(sql)
            claim = sql.get_descriptor_claim(remote_id, local_id, kind)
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
    passes. The others wait, within the limits of the list (``_trim``). Give the keys of the
    claims that the cascade removed."""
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
            first, second, _, local_ids = value
            local_id, remote_id = (first, second) if first in local_ids else (second, first)
            if (remote_id, local_id) in touched:
                _BUILT.pop(key, None)
                _WAITING[key] = value
        forget_cached_claims()
        retry_waiting(sql)
        # After the retry: an entry with another basis is not lost to the limits.
        _trim(_WAITING)
    return gone


def score_derived(sql: Optional[SQLConnection] = None) -> None:
    """Write the ``reputation`` of each claim whose ``trust`` is ``derived``: the lowest
    one of the claims of its basis. A ``root`` claim of a basis counts 1, and a claim with
    no reputation counts 0. A derived claim of a basis counts with its own result. Claims
    that have only each other as a basis (a cycle) get 0."""
    sql = sql or SQLConnection()
    with _LOCK:
        values: Dict[tuple, float] = {}
        derived: Dict[tuple, dict] = {}
        for row in sql.list_descriptor_claims():
            key = (row["remote_id"], row["local_id"], row["kind"])
            if row["trust"] == DERIVED:
                derived[key] = row
            else:
                values[key] = 1.0 if row["trust"] == ROOT else float(row["reputation"] or 0.0)
        if not derived:
            return
        basis: Dict[tuple, set] = {}
        for row in sql.list_descriptor_claim_basis():
            claim = (row["claim_remote_id"], row["claim_local_id"], row["claim_kind"])
            if claim in derived:
                basis.setdefault(claim, set()).add(
                    (row["pair_remote_id"], row["pair_local_id"], row["pair_kind"]))
        # A claim is ready when each derived claim of its basis has its result.
        missing = {key: sum(pair in derived for pair in basis.get(key, ())) for key in derived}
        needed_by: Dict[tuple, list] = {}
        for key in derived:
            for pair in basis.get(key, ()):
                needed_by.setdefault(pair, []).append(key)
        ready = [key for key, count in missing.items() if not count]
        while ready:
            key = ready.pop()
            values[key] = min(
                (values.get(pair, 0.0) for pair in basis.get(key, ())), default=0.0)
            for claim in needed_by.get(key, ()):
                missing[claim] -= 1
                if not missing[claim]:
                    ready.append(claim)
        changed = False
        for key, row in derived.items():
            value = values.get(key, 0.0)
            if row["reputation"] != value:
                sql.update_descriptor_claim(*key, DERIVED, value)
                changed = True
        if changed:
            forget_cached_claims()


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

# A claim that waits for a pair stays in memory. The oldest ones leave if the list is over
# a limit (``_trim``).
# An entry is ``(first, second, pairs, local)``: local hashes only.
MAX_WAITING = 256
# The pairs that each of the two lists below can hold. The author of a derivation chooses the
# number of its pairs. An entry with more pairs than this does not count for the sum, and a
# list keeps one such entry at most. The newest entry always stays.
MAX_KEPT_PAIRS = 65536
_WAITING: "OrderedDict[tuple, tuple]" = OrderedDict()
# The derivations that passed stay in memory too, so that the cascade can build them
# again. They are the same tuples as the ones of ``_WAITING``.
_BUILT: "OrderedDict[tuple, tuple]" = OrderedDict()


class CheckedBibliography:
    """The bibliography of one proof, checked one time (``formal_parts.validate``, which
    raises ``FormalPartsError``), with the local hashes of the entries that the node
    calculated. A check and a hash read the entries: a proof with many derivations
    uses one of these for all of them."""

    def __init__(self, bibliography: Sequence) -> None:
        formal_parts.validate([], bibliography)
        self.entries = bibliography
        self.memo: Dict[int, bytes] = {}  # of ``formal_parts.local_hash``
        self.keys: Dict[int, str] = {}  # index to local hash

    def key(self, descriptor) -> str:
        return formal_parts.local_hash(descriptor, self.entries, memo=self.memo, check=False)

    def entry_key(self, index: int) -> str:
        if index not in self.keys:
            self.keys[index] = self.key(self.entries[index])
        return self.keys[index]


def read_derivation(pair: celaut_pb2.DescriptorPair, content: bytes, bibliography: Sequence
                    ) -> Optional[Tuple[str, str, tuple]]:
    """Check the parts of a derivation. ``pair`` is the object of a synonym, ``content`` is
    a serialized ``DescriptorDerivation``, and ``bibliography`` is the one of the ``Signed``
    that holds the two, or a :class:`CheckedBibliography` of it.

    Give ``(first, second, pairs)``: the local hashes of the two descriptors of the object,
    and the pairs ``(old, new)`` of the derivation as local hashes. Give ``None`` if a part
    breaks a rule, if two pairs have equal old descriptors, if a pair replaces no direct
    reference of the first descriptor, or if the first descriptor with each old reference
    replaced by the new one is not equal to the second by structure.

    Because each pair replaces one reference or more, its two descriptors are parts of the
    two descriptors of the object. So the bases of derived claims cannot make a cycle.
    """
    try:
        derivation = celaut_pb2.DescriptorDerivation.FromString(bytes(content))
        checked = bibliography if isinstance(bibliography, CheckedBibliography) \
            else CheckedBibliography(bibliography)
        bibliography, key = checked.entries, checked.key
        size = len(bibliography)
        for descriptor in [pair.first, pair.second] + [
                d for p in derivation.pairs for d in (p.first, p.second)]:
            formal_parts.check_descriptor(descriptor, size)
        pairs = [(key(p.first), key(p.second)) for p in derivation.pairs]
        replaced = {old: size + i for i, (old, _) in enumerate(pairs)}
        if len(replaced) != len(pairs):
            return None
        # The new descriptors are more entries at the end. Only the parts of the first
        # descriptor change, so a new descriptor is not replaced again.
        entries = list(bibliography) + [p.second for p in derivation.pairs]
        made = celaut_pb2.Descriptor()
        made.CopyFrom(pair.first)
        # Hash each entry once: a descriptor can name one large entry many times.
        used = set()
        for part in formal_parts.parts_of(made):
            if part.WhichOneof("part") == "ref":
                old = checked.entry_key(part.ref)
                if old in replaced:
                    used.add(old)
                    part.ref = replaced[old]
        if len(used) != len(replaced) or not formal_parts.equal(
                made, entries, pair.second, entries):
            return None
        return key(pair.first), key(pair.second), tuple(sorted(pairs))
    except (DecodeError, formal_parts.FormalPartsError):
        return None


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


def verify_derivation(pair: celaut_pb2.DescriptorPair, content: bytes, bibliography: Sequence,
                      local: set, sql: Optional[SQLConnection] = None,
                      retry: bool = True) -> str:
    """Check the derivation of a positive synonym claim of the two descriptors of ``pair``.

    ``content`` is the derivation and ``bibliography`` is the one of the ``Signed`` that
    holds the proof (see :func:`read_derivation`). ``local`` is the set of the local hashes
    of the local descriptors. Give:

    * ``VERIFIED``: the node wrote the claims ``equal``, ``remote_subset`` and
      ``local_subset``, each with the source ``derivation`` and with its basis rows;
    * ``WAITING``: the derivation is right, but a pair is not accepted yet. The claim stays
      in memory. The node verifies it again after each new claim;
    * ``REFUSED``: the claim breaks a rule. The node does not keep it;
    * ``NO_DERIVATION``: the content is empty. The claim needs trust.
    """
    if not content:
        return NO_DERIVATION
    read = read_derivation(pair, content, bibliography)
    if read is None:
        return REFUSED
    sql = sql or SQLConnection()
    value = (*read, frozenset(local))
    status = _verify(*value, sql)
    with _LOCK:
        if status == VERIFIED:
            _keep_built(read, value)
        if status == WAITING:
            _WAITING[read] = value
            _WAITING.move_to_end(read)
            _trim(_WAITING)
        else:
            _WAITING.pop(read, None)
        if status == VERIFIED and retry:
            retry_waiting(sql)
    return status


def _keep_built(key: tuple, value: tuple) -> None:
    _BUILT[key] = value
    _BUILT.move_to_end(key)
    _trim(_BUILT)


def _trim(kept: "OrderedDict[tuple, tuple]") -> None:
    """Remove entries of ``kept``, the oldest first, until it is in its two limits. An entry
    with more than ``MAX_KEPT_PAIRS`` pairs is not in the sum of pairs, so it does not make
    the other entries leave; only the newest of these stays."""
    while len(kept) > MAX_WAITING:
        kept.popitem(last=False)
    large = [key for key, value in kept.items() if len(value[2]) > MAX_KEPT_PAIRS]
    for key in large[:-1]:
        del kept[key]
    pairs = sum(len(value[2]) for value in kept.values() if len(value[2]) <= MAX_KEPT_PAIRS)
    for key in list(kept)[:-1]:
        if pairs <= MAX_KEPT_PAIRS:
            return
        size = len(kept[key][2])
        if size <= MAX_KEPT_PAIRS:
            del kept[key]
            pairs -= size


def _verify(first: str, second: str, pairs: tuple, local: frozenset,
            sql: SQLConnection) -> str:
    """Check the pairs of a derivation that :func:`read_derivation` read."""
    # Only one of the two is a local formal: the other one is the remote one.
    if first == second or (first in local) == (second in local):
        return REFUSED
    local_id, remote_id = (first, second) if first in local else (second, first)
    basis: List[tuple] = []
    waits = False
    for old, new in pairs:
        if old == new:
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
            for key, waiting in list(_WAITING.items()):
                status = _verify(*waiting, sql)
                if status == WAITING:
                    continue
                value = _WAITING.pop(key, None)
                if status == VERIFIED:
                    _keep_built(key, value)
                    passed += 1
                    progress = True
        # Each write of a claim ends here, so the derived claims follow their basis.
        score_derived(sql)
    return passed


def waiting_claims() -> List[Tuple[str, str]]:
    """The pairs of ids of the claims that wait for a pair."""
    with _LOCK:
        return [(first, second) for first, second, *_ in _WAITING.values()]
