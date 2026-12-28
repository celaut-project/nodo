"""The periodic tick of off-chain reputation (#652). Never raises.

* Pull: every ``reputation.OFFCHAIN_PULL_INTERVAL_SECONDS``, ask one random peer for the
  proofs that it holds (``GetReputationProofs``), and take each one
  (``offchain_proof.receive``): its evidence is checked, and the proof is kept when its
  publisher is a peer of this node.
* Push: when the fault reports of this node changed, give the proof of this node to a few
  random peers (``PushReputationProof``), so a fault that this node proved reaches them
  before their next pull. It is bounded by ``reputation.PUSH_OFFCHAIN_FANOUT`` and
  ``reputation.PUSH_OFFCHAIN_MIN_INTERVAL_SECONDS``, and each receiver limits it too
  (``offchain_limits``).
* Score: work out the voice of each kept publisher and its scores, and store them for the
  balancer (``offchain_opinions``, read by ``offchain_credit``).
* Retention: delete the proofs of publishers that are not peers any more, and the
  evidence older than ``reputation.FAULT_EVIDENCE_RETENTION_DAYS``, and the tombstones of
  faults older than ``reputation.FAULT_TOMBSTONE_RETENTION_DAYS``.
"""
import math
import random
import time
from itertools import islice
from typing import Dict, Iterable, List, NamedTuple, Optional, Tuple

from protos import celaut_pb2
from src.utils.descriptor_store import DescriptorStoreFull
from src.utils.config import ConfigManager
from src.utils.logger import LOGGER
from src.utils.short_key import short_key

DEFAULT_INTERVAL_SECONDS = 300
DEFAULT_EVIDENCE_RETENTION_DAYS = 90
# The key of a scored fault (``fault_tombstones``) stays longer than its evidence.
DEFAULT_TOMBSTONE_RETENTION_DAYS = 365
RPC_TIMEOUT_SECONDS = 10

DEFAULT_PUSH_FANOUT = 3
DEFAULT_PUSH_MIN_INTERVAL_SECONDS = 300

_last_pull = None
_last_refresh = None
_last_push = None
_pushed_faults = None


def _interval(config) -> float:
    try:
        value = float(config.get("reputation.OFFCHAIN_PULL_INTERVAL_SECONDS",
                                 DEFAULT_INTERVAL_SECONDS))
    except (TypeError, ValueError, OverflowError):
        return DEFAULT_INTERVAL_SECONDS
    return value if math.isfinite(value) and value > 0 else DEFAULT_INTERVAL_SECONDS


def pull_once(source: str) -> Tuple[int, int]:
    """Ask ``source`` for its proofs. Returns ``(received, refused)``."""
    from src.identity.grpc_transport import peer_channel
    from src.manager.manager import get_client_id_on_other_peer
    from src.database.sql_connection import SQLConnection
    from src.reputation_system import offchain_proof
    from src.utils.bee_client import BeeClient

    client_id = get_client_id_on_other_peer(peer_id=source)
    if not client_id:
        return 0, 0
    known = set(SQLConnection().get_peers_id())
    received = refused = 0
    channel = peer_channel(peer_id=source)
    try:
        replies = BeeClient.get_reputation_proofs(
            channel, client_id=client_id, timeout=RPC_TIMEOUT_SECONDS)
        try:
            # Every message counts against the limit, a refused one too: a hostile peer
            # does not get an unlimited stream by sending proofs that do not verify.
            for proof in islice(replies, offchain_proof.max_proofs()):
                try:
                    why = offchain_proof.receive(proof.SerializeToString(), known=known)
                except DescriptorStoreFull as e:
                    why = str(e)
                if why is None:
                    received += 1
                else:
                    refused += 1
                    from src.utils.peer_gossip import signer_of
                    LOGGER(f"[REPUTATION] refused a proof of {short_key(signer_of(proof))} "
                           f"from {source[:12]}: {why}")
        finally:
            close = getattr(replies, "close", None)
            if close:
                close()
    finally:
        channel.close()
    return received, refused


def pull_tick() -> bool:
    """One pull when it is due. True if a pull was done."""
    global _last_pull
    try:
        config = ConfigManager()
        if not config.get("reputation.PULL_OFFCHAIN_PROOFS", True):
            return False
        if _last_pull is not None and time.monotonic() - _last_pull < _interval(config):
            return False
        _last_pull = time.monotonic()
        from src.database.sql_connection import SQLConnection
        ids = SQLConnection().get_peers_id()
        if not ids:
            return False
        source = random.choice(ids)
        received, refused = pull_once(source)
        LOGGER(f"[REPUTATION] pulled {received} proofs from {source[:12]} "
               f"({refused} refused)")
        return True
    except Exception as e:
        # Includes peers from before #652, which answer UNIMPLEMENTED.
        LOGGER(f"[REPUTATION] pull of off-chain proofs failed: {e}")
        return True


def _fault_key(proof) -> str:
    """A digest of the fault reports in ``proof``: it changes when a fault is added."""
    import hashlib
    from src.reputation_system import offchain_proof

    digest = hashlib.blake2b(digest_size=16)
    # A ``Kept`` knows the bibliography of its ``Signed``. A bare proof is in catalog form.
    type_name = getattr(proof, "type_name", None) or (
        lambda opinion: offchain_proof.type_name_of(opinion.type))
    for opinion in proof.opinions:
        if type_name(opinion) == offchain_proof.FAULT_TYPE:
            digest.update(bytes(opinion.object) + bytes(opinion.content))
    return digest.hexdigest()


def push_once(target: str, proof) -> bool:
    """Give ``proof`` (an ``offchain_proof.Kept`` or a ``Signed``) to ``target``. True if it
    took it. The node sends the Signed as it is."""
    proof = getattr(proof, "signed", proof)
    from src.identity.grpc_transport import peer_channel
    from src.manager.manager import get_client_id_on_other_peer
    from src.utils.bee_client import BeeClient

    client_id = get_client_id_on_other_peer(peer_id=target)
    if not client_id:
        return False
    channel = peer_channel(peer_id=target)
    try:
        ack = BeeClient.push_reputation_proof(
            channel, proof, client_id=client_id, timeout=RPC_TIMEOUT_SECONDS)
    finally:
        channel.close()
    if ack is not None and not ack.accepted:
        LOGGER(f"[REPUTATION] {target[:12]} did not take the pushed proof: {ack.reason}")
    return bool(ack is not None and ack.accepted)


def push_tick() -> int:
    """Push the proof of this node to a few peers when its fault reports changed since the
    last push, and at most once each interval. Returns how many peers took it."""
    global _last_push, _pushed_faults
    try:
        config = ConfigManager()
        if not config.get("reputation.PUSH_OFFCHAIN_PROOFS", True):
            return 0
        try:
            gap = float(config.get("reputation.PUSH_OFFCHAIN_MIN_INTERVAL_SECONDS",
                                   DEFAULT_PUSH_MIN_INTERVAL_SECONDS))
            fanout = int(config.get("reputation.PUSH_OFFCHAIN_FANOUT", DEFAULT_PUSH_FANOUT))
        except (TypeError, ValueError, OverflowError):
            gap, fanout = DEFAULT_PUSH_MIN_INTERVAL_SECONDS, DEFAULT_PUSH_FANOUT
        if fanout <= 0 or not math.isfinite(gap):
            return 0
        if _last_push is not None and time.monotonic() - _last_push < max(0.0, gap):
            return 0
        from src.database.sql_connection import SQLConnection
        from src.reputation_system import offchain_proof

        proof = offchain_proof.own_proof()
        if proof is None:
            return 0
        if offchain_proof.pow_bits(proof) < offchain_proof.own_pow_bits():
            # The nonce is still being looked for (#677): a peer would refuse this proof.
            # The faults are not marked as pushed, so the next tick tries again.
            return 0
        key = _fault_key(proof)
        if key == _pushed_faults:
            return 0
        _last_push = time.monotonic()
        ids = SQLConnection().get_peers_id()
        taken = 0
        for target in random.sample(ids, min(fanout, len(ids))):
            try:
                taken += 1 if push_once(target, proof) else 0
            except Exception as e:
                LOGGER(f"[REPUTATION] push of the proof to {target[:12]} failed: {e}")
        _pushed_faults = key
        LOGGER(f"[REPUTATION] pushed the proof to {taken} of {min(fanout, len(ids))} peers")
        return taken
    except Exception as e:
        LOGGER(f"[REPUTATION] push of off-chain proofs failed: {e}")
        return 0


def peer_verdicts(proof, half: float) -> Dict[str, float]:
    """The verdict of a proof on each peer that it scores (``offchain_proof.scores``)."""
    from src.reputation_system import offchain_credit, offchain_proof

    return {
        subject: offchain_credit.verdict(amount, positive, half)
        for subject, (amount, positive) in offchain_proof.scores(proof).items()
    }


def publisher_voice(proof, verdicts: Dict[str, float], local: Dict[str, float]) -> float:
    """The voice of the publisher of ``proof``: ``cred * max(0, local[publisher])`` and the
    factor of its work (#677). ``verdicts`` are its verdicts on peers (``peer_verdicts``).
    Its credibility is how far they agree with ``local``. Linear in the work, so splitting
    the work between identities gives no more voice."""
    from src.reputation_system import offchain_proof
    from src.reputation_system.onchain_credit import agreement

    credibility = agreement(verdicts, local)
    return (credibility * max(0.0, float(local.get(proof.publisher, 0.0)))
            * offchain_proof.pow_factor(offchain_proof.pow_bits(proof)))


class Scored(NamedTuple):
    """What the scores need of one kept proof. It holds no bytes of the proof."""
    publisher: str
    verdicts: Dict[str, float]
    voice: float
    claims: tuple  # ``offchain_proof.ClaimOpinion``s, with no ``content``.


def score_proof(proof, local: Dict[str, float], half: float,
                claims: bool = False) -> Scored:
    """``proof`` (a ``Kept``) as a :class:`Scored`, or ``proof`` itself when it is one. With
    no ``claims``, the opinions about descriptors are not read."""
    from src.reputation_system import offchain_proof

    if isinstance(proof, Scored):
        return proof
    verdicts = peer_verdicts(proof, half)
    found = tuple(c._replace(content=b"") for c in offchain_proof.claim_opinions(proof)) \
        if claims else ()
    voice = publisher_voice(proof, verdicts, local) if verdicts or found else 0.0
    return Scored(proof.publisher, verdicts, voice, found)


def opinion_rows(proofs: Iterable, local: Dict[str, float],
                 half: float) -> List[Tuple[str, str, float, float]]:
    """``(subject, publisher, verdict, weight)`` of each score in ``proofs``.

    ``local`` is our own bounded score of each peer (``onchain_indexer.local_scores``).
    The weight of a publisher is ``cred * max(0, local[publisher])``."""
    rows = []
    for proof in proofs:
        scored = score_proof(proof, local, half)
        for subject, value in scored.verdicts.items():
            rows.append((subject, scored.publisher, value, scored.voice))
    return rows


def refresh() -> int:
    """Score the kept proofs and store the result. Returns how many rows."""
    from src.database.sql_connection import SQLConnection
    from src.reputation_system import offchain_proof
    from src.reputation_system.onchain_indexer import local_scores

    sql = SQLConnection()
    known = set(sql.get_peers_id())
    sql.delete_offchain_proofs_except(known)
    age = offchain_proof.max_proof_age_seconds()
    if age:
        # An old opinion keeps no weight (#659). The proof is dropped, and ``receive``
        # refuses it again, so a peer cannot hand the same old proof back.
        sql.delete_offchain_proofs_older_than(int(time.time()) - age)
    try:
        half = float(ConfigManager().get("balancers.REPUTATION_HALF_CREDIT", 50) or 50)
    except (TypeError, ValueError):
        half = 50.0
    scores = local_scores()
    # Only what the scores need of each proof stays: all the proofs do not fit together.
    proofs: List[Scored] = []
    claim_error: Optional[Exception] = None
    for row in sql.get_offchain_proofs():
        proof = offchain_proof.read(row["proof"], verify=False)
        if proof is None:
            continue
        if offchain_proof.pow_bits(proof) < offchain_proof.min_pow_bits():
            # The minimum rose after the proof was kept (#677).
            sql.delete_offchain_proof(row["publisher"])
            continue
        try:
            # The verifier keeps the derivations that wait and the ones that passed in
            # memory. The kept proofs give them again after a restart (#792).
            offchain_proof.note_claims(proof, offchain_proof.claim_opinions(proof))
        except Exception as e:
            LOGGER(f"[REPUTATION] cannot verify the derivations of a proof: {e}")
        try:
            proofs.append(score_proof(proof, scores, half, claims=claim_error is None))
        except Exception as e:
            claim_error = e
            proofs.append(score_proof(proof, scores, half))
    # The claims that the node got by their digest give their derivations again too.
    for data in sql.get_fetched_claims():
        try:
            fetched = offchain_proof.read(data, verify=False)
            if fetched is not None:
                offchain_proof.note_claims(fetched, offchain_proof.claim_opinions(fetched))
        except Exception as e:
            LOGGER(f"[REPUTATION] cannot verify the derivations of a fetched claim: {e}")
    rows = opinion_rows(proofs, scores, half)
    sql.replace_offchain_opinions(rows)
    try:
        # The claims about descriptors (#758). A failure here keeps the table as it is
        # and does not stop the scores of the peers.
        from src.reputation_system import claim_weighing
        if claim_error is not None:
            raise claim_error
        claim_weighing.weigh(proofs, scores, half, sql)
    except Exception as e:
        LOGGER(f"[REPUTATION] cannot weigh the descriptor claims: {e}")
    return len(rows)


def tick() -> None:
    """The pull, the scores and the retention, when the pull is due or the last scores
    are older than the interval (our own scores move too). Never raises."""
    global _last_refresh
    from src.reputation_system.offchain_credit import forget_cached_standings
    from src.utils.descriptor_claims import forget_cached_claims

    pulled = pull_tick()
    push_tick()
    # The successions of an identity (#730) have their own pull, and their own interval.
    from src.reputation_system import successions
    successions.pull_tick()
    now = time.monotonic()
    if not pulled and _last_refresh is not None \
            and now - _last_refresh < _interval(ConfigManager()):
        return
    _last_refresh = now
    try:
        refresh()
    except Exception as e:
        LOGGER(f"[REPUTATION] cannot score the off-chain proofs: {e}")
    try:
        from src.database.sql_connection import SQLConnection
        days = int(ConfigManager().get("reputation.FAULT_EVIDENCE_RETENTION_DAYS",
                                       DEFAULT_EVIDENCE_RETENTION_DAYS) or 0)
        if days > 0:
            SQLConnection().prune_fault_evidence(days)
    except Exception as e:
        LOGGER(f"[REPUTATION] cannot prune the fault evidence: {e}")
    try:
        from src.database.sql_connection import SQLConnection
        days = int(ConfigManager().get("reputation.FAULT_TOMBSTONE_RETENTION_DAYS",
                                       DEFAULT_TOMBSTONE_RETENTION_DAYS) or 0)
        if days > 0:
            SQLConnection().prune_fault_tombstones(days)
    except Exception as e:
        LOGGER(f"[REPUTATION] cannot prune the fault tombstones: {e}")
    forget_cached_standings()
    forget_cached_claims()
