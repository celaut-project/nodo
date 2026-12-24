"""The signature of a balance statement (#570), with no database.

``balance_statement`` signs and reads statements on the wire. The hash and the check are
here, apart from it, so that a reader of signed evidence (``fault_proofs``, #652) can
check a statement of any node without the state of this node.

A statement goes on the wire in a ``Signed`` (``GetBalanceStatement``): the node signs the
exact bytes of its ``Signed.Body``, and a reader verifies those bytes as they came. The
hash of a movement is over the canonical encoding of the ``BalanceMovement``
(``ledger.message_hash``).
"""
import hashlib
import threading
from typing import Optional

from protos import celaut_pb2
from src.database import ledger
from src.identity import signed as signed_mod
from src.identity.node_identity import normalize_public_key_hex
from src.utils import byte_cache


def _hex(text: str) -> str:
    return text.encode("utf-8").hex()


def movement_hash(movement: celaut_pb2.BalanceMovement) -> str:
    """The hash of a movement of a statement (``BalanceMovement.prev_hash``)."""
    return ledger.message_hash(movement)


def _catalog_form(statement: celaut_pb2.BalanceStatement,
                  body: celaut_pb2.Signed.Body) -> Optional[celaut_pb2.BalanceStatement]:
    """``statement`` with the kind of each movement in catalog form (``ledger.to_catalog_form``),
    so that the code that reads the rows needs no bibliography. None if the bibliography of
    ``body`` breaks a rule."""
    try:
        return ledger.to_catalog_form(statement, list(body.bibliography))
    except (ValueError, IndexError):
        return None


def open_statement(signed: celaut_pb2.Signed,
                   peer_id: str) -> Optional[celaut_pb2.BalanceStatement]:
    """The ``BalanceStatement`` in ``signed``, if ``peer_id`` signed it. Else None."""
    if not isinstance(signed, celaut_pb2.Signed):
        return None
    opened = signed_mod.open_signed(signed, celaut_pb2.BalanceStatement)
    if opened is None or opened.signer_hex != normalize_public_key_hex(peer_id or ""):
        return None
    return _catalog_form(opened.content, opened.body)


def verify(signed: celaut_pb2.Signed, peer_id: str) -> bool:
    """Whether ``peer_id`` signed exactly this statement (a ``Signed`` BalanceStatement)."""
    return open_statement(signed, peer_id) is not None


# The ``Signed`` of each statement that this node read, by the digest of its content. A
# statement is the evidence of a fault only in the ``Signed`` that the peer gave
# (``FaultEvidence.evidence``), so a reader of a page finds it again here.
# The value is (signer, packed ``Signed``). Each signer has its share of the bytes.
_SIGNED_PAGES = byte_cache.ByteLRU(owner=lambda key, value: value[0])
_MAX_SIGNED_PAGES = 512
_SIGNED_PAGES_LOCK = threading.Lock()


def _page_key(statement) -> bytes:
    return hashlib.sha256(statement.SerializeToString(deterministic=True)).digest()


def remember(signed: celaut_pb2.Signed, statement: celaut_pb2.BalanceStatement) -> None:
    """Keep ``signed`` as the ``Signed`` of ``statement``."""
    key = _page_key(statement)
    value = (signed_mod.signer_hex(signed), byte_cache.pack(signed))
    with _SIGNED_PAGES_LOCK:
        _SIGNED_PAGES[key] = value
        _SIGNED_PAGES.move_to_end(key)
        _SIGNED_PAGES.trim(_MAX_SIGNED_PAGES, byte_cache.MAX_BYTES)


def signed_of(statement) -> Optional[celaut_pb2.Signed]:
    """The ``Signed`` that holds ``statement``: ``statement`` itself when it is a
    ``Signed``, the one that this node read (:func:`remember`), or None."""
    if statement is None:
        return None
    if isinstance(statement, celaut_pb2.Signed):
        return statement
    key = _page_key(statement)
    with _SIGNED_PAGES_LOCK:
        found = _SIGNED_PAGES.get(key)
    return None if found is None else byte_cache.unpack(found[1])


def content_of(statement) -> Optional[celaut_pb2.BalanceStatement]:
    """The ``BalanceStatement`` of a ``Signed`` (with no check of the signature), or
    ``statement`` itself when it is one."""
    if statement is None or isinstance(statement, celaut_pb2.BalanceStatement):
        return statement
    content = signed_mod.content(statement, celaut_pb2.BalanceStatement)
    if content is None:
        return None
    return _catalog_form(content, celaut_pb2.Signed.Body.FromString(statement.body))


def page_bytes(statement) -> bytes:
    """The bytes to keep of a page: its ``Signed`` when this node has it, else the
    statement."""
    signed = signed_of(statement)
    return (signed if signed is not None else statement).SerializeToString()


def parse_page(data: Optional[bytes]):
    """A kept page (:func:`page_bytes`) as a ``BalanceStatement``, its ``Signed``
    remembered. None when it does not parse."""
    if not data:
        return None
    try:
        signed = celaut_pb2.Signed.FromString(bytes(data))
        statement = content_of(signed) if signed.body else None
    except Exception:
        signed, statement = None, None
    if statement is not None:
        remember(signed, statement)
        return statement
    try:
        return celaut_pb2.BalanceStatement.FromString(bytes(data))
    except Exception:
        return None
