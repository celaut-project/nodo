"""Faults that a third party can check from signed messages alone (#652).

A ``FaultEvidence`` holds the full descriptor of its reason and ``Signed`` messages that
one node, the *accused*, signed: pages of balance statements and execution receipts. The
accused is the signer of these messages. :func:`check` tells whether they prove the fault that they name. It
needs only the public key of the accused: no database, no mark, no clock of this node and
nothing that only the reporter knows. So a node can believe the evidence of a node that it
does not trust at all, and a reporter attaches evidence only when :func:`check` proves the
fault from it (:func:`attach`).

What each reason needs:

* ``statement_inconsistent``: one statement whose chain does not hold in the page itself
  (``statement_check.verify_chain`` from no mark), or two statements of one account that
  disagree: a seq with two hashes, or a head that went back.
* ``killed_with_mu``: one statement with a ``stop`` row that keeps MU of an orphan
  (:func:`killed_with_mu`, the rule of ``balance_statement._judge_stop``).
* ``statement_contradicts_receipt``: statements of one account and receipts of the
  descendant ``TunnelRequest`` of that account that do not agree. Only three findings of
  ``receipt_statement.check`` count: ``start_amount``, ``session_total`` and
  ``session_below_checkpoint``. A session is judged only when the pages are complete for
  it (:func:`_session_is_complete`). A receipt that is not a start receipt or a tunnel
  checkpoint (an Observe checkpoint) gives no fault.
* ``maintenance_overcharged``, ``instance_hibernated_unannounced``,
  ``instance_stopped_unannounced``: the page with movement 1 of the account, the ``start``
  that holds the quote of the accused (``detail.quote``), and the page with the charges.
  The charges are judged after the first movement of their page: that movement is the
  mark, so no time before it counts.
"""
from __future__ import annotations
import functools
from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Sequence

from protos import celaut_pb2
from src.database import ledger
from src.identity import execution_receipt, statement_signature
from src.manager import closing_check, statement_check
from src.reputation_system.reasons import Reason
from src.utils.integer_text import integer_of, shown
from src.utils.formal_parts import parts_of

# What a fault costs the accused, as when this node sees it itself.
PENALTIES: Dict[str, int] = {
    Reason.STATEMENT_INCONSISTENT: statement_check.STATEMENT_PENALTY,
    Reason.KILLED_WITH_MU: statement_check.STATEMENT_PENALTY,
    Reason.STATEMENT_CONTRADICTS_RECEIPT: statement_check.STATEMENT_PENALTY,
    Reason.MAINTENANCE_OVERCHARGED: statement_check.STATEMENT_PENALTY,
    Reason.INSTANCE_HIBERNATED_UNANNOUNCED: closing_check.HIBERNATED_UNANNOUNCED_PENALTY,
    Reason.INSTANCE_STOPPED_UNANNOUNCED: closing_check.STOPPED_UNANNOUNCED_PENALTY,
}
PROVABLE = frozenset(PENALTIES)

# What "the same fault" is, for the dedup of a received fault. A third party cuts the pages
# of the evidence as it likes, so a key must not depend on the cut. Two kinds of reason:
#
# * One fault is one movement of the account: ``killed_with_mu`` (the ``stop`` row),
#   ``instance_hibernated_unannounced`` and ``instance_stopped_unannounced`` (the row that
#   changed the instance). That row has one seq in the chain, in any cut that holds it.
#   The key is the accused, the reason, the account and that seq.
# * One fault is the account: ``maintenance_overcharged`` (the seq is the first period of the
#   last page), ``statement_inconsistent`` (the seq is the first row that differs, or the
#   later head) and ``statement_contradicts_receipt`` (the seq is the last row of the
#   session that the last page shows). Their seq moves with the cut. The key is the
#   accused, the reason and the account, with seq 0. The own path does the same for an
#   overcharge (``per_account`` in ``statement_check.penalise_once``). For the two others
#   the own path scores a movement. A fault of this node with a movement is the same
#   fault as a received one. A fault of a window that shows a movement (period >= 0)
#   is also the same fault. A refused read, a read with no statement and the clock
#   fault (a refusal, period < 0) are another fault.
#
# This is the design. Two different faults of one account for an account-level reason
# count once when they are received. A received tombstone also blocks a later, different
# fault of the same account and reason on the own path, with evidence or with none.
ACCOUNT_LEVEL = frozenset((
    Reason.MAINTENANCE_OVERCHARGED,
    Reason.STATEMENT_INCONSISTENT,
    Reason.STATEMENT_CONTRADICTS_RECEIPT,
))

# The most statements and receipts that one evidence may hold. More is refused, not cut.
MAX_STATEMENTS = 4
MAX_RECEIPTS = 16

# The reasons of a ``stop`` row of an instance that could not pay its next tick.
OUT_OF_BALANCE = frozenset(("out_of_balance", "hibernated_out_of_balance"))
# A ``detail.tick`` above this many times the largest maintenance row is not believed.
MAX_TICK_FACTOR = 10


@dataclass(frozen=True)
class Proven:
    """A fault that the evidence proves: the account of the statements, by
    ``account_ref``, and the seq of the movement where the fault shows."""
    reason: str
    accused: str
    account_ref: str
    seq: int
    problem: str

    @property
    def penalty(self) -> int:
        return PENALTIES[self.reason]

    @property
    def key_seq(self) -> int:
        """The seq in the key of the fault: see :data:`ACCOUNT_LEVEL`."""
        return key_seq_of(self.reason, self.seq)


def key_seq_of(reason: str, seq: int) -> int:
    """The seq in the key of a fault of ``reason`` at movement ``seq``. The key of a fault
    of an account-level reason (:data:`ACCOUNT_LEVEL`) has no seq: it is 0. So two
    different faults of one account for such a reason are one fault, for a received
    fault and for a fault that this node found. A received fault of such a reason also
    blocks a later, different fault of the same account and reason on the own path."""
    return 0 if reason in ACCOUNT_LEVEL else int(seq)


def killed_with_mu(rows: Sequence) -> List[tuple]:
    """The ``stop`` rows in ``rows`` that keep MU of an orphan, as ``(seq, problem)``.

    The rule of #631: a ``stop`` row with ``detail.leftover`` above 0 whose row before it
    is a ``refund`` with ``detail.lost = father_gone``. The reason of the row does not
    matter, but for ``out_of_balance`` with less MU left than the tick that the instance
    could not pay (``detail.tick``, or the largest maintenance row when the row has none,
    and never more than ``MAX_TICK_FACTOR`` times it).
    """
    lost = {row.seq for row in rows
            if row.kind == ledger.REFUND and row.amount < 0
            and row.detail.get("lost") == "father_gone"}
    period = max((-row.amount for row in rows
                  if row.kind == ledger.MAINTENANCE and row.amount < 0), default=0)
    found = []
    for row in rows:
        if row.kind != ledger.STOP or (row.seq - 1) not in lost:
            continue
        leftover = integer_of(row.detail.get("leftover")) or 0
        reason = str(row.detail.get("reason", ""))
        if leftover <= 0:
            continue
        if reason in OUT_OF_BALANCE:
            tick = (integer_of(row.detail.get("tick")) or 0) if "tick" in row.detail else None
            if tick is None:
                tick = period
            elif period:
                tick = min(tick, period * MAX_TICK_FACTOR)
            if not tick or leftover < tick:
                continue
        found.append((row.seq, f"stop row {row.seq} ({reason}) with {shown(leftover)} MU left "
                               f"and the father gone"))
    return found


def _numbers_unreadable(statement: celaut_pb2.BalanceStatement) -> bool:
    """True when an amount, a ``balance_after`` or the balance of the page is not an
    integer, by the one rule of ``integer_text`` (the key ``common`` of
    ``fault_reasons/statement-inconsistent``)."""
    return statement_check.unreadable_numbers(statement)


def _chain_problem(statement: celaut_pb2.BalanceStatement) -> Optional[tuple]:
    """``(seq, problem)`` when the page does not hold together by itself, else None."""
    chain = statement_check.verify_chain(
        statement, statement_check.NO_MARK, now=statement.ts, from_seq=statement.from_seq)
    if chain.rows is None and not chain.clock and not chain.unreadable:
        return chain.fault_seq or 0, chain.problem
    return None


def _hashes(statement: celaut_pb2.BalanceStatement) -> Dict[int, str]:
    """The hash of each seq that the page shows: of its movements, of the head, and of
    the movement before each movement (its ``prev_hash``)."""
    hashes = {}
    rows = statement_check.rows_of(statement)
    for row in rows:
        if row.seq > 1:
            hashes.setdefault(int(row.seq) - 1, row.prev)
    for row in rows:
        hashes[row.seq] = row.hash
    if statement.head_seq:
        hashes.setdefault(int(statement.head_seq), ledger.hex_of(statement.head_hash))
    return hashes


def _equivocation(first: celaut_pb2.BalanceStatement,
                  second: celaut_pb2.BalanceStatement) -> Optional[tuple]:
    """``(seq, problem)`` when two pages of one account disagree."""
    a, b = _hashes(first), _hashes(second)
    for seq in sorted(set(a) & set(b)):
        if a[seq] != b[seq]:
            return seq, f"movement {seq} has two hashes: {a[seq][:12]} and {b[seq][:12]}"
    early, late = sorted((first, second), key=lambda s: s.ts)
    if late.head_seq == 0 and not late.movements:
        # An account that retention deleted whole (``prune_balance_movements``) is answered
        # with head 0 and no movements. That is not a head that went back, as
        # ``balance_statement.head_conflict`` says too.
        return None
    if late.ts > early.ts and late.head_seq < early.head_seq:
        return int(late.head_seq), (f"the head went back from movement {early.head_seq} "
                                    f"to {late.head_seq}")
    return None


def _rows(statements: Iterable[celaut_pb2.BalanceStatement]) -> List:
    """The rows of the pages, once each, in the order of their seqs."""
    by_seq = {}
    for statement in statements:
        for row in statement_check.rows_of(statement):
            by_seq.setdefault(row.seq, row)
    return [by_seq[seq] for seq in sorted(by_seq)]


def _quote_and_charges(statements: Sequence[celaut_pb2.BalanceStatement]):
    """``(quote_row, charges)``: the quote of the ``start`` movement as row columns, and
    the rows of the last page after its first movement. None when it cannot be read."""
    rows = _rows(statements)
    start = next((row for row in rows if row.seq == 1), None)
    quote_row = None if start is None else statement_check.signed_quote_row(start)
    if quote_row is None:
        return None
    last = statement_check.rows_of(statements[-1])
    if len(last) < 2:
        return None
    return quote_row, last


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _strict_quote_row(row: dict, reason: str) -> Optional[dict]:
    """The quote columns as the contract reads them, or None when a figure has the wrong
    JSON type. The node reads a quote loosely (a text or a float is turned into an
    integer). A proof needs the types that the descriptor says: a reader that follows
    the descriptor finds the same fault. ``volatility_period_seconds`` is read as 0 when
    it is not an integer, as the descriptor says."""
    row = dict(row)
    def integers(*keys) -> bool:
        return all(row.get(k) is None or _is_int(row[k]) for k in keys)
    if reason == Reason.MAINTENANCE_OVERCHARGED:
        if row.get("quote_price_bounded") is not True:
            return None
        if not integers("quote_max_maintenance_cost", "quote_init_maintenance_cost",
                        "quote_maintenance_seconds_loop", *(
                            f"peer_base_{k}" for k in statement_check._SHAPE_KEYS)):
            return None
        if not _is_int(row.get("quote_volatility_period_seconds")):
            row["quote_volatility_period_seconds"] = 0
        volatility = row.get("quote_price_volatility")
        if isinstance(volatility, bool) or not isinstance(volatility, (int, float)):
            # A number is a JSON number. A text or a boolean is v = 0, as the descriptor says.
            row["quote_price_volatility"] = None
        return row
    on_close = row.get("quote_on_close")
    if not isinstance(on_close, str) or not integers("quote_closes_at"):
        return None
    return row


def _prove(reason: str, receipts: Sequence[celaut_pb2.Signed], accused: str,
           statements: Sequence[celaut_pb2.BalanceStatement]) -> Optional[tuple]:
    """``(seq, problem)`` when the checked pages prove ``reason``."""
    if reason == Reason.STATEMENT_INCONSISTENT:
        if len(statements) == 1:
            if _numbers_unreadable(statements[0]):
                return None
            return _chain_problem(statements[0])
        if len(statements) == 2:
            if any(_numbers_unreadable(statement) for statement in statements):
                return None
            return _equivocation(statements[0], statements[1])
        return None
    if any(_numbers_unreadable(statement) or _chain_problem(statement)
           for statement in statements):
        # A page that does not hold together proves an inconsistency, not this reason.
        return None
    if reason == Reason.KILLED_WITH_MU:
        found = killed_with_mu(_rows(statements))
        return found[0] if found else None
    if reason == Reason.STATEMENT_CONTRADICTS_RECEIPT:
        return _contradiction(receipts, accused, statements)
    found = _quote_and_charges(statements)
    if found is None:
        return None
    quote_row, charges = found
    quote_row = _strict_quote_row(quote_row, reason)
    if quote_row is None:
        return None
    if reason == Reason.MAINTENANCE_OVERCHARGED:
        return statement_check.maintenance_overcharge(
            charges[1:], statement_check.MaintenanceQuote.of_row(quote_row), charges[0].ts)
    if reason in (Reason.INSTANCE_HIBERNATED_UNANNOUNCED, Reason.INSTANCE_STOPPED_UNANNOUNCED):
        faults = closing_check.judge(charges, quote_row.get("quote_on_close"),
                                     quote_row.get("quote_closes_at"))
        fault = next((f for f in faults if f.reason == reason), None)
        return None if fault is None else (fault.seq, fault.problem)
    return None


def _session_is_complete(group, rows, statements) -> bool:
    """True when the pages show every movement of the session that exists at the time of
    its last receipt, so that a total of the rows can be compared with that receipt.

    The session needs an opening charge among the rows. The last page (the one with the
    largest ts) must be at or after the ts of every receipt of the session, and must end
    with its own head. The rows must have no gap from the opening charge to that head, and
    none above it. A page that is older than a receipt, or pages with a gap, do not show
    what the accused charged, so they prove nothing.
    """
    from src.identity import receipt_statement

    name, session = group[0].execution_name, group[0].session
    opening = [row.seq for row in rows
               if row.kind == receipt_statement.TUNNEL
               and row.detail.get("execution_name") == name
               and row.detail.get("session") == session
               and "open" in row.detail and "close" not in row.detail]
    if not opening or not rows:
        return False
    last = statements[0]
    for statement in statements:
        if statement.ts >= last.ts:
            last = statement
    page = statement_check.rows_of(last)
    if last.ts < max(r.ts for r in group) or not page or not last.head_seq \
            or page[-1].seq != last.head_seq:
        return False
    seqs = {row.seq for row in rows}
    return max(seqs) == last.head_seq \
        and all(seq in seqs for seq in range(min(opening), int(last.head_seq) + 1))


def _contradiction(receipts, accused, statements) -> Optional[tuple]:
    from src.identity import receipt_statement

    if not receipts:
        return None
    instance_ref = ledger.hex_of(statements[0].instance_ref)
    if not instance_ref:
        return None
    # Each receipt must be valid, name the execution of the same account, and be a start
    # receipt or a tunnel checkpoint, so that no other receipt can make a finding.
    groups: Dict[str, List] = {}
    for receipt in receipts:
        if execution_receipt.problems(receipt, peer_id=accused, instance_ref=instance_ref):
            return None
        view = execution_receipt.read(receipt)
        if view is None:
            return None
        if view.kind == execution_receipt.KIND_START:
            continue
        if view.plane != execution_receipt.PLANE_TUNNEL:
            return None
        groups.setdefault(view.session, []).append(view)
    rows = _rows(statements)
    report = receipt_statement.check(list(receipts), rows, peer_id=accused)
    # Only the findings that the descriptor of the reason names are a proof.
    for finding in report["findings"]:
        kind = finding["kind"]
        if kind == receipt_statement.START_AMOUNT:
            return int(finding["seq"]), f"{kind}: {finding['detail']}"
        if kind in (receipt_statement.SESSION_TOTAL,
                    receipt_statement.SESSION_BELOW_CHECKPOINT) \
                and _session_is_complete(groups[finding["session"]], rows, statements):
            return int(finding["seq"]), f"{kind}: {finding['detail']}"
    return None


# The descriptors of the reasons, in ``contract/descriptors/fault_reasons/``. There is one
# file for each reason that this module proves. A reader knows a reason by its formal.
_REASONS_DIR = "fault_reasons"


def reason_descriptor(reason: str) -> celaut_pb2.Descriptor:
    """``FaultEvidence.reason`` for ``reason`` (a ``Reason``)."""
    from src.utils import descriptor_file
    return descriptor_file.load_message(
        f"{_REASONS_DIR}/{reason.replace('_', '-')}.descriptor")


def has_reason_file(reason: str) -> bool:
    """True if ``reason`` has a descriptor file. A reason with a file, but not in
    ``PROVABLE``, has no proof: its report has no evidence."""
    from src.utils import descriptor_file
    try:
        descriptor_file.load_message(
            f"{_REASONS_DIR}/{reason.replace('_', '-')}.descriptor")
    except Exception:
        return False
    return True


@functools.lru_cache(maxsize=None)
def _known_reason(reason: str) -> celaut_pb2.Descriptor:
    """The descriptor of ``reason``, for reading only (do not change it)."""
    return reason_descriptor(reason)


def reason_of(descriptor: celaut_pb2.Descriptor, bibliography=None) -> str:
    """The ``Reason`` of ``FaultEvidence.reason``, or "" when this node does not know it.
    The reader compares the formal by structure (``descriptor_file.equal``): a descriptor
    with another formal, or with none, is a reason that this node does not know.

    ``bibliography`` is the bibliography of the artifact that holds the descriptor (the
    ``Signed`` of the proof). ``None`` says that the descriptor is in catalog form, as this
    node builds it. A bibliography that breaks a rule gives "".
    """
    from src.utils import descriptor_file
    from src.utils.formal_parts import FormalPartsError

    if not len(parts_of(descriptor)):
        return ""
    for reason in PROVABLE:
        try:
            if descriptor_file.equal(_known_reason(reason), None, descriptor, bibliography):
                return reason
        except FormalPartsError:
            return ""
    return ""


def _split(evidence: celaut_pb2.FaultEvidence):
    """``(accused, statements, receipts)`` of the evidence, or None.

    Each ``Signed`` must verify, and all must have the same signer: the accused. A
    ``Signed`` whose context is the schema of ``BalanceStatement`` is a page; any other
    is a receipt (``execution_receipt.problems`` checks it)."""
    from src.identity import schemas, signed as signed_mod

    accused, statements, receipts = None, [], []
    for item in evidence.evidence:
        if not signed_mod.verify(item):
            return None
        signer = signed_mod.signer_hex(item)
        if accused is None:
            accused = signer
        elif signer != accused:
            return None
        body = celaut_pb2.Signed.Body.FromString(item.body)
        if schemas.is_schema_of(body.context, celaut_pb2.BalanceStatement.DESCRIPTOR.full_name,
                                body.bibliography):
            # The kinds of the movements are in catalog form from here on: their references
            # index the bibliography of this Signed, which the later code does not know.
            statements.append(ledger.to_catalog_form(
                celaut_pb2.BalanceStatement.FromString(body.content), list(body.bibliography)))
        else:
            receipts.append(item)
    return accused, statements, receipts


def accused_of(evidence: celaut_pb2.FaultEvidence) -> str:
    """The signer of the first message of the evidence, with no check. "" when none."""
    from src.identity import signed as signed_mod
    for item in evidence.evidence:
        return signed_mod.signer_hex(item) or ""
    return ""


def check(evidence: celaut_pb2.FaultEvidence, bibliography=None) -> Optional[Proven]:
    """The fault that ``evidence`` proves against the signer of its messages, or None.

    ``bibliography`` is the bibliography of the artifact that holds the evidence, for the
    reason (:func:`reason_of`). ``None`` says that the reason is in catalog form.

    Every statement and every receipt must be signed by one key, the accused, and all
    the statements must be of one account. A relayed statement is refused. Never raises.
    """
    try:
        reason = reason_of(evidence.reason, bibliography)
        if reason not in PROVABLE:
            return None
        split = _split(evidence)
        if split is None:
            return None
        accused, statements, receipts = split
        if not accused or not statements or len(statements) > MAX_STATEMENTS \
                or len(receipts) > MAX_RECEIPTS:
            return None
        account_ref = ledger.hex_of(statements[0].account_ref)
        if not account_ref or any(ledger.hex_of(s.account_ref) != account_ref
                                  for s in statements):
            return None
        if any(s.instance_ref != statements[0].instance_ref for s in statements):
            return None
        if any(s.relayed for s in statements):
            # A relayed page holds the rows of a descendant, signed again by the node that
            # relays them (``balance_statement._relay``). Its signature says that the relayer
            # passed the rows on, not that it wrote them, so it proves nothing against the
            # relayer, and the node that wrote the rows signed none of it. The reporter keeps
            # the local penalty, without evidence.
            return None
        statements.sort(key=lambda s: (s.from_seq, s.ts))
        found = _prove(reason, receipts, accused, statements)
        if found is None:
            return None
        seq, problem = found
        return Proven(reason, accused, account_ref, int(seq), str(problem))
    except Exception:
        return None


def evidence_of(reason: str, accused: str,
                statements: Iterable[Optional[celaut_pb2.BalanceStatement]],
                receipts: Iterable[celaut_pb2.Signed] = ()) -> celaut_pb2.FaultEvidence:
    """A ``FaultEvidence`` of these messages, in their ``Signed``. A statement that is
    None, or whose ``Signed`` this node does not have, is left out. ``accused`` is the
    signer that the reporter expects; :func:`check` reads it from the messages."""
    pages = [statement_signature.signed_of(s) for s in statements if s is not None]
    return celaut_pb2.FaultEvidence(
        reason=reason_descriptor(reason),
        evidence=[p for p in pages if p is not None] + list(receipts))


def attach(evidence: celaut_pb2.FaultEvidence) -> Optional[celaut_pb2.FaultEvidence]:
    """``evidence`` when :func:`check` proves its fault from it, else None.

    The reporter judged with what it knows (a mark, its clock), and the evidence alone may
    not show the same thing. Evidence that the receiver cannot check is never sent.
    """
    return evidence if check(evidence) is not None else None


def digest(evidence: celaut_pb2.FaultEvidence) -> str:
    """Blake2b-256 hex of the canonical encoding of the evidence. The signed messages are
    bytes that do not change, so two copies of the same evidence have the same digest."""
    import hashlib
    return hashlib.blake2b(evidence.SerializeToString(deterministic=True),
                           digest_size=32).hexdigest()
