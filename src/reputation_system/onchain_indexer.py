"""Read what the ledgers say about each known peer into SQLite. Runs on the periodic tick.

The same three properties the donation indexer keeps, for the same reasons
(:mod:`src.payment_system.donations.indexer`):

* **Local, never announced.** Every node reads the chain itself. A standing a peer sent
  us about itself would be self-declared, and therefore forgeable.
* **Never on the routing path.** The balancer reads aggregates out of SQLite and does no
  network I/O at all (:mod:`.onchain_credit`). This is what fills those rows in. An
  explorer read inside ``estimated_cost_sorter`` would put an unreachable host in the
  middle of every launch.
* **Never raises into a caller.** An unreachable explorer is *undetermined*, not a
  verdict of "nobody vouches for this peer" -- the rows already stored stand, and the
  next refresh re-reads what this one could not.

What is stored is the chain as it stands: every proof's netted verdict on each known
peer, the sunk cost behind that proof, and how far that proof agrees with what this node
has seen for itself. **No publisher is filtered out here**, and that is the design rather
than an omission. A proof is not credible because of who owns it -- proofs and wallets
are both free to mint, so any identity test is a test an attacker passes by paying
nothing. It is credible because of *what it has said*, which is scored here, once per
tick, against this node's own opinions (:func:`onchain_credit.agreement`). A proof nobody
here has ever heard of is not excluded from the table; it simply agrees with us about
nothing, and nothing is what its burn is then worth.

The agreement score is computed **here** rather than on the routing path, which is the
tradeoff this module owns: a peer that failed us ten minutes ago drags its vouchers'
credibility down at the next tick, not at the next launch. In exchange a routing decision
reads one table and computes nothing -- no ``compute_reputation`` call per known peer, no
second pass over the opinions -- which is what a term that only ever breaks a tie should
cost.

One filter does apply: **the subject's own proofs are set aside**
(:func:`interface._own_proof_ids`, issue #351). Hygiene rather than the defence, and it
is worth being clear about which is which. The announced list is what the subject
*chose* to disclose, and minting a second proof it never mentions is free -- so this
keeps a self-vouch out of the figures a node reports about itself, and stops nothing.
What stops the self-vouch is that an undisclosed proof has no track record with us
either.

The rows are keyed by ``(ledger, subject, proof)``: the publishing proof is the unit of
voice, netted across its boxes before it gets here (``opinions.by_proof``), so a proof
that split its stake into ten boxes still speaks once.
"""
from __future__ import annotations

from time import monotonic
from typing import Dict, List, Optional, Tuple

from src.database.sql_connection import SQLConnection
from src.reputation_system.contracts.ergo import opinion_types
from src.utils.logger import LOGGER
from src.utils.short_key import short_key


def local_scores() -> Dict[str, float]:
    """This node's own bounded opinion ``r_hat`` of every peer it knows.

    Every peer, not only the ones the chain mentions: a proof is credible for agreeing
    with us about *any* peer we can check, and restricting the comparison to the subjects
    in the table would score the same proof differently depending on who else happened to
    be indexed.

    The bounded factor rather than the raw event sum, so one peer we have transacted with
    a thousand times cannot set the direction of our vector on its own.
    """
    from src.balancers.scoring import DEFAULT_REPUTATION_HALF_CREDIT, reputation_factor
    from src.reputation_system.interface import compute_reputation
    from src.utils.config import ConfigManager

    raw = ConfigManager().get(
        "balancers.REPUTATION_HALF_CREDIT", DEFAULT_REPUTATION_HALF_CREDIT
    )
    try:
        half = float(raw)
    except (TypeError, ValueError):
        half = DEFAULT_REPUTATION_HALF_CREDIT

    sql = SQLConnection()
    return {
        peer_id: reputation_factor(compute_reputation(peer_id=peer_id), half)
        for peer_id in sql.get_peers_id()
    }


def credibility_by_proof(
    rows_by_subject: Dict[str, List[Tuple[str, float, int]]],
    scores: Dict[str, float],
) -> Dict[str, float]:
    """``cred`` per publishing proof, over everything this refresh read.

    Grouped by proof, the rows are that publisher's opinion vector; scored against our
    own opinions of the same peers, the cosine is what its burn is worth to us. Computed
    across the whole scan rather than per subject, so a proof is worth the same to every
    candidate it speaks about.
    """
    from src.reputation_system.onchain_credit import agreement

    verdicts: Dict[str, Dict[str, float]] = {}
    for subject_id, rows in rows_by_subject.items():
        for proof_id, verdict, _burned in rows:
            verdicts.setdefault(proof_id, {})[subject_id] = verdict
    return {
        proof_id: agreement(vector, scores) for proof_id, vector in verdicts.items()
    }


def opinions_for(subject_id: str) -> List[Tuple[str, float, int]]:
    """``(proof id, verdict, burned nanoERG)`` for one subject. Raises on a read failure.

    The verdict is the publishing proof's netted signed share of itself staked on the
    subject (``opinions.by_proof``), in ``[-1, 1]``. The burn is a property of the proof
    rather than of a box (``opinions.burned_by_proof``), so it is the same figure on
    every row that proof produces and it is stored per row only so that the reader needs
    one table and no join.

    Raising rather than returning nothing is deliberate and matches ``opinions_about``:
    an empty list means "the ledgers hold no opinion about this peer", and a failed read
    must not be able to say that.
    """
    from src.reputation_system.interface import _own_proof_ids, _opinion_readers
    from src.reputation_system.opinions import burned_by_proof, by_proof, split_own

    collected = []
    for ledger, reader in _opinion_readers().items():
        collected.extend(reader(subject_id))

    opinions, _own = split_own(collected, _own_proof_ids(subject_id))
    burned = burned_by_proof(opinions)
    return [
        (proof_id, verdict, burned.get(proof_id, 0))
        for proof_id, verdict in by_proof(opinions).items()
    ]


def refresh() -> int:
    """Re-read every known peer's on-chain standing. Returns how many rows were written.

    One pass over the peers we know, then one scoring pass over what it read: the rows
    for one subject are the verdicts on that candidate, and the rows grouped by proof are
    each publisher's opinion vector over the peers we can check it against. The agreement
    score costs no extra request because the scan that feeds it is the scan that was
    already happening, and it is written beside the verdict so that the balancer computes
    none of it.

    A peer whose read failed is scored on the rows this refresh *did* get. That is the
    honest reading: the vector is what we could see of that proof now, and the rows we
    could not refresh keep the credibility they were last written with.

    Our own proof is read like any other. What it says about a peer is our own local
    score republished (``submit_to_ledger``), so it agrees with us by construction and
    would lend itself perfect credibility -- which is why :mod:`.onchain_credit` drops
    it when it reads: the row is still the truth about the chain, the proof id is a local
    setting, and it is the scoring, not the index, that must not count one observation
    twice.
    """
    from src.reputation_system.envs import LEDGER

    sql = SQLConnection()
    collected: Dict[str, List[Tuple[str, float, int]]] = {}
    for peer_id in sql.get_peers_id():
        try:
            collected[peer_id] = opinions_for(peer_id)
        except Exception as e:
            # Includes the explorer being unreachable. The rows already stored stand:
            # replacing them with nothing would read as "the network withdrew its
            # opinion", which is a verdict this failure cannot support.
            LOGGER(f"Could not read the on-chain reputation of peer {short_key(peer_id)}: {e}")
            continue

    if not collected:
        return 0

    try:
        credibility = credibility_by_proof(collected, local_scores())
    except Exception as e:
        # Our own event log being unreadable is not a verdict about anybody either, and
        # writing zeroes would silently blank every publisher's voice for an hour.
        LOGGER(f"Could not score the on-chain publishers; leaving the index alone: {e}")
        return 0

    written = 0
    for peer_id, rows in collected.items():
        scored = [
            (proof_id, verdict, burned, credibility.get(proof_id, 0.0))
            for proof_id, verdict, burned in rows
        ]
        if sql.replace_onchain_opinions(LEDGER, peer_id, scored):
            written += len(scored)
    return written


def claim_key(type_name: str, first: str, second: str) -> str:
    """The key of a claim in ``onchain_opinions``: ``<type>|<first id>,<second id>``. The
    order of the two descriptors of a synonym does not matter, so its ids are sorted."""
    if type_name == opinion_types.DESCRIPTOR_SYNONYM:
        first, second = sorted((first, second))
    return f"{type_name}|{first},{second}"


def refresh_claims() -> int:
    """Re-read the on-chain opinions about pairs of descriptor ids (#758). Returns how
    many rows were written.

    The rows are the same as the ones of a peer: the verdict of each proof on the claim
    (``opinions.by_proof``), the burn of the proof and its credibility. The credibility
    is read from the rows that :func:`refresh` stored for the peers. It is not computed
    again. A proof that is not there has no credibility, and its weight is zero. The
    proofs of this node are kept in the rows. :func:`onchain_credit.claim_weights` drops
    them, as :func:`onchain_credit.standing` does.

    A ledger that cannot be read leaves all the stored rows as they are. The write
    happens only when every reader answered, because it replaces all the rows.
    """
    from src.reputation_system.envs import LEDGER
    from src.reputation_system.interface import _claim_readers
    from src.reputation_system.opinions import burned_by_proof, by_proof

    sql = SQLConnection()
    grouped: Dict[str, list] = {}
    for ledger, reader in _claim_readers().items():
        try:
            found = reader()
        except Exception as e:
            LOGGER(f"Could not read the on-chain claims of {ledger}; leaving them as they are: {e}")
            return 0
        for claim in found:
            key = claim_key(claim.type_name, claim.first, claim.second)
            grouped.setdefault(key, []).append(claim.opinion)

    credibility: Dict[str, float] = {}
    for row in sql.get_onchain_opinions():
        credibility[row["proof_id"]] = max(
            credibility.get(row["proof_id"], 0.0), float(row["credibility"] or 0.0)
        )

    rows = []
    for key, opinions in grouped.items():
        burned = burned_by_proof(opinions)
        for proof_id, verdict in by_proof(opinions).items():
            rows.append((key, proof_id, verdict, burned.get(proof_id, 0),
                         credibility.get(proof_id, 0.0)))
    if not sql.replace_onchain_claim_opinions(LEDGER, rows):
        return 0
    return len(rows)


# How often the on-chain standings are re-read. A constant rather than a setting, for the
# reasons the donation index gives: opinions move on the timescale of a transaction at
# best, the term they feed only ever breaks a tie between candidates, and every extra
# knob is one an operator would have to reason about to gain nothing. An hour also keeps
# the explorer read well clear of the routing path.
REFRESH_INTERVAL_SECONDS = 3600
_last_refresh: Optional[float] = None


def tick() -> None:
    """Refresh the standings if they are due. Self-gating, and never raises.

    With no ``ledgers.ergo`` block in the configuration it reads nothing and the stored
    rows stay.

    Called from the manager's short-interval loop, the same way the donation and energy
    ticks are: that loop runs every few seconds, so the gate is here rather than in
    the caller's schedule.
    """
    global _last_refresh
    from src.payment_system.contracts.registry import is_configured
    from src.reputation_system.envs import LEDGER

    if not is_configured(LEDGER):
        return
    now = monotonic()
    if _last_refresh is not None and now - _last_refresh < REFRESH_INTERVAL_SECONDS:
        return
    _last_refresh = now
    try:
        written = refresh()
    except Exception as e:
        LOGGER(f"On-chain reputation refresh failed: {e}")
        return
    if written:
        LOGGER(f"Read {written} on-chain opinion(s).")
    try:
        claims = refresh_claims()
    except Exception as e:
        # The claims already stored stand, as the rows of the peers do.
        LOGGER(f"On-chain claim refresh failed: {e}")
        claims = 0
    if claims:
        LOGGER(f"Read {claims} on-chain claim opinion(s).")
    # Unconditionally, not only when something was written: a refresh that removed every
    # row changed the answer just as much as one that added some, and the standings are
    # cached off the routing path.
    from src.reputation_system.onchain_credit import forget_cached_standings

    forget_cached_standings()
