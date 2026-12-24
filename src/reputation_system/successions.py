"""The successions of an identity that this node holds, takes and gives (#730).

A succession (``src/identity/succession.py``) says that an identity ``old_id`` is replaced by
``new_id``. This module keeps the ones that verify, serves them to other nodes
(``celaut.succession.Successions``, ``contract/extensions/succession.proto``) and takes them
from other nodes. It moves no row: the reputation of an old identity stays where it is. A
reader asks :func:`canonical` which identity an id stands for (``merge_rows`` does this for the
off-chain opinions), and decides for itself.

* Take (:func:`receive`): check the succession, keep it if it matters to this node, and say
  why if not. A succession is kept at most once for each ``old_id``: a second one with another
  ``new_id`` is refused (:func:`receive` returns the reason) and the first stays.
* Give (:func:`serve`): the kept successions, as their signers signed them, bounded in number
  and in bytes.
* Pull (:func:`pull_tick`): from time to time, ask one random peer for the successions that it
  holds, and take each one.

A succession proves nothing about who holds the old key, and it costs nothing but two keys:
a node that kept every succession that it is given would be a free store for anybody. So a
succession is kept only if it matters to this node: one of its ids is a peer of this node
(``reputation.SUCCESSION_ONLY_KNOWN``). Its size has no bound in the contract, because the
bibliography of a ``Signed`` has none (REASON 2.9): the documents of a scheme are in it, and a
succession between two ML-DSA-87 keys holds FIPS 204 and FIPS 202 twice, about 10 MB. A node
sets its own bound (``reputation.MAX_SUCCESSION_BYTES``), and refuses a succession over it
before it checks one signature.
"""
import math
import random
import time
from itertools import islice
from typing import Dict, Iterable, List, Mapping, Optional, Tuple

from protos import succession_pb2
from src.utils.descriptor_store import DescriptorStoreFull
from src.identity import succession as succession_mod
from src.reputation_system import offchain_limits
from src.utils.config import ConfigManager
from src.utils.logger import LOGGER
from src.utils.short_key import short_key

env_manager = ConfigManager()

MIB = 1024 * 1024

DEFAULTS = {
    "SHARE_SUCCESSIONS": True,
    "ACCEPT_SUCCESSION_PUSH": True,
    "PULL_SUCCESSIONS": True,
    "SUCCESSION_ONLY_KNOWN": True,
    "MAX_SUCCESSION_BYTES": 16 * MIB,
    "MAX_SUCCESSIONS_PER_RESPONSE": 25,
    "MAX_STORED_SUCCESSIONS": 10_000,
    "SUCCESSION_PULL_BYTES_PER_CLIENT_PER_HOUR": 256 * MIB,
    "SUCCESSION_PUSH_BYTES_PER_CLIENT_PER_DAY": 128 * MIB,
}

DEFAULT_PULL_INTERVAL_SECONDS = 300
RPC_TIMEOUT_SECONDS = 60


def setting(key: str):
    """``reputation.<key>``, or the default when it is missing or not of the type of it."""
    default = DEFAULTS[key]
    value = env_manager.get(f"reputation.{key}", default)
    if value is None:
        return default
    if isinstance(default, bool):
        return bool(value)
    try:
        return max(0, int(value))
    except (TypeError, ValueError, OverflowError):
        return default


DEFAULT_WEIGHT_FACTOR = 0.5


def weight_factor() -> float:
    """The factor in [0, 1] on the weight of an opinion that a succession gave to a new
    identity (``reputation.SUCCESSION_WEIGHT_FACTOR``). It is on the weight, never on the
    verdict: a moved opinion counts less, it does not say something else (#730)."""
    value = env_manager.get("reputation.SUCCESSION_WEIGHT_FACTOR", DEFAULT_WEIGHT_FACTOR)
    try:
        value = float(DEFAULT_WEIGHT_FACTOR if value is None else value)
    except (TypeError, ValueError):
        return DEFAULT_WEIGHT_FACTOR
    return value if 0.0 <= value <= 1.0 else DEFAULT_WEIGHT_FACTOR


def cutoffs() -> Dict[str, int]:
    """``reputation.SUCCESSION_CUTOFF``: ``{scheme id: unix seconds}``. The scheme is the one of
    the **old** key of a succession, the key that is no longer safe. A reader does not apply a
    succession of that scheme that it first saw at or after the time. A scheme that is not in the
    map has no cut-off. An entry with an unknown scheme or a bad time is ignored, and logged."""
    value = env_manager.get("reputation.SUCCESSION_CUTOFF", None)
    if not value:
        return {}
    if not isinstance(value, Mapping):
        LOGGER("[SUCCESSION] reputation.SUCCESSION_CUTOFF is a map of scheme to unix seconds; "
               "it is ignored.")
        return {}
    from src.identity import schemes
    out: Dict[str, int] = {}
    for scheme_id, when in value.items():
        try:
            schemes.get(str(scheme_id))
            seconds = int(when)
            if seconds < 0:
                raise ValueError("negative")
        except Exception:
            LOGGER(f"[SUCCESSION] reputation.SUCCESSION_CUTOFF[{scheme_id!r}] = {when!r} is "
                   f"not a known scheme with a time in unix seconds; it is ignored.")
            continue
        out[str(scheme_id)] = seconds
    return out


def _old_scheme(old_id: str) -> str:
    from src.identity import schemes
    try:
        scheme = schemes.of_public_key(bytes.fromhex(old_id))
    except ValueError:
        return ""
    return scheme.id if scheme else ""


def max_bytes() -> int:
    return setting("MAX_SUCCESSION_BYTES")


# -- Limits of the two RPCs ----------------------------------------------------------------
# The calls and the global rate are the ones of the reputation proofs (``offchain_limits``),
# counted apart. The bytes are their own: a succession is much bigger than a proof of scores.

_pull_calls = offchain_limits.Meter(offchain_limits.HOUR)
_pull_bytes = offchain_limits.Meter(offchain_limits.HOUR)
_pull_global = offchain_limits.Meter(offchain_limits.MINUTE)
_push_calls = offchain_limits.Meter(offchain_limits.HOUR)
_push_bytes = offchain_limits.Meter(offchain_limits.DAY)
_push_global = offchain_limits.Meter(offchain_limits.MINUTE)
_GLOBAL = "*"


def reset_limits() -> None:
    """Forget every count. For tests."""
    for meter in (_pull_calls, _pull_bytes, _pull_global, _push_calls, _push_bytes,
                  _push_global):
        meter.clear()


def admit_pull(client: str) -> int:
    """Count one call of ``Get`` by ``client``. Returns the most bytes that the answer may
    hold, or raises ``offchain_limits.Refused``. Call :func:`charge_pull` with the bytes sent."""
    if not setting("SHARE_SUCCESSIONS"):
        raise offchain_limits.Refused("This node does not share successions.")
    if not _pull_global.take(_GLOBAL, offchain_limits.setting("PULL_GLOBAL_CALLS_PER_MINUTE")):
        raise offchain_limits.Refused("This node is giving successions to too many callers now.")
    if not _pull_calls.take(client, offchain_limits.setting("PULL_CALLS_PER_CLIENT_PER_HOUR")):
        raise offchain_limits.Refused(f"Client {client} asks for successions too often.")
    left = setting("SUCCESSION_PULL_BYTES_PER_CLIENT_PER_HOUR") - _pull_bytes.used(client)
    if left <= 0:
        raise offchain_limits.Refused(
            f"Client {client} has taken all the succession bytes it may take for now.")
    return left


def charge_pull(client: str, sent: int) -> None:
    _pull_bytes.add(client, sent)


def admit_push(client: str) -> int:
    """Count one call of ``Push`` by ``client``. Returns the most bytes that the call may
    carry, or raises ``offchain_limits.Refused``. Any client may push: a node that has just
    changed its key is not a peer of the nodes that it tells, and a succession verifies by
    itself. The limits are what bound the work."""
    if not setting("ACCEPT_SUCCESSION_PUSH"):
        raise offchain_limits.Refused("This node does not accept pushed successions.")
    if not _push_global.take(_GLOBAL, offchain_limits.setting("PUSH_GLOBAL_CALLS_PER_MINUTE")):
        raise offchain_limits.Refused("This node is taking pushed successions from too many "
                                      "callers now.")
    if not _push_calls.take(client, offchain_limits.setting("PUSH_CALLS_PER_CLIENT_PER_HOUR")):
        raise offchain_limits.Refused(f"Client {client} pushes successions too often.")
    left = setting("SUCCESSION_PUSH_BYTES_PER_CLIENT_PER_DAY") - _push_bytes.used(client)
    if left <= 0:
        raise offchain_limits.Refused(
            f"Client {client} has pushed all the succession bytes it may push for now.")
    return left


def charge_push(client: str, received: int) -> None:
    _push_bytes.add(client, received)


# -- Take ----------------------------------------------------------------------------------

def _known_ids() -> set:
    from src.database.sql_connection import SQLConnection
    return set(SQLConnection().get_peers_id())


def receive(succession: succession_pb2.Succession,
            known: Optional[set] = None) -> Optional[str]:
    """Take one succession. ``None`` if this node holds it now (it was new, newer, or the same),
    else the reason that it is refused. It raises only ``DescriptorStoreFull``."""
    try:
        from src.database.sql_connection import SQLConnection
        sql = SQLConnection()
        opened, why = succession_mod.check(succession, max_bytes())
        if opened is None:
            return why
        if setting("SUCCESSION_ONLY_KNOWN"):
            ids = _known_ids() if known is None else known
            if opened.old_id not in ids and opened.new_id not in ids:
                return "neither identity is a peer of this node"
        held = sql.get_succession(opened.old_id)
        if held is None and sql.count_successions() >= setting("MAX_STORED_SUCCESSIONS"):
            return "this node holds all the successions that it keeps"
        outcome = sql.put_succession(
            opened.old_id, opened.new_id, opened.sequence, opened.not_before,
            succession.by_old.SerializeToString(), succession.by_new.SerializeToString())
        if outcome == "conflict":
            # The first stays (first sight). The second is a fault of the old key, and it is
            # recorded unless this node already keeps as many records as it keeps successions.
            if sql.count_succession_conflicts() < setting("MAX_STORED_SUCCESSIONS"):
                if sql.record_succession_conflict(opened.old_id, opened.new_id, opened.sequence):
                    LOGGER(f"[SUCCESSION] {short_key(opened.old_id)} signed a second successor "
                           f"({short_key(opened.new_id)}). The first one stays.")
            return "this node holds another succession of that identity"
        return None
    except DescriptorStoreFull:
        raise  # A push ends with RESOURCE_EXHAUSTED (src/gateway/store_full.py).
    except Exception as e:
        LOGGER(f"[SUCCESSION] cannot take a succession: {e}")
        return "not readable"


# -- Give ----------------------------------------------------------------------------------

def _from_row(row: dict) -> succession_pb2.Succession:
    from protos import celaut_pb2
    return succession_pb2.Succession(
        by_old=celaut_pb2.Signed.FromString(bytes(row["by_old"])),
        by_new=celaut_pb2.Signed.FromString(bytes(row["by_new"])))


def serve(max_total_bytes: Optional[int] = None) -> Iterable[succession_pb2.Succession]:
    """The successions that this node holds, as their signers signed them, at most
    ``reputation.MAX_SUCCESSIONS_PER_RESPONSE`` of them and ``max_total_bytes`` bytes. Empty
    if the node does not share successions."""
    if not setting("SHARE_SUCCESSIONS"):
        return
    from src.database.sql_connection import SQLConnection
    count = setting("MAX_SUCCESSIONS_PER_RESPONSE")
    sent = 0
    for row in SQLConnection().get_successions(limit=count):
        if row["by_old"] is None or row["by_new"] is None:
            continue  # A descriptor of it is not on this node: it cannot be given.
        succession = _from_row(row)
        size = succession.ByteSize()
        if max_total_bytes is not None and sent + size > max_total_bytes:
            return
        sent += size
        yield succession


# -- Pull ----------------------------------------------------------------------------------

_last_pull: Optional[float] = None


def pull_once(source: str) -> Tuple[int, int]:
    """Ask ``source`` for its successions. Returns ``(received, refused)``."""
    from src.identity.grpc_transport import peer_channel
    from src.manager.manager import get_client_id_on_other_peer
    from src.utils.bee_client import BeeClient

    client_id = get_client_id_on_other_peer(peer_id=source)
    if not client_id:
        return 0, 0
    known = _known_ids()
    received = refused = 0
    channel = peer_channel(peer_id=source)
    try:
        replies = BeeClient.get_successions(channel, client_id=client_id,
                                            timeout=RPC_TIMEOUT_SECONDS)
        try:
            # A refused one counts against the limit too: a hostile peer does not get an
            # unlimited stream by sending successions that do not verify.
            for succession in islice(replies, setting("MAX_SUCCESSIONS_PER_RESPONSE")):
                try:
                    why = receive(succession, known=known)
                except DescriptorStoreFull as e:
                    why = str(e)
                if why is None:
                    received += 1
                else:
                    refused += 1
                    LOGGER(f"[SUCCESSION] refused a succession from {source[:12]}: {why}")
        finally:
            close = getattr(replies, "close", None)
            if close:
                close()
    finally:
        channel.close()
    return received, refused


def _interval() -> float:
    try:
        value = float(env_manager.get("reputation.SUCCESSION_PULL_INTERVAL_SECONDS",
                                      DEFAULT_PULL_INTERVAL_SECONDS))
    except (TypeError, ValueError, OverflowError):
        return DEFAULT_PULL_INTERVAL_SECONDS
    return value if math.isfinite(value) and value > 0 else DEFAULT_PULL_INTERVAL_SECONDS


def pull_tick() -> bool:
    """One pull when it is due. True if a pull was tried. Never raises."""
    global _last_pull
    try:
        if not setting("PULL_SUCCESSIONS"):
            return False
        if _last_pull is not None and time.monotonic() - _last_pull < _interval():
            return False
        _last_pull = time.monotonic()
        from src.database.sql_connection import SQLConnection
        ids = SQLConnection().get_peers_id()
        if not ids:
            return False
        source = random.choice(ids)
        received, refused = pull_once(source)
        if received or refused:
            LOGGER(f"[SUCCESSION] pulled {received} successions from {source[:12]} "
                   f"({refused} refused)")
        return True
    except Exception as e:
        # Includes peers that do not serve the protocol, which answer UNIMPLEMENTED.
        LOGGER(f"[SUCCESSION] pull of successions failed: {e}")
        return True


# -- Read: which identity an id stands for ---------------------------------------------------

def successors(now: Optional[float] = None) -> Dict[str, str]:
    """``{old_id: new_id}`` of the successions that a reader applies now: those that this node
    holds, once :func:`applies_from` has passed, and except a succession of a scheme that has a
    cut-off (``reputation.SUCCESSION_CUTOFF``) that this node first saw at or after it. The
    scheme is the one of the old key, by the size of the key. ``{}`` if it cannot read them."""
    from src.database.sql_connection import SQLConnection
    try:
        now = time.time() if now is None else now
        limits = cutoffs()
        mapping = {}
        for old_id, new_id, seen_at, not_before in SQLConnection().get_succession_pairs():
            if now < applies_from(seen_at, not_before):
                continue
            limit = limits.get(_old_scheme(old_id)) if limits else None
            if limit is not None and seen_at >= limit:
                continue
            mapping[old_id] = new_id
        return mapping
    except Exception as e:
        LOGGER(f"Cannot read the successions: {e}")
        return {}


def applies_from(seen_at: int, not_before: int) -> int:
    """The time (unix seconds) from which a succession counts for this node: the later of the
    time that this node first saw it and the ``not_before`` that its signers wrote.

    The signers can only delay it. A ``not_before`` before ``seen_at`` changes nothing, so a
    holder of a broken key cannot write a past date to make the node ignore what came before.
    A ``not_before`` in the future says that the old key is valid until then."""
    return max(int(seen_at), int(not_before))


def evidence_is_void(accused: str, now: Optional[float] = None) -> bool:
    """Whether the evidence of a fault of ``accused`` that arrives now is void: this node
    ignores it, as if it did not exist (#730).

    It is void when ``accused`` is a key of a scheme that has a cut-off
    (``reputation.SUCCESSION_CUTOFF``) that has passed, or when this node holds a succession of
    ``accused`` and :func:`applies_from` has passed. The second counts with no cut-off for the
    scheme: a key that has a successor has no new evidence. The only time is the clock of this
    node. The evidence has no signed date, and it proves less after the key is no longer safe:
    anybody could sign as it. Evidence that arrived before is not looked at again. Never raises:
    on an error the evidence counts."""
    from src.database.sql_connection import SQLConnection
    try:
        now = time.time() if now is None else now
        limit = cutoffs().get(_old_scheme(accused))
        if limit is not None and now >= limit:
            return True
        times = SQLConnection().get_succession_times(accused)
        return times is not None and now >= applies_from(*times)
    except Exception as e:
        LOGGER(f"Cannot tell if the evidence of a fault of {short_key(accused)} is void: {e}")
        return False


def canonical(identity: str, mapping: Mapping[str, str]) -> str:
    """The identity that ``identity`` stands for: follow ``old -> new`` until an id with no
    successor. Nothing is moved or written.

    A chain that comes back to an id it has seen is a cycle: no key is the last one, so
    ``identity`` stands for itself. The answer then does not depend on where the walk
    started, and a cycle cannot join the reputation of its members.
    """
    seen = {identity}
    current = identity
    while True:
        following = mapping.get(current)
        if following is None:
            return current
        if following in seen:
            return identity
        seen.add(following)
        current = following


def merge_rows(rows: Iterable[Mapping], mapping: Optional[Mapping[str, str]] = None,
               factor: Optional[float] = None) -> List[dict]:
    """The opinions (``subject_id``, ``publisher``, ``verdict``, ``weight``) as if each old
    identity were its last one.

    A row that this changes, in the subject or in the publisher, has its ``weight`` times
    ``factor``: this node did not see that the new key did the work, a statement of two keys
    says it. The verdict is not changed. A row with no old identity is returned as it is.
    ``r_local`` is not here: it is our own score of a peer, and it is not scaled.
    """
    mapping = successors() if mapping is None else mapping
    factor = weight_factor() if factor is None else factor
    if not mapping:
        return [dict(row) for row in rows]
    merged = []
    for row in rows:
        row = dict(row)
        subject = canonical(row["subject_id"], mapping)
        publisher = canonical(row["publisher"], mapping)
        if subject != row["subject_id"] or publisher != row["publisher"]:
            row["weight"] = float(row["weight"]) * factor
            row["subject_id"], row["publisher"] = subject, publisher
        merged.append(row)
    return merged
