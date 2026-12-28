"""The weight of the claims of synonym and of subset about descriptors (#758).

The node weighs one claim with the opinions of the kept proofs (off-chain) and with the
opinions of the ledger (on-chain). It uses the functions that weigh a peer. It has no new
formula:

* off-chain: ``offchain_credit.verdict`` gives the score of one publisher, and
  ``offchain_credit.standing`` joins the scores of many publishers. The voice of a
  publisher is the one of ``offchain_indexer.publisher_voice``;
* on-chain: ``onchain_credit.claim_weights`` sums the share, the burned ERG and the
  credibility of each proof. ``reputation_factor`` bounds the sum, as it does for a peer.

After a succession of an identity (#730), the new key replaces the old one. The off-chain
rows of a superseded key do not count: they are not moved to the new key. This is not the rule
for the peer scores (``successions.merge_rows``). The on-chain rows are of proofs, not of
identities, so a succession does not change them.

The id of a descriptor is its local hash, so the opinions of all the publishers about one
pair are added. The key of a score is one claim of the table:
``<remote id>|<local id>|<kind>``. An opinion about a pair of descriptors gives a score to each claim that it supports. A synonym
supports the three kinds. A subset supports one kind. The two weights are scores in
``(-1, 1)`` and the node adds them. It bounds the sum to ``[-1, 1]``.

:func:`apply` adds the claims that reach the score to enter, and removes the claims that
fall below the score to leave. Only the source ``opinion`` changes. A source ``operator``
(``root``) stays.

A derived claim has no opinion score. Its reputation comes from its basis, with
``reputation.DERIVED_CLAIM_WEIGHT_FACTOR`` (``descriptor_claims.score_derived``).
"""
from __future__ import annotations

from typing import Dict, Iterable, List, Mapping, Optional, Tuple

from src.utils.logger import LOGGER

Target = Tuple[str, str, str]


def targets(type_name: str, first: str, second: str, local: set) -> List[Target]:
    """The claims ``(remote_id, local_id, kind)`` that an opinion about the pair supports.

    Exactly one id of the pair is a local formal. Else the opinion is not about a remote
    descriptor and it supports nothing. A synonym supports ``equal``, ``remote_subset``
    and ``local_subset``. The first id of a subset is the subset."""
    from src.reputation_system import offchain_proof
    from src.utils import descriptor_claims as dc

    if (first in local) == (second in local):
        return []
    local_id, remote_id = (first, second) if first in local else (second, first)
    if type_name == offchain_proof.SYNONYM_TYPE:
        return [(remote_id, local_id, kind) for kind in dc.KINDS]
    if type_name == offchain_proof.SUBSET_TYPE:
        kind = dc.LOCAL_SUBSET if first == local_id else dc.REMOTE_SUBSET
        return [(remote_id, local_id, kind)]
    return []


def target_key(target: Target) -> str:
    """The key of a claim in the scores. The ids have no ``|``."""
    return "|".join(target)


def key_target(key: str) -> Target:
    remote_id, local_id, kind = key.split("|")
    return remote_id, local_id, kind


def offchain_rows(proofs: Iterable, local_scores: Mapping[str, float], half: float,
                  local: set) -> List[dict]:
    """``{subject_id, publisher, verdict, weight}`` of each claim that a kept proof
    scores. A proof has one row for each claim. Its row has the net of the signed
    amounts of all its opinions that support the claim: a synonym and a subset about one
    pair support the same claim, as in ``onchain_credit.claim_weights``."""
    from src.reputation_system import offchain_credit, offchain_indexer

    rows: List[dict] = []
    for proof in proofs:
        scored = offchain_indexer.score_proof(proof, dict(local_scores), half, claims=True)
        net: Dict[Target, int] = {}
        for claim in scored.claims:
            signed = claim.amount if claim.positive else -claim.amount
            for target in targets(claim.type_name, claim.first, claim.second, local):
                net[target] = net.get(target, 0) + signed
        for target, total in net.items():
            if not total:
                continue
            value = offchain_credit.verdict(abs(total), total > 0, half)
            rows.append({"subject_id": target_key(target), "publisher": scored.publisher,
                         "verdict": value, "weight": scored.voice})
    return rows


def onchain_rows(rows: Iterable[Mapping], local: set) -> List[dict]:
    """The stored on-chain rows of the claims, one row for each claim that the opinion
    supports. ``subject_id`` of a stored row is ``<type>|<first id>,<second id>``."""
    out: List[dict] = []
    for row in rows:
        type_name, _, pair = str(row.get("subject_id") or "").partition("|")
        first, _, second = pair.partition(",")
        for target in targets(type_name, first, second, local):
            out.append({**row, "subject_id": target_key(target)})
    return out


def scores(offchain: Iterable[Mapping], onchain: Iterable[Mapping],
           prior: float, voice_cap: float, half: float, publisher_cap: float,
           excluded_proof_ids: Iterable[str] = ()) -> Dict[str, float]:
    """The joined score of each claim, in ``[-1, 1]``. Pure.

    ``offchain`` are the rows of :func:`offchain_rows`. ``onchain`` are the rows of
    :func:`onchain_rows`. ``half`` is the half credit of the on-chain weight."""
    from src.reputation_system import offchain_credit, onchain_credit

    off = offchain_credit.standing(offchain, prior, voice_cap)
    raw = onchain_credit.claim_weights(
        onchain, excluded_proof_ids=excluded_proof_ids, cap=publisher_cap)
    on = {key: onchain_credit.reputation_factor(total, half) for key, total in raw.items()}
    return {key: max(-1.0, min(1.0, off.get(key, 0.0) + on.get(key, 0.0)))
            for key in set(off) | set(on)}


def apply(claim_scores: Mapping[str, float], enter: float, leave: float,
          sql=None) -> Dict[str, int]:
    """Change the source ``opinion`` of the claims after their scores.

    * A claim with a score of ``enter`` or more gets the source ``opinion``.
    * A claim that has the source and a score of ``leave`` or more keeps it, with the new
      score in ``reputation``. Between ``leave`` and ``enter`` nothing else changes.
    * A claim that has the source and a score below ``leave`` loses it. A claim with no
      score loses it too. Another source stays. If it was the last source, the claim
      goes, and so do the derived claims that need it (the cascade).

    Give the number of claims ``added`` and ``removed``."""
    from src.database.sql_connection import SQLConnection
    from src.utils import descriptor_claims as dc

    sql = sql or SQLConnection()
    held = {target_key((r["remote_id"], r["local_id"], r["kind"]))
            for r in sql.list_descriptor_claim_sources() if r["source"] == dc.OPINION}
    removed = added = 0
    for key in sorted(held):
        score: Optional[float] = claim_scores.get(key)
        if score is None or score < leave:
            dc.remove_source(*key_target(key), dc.OPINION, sql)
            removed += 1
    for key in sorted(claim_scores):
        score = claim_scores[key]
        if not (score >= enter or (key in held and score >= leave)):
            continue
        try:
            dc.add_claim(*key_target(key), dc.OPINION, reputation=score, sql=sql,
                         retry=False)
        except dc.ClaimRefused as e:
            LOGGER(f"[REPUTATION] the node does not take a claim: {e}")
            continue
        added += key not in held
    dc.retry_waiting(sql)
    return {"added": added, "removed": removed}


def weigh(proofs: Iterable, local_scores: Mapping[str, float], half: float,
          sql=None) -> Dict[str, int]:
    """Weigh the claims with the kept ``proofs`` and with the stored on-chain rows, and
    change the table (:func:`apply`). ``half`` is the half credit of the off-chain
    verdicts. The on-chain rows are the last ones that ``onchain_indexer`` stored, so
    an explorer that is down changes no claim. Give the result of :func:`apply`."""
    from src.database.sql_connection import SQLConnection
    from src.reputation_system import (offchain_credit, offchain_proof, onchain_credit,
                                       successions)

    sql = sql or SQLConnection()
    local = offchain_proof.local_formal_ids()
    mapping = successions.successors()
    offchain = [row for row in offchain_rows(proofs, local_scores, half, local)
                if successions.canonical(row["publisher"], mapping) == row["publisher"]]
    claim_scores = scores(
        offchain,
        onchain_rows(sql.get_onchain_claim_opinions(), local),
        prior=offchain_credit.prior(),
        voice_cap=offchain_credit.subject_voice_cap(),
        half=onchain_credit.half_credit(),
        publisher_cap=onchain_credit.publisher_cap(),
        excluded_proof_ids=onchain_credit._own_proof_ids())
    return apply(claim_scores, offchain_credit.claim_enter_score(),
                 offchain_credit.claim_leave_score(), sql)
