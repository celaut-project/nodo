"""The record of the environment that an instance was launched with.

A network variable (``${VAR}`` in a network of the service) is public: the record has its
value in clear, whatever its name. For each other variable, the node does not keep the
value of a secret name. For a secret name that divides a share that the service exports
(``share_env``), it keeps a keyed digest of the value, so that it can tell whether a child
gives the same value. A reader of a share compares a value of a secret name with
``same_value``, and never takes a digest or the marker as the value.
"""
import hashlib
import hmac
import os
from functools import lru_cache

# Matched as substrings, so a name nobody has thought of yet is still caught.
_SECRET_ENV_MARKERS = ("MNEMONIC", "PASSWORD", "PASSPHRASE", "SECRET", "PRIVATE_KEY")

# What is stored for a secret value that the node does not compare. ``same_value`` does
# not accept it from a descendant.
REDACTED = "<redacted>"

_PERSONALISATION = b"nodo-env-record"


def is_secret(name: str) -> bool:
    upper = str(name).upper()
    return any(marker in upper for marker in _SECRET_ENV_MARKERS)


@lru_cache(maxsize=1)
def _process_key() -> bytes:
    return os.urandom(32)


def _key() -> bytes:
    """From the identity of the node, so a restart keeps the digests. A change of the
    identity changes the key, and an earlier digest matches nothing. With no identity,
    the key is of this process, so a restart does the same."""
    from src.identity.node_identity import get_identity_mnemonic
    mnemonic = get_identity_mnemonic()
    if not mnemonic:
        return _process_key()
    return hashlib.blake2b(
        mnemonic.encode("utf-8"), digest_size=32, person=_PERSONALISATION).digest()


def digest(name: str, value: bytes) -> str:
    material = str(name).encode("utf-8") + b"\0" + value
    return "<hmac:" + hmac.new(_key(), material, hashlib.sha256).hexdigest() + ">"


def same_value(name: str, recorded: str, value: bytes) -> bool:
    """True if ``value`` is the value that the node recorded as ``recorded``."""
    # A secret name in clear is a network variable, which is public.
    hidden = recorded == REDACTED or recorded.startswith("<hmac:")
    if not is_secret(name) or not hidden:
        return recorded.encode("utf-8") == value
    if value == REDACTED.encode("utf-8"):
        return False
    return hmac.compare_digest(recorded.encode("utf-8"), digest(name, value).encode("utf-8"))
