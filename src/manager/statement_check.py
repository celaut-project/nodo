"""Checking a peer from its signed statements (#570).

A balance cannot tell a wrong charge from a legitimate one: it is the sum of every
movement, and many movements move it. A statement is a chain of movements that the peer
signed, and this node reads the statement of its own account on a peer, and of each child
that it delegated there.

Of its own account it checks two things:

1. It continues the mark (``verify_chain``): the mark is the last movement that this node
   checked, and each new movement hangs from the hash of the one before it, adds to the
   balance, and ends in the head that the peer signed. A peer that shows other movements
   than it showed before cannot keep the chain.
2. Nothing takes MU from it that this node did not cause: the start of its own children
   (each one carries a reference of this node, #578), their top-ups up to what was sent,
   and the statements that it asked for.

Of a child it checks the chain, and the maintenance that the peer charges it against the
quote that the peer gave for it (``maintenance_overcharge``, #567). The other charges of
the child are the business of whoever runs it. This node charges its father its own price,
and what the movements say the child consumed is the cost of the delegation
(``consumption``).

A peer whose statement does not continue the chain, that charges our account what this
node did not cause, or that charges a child more maintenance than it quoted, loses
``STATEMENT_PENALTY``: the same as a service that does not hash to its id, because in
every case the peer signed something false about money, or broke a price that it signed.

The functions here are pure unless they say otherwise; ``maintain`` and
``delegate_execution`` read the statements and act on what these return.
"""
import json
import math
import time
from dataclasses import dataclass, field, replace
from fractions import Fraction
from typing import Callable, Dict, Iterable, List, Mapping, Optional, Tuple

import grpc

from protos import celaut_pb2
from src.database import ledger
from src.reputation_system.reasons import Reason
from src.utils import logger as log, start_ref as start_refs
from src.utils.cost_functions import price_bound
from src.utils.config import ConfigManager
from src.utils.integer_text import integer_of, shown
from src.utils.short_key import short_key

env_manager = ConfigManager()

STATEMENT_PENALTY = -1000

# Room for the clocks: a ts is whole seconds, and a tick may come a moment early.
CLOCK_SLACK_SECONDS = 2

# How far the clock of a peer may be from this node's: a statement dated further away is
# not valid, so a peer cannot choose the time that its own movements are judged at.
CLOCK_SKEW_SECONDS = 120

# A fault that shows no movement is scored at most once in this window (seconds). The
# window starts when the fault is scored, so it does not depend on the date in UTC.
FAULT_WINDOW_SECONDS = 86400

# The seq that a statement dated far from our clock is scored at: it shows no movement.
CLOCK_FAULT_SEQ = -1
@dataclass(frozen=True)
class Row:
    seq: int
    ts: int
    amount: int
    balance_after: int
    kind: str
    ref: str
    detail: Mapping = field(default_factory=dict)
    hash: str = ""
    prev: str = ""


@dataclass(frozen=True)
class Mark:
    """Where this node has checked an account up to.

    ``seq`` and ``hash`` are the last movement that was checked, and ``balance`` the
    balance after it. ``ts`` is a time, on the clock of the peer, before which no
    movement after ``seq`` was written: the ``ts`` of that movement, or the ``ts`` of
    the statement that showed it to be the head. ``seq`` None: nothing checked yet.
    """
    seq: Optional[int]
    hash: str
    balance: int
    ts: Optional[int] = None

    @staticmethod
    def new_account(account: str, ts: int) -> "Mark":
        """The mark of an account that was just created: before its movement 1."""
        return Mark(0, ledger.genesis_hash(account), 0, int(ts))


NO_MARK = Mark(None, "", 0)


def resource_keys() -> Dict[str, str]:
    """The key of each resource in the value of a ``maintenance`` movement: the id
    ``<type>:<digest>`` of the formal of the resource (``balance_movements/maintenance``)."""
    from src.utils import descriptor_file, quantities
    return {name: descriptor_file.file_id(quantities._RESOURCE_FILES[name])
            for name in ("cpu", "memory", "disk")}


def tick_detail(sys_req, seconds: int) -> dict:
    """The cause of a maintenance period: what it was priced for, and for how long.

    One key for each resource, the id of its formal (#746): the memory and the disk in
    bytes, the cpu in thousandths of a core. A cpu that is not a whole number of them
    raises ``ValueError``: the writers of the resources keep it whole (``quantities.whole_cpu``).
    """
    from src.utils import quantities
    keys = resource_keys()
    cpu = quantities.cpu_millis_exact(sys_req["cpu_quota"] or 0, sys_req["cpu_period"] or 0)
    if cpu is None:
        raise ValueError(
            f"cpu_quota {sys_req['cpu_quota']} over cpu_period {sys_req['cpu_period']} is not a "
            "whole number of thousandths of a core: a maintenance movement cannot say it.")
    return {
        "seconds": int(seconds),
        keys["cpu"]: cpu,
        keys["memory"]: int(sys_req["mem_limit"] or 0),
        keys["disk"]: int(sys_req["disk_space"] or 0),
    }


def maintenance_shape(detail: Mapping) -> Dict[str, Optional[int]]:
    """The resources of the value of a ``maintenance`` movement, as the four keys of the
    local shape (``mem_limit``, ``disk_space``, ``cpu_period``, ``cpu_quota``). A key
    that is absent or is not an integer is None.

    The value has the ids of the resources (``tick_detail``, #746). A value that a node
    signed before has the four keys of the shape: it is read as it is.
    """
    keys = resource_keys()
    if not any(key in detail for key in keys.values()):
        return {key: integer_of(detail.get(key)) for key in _SHAPE_KEYS}
    from src.utils.quantities import CPU_PERIOD_US
    cpu = integer_of(detail.get(keys["cpu"]))
    return {
        "mem_limit": integer_of(detail.get(keys["memory"])),
        "disk_space": integer_of(detail.get(keys["disk"])),
        "cpu_period": None if cpu is None else CPU_PERIOD_US,
        "cpu_quota": None if cpu is None else cpu * (CPU_PERIOD_US // 1000),
    }


def charges_no_memory(detail: Mapping) -> bool:
    """Whether the value of a ``maintenance`` movement charges no memory: its memory is
    the text 0 (a hibernated instance). Both forms of ``maintenance_shape``."""
    keys = resource_keys()
    memory = keys["memory"] if any(key in detail for key in keys.values()) else "mem_limit"
    return str(detail.get(memory, "")) == "0"


def _detail(text: str) -> Mapping:
    try:
        parsed = json.loads(text) if text else {}
    except ValueError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _row_of(m: celaut_pb2.BalanceMovement) -> Row:
    # A kind that this node does not know reads as "": the movement is kept, and its
    # chain, seq and amount are checked (BalanceMovement.kind).
    kind, detail = ledger.kind_of(m.kind)
    return Row(seq=int(m.seq), ts=int(m.ts), amount=number_of(m.amount),
               balance_after=number_of(m.balance_after), kind=kind,
               ref=ledger.hex_of(m.instance_ref), detail=detail, hash=_hash_of(m),
               prev=ledger.hex_of(m.prev_hash))


def number_of(amount) -> int:
    """The integer of an ``Amount`` of a page, by the one rule of ``integer_text``.
    Raises ``ValueError`` for a text that is not an integer."""
    value = integer_of(amount.n, signed=True)
    if value is None:
        raise ValueError("the text of an amount is not an integer")
    return value


def unreadable_numbers(statement: celaut_pb2.BalanceStatement) -> bool:
    """True when the ``Amount`` or the ``balance_after`` of a movement, or the balance of
    the page, is not an integer under the rule of ``integer_text`` (a sign is allowed
    for these three). The contract reads no fault from such a page, in any order of the
    movements, so this test comes before every rule of the chain."""
    texts = [m.amount.n for m in statement.movements]
    texts += [m.balance_after.n for m in statement.movements]
    texts.append(statement.balance.n)
    return any(integer_of(text, signed=True) is None for text in texts)


def rows_of(statement: celaut_pb2.BalanceStatement) -> List[Row]:
    return [_row_of(m) for m in statement.movements]


def _hash_of(movement: celaut_pb2.BalanceMovement) -> str:
    return ledger.message_hash(movement)


@dataclass(frozen=True)
class Chain:
    """What ``verify_chain`` found in a statement.

    ``rows`` are the movements after the mark that were checked, in order: None when the
    statement is not valid, and ``problem`` says why and ``fault_seq`` where. ``more``:
    the node holds movements after the last one, which the next read asks for. ``gap``:
    the statement starts after movements that the node had deleted, which its
    retention excuses (the movements between are not checkable). ``clock``: the
    statement is refused because it is dated far from our clock. That shows no
    movement, and the clock that is wrong can be ours. ``unreadable``: an amount of the
    statement is not an integer (:func:`unreadable_numbers`). The contract finds no fault
    in such a statement, so nothing scores it.
    """
    rows: Optional[List[Row]]
    problem: Optional[str] = None
    fault_seq: Optional[int] = None
    more: bool = False
    gap: bool = False
    clock: bool = False
    unreadable: bool = False

    @property
    def reaches_head(self) -> bool:
        return self.rows is not None and not self.more


def verify_chain(statement: celaut_pb2.BalanceStatement, mark: Mark, *, now: float,
                 from_seq: int) -> Chain:
    """The movements after ``mark``, if the statement is a valid continuation of it.

    ``from_seq`` is what the read asked for (``mark.seq + 1``, or 1 with no mark). The
    signature is checked elsewhere (``balance_statement.fetch``); this checks the
    content, and a node that fails it signed something false:

    1. The head is not behind the mark, is the mark when nothing came after it, and is
       dated near the clock of this node (else ``clock`` is True).
    2. The movements are consecutive, each one hangs from the hash of the one before and
       adds to the balance, and none is dated after the statement. A movement can be
       dated before the one before it, or before the mark. That is not a fault, because
       the clock of an honest peer can step back. Its date in ``rows`` is the date before
       it, so a window or a price never uses a date that goes back.
    3. The first movement of an account hangs from its genesis.
    4. When the last movement is the head, it is the head: its hash and its balance.
    5. The first movement joins the mark: the next seq, hanging from its hash. When it
       does not, the movements between were deleted by the retention of the node, and
       that is excused only when the mark is older than the retention. The node returns
       from ``from_seq``, or from the first movement it holds if that is later, and
       never skips some of what it holds.
    """
    if unreadable_numbers(statement):
        return Chain(None, "an amount is not an integer", unreadable=True)
    rows = rows_of(statement)
    balance = number_of(statement.balance)
    first = from_seq

    def invalid(problem, seq):
        return Chain(None, problem, seq)

    if abs(statement.ts - now) > CLOCK_SKEW_SECONDS:
        return Chain(None, f"the statement is dated {statement.ts}, and it is {int(now)}",
                     CLOCK_FAULT_SEQ, clock=True)
    if mark.seq is not None and statement.head_seq < mark.seq:
        return invalid(f"the head went back from movement {mark.seq} to {statement.head_seq}",
                       mark.seq)

    for previous, row in zip(rows, rows[1:]):
        if row.seq != previous.seq + 1:
            return invalid(f"movements {previous.seq + 1} to {row.seq - 1} are missing", row.seq)
    previous_hash, previous_row = None, None
    for row in rows:
        if previous_row is not None:
            if row.prev != previous_hash:
                return invalid(f"movement {row.seq} does not hang from movement {previous_row.seq}", row.seq)
            if previous_row.balance_after + row.amount != row.balance_after:
                return invalid(f"movement {row.seq} does not add up", row.seq)
        if row.ts > statement.ts:
            return invalid(f"movement {row.seq} is dated after the statement", row.seq)
        previous_hash, previous_row = row.hash, row

    gap = False
    if rows:
        head = rows[0]
        if head.seq == 1:
            genesis = ledger.genesis_hash_of_ref(ledger.hex_of(statement.account_ref))
            if head.prev != genesis:
                return invalid("the first movement does not hang from the genesis of the account", 1)
            if head.amount != head.balance_after:
                return invalid("the first movement does not start from 0", 1)
        expected_first = max(first, statement.oldest_seq)
        if head.seq != expected_first:
            return invalid(f"movements {expected_first} to {head.seq - 1} are held and not shown",
                           head.seq)
        if mark.seq is not None:
            if head.seq <= mark.seq:
                return invalid(f"movement {head.seq} was not asked for", head.seq)
            if head.seq == mark.seq + 1:
                if head.prev != mark.hash:
                    return invalid(
                        f"movement {mark.seq} is not the movement that it was", head.seq)
                if mark.balance + head.amount != head.balance_after:
                    return invalid(
                        f"movement {head.seq} does not add up from movement {mark.seq}", head.seq)
            else:
                retention = max(int(statement.retention_days), ledger.min_peer_retention_days())
                if mark.ts is not None and mark.ts >= now - retention * 86400 - CLOCK_SKEW_SECONDS:
                    return invalid(
                        f"movements {mark.seq + 1} to {head.seq - 1} were deleted before "
                        f"{retention} days", mark.seq + 1)
                gap = True
        elif head.seq > 1:
            gap = True
    if rows and rows[-1].seq == statement.head_seq:
        if rows[-1].hash != ledger.hex_of(statement.head_hash):
            return invalid("the hash of the last movement is not the head", rows[-1].seq)
        if rows[-1].balance_after != balance:
            return invalid("the balance is not the balance after the last movement", rows[-1].seq)
    elif not rows:
        if statement.head_seq == 0:
            if balance != 0 or ledger.hex_of(statement.head_hash) != \
                    ledger.genesis_hash_of_ref(ledger.hex_of(statement.account_ref)):
                return invalid("an account with no movement holds a balance", 0)
        elif mark.seq is not None and statement.head_seq == mark.seq:
            if ledger.hex_of(statement.head_hash) != mark.hash or balance != mark.balance:
                return invalid(f"movement {mark.seq} is not the movement that it was", mark.seq)
    elif rows[-1].seq > statement.head_seq:
        return invalid("a movement is after the head", rows[-1].seq)
    more = statement.head_seq > (rows[-1].seq if rows else (mark.seq or 0))
    return Chain(_dates_forward(rows, mark), None, None, more=more, gap=gap)


def _dates_forward(rows: List[Row], mark: Mark) -> List[Row]:
    """``rows`` with each date at least the date before it, and the date of the mark."""
    out, last = [], mark.ts if mark.seq is not None else None
    for row in rows:
        if last is not None and row.ts < last:
            row = replace(row, ts=last)
        out.append(row)
        last = row.ts
    return out


def mark_after(chain: Chain, statement: celaut_pb2.BalanceStatement, mark: Mark) -> Mark:
    """The mark once ``chain`` was accepted: at its last movement, or still at ``mark``.
    Its date does not go back."""
    if chain.rows:
        last = chain.rows[-1]
        return Mark(last.seq, last.hash, last.balance_after,
                    max(statement.ts, last.ts) if chain.reaches_head else last.ts)
    if mark.seq is not None and not chain.more:
        return Mark(mark.seq, mark.hash, mark.balance,
                    statement.ts if mark.ts is None else max(statement.ts, mark.ts))
    return mark


def anchor_at_head(statement: celaut_pb2.BalanceStatement) -> Mark:
    """A mark at the head of the account, from what the statement says of it.

    For a statement that cannot be checked from the mark: the movements up to the head
    cannot be, and asking for them again would only fail again.
    """
    # The balance of a page that is unreadable (``unreadable_numbers``) reads as 0: the
    # mark only has to move the next read to the head.
    balance = integer_of(statement.balance.n, signed=True)
    return Mark(int(statement.head_seq), ledger.hex_of(statement.head_hash),
                0 if balance is None else balance, int(statement.ts))


def advertised_rates(peer: Optional[celaut_pb2.Peer], bibliography=()) -> Dict[str, int]:
    """The rates in the ``Peer`` of a peer (``Peer.rates``). ``bibliography`` is the one of
    the ``Signed`` that holds it."""
    from src.utils.rates import rates_by_name

    if peer is None:
        return {}
    rates = {}
    for key, amount in rates_by_name(peer.rates, bibliography).items():
        try:
            rates[key] = int(amount.n)
        except (TypeError, ValueError):
            continue
    return rates


def stored_rates(peer_id: str) -> Dict[str, int]:
    """The rates in the last ``Peer`` that this node stored for ``peer_id``."""
    from src.database.sql_connection import SQLConnection

    from src.utils.peer_gossip import bibliography_of_advertisement, peer_of_advertisement

    blob = SQLConnection().get_peer_advertisement(peer_id=peer_id)
    peer = peer_of_advertisement(blob)
    if peer is None:
        return {}
    return advertised_rates(peer, bibliography_of_advertisement(blob))


def caused_by_father(row: Row) -> bool:
    """The child's side of a ModifyDeposit of its father: not consumption."""
    return (row.kind == ledger.TOP_UP and row.amount > 0) or \
        (row.kind == ledger.WITHDRAWAL and row.amount < 0)


def opens_account(row: Row) -> bool:
    """What opened the child's account: the amount it was started with, and the build
    that the peer took from it. Neither is consumption, and the build is what this node
    already paid at the start (``delegate_execution``)."""
    return row.kind in (ledger.START, ledger.BUILD)


def paid_in(row: Row) -> bool:
    """A payment on a ledger that the instance made for its own balance (#630). The MU
    came from the instance, not from its father, and they are not consumption."""
    return row.kind == ledger.DEPOSIT and row.amount > 0


def consumption(rows: Iterable[Row]) -> int:
    """What the child spent in ``rows``, in the MU of the peer: every movement but
    those of its father, those that opened its account and its own payments. Never
    below 0."""
    return max(0, -sum(row.amount for row in rows
                       if not caused_by_father(row) and not opens_account(row)
                       and not paid_in(row)))


def father_net(rows: Iterable[Row]) -> int:
    """The top-ups of the father in ``rows`` less its withdrawals, in the MU of the peer
    and signed as the child sees them: a top-up is positive."""
    return sum(row.amount for row in rows if caused_by_father(row))


_SHAPE_KEYS = ("mem_limit", "disk_space", "cpu_period", "cpu_quota")


def movement_shape(detail: Mapping) -> Dict[str, int]:
    """The four resource keys of the value of a movement as integers
    (``maintenance_shape``). A key that is absent or is not an integer (``integer_text``,
    no sign) is 0, as the formal of ``maintenance-overcharged`` says."""
    return {key: value or 0 for key, value in maintenance_shape(detail).items()}


def _vcpus(shape: Mapping) -> Fraction:
    period = int(shape.get("cpu_period") or 0) or 100_000
    quota = int(shape.get("cpu_quota") or 0)
    return Fraction(quota, period) if quota > 0 else Fraction(0)


def _within(shape: Mapping, limit: Mapping) -> bool:
    """``shape`` holds no more of any resource than ``limit``. ``shape`` and ``limit`` hold
    integers: read the value of a movement with ``movement_shape`` first."""
    return (int(shape.get("mem_limit") or 0) <= int(limit.get("mem_limit") or 0)
            and int(shape.get("disk_space") or 0) <= int(limit.get("disk_space") or 0)
            and _vcpus(shape) <= _vcpus(limit))


# The key of the quote in ``detail`` of a ``start`` movement (#652): the key ``quote`` of
# the formal of ``start`` (``balance_movements/start.descriptor``). ``ledger.kind_value``
# writes it as the formal gives it: one line, a JSON object with sorted keys, no space and
# only ASCII characters.
START_QUOTE_KEY = "quote"
# The keys of a quote in ``detail.quote``: those of ``peer_quotes.maintenance_terms``.
QUOTE_TERMS = ("init_maintenance_cost", "max_maintenance_cost", "maintenance_seconds_loop",
               "price_bounded", "price_volatility", "volatility_period_seconds",
               "on_close", "closes_at")


def start_quote_detail(terms: Optional[Mapping], base_shape: Optional[Mapping]) -> dict:
    """``detail`` of a ``start`` movement that holds the quote of the node for the
    instance (#652): ``{"quote": {...}}``, with the maintenance terms
    (``peer_quotes.maintenance_terms``) and the start shape that the node reserved
    (``base``). The statement signature covers it, so the node signs the quote and binds
    it to the account of the instance. Empty when there are no terms."""
    if not terms:
        return {}
    quote = {key: terms.get(key) for key in QUOTE_TERMS}
    if base_shape:
        quote["base"] = {key: int(base_shape.get(key) or 0) for key in _SHAPE_KEYS}
    return {START_QUOTE_KEY: quote}


def signed_quote_row(row: Row) -> Optional[dict]:
    """The quote in a ``start`` movement as the columns of a delegated row (``quote_*``,
    ``quote_launch_ts``, ``peer_base_*``), or None when the movement is not the first
    ``start`` of its account or holds no quote. ``MaintenanceQuote.of_row`` and
    ``closing_check.judge`` read these columns."""
    if row.kind != ledger.START or row.seq != 1:
        return None
    quote = row.detail.get(START_QUOTE_KEY)
    if isinstance(quote, str):
        # The value of a kind is lines key=value: the key quote of the formal of start
        # is one line, its JSON text with sorted keys (``ledger.kind_value``).
        quote = _detail(quote)
    if not isinstance(quote, Mapping):
        return None
    columns = {f"quote_{key}": quote.get(key) for key in QUOTE_TERMS}
    columns["quote_launch_ts"] = int(row.ts)
    base = quote.get("base")
    if isinstance(base, Mapping):
        for key in _SHAPE_KEYS:
            columns[f"peer_base_{key}"] = base.get(key)
    return columns


@dataclass(frozen=True)
class MaintenanceQuote:
    """The bound that the peer promised for the maintenance of a child, in its MU (#567,
    #636): ``init_mu`` for one period of ``seconds`` seconds at the start resources and
    ``max_mu`` at the most, times ``(1 + v)^k`` (``bound``), where ``k`` is the period
    since ``launch_ts``. ``base_shape`` is the start shape on the peer
    (``peer_base_*``): a charge for resources within it is held to ``init_mu``."""
    max_mu: int
    seconds: int
    bound: price_bound.PriceBound
    init_mu: int = 0
    launch_ts: Optional[int] = None
    base_shape: Optional[Mapping] = None

    @staticmethod
    def of_row(row: Mapping) -> Optional["MaintenanceQuote"]:
        """The quote on a delegated row (``quote_*``), or None when it promises nothing.

        None for a row with no quote, and for a quote with ``price_bounded`` false: the
        peer promised no limit, so no charge of it is an overcharge. None too for a quote
        with no period, or with no figure at all. The volatility and the period are read
        strictly (``price_bound.strict``)."""
        try:
            if not row.get("quote_price_bounded"):
                return None
            max_mu = int(row.get("quote_max_maintenance_cost") or 0)
            init_mu = int(row.get("quote_init_maintenance_cost") or 0)
            seconds = int(row.get("quote_maintenance_seconds_loop") or 0)
            # The date of the signed ``start`` movement when the peer signed its quote
            # there (#652), else the launch on the clock of this node.
            launch_ts = row.get("quote_launch_ts")
            if launch_ts is None:
                launch_ts = row.get("launched_ts")
            launch_ts = None if launch_ts is None else int(launch_ts)
        except (TypeError, ValueError):
            return None
        if seconds <= 0 or (max_mu <= 0 and init_mu <= 0):
            return None
        bound = price_bound.strict(row.get("quote_price_volatility"),
                                   row.get("quote_volatility_period_seconds"),
                                   source=f" in the quote of {row.get('peer_id')}")
        base = {key: row.get(f"peer_base_{key}") for key in _SHAPE_KEYS}
        base_shape = None if any(value is None for value in base.values()) else base
        return MaintenanceQuote(max(max_mu, 0), seconds, bound, max(init_mu, 0), launch_ts,
                                base_shape)

    @staticmethod
    def of_start(row: Row) -> Optional["MaintenanceQuote"]:
        """The quote that the peer signed in the ``start`` movement of the account
        (``detail.quote``, #652), or None when the movement has none. The launch is the
        date of that movement, and the start shape is the one that the peer signed."""
        return MaintenanceQuote.of_row(signed_quote_row(row) or {})

    def figure_for(self, detail: Mapping) -> Optional[int]:
        """The figure of one period for the resources of a ``maintenance`` movement:
        ``init_mu`` when they are within the start shape, ``max_mu`` otherwise. None
        when the quote has no figure for them."""
        if self.init_mu > 0 and self.base_shape is not None and _within(movement_shape(detail), self.base_shape):
            return self.init_mu
        if self.max_mu > 0:
            return self.max_mu
        # No `at_most`: with no start shape to compare with, the start figure.
        return self.init_mu if self.init_mu > 0 and self.base_shape is None else None

    def period_index(self, ts: int) -> Optional[int]:
        """``k`` at the time ``ts`` of the peer, with ``CLOCK_SKEW_SECONDS`` in favour of
        the peer. None when it cannot be known: no launch time and a period."""
        if self.bound.period_seconds <= 0:
            return 1
        if self.launch_ts is None:
            return None
        return self.bound.period_index(int(ts) - self.launch_ts + CLOCK_SKEW_SECONDS)


# The terms of a maintenance charge that are truncated one by one: memory, disk and CPU.
RESOURCE_TERMS = 3


def maintenance_overcharge(rows: Iterable[Row], quote: Optional[MaintenanceQuote],
                           since_ts: Optional[int] = None) -> Optional[Tuple[int, str]]:
    """Whether the ``maintenance`` movements in ``rows`` charge more than the bound of
    ``quote`` (#567, #636).

    ``rows`` are the movements of a child after its mark, checked by ``verify_chain``,
    and ``since_ts`` is the date of the mark. The cost of the interval is the sum of the
    ``maintenance`` movements, and its seconds are the sum of the ``seconds`` in their
    detail (``tick_detail``). Both are on the scale of the peer: nothing is converted.
    The time that this node did not read the peer is not in the interval, so a long
    time between two reads is not an overcharge.

    Each movement is allowed ``figure * seconds / quote.seconds * (1 + v)^k``: the figure
    of the resources that it charged for (``MaintenanceQuote.figure_for``), and the
    period ``k`` at its date, which is the end of the time that it charges, so an
    interval that spans a change of period has the higher ``k``. Each movement can round
    up by 1 MU, and by 3 MU for each loop that it charges, a part of a loop pro rata
    (``RESOURCE_TERMS`` truncated terms). The seconds count up to the time from ``since_ts`` to the last movement,
    one period, and ``CLOCK_SKEW_SECONDS`` for the difference between the clocks of the
    two nodes: a peer cannot lower its cost per second with seconds that did not pass,
    beyond that margin. A movement with no seconds charges for no time. ``quote`` None
    (no quote, or ``price_bounded`` false) is never an overcharge.

    Returns ``(seq, problem)``, with the seq of the first ``maintenance`` movement of
    the interval, or None.
    """
    if quote is None:
        return None
    periods = [row for row in rows if row.kind == ledger.MAINTENANCE]
    if not periods:
        return None
    cost = -sum(row.amount for row in periods)
    if cost <= 0:
        return None
    each = [(_detail_int(row.detail, "seconds") or 0) for row in periods]
    seconds = total = sum(each)
    if since_ts is not None:
        passed = int(periods[-1].ts) - int(since_ts) + quote.seconds + CLOCK_SKEW_SECONDS
        seconds = min(total, max(0, passed))
    scale = Fraction(seconds, total) if total else Fraction(0)
    allowed = Fraction(0)
    ks = []
    for row, row_seconds in zip(periods, each):
        figure = quote.figure_for(row.detail)
        k = quote.period_index(row.ts)
        factor = None if k is None else quote.bound.factor(k)
        if figure is None or factor is None:
            # No figure for these resources, or no limit that can be known: not checked.
            return None
        ks.append(k)
        # Each of the 3 resource terms of a charge is truncated, and the figure is the
        # truncated price of ONE loop. A charge for several loops (a tick that lagged) can
        # so exceed ``figure * seconds / loop`` by up to 3 MU per loop (``RESOURCE_TERMS * seconds / loop``), also at a factor of
        # 1 (no volatility, or the price at its bound). One more MU is the rounding of the
        # charge itself.
        loops = Fraction(row_seconds) * scale / quote.seconds
        allowed += (Fraction(figure) * row_seconds * scale * factor / quote.seconds
                    + 1 + RESOURCE_TERMS * loops)
    if cost <= allowed:
        return None
    k_text = str(ks[0]) if ks[0] == ks[-1] else f"{ks[0]} to {ks[-1]}"
    return periods[0].seq, (
        f"movements {periods[0].seq} to {periods[-1].seq} charge {shown(cost)} MU of maintenance "
        f"for {shown(seconds)} s, and the bound allows {shown(math.floor(allowed))} MU "
        f"({quote.init_mu} MU at the start and {quote.max_mu} MU at the most per "
        f"{quote.seconds} s, volatility {quote.bound.volatility} per "
        f"{quote.bound.period_seconds} s, period {k_text})")


def start_grace_seconds() -> int:
    """How long a start may take on the peer: the movement that pays for it is dated
    up to this long after this node asked for it."""
    timeout = int(env_manager.get("START_SERVICE_ON_PEER_TIMEOUT", 0) or 0)
    iteration = int(env_manager.get("MANAGER_ITERATION_TIME", 10) or 10)
    return (timeout if timeout > 0 else 600) + 2 * iteration


def peer_call_timeout() -> float:
    """How long this node waits for a peer to answer ``ModifyDeposit``,
    ``GetBalanceStatement`` or ``GetMetrics``. Without a limit, a peer that does not
    answer stops the thread that asked."""
    try:
        return float(env_manager.get("communication.SIMPLE_RPC_TIMEOUT_SECONDS", 60) or 60)
    except (TypeError, ValueError):
        return 60.0


def top_up_grace_seconds() -> int:
    """How long after this node asked for a top-up its movement may be dated."""
    iteration = int(env_manager.get("MANAGER_ITERATION_TIME", 10) or 10)
    return int(peer_call_timeout()) + 2 * iteration


@dataclass(frozen=True)
class StartAttempt:
    """A start that this node asked the peer for, by its reference ``start_ref`` (#578).
    ``sent_mu`` is the most that it may take, in the MU of the peer (None: not known).
    ``ref`` is the child once this node has its token, else "". ``start_seq`` is the
    ``child_start`` that the attempt holds (None: none yet), with its amount
    ``start_mu``. ``refused_at`` is when the peer refused the start. ``closed``: a
    ``child_bound`` named a child of ours for its movement."""
    id: Optional[int]
    start_ref: str
    ts: int
    sent_mu: Optional[int]
    ref: str = ""
    start_seq: Optional[int] = None
    start_mu: int = 0
    refused_at: Optional[int] = None
    closed: bool = False


@dataclass(frozen=True)
class TopUpReservation:
    """A top-up that this node sent to the child ``ref``, at ``ts`` on our clock.
    ``mu`` is the part of it that no movement took yet, in the MU of the peer."""
    id: int
    ref: str
    ts: int
    mu: int


@dataclass(frozen=True)
class AccountCheck:
    """What ``account_faults`` found in the movements of our account.

    ``faults`` are the problems, each with the seq where it shows. ``attempts`` is the
    new state of each start attempt that changed, by its reference: ``(start_seq,
    start_mu, closed, ref)``. ``top_ups_taken`` is what the peer took from each top-up
    reservation, by id. Both are saved with the mark, so that a movement is accounted
    for once.
    """
    faults: List[Tuple[int, str]]
    attempts: Dict[str, tuple] = field(default_factory=dict)
    top_ups_taken: Dict[int, int] = field(default_factory=dict)


class _Held:
    """The state of a start attempt while ``account_faults`` reads the movements."""

    def __init__(self, attempt: StartAttempt):
        self.attempt = attempt
        self.seq, self.mu = attempt.start_seq, attempt.start_mu
        self.closed = attempt.closed
        self.child = attempt.ref
        self.changed = False

    @property
    def state(self) -> tuple:
        return self.seq, self.mu, self.closed, self.child


def account_faults(rows: Iterable[Row], starts: Mapping[str, int],
                   attempts: Iterable[StartAttempt],
                   reservations: Iterable[TopUpReservation],
                   now: float, reaches_head: bool = False,
                   ours: Optional[Callable[[str], bool]] = None) -> AccountCheck:
    """What the peer took from our account that this node did not cause.

    Each start goes with a reference of this node (#578), and the peer writes it in the
    ``child_start`` that pays the start (``detail.start_ref``). A top-up is written down
    before the peer is asked (``reservations``). Every movement that takes MU from our
    account must match one of them, or be the charge of a statement:

    * A ``child_start`` that is not given back has a reference that ``ours`` accepts.
      It takes no more than the attempt of the reference sent. One attempt holds one
      movement: the peer charges a start for each candidate that it tries, and gives
      back the start of each one that fails before anything ran. A reference of ours with no attempt here
      gets one.
    * A ``refund`` of a ``child_start`` sets its attempt free again.
    * A ``child_bound`` that names a child of ours (``starts``) closes the attempt of
      its movement: the start of that child is paid, once. When it names a child that this
      node does not know, the attempt stays open: the start timed out here, and the
      child is an orphan that this node stops when it gets its token.
    * An attempt that the peer refused (it said that nothing ran) must have what it
      holds given back by the head of a read after the refusal. A start that failed
      with no such statement may keep its charge.
    * A ``top_up`` takes from the reservations of its child that are dated near it.

    ``reaches_head``: these movements go up to the head of the account. ``ours`` tells
    a reference of this node, ``start_ref.ours`` by default.
    """
    ours = ours or start_refs.ours
    rows = list(rows)
    faults: List[Tuple[int, str]] = []
    refunded = set()
    for row in rows:
        if row.kind == ledger.REFUND and row.amount > 0:
            seq = _detail_int(row.detail, "refunds_seq")
            if seq is not None:
                refunded.add(seq)

    by_ref = {a.start_ref: _Held(a) for a in attempts}
    holder = {h.seq: h for h in by_ref.values() if h.seq is not None}
    paid = {h.child for h in by_ref.values() if h.closed and h.child}

    def release(h: _Held) -> None:
        holder.pop(h.seq, None)
        h.seq, h.mu, h.changed = None, 0, True

    def started(row: Row) -> None:
        # A movement that this page gives back takes nothing, and is no fault. It still
        # holds its attempt until the refund, so that a ``child_bound`` closes it.
        given_back = row.seq in refunded
        mu = -row.amount
        reference = str(row.detail.get("start_ref") or "")
        if not ours(reference):
            if not given_back:
                faults.append((row.seq, f"movement {row.seq} pays a start that this node did "
                                        f"not ask for ({reference[:16] or 'no reference'}), "
                                        f"{mu} MU"))
            return
        h = by_ref.get(reference)
        if h is None:
            h = by_ref[reference] = _Held(StartAttempt(None, reference, int(now), None))
        if h.closed or h.seq is not None:
            if not given_back:
                faults.append((row.seq, f"the start {reference[:16]} was paid more than once"))
            return
        sent = h.attempt.sent_mu
        if sent is not None and mu > sent and not given_back:
            faults.append((row.seq, f"the start {reference[:16]} took {mu} MU, and {sent} "
                                    f"were sent"))
        h.seq, h.mu, h.changed = row.seq, mu, True
        holder[row.seq] = h

    def bound(row: Row) -> None:
        seq = _detail_int(row.detail, "starts_seq")
        if seq is None:
            return
        h = holder.get(seq)
        if h is None or h.closed:
            # The movement was given back, or has no reference of ours: it is judged
            # where it shows.
            return
        child = row.ref
        if h.child and h.child != child:
            faults.append((row.seq, f"the start {h.attempt.start_ref[:16]} of "
                                    f"{h.child[:8]} names the child {child[:8]}"))
            return
        if child not in starts:
            # A child that this node does not hold: an orphan, for ``orphan_starts``.
            return
        if child in paid:
            faults.append((row.seq, f"the start of {child[:8]} was paid more than once"))
            return
        paid.add(child)
        h.closed, h.child, h.changed = True, child, True
        if h.attempt.sent_mu is None and starts[child] is not None and h.mu > starts[child]:
            faults.append((row.seq, f"the start of {child[:8]} took {h.mu} MU, and "
                                    f"{starts[child]} were sent"))

    left = {r.id: r.mu for r in reservations}
    reservations = list(reservations)
    top_up_window = top_up_grace_seconds() + CLOCK_SKEW_SECONDS
    taken: Dict[int, int] = {}
    for row in rows:
        if row.kind == ledger.REFUND and row.amount > 0:
            seq = _detail_int(row.detail, "refunds_seq")
            given_back = None if seq is None else holder.get(seq)
            if given_back is not None:
                release(given_back)
            continue
        if row.kind == ledger.CHILD_BOUND:
            bound(row)
            continue
        if row.amount >= 0 or row.kind == ledger.STATEMENT_QUERY:
            continue
        if not row.kind:
            # A kind that this node does not know: a charge that it cannot verify, and
            # not a proof of a fault (BalanceMovement.kind).
            continue
        if row.kind == ledger.CHILD_START:
            started(row)
        elif row.kind == ledger.TOP_UP:
            if row.ref not in starts:
                faults.append((row.seq, f"movement {row.seq} tops up an instance that is not ours"))
                continue
            need = -row.amount
            for r in reservations:
                if need <= 0:
                    break
                if r.ref != row.ref or left[r.id] <= 0 or \
                        not r.ts - CLOCK_SKEW_SECONDS <= row.ts <= r.ts + top_up_window:
                    continue
                part = min(need, left[r.id])
                left[r.id] -= part
                taken[r.id] = taken.get(r.id, 0) + part
                need -= part
            if need > 0:
                faults.append((
                    row.seq,
                    f"movement {row.seq} tops up {row.ref[:8]} by {-row.amount} MU, and "
                    f"{-row.amount - need} were sent near its date"))
        else:
            faults.append((
                row.seq, f"movement {row.seq} is a {row.kind!r} charge that this node did not cause"
            ))

    if reaches_head:
        for h in by_ref.values():
            refused_at = h.attempt.refused_at
            if refused_at is not None and h.seq is not None and not h.closed and now >= refused_at:
                faults.append((h.seq, f"the start of movement {h.seq} was refused and not "
                                      f"given back"))
                h.closed, h.changed = True, True
    return AccountCheck(faults, {ref: h.state for ref, h in by_ref.items() if h.changed},
                        taken)


def stale_mark(mark_ts: Optional[int], now: float) -> bool:
    """Whether the mark of an account is old enough to read it again, when there is no
    child to read it for: a tenth of the retention that a peer is held to, so that the
    mark is never old enough to excuse movements that a peer hides (``verify_chain``)."""
    return mark_ts is None or now - mark_ts >= ledger.min_peer_retention_days() * 86400 / 10


def refusal_age_seconds() -> float:
    """The age of a mark at which a transport failure can be a refusal: half of the
    retention that a peer is held to. This applies to a peer that answers other calls.
    A gap is excused only after a mark older than that retention (``verify_chain``)."""
    return ledger.min_peer_retention_days() * 86400 / 2


def unreachable(error: Exception) -> bool:
    """A transport failure, which says nothing about the statement of the peer."""
    return _code_of(error) in (grpc.StatusCode.UNAVAILABLE, grpc.StatusCode.DEADLINE_EXCEEDED)


def _code_of(error: Exception):
    return error.code() if isinstance(error, grpc.RpcError) and callable(getattr(error, "code", None)) \
        else None


def page_rows(balance_mu: int, rates: Mapping[str, int]) -> int:
    """How many movements a read may ask for with ``balance_mu`` on the peer, at its
    rates. 0 when it could not pay for even the head of the account.

    The peer charges its fixed part and a part for each movement, and for one more: the
    charge of the read, which our own account shows. A peer that refuses a statement
    that this much covers is at fault, so the read asks for no more than it can pay.
    """
    from src.utils.cost_functions.general_cost_functions import (
        RATE_STATEMENT_QUERY,
        RATE_STATEMENT_ROW,
    )

    query = int(rates.get(RATE_STATEMENT_QUERY, 0))
    row = int(rates.get(RATE_STATEMENT_ROW, 0))
    cap = ledger.max_statement_rows()
    if row <= 0:
        return cap if balance_mu >= query else 0
    affordable = (int(balance_mu) - query) // row - 1
    return max(0, min(cap, affordable))


def signed_floor(mark_balance: int, free_attempts_mu: int, reserved_mu: int,
                 counters: Mapping[str, int], rates: Mapping[str, int]) -> int:
    """The least that our account on a peer holds now, from what the peer signed.

    The balance of the mark is signed by the peer. After the mark, only what this node
    caused may take MU from the account. That is three things:

    * the starts that it asked for and that hold no movement yet (``free_attempts_mu``);
    * the top-ups that it reserved (``reserved_mu``);
    * the statements that it asked for and whose charge did not show yet.

    A statement costs at most what it was counted for, and at most a full page.
    """
    from src.utils.cost_functions.general_cost_functions import (
        RATE_STATEMENT_QUERY,
        RATE_STATEMENT_ROW,
    )

    query = int(rates.get(RATE_STATEMENT_QUERY, 0))
    row = int(rates.get(RATE_STATEMENT_ROW, 0))
    allowed = counters["reads"] * query + counters["rows_priced"] * row
    most_per_read = query + row * (ledger.max_statement_rows() + 1)
    unshown = min(allowed - counters["verified_mu"],
                  (counters["reads"] - counters["verified"]) * most_per_read)
    return int(mark_balance) - int(free_attempts_mu) - int(reserved_mu) - max(0, unshown)


def floor_on(peer_id: str, books) -> int:
    """``signed_floor`` of our account on ``peer_id``, from ``books`` (a
    ``SQLConnection``). It is 0 with no mark, or when the books cannot be read. The
    check then has only the balance that ``Metrics`` gives."""
    try:
        stored = books.get_peer_statement_mark(peer_id)
        if not stored:
            return 0
        # A movement after the mark is dated at the mark or later (``verify_chain``), so
        # an attempt or a reservation whose window ended before the mark takes nothing.
        since = int(stored.get("ts") or 0) - CLOCK_SKEW_SECONDS
        start_window = start_grace_seconds() + CLOCK_SKEW_SECONDS
        top_up_window = top_up_grace_seconds() + CLOCK_SKEW_SECONDS
        attempts = [StartAttempt(*a) for a in books.start_attempts(peer_id)]
        free_mu = sum(a.sent_mu or 0 for a in attempts
                      if not a.closed and a.start_seq is None and a.refused_at is None
                      and a.ts + start_window >= since)
        reserved = sum(int(r[3]) for r in books.top_up_reservations(peer_id)
                       if int(r[2]) + top_up_window >= since)
        return max(0, signed_floor(int(stored.get("balance_mu") or 0), free_mu, reserved,
                                   books.get_statement_counters(peer_id), stored_rates(peer_id)))
    except Exception as e:
        log.LOGGER(f"Cannot read the signed balance of our account on {short_key(peer_id)}: {e}")
        return 0


def read(peer_id: str, client_id: str, *, token: str = "", from_seq: int,
         rows: Optional[int] = None, instance_ref: str = "",
         remaining_hops: Optional[int] = None) -> celaut_pb2.BalanceStatement:
    """``balance_statement.fetch``, with the books of what the peer may charge for it.

    ``rows`` is how many movements the read asks for (None: the node decides). Our
    account pays for every read, and the peer writes each charge in it, so each read is
    counted when it is asked, before the peer can charge it: a read that fails after the
    charge still has its row. The rows that it may be priced for are the one of its own
    charge, and then those of the answer. A read that fails is written down with its
    range and time, and ``settle_failed_reads`` prices it later. ``from_seq`` 0 asks for
    the head only: no movement. The read waits ``peer_call_timeout`` at most.

    ``instance_ref`` reads a descendant of ``token`` (or of our account). A read of this
    kind that fails has no failed-read record: the node does not know the account that
    the peer charged. The peer does not charge it as any read: it can ask its own peers
    for the descendant, and then it charges one read of the full range for each peer
    that it asks (``balance_statement._charge_read``). So the read is counted, before
    the call, for all that the peer may charge (``descendant_read_counts``), and the
    rows of the answer are not counted again.
    """
    from src.database.sql_connection import SQLConnection
    from src.manager import balance_statement

    sc = SQLConnection()
    asked = rows or ledger.max_statement_rows()
    if instance_ref:
        reads, rows_priced = descendant_read_counts(from_seq, asked, remaining_hops)
        sc.add_statement_read(peer_id, rows_priced=rows_priced, count=reads)
    else:
        sc.add_statement_read(peer_id, rows_priced=1)
    to_seq = from_seq + rows - 1 if rows else 0
    try:
        statement = balance_statement.fetch(
            peer_id, client_id, token=token, from_seq=from_seq, to_seq=to_seq,
            timeout=peer_call_timeout(), instance_ref=instance_ref,
            remaining_hops=remaining_hops)
    except Exception:
        if from_seq > 0 and not instance_ref:
            sc.add_failed_statement_read(
                peer_id, ledger.account_ref(token or client_id), from_seq,
                from_seq + asked - 1, asked, own=not token)
        raise
    if not instance_ref:
        sc.add_statement_read(peer_id, rows_priced=len(statement.movements), count=0)
    return statement


def descendant_read_counts(from_seq: int, asked: int,
                           remaining_hops: Optional[int]) -> tuple:
    """``(reads, rows_priced)``: the most that a peer may charge our account for one read
    of a descendant (#631), as the counters of ``query_charge_problems`` count it.

    A peer that holds the descendant charges one read and the rows that it returns. A
    peer that asks its own peers charges ``read_price_mu`` for each of them: the fixed
    part and the full range (no rows for a read of the head only, ``from_seq`` 0). It
    asks at most ``remaining_hops - 1`` peers (``balance_statement.split_hops``). With no
    ``remaining_hops`` the peer uses its own maximum: this node counts with its own.
    """
    from src.utils.tools.recursion_guard import max_hops

    hops = max_hops() if remaining_hops is None else int(remaining_hops)
    reads = max(1, hops - 1)
    rows = int(asked) if int(from_seq) > 0 else 0
    return reads, reads * rows


def _detail_int(detail: Mapping, key: str) -> Optional[int]:
    """The integer of a key of the value of a movement, None when it is not one."""
    return integer_of(detail.get(key))


def priced_own_reads(pending: Iterable[tuple], rows: Iterable[Row], now: float,
                     reaches_head: bool) -> Dict[int, int]:
    """The failed reads of our own account (``(id, from_seq, to_seq, ts, ...)``) that
    ``rows`` settle, with the rows that each one may be priced for.

    The peer writes the charge of a read in the same transaction as the read. The
    charge is a ``statement_query`` movement that names the range of the read. So the
    rows that existed for the read are those of its range before its charge. That is by seq, and
    a date that the peer writes changes nothing. A read whose charge does not show by
    the head of the account, long after it was asked, was not charged: it counts for 0.
    """
    rows = list(rows)
    charges = [row for row in rows
               if row.kind == ledger.STATEMENT_QUERY and row.amount < 0 and not row.ref]
    used, priced = set(), {}
    for read_id, from_seq, to_seq, ts, *_ in pending:
        charge = next((row for row in charges if row.seq not in used and row.seq >= from_seq
                       and _detail_int(row.detail, "from_seq") == from_seq), None)
        if charge is not None:
            used.add(charge.seq)
            priced[read_id] = max(0, min(to_seq, charge.seq - 1) - from_seq + 1)
        elif reaches_head and now > ts + peer_call_timeout() + CLOCK_SKEW_SECONDS:
            priced[read_id] = 0
    return priced


def priced_child_reads(pending: Iterable[tuple], rows: Iterable[Row], head_seq: int
                       ) -> Tuple[Dict[int, int], Dict[int, Tuple[int, int]]]:
    """The failed reads of a child (``(id, from_seq, to_seq, ts, seen_to, rows_seen)``)
    whose range ``rows`` show. ``rows`` are the movements of the child that were just
    checked up to ``head_seq``.

    A read counts for the rows of its range that are dated before it. The statements
    can show the range over several pages. Each page adds the rows that it shows. The
    read is settled when a page gets to the end of the range or to the head. Returns
    the settled reads with their rows, and the progress of the others.
    """
    rows = list(rows)
    priced, progress = {}, {}
    for read_id, from_seq, to_seq, ts, seen_to, rows_seen in pending:
        if from_seq > head_seq:
            priced[read_id] = 0
            continue
        first = from_seq if seen_to is None else seen_to + 1
        last = min(to_seq, head_seq)
        shown = [row for row in rows if first <= row.seq <= last]
        if not shown or shown[0].seq != first:
            continue
        count = rows_seen + sum(1 for row in shown if row.ts <= ts + CLOCK_SKEW_SECONDS)
        if shown[-1].seq >= last:
            priced[read_id] = count
        else:
            progress[read_id] = (shown[-1].seq, count)
    return priced, progress


def settle_failed_reads(peer_id: str, account: str, rows: Iterable[Row], head_seq: int, *,
                        own: bool = False, now: Optional[float] = None,
                        reaches_head: bool = False) -> None:
    """Price the failed reads of ``account`` that the checked movements settle:
    ``priced_own_reads`` for our own account (``own``), else ``priced_child_reads``."""
    from src.database.sql_connection import SQLConnection

    sc = SQLConnection()
    pending = sc.failed_statement_reads(peer_id, ledger.account_ref(account))
    if not pending:
        return
    if own:
        priced, progress = priced_own_reads(
            pending, rows, time.time() if now is None else now, reaches_head), {}
    else:
        priced, progress = priced_child_reads(pending, rows, head_seq)
    if priced or progress:
        sc.settle_failed_statement_reads(peer_id, priced, progress)


def query_charge_problems(rows: Iterable[Row], counters: Mapping[str, int],
                          rates: Mapping[str, int]) -> List[str]:
    """Whether the peer charged our account for more statements than we asked for.

    ``counters`` are the totals that ``SQLConnection.get_statement_counters`` gives,
    with ``rows`` already added to the verified ones. What the peer showed never exceeds
    what we asked for, in number and in MU: asked for, at the fixed part of the rates
    and a part for each movement that the reads may be priced for.
    """
    from src.utils.cost_functions.general_cost_functions import (
        RATE_STATEMENT_QUERY,
        RATE_STATEMENT_ROW,
    )

    rows = [row for row in rows if row.kind == ledger.STATEMENT_QUERY and row.amount < 0]
    if not rows:
        return []
    allowed_mu = (counters["reads"] * int(rates.get(RATE_STATEMENT_QUERY, 0))
                  + counters["rows_priced"] * int(rates.get(RATE_STATEMENT_ROW, 0)))
    problems = []
    if counters["verified"] > counters["reads"]:
        problems.append(
            f"{counters['verified']} statement charges, and {counters['reads']} statements were asked for"
        )
    if counters["verified_mu"] > allowed_mu:
        problems.append(
            f"statement charges of {counters['verified_mu']} MU, and what was asked for "
            f"costs {allowed_mu} MU at its rates"
        )
    return problems


def still_pays(peer_id: str, rows_asked: int, floor: int = 0) -> bool:
    """Whether our balance on ``peer_id`` still pays for a read of ``rows_asked``
    movements. The balance is the one that ``Metrics`` gives now, but never less than
    ``floor`` (``signed_floor``): a peer cannot say a lower balance than it signed."""
    from src.manager.metrics import refresh_balance_on_peer

    try:
        balance = refresh_balance_on_peer(peer_id)
    except Exception:
        balance = 0
    return page_rows(max(balance, floor), stored_rates(peer_id)) >= rows_asked


def penalise_no_statement(peer_id: str, account: str, error: Exception, seq: int = 0,
                          child: bool = False, pays=None, answered: bool = False,
                          mark_ts: Optional[int] = None) -> None:
    """A peer that gives no valid statement is one whose statement does not add up.

    Not when ``child`` and the peer answers ``UNIMPLEMENTED``: it may have delegated the
    child on, and the proto lets a node say so (the child is then charged from its
    balance, as with no statement). ``RESOURCE_EXHAUSTED`` is a refusal like any other
    when ``pays()`` says that our balance still pays for what was asked (``page_rows``):
    a peer that says we cannot pay for it contradicts the balance that it reports or
    signed. When the balance fell in between, it is not a fault. ``seq`` is the
    movement where the statement was missing.

    A transport failure (``unreachable``) says nothing about the statement, as a rule.
    But the peer selects the code that it answers with. The failure is a refusal when
    two conditions are true. The peer ``answered`` another call in the same tick. The
    mark (dated ``mark_ts``) is older than ``refusal_age_seconds``. If not, the mark
    grows old enough to excuse movements that the peer hides. With no date, the failure
    is not a refusal.
    """
    code = _code_of(error)
    if child and code == grpc.StatusCode.UNIMPLEMENTED:
        return
    if unreachable(error):
        if not answered or mark_ts is None or time.time() - int(mark_ts) < refusal_age_seconds():
            return
    elif code == grpc.StatusCode.RESOURCE_EXHAUSTED and pays is not None and not pays():
        return
    # A refusal shows no movement, and it would be the same fault at every read for as
    # long as the peer keeps refusing: it is scored once in a window instead.
    penalise_once(peer_id, account, Reason.STATEMENT_INCONSISTENT,
                  f"no valid statement: {error}", seq, window=FAULT_WINDOW_SECONDS,
                  refusal=True)


def penalise_chain(peer_id: str, account: str, chain: Chain, seq: int,
                   statement: Optional[celaut_pb2.BalanceStatement] = None,
                   before: Optional[bytes] = None) -> None:
    """Score a statement that ``verify_chain`` did not accept, at its ``fault_seq``, or
    at ``seq``. A statement dated far from our clock shows no movement, and the clock
    that is wrong can be ours. It is scored once in a window, not at each read.

    ``statement`` is the page, and ``before`` the last page of the same account that the
    peer signed before (serialized), when this node kept it. They are the evidence of the
    fault (#652): the page alone when it does not hold together by itself, else the two
    pages when they disagree."""
    if chain.unreadable:
        return
    if chain.clock:
        penalise_once(peer_id, account, Reason.STATEMENT_INCONSISTENT, chain.problem,
                      CLOCK_FAULT_SEQ, window=FAULT_WINDOW_SECONDS, refusal=True)
    else:
        penalise_once(peer_id, account, Reason.STATEMENT_INCONSISTENT, chain.problem,
                      chain.fault_seq if chain.fault_seq is not None else seq,
                      evidence=inconsistency_evidence(peer_id, statement, before))


def parse_statement(raw: Optional[bytes]) -> Optional[celaut_pb2.BalanceStatement]:
    """A kept page (the ``Signed`` that the peer gave, or a statement), or None when there
    is none or it cannot be read. The ``Signed`` is kept for the evidence of a fault."""
    from src.identity.statement_signature import parse_page
    return parse_page(raw)


def quote_evidence(reason: str, row: Mapping,
                   statement: Optional[celaut_pb2.BalanceStatement]
                   ) -> Optional[celaut_pb2.FaultEvidence]:
    """The evidence of a fault against the quote of the delegated child of ``row``
    (#652): the page with the ``start`` movement where the peer signed its quote, and
    ``statement``. None when ``fault_proofs`` cannot prove the fault from them: the peer
    did not sign its quote, or the page does not show the fault by itself."""
    from src.database.sql_connection import SQLConnection
    from src.reputation_system import fault_proofs

    if statement is None:
        return None
    try:
        start = parse_statement(SQLConnection().delegated_signed_pages(row["token"])[0])
    except Exception as e:
        log.LOGGER(f"Cannot read the signed start of the child {str(row.get('token'))[:8]}: {e}")
        return None
    if start is None:
        return None
    pages = [start] if start.SerializeToString() == statement.SerializeToString() \
        else [start, statement]
    return fault_proofs.attach(fault_proofs.evidence_of(reason, row.get("peer_id"), pages))


def inconsistency_evidence(peer_id: str, statement: Optional[celaut_pb2.BalanceStatement],
                           before: Optional[bytes] = None
                           ) -> Optional[celaut_pb2.FaultEvidence]:
    """The evidence of ``statement_inconsistent`` that ``fault_proofs`` can prove: the
    page alone, or the page with the page before it. None when neither proves it."""
    from src.reputation_system import fault_proofs

    if statement is None:
        return None
    alone = fault_proofs.evidence_of(Reason.STATEMENT_INCONSISTENT, peer_id, [statement])
    if fault_proofs.check(alone) is not None:
        return alone
    earlier = parse_statement(before)
    if earlier is None:
        return None
    return fault_proofs.attach(fault_proofs.evidence_of(
        Reason.STATEMENT_INCONSISTENT, peer_id, [earlier, statement]))


def _invalid_statement():
    from src.manager.balance_statement import StatementInvalid
    return StatementInvalid


def penalise_once(peer_id: str, account: str, reason: str, problem: str, seq: int = 0,
                  window: int = 0, per_account: bool = False,
                  amount: int = STATEMENT_PENALTY,
                  evidence: Optional[celaut_pb2.FaultEvidence] = None,
                  refusal: bool = False) -> None:
    """Score a fault of a peer, once: the same fault read again costs it nothing.

    A fault is the peer, the account (by ``account_ref``, never the credential), the
    reason and the seq of the movement where it shows. A statement that does not add up
    stays wrong for every read until the mark goes past it, and also after a restart,
    so the record is in the database. A different fault, at another movement, is
    scored. A fault that shows no movement has a ``window`` (seconds): it is scored
    again only when the last one is older than that (``statement_faults``).

    ``per_account``: the ``window`` is the one of the account and the reason, at any
    movement. A fault that goes on over many movements, as a price above the quote does
    at every period, is then scored once in the window, and a movement only once.

    ``refusal``: the fault is a refused read, a read with no statement, or a clock that
    is wrong. It shows no movement and it is not a proof of an inconsistency. The
    database marks it (``record_statement_fault``), and it is another fault than a
    received one: a received fault does not block it, and it does not block a received
    fault.

    ``evidence``: the signed pages (and receipts) that show the fault (#652). They are
    kept, and published in the reputation proof of this node, only when
    ``fault_proofs.check`` proves the fault from them alone. A fault that another node
    already proved to this node is recorded and not scored again. This holds for every
    reason in ``fault_proofs.PROVABLE`` that is not a ``refusal``, with a window or
    without, and with evidence or with none. The result never depends on the evidence.
    """
    from src.database.sql_connection import SQLConnection
    from src.reputation_system import fault_proofs, interface

    sql = SQLConnection()
    account_ref = ledger.account_ref(account)
    log.LOGGER(f"Statement of {account_ref[:8]} on {short_key(peer_id)}: {problem}")
    if not sql.record_statement_fault(peer_id, account_ref, reason, seq, window,
                                      any_seq=per_account, refusal=refusal):
        return
    if (reason in fault_proofs.PROVABLE and not refusal
            and sql.received_fault_exists(
                peer_id, reason, account_ref, fault_proofs.key_seq_of(reason, seq))):
        # A peer proved the same fault to this node, and it was scored then. This holds
        # with evidence or with none, and for a fault of a window as for any other.
        return
    if (evidence is not None and _proves_fault_scored(evidence, reason, seq)
            and not keep_evidence(evidence, "own")):
        # The same fault came with the evidence of another node, and it was scored then.
        return
    interface.update_peer_reputation(peer_id=peer_id, amount=amount, reason=reason)


def _proves_fault_scored(evidence: celaut_pb2.FaultEvidence, reason: str, seq: int) -> bool:
    """True when ``evidence`` proves the very fault that is scored: the same reason and the
    same key. A page can show many faults of one reason (two hibernations), and
    ``fault_proofs.check`` gives the first. The evidence of another fault of the page is
    not kept for this one: it would take the key of that fault, and a fault that a peer
    proved before would hide this one. Never raises."""
    from src.reputation_system import fault_proofs

    try:
        proven = fault_proofs.check(evidence)
    except Exception:
        return False
    return (proven is not None and proven.reason == reason
            and proven.key_seq == fault_proofs.key_seq_of(reason, seq))


def keep_evidence(evidence: celaut_pb2.FaultEvidence, source: str) -> bool:
    """Keep ``evidence`` when it proves its fault (``fault_proofs.check``). False only when
    the same fault already has evidence: the fault was scored then. Evidence that proves
    nothing is not kept, and gives True: it changes nothing. Never raises."""
    from src.database.sql_connection import SQLConnection
    from src.reputation_system import fault_proofs

    try:
        proven = fault_proofs.check(evidence)
        if proven is None:
            return True
        return SQLConnection().record_fault_evidence(
            proven.accused, proven.reason, proven.account_ref, proven.key_seq,
            fault_proofs.digest(evidence), evidence.SerializeToString(), source)
    except Exception as e:
        log.LOGGER(f"Cannot keep the evidence of a fault of {short_key(fault_proofs.accused_of(evidence))}: {e}")
        return True
