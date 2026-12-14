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


# The line of a formal that lists the keys of the ``Payment.xattrs`` that a payer sends
# (``payment.payer_xattr.keys=key, key``). A formal without the line lists none.
PAYER_XATTR_KEYS_LINE = "payment.payer_xattr.keys"


def payer_xattr_keys(protocol) -> frozenset:
    """The keys of ``Payment.xattrs`` that the formal of ``protocol`` defines.

    Empty when the formal has no ``payment.payer_xattr.keys`` line: the protocols that
    exist before this line list none, so a payment of them with a key is refused.
    """
    prefix = (PAYER_XATTR_KEYS_LINE + "=").encode("utf-8")
    for line in formal_lines(protocol_id(protocol)):
        if line.startswith(prefix):
            text = line[len(prefix):].decode("utf-8")
            return frozenset(key.strip() for key in text.split(",") if key.strip())
    return frozenset()


def unknown_payer_xattrs(protocol, xattrs) -> list:
    """The keys of ``xattrs`` that the formal of ``protocol`` does not define."""
    known = payer_xattr_keys(protocol)
    return sorted({entry.key for entry in xattrs} - known)


def protocol_hash(protocol) -> Optional[str]:
    """The ``contract_hash`` of ``protocol``, or None when it has no formal."""
    identity = protocol_id(protocol)
    return sha3_256(identity).hexdigest() if identity else None


def same_payment_protocol(a, b) -> bool:
    """Whether two payment protocols are the same: the same ``protocol_id``, not empty."""
    identity = protocol_id(a)
    return bool(identity) and identity == protocol_id(b)
