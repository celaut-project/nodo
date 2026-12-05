"""The identity of a payment protocol: the bytes of its ``formal``, and nothing else (#671).

A payment contract carries a ``Contract.Protocol`` (tags, prose, formal). The formal
defines the keys of ``xattrs`` and the way to pay. Two payment protocols are the same
only if their formal fields have the same bytes. ``tags`` help a reader. ``prose`` never
decides.

Values that the payee selects (for example the number of confirmations, #626) are
not lines of the formal. They are ``xattrs`` of the contract, and the formal names
their keys. The hash of a contract (``contract_hash``) is the SHA3-256 of the formal.

This module imports nothing from the node, so the database and the contracts can use it.
"""
from hashlib import sha3_256
from typing import Optional

def formal_lines(formal: bytes):
    return bytes(formal).split(b"\n")


def protocol_id(protocol) -> bytes:
    """What identifies ``protocol``: the bytes of its formal.

    Empty when the protocol is missing or has no formal. A node does not use such a
    contract.
    """
    formal = bytes(getattr(protocol, "formal", b"") or b"")
    return formal


def contract_protocol_id(contract) -> bytes:
    """``protocol_id`` of the protocol of a ``Contract``, or empty if it has none."""
    if not contract.HasField("protocol"):
        return b""
    return protocol_id(contract.protocol)


def protocol_hash(protocol) -> Optional[str]:
    """The ``contract_hash`` of ``protocol``, or None when it has no formal."""
    identity = protocol_id(protocol)
    return sha3_256(identity).hexdigest() if identity else None


def same_payment_protocol(a, b) -> bool:
    """Whether two payment protocols are the same: the same ``protocol_id``, not empty."""
    identity = protocol_id(a)
    return bool(identity) and identity == protocol_id(b)
