"""``nodo succession`` -- tell the other nodes that an identity of this node is replaced (#730).

A node that changes its signature scheme (``identity.SCHEME``) gets a new key, so a new
``peer_id`` and no reputation. The old key and the new key sign one statement that the first
is replaced by the second (``src/identity/succession.py``). This command makes it and gives it
to the peers. It moves nothing by itself: each node that takes it decides what it does with it.

- ``nodo succession list [--json]`` shows the successions that this node holds.
- ``nodo succession publish --from <scheme> --to <scheme> [--old-mnemonic WORDS]
  [--sequence N] [--not-before UNIX_SECONDS] [--json]`` signs with the two keys of the
  identity mnemonic (``identity.MNEMONIC``, or ``--old-mnemonic`` for the old key), keeps the
  succession in this node, and gives it to every peer. A scheme gives a key of its own from one
  mnemonic, so the old key and the new key can come from the same words.
"""
import sys
from typing import List, Optional

USAGE = (
    "Usage: nodo succession list [--json]\n"
    "       nodo succession publish --from <scheme> --to <scheme> [--old-mnemonic WORDS]\n"
    "                               [--sequence N] [--not-before UNIX_SECONDS] [--json]\n"
    "Schemes: ed25519, ml-dsa-87."
)

PUSH_TIMEOUT_SECONDS = 120


def _flushed(result: bool) -> bool:
    """Return ``result`` with stdout on the wire: ``nodo.py`` exits via ``os._exit``."""
    sys.stdout.flush()
    return result


def _take_value(argv: List[str], flag: str) -> Optional[str]:
    for index, argument in enumerate(argv):
        if argument == flag:
            if index + 1 >= len(argv):
                raise ValueError(f"{flag} needs a value.")
            return argv[index + 1]
        if argument.startswith(flag + "="):
            return argument.split("=", 1)[1]
    return None


def _number(argv: List[str], flag: str, default: int) -> int:
    value = _take_value(argv, flag)
    if value is None:
        return default
    try:
        number = int(value)
    except ValueError:
        raise ValueError(f"{flag} is a whole number.")
    if number < 0:
        raise ValueError(f"{flag} is not negative.")
    return number


def _record(row: dict) -> dict:
    from src.identity.node_identity import short_key
    return {
        "old_id": row["old_id"], "new_id": row["new_id"],
        "old_short": short_key(row["old_id"]), "new_short": short_key(row["new_id"]),
        "sequence": row["sequence"], "not_before": row["not_before"],
        "seen_at": row["seen_at"], "superseded_by": row["superseded_by"],
    }


def _list(as_json: bool) -> bool:
    from src.commands import _catalogue as catalogue
    from src.utils.config import ConfigManager

    try:
        connection = catalogue.connect(ConfigManager().get("DATABASE_FILE"))
        try:
            rows, conflicts = [], []
            if catalogue.table_exists(connection, "successions"):
                rows = [dict(r) for r in connection.execute(
                    "SELECT * FROM successions ORDER BY seen_at, old_id").fetchall()]
            if catalogue.table_exists(connection, "succession_conflicts"):
                conflicts = [dict(r) for r in connection.execute(
                    "SELECT * FROM succession_conflicts ORDER BY seen_at, old_id").fetchall()]
        finally:
            connection.close()
    except Exception as e:
        return catalogue.emit_error(as_json, f"Could not read the successions: {e}")
    from src.identity import node_identity
    records = [_record(row) for row in rows]
    if as_json:
        catalogue.emit_json({"successions": records, "conflicts": conflicts})
        return True
    print(f"successions ({len(records)})")
    for r in records:
        print(f"  {r['old_short']} -> {r['new_short']}  sequence={r['sequence']}  "
              f"not_before={r['not_before']}  seen_at={r['seen_at']}"
              + (f"  superseded_by={r['superseded_by'][:12]}" if r["superseded_by"] else ""))
    print(f"conflicts ({len(conflicts)})")
    for c in conflicts:
        print(f"  {node_identity.short_key(c['old_id'])} also -> "
              f"{node_identity.short_key(c['new_id'])}  (kept: "
              f"{node_identity.short_key(c['held_new_id'])})  seen_at={c['seen_at']}")
    return True


def _key(mnemonic: str, scheme_id: str):
    """The private key of the identity ``mnemonic`` in ``scheme_id``."""
    from src.identity import node_identity
    return node_identity._keypair(mnemonic, scheme_id)[1]


def _give_to_peers(succession) -> List[dict]:
    """Push ``succession`` to every peer. One entry for each, with what the peer answered."""
    from src.database.sql_connection import SQLConnection
    from src.identity.grpc_transport import peer_channel
    from src.manager.manager import get_client_id_on_other_peer
    from src.utils.bee_client import BeeClient

    results = []
    for peer_id in SQLConnection().get_peers_id():
        entry = {"peer_id": peer_id, "accepted": False, "reason": ""}
        try:
            client_id = get_client_id_on_other_peer(peer_id=peer_id)
            if not client_id:
                entry["reason"] = "no client on the peer"
            else:
                channel = peer_channel(peer_id=peer_id)
                try:
                    ack = BeeClient.push_succession(
                        channel, succession, client_id=client_id, timeout=PUSH_TIMEOUT_SECONDS)
                finally:
                    channel.close()
                entry["accepted"] = bool(ack and ack.accepted)
                entry["reason"] = "" if entry["accepted"] else (
                    ack.reason if ack else "no answer")
        except Exception as e:
            entry["reason"] = f"{type(e).__name__}: {e}"
        results.append(entry)
    return results


def _publish(argv: List[str], as_json: bool) -> bool:
    from src.commands import _catalogue as catalogue
    from src.database.sql_connection import SQLConnection
    from src.identity import node_identity, schemes, succession as succession_mod

    try:
        old_scheme, new_scheme = _take_value(argv, "--from"), _take_value(argv, "--to")
        if not old_scheme or not new_scheme:
            raise ValueError(USAGE)
        schemes.get(old_scheme), schemes.get(new_scheme)
        sequence = _number(argv, "--sequence", 1)
        not_before = _number(argv, "--not-before", 0)
        new_mnemonic = node_identity.get_identity_mnemonic()
        if not new_mnemonic:
            raise ValueError("This node has no identity.MNEMONIC.")
        old_mnemonic = _take_value(argv, "--old-mnemonic") or new_mnemonic
        old_key = _key(old_mnemonic, old_scheme)
        new_key = _key(new_mnemonic, new_scheme)
        made = succession_mod.make(old_key, new_key, sequence=sequence, not_before=not_before)
        opened, why = succession_mod.check(made)
        if opened is None:
            raise ValueError(f"The succession does not verify: {why}")
    except (ValueError, schemes.UnknownScheme) as e:
        return catalogue.emit_error(as_json, str(e))

    # Kept here whatever the peers say. It is of this node, so it needs no peer to be about.
    outcome = SQLConnection().put_succession(
        opened.old_id, opened.new_id, opened.sequence, opened.not_before,
        made.by_old.SerializeToString(), made.by_new.SerializeToString())
    if outcome == "conflict":
        return catalogue.emit_error(
            as_json, "This node holds another succession of that identity.")
    peers = _give_to_peers(made)
    if as_json:
        catalogue.emit_json({
            "old_id": opened.old_id, "new_id": opened.new_id, "sequence": opened.sequence,
            "not_before": opened.not_before, "bytes": made.ByteSize(),
            "kept": outcome, "peers": peers})
        return True
    taken = sum(1 for p in peers if p["accepted"])
    print(f"Succession {node_identity.short_key(opened.old_id)} -> "
          f"{node_identity.short_key(opened.new_id)} ({made.ByteSize()} bytes), kept: {outcome}.")
    print(f"Taken by {taken} of {len(peers)} peers.")
    for p in peers:
        if not p["accepted"]:
            print(f"  {node_identity.short_key(p['peer_id'])}: {p['reason']}")
    return True


def succession(argv: Optional[List[str]] = None) -> bool:
    argv = list(argv or [])
    as_json = "--json" in argv
    rest = [a for a in argv if a != "--json"]
    if not rest:
        return _flushed(_list(as_json))
    command, rest = rest[0], rest[1:]
    if command == "list":
        return _flushed(_list(as_json))
    if command == "publish":
        return _flushed(_publish(rest, as_json))
    print(USAGE)
    return _flushed(False)
