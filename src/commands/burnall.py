"""``nodo burnall`` -- stop every instance this node is running or paying for.

``nodo kill <id>`` stops one instance the operator names. There is no way to
name all of them, and the situations that call for it are the ones where the
operator does not know the list: a test run that leaked children, a node to be
handed back clean, a machine whose cores are pinned by work nobody asked for.
Reading ``nodo instances`` and pasting ids back one at a time is that list,
assembled by hand, with a race in the middle -- see the ordering note below.

Parents go first, and that is the whole reason this is a command rather than a
shell loop. A running orchestrator launches children on demand, so killing its
children while it is still up means killing instances it is busy replacing. By
the time the loop reaches the parent, the node is running services the loop
already stopped once. Ordering by depth in the parent tree, roots first, means
nothing outlives the thing that would ask for it again.

Delegated instances are in the sweep too. They run on a peer rather than here, so
they pin none of this machine's cores -- but they are billed to this node's deposit
with that peer, which makes them the ones still costing the operator money after a
burn that skipped them reported success. ``stop_instance`` routes an external token
on its own; the sweep simply has to hand it one.

Each service that declared a notice gets its ``STOP`` line first (#972). All the lines are
written before the first stop, and the command waits for all of them together, so the wait
is one ``instances.STOP_GRACE_SECONDS`` and not one for each instance. A parent runs during
that wait and can start instances: the list is read again after the stops, and what is new
is stopped in the same way.

Every instance is still stopped through ``stop_instance``: the memory is
released, the row is purged and the unspent deposit is refunded. Where the
refund lands is the one thing this does differently from ``kill``, and it is
forced by the ordering. A child's leftover is credited to its father *after* the
child's row is deleted, which is right for a lone stop -- a purge that fails
must credit nothing so the retry pays exactly once -- and impossible here: by
the time a child is stopped, the father the money belongs to has been purged
too. So the refunds are rolled up instead of paid out one by one. Each instance
is stopped with ``credit=False``, its leftover is added to the total owed at the
top of its branch, and every total is credited once the burn is over -- to the
client that asked for the root, or to the nearest ancestor that would not stop,
which is still there to receive it.

Nothing is stopped without a typed confirmation, because the blast radius is not
this operator's own work. An instance a client asked for is stopped like any
other, and from that client's side it simply stops answering -- which is the
part a node's reputation is built out of. The prompt therefore reports how many
of the instances were asked for by a client, not just how many exist.
"""

import sys
from typing import Dict, List, Sequence

from src.database.sql_connection import SQLConnection
from src.utils.privileges import can_admin_network, sudo_rerun
from src.manager import stopping
from src.manager.manager import credit_father, stop_instance
from src.utils import dead_instances, notice
from src.utils.monetary import format_mu

sc = SQLConnection()

# The one gesture that starts a burn. A y/n would be reached by muscle memory --
# this is the whole node, so it asks for something nobody types by accident.
CONFIRMATION = "BURN ALL"

# How many times the list is read again for the instances that a parent started during the
# burn. A parent that will not stop could start new ones for ever.
MAX_EXTRA_ROUNDS = 5

THRONE = """
     ▲   ▲    ▲    ▲       ╱╲    ╱╲   ╱╲       ▲    ▲    ▲   ▲
     ╲╲   ╲    ╲   │      ╱  ╲  ╱  ╲ ╱  ╲      │   ╱    ╱   ╱╱
      ╲╲   ╲    ╲  │     ╱ ░  ╲╱ ░  ╲ ░  ╲     │  ╱    ╱   ╱╱
       ╲╲   ╲    ╲ │    ╱ ░░      ░░   ░░ ╲    │ ╱    ╱   ╱╱
        ╲╲   ╲    ╲│   ╱ ░▒░  ░▒░  ░▒░  ░▒ ╲   │╱    ╱   ╱╱
     ════╧════╧════╧═ ╱▒▒▒▒▒▒▒▒▒▒▒▒▒▒▒▒▒▒▒▒▒╲ ═╧════╧════╧════
         ▓    ▓    ▓ ▕▒▒▒                ▒▒▒▒▏  ▓    ▓    ▓
         ▓    ▓    ▓ ▕▒▒   ▔▔▔╲    ╱▔▔▔   ▒▒▒▏  ▓    ▓    ▓
         ▓    ▓    ▓ ▕▒▒     ▐█▌    ▐█▌    ▒▒▏  ▓    ▓    ▓
         ▓    ▓    ▓ ▕▒▒                   ▒▒▏     ╭──────────────────────╮
         ▓    ▓    ▓ ▕▒▓     ╱▔▔▔▔▔▔╲      ▓▒▏ ◄───┤ " B U R N   A L L "  │
         ▓    ▓    ▓ ▕▓▓    ▕╲╱╲╱╲╱╲▏      ▓▓▏     ╰──────────────────────╯
         ▓    ▓    ▓ ▕▓▓▓    ╲▁▁▁▁▁▁╱     ▓▓▓▏  ▓    ▓    ▓
         ▓    ▓    ▓ ▕▓█▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓█▓▓▏   ▓    ▓    ▓
         ▓    ▓    ▓  ╲███▓▓▓▓▓▓▓▓▓▓▓▓▓▓██╱     ▓    ▓    ▓
     ┌───┴────┴────┴┐ ╱███████████████████╲ ┌───┴────┴────┴──┐
     │╞══╡ ╞══╡ ╞══╡│▕█████████████████████▏│ ╞══╡ ╞══╡ ╞══╡ │
     └──────────────┤▕█████████████████████▏├─────────────────┘
                    │ ╲███████████████████╱ │
                    └──╥╨╥╨╥╨╥╨╥╨╥╨╥╨╥╨╥╨╥──┘
             ╔═════════╩═╩═╩═╩═╩═╩═╩═╩═╩═╩═╩═════════╗
             ║  ╞══╡  ╞══╡  ╞══╡  ╞══╡  ╞══╡  ╞══╡   ║
             ╚═══════════════════════════════════════╝
"""


def _depth(vmachine_id: str, fathers: Dict[str, str], known_ids: Sequence[str]) -> int:
    """How many instance ancestors an instance has; 0 when its parent is a client.

    A father that is not itself one of this burn's instances is a client, which ends
    the chain. The visited set is not defensive dressing: a father cycle would
    otherwise spin here forever, and this runs before anything has been stopped.
    """
    known = set(known_ids)
    seen = set()
    depth, current = 0, vmachine_id
    while True:
        father = fathers.get(current) or ""
        if not father or father not in known or father in seen:
            return depth
        seen.add(current)
        current, depth = father, depth + 1


def _instances():
    """``(ids, delegated)``: every instance, local or delegated, and the father of each
    delegated one by its id. ``(None, {})`` if the local list cannot be read."""
    try:
        ids = sc.get_all_internal_containers_ids() or []
    except Exception as e:
        print(f"burnall: could not read the instance list: {e}")
        return None, {}

    # The delegated ones too. They are the instances that keep costing the operator
    # money after this reports success -- running on a peer, billed to this node's
    # deposit there -- so a sweep that skipped them was contradicting its own prompt
    # ("ALL {total} running instance(s)") and its own reason for existing (issue #327).
    # `stop_instance` already routes an external token correctly; it was simply never
    # handed one.
    delegated: Dict[str, str] = {}
    try:
        for row in sc.get_delegated_instances() or []:
            # Our own alias, not the peer's token: `stop_instance` reaches the external
            # branch by `get_delegated_token_by_id`, which looks the delegation token up
            # `WHERE id = ?`. Handing it the token instead resolves to nothing, and the
            # stop reports "no external token" without stopping anything. It is also
            # the id `nodo instances` prints and `nodo kill` accepts.
            alias = row.get("id")
            if alias:
                delegated[alias] = row.get("father_id") or ""
    except Exception as e:
        # Reported rather than fatal: the local instances are still worth stopping, and
        # the operator has to know the remote ones were not looked at.
        print(f"burnall: could not read the delegated instance list: {e}")
        print("         locally-run instances only; check `nodo instances` afterwards.")
    ids = ids + [token for token in delegated if token not in ids]

    return ids, delegated


def _fathers(ids: Sequence[str], delegated: Dict[str, str]) -> Dict[str, str]:
    """The father of each instance, "" when it cannot be read."""
    fathers = {}
    for i in ids:
        if i in delegated:
            # Read off the delegated row: `get_internal_father_id` looks in
            # `local_instances`, where a delegated instance has no row at all.
            fathers[i] = delegated[i]
            continue
        try:
            fathers[i] = sc.get_internal_father_id(id=i) or ""
        except Exception:
            fathers[i] = ""
    return fathers


def _give_notices(ordered: Sequence[str]) -> None:
    """Write ``STOP`` to each service that declared a notice, and wait for all of them
    together (#972). A delegated instance gets its notice from its peer."""
    deadlines = {}
    for i in ordered:
        deadline = stopping.begin_notice(i, stopping.STOP, dead_instances.BURNALL)
        if deadline is not None:
            deadlines[i] = deadline
    if deadlines:
        print(f"\nWaiting for {len(deadlines)} service(s) that got a STOP notice.", flush=True)
    for i, deadline in deadlines.items():
        stopping.wait_until(i, deadline)


def _confirmed(total: int, roots: int, remote: int = 0) -> bool:
    """Ask, and only accept the exact phrase.

    A closed stdin is a refusal, not an assent: the one thing this must never do
    is read "no answer available" as permission to empty the node. Scripts that
    mean it pass --yes.
    """
    print("─" * 75)
    print(f"  This stops ALL {total} instance(s) this node is running or paying for,")
    print("  and deletes the disk of every one, suspended ones included.")
    if remote:
        print(f"  {remote} of them run on a peer, billed to this node's deposit there.")
    print("  There is no undo.")
    print("  A service that declared a notice gets a STOP line first, and the command")
    print(f"  waits at most {notice.stop_grace_seconds()} s for all of them together.")
    if roots:
        print(f"  {roots} of them were asked for by a client.")
        print("  Stopping one is indistinguishable, from that client's side, from a")
        print("  node that dropped the work it was paid for -- and that is what this")
        print("  node's reputation is made of. Expect to lose some.")
    print("  Unspent deposits are refunded; MU already spent provisioning is not.")
    print("─" * 75)

    if not sys.stdin.isatty():
        print("\nRefusing to burn without a confirmation. Pass --yes to mean it.")
        return False

    try:
        answer = input(f"\nType {CONFIRMATION!r} to proceed, anything else to abort: ")
    except (EOFError, KeyboardInterrupt):
        print("\nAborted.")
        return False

    if answer.strip() != CONFIRMATION:
        print("Aborted. Nothing was stopped.")
        return False
    return True


def _burn(ordered: Sequence[str], fathers: Dict[str, str], owed: Dict[str, int],
          creditor: Dict[str, str], failed: List[tuple]) -> int:
    """Stop ``ordered``, parents first, after their notices. Returns how many stopped.

    ``owed`` gets the leftover of each, for the account in ``creditor``. ``failed`` gets the
    ones that did not stop, with the cause.
    """
    _give_notices(ordered)
    stopped = 0
    for i in ordered:
        father = fathers.get(i) or ""
        # Who this instance's leftover is owed to. A father this loop has already
        # stopped has no row left to credit, so the debt rolls up to whoever the
        # father's own leftover is owed to -- the client at the root of the branch.
        # A father that would not stop is still there, and is paid directly.
        creditor[i] = creditor[father] if father in creditor else father

        # One instance that will not stop must not strand the rest: the ones
        # after it in the order are its children, and they are exactly what a
        # burnall is for.
        try:
            # The leftover of a start that failed goes to nobody (`failed_start`).
            forfeited = stopping.credits_nobody(i)
            refund = stop_instance(token=i, credit=False, reason=dead_instances.BURNALL)
            if refund is None and sc.get_stop_leftover(i) is not None:
                # The tick of the daemon ended this stop first, and gave the leftover to
                # the father: nothing is owed. `creditor` keeps the entry, because the
                # children of this instance are owed to the same account.
                stopped += 1
                continue
        except Exception as e:
            del creditor[i]
            failed.append((i, str(e)))
            continue

        if refund is None:
            # Nothing was purged, so nothing was taken off the row: the instance
            # keeps its balance and owes this burn nothing.
            del creditor[i]
            failed.append((i, "stop_instance reported no result"))
            continue

        stopped += 1
        if int(refund) > 0 and not forfeited:
            owed[creditor[i]] = owed.get(creditor[i], 0) + int(refund)
    return stopped


def burnall(argv: List[str] = None) -> None:
    argv = list(argv or [])
    dry_run = "--dry-run" in argv
    assume_yes = "--yes" in argv
    unknown = [a for a in argv if a not in ("--dry-run", "--yes")]
    if unknown:
        print(f"burnall: unrecognised argument(s): {' '.join(unknown)}")
        print("usage: nodo burnall [--dry-run] [--yes]")
        return

    # Only the dry run is readable without privileges; stopping needs the same
    # rights `kill` needs (root or CAP_NET_ADMIN, as the service user has), and
    # finding that out after printing a plan is worse than finding it out now.
    if not dry_run and not can_admin_network():
        print(f"This script requires superuser privileges. Please run: {sudo_rerun()}")
        return

    ids, delegated = _instances()
    if ids is None:
        return
    if not ids:
        print("No instances running.")
        return

    fathers = _fathers(ids, delegated)
    depths = {i: _depth(i, fathers, ids) for i in ids}
    ordered = sorted(ids, key=lambda i: depths[i])
    roots = sum(1 for i in ids if depths[i] == 0)

    print(THRONE)
    # A suspended instance (issue #594) is not running, but it holds a disk and an
    # address, and it is stopped here like any other: this is how its disk is deleted
    # without waiting for `instances.SUSPENDED_GRACE_SECONDS`.
    try:
        suspended = {row["id"] for row in sc.get_suspended_local_instances()}
    except Exception:
        suspended = set()

    print("WARNING: burnall stops every service. One that declared a notice gets a STOP line")
    print(f"first: the command waits at most {notice.stop_grace_seconds()} s for all of them together.")
    print(f"{len(ordered)} instance(s), parents first:")
    for i in ordered:
        where = "  delegated" if i in delegated else ""
        if i in suspended:
            where += "  suspended (its disk is deleted too)"
        print(f"  {'  ' * depths[i]}{i[:16]}  (depth {depths[i]}){where}")

    if dry_run:
        print("\n--dry-run: nothing stopped.")
        return

    if not assume_yes and not _confirmed(
        total=len(ordered), roots=roots, remote=len(delegated)
    ):
        return

    failed: List[tuple] = []
    owed: Dict[str, int] = {}
    creditor: Dict[str, str] = {}
    stopped = _burn(ordered, fathers, owed, creditor, failed)

    # A parent runs until its notice is over, and can start instances meanwhile.
    seen = set(ordered)
    for _ in range(MAX_EXTRA_ROUNDS):
        ids, delegated = _instances()
        new = [i for i in ids or [] if i not in seen]
        if not new:
            break
        seen.update(new)
        fathers.update(_fathers(new, delegated))
        depths = {i: _depth(i, fathers, new) for i in new}
        new.sort(key=lambda i: depths[i])
        print(f"\n{len(new)} instance(s) started during the burn; stopping them too.")
        ordered += new
        stopped += _burn(new, fathers, owed, creditor, failed)

    print(f"\nStopped {stopped} of {len(ordered)} instance(s).")

    # Paid here rather than inside the loop: this is the point where the whole
    # branch is down and the sum is final. A crash before it loses the leftovers,
    # which is the direction to err in -- the books may owe a client, they may
    # never invent MU nobody paid in.
    for account, amount in sorted(owed.items()):
        if not account:
            print(f"  lost: {format_mu(amount)} with no father on record")
        elif credit_father(father_id=account, amount_mu=amount):
            print(f"  refunded: {format_mu(amount)} to {account[:16]}")
        else:
            print(f"  lost: {format_mu(amount)} -- {account[:16]} is neither a client nor an instance")
    for i, err in failed:
        print(f"  failed: {i[:16]} -- {err}")
    if failed:
        # Children of a parent that would not stop may have been relaunched
        # while this ran, so the count above is not a guarantee of an empty node.
        print("\nRe-run `nodo instances` to confirm what is left.")
