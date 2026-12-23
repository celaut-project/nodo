"""The ledger of balance movements (#570).

Every balance on this node -- a client, a local instance, a delegated instance -- is
an *account*, and every change of it is one row of ``balance_movements``, written in
the same transaction as the balance. So the rows of an account add up to its balance
by construction, and the owner of the account can read them (``GetBalanceStatement``)
to check each charge against the rule that made it.

The account id is the id that the owner holds: the ``client_id``, or the instance
token that ``StartService`` returned. For a delegated instance that token is the
alias this node hands out (``delegated_instances.id``), not the token of the peer.

A row is never changed. Each one carries the hash of the row before it (``prev_hash``)
and its own (``hash``), so the rows of an account are a chain: the hash of the last
one commits to all the history, and a node that rewrites a row it already showed
cannot keep the chain. The first row hangs from a genesis hash that is tied to the
account. A start charges the father before the child exists, so the ``child_start``
row is written with no child, and the child is bound later with a new row,
``child_bound``, that names the ``child_start`` it completes. A reader treats a
``child_start`` with no ``child_bound`` and no ``refund`` as a start in progress.

A row never carries a credential. An instance token and a client_id are bearer
credentials, so a row names an instance by ``instance_ref`` (a hash of the token, with
a prefix of its own), and a statement names its account by ``account_ref``.
"""
import functools
import hashlib
import json
import time
from dataclasses import dataclass
from typing import Any, Mapping, Optional

from src.utils.config import ConfigManager
from src.utils.formal_parts import parts_of

env_manager = ConfigManager()

# What a movement is. Stable strings: they are signed in every statement, and a peer
# checks each one against its own rule.
DEPOSIT = "deposit"
"""A payment on a ledger (``Payable``), credited to the account of the deposit token:
a client, or an instance that pays for its own MU (#630). A top-up of the father is a
``top_up``, never a ``deposit``. If the instance stopped before the payment was proved,
the row is on its father, ``instance_ref`` names the instance and ``detail.reason`` is
``instance_stopped``."""
CREDIT = "credit"
"""MU that nobody paid in: the free credit of a new client, the funding of a dev
client, or the operator with ``nodo credit_client``. ``detail.reason`` says which."""
DEBIT = "debit"
"""The operator took MU from a client with ``nodo credit_client --decrement``."""
START = "start"
"""The ``initial_mu`` that a new instance received from its father.
``detail.execution_name`` is the name that the execution receipts of the instance carry
(#419), when the node has an identity key, and ``detail.receipt_digest`` the digest of its
signed ``start`` receipt. The node signs the receipt before it writes this row."""
BUILD = "build"
"""The build of the service, taken from the ``initial_mu`` of a new instance."""
MAINTENANCE = "maintenance"
"""One maintenance period of an instance."""
CHILD_START = "child_start"
"""The account paid the ``initial_mu`` of a child. The child is named by the
``child_bound`` that follows once it exists. ``detail.start_ref`` is the StartReference
of the request, in hex, when the request had one (#578)."""
TOP_UP = "top_up"
"""``ModifyDeposit`` with a positive difference: negative on the father, positive on
the child."""
WITHDRAWAL = "withdrawal"
"""``ModifyDeposit`` with a negative difference: negative on the child, positive on
the father."""
REFUND = "refund"
"""MU that goes back to the father: what a stopped child did not use (negative on the
child, positive on the father), or a charge given back because the start failed."""
TUNNEL = "tunnel"
"""A ``ServiceTunnel``: the opening (``detail.open``), or the traffic (``detail.bytes``).
``detail.execution_name`` names the execution as its receipts do (#419), and
``detail.session`` is the receipt stream of the tunnel when the caller asked for
receipts: the sum of the rows of one session is the ``mu_charged`` of its ``close``.

The close of a session is anchored by one last ``tunnel`` row that moves nothing
(``detail.close``): it holds ``detail.receipt_digest``, the digest of the signed ``close``
receipt, and ``detail.mu_charged``, so the signed chain commits to the signed receipt
(``src/identity/receipt_statement.py`` checks that the two agree)."""
RESOURCE_CHANGE = "resource_change"
"""``ModifyServiceSystemResources``."""
STATEMENT_QUERY = "statement_query"
"""A ``GetBalanceStatement`` that the account asked for."""
CHILD_BOUND = "child_bound"
"""The child of a ``child_start`` exists. Moves nothing: ``instance_ref`` is the child
and ``detail.starts_seq`` the seq of the ``child_start`` that it completes."""

STOP = "stop"
"""The account stops: its last row. Moves nothing. ``balance_after_mu`` is what stays on
the account after the ``refund``. ``detail.reason`` is the death reason of the instance
(``dead_instances``), and ``detail.leftover`` is the MU that the ``refund`` took, 0 if
none. A stopped account takes no more rows."""

KINDS = (
    DEPOSIT, CREDIT, DEBIT, START, BUILD, MAINTENANCE, CHILD_START,
    CHILD_BOUND, TOP_UP, WITHDRAWAL, REFUND, TUNNEL, RESOURCE_CHANGE, STATEMENT_QUERY, STOP,
)

# Who asked for a movement: ``detail.actor``. Written on every row that a party causes on
# purpose -- a deposit, a credit or debit, a top-up or withdrawal, a resource change or a
# hibernation. A row that the node writes by itself (a maintenance period, a tunnel, a
# refund at a stop) has no actor: the rule that priced it is its cause.
ACTOR_OPERATOR = "operator"
"""The operator of the node, with ``nodo`` or the TUI."""
ACTOR_CLIENT = "client"
"""A client of the node, through the gateway."""
ACTOR_INSTANCE = "instance"
"""An instance, for its own account or for a child of it, through the gateway."""
ACTORS = (ACTOR_OPERATOR, ACTOR_CLIENT, ACTOR_INSTANCE)

_MOVEMENT_PREFIX = "celaut-balance-movement:"
_GENESIS_PREFIX = "celaut-balance-genesis:"
_INSTANCE_PREFIX = "celaut-ledger-instance:"
_ACCOUNT_PREFIX = "celaut-ledger-account:"


def _digest(text: str) -> str:
    return hashlib.blake2b(text.encode("utf-8"), digest_size=32).hexdigest()


def _hex(text: str) -> str:
    return text.encode("utf-8").hex()


def instance_ref(token: str) -> str:
    """What a row says about an instance: a hash of its token, never the token.

    The prefix keeps it from being any other credential. In particular it is not
    ``sha256(token)``, which the alias of a delegated instance used to be.
    """
    return _digest(_INSTANCE_PREFIX + token)


def instance_ref_hash(ref: str):
    """``ref`` (the lowercase hexadecimal of :func:`instance_ref`) as a ``celaut.Hash``.

    The type is the digest of the empty input with blake2b-256, the algorithm of
    :func:`_digest` (``BalanceMovement.instance_ref``).
    """
    from protos import celaut_pb2

    return celaut_pb2.Hash(
        type=hashlib.blake2b(b"", digest_size=32).digest(), value=bytes.fromhex(ref),
    )


def account_ref(account: str) -> str:
    """What a statement says about its account: a hash of the client_id or token."""
    return _digest(_ACCOUNT_PREFIX + account)


def genesis_hash_of_ref(ref: str) -> str:
    """The ``prev_hash`` of the first row of the account that ``account_ref`` names."""
    return _digest(_GENESIS_PREFIX + ref)


def genesis_hash(account: str) -> str:
    """The ``prev_hash`` of the first row of an account."""
    return genesis_hash_of_ref(account_ref(account))


def canonical_amount(value) -> str:
    """An amount as the text that is hashed: a decimal integer, no sign but ``-``."""
    return str(int(value))


# The kinds that the contract gives as kinds of their own and that this node keeps as a
# ``resource_change`` with an ``action`` (``descriptors/balance_movements/``).
_ACTION_KINDS = ("hibernate", "wake")


def _kind_file(stem: str) -> str:
    return f"balance_movements/{stem}.descriptor"


@functools.lru_cache(maxsize=None)
def _kind_descriptor(stem: str) -> bytes:
    from src.utils import descriptor_file
    return descriptor_file.load_message(_kind_file(stem)).SerializeToString()


@functools.lru_cache(maxsize=1)
def _stems_by_hash() -> dict:
    """The stem of each known kind by the local hash of its descriptor (catalog form). The
    hash is an index of this node. The identity of a kind is the structure of its formal
    (REASON 2.2 of the contract)."""
    from protos import celaut_pb2
    from src.utils import descriptor_file
    out = {}
    for stem in [k.replace("_", "-") for k in KINDS] + list(_ACTION_KINDS):
        descriptor = celaut_pb2.Descriptor.FromString(_kind_descriptor(stem))
        out[descriptor_file.local_hash(descriptor)] = stem
    return out


def detail_of(detail) -> dict:
    """The cause of a movement as a dict: from a dict, from its stored JSON text, or {}."""
    if not detail:
        return {}
    if isinstance(detail, (bytes, str)):
        try:
            detail = json.loads(detail)
        except ValueError:
            return {}
    return dict(detail) if isinstance(detail, Mapping) else {}


def _value_part(value) -> str:
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, (dict, list)):
        return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return str(value)


def kind_value(detail) -> bytes:
    """The value of the kind of a movement: lines ``key=value`` sorted by key, each one
    with the byte 10 at its end (``descriptors/balance_movements/REASON.md``)."""
    lines = []
    for key, value in sorted(detail_of(detail).items()):
        text = _value_part(value)
        if "=" in key or "\n" in key or "\n" in text:
            raise ValueError(f"The key {key!r} of a movement cannot go in a line key=value.")
        lines.append(f"{key}={text}\n")
    return "".join(lines).encode("utf-8")


def parse_kind_value(value: bytes) -> dict:
    """The keys of the value of a kind. A line with no ``=`` is left out."""
    out = {}
    for line in bytes(value).decode("utf-8", "replace").split("\n"):
        key, sep, text = line.partition("=")
        if sep:
            out[key] = text
    return out


def kind_policy(kind: str, detail=None):
    """``BalanceMovement.kind`` for a row of ``kind`` with the cause ``detail``.

    A ``resource_change`` whose ``action`` is ``hibernate`` or ``wake`` goes out as the
    kind of that name, with no ``action`` key."""
    from protos import celaut_pb2

    if kind not in KINDS:
        raise ValueError(f"Unknown kind of movement: {kind!r}")
    keys = detail_of(detail)
    stem = kind.replace("_", "-")
    if kind == RESOURCE_CHANGE and keys.get("action") in _ACTION_KINDS:
        stem = keys.pop("action")
    return celaut_pb2.Policy(
        descriptor=celaut_pb2.Descriptor.FromString(_kind_descriptor(stem)),
        value=kind_value(keys))


def kind_of(policy, bibliography=None) -> tuple:
    """``(kind, detail)`` of ``BalanceMovement.kind``: the kind of this node and the keys
    of the value. The kind is "" for a formal that this node does not know.

    The kind is found by the structure of the formal, not by bytes. ``bibliography`` is the
    bibliography of the artifact that holds the policy. ``None`` says that the policy is in
    catalog form (a policy that this node built). A formal that is empty, or a bibliography
    that breaks a rule, gives the kind "".
    """
    from src.utils import descriptor_file
    from src.utils.formal_parts import FormalPartsError

    keys = parse_kind_value(policy.value)
    stem = None
    if len(parts_of(policy.descriptor)):
        try:
            stem = _stems_by_hash().get(descriptor_file.local_hash(policy.descriptor, bibliography))
        except (FormalPartsError, ValueError):
            stem = None
    if stem is None:
        return "", keys
    if stem in _ACTION_KINDS:
        return RESOURCE_CHANGE, {**keys, "action": stem}
    return stem.replace("-", "_"), keys


def hash_type() -> bytes:
    """The type of every hash of a chain: blake2b-256 (the digest of the empty input)."""
    return hashlib.blake2b(b"", digest_size=32).digest()


def to_hash(hex_: Optional[str]):
    """``hex_`` (lowercase hexadecimal of a blake2b-256 digest) as a ``celaut.Hash``. An
    empty ``hex_`` gives an empty ``Hash``."""
    from protos import celaut_pb2
    if not hex_:
        return celaut_pb2.Hash()
    return celaut_pb2.Hash(type=hash_type(), value=bytes.fromhex(hex_))


def hex_of(hash_) -> str:
    """The lowercase hexadecimal of the value of a ``celaut.Hash``. "" when it is absent."""
    if hash_ is None:
        return ""
    if isinstance(hash_, str):
        return hash_
    return bytes(hash_.value).hex()


def movement_message(prev_hash: str, seq: int, ts: int, amount_mu, balance_after_mu,
                     kind: str, instance_ref_: Optional[str], detail):
    """The ``BalanceMovement`` of a row, as a statement gives it."""
    from protos import celaut_pb2
    movement = celaut_pb2.BalanceMovement(
        seq=int(seq), ts=int(ts),
        amount=celaut_pb2.Amount(n=canonical_amount(amount_mu)),
        balance_after=celaut_pb2.Amount(n=canonical_amount(balance_after_mu)),
        kind=kind_policy(kind, detail),
        prev_hash=to_hash(prev_hash),
    )
    if instance_ref_:
        movement.instance_ref.CopyFrom(to_hash(instance_ref_))
    return movement


@functools.lru_cache(maxsize=4096)
def _catalog_hash(formal: bytes) -> str:
    """The local hash of a kind in catalog form, by its serialized parts (cached)."""
    from protos import celaut_pb2
    from src.utils import descriptor_file
    descriptor = celaut_pb2.Descriptor.FromString(formal)
    return descriptor_file.local_hash(descriptor)


def _kind_hash(descriptor, bibliography=None) -> str:
    """The local hash of the descriptor of a kind: its structure, with no tags and no prose."""
    from protos import celaut_pb2
    from src.utils import descriptor_file
    if bibliography is None:
        return _catalog_hash(celaut_pb2.Descriptor(formal=parts_of(descriptor)).SerializeToString())
    return descriptor_file.local_hash(descriptor, bibliography)


def message_hash(movement, bibliography=None) -> str:
    """The hash of a ``BalanceMovement``: blake2b-256 of ``celaut-balance-movement:``
    and the canonical encoding of the movement, with its ``prev_hash``.

    The descriptor of the kind is not hashed as it stands: its references index the
    bibliography of the artifact that holds the movement, and the writer chooses that
    order. The hash holds the local hash of its structure (``descriptor_file.local_hash``)
    in its place, with no tags and no prose. So the hash of a movement is the same in every
    bibliography. ``bibliography`` is the one of the artifact that holds the movement.
    ``None`` says that the movement is in catalog form (a movement that this node built).
    A bibliography that breaks a rule raises ``FormalPartsError`` (a ``ValueError``).
    """
    from protos import celaut_pb2
    canonical = celaut_pb2.BalanceMovement()
    canonical.CopyFrom(movement)
    digest = _kind_hash(movement.kind.descriptor, bibliography)
    canonical.kind.ClearField("descriptor")
    parts_of(canonical.kind.descriptor).add().text = digest.encode("ascii")
    data = canonical.SerializeToString(deterministic=True)
    return hashlib.blake2b(_MOVEMENT_PREFIX.encode("utf-8") + data, digest_size=32).hexdigest()


def to_catalog_form(statement, bibliography):
    """A copy of ``statement`` (a ``BalanceStatement`` in the artifact whose bibliography is
    ``bibliography``) with the kind of each movement in catalog form, so that the code that
    reads rows needs no bibliography. :func:`message_hash` gives the same hash for the copy
    as for the movement in the artifact. A kind that this node does not know gets an empty
    descriptor: its hash changes, so a chain that holds such a movement does not verify. A
    bibliography that breaks a rule raises ``FormalPartsError`` (a ``ValueError``).
    """
    from protos import celaut_pb2
    copy = celaut_pb2.BalanceStatement()
    copy.CopyFrom(statement)
    for movement in copy.movements:
        if not len(parts_of(movement.kind.descriptor)):
            continue
        stem = None
        if bibliography is not None:
            from src.utils import descriptor_file
            stem = _stems_by_hash().get(descriptor_file.local_hash(movement.kind.descriptor, bibliography))
        else:
            stem = _stems_by_hash().get(_kind_hash(movement.kind.descriptor))
        movement.kind.ClearField("descriptor")
        if stem is not None:
            movement.kind.descriptor.CopyFrom(celaut_pb2.Descriptor.FromString(_kind_descriptor(stem)))
    return copy


def movement_hash(prev_hash: str, seq: int, ts: int, amount_mu, balance_after_mu,
                  kind: str, instance_ref_: Optional[str], detail) -> str:
    """The hash of a row: the hash of its ``BalanceMovement`` (:func:`message_hash`)."""
    return message_hash(movement_message(prev_hash, seq, ts, amount_mu, balance_after_mu,
                                         kind, instance_ref_, detail))

# 0 keeps the statements for ever. A statement of a descendant can be asked for at any
# time, for as long as the instance lives or anything below it lives (#631).
DEFAULT_RETENTION_DAYS = 0
# The age for the records that are not statements (start attempts, top-up reservations,
# failed reads), when ``RETENTION_DAYS`` is 0.
DEFAULT_HOUSEKEEPING_DAYS = 30
DEFAULT_MIN_PEER_RETENTION_DAYS = 7
DEFAULT_MAX_STATEMENT_PAGES_PER_TICK = 4
DEFAULT_STATEMENT_READ_EVERY_TICKS = 30
DEFAULT_MAX_STATEMENT_ROWS = 1000
DEFAULT_MAX_DESCENDANT_DEPTH = 8
DEFAULT_MAX_DESCENDANT_ACCOUNTS = 200


class NoSuchAccount(Exception):
    """No client, live local instance or live delegated instance has this id."""


class InsufficientBalance(Exception):
    """The account does not hold the amount, and the node does not allow debt."""


@dataclass(frozen=True)
class Movement:
    """One movement to write with a new account, in order."""
    kind: str
    amount_mu: int
    instance_token: Optional[str] = None
    detail: Optional[Mapping[str, Any]] = None


def canonical_detail(detail: Optional[Mapping[str, Any]]) -> Optional[str]:
    """The cause of a movement as the text that is stored and signed.

    Sorted keys and no spaces, so the same cause is always the same bytes. MU values
    go in as strings: a balance can exceed what a JSON reader holds in an integer.
    """
    if not detail:
        return None
    return json.dumps(detail, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def _positive_int(key: str, default: int) -> int:
    try:
        value = int(env_manager.get(key, default))
    except (TypeError, ValueError):
        return default
    return value if value > 0 else default


def retention_days() -> int:
    """``ledger.RETENTION_DAYS``: the days that the rows of a dead account are kept after
    its last row. 0 (the default) keeps them for ever.

    The rows of a live account, and of an account with a live descendant at any depth, are
    never deleted, whatever this says (``SQLConnection.prune_balance_movements``).
    """
    try:
        days = int(env_manager.get("ledger.RETENTION_DAYS", DEFAULT_RETENTION_DAYS))
    except (TypeError, ValueError):
        return DEFAULT_RETENTION_DAYS
    return days if days > 0 else 0


def link_horizon(now: Optional[int] = None) -> int:
    """The oldest date at which a peer may have linked a ref for this node to ask that peer
    about it: 0 (no limit) when the statements are kept for ever, else ``now`` less
    ``RETENTION_DAYS``. A link is a fact of a chain that this node keeps as long as the
    chain, so it does not run out sooner."""
    days = retention_days()
    if not days:
        return 0
    return int(time.time() if now is None else now) - days * 86400


def housekeeping_days() -> int:
    """The age after which a record that is not a statement is deleted: the retention, or
    ``DEFAULT_HOUSEKEEPING_DAYS`` when the statements are kept for ever."""
    return retention_days() or DEFAULT_HOUSEKEEPING_DAYS


def min_peer_retention_days() -> int:
    """``ledger.MIN_PEER_RETENTION_DAYS``: the retention that a peer is held to.

    A peer announces how long it keeps its rows. A gap in its statement is excused by
    that retention, and a peer that announces none would excuse any gap.
    """
    return _positive_int("ledger.MIN_PEER_RETENTION_DAYS", DEFAULT_MIN_PEER_RETENTION_DAYS)


def max_statement_pages_per_tick() -> int:
    """``ledger.MAX_STATEMENT_PAGES_PER_TICK``: the pages that one tick reads of an account."""
    return _positive_int("ledger.MAX_STATEMENT_PAGES_PER_TICK", DEFAULT_MAX_STATEMENT_PAGES_PER_TICK)


def statement_read_every_ticks(tick_seconds: float) -> int:
    """``ledger.STATEMENT_READ_EVERY_TICKS``: the ticks between two reads of our account on
    a peer.

    A read is a purchase, so it is not made at every tick. The rows are kept for the
    retention of the peer, and reading less often only delays a detection. The interval
    is held to a tenth of the shortest retention that a peer is held to: a node that read
    too rarely would meet gaps that its own slowness caused.
    """
    every = _positive_int("ledger.STATEMENT_READ_EVERY_TICKS", DEFAULT_STATEMENT_READ_EVERY_TICKS)
    longest = (min_peer_retention_days() * 86400) / 10
    return max(1, min(every, int(longest // max(float(tick_seconds), 1.0))))


def max_statement_rows() -> int:
    """``ledger.MAX_STATEMENT_ROWS``: the most rows that one statement returns."""
    return _positive_int("ledger.MAX_STATEMENT_ROWS", DEFAULT_MAX_STATEMENT_ROWS)


def max_descendant_depth() -> int:
    """``ledger.MAX_DESCENDANT_DEPTH``: how many levels below an account a read looks."""
    return _positive_int("ledger.MAX_DESCENDANT_DEPTH", DEFAULT_MAX_DESCENDANT_DEPTH)


def max_descendant_accounts() -> int:
    """``ledger.MAX_DESCENDANT_ACCOUNTS``: how many accounts one read looks at."""
    return _positive_int("ledger.MAX_DESCENDANT_ACCOUNTS", DEFAULT_MAX_DESCENDANT_ACCOUNTS)
