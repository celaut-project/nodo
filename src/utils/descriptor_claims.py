"""Claims of synonym and of subset between a remote descriptor and a local one (#758).

A claim links a remote id to the id of a local formal. Its ``kind`` tells the relation:
``equal``, ``remote_subset`` or ``local_subset``. A claim has one or more sources. The
sources are rows of ``descriptor_claim_source``. The module holds the rules. The SQL is
in ``SQLConnection``.

Rules:

* the ``trust`` of a claim is the highest grade of its sources;
* a claim with no source does not exist, so the last removal of a source removes it;
* a remote id never links two different local formals that are equal to it. That would
  make the two local formals equal. The node refuses the claim, for any source.
"""
from __future__ import annotations

import threading
from typing import Dict, List, Optional

from src.database.sql_connection import SQLConnection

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
              sql: Optional[SQLConnection] = None) -> dict:
    """Add a claim with one source, or add the source to a claim that exists. Give the
    claim with its new ``trust``. Raise ``ClaimRefused`` if the claim is not valid, or
    if it would make two local formals equal. A refused claim changes nothing."""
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
        return _refresh(remote_id, local_id, kind, reputation, sql)


def _refresh(remote_id: str, local_id: str, kind: str, reputation: Optional[float],
             sql: SQLConnection) -> Optional[dict]:
    """Compute ``trust`` and ``updated_at`` again from the sources. Remove the claim if
    it has no source. Give the claim, or ``None`` if it is removed."""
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
    other source and the node removed it too, or if there was nothing to remove. This
    does not remove the claims that need this one (a later step does)."""
    _check_ids(remote_id, local_id, kind, source)
    sql = sql or SQLConnection()
    with _LOCK:
        if not sql.delete_descriptor_claim_source(remote_id, local_id, kind, source):
            return sql.get_descriptor_claim(remote_id, local_id, kind)
        return _refresh(remote_id, local_id, kind, None, sql)


def remove_claim(remote_id: str, local_id: str, kind: str,
                 sql: Optional[SQLConnection] = None) -> bool:
    """Remove a claim with all its sources. ``True`` if the claim existed."""
    _check_ids(remote_id, local_id, kind)
    sql = sql or SQLConnection()
    with _LOCK:
        existed = sql.get_descriptor_claim(remote_id, local_id, kind) is not None
        sql.delete_descriptor_claim(remote_id, local_id, kind)
        return existed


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
