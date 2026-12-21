"""A succession: two keys state that one identity is replaced by another (#730).

The statement is ``celaut.succession.SuccessionStatement`` (``contract/extensions/succession.proto``).
The old key and the new key each sign it in a ``Signed``, and each signature names its own
scheme. A ``Succession`` holds the two ``Signed``.

This module checks and builds a succession. It reads no database and applies nothing: what a
reader does with a succession that verifies is its own decision (``src/reputation_system/successions.py``).
A succession proves that the two keys agree. It does not prove that the old key is not in the
hands of somebody else, and it does not move any reputation.

The checks, in this order, each with its own reason:

* both ``Signed`` are there, and the whole message is not over the size that the reader allows;
* each ``Signed`` verifies, and its context is the schema of the statement
  (:func:`signed.open_signed`), so a signature of one key does not stand for the other;
* the two statements are the same bytes, so the two keys signed one thing and not two;
* the signer of the first is ``old_id`` and the signer of the second is ``new_id``;
* ``old_id`` and ``new_id`` are keys of a scheme that this node knows, and they are not equal.
"""
from __future__ import annotations

from typing import NamedTuple, Optional

from protos import celaut_pb2 as celaut
from protos import succession_pb2
from src.identity import schemes, signed
from src.identity.node_identity import normalize_public_key_hex

STATEMENT = succession_pb2.SuccessionStatement


class Opened(NamedTuple):
    """A succession that verifies. The ids are the lowercase hexadecimal of the keys (the
    ``peer_id`` of each identity)."""
    old_id: str
    new_id: str
    sequence: int
    not_before: int


def statement(old_id: bytes, new_id: bytes, sequence: int = 1,
              not_before: int = 0) -> succession_pb2.SuccessionStatement:
    """The statement that the two keys sign."""
    return STATEMENT(old_id=bytes(old_id), new_id=bytes(new_id), sequence=int(sequence),
                     not_before=int(not_before))


def make(old_private_key, new_private_key, sequence: int = 1,
         not_before: int = 0) -> succession_pb2.Succession:
    """A succession signed by both keys (private keys of the library, as :func:`signed.wrap_with`
    takes them). Raises ``ValueError`` if a key is of no scheme that this node knows, or if the
    two keys are one."""
    old_id = signed.public_bytes(old_private_key)
    new_id = signed.public_bytes(new_private_key)
    if old_id == new_id:
        raise ValueError("A succession needs two different keys.")
    content = statement(old_id, new_id, sequence, not_before)
    return succession_pb2.Succession(
        by_old=signed.wrap_with(content, old_private_key),
        by_new=signed.wrap_with(content, new_private_key),
    )


def _body_content(envelope: celaut.Signed) -> Optional[bytes]:
    try:
        return bytes(celaut.Signed.Body.FromString(envelope.body).content)
    except Exception:
        return None


def check(succession: succession_pb2.Succession,
          max_bytes: Optional[int] = None) -> "tuple[Optional[Opened], Optional[str]]":
    """``(opened, None)`` if ``succession`` verifies, else ``(None, reason)``.

    ``max_bytes`` bounds the size of the message: a bibliography has no bound in the contract
    (REASON 2.9), so a reader sets its own. It is checked before any signature."""
    if not isinstance(succession, succession_pb2.Succession):
        return None, "not a succession"
    if not succession.HasField("by_old") or not succession.by_old.body:
        return None, "no signature of the old key"
    if not succession.HasField("by_new") or not succession.by_new.body:
        return None, "no signature of the new key"
    if max_bytes is not None and succession.ByteSize() > max_bytes:
        return None, "over the size that this node accepts"
    old = signed.open_signed(succession.by_old, STATEMENT)
    if old is None:
        return None, "the signature of the old key is not valid"
    new = signed.open_signed(succession.by_new, STATEMENT)
    if new is None:
        return None, "the signature of the new key is not valid"
    if _body_content(succession.by_old) != _body_content(succession.by_new):
        return None, "the two keys did not sign the same statement"
    content = old.content
    old_id = normalize_public_key_hex(bytes(content.old_id).hex())
    new_id = normalize_public_key_hex(bytes(content.new_id).hex())
    if not old_id or not new_id:
        return None, "an id is not a key of a scheme that this node knows"
    if old_id == new_id:
        return None, "the old key and the new key are one"
    if old.signer_hex != old_id:
        return None, "the signer of the first signature is not the old key"
    if new.signer_hex != new_id:
        return None, "the signer of the second signature is not the new key"
    return Opened(old_id, new_id, int(content.sequence), int(content.not_before)), None


def scheme_ids(opened: Opened) -> "tuple[str, str]":
    """The schemes of the old key and of the new key, by the size of each key."""
    def of(key_hex: str) -> str:
        scheme = schemes.of_public_key(bytes.fromhex(key_hex))
        return scheme.id if scheme else ""
    return of(opened.old_id), of(opened.new_id)
