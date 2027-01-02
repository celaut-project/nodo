from __future__ import annotations
import datetime
import os
import math
import uuid
import sqlite3
import time
from collections import deque
from decimal import Decimal, InvalidOperation
from hashlib import sha3_256
from threading import Lock, local
from typing import Callable, Dict, Generator, Iterable, Iterator, List, Mapping, Sequence, Tuple, Optional, Union

from google.protobuf.message import DecodeError

from src.utils import descriptor_limit, descriptor_store, uri_facts
from protos import celaut_pb2
from protos import registry_pb2
from src.database import ledger
from src.database.migrate import SIGNED_PAGE_COLUMNS
from src.utils import logger as log, logger
from src.utils.contract_xattrs import get_address, get_script, get_token_id
from src.utils.ledger_descriptors import ledger_key, ledger_name
from src.utils.payment_protocol import contract_protocol_id
from src.utils.config import ConfigManager
from src.utils.dead_instances import HIBERNATED, HIBERNATED_BY_WINDOW, HIBERNATED_OUT_OF_BALANCE
from src.utils.singleton import Singleton
from src.utils.utils import from_amount, generate_uris_by_peer_id
from src.utils.monetary import format_mu
from src.utils.short_key import short_key
from src.utils.received_signed import ReceivedSigned
from src.utils.descriptor_blocks import BlockedMessage

env_manager = ConfigManager()

CLIENT_MIN_BALANCE_MU_TO_RESET_EXPIRATION = int(
    env_manager.get("client.CLIENT_MIN_BALANCE_MU_TO_RESET_EXPIRATION", 0) or 0
)
TOTAL_REPUTATION_TOKEN_AMOUNT = int(env_manager.get("ledgers.ergo.reputation.TOTAL_REPUTATION_TOKEN_AMOUNT"))
CLIENT_EXPIRATION_TIME = env_manager.get("CLIENT_EXPIRATION_TIME")
STORAGE = env_manager.get("STORAGE")
DATABASE_FILE = env_manager.get("DATABASE_FILE")
MANAGER_ITERATION_TIME = int(env_manager.get("MANAGER_ITERATION_TIME"))

# The burn-rate average covers roughly the last hour of maintenance ticks, so the
# figure an operator reads reflects recent cost rather than an instance's whole
# lifetime. One sample is recorded per tick (MANAGER_ITERATION_TIME seconds apart),
# so the ring holds ~3600 / MANAGER_ITERATION_TIME samples; at least one so a slow
# tick never yields an empty window.
# `stopping_kind` of a stop that could not stop the VM (#949): the tick tries it again.
# `stopping_kind` of a hibernation that waits after its notice (#645). A stop replaces it.
HIBERNATION_NOTICE = "hibernate"
STOP_PENDING = "stop_pending"
STOP_PENDING_UNCREDITED = "stop_pending_uncredited"
STOP_PENDING_KINDS = (STOP_PENDING, STOP_PENDING_UNCREDITED)

CONSUMPTION_WINDOW_SECONDS = 3600
CONSUMPTION_WINDOW_SAMPLES = max(1, CONSUMPTION_WINDOW_SECONDS // max(1, MANAGER_ITERATION_TIME))


# Tables this node writes that a database created before them will not have.
#
# `migrate` runs from the setup scripts, and an operator who pulls new code and restarts
# the service never reruns it. Without these, a peer's reputation update would fail and
# roll its score back with the missing event, which is a worse outcome than the feature
# simply not being there. Everything created here is `IF NOT EXISTS`.
TRACEABILITY_TABLES = (
    "uri_slot_index",  # the published address of each live instance (#669)
    "payments",
    "reputation_events",
    "service_reputation",
    "tunnel_traffic",
    "demand_history",
    # The offers that a start used (#821). Without it no start gets the price of its offer.
    "used_offers",
    # The history of the price multiplier (#636). Without it the computed volatility of
    # the quotes is the floor, pricing.PRICE_VOLATILITY_MIN.
    "price_history",
    # A donation debt survives a restart and is paid on a later tick, so losing the
    # table loses money this node already owes. `donation_payouts` is what each wallet
    # has been credited against its share: losing it would reset every wallet's
    # entitlement to its full weight of everything ever accrued, and the next tick
    # would pay the whole history again. The last two are the on-chain credit index and
    # its scan cursor; without them the balancer reads no donations at all and silently
    # routes as though nobody had ever donated.
    "donation_accrual",
    "donation_payouts",
    "donations",
    "donation_scan_state",
    # What the ledgers say about each peer, read on the periodic tick. Without it the
    # balancer's on-chain term reads as zero for every candidate -- which is the safe
    # direction, but silently: the node would route as though nobody had ever vouched
    # for anybody.
    "onchain_opinions",
    # Chat: the conversations (`client_id#number`), their messages, and the view that
    # lists them with their peer. Without them, `Chat` would still answer, but every
    # message would vanish on the next restart with no error to say so.
    "chat_conversations",
    "chat_messages",
    "chat_threads",
    # Off-chain reputation (#652): the evidence of faults, the proofs of other nodes and
    # their scores. Without them a fault is still scored, but it is not published, and
    # the balancer reads no off-chain opinion.
    "fault_evidence",
    "fault_tombstones",
    "offchain_proofs",
    "offchain_opinions",
    # The successions of an identity (#730). Without it a node holds none, and reads every
    # new identity as a new node.
    "successions",
    "succession_conflicts",
    # Claims of synonym and of subset between descriptors (#758). Without them the
    # node compares formals by structure only.
    "descriptor_claim",
    "descriptor_claim_basis",
    "descriptor_claim_source",
    # The messages of the claims that this node published (#849).
    "claim_signed",
    # The messages of the claims of other nodes that this node got by their digest.
    "claim_fetched",
    # Where the texts of the catalogue are (#803). Without it each process hashes them again.
    "descriptor_block",
)

# The ledger tag of the rows of `onchain_opinions` that are about a pair of descriptor ids
# (#758): `<ledger>:claims`. A peer's standing never reads them.
ONCHAIN_CLAIMS_SUFFIX = ":claims"

# Columns on an existing table that a database created before them will not have.
# `ensure_tables` cannot add these -- `CREATE TABLE IF NOT EXISTS` never alters a table
# that is already there -- and a donation payout writes `payments.purpose`, so without
# this an in-place upgrade would fail to record every donation it pays.
TRACEABILITY_COLUMNS = {
    "payments": {"purpose": "TEXT DEFAULT NULL"},
    # Read by the maintenance thread (issue #594); `retire_unmetered_column` fills it
    # from the column it replaces.
    "clients": {"unlimited": "INTEGER NOT NULL DEFAULT 0"},
    # Read by every maintenance tick (issue #594), so a node upgraded in place cannot
    # wait for `nodo migrate` to add it: without it the tick would raise "no such
    # column: suspended_at" on the first sweep after the restart.
    "local_instances": {
        "suspended_at": "DATETIME DEFAULT NULL",
        "suspended_reason": "TEXT DEFAULT NULL",
        "suspended_node_fault": "INTEGER NOT NULL DEFAULT 0",
        # Written by every revive.
        "revive_count": "INTEGER NOT NULL DEFAULT 0",
        "last_revive_reason": "TEXT DEFAULT NULL",
        "last_revived_at": "DATETIME DEFAULT NULL",
        # Written by every failed revive, read by the reaper.
        "revive_failing_since": "DATETIME DEFAULT NULL",
    },
    # Read by every delegated tick (issue #594), and the signed pages of a child (#652).
    "delegated_instances": {"suspended_at": "DATETIME DEFAULT NULL",
                            **SIGNED_PAGE_COLUMNS["delegated_instances"]},
    # The last page that gave the head of a descendant (#652).
    "descendant_peers": dict(SIGNED_PAGE_COLUMNS["descendant_peers"]),
    # `peer` is a base table every install already has, so unlike a wholly new table
    # this needs an ADD COLUMN rather than ensure_tables -- without it, a node
    # upgraded in place would raise "no such column: local_client_id" on the first
    # Chat message a peer sends that names its client_id (see gateway.Chat).
    "peer": {
        "local_client_id": "TEXT DEFAULT NULL",
        # Read by every automatic-refill tick (issue #427), so it cannot wait for
        # `nodo migrate` either.
        "learned_via_gossip": "INTEGER NOT NULL DEFAULT 0",
        # Written by every failed balance read (issue #769), on the maintenance tick.
        "balance_last_error": "TEXT DEFAULT NULL",
        "balance_error_since": "DATETIME DEFAULT NULL",
    },
}


def _chat_service(row) -> Optional[dict]:
    """A chat row's shared service (issue #438), or None for an ordinary message.

    ``id`` is the registry id stored with it (None when its Metadata had no hash of
    this node's type), ``tags`` its Metadata's tags.
    """
    if row['service_metadata'] is None:
        return None
    metadata = registry_pb2.Metadata()
    try:
        metadata.ParseFromString(row['service_metadata'])
    except Exception:
        pass
    return {'id': row['service_id'], 'tags': list(metadata.hashtag.tag)}


def _mu_text(value) -> Optional[str]:
    """A MU figure as the TEXT that a MU column holds, or None for None."""
    return None if value is None else str(int(value))


# The columns that hold a serialized message with a ``Signed``, or a ``ServiceInstance``. No
# row of them holds the bytes of a bibliography: see src/utils/descriptor_store.py (#777).
# ``chat_messages.signature`` holds the hexadecimal of its bytes.
SIGNED_COLUMNS = (
    ("peer", "advertisement"),
    ("chat_messages", "signature"),
    ("delegated_instances", "start_statement"),
    ("delegated_instances", "peer_statement_raw"),
    ("descendant_peers", "head_statement"),
    ("descendant_peers", "receipt"),
    ("start_refs", "instance"),
    ("local_instances", "serialized_instance"),
    ("delegated_instances", "serialized_instance"),
    ("offchain_proofs", "proof"),
    ("claim_signed", "signed"),
    ("claim_fetched", "signed"),
    ("fault_evidence", "evidence"),
    ("successions", "by_old"),
    ("successions", "by_new"),
)


# The class of each column of SIGNED_COLUMNS that does not hold a ``Signed`` or a kept page.
_COLUMN_CLASSES = {
    "start_refs": celaut_pb2.ServiceInstance,
    "fault_evidence": celaut_pb2.FaultEvidence,
}
_PAGE_COLUMNS = ("start_statement", "peer_statement_raw", "head_statement")


def _stored_class(table: str, column: str, value: bytes):
    """The class of the message that ``value``, a value of ``table.column``, holds."""
    if column in _PAGE_COLUMNS:
        return _page_class(value)
    if column == "serialized_instance":
        return celaut_pb2.ServiceInstance
    return _COLUMN_CLASSES.get(table, celaut_pb2.Signed)


def _compact(data, cls=celaut_pb2.Signed) -> Optional[bytes]:
    if isinstance(data, ReceivedSigned):
        return descriptor_store.compact_received(data)
    if isinstance(data, BlockedMessage):
        return descriptor_store.compact_blocked(data)
    return None if data is None else descriptor_store.compact(data, cls)


def _expand(data, cls=celaut_pb2.Signed) -> Optional[bytes]:
    """The stored message, or None if this node lacks one of its descriptors. The row
    stays: the node cannot say that the message is valid, and it does not delete it."""
    if data is None:
        return None
    try:
        return descriptor_store.expand(data, cls)
    except descriptor_store.DescriptorStoreError as e:
        logger.LOGGER(f'A stored {cls.__name__} cannot be read: {e}')
        return None


def _open(data) -> Union[ReceivedSigned, celaut_pb2.Signed, None]:
    """``_expand`` of a ``Signed``, with its big texts in a file
    (``descriptor_store.open_stored``)."""
    if data is None:
        return None
    try:
        return descriptor_store.open_stored(data)
    except (descriptor_store.DescriptorStoreError, DecodeError) as e:
        logger.LOGGER(f'A stored Signed cannot be read: {e}')
        return None


def _page_class(data):
    """A kept page is a ``Signed``, or a ``BalanceStatement`` when the node has no
    ``Signed`` of it (``statement_signature.page_bytes``)."""
    try:
        if celaut_pb2.Signed.FromString(bytes(data)).body:
            return celaut_pb2.Signed
    except Exception:
        pass
    return celaut_pb2.BalanceStatement


def _compact_page(data) -> Optional[bytes]:
    return None if data is None else _compact(data, _page_class(data))


def _expand_page(data) -> Optional[bytes]:
    return None if data is None else _expand(data, _page_class(data))


_transactions = local()


def in_transaction() -> bool:
    """True if this thread is in ``SQLConnection._transaction``, and thus holds the lock of
    the database. It must not wait for the lock of the descriptor store limit then
    (src/utils/descriptor_limit.py)."""
    return getattr(_transactions, "active", False)


def _compact_hex(signature: str) -> str:
    """``signature`` (the hexadecimal of a ``Signed``) by reference. A mirror stores what
    its peer sent: a text that is no hexadecimal stays as it is. A ``Signed`` that cannot
    be stored by reference is stored as a text that no reader takes as signed."""
    try:
        data = bytes.fromhex(signature)
    except ValueError:
        return signature
    try:
        return _compact(data).hex()
    except descriptor_store.DescriptorStoreFull:
        raise
    except descriptor_store.DescriptorStoreError as e:
        logger.LOGGER(f'A chat signature was not stored: {e}')
        return "unreadable"


def _chat_signature(signature: str) -> str:
    """The hexadecimal of a stored ``Signed`` of a chat entry. A text that is no hex, or a
    ``Signed`` that cannot be read, stays as a text that no reader takes as signed."""
    if not signature:
        return signature
    try:
        stored = bytes.fromhex(signature)
    except ValueError:
        return signature
    expanded = _expand(stored)
    return "unreadable" if expanded is None else expanded.hex()


def _with_fields(row, **convert) -> dict:
    out = dict(row)
    for name, function in convert.items():
        out[name] = function(out[name])
    return out


def _as_int(value) -> int:
    """A MU column read back as a whole number, defaulting to zero.

    Balances are stored as TEXT, since MU exceeds what SQLite stores as an integer,
    and a row can carry NULL where nothing was ever written. Zero is the reading that
    cannot credit anybody MU nobody paid in.
    """
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _balance_of(value) -> int:
    """A stored balance as a whole number of MU. Through Decimal, because a client row
    can hold a figure in scientific notation (see ``get_client_balance``)."""
    try:
        return int(Decimal(str(value)))
    except (InvalidOperation, ValueError, TypeError):
        return 0


def _opening_movements(balance_mu: int, movements) -> Tuple[ledger.Movement, ...]:
    """The first rows of a new instance, checked to add up to the balance it opens with."""
    movements = tuple(movements) if movements is not None \
        else (ledger.Movement(ledger.START, int(balance_mu)),)
    if sum(int(m.amount_mu) for m in movements) != int(balance_mu):
        raise ValueError(
            f"The movements of a new instance add up to "
            f"{sum(int(m.amount_mu) for m in movements)} MU, not to its balance of {balance_mu}."
        )
    return movements


# Where the balance of an account is, in the order an id is looked up: a client, a
# live local instance, a live delegated instance (by the alias its father holds).
_ACCOUNT_TABLES = (
    ("clients", "id = ?"),
    ("local_instances", "id = ? AND killed_at IS NULL"),
    ("delegated_instances", "id = ? AND killed_at IS NULL"),
)


# The same, with the dead ones: a stopped instance keeps its account and its chain until
# the retention ends, and a reader of its statement may need them.
_ACCOUNT_TABLES_WITH_DEAD = (
    ("clients", "id = ?"),
    ("local_instances", "id = ?"),
    ("delegated_instances", "id = ?"),
)


# What a payment row was *for*. NULL means an ordinary payment: a deposit a client
# paid us, or one we paid a peer. `status` is orthogonal and still says how far it got.
PAYMENT_PURPOSE_DONATION = "donation"

# How this node refers to *itself* in `contract_instance.peer_id`. Named here because
# two different conventions meet over it: the catalogue writes "LOCAL", while the
# execution balancer calls the same candidate 'local'. Anything joining the two has to
# translate, and a mismatch is silent -- it reads as "this node has no such row".
LOCAL_PEER_ID = "LOCAL"

PAYMENT_INSERT = """
    INSERT INTO payments (
        tx_id, direction, status, peer_id, account_id, deposit_token,
        ledger, contract_hash, token_id, address, amount_mu, peer_amount_mu, purpose
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""


def payment_insert_params(*, direction: str, status: str, amount_mu, tx_id=None,
                          peer_id=None, account_id=None, deposit_token=None,
                          ledger=None, contract_hash=None, token_id=None, address=None,
                          peer_amount_mu=None, purpose=None) -> tuple:
    """Bind one payment row for :data:`PAYMENT_INSERT`, in its column order.

    Shared so a donation payout can write its rows in the *same* transaction that
    decrements the debt they discharge (see :meth:`SQLConnection.settle_donations`),
    without either place restating the column list.

    ``token_id`` is the asset the payment was made *in*, which is what makes the row
    say what money moved: ``amount_mu`` is deliberately ledger-neutral, so two rows of
    one tick paying two assets on one contract would otherwise be indistinguishable.
    """
    return (tx_id, direction, status, peer_id, account_id, deposit_token,
            ledger, contract_hash, token_id, address, str(int(amount_mu)),
            None if peer_amount_mu is None else str(int(peer_amount_mu)), purpose)


def _normalized_asset(asset) -> str:
    """A token id in lowercase; anything else untouched.

    The same rule as :class:`MethodKey`, applied where the row is written. Only a 64-hex
    id is case-folded -- a reserved native symbol ("ERG") travels as advertised.
    """
    raw = str(asset or "")
    if len(raw) == 64 and all(c in "0123456789abcdefABCDEF" for c in raw):
        return raw.lower()
    return raw


def _decimal_or_zero(value) -> Decimal:
    """A stored decimal string read back, defaulting to zero.

    Zero is the reading that cannot pay out money the node does not owe, which is the
    direction an unreadable debt has to fail in.
    """
    try:
        parsed = Decimal(str(value).strip())
    except (InvalidOperation, ValueError, TypeError, AttributeError):
        return Decimal(0)
    if not parsed.is_finite():
        return Decimal(0)
    return parsed


def _plain(value: Decimal) -> str:
    """A Decimal as a plain decimal string -- never scientific notation.

    The debt round-trips through a TEXT column and is read back by other processes
    (the TUI reads the database directly), so "1E-8" would be a different string for
    the same number and an integer cast of it would be zero.
    """
    return format(value.normalize() if value else Decimal(0), "f")


def _ensure_traceability_tables(connection) -> None:
    try:
        from src.database.migrate import (
            ensure_columns,
            ensure_tables,
            forget_peer_rates_per_whole_unit,
            name_the_network_in_ledger_tags,
            remove_old_descriptor_rows,
            retire_unmetered_column,
            backfill_uri_slot_index,
        )

        cursor = connection.cursor()
        ensure_tables(cursor, TRACEABILITY_TABLES)
        backfill_uri_slot_index(cursor)
        # `clients.unmetered` became `clients.unlimited` (issue #594); like the rest of
        # this, it cannot wait for `nodo migrate` after an in-place upgrade. First, so
        # that it is the one that adds the new column and copies the old values into it.
        retire_unmetered_column(cursor)
        for table, columns in TRACEABILITY_COLUMNS.items():
            ensure_columns(cursor, table, columns)
        # The restart after pulling new code is the only upgrade path (see above), so
        # the one-shot rate migration runs here too, not only from `migrate`.
        forget_peer_rates_per_whole_unit(cursor)
        name_the_network_in_ledger_tags(cursor)
        remove_old_descriptor_rows(cursor)
        connection.commit()
    except Exception as e:
        # A read-only or otherwise unusable database is the node's problem to report
        # elsewhere; it must not stop this constructor, which runs at import time.
        logger.LOGGER(f'Could not ensure the traceability tables exist: {e}')


def _local_capacity_changed() -> None:
    """A local instance started, stopped or was resized: the room this node reported is stale."""
    from src.utils.tools.query_cache import QueryCache
    QueryCache().invalidate("GetResourceAvailability")


def _token_shares(scores: Dict[str, int], tokens: int) -> Dict[str, int]:
    """``tokens`` shared among the peers in proportion to the absolute values of their
    ``scores``, each share with the sign of its score. The absolute values of the shares
    add to ``tokens`` exactly (largest remainder). A peer whose share is 0 is left out, so
    the result is empty if each score is 0."""
    total = sum(abs(score) for score in scores.values())
    if not total:
        return {}
    parts = {peer: divmod(abs(score) * tokens, total) for peer, score in scores.items()}
    shares = {peer: int(whole) for peer, (whole, _) in parts.items()}
    by_remainder = sorted(parts, key=lambda peer: parts[peer][1], reverse=True)
    for peer in by_remainder[:tokens - sum(shares.values())]:
        shares[peer] += 1
    return {peer: share if scores[peer] > 0 else -share
            for peer, share in shares.items() if share}


class SQLConnection(metaclass=Singleton):
    _connection = None
    _lock = Lock()
    # Per-instance ring of the last CONSUMPTION_WINDOW_SAMPLES burn-rate samples (MU
    # per second). Only the running average is persisted; this in-memory window is what
    # that average is computed over. Guarded by its own lock so recording a sample
    # never contends with a database write holding _lock.
    _consumption_lock = Lock()
    _consumption_windows: Dict[str, deque] = {}

    def __init__(self):
        """Initializes the SQLConnection, ensuring storage directory and establishing a database connection."""
        if not os.path.exists(STORAGE):
            os.makedirs(STORAGE)
        if SQLConnection._connection is None:
            # `timeout`: the CLI writes to the same file from another process, and a
            # writer waits for the lock instead of failing with `database is locked`.
            SQLConnection._connection = sqlite3.connect(
                DATABASE_FILE, check_same_thread=False, timeout=30
            )
            SQLConnection._connection.row_factory = sqlite3.Row
            _ensure_traceability_tables(SQLConnection._connection)

    def _execute(self, query: str, params=()) -> sqlite3.Cursor:
        """
        Executes a query with the given parameters, ensuring thread safety.

        Args:
            query (str): The SQL query to execute.
            params (tuple): The parameters to bind to the query.

        Returns:
            sqlite3.Cursor: The cursor for the executed query.
        """
        with SQLConnection._lock:
            try:
                # Create a new cursor for each execution
                cursor = SQLConnection._connection.cursor()
                cursor.execute(query, params)
                SQLConnection._connection.commit()
                return cursor
            except sqlite3.Error as e:
                SQLConnection._connection.rollback()
                raise e

    def _execute2(self, query_or_queries, params=()) -> sqlite3.Cursor:
        """
        Executes a query or a list of queries with the given parameters, ensuring thread safety.

        Args:
            query_or_queries: Either a single SQL query string or a list of (query, params) tuples
            params (tuple): The parameters to bind to the query (only used for single query)

        Returns:
            sqlite3.Cursor: The cursor for the executed query(ies).
        """
        with SQLConnection._lock:
            try:
                cursor = SQLConnection._connection.cursor()
                
                # Check if it's a single query or multiple queries
                if isinstance(query_or_queries, str):
                    # Single query execution
                    cursor.execute(query_or_queries, params)
                elif isinstance(query_or_queries, list):
                    # Multiple queries execution (batch)
                    cursor.execute('BEGIN TRANSACTION')
                    try:
                        for query_item in query_or_queries:
                            if isinstance(query_item, tuple):
                                query, query_params = query_item
                                cursor.execute(query, query_params)
                            else:
                                # Assume it's just a query string without parameters
                                cursor.execute(query_item, ())
                        cursor.execute('COMMIT')
                    except sqlite3.Error as batch_error:
                        cursor.execute('ROLLBACK')
                        raise batch_error
                else:
                    raise ValueError("query_or_queries must be either a string or a list of (query, params) tuples")
                
                SQLConnection._connection.commit()
                return cursor
                
            except sqlite3.Error as e:
                SQLConnection._connection.rollback()
                raise e

    # Balances (#570)
    #
    # Every write of a balance goes through `_move`, inside `_transaction`: the balance
    # and its row of `balance_movements` are one fact, so they are written together or
    # not at all, and the rows of an account add up to its balance.

    def _transaction(self, work: Callable[[sqlite3.Cursor], object]):
        """Run ``work`` with a cursor, under the connection lock, as one transaction.

        The transaction takes the write lock of the database before the first read
        (``BEGIN IMMEDIATE``). The lock of this class is the lock of one process, and
        the CLI (``credit_client``, ``burnall``, ``pay``) writes from another: with the
        default, a transaction begins at its first write, and a balance or a seq that
        ``work`` read before it could be stale by then.
        """
        with SQLConnection._lock:
            connection = SQLConnection._connection
            try:
                if connection.in_transaction:
                    connection.commit()
                connection.execute('BEGIN IMMEDIATE')
                _transactions.active = True
                result = work(connection.cursor())
                connection.commit()
                return result
            except Exception:
                connection.rollback()
                raise
            finally:
                _transactions.active = False

    @staticmethod
    def _append_movement(cursor, account_id: str, amount_mu: int, balance_after_mu: int,
                         kind: str, instance_token: Optional[str] = None,
                         detail: Optional[Mapping] = None) -> int:
        """Write the next row of ``account_id`` and return its seq.

        The row hangs from the one before it: ``prev_hash`` is its hash, or the genesis
        hash of the account for the first row. ``instance_token`` is the token of the
        instance that the row concerns; the row keeps only its ``instance_ref``.
        """
        if kind not in ledger.KINDS:
            raise ValueError(f"Unknown kind of movement: {kind!r}")
        last = cursor.execute(
            'SELECT seq, hash FROM balance_movements WHERE account_id = ? '
            'ORDER BY seq DESC LIMIT 1', (account_id,)
        ).fetchone()
        seq = int(last[0]) + 1 if last else 1
        prev_hash = last[1] if last else ledger.genesis_hash(account_id)
        ts = int(time.time())
        ref = ledger.instance_ref(instance_token) if instance_token else None
        text = ledger.canonical_detail(detail)
        cursor.execute('''
            INSERT INTO balance_movements
                (account_id, seq, ts, amount_mu, balance_after_mu, kind, instance_ref,
                 detail, prev_hash, hash)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (account_id, seq, ts, str(int(amount_mu)), str(int(balance_after_mu)), kind,
              ref, text, prev_hash,
              ledger.movement_hash(prev_hash, seq, ts, amount_mu, balance_after_mu, kind,
                                   ref, text)))
        return seq

    def _move(self, cursor, account_id: str, amount_mu: int, kind: str, *,
              allow_debt: bool = True, instance_token: Optional[str] = None,
              detail: Optional[Mapping] = None, write_zero: bool = False) -> Optional[int]:
        """Add ``amount_mu`` (signed) to the balance of ``account_id``, with its row.

        Returns the seq of the row, or None for an amount of 0: nothing moved, so
        nothing is written, unless ``write_zero`` asks for a row that only says something. Raises ``NoSuchAccount``, or ``InsufficientBalance`` for a
        charge that leaves the balance below 0 when ``allow_debt`` is off.
        """
        amount_mu = int(amount_mu)
        for table, where in _ACCOUNT_TABLES:
            columns = "balance_mu, last_usage" if table == "clients" else "balance_mu"
            row = cursor.execute(
                f'SELECT {columns} FROM {table} WHERE {where}', (account_id,)
            ).fetchone()
            if row is not None:
                break
        else:
            raise ledger.NoSuchAccount(account_id)
        if amount_mu == 0 and not write_zero:
            return None
        balance_mu = _balance_of(row['balance_mu']) + amount_mu
        if amount_mu < 0 and balance_mu < 0 and not allow_debt:
            raise ledger.InsufficientBalance(
                f"{account_id} holds {format_mu(balance_mu - amount_mu)}, "
                f"needed {format_mu(-amount_mu)}."
            )
        if table == "clients":
            last_usage = row['last_usage']
            # A funded client is an active one: topping up past the threshold clears
            # the expiry clock, and spending down to zero starts it.
            if amount_mu > 0 and last_usage and balance_mu >= CLIENT_MIN_BALANCE_MU_TO_RESET_EXPIRATION:
                last_usage = None
            elif amount_mu < 0 and balance_mu == 0 and last_usage is None:
                last_usage = time.time()
            cursor.execute(
                'UPDATE clients SET balance_mu = ?, last_usage = ? WHERE id = ?',
                (str(balance_mu), last_usage, account_id),
            )
        else:
            cursor.execute(
                f'UPDATE {table} SET balance_mu = ? WHERE {where}', (str(balance_mu), account_id)
            )
        return self._append_movement(
            cursor, account_id, amount_mu, balance_mu, kind, instance_token, detail
        )

    def move_balance(self, account_id: str, amount_mu: int, kind: str, *,
                     allow_debt: bool = True, instance_token: Optional[str] = None,
                     detail: Optional[Mapping] = None,
                     write_zero: bool = False) -> Optional[int]:
        """Add ``amount_mu`` (signed) to the balance of a client or an instance.

        ``kind``, ``instance_token`` and ``detail`` are the row of the ledger that says
        why. Returns the seq of the row (None for 0). Raises ``ledger.NoSuchAccount``
        and ``ledger.InsufficientBalance``; see ``_move``.
        """
        return self._transaction(lambda cursor: self._move(
            cursor, account_id, amount_mu, kind, allow_debt=allow_debt,
            instance_token=instance_token, detail=detail, write_zero=write_zero,
        ))

    def replace_charge(self, account_id: str, seq: Optional[int], old_mu: int, new_mu: int,
                       allow_debt: bool = True,
                       detail: Optional[Mapping] = None) -> Optional[int]:
        """Give back the ``child_start`` ``seq`` of ``old_mu`` and take one of ``new_mu``,
        in one transaction: a ``refund`` row, then a ``child_start`` row (#904).

        So no other spend can take the money that stays charged, and a node that stops
        leaves one of the two charges. Returns the seq of the new row. Raises as
        ``_move`` does, and then the earlier charge stays.
        """
        def work(cursor):
            self._move(cursor, account_id, int(old_mu), ledger.REFUND,
                       detail=None if seq is None else {"refunds_seq": str(seq)})
            # A cheaper charge gives money back: an account in debt can do that.
            return self._move(cursor, account_id, -int(new_mu), ledger.CHILD_START,
                              allow_debt=allow_debt or int(new_mu) <= int(old_mu),
                              detail=detail)

        return self._transaction(work)

    def record_tunnel_close(self, account_id: str, detail: Mapping) -> Optional[int]:
        """Write the row that anchors the ``close`` receipt of a tunnel stream (#419).

        The row moves nothing: its ``detail`` holds the digest of the receipt. Returns its
        seq, or None when there is no live account of that id (the stream is paid by
        none, or the account stopped).
        """
        try:
            return self._transaction(lambda cursor: self._move(
                cursor, account_id, 0, ledger.TUNNEL, detail=detail, write_zero=True))
        except ledger.NoSuchAccount:
            return None

    def transfer(self, source_id: str, target_id: str, amount_mu: int, kind: str, *,
                 child: str, allow_debt: bool = False,
                 detail: Optional[Mapping] = None) -> None:
        """Move ``amount_mu`` from one account to another: two rows, one transaction.

        For ``ModifyDeposit`` between an instance and its father. ``child`` is the
        instance: the row of the father names it, as every row of a father about a
        child does. Raises as ``_move`` does, and then neither balance moved.
        """
        def work(cursor):
            self._move(cursor, source_id, -int(amount_mu), kind, allow_debt=allow_debt,
                       instance_token=None if source_id == child else child, detail=detail)
            self._move(cursor, target_id, int(amount_mu), kind,
                       instance_token=None if target_id == child else child, detail=detail)

        self._transaction(work)

    def _append_opening(self, cursor, account_id: str, movements) -> None:
        """Write the first rows of a new account, with the balance after each."""
        balance_mu = 0
        for movement in movements:
            if int(movement.amount_mu) == 0:
                continue
            balance_mu += int(movement.amount_mu)
            self._append_movement(cursor, account_id, int(movement.amount_mu), balance_mu,
                                  movement.kind, movement.instance_token, movement.detail)

    def bind_child(self, account_id: str, starts_seq: int, instance_token: str,
                   service_id: Optional[str] = None) -> int:
        """Say that the child of a ``child_start`` exists: write a ``child_bound`` row.

        A start charges the father before the child exists, and a row is never
        changed, so the child comes in a row of its own: it moves nothing, names the
        child by ``instance_ref`` and the ``child_start`` by ``detail.starts_seq``.
        ``service_id`` (hex) goes in ``detail.service_id``: a reader of the statement of
        an ancestor knows which API each descendant has (#631).
        Returns the seq of the new row.
        """
        detail = {"starts_seq": str(int(starts_seq))}
        if service_id:
            detail["service_id"] = str(service_id)

        def work(cursor):
            row = cursor.execute(
                'SELECT balance_after_mu FROM balance_movements WHERE account_id = ? '
                'ORDER BY seq DESC LIMIT 1', (account_id,)
            ).fetchone()
            if row is None:
                raise ledger.NoSuchAccount(account_id)
            return self._append_movement(
                cursor, account_id, 0, _balance_of(row['balance_after_mu']), ledger.CHILD_BOUND,
                instance_token=instance_token, detail=detail,
            )

        return self._transaction(work)

    def settle_stop(self, account_id: str, reason: str, *, delegated: bool = False,
                    father_id: Optional[str] = None, credit: bool = True,
                    tick_mu: Optional[int] = None) -> Optional[int]:
        """Settle a stopped instance in one transaction: refund, then mark it dead.

        What the instance has left goes back to its father, and the instance dies, as
        one fact. The balance is read inside the transaction, so a charge of a tick or a
        tunnel that lands meanwhile is either before it (and the father gets less) or
        after the death (and is refused): no MU are made out of a stale read.

        The chain of the instance ends with a ``stop`` row (amount 0): its
        ``detail.reason`` is ``reason``, and ``detail.leftover`` is the leftover.
        ``tick_mu`` (an instance stopped ``out_of_balance``) goes in ``detail.tick``: the
        price of the maintenance tick that the instance could not pay. A reader then
        knows that a leftover below it is not a fault (#631).

        Two rows when the father gets the leftover: a negative ``refund`` on the
        instance, a positive one on the father, who names the instance. The instance
        dies with nothing on it, unless it was in debt, which stays as it was. When
        the father is dead, the leftover goes to the nearest live ancestor (#691). When
        there is none the instance still dies, and its ``refund`` says
        ``detail.lost = father_gone``; with ``credit`` off, ``detail.to = caller``, and
        the figure is for the caller of ``stop_instance`` to settle.

        ``account_id`` is the id of the account: the instance id of a local instance,
        or the alias of a delegated one.

        Returns the leftover (0 if there was none), or None when the instance was
        dead already or does not exist.
        """
        table, where = (
            ("delegated_instances", "id = ? AND killed_at IS NULL") if delegated
            else ("local_instances", "id = ? AND killed_at IS NULL")
        )

        def work(cursor):
            row = cursor.execute(
                f'SELECT balance_mu FROM {table} WHERE {where}', (account_id,)
            ).fetchone()
            if row is None:
                return None
            leftover = max(_balance_of(row['balance_mu']), 0)
            if leftover > 0:
                receiver = self._live_ancestor(cursor, father_id) if credit else None
                detail = None
                if not credit:
                    detail = {"to": "caller"}
                elif receiver is None:
                    detail = {"lost": "father_gone"}
                self._move(cursor, account_id, -leftover, ledger.REFUND, detail=detail)
                if receiver is not None:
                    self._move(cursor, receiver, leftover, ledger.REFUND,
                               instance_token=account_id)
            # The last row of the chain: the cause and the balance that stays. It moves
            # nothing, so no reader counts it as a charge.
            stop_detail = {"reason": str(reason), "leftover": str(leftover)}
            if tick_mu is not None:
                stop_detail["tick"] = str(int(tick_mu))
            self._append_movement(
                cursor, account_id, 0, _balance_of(row['balance_mu']) - leftover,
                ledger.STOP, detail=stop_detail,
            )
            cursor.execute(
                f'UPDATE {table} SET killed_at = CURRENT_TIMESTAMP, death_reason = ? WHERE {where}',
                (reason, account_id),
            )
            return leftover

        leftover = self._transaction(work)
        if leftover is not None and not delegated:
            self._forget_consumption(account_id)
        return leftover

    def get_stop_leftover(self, account_id: str) -> Optional[int]:
        """The leftover that ``settle_stop`` took from a stopped instance, or None if the
        account has no ``stop`` row: the instance is not stopped."""
        row = self._execute(
            'SELECT detail FROM balance_movements WHERE account_id = ? AND kind = ? '
            'ORDER BY seq DESC LIMIT 1', (account_id, ledger.STOP)
        ).fetchone()
        return None if row is None else int(ledger.detail_of(row[0])["leftover"])

    @staticmethod
    def _live_ancestor(cursor, account_id: Optional[str]) -> Optional[str]:
        """The first account from ``account_id`` upwards that still exists, or None.

        ``account_id`` itself when it exists. If it stopped, its father, and so on, as
        ``payable_account`` does for a payment (#630). The walk stops after 16 steps.
        """
        for _ in range(16):
            if not account_id:
                return None
            if SQLConnection._account_exists(cursor, account_id):
                return account_id
            account_id = next((
                row['father_id']
                for table in ("local_instances", "delegated_instances")
                for row in [cursor.execute(
                    f'SELECT father_id FROM {table} WHERE id = ?', (account_id,)
                ).fetchone()]
                if row is not None
            ), None)
        return None

    def account_exists(self, account_id: Optional[str]) -> bool:
        """Whether a client, a live local instance or a live delegated one has this id."""
        if not account_id:
            return False
        return self._transaction(lambda cursor: self._account_exists(cursor, account_id))

    @staticmethod
    def _account_exists(cursor, account_id: str, with_dead: bool = False) -> bool:
        for table, where in (_ACCOUNT_TABLES_WITH_DEAD if with_dead else _ACCOUNT_TABLES):
            if cursor.execute(f'SELECT 1 FROM {table} WHERE {where}', (account_id,)).fetchone():
                return True
        return False

    def _forget_consumption(self, id: str, killed: bool = True) -> None:
        """What a local instance leaves when it dies: its burn-rate rows and window.

        ``killed`` is whether this call killed it: only then the room it freed changes.
        """
        if killed:
            _local_capacity_changed()
        self._execute('DELETE FROM instance_consumption WHERE instance_id = ?', (id,))
        self._execute('DELETE FROM instance_energy WHERE instance_id = ?', (id,))
        with SQLConnection._consumption_lock:
            SQLConnection._consumption_windows.pop(id, None)

    def balance_statement(self, account_id: str, payer_id: str, *, from_seq: int = 0,
                          to_seq: int = 0, max_rows: int = 0,
                          price: Callable[[int], int] = lambda rows: 0,
                          allow_debt: bool = True, with_dead: bool = False) -> dict:
        """Charge ``payer_id`` for a statement of ``account_id`` and read it, in one go.

        ``with_dead`` lets the read reach an instance that has stopped. Its chain ends
        with the ``stop`` row, and its balance is the one that stays after the refund.

        The rows are those with a seq from ``from_seq`` (0: none, only the head of the
        account) to ``to_seq`` (0: up to the head), in ascending order, and never more
        than ``max_rows``: when there are more, they are the first ones, and the caller
        asks again from the last seq it got. ``price`` gives the cost for a number of
        rows returned. It is charged to ``payer_id`` as a ``statement_query`` row, in
        the same transaction as the read.

        When the payer reads its own account and the answer reaches the head, that
        charge is the last row and the new head: the statement adds up to the balance at
        the moment of the answer. The charge is not counted in ``max_rows``. When the
        answer stops short of the head, the charge is only in the head, and the next
        page has it.

        Returns ``{"movements": [...], "balance_mu": int, "head_seq": int,
        "head_hash": str, "oldest_seq": int, "ts": int}``. Raises
        ``ledger.NoSuchAccount`` and ``ledger.InsufficientBalance``.
        """
        def work(cursor):
            now = int(time.time())
            if not self._account_exists(cursor, account_id, with_dead):
                raise ledger.NoSuchAccount(account_id)
            columns = ('seq, ts, amount_mu, balance_after_mu, kind, instance_ref, detail, '
                       'prev_hash, hash')
            head = cursor.execute(
                'SELECT MAX(seq) FROM balance_movements WHERE account_id = ?', (account_id,)
            ).fetchone()[0] or 0
            own = account_id == payer_id
            rows = []
            if int(from_seq) > 0:
                where, params = ('account_id = ? AND seq >= ?',
                                 [account_id, int(from_seq)])
                if int(to_seq) > 0:
                    where += ' AND seq <= ?'
                    params.append(int(to_seq))
                rows = [dict(row) for row in cursor.execute(
                    f'SELECT {columns} FROM balance_movements WHERE {where} '
                    f'ORDER BY seq ASC LIMIT ?', (*params, int(max_rows) if max_rows > 0 else -1),
                ).fetchall()]
            seq = self._move(
                cursor, payer_id, -int(price(len(rows) + (1 if own else 0))),
                ledger.STATEMENT_QUERY, allow_debt=allow_debt,
                instance_token=None if own else account_id,
                # The range names the read: a reader whose answer was lost finds the
                # charge of that read by it, and prices it by the rows before it.
                detail={"rows": str(len(rows)), "from_seq": str(int(from_seq)),
                        "to_seq": str(int(to_seq))},
            )
            reaches_head = (rows[-1]["seq"] == head) if rows else int(from_seq) > head
            if (own and seq is not None and int(from_seq) > 0 and int(from_seq) <= seq
                    and reaches_head and (int(to_seq) == 0 or int(to_seq) >= seq)):
                rows.append(dict(cursor.execute(
                    f'SELECT {columns} FROM balance_movements '
                    f'WHERE account_id = ? AND seq = ?', (account_id, seq),
                ).fetchone()))
            last = cursor.execute(
                'SELECT seq, hash FROM balance_movements WHERE account_id = ? '
                'ORDER BY seq DESC LIMIT 1', (account_id,)
            ).fetchone()
            oldest = cursor.execute(
                'SELECT MIN(seq) FROM balance_movements WHERE account_id = ?',
                (account_id,)
            ).fetchone()[0] or 0
            for table, where_account in (
                    _ACCOUNT_TABLES_WITH_DEAD if with_dead else _ACCOUNT_TABLES):
                balance_row = cursor.execute(
                    f'SELECT balance_mu FROM {table} WHERE {where_account}', (account_id,)
                ).fetchone()
                if balance_row is not None:
                    break
            return {"movements": rows, "balance_mu": _balance_of(balance_row['balance_mu']),
                    "head_seq": int(last['seq']) if last else 0,
                    "head_hash": last['hash'] if last else ledger.genesis_hash(account_id),
                    "oldest_seq": int(oldest), "ts": now}

        return self._transaction(work)

    def find_descendant(self, root_id: str, wanted_ref: str, max_depth: int,
                        max_accounts: int) -> dict:
        """Look for the account that ``wanted_ref`` names below ``root_id``.

        ``wanted_ref`` is an ``instance_ref``. The walk goes down only through the
        ``child_bound`` rows of the chain of each account: a child that its father never
        bound is not a descendant. It goes one level at a time, and it looks at an
        account once, so a loop in the data ends it. It stops at ``max_depth`` levels
        and at ``max_accounts`` accounts. Stopped instances are part of the walk.

        Returns ``{"found": row or None, "asked": [rows]}``. A row has ``id``,
        ``kind`` ("local" or "delegated"), ``alive``, ``killed_at``, ``service_id``,
        ``token_delegation`` and ``peer_id`` (the last two for a delegated instance
        only). ``asked`` holds the
        delegated instances, live or stopped, met on the way, when ``found`` is None: the node has
        no chain below them, and their peers may.
        """
        seen = {root_id}
        level = [root_id]
        asked: List[dict] = []
        for _ in range(int(max_depth)):
            next_level: List[str] = []
            for account in level:
                children = self._children_by_ref(account)
                for (ref,) in self._execute(
                    'SELECT DISTINCT instance_ref FROM balance_movements '
                    'WHERE account_id = ? AND kind = ? AND instance_ref IS NOT NULL',
                    (account, ledger.CHILD_BOUND),
                ).fetchall():
                    child = children.get(ref)
                    if child is None or child["id"] in seen:
                        continue
                    if ref == wanted_ref:
                        return {"found": child, "asked": []}
                    if len(seen) >= int(max_accounts):
                        return {"found": None, "asked": asked}
                    seen.add(child["id"])
                    if child["kind"] == "delegated":
                        # A stopped delegated child can still hold descendants on its peer.
                        asked.append(child)
                    else:
                        next_level.append(child["id"])
            level = next_level
            if not level:
                break
        return {"found": None, "asked": asked}

    @staticmethod
    def _local_row(row) -> dict:
        return {"id": row['id'], "kind": "local", "alive": row['killed_at'] is None,
                "killed_at": row['killed_at'], "service_id": row['service_id']}

    @staticmethod
    def _delegated_row(row) -> dict:
        return {"id": row['id'], "kind": "delegated", "alive": row['killed_at'] is None,
                "killed_at": row['killed_at'], "service_id": row['service_id'],
                "token_delegation": row['token_delegation'], "peer_id": row['peer_id']}

    def _children_by_ref(self, father_id: str) -> Dict[str, dict]:
        """The instances of ``father_id``, live or stopped, by their ``instance_ref``."""
        children: Dict[str, dict] = {}
        for row in self._execute(
                'SELECT id, killed_at, service_id FROM local_instances WHERE father_id = ?',
                (father_id,)):
            children[ledger.instance_ref(row['id'])] = self._local_row(row)
        for row in self._execute(
                'SELECT id, killed_at, service_id, token_delegation, peer_id '
                'FROM delegated_instances WHERE father_id = ?', (father_id,)):
            children[ledger.instance_ref(row['id'])] = self._delegated_row(row)
        return children

    def get_delegated_instance_by_alias(self, alias: str,
                                        with_dead: bool = False) -> Optional[dict]:
        """A delegated instance by the alias its father holds: ``id``, ``kind``,
        ``alive``, ``killed_at``, ``service_id``, ``token_delegation`` and ``peer_id``.
        It answers for a live instance, and with ``with_dead`` also for one that
        stopped. None when there is none."""
        row = self._execute(
            'SELECT id, killed_at, service_id, token_delegation, peer_id '
            'FROM delegated_instances WHERE id = ?'
            + ('' if with_dead else ' AND killed_at IS NULL'), (alias,)).fetchone()
        return None if row is None else self._delegated_row(row)

    def get_instance_row(self, instance_id: str) -> Optional[dict]:
        """A local or a delegated instance of this node, live or stopped, by the token
        that its father holds, as ``find_descendant`` gives a row. None for any other id."""
        row = self._execute(
            'SELECT id, killed_at, service_id FROM local_instances WHERE id = ?',
            (instance_id,)).fetchone()
        if row is not None:
            return self._local_row(row)
        return self.get_delegated_instance_by_alias(instance_id, with_dead=True)

    def delegated_account_exists(self, account_id: str) -> bool:
        """Whether ``account_id`` is a live instance that this node delegated to a peer."""
        return self._execute(
            'SELECT 1 FROM delegated_instances WHERE id = ? AND killed_at IS NULL', (account_id,)
        ).fetchone() is not None

    # The accounts whose rows are never deleted: a client, an instance that lives, and every
    # father, at any depth, of an instance that lives. A father that is dead stays while
    # anything below it lives, because an ancestor can ask for the statement of a
    # descendant at any time (#631). ``UNION`` ends a loop in the data.
    _PROTECTED_ACCOUNTS = '''
        WITH RECURSIVE instances (id, father_id, alive) AS (
            SELECT id, father_id, killed_at IS NULL FROM local_instances
            UNION ALL
            SELECT id, father_id, killed_at IS NULL FROM delegated_instances
        ), protected (id) AS (
            SELECT id FROM clients
            UNION
            SELECT id FROM instances WHERE alive
            UNION
            SELECT instances.father_id FROM instances
            JOIN protected ON instances.id = protected.id
            WHERE instances.father_id IS NOT NULL
        )
    '''

    def prune_balance_movements(self, max_age_days: int) -> int:
        """Delete the rows of the dead accounts that stopped more than ``max_age_days`` ago.
        Returns how many. 0 or less deletes nothing: the statements are kept for ever.

        An account is deleted whole, never in part, so a statement that is kept always
        starts at its first row. It goes only when it is dead, nothing that lives hangs
        below it at any depth, and its last row is older than the limit.
        """
        if int(max_age_days) <= 0:
            return 0
        cutoff = int(time.time()) - int(max_age_days) * 86400
        cursor = self._execute(self._PROTECTED_ACCOUNTS + '''
            DELETE FROM balance_movements
            WHERE account_id NOT IN (SELECT id FROM protected)
              AND account_id IN (SELECT account_id FROM balance_movements
                                 GROUP BY account_id HAVING MAX(ts) < ?)
        ''', (cutoff,))
        # ``rowcount`` is -1 for a statement that starts with WITH.
        return int(self._execute('SELECT changes()').fetchone()[0])

    # Client Methods

    def add_client(self, client_id: str, balance_mu: int, last_usage: Optional[float],
                   unlimited: bool = False, reason: str = "free_tier"):
        """
        Adds a client to the database. A client id that exists already raises.

        Args:
            client_id (str): The ID of the client.
            balance_mu (int): Its starting balance, in MU. Written in the ledger as a
                ``credit``, because nobody paid it in.
            last_usage (Optional[float]): The last usage time.
            unlimited (bool): Keep this client funded: the maintenance thread tops its
                balance up to a target. Set for the node's own dev clients. Its balance
                is a finite figure like anyone's, and what it spends is in the ledger.
            reason (str): Why the client gets ``balance_mu``: the ``detail`` of the
                credit.
        """
        def work(cursor):
            cursor.execute('''
                INSERT INTO clients (id, balance_mu, last_usage, unlimited)
                VALUES (?, ?, ?, ?)
            ''', (client_id, str(balance_mu), last_usage, int(bool(unlimited))))
            if int(balance_mu):
                self._append_movement(cursor, client_id, int(balance_mu), int(balance_mu),
                                      ledger.CREDIT, detail={"reason": reason})

        self._transaction(work)

    def client_is_unlimited(self, client_id: str) -> bool:
        """True for a client the node keeps funded (its own dev clients, by default)."""
        row = self._execute(
            'SELECT unlimited FROM clients WHERE id = ?', (client_id,)
        ).fetchone()
        return bool(row['unlimited']) if row else False

    def set_client_unlimited(self, client_id: str, unlimited: bool) -> bool:
        """Turn the automatic top-up of a client on or off. False if there is no such client.

        Turning it off only stops the top-ups: what the client already holds stays.
        """
        cursor = self._execute(
            'UPDATE clients SET unlimited = ? WHERE id = ?', (int(bool(unlimited)), client_id)
        )
        return cursor.rowcount > 0

    def get_unlimited_clients(self) -> List[dict]:
        """The clients the node keeps funded, with their balance in MU."""
        result = self._execute('SELECT id, balance_mu FROM clients WHERE unlimited = 1 ORDER BY id')
        return [{'id': row['id'], 'balance_mu': _as_int(row['balance_mu'])} for row in result.fetchall()]

    def get_clients(self) -> List[dict]:
        """
        Fetches all clients from the database.

        Returns:
            List[dict]: A list of dictionaries containing client details.
        """
        try:
            result = self._execute("SELECT id, balance_mu, last_usage FROM clients")
            clients = [{'id': row[0], 'balance_mu': row[1], 'last_usage': row[2]} for row in result.fetchall()]
            return clients
        except sqlite3.Error as e:
            logger.LOGGER(f'Error fetching clients: {e}')
            return []

    def get_clients_id(self) -> List[str]:
        """
        Fetches all client IDs from the database.

        Returns:
            List[str]: A list of client IDs.
        """
        result = self._execute('SELECT id FROM clients')
        return [row['id'] for row in result.fetchall()]

    def count_clients(self) -> int:
        """How many clients this node has.

        A COUNT rather than ``len(get_clients_id())``: the GenerateClient proof of work
        (issue #361) asks this on every unauthenticated creation request, and the
        version that loads every id would hand an attacker a way to make the node
        allocate a list per call -- inside the defence against exactly that.
        """
        result = self._execute('SELECT COUNT(*) FROM clients')
        return int(result.fetchone()[0])

    def payable_account(self, account_id: str) -> Optional[str]:
        """The account that a payment for ``account_id`` credits (#630), or None.

        The account itself while it exists. An instance that stopped after its token was
        issued has no account any more, so the payment goes to its father, as the balance
        that it left does (``refund``): the father of a father, if that stopped too.
        """
        for _ in range(16):
            if self.account_exists(account_id):
                return account_id
            father_id = self.father_of(account_id, with_dead=True)
            if not father_id:
                return None
            account_id = father_id
        return None

    def account_exists(self, account_id: str) -> bool:
        """True if ``account_id`` is a client or a live local instance (#630)."""
        return self.client_exists(client_id=account_id) or self.internal_instance_exists(id=account_id)

    def client_exists(self, client_id: str) -> bool:
        """
        Checks if a client exists in the database.

        Args:
            client_id (str): The ID of the client to check.

        Returns:
            bool: True if the client exists, False otherwise.
        """
        result = self._execute('''
            SELECT COUNT(*)
            FROM clients
            WHERE id = ?
        ''', (client_id,))
        return result.fetchone()[0] > 0

    def get_dev_clients(self) -> List[str]:
        """
        Fetches all client IDs that start with 'dev-' from the database.

        Returns:
            List[str]: A list of client IDs that start with 'dev-'.
        """
        result = self._execute('SELECT id FROM clients WHERE id LIKE ?', ('dev-%',))
        return [row['id'] for row in result.fetchall()]

    def get_client_balance(self, client_id: str) -> Optional[Tuple[int, float, str]]:
        """
        Retrieves the balance_mu and last usage time for a client.

        Args:
            client_id (str): The ID of the client.

        Returns:
            Tuple[int, float, str]: The balance_mu amount, last usage time and balance_mu in scientific notation.
        """
        result = self._execute('''
            SELECT balance_mu, last_usage FROM clients WHERE id = ?
        ''', (client_id,))
        row = result.fetchone()
        if row:
            try:
                balance_mu = int(Decimal(str(row['balance_mu'])))
            except (ValueError, InvalidOperation):
                logger.LOGGER(f'Invalid balance_mu value for client {client_id}: {row["balance_mu"]}')
                return None
            return (
                balance_mu,
                row['last_usage'],
                # Third element is the human-readable form, in the operator's
                # display unit: whoever prints this shows it to a person.
                format_mu(balance_mu),
            )
                
        log.LOGGER(f'Client not found: {client_id}')
        return None

    def delete_client(self, client_id: str):
        """Deletes a client from the database."""
        self._execute('''
            DELETE FROM clients WHERE id = ?
        ''', (client_id,))

    def client_expired(self, client_id: str) -> bool:
        """
        Checks if a client has expired.

        Args:
            client_id (str): The ID of the client.

        Returns:
            bool: True if the client has expired, False otherwise.
        """
        _gas, _last_usage, _ = self.get_client_balance(client_id)
        return (
            _last_usage is not None
            and ((time.time() - _last_usage) >= CLIENT_EXPIRATION_TIME)
            and not self.client_has_live_children(client_id)
        )

    def client_has_live_children(self, client_id: str) -> bool:
        """
        Is this client the father of a live local or delegated instance, or the caller
        of a StartService that is still running?

        Such a client is not deleted when it expires: the refunds of its children go to
        it, and it is the father that stop, withdraw and hibernate check (#604).
        """
        return any(
            self._execute(query, (client_id,)).fetchone() is not None
            for query in (
                'SELECT 1 FROM local_instances WHERE father_id = ? AND killed_at IS NULL',
                'SELECT 1 FROM delegated_instances WHERE father_id = ? AND killed_at IS NULL',
                "SELECT 1 FROM start_refs WHERE caller_id = ? AND state = 'running'",
            )
        )

    def get_balance_by_client_id(self, id: str) -> int:
        """
        Retrieves the balance_mu amount for a client ID.

        Args:
            id (str): The client ID.

        Returns:
            int: The balance_mu amount.
        """
        result = self._execute('''
            SELECT balance_mu FROM clients WHERE id = ?
        ''', (id,))
        row = result.fetchone()
        if row:
            return int(row['balance_mu'])
        raise Exception(f'Balance not found for ID: {id}')

    # Local instance Methods

    def add_local_instance(
        self,
        father_id: str,
        container_ip: str,
        container_id: str,
        name: str,
        balance_mu: int,
        serialized_instance: Optional[bytes],
        service_id: str,
        virtualizer: str,
        disk_space: int,
        envs: str,
        mem_limit: int = 0,
        cpu_period: int = 0,
        cpu_quota: int = 0,
        arch: Optional[str] = None,
        launch_bp: Optional[Mapping[str, int]] = None,
        movements: Optional[Sequence[ledger.Movement]] = None,
        launch_bound=None,
        launch_on_close: Optional[str] = None,
        launch_closes_at: Optional[int] = None,
        max_disk_space: Optional[int] = None,
        launch_schedule: Optional[str] = None,
        launch_hibernated_reclaim: bool = True,
        launch_rates: Optional[Mapping[str, int]] = None,
    ):
        """
        Adds an internal container to the database, with the first rows of its account.

        The four resource columns are what the maintenance tick prices this instance by
        (``src/manager/maintain.py`` reads them back through :meth:`get_sys_req`), so
        they must record what the instance actually holds. ``mem_limit`` used to be
        written as a literal 0 here and only ever corrected by a later
        ``modify_resources``, which meant every instance was billed no memory at all for
        as long as nobody resized it.

        Args:
            father_id (str): The father ID.
            container_ip (str): The IP address of the container.
            container_id (str): The container ID.
            name (str): Friendly instance name.
            balance_mu (int): The balance_mu amount.
            serialized_instance (Optional[bytes]): A serialized ``ServiceInstance`` with only
                ``instance`` and ``bibliography``. None if it is not known yet.
            service_id (str): Service id
            virtualizer (Optional[str]): Virtualizer backend name
            disk_space (Optional[int]): Disk resource limit for the instance
            envs (Optional[str]): JSON object of the environment variables the
                instance was launched with (e.g. signer mode/seed for a
                source-application), so the node can later tell how it was configured.
            mem_limit (int): Memory the instance holds, in bytes.
            cpu_period (int): CFS period, as the hypervisor expresses vCPUs.
            cpu_quota (int): CFS quota; quota/period is the vCPU count.
            arch (Optional[str]): The guest's architecture, canonical tag
                (``linux/amd64``). Recorded because it is what selects the memory
                price when the operator has set one per arch, and the tick prices
                this row rather than re-reading the service's manifest -- a
                resolution that needs the service on disk, which an instance can
                outlive. NULL is charged the node's scalar memory price.
            launch_bp (Optional[Mapping[str, int]]): The scarcity multiplier of each
                resource ("cpu", "mem", "disk") at launch, in basis points
                (``execution_cost.launch_price_bp``). A free launch is 1x (10000) for
                each. None stores NULL, which means no bound.
            launch_bound (Optional[price_bound.PriceBound]): The price bound of the
                launch (#636): ``launch_volatility`` and ``launch_period_seconds``. The
                tick holds its charge to ``launch_bp * (1 + v)^k`` with them, for the
                whole life of the instance. None stores NULL: no bound
                (``pricing.PRICE_BOUNDED`` false).
            launch_rates (Optional[Mapping[str, int]]): The rates of the launch, in MU per
                unit-hour ("cpu", "mem", "disk", "kept_state";
                ``execution_cost.launch_rates``). The price bound is measured from them
                (#985). None stores NULL: the ceiling uses the rates of now.
            movements (Optional[Sequence[ledger.Movement]]): How the instance came to
                hold ``balance_mu``, in order: the ``start`` and the ``build``. They
                must add up to ``balance_mu``. None is one ``start`` of ``balance_mu``.
            launch_on_close (Optional[str]): The value of the condition ``on-close`` of
                the offer of the instance (#344): "refuse", "stop" or "hibernate". The
                instance keeps it, as it keeps its price bound. None stores NULL.
            launch_closes_at (Optional[int]): The unix time of the next close that the
                quote of the start says, 0 if none was scheduled. None stores NULL.
            launch_schedule (Optional[str]): The value of the condition ``schedule`` of
                the offer of the instance (``terms.kept_terms``). The instance keeps it.
                None: the offer had no schedule, and the node does not close for it.
            launch_hibernated_reclaim (bool): The offer had the condition
                ``hibernated-reclaim``.
        """
        launch_bp = launch_bp or {}
        launch_rates = launch_rates or {}
        movements = _opening_movements(balance_mu, movements)
        # Before the transaction: the check of the descriptor store limit reads the database.
        serialized_instance = _compact(serialized_instance, celaut_pb2.ServiceInstance)

        def work(cursor):
            # `launched_at` is written here rather than left to a column default: SQLite
            # refuses a non-constant default on `ALTER TABLE ADD COLUMN`, so a migrated
            # database's column defaults to NULL however the fresh schema is declared.
            # Writing it at the one insert is what makes the two agree.
            cursor.execute('''
                INSERT INTO local_instances (id, name, ip, father_id, balance_mu, mem_limit, disk_space, cpu_period, cpu_quota, serialized_instance, service_id, virtualizer, envs, arch, launch_cpu_bp, launch_mem_bp, launch_disk_bp, launch_volatility, launch_period_seconds, launch_on_close, launch_closes_at, max_disk_space, launch_schedule, launch_hibernated_reclaim, launch_cpu_rate_mu, launch_mem_rate_mu, launch_disk_rate_mu, launch_kept_state_rate_mu, launched_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ''', (container_id, name, container_ip, father_id, str(balance_mu), int(mem_limit or 0),
                  disk_space, int(cpu_period or 0), int(cpu_quota or 0),
                  serialized_instance, service_id,
                  virtualizer, envs, arch,
                  launch_bp.get("cpu"), launch_bp.get("mem"), launch_bp.get("disk"),
                  None if launch_bound is None else float(launch_bound.volatility),
                  None if launch_bound is None else int(launch_bound.period_seconds),
                  launch_on_close, launch_closes_at,
                  None if max_disk_space is None else int(max_disk_space),
                  launch_schedule, int(bool(launch_hibernated_reclaim)),
                  launch_rates.get("cpu"), launch_rates.get("mem"), launch_rates.get("disk"),
                  launch_rates.get("kept_state")))
            self._append_opening(cursor, container_id, movements)

        self._transaction(work)
        _local_capacity_changed()
        log.LOGGER(f'Saved instance {container_id} ({name}) as dependency of {father_id}')

    def set_local_instance_definition(self, id: str, serialized_instance) -> bool:
        """Store the definition of an already-registered local instance: a serialized
        ``ServiceInstance`` with only ``instance`` and ``bibliography``.

        An instance is registered the moment its guest starts running, which is
        before the launcher can know the instance definition: the published URI
        slots depend on the address the guest ended up with. The row is written
        first (so the node can identify the guest the moment it calls in) and its
        definition lands here right after, once the launch completes.
        """
        try:
            self._execute(
                "UPDATE local_instances SET serialized_instance = ? WHERE id = ? AND killed_at IS NULL",
                (_compact(serialized_instance, celaut_pb2.ServiceInstance), id),
            )
            self._index_published_uris(id, serialized_instance)
            return True
        except descriptor_store.DescriptorStoreFull:
            raise  # The caller refuses the start.
        except Exception as e:
            log.LOGGER(f"Could not store the instance definition of {id}: {e}")
            return False

    def _index_published_uris(self, id: str, serialized_instance) -> None:
        """Write the published ``Uri`` of the instance ``id`` in ``uri_slot_index`` (#669),
        in place of the rows it had. An instance that cannot be read gets no rows."""
        stored = celaut_pb2.ServiceInstance()
        try:
            stored.ParseFromString(
                serialized_instance.message.SerializeToString()  # The URIs are not texts.
                if isinstance(serialized_instance, BlockedMessage) else bytes(serialized_instance))
        except Exception:
            stored = celaut_pb2.ServiceInstance()
        rows = [
            (uri.ip, uri.port, id, uri_slot.internal_port)
            for uri_slot in stored.instance.uri_slot for uri in uri_slot.uri
        ]
        self._execute("DELETE FROM uri_slot_index WHERE instance_id = ?", (id,))
        for row in rows:
            self._execute(
                "INSERT OR REPLACE INTO uri_slot_index (ip, port, instance_id, internal_port) "
                "VALUES (?, ?, ?, ?)", row,
            )

    def find_instance_by_uri(self, ip: str, port: int) -> Optional[Tuple[str, int]]:
        """The live local instance that published ``ip:port`` and the internal port that
        it maps to (#669), or None. A hibernated instance keeps its address."""
        row = self._execute('''
            SELECT i.instance_id, i.internal_port
            FROM uri_slot_index i JOIN local_instances l ON l.id = i.instance_id
            WHERE i.ip = ? AND i.port = ? AND l.killed_at IS NULL
        ''', (ip, port)).fetchone()
        return None if row is None else (row["instance_id"], int(row["internal_port"]))

    def get_local_instance_envs(self, id: str) -> Optional[str]:
        """
        Retrieves the stored launch environment variables (raw JSON text) for a
        local instance, or ``None`` when the instance is unknown or was recorded
        without envs.

        Args:
            id (str): The id of the internal container.

        Returns:
            Optional[str]: The JSON-encoded env map, or ``None``.
        """
        cursor = self._execute('''
            SELECT envs FROM local_instances WHERE id = ? AND killed_at IS NULL
        ''', (id,))
        result = cursor.fetchone()
        return result[0] if result and result[0] is not None else None

    def update_sys_req(
        self,
        id: str,
        mem_limit: Optional[int],
        disk_space: Optional[int] = None,
        cpu_period: Optional[int] = None,
        cpu_quota: Optional[int] = None,
    ) -> bool:
        """
        Updates system requirements for an internal container.

        Only the columns whose values are provided (non-``None``) are written. The
        CFS pair is included so a CPU hotplug actually persists: previously this
        method had no CPU parameters, so a resize enforced ``cpu.max`` on the guest
        and was reported as persisted while the row kept its stale value (#249).

        Args:
            id (str): The id of the internal container.
            mem_limit (Optional[int]): The new memory limit, in bytes.
            disk_space (Optional[int]): The new disk limit, in bytes.
            cpu_period (Optional[int]): The new CFS period, in microseconds.
            cpu_quota (Optional[int]): The new CFS quota, in microseconds.

        Returns:
            bool: True if update was successful, False otherwise.
        """
        assignments = []
        params: list = []
        for column, value in (
            ("mem_limit", mem_limit),
            ("disk_space", disk_space),
            ("cpu_period", cpu_period),
            ("cpu_quota", cpu_quota),
        ):
            if value is not None:
                assignments.append(f"{column} = ?")
                params.append(value)

        if not assignments:
            return True

        params.append(id)
        try:
            self._execute(
                f"UPDATE local_instances SET {', '.join(assignments)} WHERE id = ? AND killed_at IS NULL",
                tuple(params),
            )
            _local_capacity_changed()
            return True
        except:
            return False

    def get_internal_father_id(self, id: str) -> str:
        """
        Retrieves the father_id of an internal container.

        Args:
            id (str): The id of the internal container.

        Returns:
            str: The father_id of the internal container, or an empty string if not found.
        """
        cursor = self._execute('''
            SELECT father_id
            FROM local_instances
            WHERE id = ? AND killed_at IS NULL
        ''', (id,))
        result = cursor.fetchone()
        return result[0] if result else ""

    def get_internal_instance(self, id: str) -> Optional[bytes]:
        """
        Retrieves the stored ``ServiceInstance`` of an internal container.

        Args:
            id (str): The id of the internal container.

        Returns:
            bytes: The stored form, with references in place of the descriptors: read it with
                ``descriptor_store.stored_instance``. None if not found.
        """
        cursor = self._execute('''
            SELECT serialized_instance
            FROM local_instances
            WHERE id = ? AND killed_at IS NULL
        ''', (id,))
        result = cursor.fetchone()
        return result[0] if result else None

    def get_internal_ip(self, id: str) -> Optional[str]:
        """
        Retrieves the IP address of an internal container.

        Args:
            id (str): The id of the internal container.

        Returns:
            Optional[str]: The IP address of the internal container, or None if not found.
        """
        cursor = self._execute('''
            SELECT ip
            FROM local_instances
            WHERE id = ? AND killed_at IS NULL
        ''', (id,))
        result = cursor.fetchone()
        return result[0] if result else None

    def get_internal_name(self, id: str) -> Optional[str]:
        result = self._execute('''
            SELECT name
            FROM local_instances
            WHERE id = ? AND killed_at IS NULL
        ''', (id,))
        row = result.fetchone()
        return row['name'] if row else None

    def get_sys_req(self, id: str) -> dict:
        """
        Retrieves system requirements for an internal container.

        All four resource columns, because this is what the maintenance tick prices the
        instance by: memory and disk in bytes, plus the CFS pair from which the vCPU
        count is derived. Returning only memory and disk is what left compute unbilled.

        ``arch`` rides along for the same reason: it is not a resource, but it selects
        the memory *price* when the operator has set one per architecture, so the tick
        needs it from the same read rather than from a second lookup per instance. The
        three ``launch_*_bp`` columns ride along for the same reason: they are the price
        the instance was launched at, which the bound on the charge is measured from. So do
        the four ``launch_*_rate_mu`` columns, the rates of that price (#985).

        Args:
            id (str): The id of the internal container.

        Returns:
            dict: A dictionary containing the system requirements.
        """
        result = self._execute('''
            SELECT mem_limit, disk_space, cpu_period, cpu_quota, arch, launch_cpu_bp, launch_mem_bp, launch_disk_bp,
                   launch_cpu_rate_mu, launch_mem_rate_mu, launch_disk_rate_mu,
                   launch_kept_state_rate_mu,
                   launch_volatility, launch_period_seconds, max_disk_space,
                   CAST(strftime('%s', launched_at) AS INTEGER) AS launched_ts,
                   suspended_reason
            FROM local_instances WHERE id = ? AND killed_at IS NULL
        ''', (id,))
        row = result.fetchone()
        if row:
            return row
        raise Exception(f'Internal service {id}')

    def get_instance_balance(self, id: str) -> int:
        """
        Retrieves the balance_mu amount for an internal container.

        Args:
            id (str): The id of the internal container.

        Returns:
            int: The balance_mu amount.
        """
        result = self._execute('''
            SELECT balance_mu FROM local_instances WHERE id = ? AND killed_at IS NULL
        ''', (id,))
        row = result.fetchone()
        if row:
            return int(row['balance_mu'])
        raise Exception(f'Internal service {id}')
    
    def get_service_id_by_container_id(self, id: str) -> str:
        """
        Retrieves the service ID for a given container ID.

        Args:
            id (str): The container ID.

        Returns:
            str: The associated service ID.

        Raises:
            Exception: If no service is found for the given container ID.
        """
        result = self._execute('''
            SELECT service_id FROM local_instances WHERE id = ? AND killed_at IS NULL
        ''', (id,))
        row = result.fetchone()
        if row:
            return row['service_id']
        raise Exception(f'No service found for container ID {id}')

    def get_live_local_service_ids(self) -> List[str]:
        """The ids of the services that have a local instance that is not dead.

        A node that revives or rebuilds an instance needs the filesystem of its service,
        so the removal of a filesystem (``nodo storage:prune_blocks --remove`` with ``OMIT_FS``)
        keeps these services complete.
        """
        result = self._execute('''
            SELECT DISTINCT service_id FROM local_instances WHERE killed_at IS NULL
        ''')
        return [row['service_id'] for row in result.fetchall() if row['service_id']]

    def get_internal_virtualizer(self, id: str) -> Optional[str]:
        """
        Retrieves the virtualizer for a given container ID.

        Args:
            id (str): The container ID.

        Returns:
            Optional[str]: The associated virtualizer, or None if not found.
        """
        result = self._execute('''
            SELECT virtualizer FROM local_instances WHERE id = ? AND killed_at IS NULL
        ''', (id,))
        row = result.fetchone()
        return row['virtualizer'] if row else None

    def get_all_internal_containers_ids(self) -> List[str]:
        """
        Fetches all ids of internal containers.

        Returns:
            List[str]: A list of ids.
        """
        result = self._execute('''
            SELECT father_id, ip, id FROM local_instances WHERE killed_at IS NULL
        ''')
        return [row['id'] for row in result.fetchall()]

    def get_running_internal_containers_ids(self) -> List[str]:
        """The ids of the local instances whose VM is meant to be running.

        `get_all_internal_containers_ids` also returns a suspended instance (issue
        #594): its row is live, but its VM is stopped on purpose, so whatever looks
        for a process to check, a figure to read or a balance to charge asks this one.
        """
        result = self._execute('''
            SELECT id FROM local_instances WHERE killed_at IS NULL AND suspended_at IS NULL
        ''')
        return [row['id'] for row in result.fetchall()]

    def get_local_closing_terms(self) -> dict:
        """The closing conditions of each live local instance (#344), by id:
        ``(launch_on_close, launch_closes_at, launch_schedule)``. A column that is NULL
        reads as None."""
        result = self._execute('''
            SELECT id, launch_on_close, launch_closes_at, launch_schedule FROM local_instances
            WHERE killed_at IS NULL
        ''')
        return {row['id']: (row['launch_on_close'], row['launch_closes_at'],
                            row['launch_schedule'])
                for row in result.fetchall()}

    def get_local_schedule(self, id: str) -> Optional[str]:
        """The ``launch_schedule`` of a live local instance, or None."""
        row = self._execute('''
            SELECT launch_schedule FROM local_instances WHERE id = ? AND killed_at IS NULL
        ''', (id,)).fetchone()
        return None if row is None else row['launch_schedule']

    def suspend_local_instance(self, id: str, reason: Optional[str] = None,
                               node_fault: bool = False) -> bool:
        """Mark a live local instance suspended: VM stopped, disk and row kept.

        ``reason`` is why (`out_of_balance`, or the internal failure). ``node_fault`` marks
        a suspension that the node caused by its own fault: it costs nothing (#970).
        True if this call
        suspended it, False if it is already suspended or not alive, so the call is safe
        to repeat. Not a death: the row stays live, which is what keeps its address
        reserved and its account open to a top-up.
        """
        cursor = self._execute('''
            UPDATE local_instances SET suspended_at = CURRENT_TIMESTAMP, suspended_reason = ?,
                suspended_node_fault = ?
            WHERE id = ? AND killed_at IS NULL AND suspended_at IS NULL
        ''', (reason, int(node_fault), id))
        suspended = cursor.rowcount > 0
        if suspended:
            _local_capacity_changed()
        return suspended

    def resume_local_instance(self, id: str) -> bool:
        """Mark a suspended local instance running again, once its VM is up.

        True if this call resumed it. The inverse of `suspend_local_instance`. The revive
        is counted, and the reason it had been suspended for is kept as the reason of
        the last revive: `nodo instances` and the TUI show both, so a crash loop is seen.
        """
        cursor = self._execute('''
            UPDATE local_instances
            SET revive_count = COALESCE(revive_count, 0) + 1,
                last_revive_reason = suspended_reason,
                last_revived_at = CURRENT_TIMESTAMP,
                revive_failing_since = NULL,
                suspended_at = NULL, suspended_reason = NULL, suspended_node_fault = 0,
                saved_mem_limit = NULL, saved_cpu_period = NULL, saved_cpu_quota = NULL
            WHERE id = ? AND killed_at IS NULL AND suspended_at IS NOT NULL
        ''', (id,))
        resumed = cursor.rowcount > 0
        if resumed:
            _local_capacity_changed()
        return resumed

    def mark_suspension_node_fault(self, id: str) -> None:
        """The node cannot start a suspended instance again by its own fault: from now
        the suspension costs nothing (#970)."""
        self._execute('''
            UPDATE local_instances SET suspended_node_fault = 1
            WHERE id = ? AND killed_at IS NULL AND suspended_at IS NOT NULL
        ''', (id,))

    def mark_suspended_unpaid(self, id: str, reason: str) -> bool:
        """A suspended instance could not pay its disk: it is now suspended for ``reason``
        and its grace period starts. True if this call started it."""
        cursor = self._execute('''
            UPDATE local_instances
            SET suspended_reason = ?, suspended_at = CURRENT_TIMESTAMP
            WHERE id = ? AND killed_at IS NULL AND suspended_at IS NOT NULL
              AND COALESCE(suspended_reason, '') != ?
        ''', (reason, id, reason))
        return cursor.rowcount > 0

    def note_failed_revive(self, id: str) -> None:
        """Record that a revive of a suspended instance failed. The first failure of a
        run of them is kept: the grace of `instances.REVIVE_FAILURE_GRACE_SECONDS` counts
        from it, and a revive that works clears it (`resume_local_instance`)."""
        self._execute('''
            UPDATE local_instances
            SET revive_failing_since = COALESCE(revive_failing_since, CURRENT_TIMESTAMP)
            WHERE id = ? AND killed_at IS NULL AND suspended_at IS NOT NULL
        ''', (id,))

    def clear_failed_revive(self, id: str) -> None:
        """Forget the run of failed revives of an instance that the node itself refuses to
        start (#941): that time does not count in the grace."""
        self._execute('UPDATE local_instances SET revive_failing_since = NULL WHERE id = ?',
                      (id,))

    def get_suspended_local_instances(self) -> List[dict]:
        """The suspended local instances, oldest suspension first, with their balance,
        why they are suspended, how many seconds ago each was suspended and, for one
        whose revives fail, how many seconds ago the first of them failed (else None)."""
        result = self._execute('''
            SELECT id, name, father_id, balance_mu, disk_space, suspended_at, suspended_reason,
                   launch_hibernated_reclaim,
                   CAST(strftime('%s', 'now') AS INTEGER)
                       - CAST(strftime('%s', suspended_at) AS INTEGER) AS suspended_for_s,
                   CASE WHEN revive_failing_since IS NULL THEN NULL
                        ELSE CAST(strftime('%s', 'now') AS INTEGER)
                             - CAST(strftime('%s', revive_failing_since) AS INTEGER)
                   END AS revive_failing_for_s
            FROM local_instances
            WHERE killed_at IS NULL AND suspended_at IS NOT NULL
            ORDER BY suspended_at, id
        ''')
        return [dict(row) for row in result.fetchall()]

    def is_local_instance_suspended(self, id: str) -> bool:
        row = self._execute('''
            SELECT 1 FROM local_instances
            WHERE id = ? AND killed_at IS NULL AND suspended_at IS NOT NULL
        ''', (id,)).fetchone()
        return row is not None

    def begin_local_stopping(self, id: str, until: float, kind: str, reason: str,
                             replaces: Optional[str] = None) -> bool:
        """Mark a running local instance as stopping (#645): the node wrote a notice to its
        service and waits until the unix time ``until``.

        True if the row is marked now. False if it is not alive, is suspended, or is
        already stopping: a second request does not move the first deadline. A mark of
        the kind ``replaces`` does not count: the new mark takes its place (#977).
        """
        cursor = self._execute('''
            UPDATE local_instances
            SET stopping_until = ?, stopping_kind = ?, stopping_reason = ?
            WHERE id = ? AND killed_at IS NULL AND suspended_at IS NULL
              AND (stopping_until IS NULL OR stopping_kind = ?)
        ''', (float(until), kind, reason, id, replaces))
        return cursor.rowcount > 0

    def set_local_stop_pending(self, id: str, reason: str, credit: bool) -> None:
        """Mark a live local instance, suspended or not, whose stop could not stop its VM
        (#949). The limit is now, so the tick tries again at each pass, and the death of
        the VM is the end of this stop and not a loss. The first pending stop stays."""
        self._execute('''
            UPDATE local_instances
            SET stopping_until = ?, stopping_kind = ?, stopping_reason = ?
            WHERE id = ? AND killed_at IS NULL AND COALESCE(stopping_kind, '') NOT IN (?, ?)
        ''', (time.time(), STOP_PENDING if credit else STOP_PENDING_UNCREDITED, reason, id,
              *STOP_PENDING_KINDS))

    def clear_local_stopping(self, id: str) -> None:
        """Take the stopping mark off a row: the stop did not happen, or it is done."""
        self._execute('''
            UPDATE local_instances
            SET stopping_until = NULL, stopping_kind = NULL, stopping_reason = NULL
            WHERE id = ?
        ''', (id,))

    def get_local_stopping(self, id: str) -> Optional[dict]:
        """``{until, kind, reason}`` of a live local instance that is stopping, or
        None."""
        row = self._execute('''
            SELECT stopping_until, stopping_kind, stopping_reason
            FROM local_instances
            WHERE id = ? AND killed_at IS NULL AND stopping_until IS NOT NULL
        ''', (id,)).fetchone()
        if row is None:
            return None
        return {
            "until": float(row["stopping_until"]),
            "kind": row["stopping_kind"],
            "reason": row["stopping_reason"],
        }

    def get_stopping_local_instances(self) -> dict:
        """The live local instances that are stopping, by id, each as in
        ``get_local_stopping``."""
        rows = self._execute('''
            SELECT id, stopping_until, stopping_kind, stopping_reason
            FROM local_instances
            WHERE killed_at IS NULL AND stopping_until IS NOT NULL
        ''').fetchall()
        return {
            row["id"]: {
                "until": float(row["stopping_until"]),
                "kind": row["stopping_kind"],
                "reason": row["stopping_reason"],
            }
            for row in rows
        }

    def hibernate_local_instance(self, id: str, reason: str = HIBERNATED) -> bool:
        """Mark a live local instance hibernated (issue #498): suspended on purpose, with
        its row zeroed to the disk it keeps.

        One statement, so a reader never sees it suspended with the resources it had.
        An instance already suspended for another reason becomes hibernated: it was
        asked to stay down, and a top-up must not start it. True if the row changed,
        False if it already was hibernated or is not alive.

        The row also keeps the CPU and RAM it had in the same statement, for every reason
        (issue #669), so the node can give them back when it wakes the instance: at the
        next opening of the activity window (issue #344), or by a tunnel connection to a
        slot with ``wake=on_tunnel``. The right-hand sides read the old row, so the saved
        figures are the live ones.
        """
        saved = (
            "saved_mem_limit = mem_limit, saved_cpu_period = cpu_period, "
            "saved_cpu_quota = cpu_quota, "
        )
        cursor = self._execute(f'''
            UPDATE local_instances
            SET {saved}suspended_at = COALESCE(suspended_at, CURRENT_TIMESTAMP),
                suspended_reason = ?, mem_limit = 0, cpu_period = 0, cpu_quota = 0,
                stopping_until = NULL, stopping_kind = NULL, stopping_reason = NULL
            WHERE id = ? AND killed_at IS NULL
              AND (suspended_at IS NULL
                   OR COALESCE(suspended_reason, '') NOT IN (?, ?, ?))
        ''', (reason, id, HIBERNATED, HIBERNATED_BY_WINDOW, HIBERNATED_OUT_OF_BALANCE))
        changed = cursor.rowcount > 0
        if changed:
            _local_capacity_changed()
        return changed

    def is_local_instance_hibernated(self, id: str) -> bool:
        row = self._execute('''
            SELECT 1 FROM local_instances
            WHERE id = ? AND killed_at IS NULL AND suspended_at IS NOT NULL
              AND suspended_reason IN (?, ?, ?)
        ''', (id, HIBERNATED, HIBERNATED_BY_WINDOW, HIBERNATED_OUT_OF_BALANCE)).fetchone()
        return row is not None

    def get_window_hibernated_instances(self) -> List[dict]:
        """The instances that the activity window hibernated (issue #344), with the
        resources saved to wake them and their schedule: id, mem_limit, cpu_period,
        cpu_quota and launch_schedule."""
        result = self._execute('''
            SELECT id, saved_mem_limit AS mem_limit, saved_cpu_period AS cpu_period,
                   saved_cpu_quota AS cpu_quota, launch_schedule
            FROM local_instances
            WHERE killed_at IS NULL AND suspended_at IS NOT NULL AND suspended_reason = ?
            ORDER BY id
        ''', (HIBERNATED_BY_WINDOW,))
        return [dict(row) for row in result.fetchall()]

    def get_saved_resources(self, id: str) -> Optional[dict]:
        """The CPU and RAM that a hibernated instance had (issue #669): mem_limit,
        cpu_period and cpu_quota. None if the instance is not hibernated by a request or
        by the activity window, or if its row holds no saved figures (a row that was
        hibernated by a request before they were saved). An instance hibernated for no
        balance is not woken by this: it has to pay first."""
        row = self._execute('''
            SELECT saved_mem_limit AS mem_limit, saved_cpu_period AS cpu_period,
                   saved_cpu_quota AS cpu_quota
            FROM local_instances
            WHERE id = ? AND killed_at IS NULL AND suspended_at IS NOT NULL
              AND suspended_reason IN (?, ?)
        ''', (id, HIBERNATED, HIBERNATED_BY_WINDOW)).fetchone()
        if row is None or not row["mem_limit"] or not row["cpu_quota"]:
            return None
        return dict(row)

    def save_hibernated_resources(self, id: str, mem_limit: Optional[int] = None,
                                  cpu_period: Optional[int] = None,
                                  cpu_quota: Optional[int] = None) -> bool:
        """Change the CPU and RAM that a hibernated instance gets when it wakes (#1001).

        A value of None stays as it was. The reason of the hibernation does not change: an
        instance hibernated for no balance keeps the values, and does not wake until it
        pays. False if the instance is not hibernated."""
        cursor = self._execute('''
            UPDATE local_instances
            SET saved_mem_limit = COALESCE(?, saved_mem_limit),
                saved_cpu_period = COALESCE(?, saved_cpu_period),
                saved_cpu_quota = COALESCE(?, saved_cpu_quota)
            WHERE id = ? AND killed_at IS NULL AND suspended_at IS NOT NULL
              AND suspended_reason IN (?, ?, ?)
        ''', (mem_limit, cpu_period, cpu_quota, id,
              HIBERNATED, HIBERNATED_BY_WINDOW, HIBERNATED_OUT_OF_BALANCE))
        return cursor.rowcount > 0

    def is_local_instance_hibernated_unpaid(self, id: str) -> bool:
        """Whether a hibernated instance did not pay its disk (``mark_hibernated_unpaid``)."""
        row = self._execute('''
            SELECT 1 FROM local_instances
            WHERE id = ? AND killed_at IS NULL AND suspended_at IS NOT NULL
              AND suspended_reason = ?
        ''', (id, HIBERNATED_OUT_OF_BALANCE)).fetchone()
        return row is not None

    def mark_hibernated_unpaid(self, id: str) -> bool:
        """A hibernated instance could not pay its disk: its grace period starts now.

        True if this call started it, False if it already had or is not hibernated.
        """
        cursor = self._execute('''
            UPDATE local_instances
            SET suspended_reason = ?, suspended_at = CURRENT_TIMESTAMP
            WHERE id = ? AND killed_at IS NULL AND suspended_reason IN (?, ?)
        ''', (HIBERNATED_OUT_OF_BALANCE, id, HIBERNATED, HIBERNATED_BY_WINDOW))
        return cursor.rowcount > 0

    def clear_hibernated_unpaid(self, id: str) -> bool:
        """A hibernated instance paid its disk again (it was topped up): no grace runs."""
        cursor = self._execute('''
            UPDATE local_instances SET suspended_reason = ?
            WHERE id = ? AND killed_at IS NULL AND suspended_reason = ?
        ''', (HIBERNATED, id, HIBERNATED_OUT_OF_BALANCE))
        return cursor.rowcount > 0

    def get_kept_state_local_instances(self) -> List[dict]:
        """The local instances with no process that pay for their disk, with what a tick
        of it costs them: id, balance and the rows of resources. They are the hibernated
        ones, and the suspended ones that no fault of the node suspended (#970)."""
        result = self._execute('''
            SELECT id, balance_mu, mem_limit, disk_space, cpu_period, cpu_quota, arch,
                   launch_cpu_bp, launch_mem_bp, launch_disk_bp, launch_cpu_rate_mu,
                   launch_mem_rate_mu, launch_disk_rate_mu, launch_kept_state_rate_mu,
                   launch_volatility,
                   launch_period_seconds, CAST(strftime('%s', launched_at) AS INTEGER) AS launched_ts, suspended_reason
            FROM local_instances
            WHERE killed_at IS NULL AND suspended_at IS NOT NULL
              AND (suspended_reason IN (?, ?, ?) OR COALESCE(suspended_node_fault, 0) = 0)
            ORDER BY id
        ''', (HIBERNATED, HIBERNATED_BY_WINDOW, HIBERNATED_OUT_OF_BALANCE))
        return [dict(row) for row in result.fetchall()]

    def get_committed_resources(self) -> List[dict]:
        """The resource grant of every instance on this node, one row each.

        What `host_limits` adds up to decide whether there is room for one more. The
        same four columns the maintenance tick prices an instance by, and for the same
        reason: the row is what the guest was actually created with, so summing it
        bounds real usage rather than estimating it.

        Every row, dev instances included. The ceiling is on what nodo occupies on this
        machine, and memory held by a dev instance is as unavailable to the person using
        the PC as any other.

        A suspended instance (issue #594) has no VM, so it holds no memory and no CPU,
        but its disk image is still on this machine: only the disk is counted for it.
        """
        result = self._execute('''
            SELECT CASE WHEN suspended_at IS NULL THEN mem_limit ELSE 0 END AS mem_limit,
                   disk_space, cpu_period,
                   CASE WHEN suspended_at IS NULL THEN cpu_quota ELSE 0 END AS cpu_quota
            FROM local_instances WHERE killed_at IS NULL
        ''')
        return [dict(row) for row in result.fetchall()]

    def get_tunnel_traffic(self, day: str) -> int:
        """Bytes this node has relayed through its tunnel on ``day`` (ISO date)."""
        result = self._execute('SELECT bytes FROM tunnel_traffic WHERE day = ?', (day,))
        row = result.fetchone()
        return int(row['bytes']) if row and row['bytes'] is not None else 0

    def add_tunnel_traffic(self, day: str, byte_count: int) -> None:
        """Add ``byte_count`` to ``day``'s relayed total, creating the row if needed.

        An upsert rather than a read-modify-write: the relay threads of every open
        tunnel land here, and adding in SQL means two of them cannot both read the same
        total and each write it back plus their own bytes.
        """
        if byte_count <= 0:
            return
        self._execute('''
            INSERT INTO tunnel_traffic (day, bytes) VALUES (?, ?)
            ON CONFLICT(day) DO UPDATE SET bytes = bytes + excluded.bytes
        ''', (day, int(byte_count)))

    def local_instance_name_exists(self, name: str) -> bool:
        result = self._execute('''
            SELECT COUNT(*)
            FROM local_instances
            WHERE name = ? AND killed_at IS NULL
        ''', (name,))
        return result.fetchone()[0] > 0

    def record_instance_consumption(self, id: str, charge_mu: int, seconds: int) -> None:
        """Record one maintenance-tick charge as a burn-rate sample for an instance.

        The sample is the charge the tick just applied (``charge_mu`` over
        ``seconds``), *not* a balance delta: a top-up moves ``balance_mu`` but never
        the charge, so the rate stays honest across refills. A bounded in-memory ring
        keeps roughly the last hour of samples per instance; only the running average
        is persisted, in ``instance_consumption``, so the TUI can read a per-second
        rate and derive per-minute / per-hour figures from it.

        Callers must record a sample only when the charge actually happened: if the
        tick skips charging (e.g. dev vmachines) it must skip recording too, so the
        stored rate never diverges from what was billed.
        """
        if seconds <= 0:
            return
        mu_per_second = float(charge_mu) / float(seconds)
        with SQLConnection._consumption_lock:
            window = SQLConnection._consumption_windows.get(id)
            if window is None:
                window = deque(maxlen=CONSUMPTION_WINDOW_SAMPLES)
                SQLConnection._consumption_windows[id] = window
            window.append(mu_per_second)
            average = sum(window) / len(window)
            sample_count = len(window)
        self._execute('''
            INSERT INTO instance_consumption (instance_id, mu_per_second, sample_count, last_refresh)
            VALUES (?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(instance_id) DO UPDATE SET
                mu_per_second = excluded.mu_per_second,
                sample_count = excluded.sample_count,
                last_refresh = excluded.last_refresh
        ''', (id, average, sample_count))

    def internal_instance_exists(self, id: str) -> bool:
        """
        Checks if a internal instance exists in the database.

        Args:
            id (str): The id of the container.

        Returns:
            bool: True if the container exists, False otherwise.
        """
        result = self._execute('''
            SELECT COUNT(*)
            FROM local_instances
            WHERE id = ? AND killed_at IS NULL
        ''', (id,))
        return result.fetchone()[0] > 0

    def get_local_instance_id_by_name(self, name: str) -> Optional[str]:
        result = self._execute('''
            SELECT id FROM local_instances WHERE name = ? AND killed_at IS NULL
        ''', (name,))
        row = result.fetchone()
        if row:
            return row['id']

    def resolve_local_instance_reference(self, reference: str) -> Optional[str]:
        if self.internal_instance_exists(id=reference):
            return reference
        resolved_by_name = self.get_local_instance_id_by_name(name=reference)
        if resolved_by_name:
            return resolved_by_name
        return None

    def mark_local_killed(self, id: str, reason: str) -> bool:
        """Mark a local instance as dead. Keep the row for the operator to read.

        Return True if this call killed the instance. Return False if the row does
        not exist or is already dead, so the call is safe to repeat.

        The burn-rate rows and the in-memory window are removed here: they describe a
        live instance only. The trigger on the table makes the dead row final.
        """
        cursor = self._execute('''
            UPDATE local_instances
            SET killed_at = CURRENT_TIMESTAMP, death_reason = ?
            WHERE id = ? AND killed_at IS NULL
        ''', (reason, id))
        killed = cursor.rowcount > 0
        if killed:
            self._execute("DELETE FROM uri_slot_index WHERE instance_id = ?", (id,))
        self._forget_consumption(id, killed)
        return killed

    def get_dead_local_instances(self) -> List[dict]:
        """Return the dead local instances, the newest death first."""
        result = self._execute('''
            SELECT id, name, father_id, service_id, virtualizer, balance_mu,
                   mem_limit, disk_space, cpu_period, cpu_quota,
                   launched_at, killed_at, death_reason
            FROM local_instances
            WHERE killed_at IS NOT NULL
            ORDER BY killed_at DESC, id
        ''')
        return [dict(row) for row in result.fetchall()]

    def get_dead_local_instance_by_reference(self, reference: str) -> Optional[dict]:
        """Find a dead local instance by id or by name. The newest death wins."""
        result = self._execute('''
            SELECT id, name, father_id, service_id, virtualizer, balance_mu,
                   launched_at, killed_at, death_reason
            FROM local_instances
            WHERE killed_at IS NOT NULL AND (id = ? OR name = ?)
            ORDER BY killed_at DESC
            LIMIT 1
        ''', (reference, reference))
        row = result.fetchone()
        return dict(row) if row else None

    def prune_dead_local_instances(
        self, max_age_days: int, max_rows: int, dry_run: bool = False, delete_all: bool = False,
        keep_statements: bool = True,
    ) -> List[str]:
        """Delete the old dead local instances. Return the ids that were deleted.

        A dead row goes if it is older than ``max_age_days``, or if more than
        ``max_rows`` dead rows exist (the oldest go first). A value of 0 or less
        turns that limit off. With ``delete_all``, every dead row goes. With
        ``dry_run``, nothing is deleted and the ids that would go are returned.

        A row whose account still has movements stays (``keep_statements``), except with
        ``delete_all``: the row is how an ancestor reaches the statement (#631).
        """
        return self._prune_dead_rows(
            'local_instances', 'id', max_age_days, max_rows, dry_run, delete_all,
            account_key='id', keep_statements=keep_statements
        )

    def purge_internal(self, id: str):
        """
        Delete the row of an internal container for good.

        The normal stop path calls :meth:`mark_local_killed` instead, which keeps the
        row. Only the retention sweep and a failed launch that never ran use this.

        Args:
            id (str): The id of the internal container.

        """
        self._execute('''
            DELETE FROM local_instances WHERE id = ?
        ''', (id,))
        _local_capacity_changed()
        # Drop the burn-rate row and its in-memory window together with the instance,
        # so a later instance that reuses this id never inherits a stale rate.
        self._execute('''
            DELETE FROM instance_consumption WHERE instance_id = ?
        ''', (id,))
        self._execute('''
            DELETE FROM instance_energy WHERE instance_id = ?
        ''', (id,))
        with SQLConnection._consumption_lock:
            SQLConnection._consumption_windows.pop(id, None)

    # Peer Methods

    # How many events are kept per subject. The history is bounded because the events
    # arrive on a *timer*, not on incident: the maintenance tick scores every running
    # instance and every unreachable peer once per MANAGER_ITERATION_TIME (10s by
    # default), which is 8 640 rows a day each. Unbounded, the table would outgrow
    # everything else in the database while saying nothing a reader wants.
    #
    # 200 is what the detail views can page through and enough to read a pattern; the
    # running total on the peer/service row is the long-term memory, not this.
    MAX_EVENTS_PER_SUBJECT = 200
    # Pruning on every write would double the cost of the hot path for nothing, so it
    # runs once every this many events per subject; the table stays within
    # MAX_EVENTS_PER_SUBJECT + this.
    PRUNE_EVENTS_EVERY = 50

    @staticmethod
    def _prune_events_statement(subject_kind: str, subject_id: str):
        return ('''
            DELETE FROM reputation_events
            WHERE subject_kind = ? AND subject_id = ? AND id NOT IN (
                SELECT id FROM reputation_events
                WHERE subject_kind = ? AND subject_id = ?
                ORDER BY created_at DESC, id DESC LIMIT ?
            )
        ''', (subject_kind, subject_id, subject_kind, subject_id,
              SQLConnection.MAX_EVENTS_PER_SUBJECT))

    def update_reputation_peer(self, peer_id: str, amount: int, reason: str) -> bool:
        """
        Updates the reputation of a peer by increasing the reputation score and index.

        The event and the new total are written together, in one transaction: a score
        whose history does not add up to it is worse than either alone, since there is
        then no way to tell which of the two is wrong.

        Args:
            peer_id (str): The ID of the peer whose reputation is to be updated.
            amount (int): The amount to add to the reputation score.
            reason (str): Why, from `reputation_system.reasons.Reason`. Required --
                an unattributed score change is what this table exists to end.

        Returns:
            bool: True if the update was successful, False otherwise.
        """
        try:
            # Fetch current reputation score and index
            result = self._execute('SELECT reputation_score, reputation_index FROM peer WHERE id = ?', (peer_id,))
            row = result.fetchone()

            if row:
                current_score = row['reputation_score'] or 0  # Handle potential NULL values
                current_index = row['reputation_index'] or 0

                # Update the reputation score and index
                new_score = current_score + amount
                new_index = current_index + 1

                statements = [
                    ('''
                        UPDATE peer SET reputation_score = ?, reputation_index = ? WHERE id = ?
                    ''', (new_score, new_index, peer_id)),
                    ('''
                        INSERT INTO reputation_events (
                            subject_kind, subject_id, amount, reason, score_after
                        ) VALUES ('peer', ?, ?, ?, ?)
                    ''', (peer_id, int(amount), reason, new_score)),
                ]
                if new_index % SQLConnection.PRUNE_EVENTS_EVERY == 0:
                    statements.append(self._prune_events_statement('peer', peer_id))
                self._execute2(statements)

                return True
            else:
                raise Exception(f'Peer not found: {peer_id}')
        except Exception as e:
            logger.LOGGER(f'Error updating reputation for peer {short_key(peer_id)}: {e}')
            return False

    def update_reputation_service(self, service_id: str, amount: int, reason: str) -> bool:
        """Move a service's score, and say why.

        Scored by `service_id` rather than by instance: the instance that misbehaved is
        gone minutes later, while the service is what gets run again -- and what a
        balancer would eventually weigh. The event still names the instance through
        `reason` plus its timestamp, so a history points at a run.

        Upserts, because a service has no row anywhere until it first scores; services
        themselves live in the registry, on disk.
        """
        try:
            result = self._execute(
                'SELECT reputation_score, reputation_index FROM service_reputation WHERE service_id = ?',
                (service_id,)
            )
            row = result.fetchone()
            new_score = (row['reputation_score'] if row else 0) + amount
            new_index = (row['reputation_index'] if row else 0) + 1

            statements = [
                ('''
                    INSERT INTO service_reputation (service_id, reputation_score, reputation_index)
                    VALUES (?, ?, ?)
                    ON CONFLICT(service_id) DO UPDATE SET
                        reputation_score = excluded.reputation_score,
                        reputation_index = excluded.reputation_index
                ''', (service_id, new_score, new_index)),
                ('''
                    INSERT INTO reputation_events (
                        subject_kind, subject_id, amount, reason, score_after
                    ) VALUES ('service', ?, ?, ?, ?)
                ''', (service_id, int(amount), reason, new_score)),
            ]
            if new_index % SQLConnection.PRUNE_EVENTS_EVERY == 0:
                statements.append(self._prune_events_statement('service', service_id))
            self._execute2(statements)
            return True
        except Exception as e:
            logger.LOGGER(f'Error updating reputation for service {service_id}: {e}')
            return False

    def get_service_reputation(self, service_id: str) -> Optional[int]:
        """A service's running score, or None if it has never been scored."""
        try:
            result = self._execute(
                'SELECT reputation_score FROM service_reputation WHERE service_id = ?',
                (service_id,)
            )
            row = result.fetchone()
            return row['reputation_score'] if row else None
        except Exception as e:
            logger.LOGGER(f'Error fetching reputation for service {service_id}: {e}')
            return None

    def get_reputation_events(self, subject_kind: str, subject_id: str,
                              limit: int = 20) -> List[dict]:
        """The last ``limit`` things that moved this subject's score, newest first."""
        if subject_kind not in ('peer', 'service'):
            logger.LOGGER(f'Unknown reputation subject kind {subject_kind!r}.')
            return []
        try:
            result = self._execute('''
                SELECT id, subject_kind, subject_id, amount, reason, score_after, created_at
                FROM reputation_events
                WHERE subject_kind = ? AND subject_id = ?
                ORDER BY created_at DESC, id DESC LIMIT ?
            ''', (subject_kind, subject_id, int(limit)))
            return [dict(row) for row in result.fetchall()]
        except Exception as e:
            logger.LOGGER(f'Error fetching reputation events for {subject_id}: {e}')
            return []

    def get_reputation(self, peer_id: str) -> Optional[float]:
        """
        Retrieves the reputation score for a peer, adjusted by the reputation index.

        Args:
            peer_id (str): The ID of the peer whose reputation is to be retrieved.

        Returns:
            Optional[float]: The adjusted reputation score, or None if the peer is not found.
        """
        try:
            # Fetch current reputation score and index
            result = self._execute('SELECT reputation_score, reputation_index FROM peer WHERE id = ?', (peer_id,))
            row = result.fetchone()

            if row:
                reputation_score = row['reputation_score'] or 0  # Handle potential NULL values
                reputation_index = row['reputation_index'] or 1  # Default to 1 to avoid division by zero

                # Calculate the adjusted reputation score
                adjusted_reputation = reputation_score * (1 + math.log(reputation_index))

                return adjusted_reputation
            else:
                raise Exception(f'Peer not found: {peer_id}')
        except Exception as e:
            logger.LOGGER(f'Error fetching reputation for peer {short_key(peer_id)}: {e}')
            return None
        
    def total_peer_reputation(self) -> float:
        """
        Fetch the total sum of the reputation of all the peers
        """
        total_amount_result = self._execute('SELECT SUM(reputation_score) AS total_amount FROM peer')
        total_amount_row = total_amount_result.fetchone()
        total_amount = total_amount_row['total_amount'] or 0
        return total_amount

    def submit_to_ledger(self, submit: Callable[[List[Tuple[Optional[str], int, Optional[bytes]]]], bool], force_submit: bool = False) -> bool:
        """
        Submits the reputation data of all peers to the ledger if the condition
        (reputation_index - last_index_on_ledger > LEDGER_REPUTATION_SUBMISSION_THRESHOLD) is met.

        Args:
            submit (Callable[[List[Tuple[Optional[str], int, Optional[bytes]]]], bool]): A function that submits the
                peer's reputation data to the ledger. It takes a list of tuples where the first element is the peer's
                public key -- the target the opinion is about -- the second element is the amount (int), and the third
                element is the content of the opinion. The content is always None: the opinion type ``celaut-node``
                has an empty content, and the ``Peer`` of a node is not a part of it. A first element of None means
                "ourselves".

        Returns:
            bool: True if the submission was successful, False otherwise.
        """

        try:
            result = self._execute('''
                SELECT
                    p.id,
                    p.reputation_score,
                    p.reputation_index,
                    p.last_index_on_ledger
                FROM peer p
            ''')

            rows = result.fetchall()

            if not rows and not force_submit:
                return True

            # The reputation data of each peer
            peers_dict = {}
            for row in rows:
                peers_dict[row['id']] = {
                    'reputation_score': row['reputation_score'] or 0,
                    'reputation_index': row['reputation_index'] or 0,
                    'last_index_on_ledger': row['last_index_on_ledger'] or 0
                }

            # List to hold data for peers that need to be submitted to the ledger
            needs_submit = force_submit

            # The peers of the proof, with their scores. The opinion is about the peer
            # itself, addressed by its public key (issue #281), so every peer we hold a
            # score on is publishable.
            scores = {}
            threshold = env_manager.get("ledgers.ergo.reputation.LEDGER_REPUTATION_SUBMISSION_THRESHOLD")
            for peer_id, data in peers_dict.items():
                if data['reputation_index'] - data['last_index_on_ledger'] >= threshold:
                    logger.LOGGER(f'Peer {short_key(peer_id)} meets the submission threshold.')
                    needs_submit = True
                # Proof percentage doesn't need to be changed itself, but needs to be updated if others do.
                elif data['last_index_on_ledger'] > 0:
                    logger.LOGGER(f'Peer {short_key(peer_id)} does not meet the submission threshold, but is included in the proof.')
                else:
                    continue
                scores[peer_id] = data['reputation_score']

            # 1 token is for the node instance, and the peers of the proof share the rest.
            shares = _token_shares(scores, TOTAL_REPUTATION_TOKEN_AMOUNT - 1)
            if shares:
                to_submit = [(peer_id, amount, None) for peer_id, amount in shares.items()]
                to_submit.append((None, 1, None))  # This will be treated as a pointer to itself, used to include the node instance in the proof
            else:  # No peer gets a token: the node box holds the total amount.
                to_submit = [(None, TOTAL_REPUTATION_TOKEN_AMOUNT, None)]


            # Attempt to submit the data to the ledger
            if needs_submit:
                success = submit(to_submit)
                if success:
                    logger.LOGGER('Reputation proofs submitted successfully.')
                    # Update the last index on ledger for all peers of the proof
                    for peer_id in scores:
                        self._execute('UPDATE peer SET last_index_on_ledger = ? WHERE id = ?', (peers_dict[peer_id]['reputation_index'], peer_id))
                    return True
                else:
                    logger.LOGGER('Failed to submit to ledger for some or all peers.')
                    return False
            else:
                return True

        except Exception as e:
            logger.LOGGER(f'Error submitting to ledger: {e}')
            return False

    def update_double_attempt_retry_time_on_ledger(self, ledger: str):
        """Put ``ledger`` on cooldown for 10 minutes after a double-spending attempt.

        Args:
            ledger: The local name of the ledger (``"ergo-mainnet"``), which is what
                :class:`~src.payment_system.exceptions.DoubleSpendingAttempt` is raised
                with and what every caller on the payment path holds.

        An upsert rather than an UPDATE, because the row exists only to record a
        cooldown: a chain that has never had one has no row at all. The previous
        version keyed the table by the sha3 of a serialized ``Contract.Ledger`` and
        was handed the tag, so its ``WHERE hash = 'ergo'`` matched nothing -- the
        cooldown was written to zero rows and no ledger was ever actually paused.
        """
        self._execute(
            """
            INSERT INTO ledger (tag, double_spending_retry_time)
            VALUES (?, DATETIME('now', '+10 minutes'))
            ON CONFLICT (tag)
            DO UPDATE SET double_spending_retry_time = DATETIME('now', '+10 minutes')
            """,
            (ledger,),
        )

    def check_if_ledger_is_available(self, ledger: str) -> bool:
        """Whether ``ledger`` may be used right now.

        Args:
            ledger: The local name of the ledger (``"ergo-mainnet"``).

        Returns:
            bool: True unless a double-spending cooldown is still running.

        **No row means available.** The table records cooldowns, not ledgers, so
        absence is the normal state of a chain nothing has gone wrong on -- answering
        False there would refuse every payment on every ledger that had never failed.

        The deadline is compared **in SQL**, against the same clock that wrote it. Doing
        it in Python got the answer wrong twice over: ``datetime.utcnow()`` is an
        ``AttributeError`` here (this module imports the *module*, not the class), and
        had it resolved, it would have compared SQLite's ``'YYYY-MM-DD HH:MM:SS'`` with
        ``isoformat()``'s ``'YYYY-MM-DDTHH:MM:SS.ffffff'`` as strings -- and a space
        sorts before a ``T``, so a live cooldown reads as expired.
        """
        row = self._execute(
            """
            SELECT 1 FROM ledger
            WHERE tag = ?
              AND double_spending_retry_time IS NOT NULL
              AND double_spending_retry_time > DATETIME('now')
            """,
            (ledger,),
        ).fetchone()

        return row is None

    def get_peers(self) -> List[dict]:
        """
        Fetches all peers from the database.

        Returns:
            List[dict]: A list of dictionaries containing peer details.
        """
        result = self._execute('''
            SELECT id, token, remote_client_id, balance_mu FROM peer
        ''')

        peers = []
        for row in result.fetchall():
            peer = dict(row)
            peer['balance_mu'] = int(peer.pop('balance_mu'))
            peers.append(peer)

        return peers

    def get_peer_by_id(self, peer_id: str) -> dict:
        """
        Fetches details of a peer by its ID from the database.

        Parameters:
        - peer_id (str): The unique identifier of the peer.

        Returns:
        - dict: A dictionary containing peer details if found, otherwise an empty dictionary.
        """
        try:
            # Execute SQL query to retrieve peer details by ID
            result = self._execute('SELECT * FROM peer WHERE id = ?', (peer_id,))
            row = result.fetchone()

            if row:
                # Convert the row to a dictionary
                peer_info = dict(row)
                # The balance is stored as TEXT and is an integer everywhere else (Python ints
                # are unbounded; a float both loses precision and re-serializes as
                # "1e+64", which `from_amount` cannot parse back).
                peer_info['balance_mu'] = int(Decimal(str(peer_info.pop('balance_mu') or 0)))
                return peer_info
            else:
                return {}  # Return empty dict if peer not found
        except Exception as e:
            logger.LOGGER(f'Error fetching peer details for ID {short_key(peer_id)}: {e}')
            return {}
        
    def get_peer_contract_rate(self, peer_id: str, contract_hash: str,
                               ledger: Optional[celaut_pb2.Descriptor]) -> Optional[int]:
        """
        Fetches the mu_per_unit rate for a specific contract instance, identified by
        peer, contract hash, and ledger.

        Parameters:
        - peer_id (str): The unique identifier of the peer.
        - contract_hash (str): The hash of the contract.
        - ledger (Descriptor): The ledger, in catalog form. The row has the key of an equal
          formal (``ledger_descriptors.ledger_key``). None when this node declares no ledger
          for its network: there is no rate.

        Returns:
        - int: The mu_per_unit rate as an integer if the contract instance is found.
        - None: If the contract instance is not found or an error occurs.
        """
        if ledger is None:
            return None
        key = ledger_key(ledger)
        try:
            row = self._execute(
                """
                SELECT mu_per_unit
                FROM contract_instance
                WHERE peer_id = ? AND contract_hash = ? AND formal = ?
                """,
                (peer_id, contract_hash, key),
            ).fetchone()

            if not row:
                return None

            rate_str = row['mu_per_unit']
            try:
                return int(rate_str)
            except (ValueError, TypeError) as ve:
                logger.LOGGER(
                    f'Error converting stored mu_per_unit "{rate_str}" to int for '
                    f'instance: peer={short_key(peer_id)}, contract={contract_hash}, '
                    f'ledger={ledger_name(key)}. Error: {ve}'
                )
                return None

        except Exception as e:
            # Catch potential database errors during execution
            logger.LOGGER(
                f'Database error fetching the mu_per_unit rate for instance: '
                f'peer={short_key(peer_id)}, contract={contract_hash}, '
                f'ledger={ledger_name(key)}. Error: {e}'
            )
            return None

    def get_peer_payment_contracts(self, peer_id: str) -> List[dict]:
        """
        Lists every payment contract instance registered for a peer.

        Args:
            peer_id (str): The peer id (``"LOCAL"`` for our own contracts).

        Returns:
            List[dict]: One entry per ``contract_instance`` row, each with
            ``contract_hash``, ``ledger``, ``ledger_tag``, ``address``, ``token_id`` and
            ``mu_per_unit`` (int, or None if unset/invalid).

        ``ledger`` is the key of the ledger (``ledger_descriptors.ledger_key``). Compare it.
        ``ledger_tag`` is its local name (``ledger_descriptors.ledger_name``), for a person.
        """
        rows = self._execute(
            "SELECT contract_hash, formal, address, token_id, mu_per_unit "
            "FROM contract_instance WHERE peer_id = ?",
            (peer_id,)
        ).fetchall()

        contracts = []
        for row in rows:
            try:
                mu_per_unit = int(row['mu_per_unit'])
            except (TypeError, ValueError):
                mu_per_unit = None

            contracts.append({
                'contract_hash': row['contract_hash'],
                'ledger': row['formal'],
                'ledger_tag': ledger_name(row['formal']),
                'address': row['address'],
                # A payment method is ledger + contract + asset. Without the asset, two
                # rows of one contract look like one row duplicated with two different
                # rates -- which is exactly what `_rates_by_payment_system` refuses as a
                # conflicting advertisement.
                'token_id': row['token_id'] or "",
                'mu_per_unit': mu_per_unit,
            })

        return contracts

    def get_peers_id(self) -> List[str]:
        """
        Fetches all peer IDs from the database.

        Returns:
            List[str]: A list of peer IDs.
        """
        try:
            result = self._execute("SELECT id FROM peer")
            peer_ids = [row[0] for row in result.fetchall()]
            return peer_ids
        except sqlite3.Error as e:
            logger.LOGGER(f'Error fetching peer IDs: {e}')
            return []

    def add_balance_to_peer(self, peer_id: str, balance_mu: int) -> bool:
        """
        Adds the specified amount of balance_mu to the existing balance_mu value of a peer.

        **``balance_mu`` is in the PEER's MU**, for the same reason and on the same
        column as ``refresh_balance_for_peer``: a deposit credits the peer's own
        accounting, so what we add has to be the figure the peer was told (see
        ``payment_process.__deposit_amounts``), not the one that left our wallet.

        Parameters:
        - peer_id (str): The unique identifier of the peer.
        - balance_mu (int): The amount to add, in the peer's own MU.

        Returns:
        - bool: True if the operation was successful, False otherwise.
        """
        try:
            # Retrieve the current balance_mu values from the database.
            result = self._execute('SELECT balance_mu FROM peer WHERE id = ?', (peer_id,))
            row = result.fetchone()

            if row:
                current_gas = int(row['balance_mu'])

                # Add the specified balance_mu to the current amount.
                total_gas = str(current_gas + balance_mu)

                # Get the current timestamp for balance_last_update.
                current_time = datetime.datetime.now().isoformat()

                # Update the peer's balance_mu values and balance_last_update in the database.
                self._execute('''
                    UPDATE peer SET balance_mu = ?, balance_last_update = ? WHERE id = ?
                ''', (total_gas, current_time, peer_id))

                return True
            else:
                raise Exception(f'Peer not found: {peer_id}')
        except Exception as e:
            logger.LOGGER(f'Error adding balance_mu to peer {short_key(peer_id)}: {e}')
            return False

    def refresh_balance_for_peer(self, peer_id: str, balance_mu: int) -> bool:
        """
        Sets the balance_mu value of a peer to a specified amount, replacing any existing value.

        **``balance_mu`` is in the PEER's MU, not ours.** MU is an internal unit and
        two nodes do not share a scale; this column stores the peer's own accounting
        of what we hold there, exactly as its ``Metrics`` reported it. Storing a
        converted figure would bake a rate into the row and go stale the moment
        either node changed it. The conversion into our MU happens on read, in
        ``manager.metrics.balance_on_other_peer``, which is the only thing callers
        should use to compare this against a local cost.

        Parameters:
        - peer_id (str): The unique identifier of the peer.
        - balance_mu (int): The new balance_mu amount to set for the peer, in the
          peer's own MU.

        Returns:
        - bool: True if the operation was successful, False otherwise.
        """
        try:
            balance_mu = str(balance_mu)

            # Get the current timestamp for balance_last_update.
            current_time = datetime.datetime.now().isoformat()

            # Update the peer's balance_mu and balance_last_update directly in the database.
            # A successful read ends the series of failures (issue #769).
            self._execute('''
                UPDATE peer SET balance_mu = ?, balance_last_update = ?,
                                balance_last_error = NULL, balance_error_since = NULL
                WHERE id = ?
            ''', (balance_mu, current_time, peer_id))

            return True
        except Exception as e:
            logger.LOGGER(f'Error refreshing balance_mu for peer {short_key(peer_id)}: {e}')
            return False

    def record_balance_error(self, peer_id: str, reason: str) -> bool:
        """
        Records that our balance on a peer could not be read, and why (issue #769).

        ``balance_last_error`` always takes the latest reason. ``balance_error_since``
        is set only when it is empty: it marks the start of the series of failures, so a
        second failure in a row does not move it. ``refresh_balance_for_peer`` clears
        both. The balance and ``balance_last_update`` are not touched: they stay the last
        good read.

        Does nothing if the peer does not exist. Never raises: it runs in the
        maintenance tick, in the handler of the failure itself.

        Returns True if a row was updated.
        """
        try:
            current_time = datetime.datetime.now().isoformat()
            cursor = self._execute('''
                UPDATE peer SET balance_last_error = ?,
                                balance_error_since = COALESCE(balance_error_since, ?)
                WHERE id = ?
            ''', (reason, current_time, peer_id))
            return cursor.rowcount > 0
        except Exception as e:
            logger.LOGGER(f'Error recording the balance error for peer {short_key(peer_id)}: {e}')
            return False

    def add_peer(self, peer_id: str, advertisement: bytes,
                 learned_via_gossip: bool = False) -> bool:
        """
        Adds a peer to the database.

        Args:
            peer_id (str): The ID of the peer to add.
            advertisement (bytes): Serialized ``celaut.Peer`` holding what the peer
                declares node-wide (payment contracts and rates). Its addresses are
                stored separately, one ``uri`` row each.
            learned_via_gossip (bool): The claim was relayed by a third party rather
                than made by the peer to us or fetched by us from it; see
                :meth:`peer_learned_via_gossip`.

        Returns:
            bool: True if the peer was successfully added, False otherwise.
        """
        logger.LOGGER(f'Attempting to add peer {short_key(peer_id)}')

        if not self.peer_exists(peer_id=peer_id):
            try:
                self._execute('''
                    INSERT INTO peer (id, advertisement, remote_client_id, balance_mu, learned_via_gossip)
                    VALUES (?, ?, '', '0', ?)  -- Initialize with empty remote_client_id and 0 balance_mu
                ''', (peer_id, _compact(advertisement), int(bool(learned_via_gossip))))
                logger.LOGGER(f'Peer {short_key(peer_id)} added')
                return True
            except sqlite3.Error as e:
                logger.LOGGER(f'Failed to add peer {short_key(peer_id)}: {e}')
                return False
        else:
            logger.LOGGER(f'Peer {short_key(peer_id)} already exists')
            return False

    def set_peer_advertisement(self, peer_id: str, advertisement: bytes) -> None:
        """Refresh what a known peer declares node-wide (payment contracts, rates)."""
        self._execute(
            "UPDATE peer SET advertisement = ? WHERE id = ?", (_compact(advertisement), peer_id)
        )

    def get_peer_advertisement(self, peer_id: str, stored: bool = False) -> Union[
            bytes, ReceivedSigned, celaut_pb2.Signed, None]:
        """The peer's last stored node-wide declaration, or None if it has none.

        The result is a ``Signed`` with its big texts in a file (``_open``), to relay it.
        ``stored`` gives the stored form (bytes): read it with
        ``peer_gossip.announcement_of``."""
        row = self._execute(
            "SELECT advertisement FROM peer WHERE id = ?", (peer_id,)
        ).fetchone()
        if not row or not row[0]:
            return None
        return row[0] if stored else _open(row[0])

    def add_peer_uri(self, uri: celaut_pb2.Uri, peer_id: str, transport: str, bibliography=()):
        """
        Adds or merges one of a peer's addresses into the database.

        Upserts on (peer_id, ip, port): inserted if new, refreshed otherwise, instead
        of always inserting a fresh row. This makes re-registering an already-known
        peer (a reconnect, a pay-time refresh, a re-introduction) idempotent by
        construction, and lets a peer accumulate several reachable addresses over time
        instead of losing every one but the last it happened to advertise (issue #236).

        Args:
            uri (celaut_pb2.Uri): The address to add.
            peer_id (str): The ID of the peer that announced it.
            transport (str): Host-supported transport this address speaks ("tcp"/"udp"),
                resolved from the root of ``uri.protocol`` by the caller.
            bibliography: The bibliography of the artifact that holds ``uri``.
        """
        # Single atomic upsert against idx_uri_peer_ip_port. A SELECT-then-INSERT would
        # race: _execute commits per statement, so the lock is released in between and
        # two concurrent IntroducePeer threads would both insert.
        self._execute(
            "INSERT INTO uri (peer_id, ip, port, expiry_unix_timestamp, transport) "
            "VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT (peer_id, ip, port) DO UPDATE SET "
            "expiry_unix_timestamp = excluded.expiry_unix_timestamp, "
            "transport = excluded.transport",
            (
                peer_id,
                uri.ip,
                uri.port,
                uri_facts.expiry_of(uri, bibliography) or None,
                transport,
            ),
        )

    def add_contract(self, contract: celaut_pb2.Contract, peer_id: str = LOCAL_PEER_ID, mu_per_unit: int = 0,
                     bibliography=None):
        """
        Registers one payment method advertised by a peer (or by this node).

        Args:
            contract (celaut_pb2.Contract): The contract to add.
            peer_id (Optional[str]): The ID of the peer or None for a self contract (to be send to clients.)
            mu_per_unit (Int): MU that one unit of this contract is worth.
            bibliography: The bibliography of the artifact that holds the contract (the
                ``Signed`` of a peer). ``None`` says that the contract is in catalog form.

        Neither the ledger nor the contract is stored as an object any more. Which
        ledgers and contracts exist is settled by the build -- `contracts/registry.py`
        lists them and each interface module declares its own identity -- and an
        advertisement for one this node does not implement can never be settled
        through, because the payer resolves `process_payment` out of that same
        registry. So the only parts worth keeping are the ones a lookup is keyed by:
        the key of the ledger and the contract-type hash.
        """
        # The per-instance value is the raw ErgoTree/propositionBytes (script xattr). It is
        # stored as hex so it round-trips as binary, never as a textual address. The
        # contract_hash keys on the formal of the payment protocol (#671), which is STABLE
        # and wallet-independent, so the same kind of contract matches across nodes. A
        # contract with no protocol formal is not registered: this node cannot pay it.
        raw_script: bytes = get_script(contract)
        type_bytes: bytes = contract_protocol_id(contract, bibliography)
        if not type_bytes:
            logger.LOGGER(
                f"Not registering a contract from {short_key(peer_id)}: it has no payment protocol, "
                "so this node cannot pay to it."
            )
            return
        instance_value: str = raw_script.hex() if raw_script else get_address(contract)
        # Which asset this method settles in. It has always been advertised and this was
        # the one place that dropped it -- so a node offering ERG and a token on the same
        # contract wrote both rates to one row, and the second silently replaced the
        # first. Every peer then converted ERG amounts at the token's rate.
        # Normalised the way `MethodKey` normalises it: a token id is 64 hex characters
        # and a peer may advertise it in either case, while this column is queried by
        # exact match. Stored as advertised, the same asset would be two rows with two
        # rates and neither would be found by the method keyed on the other.
        asset: str = _normalized_asset(get_token_id(contract))

        # The formal, and nothing else, is the identity of the ledger (#782). The tags and the
        # prose are the words of the sender.
        formal: str = ledger_key(contract.ledger, bibliography)
        if not formal:
            logger.LOGGER(
                f"Not registering a contract from {short_key(peer_id)}: its ledger has no "
                "valid formal, so there is nothing to match it by."
            )
            return

        contract_hash: str = sha3_256(type_bytes).hexdigest()
        gas_str = str(mu_per_unit)

        # Upsert, not INSERT OR IGNORE: a peer re-advertises its rate on every
        # refresh (`manager.update_peer_instance`), and ignoring the row froze
        # `mu_per_unit` at whatever it announced the first time we ever saw it.
        # Converting MU with a stale rate misprices delegation and, on the
        # payment path, gets a deposit rejected with the money already on-chain.
        self._execute("INSERT INTO contract_instance "
                    "(address, formal, contract_hash, token_id, peer_id, mu_per_unit) "
                    "VALUES (?,?,?,?,?,?) "
                    "ON CONFLICT (address, formal, contract_hash, token_id, peer_id) "
                    "DO UPDATE SET mu_per_unit = excluded.mu_per_unit",
                    (instance_value, formal, contract_hash, asset, peer_id, gas_str))

    def delete_peer_contracts_not_on(self, peer_id: str, ledgers: List[str]) -> None:
        """Remove the contracts of ``peer_id`` on the ledgers whose key is not in ``ledgers``."""
        marks = ", ".join("?" for _ in ledgers)
        self._execute(
            f"DELETE FROM contract_instance WHERE peer_id = ? AND formal NOT IN ({marks})",
            (peer_id, *ledgers))

    def get_peer_contract_instances(self, contract_hash: str, peer_id: str = LOCAL_PEER_ID,
                                    asset: Optional[str] = None,
                                    ledger: Optional["celaut_pb2.Descriptor"] = None,
                                    ) -> Generator[Tuple[bytes, str, str], None, None]:
        """
        Retrieves all contract instances for a given contract hash and peer ID.

        Args:
            contract_hash (str): Contract hash
            peer_id (str): Peer ID, defaults to "LOCAL".
            asset (str): Only the instances settling in this asset, when given. A
                payment method is ledger + contract + asset, so a caller paying in one
                asset must not be handed another's rows -- on Ergo they share a
                contract, a script and an address, and differ only here.
            ledger (Contract.Ledger): Only the instances on this ledger, when given (in
                catalog form): the row has the key of an equal formal. A row written on
                another network of the same chain is not given back. A ledger with no
                formal has no instance.

        Yields:
            Tuple[bytes, str, str]: the raw script, the local name of the ledger, and the
            asset.

        The local name (``ledger_descriptors.ledger_name``) comes from the file with the
        formal of the row. The contract interfaces check it against their own
        ``ledger_tag()``.
        """
        query = ("SELECT address, token_id, formal FROM contract_instance "
                 "WHERE contract_hash = ? AND peer_id = ?")
        params: tuple = (contract_hash, peer_id)
        if asset is not None:
            query += " AND token_id = ?"
            params = params + (asset,)
        if ledger is not None:
            query += " AND formal = ?"
            params = params + (ledger_key(ledger),)
        cursor = self._execute(query, params)
        for row in cursor.fetchall():
            stored = row['address'] or ""
            try:
                # Ergo instances store the raw ErgoTree/propositionBytes as hex.
                script: bytes = bytes.fromhex(stored)
            except (ValueError, TypeError):
                # Legacy/simulator instances stored a textual value.
                script = stored.encode('utf-8')

            yield script, ledger_name(row['formal']), (row['token_id'] or "")

    def peer_exists(self, peer_id: str) -> bool:
        """
        Checks if a peer exists in the database.

        Args:
            peer_id (str): The ID of the peer to check.

        Returns:
            bool: True if the peer exists, False otherwise.
        """
        result = self._execute('''
            SELECT COUNT(*)
            FROM peer
            WHERE id = ?
        ''', (peer_id,))
        return result.fetchone()[0] > 0

    def set_forced_execution_peer(self, token: str, peer_id: str) -> None:
        """
        Records that the `StartService` call correlated with ``token`` (its
        ``recursion_guard_token``, set by `nodo force_execution` before opening
        the call) must be delegated straight to ``peer_id``, bypassing
        ``execution_balancer``.

        Keyed by a fresh, single-use token rather than the client id: dev
        client ids are drawn from a small reusable pool (see
        `manager.get_execute_client`), so keying on the client id could leak a
        stale forced-peer hint onto a later, unrelated `nodo execute` call that
        happens to draw the same recycled id.

        Args:
            token (str): The one-time correlation token for this call.
            peer_id (str): The peer to force delegation to.
        """
        self._execute(
            "INSERT OR REPLACE INTO forced_execution_peer (token, peer_id) VALUES (?, ?)",
            (token, peer_id)
        )

    def pop_forced_execution_peer(self, token: str) -> Optional[str]:
        """
        Reads and deletes the forced-peer hint for ``token``, if any.

        Consuming it (rather than just reading it) means the hint can only ever
        apply to the single `launch_service` call it was created for.

        Args:
            token (str): The one-time correlation token to look up.

        Returns:
            Optional[str]: The peer id to force delegation to, or None if no
            hint is recorded for this token.
        """
        row = self._execute(
            "SELECT peer_id FROM forced_execution_peer WHERE token = ?", (token,)
        ).fetchone()
        if not row:
            return None
        self._execute("DELETE FROM forced_execution_peer WHERE token = ?", (token,))
        return row['peer_id']

    def remove_peer(self, peer_id: str) -> bool:
        """
        Removes a peer from the database along with all related records.
        This includes contract_instances and URIs associated with the peer.

        Args:
            peer_id (str): The ID of the peer to remove.

        Returns:
            bool: True if the peer was successfully removed, False otherwise.
        """
        try:
            # Define all deletion queries in proper order
            deletion_queries = [
                # Delete URIs announced by this peer
                ('DELETE FROM uri WHERE peer_id = ?', (peer_id,)),

                # Delete contract instances related to this peer
                ('DELETE FROM contract_instance WHERE peer_id = ?', (peer_id,)),
                
                # Delete the peer itself
                ('DELETE FROM peer WHERE id = ?', (peer_id,))
            ]
            
            # Execute all deletions in a single transaction
            self._execute2(deletion_queries)
            
            logger.LOGGER(f'Peer {short_key(peer_id)} and all related records removed from the database')
            return True
            
        except sqlite3.Error as e:
            logger.LOGGER(f'Failed to remove peer {short_key(peer_id)}: {e}')
            return False

    def prune_peer_uris(self, peer_id: str, keep: Iterable[Tuple[str, int]]) -> int:
        """Drop every URI of ``peer_id`` that is not in ``keep``; return how many went.

        Merging alone would let a peer's addresses grow without bound and, worse, keep
        a superseded one forever: ``generate_uris_by_peer_id`` yields in insertion
        order, so the *stale* address is the one every ``next(...)`` call site picks
        while anything still answers on it -- exactly the downgrade the signed ``ts``
        anti-replay check exists to prevent, arriving through the back door. Only ever
        driven by a verified, strictly-newer announcement, so an unsigned or replayed
        message can never prune a peer's real addresses.
        """
        kept = {(str(ip), int(port)) for ip, port in keep}
        current = self._execute(
            "SELECT u.id, u.ip, u.port FROM uri u "
            "WHERE u.peer_id = ?",
            (peer_id,),
        ).fetchall()

        stale = [row[0] for row in current if (str(row[1]), int(row[2])) not in kept]
        if not stale:
            return 0
        self._execute2([
            (f"DELETE FROM uri WHERE id IN ({','.join('?' * len(stale))})", tuple(stale)),
        ])
        logger.LOGGER(f'Pruned {len(stale)} superseded URI(s) from peer {short_key(peer_id)}.')
        return len(stale)

    def peer_learned_via_gossip(self, peer_id: str) -> bool:
        """Was ``peer_id`` registered from a third party's gossip, and not chosen since?

        Issue #427. Minting a keypair is free, so a relayed claim is nobody's choice:
        the automatic refill must not send it money until this node has dialled it
        (``nodo connect``) or paid it by hand -- see :meth:`mark_peer_chosen`.
        """
        row = self._execute(
            "SELECT learned_via_gossip FROM peer WHERE id = ?", (peer_id,)
        ).fetchone()
        return bool(row and row[0])

    def mark_peer_chosen(self, peer_id: str) -> None:
        """Clear :meth:`peer_learned_via_gossip`: this node has now chosen the peer."""
        self._execute(
            "UPDATE peer SET learned_via_gossip = 0 WHERE id = ?", (peer_id,)
        )

    def get_peer_last_ts(self, peer_id: str) -> Optional[int]:
        """The ``ts`` of the last signed Peer message accepted from ``peer_id``.

        None when the peer has never presented one (it is being seen for the first
        time), so the caller's "strictly newer than last accepted" anti-replay check
        has nothing to compare against and lets the message through.
        """
        row = self._execute(
            "SELECT last_ts FROM peer WHERE id = ?", (peer_id,)
        ).fetchone()
        return int(row[0]) if row and row[0] is not None else None

    def set_peer_last_ts(self, peer_id: str, ts: int) -> None:
        """Record the ``ts`` of the last signed Peer message accepted from ``peer_id``."""
        self._execute(
            "UPDATE peer SET last_ts = ? WHERE id = ?",
            (int(ts), peer_id),
        )

    def get_peer_expiry_unix_timestamp(self, peer_id: str) -> Optional[int]:
        """When the soonest of ``peer_id``'s announced addresses may stop being valid, or None."""
        row = self._execute(
            "SELECT MIN(expiry_unix_timestamp) FROM uri "
            "WHERE peer_id = ? AND expiry_unix_timestamp > 0",
            (peer_id,),
        ).fetchone()
        return int(row[0]) if row and row[0] is not None else None

    def uri_exists(self, uri: str|celaut_pb2.Uri) -> bool:
        """
        Checks if a URI (ip:port) exists in the database.

        Args:
            uri (str | celaut_pb2.Uri): 
                The URI to check. It can be a string in the format 'ip:port' 
                or an instance of `celaut_pb2.Uri` with `ip` and `port` attributes.

        Returns:
            bool: True if the URI exists, False otherwise.
        """
        try:
            # Split the URI into IP and port
            if type(uri) is str:
                
                ip, port = uri.split(':')
            else:
                ip, port = uri.ip, uri.port
            port = int(port)  # Convert port to an integer

            # Query the database to check if the IP and port exist
            result = self._execute('''
                SELECT COUNT(*)
                FROM uri
                WHERE ip = ? AND port = ?
            ''', (ip, port))

            return result.fetchone()[0] > 0
        except ValueError:
            # Handle the case where the URI is not in the correct format
            logger.LOGGER(f'Invalid URI format: {uri}. Expected format is "ip:port".')
            return False

    def claim_uri(self, uri: str | celaut_pb2.Uri, peer_id: str) -> List[str]:
        """Take ``uri`` (ip:port) away from every peer other than ``peer_id``.

        An address reaches exactly one node, so two peers holding it means one of them
        is stale -- typically the same host after it regenerated its wallet mnemonic,
        which changes the identity key its peer_id *is*. The old row then keeps an
        address that answers as somebody else, and ``generate_uris_by_peer_id`` hands it
        out in insertion order, so the dead peer_id is the one picked first.

        Only ever called for an address this node dialled itself and got a verified
        identity back from, so the claim is one we checked rather than one a peer merely
        asserted: a peer announcing an address it does not own cannot use this to strip
        it from its rightful owner.

        Returns the peer ids the address was removed from (empty when nobody else held
        it), so the caller can say so out loud.
        """
        try:
            if type(uri) is str:
                ip, port = uri.rsplit(':', 1)
            else:
                ip, port = uri.ip, uri.port
            port = int(port)
        except ValueError:
            logger.LOGGER(f'Invalid URI format: {uri}. Expected format is "ip:port".')
            return []

        previous = [
            row['peer_id'] for row in self._execute(
                "SELECT DISTINCT peer_id FROM uri WHERE ip = ? AND port = ? AND peer_id != ?",
                (ip, port, peer_id),
            ).fetchall()
        ]
        if not previous:
            return []

        self._execute(
            "DELETE FROM uri WHERE ip = ? AND port = ? AND peer_id != ?",
            (ip, port, peer_id),
        )
        logger.LOGGER(
            f"Address {ip}:{port} now belongs to peer {short_key(peer_id)}; removed it from "
            f"{', '.join(previous)}."
        )
        return previous

    def add_external_client(self, peer_id: str, client_id: str) -> bool:
        """
        Associates an external client ID with an existing peer.

        Args:
            peer_id (str): The ID of the peer.
            client_id (str): The external client ID to associate.

        Returns:
            bool: True if the association was successful, False otherwise.
        """
        logger.LOGGER(f'Attempting to add external client {client_id} for peer {short_key(peer_id)}')

        if not self.peer_exists(peer_id=peer_id):
            logger.LOGGER(f'Peer {short_key(peer_id)} does not exist in the database')
            return False

        try:
            # A new client is a new account on the peer, which starts from its genesis:
            # the mark goes with it, so that it is never older than the account
            # (#570). The same client again changes nothing.
            def work(cursor):
                row = cursor.execute(
                    'SELECT remote_client_id FROM peer WHERE id = ?', (peer_id,)).fetchone()
                if row is not None and row['remote_client_id'] == client_id:
                    return
                cursor.execute('UPDATE peer SET remote_client_id = ? WHERE id = ?',
                               (client_id, peer_id))
                self._reset_statement_state(
                    cursor, peer_id, ledger.genesis_hash(client_id), int(time.time()))

            self._transaction(work)
            logger.LOGGER(f'Associated external client {client_id} with peer {short_key(peer_id)}')
            return True
        except sqlite3.Error as e:
            logger.LOGGER(f'Failed to associate external client {client_id} with peer {short_key(peer_id)}: {e}')
            return False

    @staticmethod
    def _reset_statement_state(cursor, peer_id: str, genesis: Optional[str], ts: Optional[int]) -> None:
        """The mark and the counters of the statement of our account on ``peer_id``, for
        an account that has no movements yet (``genesis`` is the hash of its genesis), or
        for none (``genesis`` None)."""
        cursor.execute('''
            UPDATE peer SET statement_seq = ?, statement_hash = ?, statement_balance_mu = ?,
                            statement_ts = ?, statement_ticks = 0, statement_reads = 0,
                            statement_rows_priced = 0, statement_queries_verified = 0,
                            statement_queries_verified_mu = '0'
            WHERE id = ?
        ''', (None if genesis is None else 0, genesis, None if genesis is None else '0', ts,
              peer_id))
        cursor.execute('DELETE FROM statement_failed_reads WHERE peer_id = ?', (peer_id,))

    def peers_with_client(self) -> List[str]:
        """The peers where this node holds a client: each has an account to check."""
        return [row['id'] for row in self._execute(
            'SELECT id FROM peer WHERE remote_client_id IS NOT NULL').fetchall()]

    # The delegated_instances key column is `token_delegation` (the token as the
    # remote peer knows it); `id` holds our hashed alias of it. There is no
    # `token` column, and the payload column is `serialized_instance`.

    def father_of(self, account_id: str, with_dead: bool = False) -> Optional[str]:
        """The father of a live instance of this node, by the token its father holds:
        a local instance, or the alias of a delegated one. None for any other id.
        ``with_dead`` also answers for an instance that stopped, while its row stays."""
        for table in ("local_instances", "delegated_instances"):
            row = self._execute(
                f'SELECT father_id FROM {table} WHERE id = ?'
                + ('' if with_dead else ' AND killed_at IS NULL'),
                (account_id,),
            ).fetchone()
            if row is not None:
                return row['father_id']
        return None

    def get_external_father_id(self, token: str) -> str:
        """
        Retrieves the father_id of an delegated instance based on the token.

        Args:
            token (str): The token of the delegated instance.

        Returns:
            str: The father_id of the external container, or an empty string if not found.
        """
        cursor = self._execute('''
            SELECT father_id
            FROM delegated_instances
            WHERE token_delegation = ? AND killed_at IS NULL
        ''', (token,))
        result = cursor.fetchone()
        return result[0] if result else ""

    def get_delegated_instance(self, token: str) -> Optional[bytes]:
        """
        Retrieves the stored ``ServiceInstance`` of an external container.

        Args:
            token (str): The token of the external container.

        Returns:
            bytes: The stored form, with references in place of the descriptors: read it with
                ``descriptor_store.stored_instance``. None if not found.
        """
        cursor = self._execute('''
            SELECT serialized_instance
            FROM delegated_instances
            WHERE token_delegation = ? AND killed_at IS NULL
        ''', (token,))
        result = cursor.fetchone()
        return result[0] if result else None

    def add_demand_history(
        self,
        hour: str,
        instances_held: int = 0,
        mu_charged: int = 0,
        admissions: int = 0,
        refusals: int = 0,
        refused_closed: int = 0,
    ) -> None:
        """Fold one flush of counters into ``hour``'s row (issue #337).

        Additive except for ``instances_held``, which is a high-water mark: two flushes
        of the same hour add their launches together and keep the larger of their two
        peaks, so a restart mid-hour cannot make a busy hour look quiet. `mu_charged` is
        TEXT and added as an integer here, for the same reason every balance is.
        """
        self._execute(
            """
            INSERT INTO demand_history
                (hour, instances_held, mu_charged, admissions, refusals, refused_closed)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(hour) DO UPDATE SET
                instances_held = MAX(instances_held, excluded.instances_held),
                mu_charged = CAST(
                    CAST(mu_charged AS INTEGER) + CAST(excluded.mu_charged AS INTEGER) AS TEXT
                ),
                admissions = admissions + excluded.admissions,
                refusals = refusals + excluded.refusals,
                refused_closed = refused_closed + excluded.refused_closed
            """,
            (
                hour,
                int(instances_held),
                str(int(mu_charged)),
                int(admissions),
                int(refusals),
                int(refused_closed),
            ),
        )

    def add_price_sample(self, ts: int, launch_bp: Mapping[str, int], keep_seconds: int) -> None:
        """Record the multipliers of a launch at ``ts`` (#636), and drop the samples older
        than ``keep_seconds``. One sample per second at most: a second one replaces it."""
        def work(cursor):
            cursor.execute(
                'INSERT OR REPLACE INTO price_history (ts, cpu_bp, mem_bp, disk_bp) VALUES (?, ?, ?, ?)',
                (int(ts), int(launch_bp["cpu"]), int(launch_bp["mem"]), int(launch_bp["disk"])),
            )
            cursor.execute('DELETE FROM price_history WHERE ts < ?', (int(ts) - int(keep_seconds),))
        self._transaction(work)

    def get_price_samples(self, since_ts: int) -> List[tuple]:
        """The samples of the price multiplier from ``since_ts``, oldest first:
        ``(ts, {"cpu": bp, "mem": bp, "disk": bp})``."""
        result = self._execute(
            'SELECT ts, cpu_bp, mem_bp, disk_bp FROM price_history WHERE ts >= ? ORDER BY ts ASC',
            (int(since_ts),),
        )
        return [(int(row[0]), {"cpu": int(row[1]), "mem": int(row[2]), "disk": int(row[3])})
                for row in result.fetchall()]

    def get_demand_history(self, days: int = 30) -> List[dict]:
        """The recorded hours over the last ``days``, oldest first.

        Bounded by the caller's window rather than by what the table holds, so a reader
        drawing a month does not pay for a quarter of history.
        """
        result = self._execute(
            """
            SELECT hour, instances_held, mu_charged, admissions, refusals, refused_closed
            FROM demand_history
            WHERE hour >= strftime('%Y-%m-%dT%H', 'now', 'localtime', ?)
            ORDER BY hour ASC
            """,
            (f"-{max(1, int(days))} days",),
        )
        return [
            {
                "hour": row[0],
                "instances_held": int(row[1] or 0),
                "mu_charged": _as_int(row[2]),
                "admissions": int(row[3] or 0),
                "refusals": int(row[4] or 0),
                "refused_closed": int(row[5] or 0),
            }
            for row in result.fetchall()
        ]

    def prune_demand_history(self, keep_days: int) -> None:
        """Drop hours older than ``keep_days``, so this table has a ceiling.

        Pruned on the hour rollover rather than on a schedule of its own: the one moment
        a row is certainly finished is when a later one starts.
        """
        self._execute(
            """
            DELETE FROM demand_history
            WHERE hour < strftime('%Y-%m-%dT%H', 'now', 'localtime', ?)
            """,
            (f"-{max(1, int(keep_days))} days",),
        )

    def get_delegated_row(self, token: str) -> Optional[dict]:
        """A live delegated instance by the token that the peer knows, as
        ``get_delegated_instances`` gives it; None when it is gone."""
        rows = self.get_delegated_instances(token=token)
        return rows[0] if rows else None

    def get_delegated_instances(self, token: Optional[str] = None) -> List[dict]:
        """
        Fetches every delegated instance, for restoring state on startup.

        The maintenance tick reads this list, so it does not hold the instance:
        ``get_delegated_instance`` gives it.

        Returns:
            List[dict]: token (as the peer knows it), id (our hashed alias),
                peer_id, father_id, the deposit left on the row (our MU), the peer's own
                last-read figure (its MU) and the mark of the statement of the child on the
                peer (#570), and the shape that the child is charged by with the time
                charged up to (#577).
        """
        result = self._execute('''
            SELECT token_delegation, id, peer_id, father_id,
                   balance_mu, peer_balance_mu, peer_statement_seq, peer_statement_ts,
                   peer_statement_hash, verified_consumption_peer_mu,
                   verified_father_net_peer_mu, father_net_peer_mu, charged_peer_mu,
                   mem_limit, disk_space, cpu_period, cpu_quota, arch,
                   launch_cpu_bp, launch_mem_bp, launch_disk_bp, charged_until,
                   max_mem_limit, max_disk_space, max_cpu_period, max_cpu_quota,
                   base_mem_limit, base_disk_space, base_cpu_period, base_cpu_quota,
                   peer_base_mem_limit, peer_base_disk_space, peer_base_cpu_period,
                   peer_base_cpu_quota, quote_init_maintenance_cost,
                   quote_max_maintenance_cost, quote_maintenance_seconds_loop,
                   quote_price_bounded, quote_price_volatility,
                   quote_volatility_period_seconds, quote_on_close, quote_closes_at,
                   suspended_at,
                   CASE WHEN suspended_at IS NULL THEN NULL
                        ELSE CAST(strftime('%s', 'now') AS INTEGER)
                             - CAST(strftime('%s', suspended_at) AS INTEGER)
                   END AS suspended_for_s,
                   CAST(strftime('%s', launched_at) AS INTEGER) AS launched_ts,
                   launch_cpu_rate_mu, launch_mem_rate_mu, launch_disk_rate_mu,
                   launch_kept_state_rate_mu
            FROM delegated_instances WHERE killed_at IS NULL
            ''' + ('AND token_delegation = ?' if token is not None else ''),
            (token,) if token is not None else ())
        return [
            {
                'token': row[0],
                'id': row[1],
                'peer_id': row[2],
                'father_id': row[3],
                'balance_mu': _as_int(row[4]),
                'peer_balance_mu': _as_int(row[5]),
                'peer_statement_seq': row[6],
                'peer_statement_ts': row[7],
                'peer_statement_hash': row[8],
                'verified_consumption_peer_mu': _as_int(row[9]),
                'verified_father_net_peer_mu': _as_int(row[10]),
                'father_net_peer_mu': _as_int(row[11]),
                'charged_peer_mu': _as_int(row[12]),
                'mem_limit': row[13],
                'disk_space': row[14],
                'cpu_period': row[15],
                'cpu_quota': row[16],
                'arch': row[17],
                'launch_cpu_bp': row[18],
                'launch_mem_bp': row[19],
                'launch_disk_bp': row[20],
                'charged_until': row[21],
                'max_mem_limit': row[22],
                'max_disk_space': row[23],
                'max_cpu_period': row[24],
                'max_cpu_quota': row[25],
                'base_mem_limit': row[26],
                'base_disk_space': row[27],
                'base_cpu_period': row[28],
                'base_cpu_quota': row[29],
                'peer_base_mem_limit': row[30],
                'peer_base_disk_space': row[31],
                'peer_base_cpu_period': row[32],
                'peer_base_cpu_quota': row[33],
                'quote_init_maintenance_cost': _as_int(row[34]) if row[34] is not None else None,
                'quote_max_maintenance_cost': _as_int(row[35]) if row[35] is not None else None,
                'quote_maintenance_seconds_loop': row[36],
                'quote_price_bounded': row[37],
                'quote_price_volatility': row[38],
                'quote_volatility_period_seconds': row[39],
                'quote_on_close': row[40],
                'quote_closes_at': row[41],
                'suspended_at': row[42],
                'suspended_for_s': row[43],
                'launched_ts': row[44],
                'launch_cpu_rate_mu': row[45],
                'launch_mem_rate_mu': row[46],
                'launch_disk_rate_mu': row[47],
                'launch_kept_state_rate_mu': row[48],
            }
            for row in result.fetchall()
        ]

    def set_delegated_suspended(self, token: str, suspended: bool) -> bool:
        """Mark a live delegated instance suspended on its peer, or running again.

        True if this call changed it. The row stays alive either way: the father can
        still top it up, and the top-up reaches the peer (``modify_deposit``).
        """
        if suspended:
            cursor = self._execute('''
                UPDATE delegated_instances SET suspended_at = CURRENT_TIMESTAMP
                WHERE token_delegation = ? AND killed_at IS NULL AND suspended_at IS NULL
            ''', (token,))
        else:
            cursor = self._execute('''
                UPDATE delegated_instances SET suspended_at = NULL
                WHERE token_delegation = ? AND killed_at IS NULL AND suspended_at IS NOT NULL
            ''', (token,))
        return cursor.rowcount > 0

    def is_delegated_suspended(self, token: str) -> bool:
        row = self._execute('''
            SELECT 1 FROM delegated_instances
            WHERE token_delegation = ? AND killed_at IS NULL AND suspended_at IS NOT NULL
        ''', (token,)).fetchone()
        return row is not None

    def mark_delegated_killed(self, token: str, reason: str) -> bool:
        """Mark a delegated instance as dead. Keep the row for the operator to read.

        Return True if this call killed the instance, False if the row does not
        exist or is already dead.
        """
        cursor = self._execute('''
            UPDATE delegated_instances
            SET killed_at = CURRENT_TIMESTAMP, death_reason = ?
            WHERE token_delegation = ? AND killed_at IS NULL
        ''', (reason, token))
        return cursor.rowcount > 0

    def get_dead_delegated_instances(self) -> List[dict]:
        """Return the dead delegated instances, the newest death first."""
        result = self._execute('''
            SELECT token_delegation, id, peer_id, father_id, service_id,
                   balance_mu, peer_balance_mu, launched_at, killed_at, death_reason
            FROM delegated_instances
            WHERE killed_at IS NOT NULL
            ORDER BY killed_at DESC, token_delegation
        ''')
        return [dict(row) for row in result.fetchall()]

    def prune_dead_delegated_instances(
        self, max_age_days: int, max_rows: int, dry_run: bool = False, delete_all: bool = False,
        keep_statements: bool = True,
    ) -> List[str]:
        """Delete the old dead delegated instances. Return the tokens deleted. A row whose
        account (the alias) still has movements stays, as for a local instance."""
        return self._prune_dead_rows(
            'delegated_instances', 'token_delegation', max_age_days, max_rows, dry_run, delete_all,
            account_key='id', keep_statements=keep_statements
        )

    def _prune_dead_rows(
        self, table: str, key: str, max_age_days: int, max_rows: int,
        dry_run: bool = False, delete_all: bool = False,
        account_key: str = 'id', keep_statements: bool = False,
    ) -> List[str]:
        """Delete dead rows of ``table`` by age and by count. Return the deleted keys.

        With ``keep_statements``, a row whose ``account_key`` still has movements in the
        ledger is not deleted by age or by count."""
        kept = (f" AND {account_key} NOT IN (SELECT DISTINCT account_id FROM balance_movements)"
                if keep_statements else "")
        doomed: List[str] = []
        if delete_all:
            result = self._execute(f"SELECT {key} FROM {table} WHERE killed_at IS NOT NULL")
            doomed = [row[0] for row in result.fetchall()]
            if not dry_run:
                self._execute(f"DELETE FROM {table} WHERE killed_at IS NOT NULL")
            return doomed
        if max_age_days and max_age_days > 0:
            result = self._execute(
                f"SELECT {key} FROM {table} "
                f"WHERE killed_at IS NOT NULL AND killed_at < datetime('now', ?){kept}",
                (f"-{int(max_age_days)} days",),
            )
            doomed.extend(row[0] for row in result.fetchall())
        if max_rows and max_rows > 0:
            result = self._execute(
                f"SELECT {key} FROM {table} WHERE killed_at IS NOT NULL{kept} "
                f"ORDER BY killed_at DESC, {key} LIMIT -1 OFFSET ?",
                (int(max_rows),),
            )
            doomed.extend(row[0] for row in result.fetchall())
        doomed = list(dict.fromkeys(doomed))
        if not dry_run:
            for key_value in doomed:
                self._execute(f"DELETE FROM {table} WHERE {key} = ?", (key_value,))
        return doomed

    def purgue_delegated(self, token: str):
        """
        Purges an external container

        Args:
            token (str): The token of the external container.

        """
        self._execute('''
            DELETE FROM delegated_instances WHERE token_delegation = ?
        ''', (token,))

    def peer_has_client(self, peer_id: str) -> bool:
        """
        Checks if a peer has an associated client.

        Args:
            peer_id (str): The ID of the peer.

        Returns:
            bool: True if the peer has both a client, False otherwise.
        """
        try:
            result = self._execute('''
                SELECT remote_client_id FROM peer WHERE id = ?
            ''', (peer_id,))
            row = result.fetchone()
            if row and row['remote_client_id']:
                return True
            return False
        except sqlite3.Error as e:
            logger.LOGGER(f'Failed to check client for peer {short_key(peer_id)}: {e}')
            return False

    def get_peer_client(self, peer_id: str) -> Optional[str]:
        """
        Retrieves the client ID associated with a peer.

        Args:
            peer_id (str): The ID of the peer.

        Returns:
            str: The client ID if it exists, or None if not found.
        """
        try:
            result = self._execute('''
                SELECT remote_client_id FROM peer WHERE id = ?
            ''', (peer_id,))
            row = result.fetchone()
            if row:
                return row['remote_client_id']
            return None
        except sqlite3.Error as e:
            logger.LOGGER(f'Failed to retrieve client for peer {short_key(peer_id)}: {e}')
            return None

    def delete_external_client(self, peer_id: str):
        """
        Deletes the external client from a peer.

        Args:
            peer_id (str): The ID of the peer.
        """
        try:
            def work(cursor):
                cursor.execute('UPDATE peer SET remote_client_id = NULL WHERE id = ?', (peer_id,))
                self._reset_statement_state(cursor, peer_id, None, None)

            self._transaction(work)
            logger.LOGGER(f'Successfully deleted external client associated with peer {short_key(peer_id)}')
        except sqlite3.Error as e:
            logger.LOGGER(f'Failed to delete external client associated with peer {short_key(peer_id)}: {e}')
            pass

    def set_peer_local_client(self, peer_id: str, client_id: str) -> bool:
        """Record that ``client_id`` (one of THIS node's own clients) belongs to ``peer_id``.

        The mirror of :meth:`add_external_client`: that one remembers a client_id
        this node holds on a peer, this one remembers a client_id a peer holds on
        this node. ``client_id`` must already exist in ``clients`` -- this only
        attaches a peer identity to a client relationship that some earlier
        ``GenerateClient`` already created, never invents one.
        """
        if not self.peer_exists(peer_id=peer_id):
            logger.LOGGER(f'Cannot associate local client {client_id}: peer {short_key(peer_id)} does not exist')
            return False
        if not self.client_exists(client_id=client_id):
            logger.LOGGER(f'Cannot associate local client {client_id} with peer {short_key(peer_id)}: no such client')
            return False
        try:
            self._execute('''
                UPDATE peer SET local_client_id = ? WHERE id = ?
            ''', (client_id, peer_id))
            logger.LOGGER(f'Associated local client {client_id} with peer {short_key(peer_id)}')
            return True
        except sqlite3.Error as e:
            logger.LOGGER(f'Failed to associate local client {client_id} with peer {short_key(peer_id)}: {e}')
            return False

    def get_peer_local_client_id(self, peer_id: str) -> Optional[str]:
        """The client_id ``peer_id`` holds on this node, or None if unset/unknown."""
        result = self._execute('''
            SELECT local_client_id FROM peer WHERE id = ?
        ''', (peer_id,))
        row = result.fetchone()
        return row['local_client_id'] if row else None

    def get_peer_id_by_local_client(self, client_id: str) -> Optional[str]:
        """Which peer ``client_id`` belongs to, or None if it belongs to none.

        The reverse of :meth:`get_peer_local_client_id` -- for attributing a call
        that already identified itself by client_id (e.g. a metered RPC) back to
        the peer operating it, when that association happens to be known.
        """
        result = self._execute('''
            SELECT id FROM peer WHERE local_client_id = ?
        ''', (client_id,))
        row = result.fetchone()
        return row['id'] if row else None

    # ---- Chat -----------------------------------------------------------------------
    # A conversation is `client_id#number`; see the comments of `chat_conversations` and
    # `chat_messages` in migrate.py for what a row means on a serving node and on a mirror.

    def open_chat_conversation(self, client_id: str, topic: str = "",
                               remote_peer_id: Optional[str] = None,
                               number: Optional[int] = None) -> int:
        """Open a conversation of ``client_id`` and return its number.

        On a serving node ``number`` is not given: it is the last number of the client plus
        1 (1 for the first), read and written in one transaction, so two conversations of a
        client never share a number. A mirror gives the ``number`` that the serving node
        chose, with the peer in ``remote_peer_id``; an existing row is left as it is.
        """
        def work(cursor):
            if number is None:
                row = cursor.execute(
                    'SELECT MAX(number) FROM chat_conversations WHERE client_id = ?',
                    (client_id,),
                ).fetchone()
                chosen = (row[0] or 0) + 1
            else:
                chosen = int(number)
            cursor.execute(
                '''INSERT OR IGNORE INTO chat_conversations
                       (client_id, number, remote_peer_id, topic)
                   VALUES (?, ?, ?, ?)''',
                (client_id, chosen, remote_peer_id, topic or None),
            )
            return chosen
        return self._transaction(work)

    def add_chat_message(self, client_id: str, conversation: int, from_operator: bool,
                         body: str, ts: int, keep_per_client: int,
                         sequence: Optional[int] = None,
                         service: Optional[registry_pb2.Metadata] = None,
                         seal: Optional[Callable[[int, int, Optional[str]], Tuple[str, str, str]]] = None,
                         sealed: Optional[Tuple[str, str, str]] = None) -> int:
        """Store one message of a conversation of ``client_id``; return its sequence.

        On a serving node ``sequence`` is not given: it is the last one of the client plus
        1, read and written in one transaction. A mirror gives the ``sequence`` that the
        serving node chose, and a message that it already has is left as it is. Then the
        messages of the client are cut down to the ``keep_per_client`` newest, and the
        conversations that have no message left go too, except the one with the highest
        number, so the next number is never one that was used. The cut is per client, not
        per conversation, or a client that opens many conversations would buy a larger
        allowance: the ceiling bounds the whole footprint of one client.

        ``service`` is the Metadata of a service shared in the message (issue #438),
        stored serialized, next to the registry id that this node derives from it
        (``registry_service_id``) -- the id that its Get and Execute take.

        The node that keeps the conversation gives ``seal``: it is called inside the
        transaction, once the sequence is chosen, as ``seal(sequence, ts, previous_hash)``
        where ``previous_hash`` is the hash of the message before this one in the same
        conversation (None for the first). It returns ``(hash, prev_hash, signature)``,
        which are stored with the message. A mirror gives ``sealed``, the same three
        values as the node wrote them, and they are stored as they are.
        """
        from src.utils.verify import registry_service_id

        service_id = registry_service_id(service) if service is not None else None
        service_blob = service.SerializeToString() if service is not None else None
        # A mirror gives the signature of the peer. It is stored by reference before the
        # transaction: the check of the descriptor store limit reads the database. The node
        # makes its own signature (``seal``) with the descriptors of the contract only.
        mirrored = None if seal is not None else _compact_hex((sealed or ('', '', ''))[2])

        def work(cursor):
            if sequence is None:
                row = cursor.execute(
                    'SELECT MAX(sequence) FROM chat_messages WHERE client_id = ?',
                    (client_id,),
                ).fetchone()
                chosen = (row[0] or 0) + 1
            else:
                chosen = int(sequence)
            if seal is not None:
                row = cursor.execute(
                    '''SELECT hash FROM chat_messages
                       WHERE client_id = ? AND conversation = ? AND sequence < ?
                       ORDER BY sequence DESC LIMIT 1''',
                    (client_id, int(conversation), chosen),
                ).fetchone()
                values = seal(chosen, int(ts), row[0] if row else None)
            else:
                values = sealed or ('', '', '')
            values = (values[0], values[1],
                      _compact_hex(values[2]) if mirrored is None else mirrored)
            cursor.execute(
                '''INSERT OR IGNORE INTO chat_messages
                       (client_id, sequence, conversation, from_operator, body, ts,
                        service_id, service_metadata, hash, prev_hash, signature)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
                (client_id, chosen, int(conversation), int(bool(from_operator)), body,
                 int(ts), service_id, service_blob, *values),
            )
            cursor.execute(
                '''DELETE FROM chat_messages
                   WHERE client_id = ? AND sequence NOT IN (
                       SELECT sequence FROM chat_messages WHERE client_id = ?
                       ORDER BY sequence DESC LIMIT ?)''',
                (client_id, client_id, max(0, int(keep_per_client))),
            )
            cursor.execute(
                '''DELETE FROM chat_conversations
                   WHERE client_id = ?
                     AND number < (SELECT MAX(number) FROM chat_conversations WHERE client_id = ?)
                     AND NOT EXISTS (SELECT 1 FROM chat_messages m
                                     WHERE m.client_id = chat_conversations.client_id
                                       AND m.conversation = chat_conversations.number)''',
                (client_id, client_id),
            )
            return chosen
        return self._transaction(work)

    def get_chat_last_hash(self, client_id: str, conversation: int) -> Optional[str]:
        """The hash of the last message of a conversation, or None if it has none."""
        row = self._execute(
            '''SELECT hash FROM chat_messages WHERE client_id = ? AND conversation = ?
               ORDER BY sequence DESC LIMIT 1''',
            (client_id, int(conversation)),
        ).fetchone()
        return row[0] if row else None

    def get_chat_latest(self, client_id: str) -> int:
        """The last sequence of the messages of ``client_id``; 0 if it has none."""
        row = self._execute(
            'SELECT MAX(sequence) FROM chat_messages WHERE client_id = ?', (client_id,),
        ).fetchone()
        return int(row[0] or 0)

    def get_chat_messages_after(self, client_id: str, after_sequence: int = 0,
                                limit: int = 200) -> Iterator[dict]:
        """The messages of ``client_id`` with a sequence over ``after_sequence``, in order.

        All its conversations together, the first ``limit`` after the cursor (not the
        newest ones), so a reader that moves its cursor to the last sequence that it got
        reads everything. ``service_metadata`` is the serialized Metadata, for the wire.

        The rows are read at the call. A ``signature`` has the descriptors and can be
        big: it is read when the iterator gives its row, so the caller holds one at a time.
        """
        result = self._execute(
            '''SELECT sequence, conversation, from_operator, body, ts, service_id,
                      service_metadata, hash, prev_hash, signature
               FROM chat_messages
               WHERE client_id = ? AND sequence > ?
               ORDER BY sequence ASC
               LIMIT ?''',
            (client_id, int(after_sequence), max(0, int(limit))),
        )
        return (
            {
                'sequence': int(row['sequence']),
                'conversation': int(row['conversation']),
                'from_operator': bool(row['from_operator']),
                'body': row['body'],
                'ts': int(row['ts']),
                'service': _chat_service(row),
                'service_metadata': row['service_metadata'],
                'hash': row['hash'],
                'prev_hash': row['prev_hash'],
                'signature': _chat_signature(row['signature']),
            }
            for row in result.fetchall()
        )

    def get_conversation_messages(self, client_id: str, conversation: int,
                                  limit: int = 200,
                                  signatures: bool = True,
                                  on_unsigned: Optional[Callable[[int], None]] = None
                                  ) -> Iterator[dict]:
        """The newest ``limit`` messages of one conversation, oldest first.

        The rows are read at the call. A ``signature`` has the descriptors and can be
        big: it is read when the iterator gives its row, so the caller holds one at a time.
        With ``signatures`` false, no message has a ``signature`` and no descriptor is read.

        ``on_unsigned`` gets the sequence of the oldest of these rows with no signature, if
        there is one. It is called before this method returns, on the rows that it gives.
        """
        result = self._execute(
            '''SELECT sequence, from_operator, body, ts, service_id, service_metadata,
                      hash, prev_hash, signature
               FROM chat_messages
               WHERE client_id = ? AND conversation = ?
               ORDER BY sequence DESC
               LIMIT ?''',
            (client_id, int(conversation), max(0, int(limit))),
        )
        rows = result.fetchall()[::-1]
        if on_unsigned is not None:
            unsigned = next((row['sequence'] for row in rows if not row['signature']), None)
            if unsigned is not None:
                on_unsigned(int(unsigned))
        return (
            {
                'sequence': int(row['sequence']),
                'from_operator': bool(row['from_operator']),
                'body': row['body'],
                'ts': int(row['ts']),
                'service': _chat_service(row),
                'service_metadata': row['service_metadata'],
                'hash': row['hash'],
                'prev_hash': row['prev_hash'],
                **({'signature': _chat_signature(row['signature'])} if signatures else {}),
            }
            for row in rows
        )

    def close_chat_conversation(self, client_id: str, number: int) -> bool:
        """Mark a conversation closed. Local bookkeeping: nothing travels to the other side."""
        try:
            self._execute(
                '''UPDATE chat_conversations SET closed_at = CURRENT_TIMESTAMP
                   WHERE client_id = ? AND number = ? AND closed_at IS NULL''',
                (client_id, int(number)),
            )
            return True
        except sqlite3.Error as e:
            logger.LOGGER(f'Failed to close conversation {client_id}#{number}: {e}')
            return False

    def reopen_chat_conversation(self, client_id: str, number: int) -> bool:
        """Undo :meth:`close_chat_conversation`. Also local only."""
        try:
            self._execute(
                'UPDATE chat_conversations SET closed_at = NULL WHERE client_id = ? AND number = ?',
                (client_id, int(number)),
            )
            return True
        except sqlite3.Error as e:
            logger.LOGGER(f'Failed to reopen conversation {client_id}#{number}: {e}')
            return False

    def _thread_row(self, row) -> dict:
        return {
            'client_id': row['client_id'],
            'number': int(row['number']),
            'ref': row['ref'],
            'peer_id': row['peer_id'],
            'opened_by_us': bool(row['opened_by_us']),
            'topic': row['topic'],
            'opened_at': row['opened_at'],
            'closed_at': row['closed_at'],
            'messages': int(row['messages']),
            'latest': int(row['latest']),
            'last_ts': int(row['last_ts']),
            'last_from_operator': bool(row['last_from_operator']),
        }

    def get_chat_thread_row(self, client_id: str, number: int) -> Optional[dict]:
        """One conversation as the view `chat_threads` shows it, or None."""
        row = self._execute(
            'SELECT * FROM chat_threads WHERE client_id = ? AND number = ?',
            (client_id, int(number)),
        ).fetchone()
        return None if row is None else self._thread_row(row)

    def list_chat_threads(self, peer_id: Optional[str] = None,
                          opened_by_us: Optional[bool] = None,
                          include_closed: bool = True) -> List[dict]:
        """The conversations, the most recently active first.

        ``opened_by_us=True`` is the mirrors (this node is the client), ``False`` the
        conversations of the clients of this node. ``peer_id`` narrows to one peer.
        """
        clauses = []
        params: list = []
        if peer_id is not None:
            clauses.append('peer_id = ?')
            params.append(peer_id)
        if opened_by_us is not None:
            clauses.append('opened_by_us = ?')
            params.append(int(bool(opened_by_us)))
        if not include_closed:
            clauses.append('closed_at IS NULL')
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ''
        result = self._execute(
            f'''SELECT * FROM chat_threads {where}
                ORDER BY last_ts DESC, opened_at DESC, client_id, number DESC''',
            tuple(params),
        )
        return [self._thread_row(row) for row in result.fetchall()]

    def get_mirrored_clients(self) -> List[dict]:
        """The ``(client_id, remote_peer_id)`` pairs that have a mirror here."""
        result = self._execute(
            '''SELECT DISTINCT client_id, remote_peer_id FROM chat_conversations
               WHERE remote_peer_id IS NOT NULL'''
        )
        return [
            {'client_id': row['client_id'], 'peer_id': row['remote_peer_id']}
            for row in result.fetchall()
        ]

    def add_delegated_instance(self, father_id: str, alias: str, external_token: str,
                               peer_id: str, serialized_instance: bytes, service_id: str,
                               balance_mu: int = 0, peer_balance_mu: int = 0,
                               movements: Optional[Sequence[ledger.Movement]] = None,
                               sent_peer_mu: int = 0, mark: Optional[Mapping] = None,
                               shape: Optional[Mapping] = None,
                               quote: Optional[Mapping] = None):
        """
        Adds an external container to the database, with the first rows of its account.

        Args:
            father_id (str): The father ID.
            alias (str): The token the father holds, and the id of the account. A random
                value of this node, not derived from ``external_token``.
            external_token (str): The external token.
            peer_id (str): The peer ID.
            serialized_instance (bytes): A serialized ``ServiceInstance`` with only
                ``instance`` and ``bibliography``.
            service_id (str): Service id
            balance_mu (int): The deposit the father paid for this instance, in our MU.
            peer_balance_mu (int): What the peer's own books say the instance holds,
                in the peer's MU -- the mark the maintenance tick measures against.
            movements (Optional[Sequence[ledger.Movement]]): How the instance came to
                hold ``balance_mu``: the ``start`` and the ``build``.
                They must add up to ``balance_mu``. None is one ``start``.
            sent_peer_mu (int): The ``initial_mu`` sent to the peer, in its MU.
            shape (Optional[Mapping]): What the tick charges the instance by (#577):
                ``mem_limit``, ``disk_space``, ``cpu_period``, ``cpu_quota``, ``arch`` and
                ``launch_bp`` and ``launch_rates``, as ``add_local_instance`` takes them, and the most that it is
                charged for: ``max_mem_limit``, ``max_disk_space``, ``max_cpu_period`` and
                ``max_cpu_quota``, and the shape at the start: ``base_*``. None stores NULL: an instance with no shape is charged
                nothing.
            mark (Optional[Mapping]): The movement of the child's statement on the
                peer that ``peer_balance_mu`` is the balance after: ``seq``, ``hash``
                and ``ts`` (see `delegated_instances`). None when the statement
                could not be read.
            quote (Optional[Mapping]): The maintenance quote of the peer for this
                instance, in the MU of the peer (#567): ``init_maintenance_cost``,
                ``max_maintenance_cost``, ``maintenance_seconds_loop``,
                ``price_bounded``, ``price_volatility`` and ``volatility_period_seconds``
                (``peer_quotes.maintenance_terms``, #636), and what the peer said about
                closing time, ``on_close`` (a name) and ``closes_at`` (#344). None stores
                NULL: the charge of
                the peer is then not checked.
        """
        movements = _opening_movements(balance_mu, movements)
        mark = mark or {}
        shape = shape or {}
        quote = quote or {}
        launch_bp = shape.get("launch_bp") or {}
        launch_rates = shape.get("launch_rates") or {}
        # Before the transaction: the check of the descriptor store limit reads the database.
        serialized_instance = _compact(serialized_instance, celaut_pb2.ServiceInstance)

        def work(cursor):
            # `launched_at` written explicitly, for the same reason as the local insert:
            # a column added by migration cannot carry CURRENT_TIMESTAMP as its default.
            cursor.execute('''
                INSERT INTO delegated_instances (
                    token_delegation, id, peer_id, father_id, serialized_instance, service_id,
                    balance_mu, peer_balance_mu, peer_statement_seq, peer_statement_ts,
                    peer_statement_hash, sent_peer_mu, mem_limit, disk_space, cpu_period,
                    cpu_quota, max_mem_limit, max_disk_space, max_cpu_period, max_cpu_quota,
                    base_mem_limit, base_disk_space, base_cpu_period, base_cpu_quota,
                    arch, launch_cpu_bp, launch_mem_bp, launch_disk_bp, charged_until,
                    quote_init_maintenance_cost, quote_max_maintenance_cost,
                    quote_maintenance_seconds_loop, quote_price_bounded,
                    quote_price_volatility, quote_volatility_period_seconds,
                    quote_on_close, quote_closes_at, launch_cpu_rate_mu,
                    launch_mem_rate_mu, launch_disk_rate_mu, launch_kept_state_rate_mu,
                    launched_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                        ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ''', (external_token, alias, peer_id, father_id,
                  serialized_instance, service_id,
                  str(int(balance_mu)), str(int(peer_balance_mu)), mark.get("seq"), mark.get("ts"),
                  mark.get("hash"), str(int(sent_peer_mu)),
                  shape.get("mem_limit"), shape.get("disk_space"), shape.get("cpu_period"),
                  shape.get("cpu_quota"), shape.get("max_mem_limit"),
                  shape.get("max_disk_space"), shape.get("max_cpu_period"),
                  shape.get("max_cpu_quota"), shape.get("base_mem_limit"),
                  shape.get("base_disk_space"), shape.get("base_cpu_period"),
                  shape.get("base_cpu_quota"), shape.get("arch"), launch_bp.get("cpu"),
                  launch_bp.get("mem"), launch_bp.get("disk"), time.time(),
                  _mu_text(quote.get("init_maintenance_cost")),
                  _mu_text(quote.get("max_maintenance_cost")),
                  quote.get("maintenance_seconds_loop"),
                  None if quote.get("price_bounded") is None else int(bool(quote["price_bounded"])),
                  quote.get("price_volatility"), quote.get("volatility_period_seconds"),
                  quote.get("on_close"), quote.get("closes_at"),
                  launch_rates.get("cpu"), launch_rates.get("mem"), launch_rates.get("disk"),
                  launch_rates.get("kept_state")))
            self._append_opening(cursor, alias, movements)

        self._transaction(work)

    def get_delegated_balance(self, token: str) -> int:
        """What is left of a delegated instance's deposit, in our MU.

        The counterpart of `get_instance_balance` for the delegated side. Zero for a
        row written before the column existed, which is the reading that cannot
        credit a father MU nobody paid in.

        Args:
            token (str): The token of the external container.
        """
        result = self._execute('''
            SELECT balance_mu FROM delegated_instances WHERE token_delegation = ? AND killed_at IS NULL
        ''', (token,))
        row = result.fetchone()
        return _as_int(row['balance_mu']) if row else 0

    def settle_delegated_tick(self, token: str, charge_mu: int, mark: Mapping,
                              detail: Optional[Mapping] = None,
                              movements: Sequence[ledger.Movement] = ()) -> Optional[int]:
        """Charge a delegated instance and move its mark, in one transaction.

        The charge and the mark are one fact. What the maintenance tick charges is this
        node's price for the time since ``charged_until``, so a charge without its mark
        bills the same time again on the next tick, and a mark without the charge writes
        it off. ``mark`` holds ``peer_balance_mu`` and, when a statement was read,
        ``seq``, ``hash`` and ``ts`` (see `delegated_instances`); a key that is not
        there is written as NULL. The charge is taken whole, debt or not: the caller
        decided what the instance owes.

        ``mark`` may also hold the totals of `delegated_instances`:
        ``verified_consumption`` and ``verified_father_net`` (what they become) and
        ``charged_delta`` (what is added to ``charged_peer_mu``, in the MU of the peer: what
        the peer charged this node, which the child is not charged, and is negative for a
        correction). A total that is not there is left as it is. ``charged_until`` is the
        time the charge goes up to, ``shape`` the resources that the next ticks charge
        for (``mem_limit``, ``disk_space``, ``cpu_period``, ``cpu_quota``), and
        ``peer_base`` the first resources that the statement of the child showed.

        ``movements`` are more rows of the instance, after the charge and signed as they
        move its balance: what a statement of the child showed that the estimate of the
        ticks got wrong, and the changes of its resources.

        Returns the seq of the last row that was written, or None when nothing was.

        Args:
            token (str): The token of the external container.
            charge_mu (int): What the instance is charged, in our MU.
            mark (Mapping): The new mark.
            detail (Optional[Mapping]): The cause of the charge.
            movements (Sequence[ledger.Movement]): More rows, in order.
        """
        def work(cursor):
            row = cursor.execute(
                'SELECT id, charged_peer_mu FROM delegated_instances '
                'WHERE token_delegation = ? AND killed_at IS NULL', (token,),
            ).fetchone()
            if row is None:
                raise ledger.NoSuchAccount(token)
            seq = None
            if int(charge_mu) > 0:
                seq = self._move(cursor, row['id'], -int(charge_mu), ledger.MAINTENANCE,
                                 detail=detail)
            for movement in movements:
                if int(movement.amount_mu) != 0:
                    seq = self._move(cursor, row['id'], int(movement.amount_mu), movement.kind,
                                     detail=movement.detail)
            totals, params = '', []
            if "verified_consumption" in mark:
                totals += ', verified_consumption_peer_mu = ?'
                params.append(str(int(mark["verified_consumption"])))
            if "verified_father_net" in mark:
                totals += ', verified_father_net_peer_mu = ?'
                params.append(str(int(mark["verified_father_net"])))
            if "charged_delta" in mark:
                totals += ', charged_peer_mu = ?'
                params.append(str(_as_int(row['charged_peer_mu']) + int(mark["charged_delta"])))
            if "charged_until" in mark:
                totals += ', charged_until = ?'
                params.append(mark["charged_until"])
            for prefix, given in (("", mark.get("shape")), ("peer_base_", mark.get("peer_base"))):
                for key in ("mem_limit", "disk_space", "cpu_period", "cpu_quota"):
                    if key in (given or {}):
                        totals += f', {prefix}{key} = ?'
                        params.append(int(given[key]))
            cursor.execute(f'''
                UPDATE delegated_instances
                SET peer_balance_mu = ?, peer_statement_seq = ?, peer_statement_ts = ?,
                    peer_statement_hash = ?{totals}
                WHERE token_delegation = ? AND killed_at IS NULL
            ''', (str(int(mark["peer_balance_mu"])), mark.get("seq"), mark.get("ts"),
                  mark.get("hash"), *params, token))
            return seq

        return self._transaction(work)

    def move_delegated_deposit(self, alias: str, father_id: str, amount_mu: int,
                               peer_mu: int, detail: Optional[Mapping] = None) -> None:
        """A ``ModifyDeposit`` of a delegated instance, once the peer has moved its side:
        the rows here and the net that this node has sent, in one transaction.

        ``amount_mu`` is the change of the deposit in our MU: a top-up (positive) is a row
        on the instance, a withdrawal (negative) is one on the instance and one on the
        father, who names the instance. ``peer_mu`` is what travelled to the peer, in its
        MU and signed the same way, added to ``father_net_peer_mu``. The tick takes that
        net out of what the balance of the child fell by, so it is written with the rows
        and never apart from them.
        """
        def work(cursor):
            if int(amount_mu) < 0:
                self._move(cursor, alias, int(amount_mu), ledger.WITHDRAWAL, detail=detail)
                self._move(cursor, father_id, -int(amount_mu), ledger.WITHDRAWAL,
                           instance_token=alias, detail=detail)
            else:
                self._move(cursor, alias, int(amount_mu), ledger.TOP_UP, detail=detail)
            row = cursor.execute(
                'SELECT father_net_peer_mu FROM delegated_instances '
                'WHERE id = ? AND killed_at IS NULL', (alias,)
            ).fetchone()
            cursor.execute(
                'UPDATE delegated_instances SET father_net_peer_mu = ? '
                'WHERE id = ? AND killed_at IS NULL',
                (str(_as_int(row['father_net_peer_mu']) + int(peer_mu)), alias))

        self._transaction(work)

    def child_statement_due(self, token: str, every: int) -> bool:
        """Count one tick for the statement of a delegated child; True once ``every``
        have passed. The count goes back to 0 when it says True."""
        def work(cursor):
            row = cursor.execute(
                'SELECT statement_ticks FROM delegated_instances '
                'WHERE token_delegation = ? AND killed_at IS NULL', (token,)
            ).fetchone()
            if row is None:
                return False
            ticks = int(row['statement_ticks']) + 1
            due = ticks >= int(every)
            cursor.execute('UPDATE delegated_instances SET statement_ticks = ? '
                           'WHERE token_delegation = ?', (0 if due else ticks, token))
            return due

        return self._transaction(work)

    def get_peer_statement_mark(self, peer_id: str) -> dict:
        """The mark of the statement of our account on ``peer_id``; see the `peer` table.

        ``{}`` when nothing was checked yet.
        """
        row = self._execute(
            'SELECT statement_seq, statement_hash, statement_balance_mu, statement_ts '
            'FROM peer WHERE id = ?', (peer_id,),
        ).fetchone()
        if row is None or row['statement_seq'] is None:
            return {}
        return {"seq": int(row['statement_seq']), "hash": row['statement_hash'] or "",
                "balance_mu": _as_int(row['statement_balance_mu']), "ts": row['statement_ts']}

    def set_peer_statement_mark(self, peer_id: str, seq: Optional[int], hash: Optional[str],
                                balance_mu: Optional[int], ts: Optional[int],
                                attempts: Optional[Mapping[int, tuple]] = None,
                                top_ups_taken: Optional[Mapping[int, int]] = None,
                                queries_verified: Optional[Tuple[int, int]] = None) -> None:
        """Write the mark of the statement of our account on ``peer_id``. None clears it.

        In the same transaction, the movements that the mark goes past are accounted
        for. ``attempts`` gives the new state of each start attempt that changed, by its
        reference: ``(start_seq, start_mu, closed, ref)``. An attempt that is not here
        is written. ``top_ups_taken`` is what the peer
        took from each top-up reservation, by id. ``queries_verified`` is the count and
        the MU of the ``statement_query`` movements that the mark goes past. All of it
        moves with the mark, so a movement is accounted for once.
        """
        def work(cursor):
            cursor.execute('''
                UPDATE peer SET statement_seq = ?, statement_hash = ?, statement_balance_mu = ?,
                                statement_ts = ?
                WHERE id = ?
            ''', (seq, hash, None if balance_mu is None else str(int(balance_mu)), ts, peer_id))
            for start_ref, (start_seq, start_mu, closed, ref) in (attempts or {}).items():
                values = (start_seq, None if start_seq is None else str(int(start_mu)),
                          1 if closed else 0, ref or None)
                if not cursor.execute(
                        'UPDATE start_attempts SET start_seq = ?, start_mu = ?, consumed = ?, '
                        'ref = COALESCE(?, ref) WHERE peer_id = ? AND start_ref = ?',
                        values + (peer_id, start_ref)).rowcount:
                    # A reference of ours with no attempt here: the attempt was deleted,
                    # or this node lost it.
                    cursor.execute(
                        'INSERT INTO start_attempts (peer_id, start_ref, ts, start_seq, '
                        'start_mu, consumed, ref) VALUES (?, ?, ?, ?, ?, ?, ?)',
                        (peer_id, start_ref, int(time.time())) + values)
            for reservation_id, mu in (top_ups_taken or {}).items():
                row = cursor.execute(
                    'SELECT peer_mu FROM top_up_reservations WHERE id = ? AND peer_id = ?',
                    (int(reservation_id), peer_id)).fetchone()
                if row is None:
                    continue
                left = _as_int(row['peer_mu']) - int(mu)
                if left > 0:
                    cursor.execute('UPDATE top_up_reservations SET peer_mu = ? WHERE id = ?',
                                   (str(left), int(reservation_id)))
                else:
                    cursor.execute('DELETE FROM top_up_reservations WHERE id = ?',
                                   (int(reservation_id),))
            if queries_verified and int(queries_verified[0]):
                row = cursor.execute(
                    'SELECT statement_queries_verified_mu FROM peer WHERE id = ?', (peer_id,)
                ).fetchone()
                if row is not None:
                    cursor.execute('''
                        UPDATE peer SET statement_queries_verified = statement_queries_verified + ?,
                                        statement_queries_verified_mu = ?
                        WHERE id = ?
                    ''', (int(queries_verified[0]),
                          str(_as_int(row['statement_queries_verified_mu']) + int(queries_verified[1])),
                          peer_id))

        self._transaction(work)

    def add_start_attempt(self, peer_id: str, start_ref: str, sent_peer_mu: int) -> None:
        """Write down a start that is about to be asked of ``peer_id``, with its
        reference in hex."""
        self._execute(
            'INSERT INTO start_attempts (peer_id, start_ref, ts, sent_peer_mu) VALUES (?, ?, ?, ?)',
            (peer_id, start_ref, int(time.time()), str(int(sent_peer_mu))),
        )

    def bind_start_attempt(self, peer_id: str, start_ref: str, instance_token: str) -> None:
        """This node has the token of the child of the attempt."""
        self._execute('UPDATE start_attempts SET ref = ? WHERE peer_id = ? AND start_ref = ?',
                      (ledger.instance_ref(instance_token), peer_id, start_ref))

    def unbind_start_attempt(self, peer_id: str, start_ref: str) -> None:
        """This node did not keep the child of the attempt and could not stop it (#992):
        the child is an orphan (``orphan_starts``), and the attempt is open again. A read of
        our account during the start can have closed it with the ``child_bound``."""
        self._execute('UPDATE start_attempts SET ref = NULL, consumed = 0 '
                      'WHERE peer_id = ? AND start_ref = ?', (peer_id, start_ref))

    def refuse_start_attempt(self, peer_id: str, start_ref: str) -> None:
        """The peer said that the start ran nothing: it must give back what the attempt
        holds."""
        self._execute('UPDATE start_attempts SET refused_at = ? WHERE peer_id = ? AND start_ref = ?',
                      (int(time.time()), peer_id, start_ref))

    def fail_start_attempt(self, peer_id: str, start_ref: str) -> None:
        """The start failed on the peer, and it may keep what the attempt holds."""
        self._execute('UPDATE start_attempts SET failed = 1 WHERE peer_id = ? AND start_ref = ?',
                      (peer_id, start_ref))

    def start_attempts(self, peer_id: str) -> List[tuple]:
        """The start attempts on ``peer_id``, oldest first: ``(id, start_ref, ts,
        sent_peer_mu, ref, start_seq, start_mu, refused_at, closed)``. ``ref`` is ""
        before this node has the token of the child, and ``sent_peer_mu`` is None when
        it is not known."""
        return [(int(row['id']), row['start_ref'], int(row['ts']),
                 None if row['sent_peer_mu'] is None else _as_int(row['sent_peer_mu']),
                 row['ref'] or "",
                 None if row['start_seq'] is None else int(row['start_seq']),
                 _as_int(row['start_mu']),
                 None if row['refused_at'] is None else int(row['refused_at']),
                 bool(row['consumed']))
                for row in self._execute(
                    'SELECT id, start_ref, ts, sent_peer_mu, ref, start_seq, start_mu, '
                    'refused_at, consumed FROM start_attempts WHERE peer_id = ? ORDER BY ts, id',
                    (peer_id,)).fetchall()]

    def orphan_starts(self, peer_id: str) -> List[str]:
        """The references of the starts on ``peer_id`` that the peer charged, and whose
        child this node never got (the start timed out here) or could not stop after the
        start failed (``unbind_start_attempt``). The peer did not refuse
        them, did not say that they failed, and did not give back what they took."""
        return [row['start_ref'] for row in self._execute(
            'SELECT start_ref FROM start_attempts WHERE peer_id = ? AND start_seq IS NOT NULL '
            'AND ref IS NULL AND consumed = 0 AND failed = 0 AND refused_at IS NULL ORDER BY ts, id',
            (peer_id,)).fetchall()]

    def settle_orphan_start(self, peer_id: str, start_ref: str, instance_token: str) -> None:
        """This node stopped the child of a start that timed out or failed here. The attempt is
        closed: the peer may not charge it again."""
        self._execute(
            'UPDATE start_attempts SET ref = ?, consumed = 1 WHERE peer_id = ? AND start_ref = ?',
            (ledger.instance_ref(instance_token), peer_id, start_ref))

    def peers_with_unsettled_starts(self, since_ts: int) -> List[str]:
        """The peers with a start that timed out or failed here: an orphan (``orphan_starts``), or
        an attempt of ``since_ts`` or later whose movement no read showed yet."""
        return [row['peer_id'] for row in self._execute(
            'SELECT DISTINCT peer_id FROM start_attempts WHERE ref IS NULL AND consumed = 0 '
            'AND refused_at IS NULL AND ((start_seq IS NOT NULL AND failed = 0) '
            'OR (start_seq IS NULL AND ts >= ?))',
            (int(since_ts),)).fetchall()]

    def prune_start_attempts(self, max_age_days: int) -> int:
        """Delete the attempts older than ``max_age_days``. Returns how many."""
        cutoff = int(time.time()) - int(max_age_days) * 86400
        return self._execute('DELETE FROM start_attempts WHERE ts < ?', (cutoff,)).rowcount

    def take_offer(self, nonce: bytes, valid_until: int) -> bool:
        """Mark the offer of ``nonce`` as used by a start. False when a start has it, or when
        its time is past.

        The time is read inside the transaction: ``prune_used_offers`` deletes only rows
        whose time is past, so an offer never gets a second row after its first one went."""
        def work(cursor):
            if time.time() > int(valid_until):
                return False
            return cursor.execute(
                'INSERT OR IGNORE INTO used_offers (nonce, valid_until) VALUES (?, ?)',
                (bytes(nonce), int(valid_until))).rowcount > 0

        return self._transaction(work)

    def give_back_offer(self, nonce: bytes) -> None:
        """The start that took the offer of ``nonce`` gave no instance with its price."""
        self._execute('DELETE FROM used_offers WHERE nonce = ?', (bytes(nonce),))

    def prune_used_offers(self) -> int:
        """Delete the offers whose time is past. Returns how many."""
        return self._execute('DELETE FROM used_offers WHERE valid_until < ?',
                             (int(time.time()),)).rowcount

    def claim_start_ref(self, caller_id: str, start_ref: str) -> bool:
        """Write down that the start of ``start_ref`` from ``caller_id`` runs. False when
        the reference is known already."""
        return self._execute(
            'INSERT OR IGNORE INTO start_refs (caller_id, start_ref, ts, state) '
            'VALUES (?, ?, ?, ?)',
            (caller_id, start_ref, int(time.time()), 'running'),
        ).rowcount > 0

    def get_start_ref(self, caller_id: str, start_ref: str) -> Optional[tuple]:
        """``(state, instance, error)`` of the start of ``start_ref`` from ``caller_id``,
        or None when the reference is not known."""
        row = self._execute(
            'SELECT state, instance, error FROM start_refs WHERE caller_id = ? AND start_ref = ?',
            (caller_id, start_ref)).fetchone()
        return None if row is None else (
            row['state'], _expand(row['instance'], celaut_pb2.ServiceInstance), row['error'])

    def finish_start_ref(self, caller_id: str, start_ref: str, instance: bytes, token: str) -> None:
        """The start of ``start_ref`` gave ``instance``, a serialized ServiceInstance."""
        self._execute(
            'UPDATE start_refs SET state = ?, instance = ?, token = ?, ts = ? '
            'WHERE caller_id = ? AND start_ref = ?',
            ('started', _compact(instance, celaut_pb2.ServiceInstance), token, int(time.time()),
             caller_id, start_ref))

    def fail_start_ref(self, caller_id: str, start_ref: str, error: str) -> None:
        """The start of ``start_ref`` failed with ``error``."""
        self._execute(
            'UPDATE start_refs SET state = ?, error = ?, ts = ? WHERE caller_id = ? AND start_ref = ?',
            ('failed', error, int(time.time()), caller_id, start_ref))

    def fail_running_start_refs(self) -> int:
        """At boot: a start that ran when the node stopped did not finish. Returns how
        many."""
        return self._execute(
            'UPDATE start_refs SET state = ?, error = ? WHERE state = ?',
            ('failed', 'The node restarted during the start.', 'running')).rowcount

    def prune_start_refs(self, max_age_days: int) -> int:
        """Delete the references older than ``max_age_days`` that no instance that lives
        needs. Returns how many."""
        cutoff = int(time.time()) - int(max_age_days) * 86400
        return self._execute(
            "DELETE FROM start_refs WHERE ts < ? AND state != 'running' AND ("
            "token IS NULL OR ("
            "token NOT IN (SELECT id FROM local_instances WHERE killed_at IS NULL) AND "
            "token NOT IN (SELECT id FROM delegated_instances WHERE killed_at IS NULL)))",
            (cutoff,)).rowcount

    def reserve_top_up(self, alias: str, peer_mu: int) -> Optional[int]:
        """Write down a top-up of ``peer_mu`` for the delegated child ``alias``. This is
        done before the peer is asked, because its movement can show in our account
        before the call returns. Returns the id of the reservation, or None for a child
        that is not known."""
        def work(cursor):
            row = cursor.execute(
                'SELECT token_delegation, peer_id FROM delegated_instances WHERE id = ?',
                (alias,)).fetchone()
            if row is None:
                return None
            return cursor.execute(
                'INSERT INTO top_up_reservations (peer_id, ref, ts, peer_mu) VALUES (?, ?, ?, ?)',
                (row['peer_id'], ledger.instance_ref(row['token_delegation']), int(time.time()),
                 str(int(peer_mu)))).lastrowid

        return self._transaction(work)

    def drop_top_up_reservation(self, reservation_id: Optional[int]) -> None:
        """The peer refused the top-up: it may take nothing for it."""
        if reservation_id is not None:
            self._execute('DELETE FROM top_up_reservations WHERE id = ?', (int(reservation_id),))

    def top_up_reservations(self, peer_id: str) -> List[Tuple[int, str, int, int]]:
        """``(id, ref, ts, peer_mu)`` of the top-ups that this node sent to children on
        ``peer_id``, oldest first. Each one is a top-up that our statement has not shown
        in full yet."""
        return [(int(row['id']), row['ref'], int(row['ts']), _as_int(row['peer_mu']))
                for row in self._execute(
                    'SELECT id, ref, ts, peer_mu FROM top_up_reservations WHERE peer_id = ? '
                    'ORDER BY ts, id', (peer_id,)).fetchall()]

    def prune_top_up_reservations(self, max_age_seconds: int) -> int:
        """Delete the reservations older than ``max_age_seconds``: no movement may take
        from them any more. Returns how many."""
        cutoff = int(time.time()) - int(max_age_seconds)
        return self._execute('DELETE FROM top_up_reservations WHERE ts < ?', (cutoff,)).rowcount

    def statement_tick_due(self, peer_id: str, every: int) -> bool:
        """Count one tick for our account on ``peer_id``; True once ``every`` have passed.

        The count goes back to 0 when it says True, so the caller reads at that tick.
        """
        def work(cursor):
            row = cursor.execute(
                'SELECT statement_ticks FROM peer WHERE id = ?', (peer_id,)
            ).fetchone()
            if row is None:
                return False
            ticks = int(row['statement_ticks']) + 1
            due = ticks >= int(every)
            cursor.execute('UPDATE peer SET statement_ticks = ? WHERE id = ?',
                           (0 if due else ticks, peer_id))
            return due

        return self._transaction(work)

    def add_statement_read(self, peer_id: str, rows_priced: int, count: int = 1) -> None:
        """Count statements that this node asked ``peer_id`` for, and the rows they may be
        priced for: what the peer may charge our account for them (see the `peer` table)."""
        self._execute('''
            UPDATE peer SET statement_reads = statement_reads + ?,
                            statement_rows_priced = statement_rows_priced + ?
            WHERE id = ?
        ''', (int(count), int(rows_priced), peer_id))

    def add_statement_queries_verified(self, peer_id: str, count: int, mu: int) -> None:
        """Count ``statement_query`` movements that ``peer_id`` showed in our account, and
        what they took, in the MU of the peer."""
        def work(cursor):
            row = cursor.execute(
                'SELECT statement_queries_verified_mu FROM peer WHERE id = ?', (peer_id,)
            ).fetchone()
            if row is None:
                return
            cursor.execute('''
                UPDATE peer SET statement_queries_verified = statement_queries_verified + ?,
                                statement_queries_verified_mu = ?
                WHERE id = ?
            ''', (int(count), str(_as_int(row['statement_queries_verified_mu']) + int(mu)),
                  peer_id))

        self._transaction(work)

    def get_statement_counters(self, peer_id: str) -> dict:
        """``reads``, ``rows_priced``, ``verified`` and ``verified_mu`` of ``peer_id``
        (see the `peer` table). Zeros for a peer that is not known. ``rows_priced``
        includes the reads that failed and are not settled yet, at the rows that they
        count for until then (``add_failed_statement_read``)."""
        row = self._execute(
            'SELECT statement_reads, statement_rows_priced, statement_queries_verified, '
            'statement_queries_verified_mu FROM peer WHERE id = ?', (peer_id,)
        ).fetchone()
        if row is None:
            return {"reads": 0, "rows_priced": 0, "verified": 0, "verified_mu": 0}
        pending = self._execute(
            'SELECT COALESCE(SUM(rows_priced), 0) FROM statement_failed_reads WHERE peer_id = ?',
            (peer_id,)).fetchone()[0]
        return {"reads": int(row['statement_reads']),
                "rows_priced": int(row['statement_rows_priced']) + int(pending),
                "verified": int(row['statement_queries_verified']),
                "verified_mu": _as_int(row['statement_queries_verified_mu'])}

    def add_failed_statement_read(self, peer_id: str, account_ref: str, from_seq: int,
                                  to_seq: int, rows_priced: int, own: bool = False) -> None:
        """Write down a statement that was asked for and did not come.

        A read of our own account (``own``) counts for 0 rows until its charge shows. A
        read of a child counts for ``rows_priced``. A second read of the same range that
        is not settled yet counts for 0, because it asks for the same rows."""
        def work(cursor):
            priced = 0 if own else int(rows_priced)
            if priced and cursor.execute(
                    'SELECT 1 FROM statement_failed_reads WHERE peer_id = ? AND account_ref = ? '
                    'AND from_seq = ? AND own = 0', (peer_id, account_ref, int(from_seq))).fetchone():
                priced = 0
            cursor.execute(
                'INSERT INTO statement_failed_reads '
                '(peer_id, account_ref, from_seq, to_seq, ts, rows_priced, own) '
                'VALUES (?, ?, ?, ?, ?, ?, ?)',
                (peer_id, account_ref, int(from_seq), int(to_seq), int(time.time()), priced,
                 1 if own else 0))

        self._transaction(work)

    def failed_statement_reads(self, peer_id: str, account_ref: str) -> List[tuple]:
        """``(id, from_seq, to_seq, ts, seen_to, rows_seen)`` of the reads of
        ``account_ref`` that failed and are not settled, oldest first. ``seen_to`` is
        None when no statement showed the range yet."""
        return [(int(row['id']), int(row['from_seq']), int(row['to_seq']), int(row['ts']),
                 None if row['seen_to'] is None else int(row['seen_to']), int(row['rows_seen']))
                for row in self._execute(
                    'SELECT id, from_seq, to_seq, ts, seen_to, rows_seen FROM statement_failed_reads '
                    'WHERE peer_id = ? AND account_ref = ? ORDER BY id',
                    (peer_id, account_ref)).fetchall()]

    def settle_failed_statement_reads(self, peer_id: str, rows: Mapping[int, int],
                                      progress: Optional[Mapping[int, Tuple[int, int]]] = None) -> None:
        """Settle failed reads at the rows that they may have been priced for (by id).
        ``progress`` is for the reads that are not settled yet: ``(seen_to, rows_seen)``.
        ``seen_to`` is the last seq of the range that a statement showed, and
        ``rows_seen`` is how many rows of it count."""
        def work(cursor):
            for read_id, priced in rows.items():
                cursor.execute('DELETE FROM statement_failed_reads WHERE id = ? AND peer_id = ?',
                               (int(read_id), peer_id))
                if cursor.rowcount:
                    cursor.execute(
                        'UPDATE peer SET statement_rows_priced = statement_rows_priced + ? '
                        'WHERE id = ?', (int(priced), peer_id))
            for read_id, (seen_to, rows_seen) in (progress or {}).items():
                cursor.execute(
                    'UPDATE statement_failed_reads SET seen_to = ?, rows_seen = ? '
                    'WHERE id = ? AND peer_id = ?', (int(seen_to), int(rows_seen), int(read_id), peer_id))

        self._transaction(work)

    def sweep_failed_statement_reads(self, max_age_days: int) -> int:
        """Settle at the rows asked for the failed reads older than ``max_age_days``:
        nothing will show their range any more. Returns how many."""
        cutoff = int(time.time()) - int(max_age_days) * 86400

        def work(cursor):
            old = cursor.execute(
                'SELECT id, peer_id, rows_priced FROM statement_failed_reads WHERE ts < ?',
                (cutoff,)).fetchall()
            for row in old:
                cursor.execute('DELETE FROM statement_failed_reads WHERE id = ?', (row['id'],))
                cursor.execute(
                    'UPDATE peer SET statement_rows_priced = statement_rows_priced + ? '
                    'WHERE id = ?', (int(row['rows_priced']), row['peer_id']))
            return len(old)

        return self._transaction(work)

    def record_statement_fault(self, peer_id: str, account_ref: str, reason: str,
                               seq: int, window: int = 0, any_seq: bool = False,
                               refusal: bool = False) -> bool:
        """Write a fault of ``peer_id`` in a statement. True if it was not written yet:
        that is the one time that it is scored.

        With ``window`` (seconds), the fault shows no movement. It is written and scored
        again only when the last one is older than ``window``. The last one is the one of
        the same peer, account, reason and seq.

        With ``any_seq``, the last one is the one of the same peer, account and reason,
        at any seq, and a seq that holds a fault of the reason is not written again: a
        fault that shows at many movements is scored once in the window, and a movement
        once (#567).

        With ``refusal``, the fault is a refused read or a clock fault: it is not a proof
        of an inconsistency. ``period`` is then below 0 (minus the time), and a window
        looks only at the faults of its own kind."""
        now = int(time.time())
        sign = -1 if refusal else 1

        def work(cursor):
            if any_seq:
                if cursor.execute(
                        'SELECT 1 FROM statement_faults WHERE peer_id = ? AND account_ref = ? '
                        'AND reason = ? AND seq = ?',
                        (peer_id, account_ref, reason, int(seq))).fetchone():
                    return False
            if window > 0:
                last = cursor.execute(
                    'SELECT MAX(ts) FROM statement_faults WHERE peer_id = ? AND account_ref = ? '
                    'AND reason = ?' + (
                        '' if any_seq else
                        ' AND seq = ? AND period ' + ('< 0' if refusal else '> 0')),
                    (peer_id, account_ref, reason) + (() if any_seq else (int(seq),))
                ).fetchone()[0]
                if last is not None and now - int(last) < int(window):
                    return False
            cursor.execute('''
                INSERT OR IGNORE INTO statement_faults (peer_id, account_ref, reason, seq, period, ts)
                VALUES (?, ?, ?, ?, ?, ?)
            ''', (peer_id, account_ref, reason, int(seq), sign * now if window > 0 else 0, now))
            return cursor.rowcount > 0

        return self._transaction(work)

    def statement_fault_exists(self, peer_id: str, account_ref: str, reason: str,
                               seq: int, any_seq: bool = False,
                               movement_only: bool = False) -> bool:
        """Whether this node already scored this fault itself (``record_statement_fault``).
        With ``any_seq``, a fault of the same peer, account and reason at any seq counts.
        With ``movement_only``, a refused read and a clock fault do not count (``period``
        below 0): they show no movement, and they are another fault."""
        return self._execute(
            'SELECT 1 FROM statement_faults WHERE peer_id = ? AND account_ref = ? '
            'AND reason = ?' + ('' if any_seq else ' AND seq = ?')
            + (' AND period >= 0' if movement_only else ''),
            (peer_id, account_ref, reason) + (() if any_seq else (int(seq),))
        ).fetchone() is not None

    def prune_statement_faults(self, max_age_days: int) -> int:
        """Delete the faults older than ``max_age_days``. Returns how many."""
        cutoff = int(time.time()) - int(max_age_days) * 86400
        return self._execute(
            'DELETE FROM statement_faults WHERE ts < ?', (cutoff,)
        ).rowcount

    # The columns of `descendant_peers` that hold a date: a row with none of them in the
    # retention is deleted.
    _DESCENDANT_DATES = ('last_ok_ts', 'failed_at', 'last_failed_at', 'head_ts',
                         'receipt_ts', 'linked_ts', 'read_failed_at')

    def _upsert_descendant(self, peer_id: str, instance_ref: str, values: Mapping,
                           updates: Optional[Mapping] = None) -> None:
        """Write ``values`` in the row of ``peer_id`` and ``instance_ref``.

        ``updates`` gives, for some columns, the SQL expression that sets the column
        when the row exists (``excluded.<column>`` is the new value). The other columns
        of ``values`` take the new value.
        """
        updates = dict(updates or {})
        columns = list(values)
        sets = ', '.join(f'{c} = {updates.get(c, "excluded." + c)}' for c in columns)
        self._execute(
            f'INSERT INTO descendant_peers (peer_id, instance_ref, {", ".join(columns)}) '
            f'VALUES (?, ?, {", ".join("?" for _ in columns)}) '
            f'ON CONFLICT (peer_id, instance_ref) DO UPDATE SET {sets}',
            (peer_id, instance_ref, *values.values()),
        )

    def record_descendant_tunnel(self, peer_id: str, instance_ref: str, ok: bool,
                                 ts: Optional[int] = None) -> None:
        """Write the result of a descendant ``TunnelRequest`` hop to ``peer_id`` (#631).

        ``ok`` True: the peer relayed bytes of the descendant (``last_ok_ts``). ``ok``
        False: the hop failed and the descendant was not available. ``failed_at`` is the
        first failure after the last hop that worked, and ``last_failed_at`` the last
        failure. A hop that works ends the failures: the next failure starts them again.
        """
        now = int(time.time()) if ts is None else int(ts)
        if ok:
            self._upsert_descendant(peer_id, instance_ref, {'last_ok_ts': now})
            return
        self._upsert_descendant(
            peer_id, instance_ref, {'failed_at': now, 'last_failed_at': now},
            updates={'failed_at': (
                'CASE WHEN failed_at IS NULL OR (last_ok_ts IS NOT NULL AND '
                'last_ok_ts >= failed_at) THEN excluded.failed_at ELSE failed_at END')},
        )

    def descendant_tunnel_failure(self, peer_id: str, instance_ref: str
                                  ) -> Optional[Tuple[int, int]]:
        """The first and the last failed descendant ``TunnelRequest`` hop to ``peer_id`` for
        ``instance_ref`` after the last hop that worked: ``(failed_at,
        last_failed_at)``. None when there is no such failure."""
        row = self._execute(
            'SELECT last_ok_ts, failed_at, last_failed_at FROM descendant_peers '
            'WHERE peer_id = ? AND instance_ref = ?', (peer_id, instance_ref),
        ).fetchone()
        if row is None or row['failed_at'] is None:
            return None
        if row['last_ok_ts'] is not None and int(row['last_ok_ts']) >= int(row['failed_at']):
            return None
        last = row['last_failed_at']
        first = int(row['failed_at'])
        return first, max(first, int(last) if last is not None else first)

    def record_descendant_head(self, peer_id: str, instance_ref: str, head_seq: int,
                               head_hash: str, ts: Optional[int] = None) -> None:
        """Keep the head of the last statement of the descendant that ``peer_id`` gave,
        signed and checked (#631). ``ts`` is the date of the statement."""
        self._upsert_descendant(peer_id, instance_ref, {
            'head_seq': int(head_seq), 'head_hash': str(head_hash or ''),
            'head_ts': int(time.time()) if ts is None else int(ts),
        })

    def descendant_head(self, peer_id: str, instance_ref: str) -> Optional[dict]:
        """``{"head_seq", "head_hash", "head_ts"}`` of the last statement that
        ``peer_id`` gave of the descendant, or None."""
        row = self._execute(
            'SELECT head_seq, head_hash, head_ts FROM descendant_peers '
            'WHERE peer_id = ? AND instance_ref = ? AND head_ts IS NOT NULL',
            (peer_id, instance_ref),
        ).fetchone()
        return None if row is None else {
            "head_seq": int(row['head_seq']), "head_hash": row['head_hash'],
            "head_ts": int(row['head_ts'])}

    def record_descendant_receipt(self, peer_id: str, instance_ref: str, receipt: bytes,
                                  ts: Optional[int] = None) -> None:
        """Keep the last receipt that ``peer_id`` signed for a descendant ``TunnelRequest`` hop
        of this node to the descendant (#631). A receipt names the execution by a hash:
        it holds no token."""
        self._upsert_descendant(peer_id, instance_ref, {
            'receipt': _compact(receipt), 'receipt_ts': int(time.time()) if ts is None else int(ts),
        })

    def descendant_receipt(self, peer_id: str, instance_ref: str) -> Optional[bytes]:
        """The last receipt that ``peer_id`` signed for a hop to the descendant, or None."""
        row = self._execute(
            'SELECT receipt FROM descendant_peers WHERE peer_id = ? AND instance_ref = ?',
            (peer_id, instance_ref),
        ).fetchone()
        return None if row is None else _expand(row['receipt'])

    def record_descendant_links(self, peer_id: str, instance_refs: Iterable[str],
                                ts: Optional[int] = None) -> None:
        """A statement that ``peer_id`` signed links each of ``instance_refs`` with a
        ``child_bound`` row: the peer holds those descendants, or knows where they are."""
        now = int(time.time()) if ts is None else int(ts)
        for ref in set(instance_refs):
            if ref:
                self._upsert_descendant(
                    peer_id, ref, {'linked_ts': now, 'first_linked_ts': now},
                    updates={'first_linked_ts':
                             'COALESCE(descendant_peers.first_linked_ts, excluded.first_linked_ts)'})

    def descendant_first_linked(self, peer_id: str, instance_ref: str) -> Optional[int]:
        """The first date that ``peer_id`` linked ``instance_ref`` in a statement, or None."""
        row = self._execute(
            'SELECT first_linked_ts FROM descendant_peers WHERE peer_id = ? AND instance_ref = ?',
            (peer_id, instance_ref)).fetchone()
        return None if row is None or row['first_linked_ts'] is None else int(row['first_linked_ts'])

    def descendant_linked(self, peer_id: str, instance_ref: str, since: int = 0) -> bool:
        """Whether a statement that ``peer_id`` signed linked ``instance_ref`` at
        ``since`` or later."""
        return self._execute(
            'SELECT 1 FROM descendant_peers WHERE peer_id = ? AND instance_ref = ? '
            'AND linked_ts IS NOT NULL AND linked_ts >= ?', (peer_id, instance_ref, int(since)),
        ).fetchone() is not None

    def record_descendant_read(self, peer_id: str, instance_ref: str, ok: bool,
                               ts: Optional[int] = None) -> Optional[int]:
        """Write the result of a read of the descendant from ``peer_id``.

        ``ok`` False is a transport failure. Returns the date of the first transport
        failure after the last read that worked (``read_failed_at``), or None after a
        read that worked.
        """
        if ok:
            self._execute(
                'UPDATE descendant_peers SET read_failed_at = NULL '
                'WHERE peer_id = ? AND instance_ref = ?', (peer_id, instance_ref))
            return None
        now = int(time.time()) if ts is None else int(ts)
        self._upsert_descendant(peer_id, instance_ref, {'read_failed_at': now},
                                updates={'read_failed_at': 'COALESCE(read_failed_at, '
                                                           'excluded.read_failed_at)'})
        row = self._execute(
            'SELECT read_failed_at FROM descendant_peers WHERE peer_id = ? AND instance_ref = ?',
            (peer_id, instance_ref)).fetchone()
        return int(row['read_failed_at'])

    def prune_descendant_tunnels(self, max_age_days: int) -> int:
        """Delete the records of descendants with no event in the last ``max_age_days``."""
        cutoff = int(time.time()) - int(max_age_days) * 86400
        latest = ', '.join(f'COALESCE({c}, 0)' for c in self._DESCENDANT_DATES)
        return self._execute(
            f'DELETE FROM descendant_peers WHERE MAX({latest}) < ?', (cutoff,)
        ).rowcount

    def delegated_starts_on_peer(self, peer_id: str) -> Dict[str, int]:
        """The ``instance_ref`` of the token of the peer of each instance delegated to
        ``peer_id``, live or dead, with what was sent for its start, in the MU of the
        peer. That is how the peer names the child in the rows of our account there."""
        rows = self._execute(
            'SELECT token_delegation, sent_peer_mu FROM delegated_instances WHERE peer_id = ?',
            (peer_id,),
        ).fetchall()
        starts = {ledger.instance_ref(row['token_delegation']): _as_int(row['sent_peer_mu'])
                  for row in rows}
        # A child that the peer answered for and that is not stored yet (its start is
        # still being checked) is named by its attempt.
        # A child whose start timed out and that this node stopped (#578) is named by
        # its attempt too. When nothing is known of what was sent, what its movement took
        # is the bound.
        for row in self._execute(
                'SELECT ref, sent_peer_mu, start_mu FROM start_attempts '
                'WHERE peer_id = ? AND ref IS NOT NULL', (peer_id,)).fetchall():
            starts.setdefault(row['ref'], _as_int(
                row['start_mu'] if row['sent_peer_mu'] is None else row['sent_peer_mu']))
        return starts

    def get_delegated_token_by_id(self, id: str) -> Optional[str]:
        """
        Retrieves the token associated with a given hashed token for an external container.

        Args:
            id (str): The hashed token of the external container.

        Returns:
            Optional[str]: The token if it exists, or None if not found.
        """
        try:
            result = self._execute('''
                SELECT token_delegation FROM delegated_instances WHERE id = ? AND killed_at IS NULL
            ''', (id,))
            row = result.fetchone()
            if row:
                return row['token_delegation']
            return None
        except sqlite3.Error as e:
            logger.LOGGER(f'Failed to retrieve token for hashed external container token {id}: {e}')
            return None

    def get_peer_id_by_external_service(self, token: str) -> Optional[str]:
        """
        Retrieves the peer id where the external container was requested.

        Args:
            token (str): The token of the external container.

        Returns:
            Optional[str]: The peer id if it exists, or None if not found.
        """
        try:
            result = self._execute('''
                SELECT peer_id FROM delegated_instances WHERE token_delegation = ? AND killed_at IS NULL
            ''', (token,))
            row = result.fetchone()
            if row:
                return row['peer_id']
            return None
        except sqlite3.Error as e:
            logger.LOGGER(f'Failed to retrieve peer_id for external container {token}: {e}')
            return None

    def get_local_instance_id_by_uri(self, uri: str) -> Optional[str]:
        """
        Retrieves the internal container id for a given URI.

        Args:
            uri (str): The URI to look up.

        Returns:
            str: The associated internal container id.
        """
        if not uri:
            # An onion call has no IP address. A local instance always has one, so there
            # is nothing to look up and nothing to log.
            return None
        result = self._execute('''
            SELECT id FROM local_instances WHERE ip = ? AND killed_at IS NULL
        ''', (uri,))
        row = result.fetchone()
        if row:
            return row['id']

        # Not a local instance (a peer, a client or the host itself): the normal answer for
        # every external caller, so nothing is logged.
        return None

    def get_balance_by_father_id(self, id: str) -> int:
        """
        Retrieves the balance_mu amount for a father ID, checking both clients and internal containers.

        Args:
            id (str): The father ID.

        Returns:
            int: The balance_mu amount.
        """
        if self.client_exists(client_id=id):
            return self.get_balance_by_client_id(id=id)
        elif self.internal_instance_exists(id=id):
            return self.get_instance_balance(id=id)
        # An unknown father has no balance. It used to report a flat default here, which
        # invented funds nobody had paid for.
        log.LOGGER(f'No client or instance found for father id {id}; reporting zero balance.')
        return 0

    # Payment system
    def add_deposit_token(self, account_id: str, status: str) -> str:
        """
        Adds a deposit token to the database.

        Args:
            account_id (str): The client_id or the instance token that the deposit
                token pays into.
            status (str): The status of the deposit token (pending, payed, or rejected).
        """
        if status not in ('pending', 'payed', 'rejected'):
            raise ValueError("Invalid status. Status must be one of: 'pending', 'payed', 'rejected'.")

        token_id = str(uuid.uuid4())
        self._execute('''
            INSERT INTO deposit_tokens (id, account_id, status)
            VALUES (?, ?, ?)
        ''', (token_id, account_id, status))

        return token_id

    # Payments

    # What a payment row is allowed to say happened. See the `payments` table in
    # migrate.py for what each one means.
    PAYMENT_STATUSES = ('signed', 'broadcast', 'confirmed', 'communicated',
                        'unacknowledged', 'failed', 'accepted', 'rejected')
    # The outgoing states a payment can be left in by a daemon that stopped: the money
    # may be on the network and the peer has not been told yet.
    PAYMENT_RESUMABLE_STATUSES = ('signed', 'broadcast', 'confirmed')

    def record_payment(self, direction: str, status: str, amount_mu: int,
                       tx_id: Optional[str] = None, peer_id: Optional[str] = None,
                       account_id: Optional[str] = None, deposit_token: Optional[str] = None,
                       ledger: Optional[str] = None, contract_hash: Optional[str] = None,
                       token_id: Optional[str] = None, address: Optional[str] = None,
                       peer_amount_mu: Optional[int] = None,
                       purpose: Optional[str] = None) -> bool:
        """Write down one payment. Returns whether the row landed.

        This never raises. Every caller is on a path where the money has already moved:
        a transaction is on-chain, or a client's deposit has just been credited. Losing
        the *record* of that is bad; turning it into an exception that unwinds the
        payment path would be worse, and the payment cannot be undone anyway.
        """
        if direction not in ('out', 'in'):
            logger.LOGGER(f"Refusing to record a payment with direction {direction!r}.")
            return False
        if status not in SQLConnection.PAYMENT_STATUSES:
            logger.LOGGER(f"Refusing to record a payment with status {status!r}.")
            return False

        try:
            self._execute(PAYMENT_INSERT, payment_insert_params(
                tx_id=tx_id, direction=direction, status=status, peer_id=peer_id,
                account_id=account_id, deposit_token=deposit_token, ledger=ledger,
                contract_hash=contract_hash, token_id=token_id, address=address,
                amount_mu=amount_mu, peer_amount_mu=peer_amount_mu, purpose=purpose,
            ))
            return True
        except Exception as e:
            logger.LOGGER(f'Failed to record the {direction} payment of {amount_mu} MU: {e}')
            return False

    def set_outgoing_payment_status(self, tx_id: str, status: str) -> bool:
        """Move the outgoing payment of ``tx_id`` to ``status``. Returns whether a row moved.

        Keyed by the transaction id because that is what the contract reports at the
        broadcast, and it is unique per payment. Never raises, for the same reason
        `record_payment` does not: the money has already moved.
        """
        if status not in SQLConnection.PAYMENT_STATUSES:
            logger.LOGGER(f"Refusing to set a payment status {status!r}.")
            return False
        try:
            cursor = self._execute(
                "UPDATE payments SET status = ? WHERE direction = 'out' AND tx_id = ?",
                (status, tx_id),
            )
            return cursor.rowcount > 0
        except Exception as e:
            logger.LOGGER(f'Failed to set the payment of tx {tx_id} to {status}: {e}')
            return False

    def outgoing_payments_to_resume(self) -> List[dict]:
        """Outgoing payments a stopped daemon left between the broadcast and `Payable`.

        Oldest first, so the payment closest to its deposit token's expiry is resumed
        first. ``age_seconds`` is computed by SQLite, against the same clock that wrote
        ``created_at``.
        """
        placeholders = ", ".join("?" for _ in SQLConnection.PAYMENT_RESUMABLE_STATUSES)
        try:
            rows = self._execute(
                f"""
                SELECT tx_id, status, peer_id, deposit_token, ledger, contract_hash,
                       token_id, address, amount_mu, peer_amount_mu,
                       CAST(strftime('%s', 'now') - strftime('%s', created_at) AS INTEGER)
                           AS age_seconds
                FROM payments
                WHERE direction = 'out' AND tx_id IS NOT NULL
                  AND status IN ({placeholders})
                ORDER BY created_at, id
                """,
                SQLConnection.PAYMENT_RESUMABLE_STATUSES,
            ).fetchall()
        except Exception as e:
            logger.LOGGER(f'Failed to read the outgoing payments to resume: {e}')
            return []
        return [dict(row) for row in rows]

    # ------------------------------------------------------------------ donations
    # A donation debt is money this node owes but has not moved yet, and it is keyed by
    # payment METHOD -- (ledger, contract, asset). Two assets settling through one
    # contract owe two independent debts, each in its own smallest native unit: a debt
    # incurred in SigUSD is not a debt in ERG, and paying one out of the other would
    # mean converting at whatever rate happened to be configured at payout time.
    #
    # `_donation_lock` serialises the read-modify-write these do. `_execute` commits
    # each statement on its own, so a plain SELECT-then-UPDATE is not atomic against
    # the gRPC thread pool that accrues, nor against the manager tick that pays out --
    # and both edit the same counter.
    _donation_lock = Lock()

    def donation_owed(self, ledger: str, contract_hash: str, token_id: str) -> Decimal:
        """What this node owes on one payment method, in that asset's native unit."""
        try:
            row = self._execute(
                "SELECT owed_native FROM donation_accrual "
                "WHERE ledger = ? AND contract_hash = ? AND token_id = ?",
                (ledger, contract_hash, token_id)
            ).fetchone()
        except Exception as e:
            logger.LOGGER(f'Failed to read the donation debt for {ledger}/{token_id}: {e}')
            return Decimal(0)
        return _decimal_or_zero(row['owed_native']) if row else Decimal(0)

    def accrue_donation(self, ledger: str, contract_hash: str, token_id: str,
                        amount_native: Decimal) -> Optional[Decimal]:
        """Add ``amount_native`` to one method's debt; return the new total, or None.

        The amount is stored exactly, fraction included. Rounding a 2 % cut of a small
        payment down to a whole native unit here would discard the remainder on every
        single payment, and always in this node's favour -- so the configured rate
        would be an upper bound the node never actually pays. The fraction stays on the
        row and is paid out once it has grown into a whole unit.

        Never raises: the caller is on the path where a client's payment has already
        been credited, and failing to write the debt must not undo that.
        """
        if amount_native is None:
            return None
        amount = _decimal_or_zero(amount_native)
        if amount <= 0:
            return None
        with SQLConnection._donation_lock:
            try:
                owed = self.donation_owed(ledger, contract_hash, token_id) + amount
                self._execute(
                    "INSERT INTO donation_accrual (ledger, contract_hash, token_id, owed_native) "
                    "VALUES (?, ?, ?, ?) "
                    "ON CONFLICT (ledger, contract_hash, token_id) DO UPDATE SET "
                    "owed_native = excluded.owed_native, updated_at = CURRENT_TIMESTAMP",
                    (ledger, contract_hash, token_id, _plain(owed))
                )
                return owed
            except Exception as e:
                logger.LOGGER(f'Failed to accrue a donation on {ledger}/{token_id}: {e}')
                return None

    def donation_debts(self) -> List[dict]:
        """Every method that owes something, as ``{ledger, contract_hash, token_id, owed}``.

        Ordered so a tick processes them the same way twice -- the payout builds one
        transaction per contract out of these, and a set-ordered list would make which
        assets share a transaction depend on dictionary iteration order.
        """
        try:
            rows = self._execute(
                "SELECT ledger, contract_hash, token_id, owed_native FROM donation_accrual "
                "ORDER BY ledger, contract_hash, token_id"
            ).fetchall()
        except Exception as e:
            logger.LOGGER(f'Failed to read the donation debts: {e}')
            return []
        debts = []
        for row in rows:
            owed = _decimal_or_zero(row['owed_native'])
            if owed <= 0:
                continue
            debts.append({
                'ledger': row['ledger'],
                'contract_hash': row['contract_hash'],
                'token_id': row['token_id'],
                'owed': owed,
            })
        return debts

    def donation_paid_by_address(self, ledger: str, contract_hash: str,
                                 token_id: str) -> Optional[Dict[str, Decimal]]:
        """What each wallet has been credited on one method, cumulatively.

        This is what makes a donation *weight* mean a share of everything the method
        has ever earned rather than a share of one transaction. Without it a payout
        recomputes every cut from the live debt, and a cut too small to go out returns
        to a debt belonging to nobody -- to be split among everybody next tick. See
        :func:`src.payment_system.donations.split.entitlements`.

        An empty mapping for a method that has never paid out, which is the same thing
        as every wallet being owed its full share -- and **None** when the rows could
        not be read, which is a different fact and must not be confused with it. Read as
        "nobody has been paid", a transient read failure hands an accumulated claim to
        whichever wallets clear the floor today: an address unpayable for a month is
        owed the lot, and would get half. So the caller aborts instead and the debt
        waits for the next tick. ``donation_owed`` already fails in that direction;
        this now matches it.
        """
        try:
            rows = self._execute(
                "SELECT address, paid_native FROM donation_payouts "
                "WHERE ledger = ? AND contract_hash = ? AND token_id = ?",
                (ledger, contract_hash, token_id)
            ).fetchall()
        except Exception as e:
            logger.LOGGER(
                f'Failed to read what donation wallets have been paid on '
                f'{ledger}/{token_id}: {e}'
            )
            return None
        paid: Dict[str, Decimal] = {}
        for row in rows:
            address = row['address']
            if address:
                paid[address] = _decimal_or_zero(row['paid_native'])
        return paid

    def donation_credits(self) -> List[dict]:
        """Every wallet credit on every method, for the report an operator reads.

        Ordered, like :meth:`donation_debts`, so `nodo donations` prints the same thing
        twice. What it answers is the question the weights make an operator ask: has the
        wallet I gave a small weight to actually been paid anything?
        """
        try:
            rows = self._execute(
                "SELECT ledger, contract_hash, token_id, address, paid_native "
                "FROM donation_payouts ORDER BY ledger, token_id, address"
            ).fetchall()
        except Exception as e:
            logger.LOGGER(f'Failed to read the donation credits: {e}')
            return []
        return [{
            "ledger": row["ledger"],
            "contract_hash": row["contract_hash"],
            "token_id": row["token_id"],
            "address": row["address"],
            "paid": _decimal_or_zero(row["paid_native"]),
        } for row in rows]

    def settle_donation(self, *, ledger: str, contract_hash: str, token_id: str,
                        paid_native: Decimal, records: List[dict],
                        credited: Sequence[Tuple[str, int]] = (),
                        paid_before: Optional[Dict[str, Decimal]] = None) -> bool:
        """Decrement one method's debt by what was just paid, and record the payments.

        The single-asset case of :meth:`settle_donations`, which is where the rules that
        make this safe are written down.
        """
        return self.settle_donations([{
            "ledger": ledger, "contract_hash": contract_hash, "token_id": token_id,
            "paid_native": paid_native, "records": records, "credited": credited,
            "paid_before": paid_before,
        }])

    def settle_donations(self, entries: List[dict]) -> bool:
        """Decrement several debts by what was just paid, and record the payments.

        One database transaction, deliberately, and one for *all* the assets. The debts
        are decremented only after the payment transaction is on the wire, and the rows
        that say so are written with them: two separate commits would let a crash
        between them either pay the same debt twice or lose the record of a donation
        that did go out.

        Several assets at once because one Ergo transaction pays several debts -- an
        output carries every asset it moves -- so settling one asset per commit would
        reintroduce exactly that window between the assets of a single payout: one debt
        discharged, the other paid again on the next tick.

        Each entry is ``{ledger, contract_hash, token_id, paid_native, records,
        credited, paid_before}``. Each record is one output: ``{tx_id, address,
        amount_mu}``, and nothing else -- the columns that are the same for every row of
        one payout (direction, status, purpose, ledger, contract, asset) are filled in
        here, so an entry carrying one of those would collide with it.

        ``credited`` is ``(address, amount)`` per wallet: what this payout discharged of
        *that wallet's* entitlement, its share of the fee included. It rides in the same
        commit for the same reason as everything else here -- a crash between the two
        would either pay a wallet twice or credit it for money that never left.

        ``paid_before`` is the cumulative map that payout planned against, carried in
        rather than re-read here. This runs after the transaction is on the wire, where
        a failed read can abort nothing: read again and a transient failure would write
        each credit as though the wallet had never been paid, wiping its history and
        handing it its whole share a second time on a later tick.

        Returns whether anything was written: an entry that paid nothing is skipped,
        and a call with nothing left to write is ``False``.
        """
        with SQLConnection._donation_lock:
            try:
                queries = []
                for entry in entries:
                    ledger = entry["ledger"]
                    contract_hash = entry["contract_hash"]
                    token_id = entry["token_id"]
                    paid = _decimal_or_zero(entry.get("paid_native"))
                    if paid <= 0:
                        continue
                    remaining = self.donation_owed(ledger, contract_hash, token_id) - paid
                    if remaining < 0:
                        logger.LOGGER(
                            f"Donation payout on {ledger}/{token_id} paid {_plain(paid)} against a "
                            f"debt of {_plain(remaining + paid)}; clamping the remainder to zero."
                        )
                        remaining = Decimal(0)
                    queries.append((
                        "INSERT INTO donation_accrual (ledger, contract_hash, token_id, owed_native) "
                        "VALUES (?, ?, ?, ?) "
                        "ON CONFLICT (ledger, contract_hash, token_id) DO UPDATE SET "
                        "owed_native = excluded.owed_native, updated_at = CURRENT_TIMESTAMP",
                        (ledger, contract_hash, token_id, _plain(remaining))
                    ))
                    # The map the payout planned against, never a fresh read: see the
                    # note on `paid_before` above.
                    already = entry.get("paid_before") or {}
                    for address, amount in entry.get("credited") or ():
                        if not address:
                            continue
                        total = (_decimal_or_zero(already.get(address, 0))
                                 + _decimal_or_zero(amount))
                        queries.append((
                            "INSERT INTO donation_payouts "
                            "(ledger, contract_hash, token_id, address, paid_native) "
                            "VALUES (?, ?, ?, ?, ?) "
                            "ON CONFLICT (ledger, contract_hash, token_id, address) DO UPDATE "
                            "SET paid_native = excluded.paid_native, "
                            "    updated_at = CURRENT_TIMESTAMP",
                            (ledger, contract_hash, token_id, address, _plain(total))
                        ))
                    for record in entry.get("records") or []:
                        queries.append((PAYMENT_INSERT, payment_insert_params(
                            direction='out',
                            status='accepted',
                            purpose=PAYMENT_PURPOSE_DONATION,
                            ledger=ledger,
                            contract_hash=contract_hash,
                            token_id=token_id,
                            **record,
                        )))
                if not queries:
                    return False
                self._execute2(queries)
                return True
            except Exception as e:
                logger.LOGGER(f'Failed to settle a donation payout: {e}')
                return False

    def record_donation(self, *, ledger: str, tx_id: str, to_address: str,
                        from_address: str, token_id: str, amount_native: str,
                        tx_height: int, peer_id: Optional[str] = None) -> bool:
        """Store one donation read off a chain. Idempotent by the table's UNIQUE key.

        Returns whether this call is what inserted the row, so a scan can report what
        it actually found rather than what it re-read. A row already there is left
        alone -- including its `peer_id`, which a later pass may have resolved.
        """
        try:
            cursor = self._execute(
                "INSERT OR IGNORE INTO donations "
                "(ledger, tx_id, to_address, from_address, peer_id, token_id, "
                " amount_native, tx_height) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (ledger, tx_id, to_address, from_address, peer_id, token_id,
                 str(amount_native), int(tx_height))
            )
            return cursor.rowcount > 0
        except Exception as e:
            logger.LOGGER(f'Failed to record a donation on {ledger} tx {tx_id}: {e}')
            return False

    def attribute_donations(self, ledger: str, from_address: str, peer_id: str) -> int:
        """Attach a now-known donor to the donations already stored under its address.

        A donation is stored whether or not its donor maps to a peer we know: the
        transaction happened, and the peer may be introduced later. This is what
        retroactively credits it, and it is why the indexer never has to re-read the
        chain to pick up a peer discovered since.
        """
        try:
            cursor = self._execute(
                "UPDATE donations SET peer_id = ? WHERE ledger = ? AND from_address = ? "
                "AND (peer_id IS NULL OR peer_id != ?)",
                (peer_id, ledger, from_address, peer_id)
            )
            return cursor.rowcount or 0
        except Exception as e:
            logger.LOGGER(f'Failed to attribute donations from {from_address}: {e}')
            return 0

    def get_donations(self, peer_id: Optional[str] = None) -> List[dict]:
        """Donations as the credit computation reads them.

        With no ``peer_id``, every attributed donation, so one pass can build the whole
        candidate set for a routing decision. Unattributed rows are left out: they are
        kept for later, but they credit nobody until their donor maps to a peer.
        """
        query = ("SELECT ledger, tx_id, to_address, from_address, peer_id, token_id, "
                 "amount_native, tx_height FROM donations WHERE peer_id IS NOT NULL")
        params: tuple = ()
        if peer_id is not None:
            query += " AND peer_id = ?"
            params = (peer_id,)
        try:
            rows = self._execute(query, params).fetchall()
        except Exception as e:
            logger.LOGGER(f'Failed to read donations: {e}')
            return []
        return [dict(row) for row in rows]

    def peer_by_contract_instance(self, instance_value: str) -> Optional[str]:
        """Which peer announced ``instance_value`` as a payment contract instance.

        ``"LOCAL"`` for our own, which is deliberate: this node's donations are read
        off the chain and credited exactly like anybody else's, with no special case.

        ``None`` when nobody announced it, and also when *several* peers did. Two peers
        claiming one address is not a tie to break -- only one of them controls it, and
        crediting the wrong one would hand a peer the donations another peer paid for.
        """
        try:
            rows = self._execute(
                "SELECT DISTINCT peer_id FROM contract_instance WHERE address = ?",
                (instance_value,)
            ).fetchall()
        except Exception as e:
            logger.LOGGER(f'Failed to look a payment address up: {e}')
            return None
        if len(rows) != 1:
            if len(rows) > 1:
                logger.LOGGER(
                    f"{len(rows)} peers announce the same payment address; crediting a "
                    "donation to it would name the wrong one, so it is left unattributed."
                )
            return None
        return rows[0]['peer_id']

    def donation_scan_cursor(self, ledger: str, address: str) -> int:
        """The height an address' scan got to; 0 when it has never been scanned."""
        try:
            row = self._execute(
                "SELECT last_scanned_height FROM donation_scan_state "
                "WHERE ledger = ? AND address = ?",
                (ledger, address)
            ).fetchone()
        except Exception as e:
            logger.LOGGER(f'Failed to read the donation scan cursor for {address}: {e}')
            return 0
        return _as_int(row['last_scanned_height']) if row else 0

    def set_donation_scan_cursor(self, ledger: str, address: str, height: int) -> None:
        """Advance an address' scan cursor. Never moves it backwards.

        A scan that was truncated by its page cap, or that hit an unreachable
        explorer, must not be able to report progress it did not make -- the next
        refresh would then skip the transactions it never read.
        """
        try:
            self._execute(
                "INSERT INTO donation_scan_state (ledger, address, last_scanned_height) "
                "VALUES (?, ?, ?) ON CONFLICT (ledger, address) DO UPDATE SET "
                "last_scanned_height = MAX(last_scanned_height, excluded.last_scanned_height), "
                "updated_at = CURRENT_TIMESTAMP",
                (ledger, address, int(height))
            )
        except Exception as e:
            logger.LOGGER(f'Failed to advance the donation scan cursor for {address}: {e}')

    def donation_scan_tip(self, ledger: str) -> int:
        """The highest height this node has indexed donations up to on ``ledger``.

        Stands in for "the current height" when a donation's age is measured, which is
        what keeps that measurement free of network I/O: a routing decision must never
        wait on an explorer. It lags the real tip by the confirmation window and by
        however long ago the last refresh ran, which moves an age by minutes -- against
        an age scale of a year.
        """
        try:
            row = self._execute(
                "SELECT MAX(last_scanned_height) AS tip FROM donation_scan_state WHERE ledger = ?",
                (ledger,)
            ).fetchone()
        except Exception as e:
            logger.LOGGER(f'Failed to read the donation scan tip for {ledger}: {e}')
            return 0
        return _as_int(row['tip']) if row else 0

    # -- Off-chain reputation (#652) ---------------------------------------------------

    def record_fault_evidence(self, accused: str, reason: str, account_ref: str, seq: int,
                              digest: str, evidence: bytes, source: str) -> bool:
        """Keep the evidence of a fault. True if the fault is to be scored now.

        ``seq`` is the seq of the key of the fault (``Proven.key_seq``). The key is written
        in ``fault_tombstones`` too, and the tombstone stays longer than the evidence
        (``prune_fault_tombstones``), so a fault is not scored again when its evidence is
        deleted. Both writes are one transaction.

        A fault whose evidence is still kept is never new, even with no tombstone: False
        (the own repeat below is the one exception).

        A fault with no tombstone is new: True. A fault that has one is False, but for one
        case: ``source`` is ``own`` and the tombstone is ``own`` too. This node scored that
        fault itself before, and its own rules (``record_statement_fault``) say that it
        may score it again now. The evidence is then replaced by the new one."""
        now = int(time.time())
        # With a limit of the descriptor store, the check reads the database, so it comes
        # before the transaction. With no limit, the files are written only for a new row.
        stored = (None if descriptor_limit.max_bytes() is None
                  else _compact(evidence, celaut_pb2.FaultEvidence))

        def work(cursor):
            kept = cursor.execute(
                'SELECT source FROM fault_evidence WHERE accused = ? AND reason = ? '
                'AND account_ref = ? AND seq = ?',
                (accused, reason, account_ref, int(seq))).fetchone()
            if kept is not None and not (source == "own" and kept[0] == "own"):
                # The evidence is still here, but its tombstone is gone (a short
                # tombstone retention). The fault
                # is not new. Write the tombstone again.
                cursor.execute(
                    'INSERT OR IGNORE INTO fault_tombstones '
                    '(accused, reason, account_ref, seq, source, ts) VALUES (?, ?, ?, ?, ?, ?)',
                    (accused, reason, account_ref, int(seq), kept[0], now))
                return False
            cursor.execute(
                'INSERT OR IGNORE INTO fault_tombstones '
                '(accused, reason, account_ref, seq, source, ts) VALUES (?, ?, ?, ?, ?, ?)',
                (accused, reason, account_ref, int(seq), source, now))
            if cursor.rowcount == 0:
                again = source == "own" and cursor.execute(
                    'SELECT 1 FROM fault_tombstones WHERE accused = ? AND reason = ? '
                    'AND account_ref = ? AND seq = ? AND source = ?',
                    (accused, reason, account_ref, int(seq), source)).fetchone()
                if not again:
                    return False
                cursor.execute(
                    'UPDATE fault_tombstones SET ts = ? WHERE accused = ? AND reason = ? '
                    'AND account_ref = ? AND seq = ?',
                    (now, accused, reason, account_ref, int(seq)))
            cursor.execute(
                'INSERT OR REPLACE INTO fault_evidence '
                '(accused, reason, account_ref, seq, digest, evidence, source, ts) '
                'VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                (accused, reason, account_ref, int(seq), digest,
                 _compact(evidence, celaut_pb2.FaultEvidence) if stored is None else stored,
                 source, now))
            return True

        return self._transaction(work)

    def received_fault_exists(self, accused: str, reason: str, account_ref: str,
                              seq: int) -> bool:
        """Whether a peer proved this fault to this node: a tombstone or kept evidence
        whose source is ``received``. ``seq`` is the seq of the key of the fault."""
        key = (accused, reason, account_ref, int(seq), 'received')
        return any(
            self._execute(
                f'SELECT 1 FROM {table} WHERE accused = ? AND reason = ? '
                f'AND account_ref = ? AND seq = ? AND source = ?', key).fetchone() is not None
            for table in ('fault_tombstones', 'fault_evidence'))

    def forget_received_fault(self, accused: str, reason: str, account_ref: str,
                              seq: int) -> None:
        """Delete the record of a received fault: its evidence and its tombstone.

        For the code that recorded the fault (``record_fault_evidence``) and could not
        score it. It deletes only a record whose source is ``received``, so it never
        removes the record of a fault that this node found itself.
        """
        key = (accused, reason, account_ref, int(seq))

        def work(cursor):
            for table in ('fault_evidence', 'fault_tombstones'):
                cursor.execute(
                    f'DELETE FROM {table} WHERE accused = ? AND reason = ? '
                    f'AND account_ref = ? AND seq = ? AND source = ?', (*key, 'received'))

        self._transaction(work)

    def prune_fault_tombstones(self, max_age_days: int) -> int:
        """Delete the tombstones older than ``max_age_days``. Returns how many."""
        cutoff = int(time.time()) - int(max_age_days) * 86400
        return self._execute('DELETE FROM fault_tombstones WHERE ts < ?', (cutoff,)).rowcount

    def fault_evidence_exists(self, accused: str, reason: str, account_ref: str,
                              seq: int) -> bool:
        return self._execute(
            'SELECT 1 FROM fault_evidence WHERE accused = ? AND reason = ? '
            'AND account_ref = ? AND seq = ?',
            (accused, reason, account_ref, int(seq))).fetchone() is not None

    def get_fault_evidence(self, limit: int) -> Iterator[dict]:
        """The newest ``limit`` evidences: ``accused``, ``reason``, ``account_ref``,
        ``seq``, ``evidence`` (serialized ``FaultEvidence``), ``source`` (``own`` or
        ``received``) and ``ts``.

        A generator that reads one evidence at a time. An evidence that is deleted before its
        turn is not given."""
        keys = self._execute(
            'SELECT accused, reason, account_ref, seq FROM fault_evidence '
            'ORDER BY ts DESC LIMIT ?', (int(limit),)).fetchall()
        for key in keys:
            row = self._execute(
                'SELECT accused, reason, account_ref, seq, evidence, source, ts '
                'FROM fault_evidence WHERE accused = ? AND reason = ? AND account_ref = ? '
                'AND seq = ?', tuple(key)).fetchone()
            if row is None:
                continue
            read = _with_fields(row, evidence=lambda e: _expand(e, celaut_pb2.FaultEvidence))
            if read['evidence'] is not None:
                yield read

    def get_statement_faults(self, limit: int) -> List[dict]:
        """The newest ``limit`` faults that this node scored in statements of its peers:
        ``peer_id``, ``account_ref``, ``reason``, ``seq`` and ``ts``."""
        rows = self._execute(
            'SELECT peer_id, account_ref, reason, seq, ts FROM statement_faults '
            'ORDER BY ts DESC LIMIT ?', (int(limit),)).fetchall()
        return [dict(row) for row in rows]

    def prune_fault_evidence(self, max_age_days: int) -> int:
        """Delete the evidence older than ``max_age_days``. Returns how many."""
        cutoff = int(time.time()) - int(max_age_days) * 86400
        return self._execute('DELETE FROM fault_evidence WHERE ts < ?', (cutoff,)).rowcount

    def store_offchain_proof(self, publisher: str, ts: int, proof: bytes) -> bool:
        """Keep the proof of ``publisher`` when it is newer than the kept one. True if it
        was kept. The check and the write are one statement, so two pulls at the same time
        cannot put an older proof back."""
        cursor = self._execute(
            'INSERT INTO offchain_proofs (publisher, ts, proof, received_at, size) '
            'VALUES (?, ?, ?, ?, ?) '
            'ON CONFLICT(publisher) DO UPDATE SET ts = excluded.ts, proof = excluded.proof, '
            'received_at = excluded.received_at, size = excluded.size '
            'WHERE excluded.ts > offchain_proofs.ts',
            (publisher, int(ts), _compact(proof), int(time.time()), len(proof)))
        return cursor.rowcount > 0

    def store_claim_signed(self, digest: str, signed: bytes) -> bool:
        """Keep the ``Signed`` of a claim that this node publishes, by its digest (#849)."""
        cursor = self._execute(
            'INSERT OR IGNORE INTO claim_signed (digest, signed, created_at) VALUES (?, ?, ?)',
            (digest, _compact(signed), int(time.time())))
        return cursor.rowcount > 0

    def get_claim_signeds(self) -> Iterator[Union[ReceivedSigned, celaut_pb2.Signed]]:
        """The ``Signed`` of each claim that this node published, one at a time, with its big
        texts in a file."""
        for name in self._execute('SELECT digest FROM claim_signed ORDER BY digest').fetchall():
            row = self._execute('SELECT signed FROM claim_signed WHERE digest = ?',
                                (name['digest'],)).fetchone()
            data = None if row is None else _open(row['signed'])
            if data is not None:
                yield data

    def get_claim_signed(self, digest: str) -> Union[ReceivedSigned, celaut_pb2.Signed, None]:
        """The ``Signed`` of the claim of this node with ``digest``, or None."""
        row = self._execute('SELECT signed FROM claim_signed WHERE digest = ?',
                            (digest,)).fetchone()
        return None if row is None else _open(row['signed'])

    def store_fetched_claim(self, digest: str, signed: bytes, credibility: float,
                            max_rows: int, max_bytes: int) -> bool:
        """Keep the ``Signed`` of a claim of another node, by its digest.

        The table holds at most ``max_rows`` rows and ``max_bytes`` bytes of messages. To
        make room, it deletes rows of less ``credibility``, the lowest and then the oldest
        first. If these are not enough, it keeps them and does not keep the new one.
        Returns True if the message is new in the table."""
        rows = self._execute('SELECT digest, size, credibility FROM claim_fetched '
                             'ORDER BY credibility, created_at, digest').fetchall()
        if any(row['digest'] == digest for row in rows):
            return False
        count, total = len(rows) + 1, sum(row['size'] for row in rows) + len(signed)
        gone = []
        for row in rows:
            if (count <= max_rows and total <= max_bytes) or row['credibility'] >= credibility:
                break
            gone.append(row['digest'])
            count, total = count - 1, total - row['size']
        if count > max_rows or total > max_bytes:
            return False
        stored = _compact(signed)
        for old in gone:
            self._execute('DELETE FROM claim_fetched WHERE digest = ?', (old,))
        cursor = self._execute(
            'INSERT INTO claim_fetched (digest, signed, size, credibility, created_at) '
            'VALUES (?, ?, ?, ?, ?)',
            (digest, stored, len(signed), float(credibility), int(time.time())))
        return cursor.rowcount > 0

    def set_fetched_claim_credibility(self, credibility: Dict[str, float]) -> None:
        """The credibility of each fetched claim now, by digest."""
        for row in self._execute('SELECT digest FROM claim_fetched').fetchall():
            self._execute('UPDATE claim_fetched SET credibility = ? WHERE digest = ?',
                          (float(credibility.get(row['digest'], 0.0)), row['digest']))

    def get_fetched_claims(self) -> Iterator[Union[ReceivedSigned, celaut_pb2.Signed]]:
        """The ``Signed`` of each claim that this node got by its digest, one at a time."""
        for name in self._execute('SELECT digest FROM claim_fetched ORDER BY digest').fetchall():
            row = self._execute('SELECT signed FROM claim_fetched WHERE digest = ?',
                                (name['digest'],)).fetchone()
            data = None if row is None else _open(row['signed'])
            if data is not None:
                yield data

    def delete_fetched_claims_except(self, digests: set) -> int:
        """Delete the fetched claims whose digest is not in ``digests``. Returns how many."""
        gone = [row['digest'] for row in
                self._execute('SELECT digest FROM claim_fetched').fetchall()
                if row['digest'] not in digests]
        for digest in gone:
            self._execute('DELETE FROM claim_fetched WHERE digest = ?', (digest,))
        return len(gone)

    def offchain_proof_ts(self, publisher: str) -> Optional[int]:
        row = self._execute('SELECT ts FROM offchain_proofs WHERE publisher = ?',
                            (publisher,)).fetchone()
        return None if row is None else int(row['ts'])

    def get_offchain_proofs(self, limit: Optional[int] = None) -> Iterator[dict]:
        """``publisher``, ``ts`` and ``proof`` (serialized) of the kept proofs, in a random
        order: a caller that takes the first ``limit`` gets a different part each time.

        A generator that reads one proof at a time: a proof can have many MB. A proof that
        is deleted before its turn is not given."""
        query = 'SELECT publisher FROM offchain_proofs ORDER BY RANDOM()'
        params: tuple = ()
        if limit is not None:
            query += ' LIMIT ?'
            params = (int(limit),)
        for name in self._execute(query, params).fetchall():
            row = self._execute(
                'SELECT publisher, ts, proof FROM offchain_proofs WHERE publisher = ?',
                (name['publisher'],)).fetchone()
            if row is None:
                continue
            read = _with_fields(row, proof=_open)
            if read['proof'] is not None:
                yield read

    def get_offchain_proof_samples(self, limit: int) -> List[dict]:
        """``publisher`` and ``size`` (bytes of the proof) of up to ``limit`` kept proofs, in a random
        order, without reading any proof: a caller with a byte budget picks from these and
        then reads only the proofs that it sends (``get_offchain_proof``)."""
        return [dict(row) for row in self._execute(
            'SELECT publisher, size FROM offchain_proofs '
            'ORDER BY RANDOM() LIMIT ?', (int(limit),)).fetchall()]

    def get_offchain_proof(self, publisher: str) -> Optional[bytes]:
        row = self._execute('SELECT proof FROM offchain_proofs WHERE publisher = ?',
                            (publisher,)).fetchone()
        return None if row is None else _expand(row['proof'])

    def delete_offchain_proofs_except(self, publishers: Iterable[str]) -> int:
        """Delete the proofs of publishers that are not in ``publishers`` (not peers any
        more). Returns how many."""
        keep = list(publishers)
        if not keep:
            return self._execute('DELETE FROM offchain_proofs').rowcount
        marks = ", ".join("?" for _ in keep)
        return self._execute(
            f'DELETE FROM offchain_proofs WHERE publisher NOT IN ({marks})', tuple(keep)
        ).rowcount

    def delete_offchain_proof(self, publisher: str) -> int:
        """Delete the kept proof of ``publisher``. Returns how many."""
        return self._execute('DELETE FROM offchain_proofs WHERE publisher = ?',
                             (str(publisher),)).rowcount

    def delete_offchain_proofs_older_than(self, ts: int) -> int:
        """Delete the kept proofs that their publisher dated before ``ts``. Returns how
        many."""
        return self._execute('DELETE FROM offchain_proofs WHERE ts < ?', (int(ts),)).rowcount

    def replace_offchain_opinions(self, rows: List[Tuple[str, str, float, float]]) -> bool:
        """Set the off-chain opinions to exactly ``rows``: ``(subject, publisher, verdict,
        weight)``. One transaction, so a reader never sees half of them. A failure keeps
        the rows before it."""
        statements: List[Tuple[str, tuple]] = [("DELETE FROM offchain_opinions", ())]
        for subject, publisher, verdict, weight in rows:
            statements.append((
                "INSERT INTO offchain_opinions (subject_id, publisher, verdict, weight) "
                "VALUES (?, ?, ?, ?)",
                (str(subject), str(publisher), float(verdict), float(weight))))
        try:
            self._execute2(statements)
            return True
        except Exception as e:
            logger.LOGGER(f'Failed to store the off-chain opinions: {e}')
            return False

    def get_offchain_opinions(self) -> List[dict]:
        """Every off-chain opinion: ``subject_id``, ``publisher``, ``verdict``, ``weight``.
        ``[]`` when the table cannot be read."""
        try:
            rows = self._execute(
                'SELECT subject_id, publisher, verdict, weight FROM offchain_opinions'
            ).fetchall()
        except Exception as e:
            logger.LOGGER(f'Failed to read the off-chain opinions: {e}')
            return []
        return [dict(row) for row in rows]

    # Successions of an identity (#730). These methods only read and write rows. What a
    # succession means for a reader is decided in `reputation_system.successions`.

    def put_succession(self, old_id: str, new_id: str, sequence: int, not_before: int,
                       by_old: bytes, by_new: bytes, seen_at: Optional[int] = None) -> str:
        """Keep a succession that has already been checked. Returns what happened:

        * ``"new"``: there was no succession of ``old_id``. It is kept, with ``seen_at``
          (now, by the clock of this node, if it is not given).
        * ``"updated"``: the same ``old_id`` and ``new_id`` with a higher ``sequence``. The
          statement and the bytes are replaced, and ``seen_at`` is kept: it is the time of the
          first sight.
        * ``"same"``: the same ``old_id`` and ``new_id`` and a ``sequence`` that is not higher.
        * ``"conflict"``: ``old_id`` has another ``new_id``. Nothing is changed.

        One statement for each ``old_id``: the check and the write are one step.
        """
        seen_at = int(time.time()) if seen_at is None else int(seen_at)
        by_old, by_new = _compact(by_old), _compact(by_new)
        cursor = self._execute(
            'INSERT OR IGNORE INTO successions '
            '(old_id, new_id, sequence, not_before, seen_at, by_old, by_new) '
            'VALUES (?, ?, ?, ?, ?, ?, ?)',
            (old_id, new_id, int(sequence), int(not_before), seen_at, by_old, by_new))
        if cursor.rowcount > 0:
            return "new"
        cursor = self._execute(
            'UPDATE successions SET sequence = ?, not_before = ?, by_old = ?, by_new = ? '
            'WHERE old_id = ? AND new_id = ? AND sequence < ?',
            (int(sequence), int(not_before), by_old, by_new,
             old_id, new_id, int(sequence)))
        if cursor.rowcount > 0:
            return "updated"
        row = self._execute('SELECT new_id FROM successions WHERE old_id = ?', (old_id,)).fetchone()
        return "same" if row is not None and row['new_id'] == new_id else "conflict"

    def get_succession(self, old_id: str) -> Optional[dict]:
        """The succession of ``old_id``, or ``None``."""
        try:
            row = self._execute('SELECT * FROM successions WHERE old_id = ?', (old_id,)).fetchone()
        except Exception as e:
            logger.LOGGER(f'Failed to read the succession of {short_key(old_id)}: {e}')
            return None
        return _with_fields(row, by_old=_expand, by_new=_expand) if row else None

    def get_successions(self, limit: Optional[int] = None) -> Iterator[dict]:
        """The successions this node holds, oldest sight first. It gives no more rows when the
        table cannot be read.

        A generator that reads one succession at a time: its signed messages can be big."""
        try:
            query = 'SELECT old_id FROM successions ORDER BY seen_at, old_id'
            params: tuple = ()
            if limit is not None:
                query += ' LIMIT ?'
                params = (int(limit),)
            for name in self._execute(query, params).fetchall():
                row = self._execute('SELECT * FROM successions WHERE old_id = ?',
                                    (name['old_id'],)).fetchone()
                if row is not None:
                    yield _with_fields(row, by_old=_expand, by_new=_expand)
        except Exception as e:
            logger.LOGGER(f'Failed to read the successions: {e}')

    def get_succession_pairs(self) -> List[Tuple[str, str, int, int]]:
        """``(old_id, new_id, seen_at, not_before)`` of every succession. Not the signed bytes:
        they are big, and a reader of reputation needs only these. ``[]`` when the table cannot
        be read."""
        try:
            rows = self._execute(
                'SELECT old_id, new_id, seen_at, not_before FROM successions').fetchall()
        except Exception as e:
            logger.LOGGER(f'Failed to read the successions: {e}')
            return []
        return [(row['old_id'], row['new_id'], int(row['seen_at']), int(row['not_before']))
                for row in rows]

    def get_succession_times(self, old_id: str) -> Optional[Tuple[int, int]]:
        """``(seen_at, not_before)`` of the succession of ``old_id``, or ``None`` if this node
        holds none. Not the signed bytes."""
        try:
            row = self._execute('SELECT seen_at, not_before FROM successions WHERE old_id = ?',
                                (old_id,)).fetchone()
        except Exception as e:
            logger.LOGGER(f'Failed to read the succession of {short_key(old_id)}: {e}')
            return None
        return (int(row['seen_at']), int(row['not_before'])) if row else None

    def count_successions(self) -> int:
        try:
            return int(self._execute('SELECT COUNT(*) AS n FROM successions').fetchone()['n'])
        except Exception as e:
            logger.LOGGER(f'Failed to count the successions: {e}')
            return 0

    def record_succession_conflict(self, old_id: str, new_id: str, sequence: int,
                                   seen_at: Optional[int] = None) -> bool:
        """Record that ``old_id`` also signed a succession to ``new_id``, when this node holds
        another one. ``True`` if the record is new. The first sight is kept."""
        try:
            held = self._execute('SELECT new_id FROM successions WHERE old_id = ?',
                                 (old_id,)).fetchone()
            if held is None or held['new_id'] == new_id:
                return False
            cursor = self._execute(
                'INSERT OR IGNORE INTO succession_conflicts '
                '(old_id, new_id, held_new_id, sequence, seen_at) VALUES (?, ?, ?, ?, ?)',
                (old_id, new_id, held['new_id'], int(sequence),
                 int(time.time()) if seen_at is None else int(seen_at)))
            return cursor.rowcount > 0
        except Exception as e:
            logger.LOGGER(f'Failed to record the succession conflict of {short_key(old_id)}: {e}')
            return False

    def get_succession_conflicts(self, old_id: Optional[str] = None) -> List[dict]:
        """The conflicts that this node recorded, oldest first; of one ``old_id`` if given."""
        try:
            query = 'SELECT * FROM succession_conflicts'
            params: tuple = ()
            if old_id is not None:
                query += ' WHERE old_id = ?'
                params = (old_id,)
            rows = self._execute(query + ' ORDER BY seen_at, old_id, new_id', params).fetchall()
        except Exception as e:
            logger.LOGGER(f'Failed to read the succession conflicts: {e}')
            return []
        return [dict(row) for row in rows]

    def count_succession_conflicts(self) -> int:
        try:
            return int(self._execute(
                'SELECT COUNT(*) AS n FROM succession_conflicts').fetchone()['n'])
        except Exception as e:
            logger.LOGGER(f'Failed to read the succession conflicts: {e}')
            return 0

    def delete_succession(self, old_id: str) -> bool:
        try:
            return self._execute('DELETE FROM successions WHERE old_id = ?', (old_id,)).rowcount > 0
        except Exception as e:
            logger.LOGGER(f'Failed to delete the succession of {short_key(old_id)}: {e}')
            return False

    # The index of the texts of the catalogue (#803). The rules are in
    # ``src/utils/descriptor_block_index.py``.

    def get_descriptor_blocks(self) -> List[tuple]:
        """Each row of the index: block id, path, offset, length, size and time of change."""
        return [tuple(row) for row in self._execute(
            "SELECT block_id, path, offset, length, size, mtime_ns FROM descriptor_block")]

    def replace_descriptor_blocks(self, rows: Sequence[tuple]) -> None:
        """Write ``rows`` in place of the rows of the index."""
        def work(cursor):
            cursor.execute("DELETE FROM descriptor_block")
            cursor.executemany("INSERT INTO descriptor_block "
                               "(block_id, path, offset, length, size, mtime_ns) "
                               "VALUES (?, ?, ?, ?, ?, ?)", rows)
        self._transaction(work)

    # Descriptor claims (#758). These methods only read and write rows. The rules
    # (trust, refusal of a merge, removal of a claim without source) are in
    # ``src/utils/descriptor_claims.py``.

    _CLAIM_COLUMNS = "remote_id, local_id, kind, trust, reputation, updated_at"

    def insert_descriptor_claim(self, remote_id: str, local_id: str, kind: str,
                                trust: str, reputation: Optional[float] = None) -> bool:
        """Add one claim. Keep the row if it exists. ``False`` if the write fails, for
        example because ``kind`` or ``trust`` is not allowed."""
        try:
            self._execute(
                "INSERT OR IGNORE INTO descriptor_claim "
                "(remote_id, local_id, kind, trust, reputation) VALUES (?, ?, ?, ?, ?)",
                (remote_id, local_id, kind, trust,
                 None if reputation is None else float(reputation)))
            return True
        except Exception as e:
            logger.LOGGER(f'Failed to store a descriptor claim: {e}')
            return False

    def update_descriptor_claim(self, remote_id: str, local_id: str, kind: str,
                                trust: str, reputation: Optional[float] = None) -> bool:
        """Set ``trust`` of a claim and set ``updated_at`` to now. ``reputation`` changes
        only if it is not ``None``."""
        try:
            self._execute(
                "UPDATE descriptor_claim SET trust = ?, reputation = COALESCE(?, reputation), "
                "updated_at = CURRENT_TIMESTAMP "
                "WHERE remote_id = ? AND local_id = ? AND kind = ?",
                (trust, None if reputation is None else float(reputation),
                 remote_id, local_id, kind))
            return True
        except Exception as e:
            logger.LOGGER(f'Failed to update a descriptor claim: {e}')
            return False

    def put_descriptor_claim_source(self, remote_id: str, local_id: str, kind: str,
                                    source: str, note: Optional[str] = None) -> bool:
        """Add one source of a claim, or replace the source with the same name."""
        try:
            self._execute(
                "INSERT OR REPLACE INTO descriptor_claim_source "
                "(remote_id, local_id, kind, source, note) VALUES (?, ?, ?, ?, ?)",
                (remote_id, local_id, kind, source, note))
            return True
        except Exception as e:
            logger.LOGGER(f'Failed to store a source of a descriptor claim: {e}')
            return False

    def put_descriptor_claim_basis(self, claim: tuple, pair: tuple) -> bool:
        """Add one basis row: the claim ``claim`` needs the claim ``pair``. Each side is
        ``(remote_id, local_id, kind)``. Keep the row if it exists."""
        try:
            self._execute(
                "INSERT OR IGNORE INTO descriptor_claim_basis "
                "(claim_remote_id, claim_local_id, claim_kind, "
                "pair_remote_id, pair_local_id, pair_kind) VALUES (?, ?, ?, ?, ?, ?)",
                tuple(claim) + tuple(pair))
            return True
        except Exception as e:
            logger.LOGGER(f'Failed to store a basis of a descriptor claim: {e}')
            return False

    def delete_descriptor_claim_source(self, remote_id: str, local_id: str, kind: str,
                                       source: str) -> int:
        """Remove one source. Give the number of rows removed (``0`` on a failure)."""
        try:
            return self._execute(
                "DELETE FROM descriptor_claim_source "
                "WHERE remote_id = ? AND local_id = ? AND kind = ? AND source = ?",
                (remote_id, local_id, kind, source)).rowcount
        except Exception as e:
            logger.LOGGER(f'Failed to remove a source of a descriptor claim: {e}')
            return 0

    def delete_descriptor_claim(self, remote_id: str, local_id: str, kind: str) -> bool:
        """Remove a claim with its sources and its own basis rows, in one transaction.
        The claims that need it are not removed here."""
        key = (remote_id, local_id, kind)
        try:
            self._execute2([
                ("DELETE FROM descriptor_claim_source "
                 "WHERE remote_id = ? AND local_id = ? AND kind = ?", key),
                ("DELETE FROM descriptor_claim_basis "
                 "WHERE claim_remote_id = ? AND claim_local_id = ? AND claim_kind = ?", key),
                ("DELETE FROM descriptor_claim "
                 "WHERE remote_id = ? AND local_id = ? AND kind = ?", key),
            ])
            return True
        except Exception as e:
            logger.LOGGER(f'Failed to remove a descriptor claim: {e}')
            return False

    def delete_descriptor_claim_basis(self, remote_id: str, local_id: str, kind: str) -> bool:
        """Remove the basis rows of one claim. The claim and its sources stay."""
        try:
            self._execute(
                "DELETE FROM descriptor_claim_basis "
                "WHERE claim_remote_id = ? AND claim_local_id = ? AND claim_kind = ?",
                (remote_id, local_id, kind))
            return True
        except Exception as e:
            logger.LOGGER(f'Failed to remove the basis of a descriptor claim: {e}')
            return False

    def get_descriptor_claims_needing(self, remote_id: str, local_id: str,
                                      kind: str) -> List[dict]:
        """The claims that have the claim in their basis. ``[]`` when the table cannot be
        read."""
        try:
            rows = self._execute(
                "SELECT DISTINCT claim_remote_id AS remote_id, claim_local_id AS local_id, "
                "claim_kind AS kind FROM descriptor_claim_basis "
                "WHERE pair_remote_id = ? AND pair_local_id = ? AND pair_kind = ? "
                "ORDER BY claim_remote_id, claim_local_id, claim_kind",
                (remote_id, local_id, kind)).fetchall()
        except Exception as e:
            logger.LOGGER(f'Failed to read the claims that need a claim: {e}')
            return []
        return [dict(row) for row in rows]

    def get_descriptor_claim(self, remote_id: str, local_id: str, kind: str) -> Optional[dict]:
        """One claim, or ``None`` if it does not exist or the table cannot be read."""
        try:
            row = self._execute(
                f"SELECT {self._CLAIM_COLUMNS} FROM descriptor_claim "
                "WHERE remote_id = ? AND local_id = ? AND kind = ?",
                (remote_id, local_id, kind)).fetchone()
        except Exception as e:
            logger.LOGGER(f'Failed to read a descriptor claim: {e}')
            return None
        return None if row is None else dict(row)

    def get_descriptor_claims_by_remote(self, remote_id: str) -> List[dict]:
        """The claims of one remote id. ``[]`` when the table cannot be read."""
        try:
            rows = self._execute(
                f"SELECT {self._CLAIM_COLUMNS} FROM descriptor_claim WHERE remote_id = ? "
                "ORDER BY local_id, kind", (remote_id,)).fetchall()
        except Exception as e:
            logger.LOGGER(f'Failed to read the claims of a remote descriptor: {e}')
            return []
        return [dict(row) for row in rows]

    def get_descriptor_claim_sources(self, remote_id: str, local_id: str,
                                     kind: str) -> List[dict]:
        """The sources of one claim. ``[]`` when the table cannot be read."""
        try:
            rows = self._execute(
                "SELECT remote_id, local_id, kind, source, note, created_at "
                "FROM descriptor_claim_source "
                "WHERE remote_id = ? AND local_id = ? AND kind = ? ORDER BY source",
                (remote_id, local_id, kind)).fetchall()
        except Exception as e:
            logger.LOGGER(f'Failed to read the sources of a descriptor claim: {e}')
            return []
        return [dict(row) for row in rows]

    def list_descriptor_claims(self) -> List[dict]:
        """Every claim. ``[]`` when the table cannot be read."""
        return self._list_descriptor_table(
            f"SELECT {self._CLAIM_COLUMNS} FROM descriptor_claim "
            "ORDER BY remote_id, local_id, kind")

    def list_descriptor_claim_basis(self) -> List[dict]:
        """Every basis row. ``[]`` when the table cannot be read."""
        return self._list_descriptor_table(
            "SELECT claim_remote_id, claim_local_id, claim_kind, "
            "pair_remote_id, pair_local_id, pair_kind FROM descriptor_claim_basis "
            "ORDER BY claim_remote_id, claim_local_id, claim_kind, "
            "pair_remote_id, pair_local_id, pair_kind")

    def list_descriptor_claim_sources(self) -> List[dict]:
        """Every source of every claim. ``[]`` when the table cannot be read."""
        return self._list_descriptor_table(
            "SELECT remote_id, local_id, kind, source, note, created_at "
            "FROM descriptor_claim_source ORDER BY remote_id, local_id, kind, source")

    def _list_descriptor_table(self, query: str) -> List[dict]:
        try:
            return [dict(row) for row in self._execute(query).fetchall()]
        except Exception as e:
            logger.LOGGER(f'Failed to read the descriptor claims: {e}')
            return []

    def set_delegated_signed_start(self, token: str, quote_columns: Mapping,
                                   start_statement: bytes) -> None:
        """Keep the quote that the peer signed in the ``start`` movement of the child, and
        the page that holds it (#652). ``quote_columns`` are the terms that the child is
        checked against: the caller makes them the stricter of the signed quote and the
        offer (``delegate_execution.stricter_quote``)."""
        columns = {key: quote_columns.get(key) for key in (
            "quote_init_maintenance_cost", "quote_max_maintenance_cost",
            "quote_maintenance_seconds_loop", "quote_price_bounded",
            "quote_price_volatility", "quote_volatility_period_seconds",
            "quote_on_close", "quote_closes_at", "quote_launch_ts",
            "peer_base_mem_limit", "peer_base_disk_space", "peer_base_cpu_period",
            "peer_base_cpu_quota")}
        for key in ("quote_init_maintenance_cost", "quote_max_maintenance_cost"):
            columns[key] = _mu_text(columns[key])
        if columns["quote_price_bounded"] is not None:
            columns["quote_price_bounded"] = int(bool(columns["quote_price_bounded"]))
        # A start shape that the peer did not sign keeps the one read from its metrics.
        columns = {key: value for key, value in columns.items()
                   if value is not None or not key.startswith("peer_base_")}
        assignments = ", ".join(f"{key} = ?" for key in columns)
        self._execute(
            f'UPDATE delegated_instances SET {assignments}, start_statement = ? '
            'WHERE token_delegation = ?',
            tuple(columns.values()) + (_compact_page(start_statement), token))

    def descriptor_references(self) -> set:
        """Each descriptor of the store that a row names (#777). Raises if a table or a row
        cannot be read: the caller then removes nothing."""
        used = set()
        for table, column in SIGNED_COLUMNS:
            rows = self._execute(
                f'SELECT {column} FROM {table} WHERE {column} IS NOT NULL').fetchall()
            for row in rows:
                value = row[0]
                if isinstance(value, str):  # The hexadecimal of a chat signature.
                    try:
                        value = bytes.fromhex(value)
                    except ValueError:
                        continue
                try:
                    used |= descriptor_store.references_in(
                        value, _stored_class(table, column, value))
                except descriptor_store.DescriptorStoreError as e:
                    # A chat signature is the text of a peer (``_compact_hex``): it can be
                    # other bytes, and these name nothing if they have no stub.
                    if table != "chat_messages" or descriptor_store.has_stub(value):
                        raise descriptor_store.DescriptorStoreError(
                            f"a row of {table}.{column} cannot be read: {e}") from e
        return used

    def set_delegated_statement_raw(self, token: str, statement: bytes) -> None:
        """Keep the last page that set the mark of the child (#652)."""
        self._execute('UPDATE delegated_instances SET peer_statement_raw = ? '
                      'WHERE token_delegation = ?', (_compact_page(statement), token))

    def delegated_signed_pages(self, token: str) -> Tuple[Optional[bytes], Optional[bytes]]:
        """``(start_statement, peer_statement_raw)`` of the child, None where none."""
        row = self._execute(
            'SELECT start_statement, peer_statement_raw FROM delegated_instances '
            'WHERE token_delegation = ?', (token,)).fetchone()
        if row is None:
            return None, None
        return _expand_page(row['start_statement']), _expand_page(row['peer_statement_raw'])

    def set_descendant_head_statement(self, peer_id: str, instance_ref: str,
                                      statement: bytes) -> None:
        """Keep the last page of a descendant that gave its kept head (#652)."""
        self._execute('UPDATE descendant_peers SET head_statement = ? '
                      'WHERE peer_id = ? AND instance_ref = ?',
                      (_compact_page(statement), peer_id, instance_ref))

    def descendant_head_statement(self, peer_id: str, instance_ref: str) -> Optional[bytes]:
        row = self._execute('SELECT head_statement FROM descendant_peers '
                            'WHERE peer_id = ? AND instance_ref = ?',
                            (peer_id, instance_ref)).fetchone()
        return None if row is None else _expand_page(row['head_statement'])

    def replace_onchain_opinions(self, ledger: str, subject_id: str,
                                 rows: List[Tuple[str, float, int, float]]) -> bool:
        """Set what ``ledger`` says about ``subject_id`` to exactly ``rows``. Atomic.

        ``rows`` are ``(proof id, verdict, burned nanoERG, credibility)``, already netted
        per proof and already scored by the caller -- the indexer works the credibility
        out once per tick so that the balancer never does
        (:mod:`src.reputation_system.onchain_indexer`). Like the burn, it is a property of
        the proof and therefore repeated on every row that proof produces; stored rather
        than joined, so the reader takes one pass over one table.

        Replace rather than upsert, because an opinion can be *withdrawn*:
        revising a reputation box spends it and writes a new one, so a proof that pulled
        its stake back leaves no row behind to update, and an upsert would keep crediting
        a peer for a vouch that no longer exists on the chain.

        One transaction for the delete and the inserts, so a reader between the two never
        sees a subject with half its standing -- the balancer takes one pass over the
        whole table and would otherwise silently rank that peer as though the network had
        withdrawn its opinion.

        Returns whether the write succeeded. A failure leaves the previous rows in place:
        the chain said something last hour, and a database error is not the network
        changing its mind.
        """
        statements: List[Tuple[str, tuple]] = [(
            "DELETE FROM onchain_opinions WHERE ledger = ? AND subject_id = ?",
            (ledger, subject_id),
        )]
        for proof_id, verdict, burned_nanoerg, credibility in rows:
            statements.append((
                "INSERT INTO onchain_opinions "
                "(ledger, subject_id, proof_id, verdict, burned_nanoerg, credibility) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (ledger, subject_id, str(proof_id), float(verdict), int(burned_nanoerg),
                 float(credibility)),
            ))
        try:
            self._execute2(statements)
            return True
        except Exception as e:
            logger.LOGGER(
                f'Failed to store the on-chain opinions about {subject_id}: {e}'
            )
            return False

    def get_onchain_opinions(self, subject_id: Optional[str] = None) -> List[dict]:
        """On-chain opinions, as the balancer's on-chain term reads them.

        With no ``subject_id``, every row, so one pass builds the whole candidate set for
        a routing decision -- the same shape and the same reason as ``get_donations``.
        Each row carries the ``credibility`` its publisher earned on the last tick, so
        scoring a candidate is one sum over rows already read and nothing else.

        An empty list on a read failure, never an exception. The term this feeds must
        score every candidate zero rather than some of them, and a routing decision has
        to complete (issues #352, #353).
        """
        query = ("SELECT ledger, subject_id, proof_id, verdict, burned_nanoerg, "
                 "credibility FROM onchain_opinions WHERE ledger NOT LIKE ?")
        params: tuple = ("%" + ONCHAIN_CLAIMS_SUFFIX,)
        if subject_id is not None:
            query += " AND subject_id = ?"
            params += (subject_id,)
        try:
            rows = self._execute(query, params).fetchall()
        except Exception as e:
            logger.LOGGER(f'Failed to read the on-chain opinions: {e}')
            return []
        return [dict(row) for row in rows]

    def replace_onchain_claim_opinions(self, ledger: str,
                                       rows: List[Tuple[str, str, float, int, float]]) -> bool:
        """Set what ``ledger`` says about pairs of descriptor ids (#758) to exactly ``rows``.

        ``rows`` are ``(claim key, proof id, verdict, burned nanoERG, credibility)``. The
        claim key is ``<type>|<first id>,<second id>``. The rows go in ``onchain_opinions``
        under the tag ``<ledger>:claims``, so the standing of a peer never reads them. The
        write replaces all the rows of the tag, because a withdrawn claim leaves no row to
        update. One transaction. Returns whether it succeeded. A failure leaves the previous
        rows in place.
        """
        tag = ledger + ONCHAIN_CLAIMS_SUFFIX
        statements: List[Tuple[str, tuple]] = [(
            "DELETE FROM onchain_opinions WHERE ledger = ?", (tag,),
        )]
        for key, proof_id, verdict, burned_nanoerg, credibility in rows:
            statements.append((
                "INSERT INTO onchain_opinions "
                "(ledger, subject_id, proof_id, verdict, burned_nanoerg, credibility) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (tag, str(key), str(proof_id), float(verdict), int(burned_nanoerg),
                 float(credibility)),
            ))
        try:
            self._execute2(statements)
            return True
        except Exception as e:
            logger.LOGGER(f'Failed to store the on-chain claim opinions: {e}')
            return False

    def get_onchain_claim_opinions(self) -> List[dict]:
        """The on-chain opinions about pairs of descriptor ids. ``subject_id`` is the claim
        key. An empty list on a read failure, never an exception."""
        try:
            rows = self._execute(
                "SELECT ledger, subject_id, proof_id, verdict, burned_nanoerg, credibility "
                "FROM onchain_opinions WHERE ledger LIKE ?",
                ("%" + ONCHAIN_CLAIMS_SUFFIX,),
            ).fetchall()
        except Exception as e:
            logger.LOGGER(f'Failed to read the on-chain claim opinions: {e}')
            return []
        return [dict(row) for row in rows]

    def get_donation_payments(self, limit: int = 20) -> List[dict]:
        """Donations this node has paid out, newest first."""
        return self._payments_where("purpose = ?", (PAYMENT_PURPOSE_DONATION,), limit)

    def _payments_where(self, clause: str, params: tuple, limit: int) -> List[dict]:
        """Newest first, capped. Shared by the peer and client readers.

        ``token_id`` is in the projection because ``amount_mu`` is deliberately
        ledger-neutral: without the asset, two rows of one tick paying two assets on one
        contract are indistinguishable, and a figure in MU cannot say what money moved.
        """
        try:
            result = self._execute(f'''
                SELECT id, tx_id, direction, status, peer_id, account_id, deposit_token,
                       ledger, contract_hash, token_id, address, amount_mu, purpose,
                       created_at
                FROM payments WHERE {clause} ORDER BY created_at DESC, id DESC LIMIT ?
            ''', params + (int(limit),))
            return [dict(row) for row in result.fetchall()]
        except Exception as e:
            logger.LOGGER(f'Failed to read payments: {e}')
            return []

    def get_payments_for_peer(self, peer_id: str, limit: int = 20) -> List[dict]:
        """Every payment we made to ``peer_id``, newest first."""
        return self._payments_where("peer_id = ?", (peer_id,), limit)

    def get_payments_from_client(self, client_id: str, limit: int = 20) -> List[dict]:
        """Every deposit ``client_id`` paid us (its account_id in the row), newest first, accepted or not."""
        return self._payments_where("account_id = ?", (client_id,), limit)

    def get_payments_by_tx_ids(self, tx_ids: List[str]) -> dict:
        """Map ``tx_id`` -> payment row, for the ids given.

        `tx_history` reads the chain and needs the counterparty, which the chain does
        not know: an address is not a peer id. This is the join back.
        """
        ids = [tx_id for tx_id in tx_ids if tx_id]
        if not ids:
            return {}
        placeholders = ','.join('?' * len(ids))
        try:
            result = self._execute(f'''
                SELECT id, tx_id, direction, status, peer_id, account_id, deposit_token,
                       ledger, contract_hash, token_id, address, amount_mu, created_at
                FROM payments WHERE tx_id IN ({placeholders})
            ''', tuple(ids))
            return {row['tx_id']: dict(row) for row in result.fetchall()}
        except Exception as e:
            logger.LOGGER(f'Failed to look up payments by transaction id: {e}')
            return {}

    def get_deposit_tokens(self, status: Optional[str] = None) -> List[dict]:
        """
        Fetches all deposit tokens from the database, optionally filtering by status.

        Args:
            status (Optional[str]): The status to filter deposit tokens by (pending, payed, rejected).

        Returns:
            List[dict]: A list of dictionaries containing deposit token details.
        """
        query = "SELECT id, account_id, status FROM deposit_tokens"
        params = []

        if status:
            if status not in ('pending', 'payed', 'rejected'):
                raise ValueError("Invalid status. Status must be one of: 'pending', 'payed', 'rejected'.")
            query += " WHERE status = ?"
            params.append(status)

        result = self._execute(query, tuple(params))
        tokens = [{'id': row['id'], 'account_id': row['account_id'], 'status': row['status']} for row in result.fetchall()]

        return tokens

    def expire_pending_deposit_tokens(self, ttl_seconds: int) -> int:
        """Reject deposit tokens left 'pending' for longer than ``ttl_seconds``.

        A token only leaves 'pending' when the client calls ``Payable``
        (``validate_payment_process``); one that is never paid would otherwise stay
        pending forever, and the cold-wallet sweep waits on pending tokens before it
        may spend the wallet's boxes. Returns how many were expired.

        ``created_at`` defaults to CURRENT_TIMESTAMP, and both sides are UTC
        ('YYYY-MM-DD HH:MM:SS'), so the string comparison is a chronological one. A
        payment that lands after its token expired is refused, so the TTL is sized
        well above what a payment actually takes.
        """
        result = self._execute('''
            UPDATE deposit_tokens SET status = 'rejected'
            WHERE status = 'pending' AND created_at <= datetime('now', ?)
        ''', (f'-{int(ttl_seconds)} seconds',))

        return result.rowcount

    def account_id_from_deposit_token(self, token_id: str) -> str:
        """
        Retrieves the account id (a client_id or an instance token) that a deposit token pays into.

        Args:
            token_id (str): The ID of the deposit token.

        Returns:
            str: The account id of the deposit token.

        Raises:
            ValueError: If the deposit token ID does not exist.
        """
        query = "SELECT account_id FROM deposit_tokens WHERE id = ?"
        result = self._execute(query, (token_id,))

        row = result.fetchone()
        if row is None:
            raise ValueError(f"Deposit token with ID '{token_id}' does not exist.")

        return row['account_id']

    def update_deposit_token(self, token_id: str, status: Optional[str] = None):
        """
        Updates the status of a deposit token in the database.

        Args:
            token_id (str): The ID of the deposit token to update.
            status (Optional[str]): The new status of the deposit token (if provided).
        """
        if status and status not in ('pending', 'payed', 'rejected'):
            raise ValueError("Invalid status. Status must be one of: 'pending', 'payed', 'rejected'.")

        updates = []
        params = []

        if status is not None:
            updates.append("status = ?")
            params.append(status)

        if not updates:
            raise ValueError("No values to update.")

        params.append(token_id)
        # Only a pending token moves: a payed one must not be rejected, nor a rejected
        # one payed, by a late write from another call.
        query = f"UPDATE deposit_tokens SET {', '.join(updates)} WHERE id = ? AND status = 'pending'"
        self._execute(query, tuple(params))

    def deposit_token_exists(self, token_id: str, status: Optional[str] = None) -> bool:
        """
        Checks if a deposit token exists in the database, optionally filtering by status.

        Args:
            token_id (str): The ID of the deposit token to check.
            status (Optional[str]): The status to filter by (pending, payed, rejected). If None, the status is not considered.

        Returns:
            bool: True if the deposit token exists with the given status (if provided), False otherwise.
        """
        query = "SELECT 1 FROM deposit_tokens WHERE id = ?"
        params = [token_id]

        if status:
            if status not in ('pending', 'payed', 'rejected'):
                raise ValueError("Invalid status. Status must be one of: 'pending', 'payed', 'rejected'.")
            query += " AND status = ?"
            params.append(status)

        query += " LIMIT 1"
        result = self._execute(query, tuple(params))

        return result.fetchone() is not None

    def delete_deposit_token(self, token_id: str):
        """
        Deletes a deposit token from the database.

        Args:
            token_id (str): The ID of the deposit token to delete.
        """
        self._execute('''
            DELETE FROM deposit_tokens WHERE id = ?
        ''', (token_id,))

    def insert_energy_sample(
        self,
        energy_joules: float,
        watts: float,
        price_per_kwh: float,
        currency: str,
        backend: str,
        is_floor: bool,
    ) -> None:
        """Persist one interval's energy and the tariff then in effect.

        Cost is not stored: it is ``energy_joules / 3.6e6 * price_per_kwh`` on
        read, so a later tariff change does not rewrite history.
        """
        self._execute(
            """
            INSERT INTO energy_consumption
            (timestamp, energy_joules, watts, price_per_kwh, currency, backend, is_floor)
            VALUES (CURRENT_TIMESTAMP, ?, ?, ?, ?, ?, ?)
            """,
            (
                float(energy_joules),
                float(watts),
                float(price_per_kwh),
                str(currency or ""),
                str(backend or ""),
                1 if is_floor else 0,
            ),
        )

    def replace_instance_energy(self, rows: Dict[str, Tuple[float, float]]) -> None:
        """Replace the latest per-instance watt/share picture.

        ``rows`` maps instance id to ``(watts, share_of_node)``. Instances not in
        ``rows`` are dropped so a stopped guest cannot keep a stale share. Same
        shape as ``instance_consumption``: one hot row, not a time series.
        """
        seen = []
        for instance_id, (watts, share) in rows.items():
            if not instance_id:
                continue
            seen.append(instance_id)
            self._execute(
                """
                INSERT INTO instance_energy
                    (instance_id, watts, share, sample_count, last_refresh)
                VALUES (?, ?, ?, 1, CURRENT_TIMESTAMP)
                ON CONFLICT(instance_id) DO UPDATE SET
                    watts = excluded.watts,
                    share = excluded.share,
                    sample_count = instance_energy.sample_count + 1,
                    last_refresh = excluded.last_refresh
                """,
                (instance_id, float(watts), float(share)),
            )
        if seen:
            placeholders = ",".join("?" * len(seen))
            self._execute(
                f"DELETE FROM instance_energy WHERE instance_id NOT IN ({placeholders})",
                tuple(seen),
            )
        else:
            self._execute("DELETE FROM instance_energy")

    def prune_energy_consumption(self, keep_days: int) -> None:
        """Drop samples older than ``keep_days``, so this table has a ceiling.

        Sampled every ``energy.SAMPLE_INTERVAL_SECONDS`` (60s by default) with no
        rollup, unlike ``demand_history``'s one row per hour: left unpruned this is
        1,440 rows a day forever. Called from the energy tick itself (see
        ``src/manager/energy/monitor.py``), the same way ``demand_history`` prunes
        itself on its own rollover rather than needing a scheduler of its own.
        """
        self._execute(
            "DELETE FROM energy_consumption WHERE timestamp < datetime('now', ?)",
            (f"-{max(1, int(keep_days))} days",),
        )

def is_peer_available(peer_id: str, min_slots_open: int = 1) -> bool:
    # Slot concept here refers to the number of urls. Slot should be renamed on all the code because is incorrectly used.
    """
    Checks if a peer is available based on the number of open slots.

    Args:
        peer_id (str): The ID of the peer.
        min_slots_open (int): Minimum number of open slots required.

    Returns:
        bool: True if the peer is available, False otherwise.
    """
    SQLConnection().peer_exists(peer_id=peer_id)
    try:
        if min_slots_open == 1:
            # Short-circuit on the first reachable address. Materialising the whole
            # list would probe every address the peer ever announced, each up to the
            # 1s is_open timeout, just to answer "is at least one open?".
            return next(generate_uris_by_peer_id(peer_id), None) is not None
        return len(list(generate_uris_by_peer_id(peer_id))) >= min_slots_open
    except Exception:
        return False
