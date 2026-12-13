"""The identity of a payment protocol: its ``formal``, compared by structure (#671).

A payment contract carries a ``Contract.Protocol`` (tags, prose, formal). The formal
defines the keys of ``xattrs`` and the way to pay. Two payment protocols are the same
only if their formals are equal by structure (``descriptor_file.equal``). ``tags`` help a
reader. ``prose`` never decides.

Values that the payee selects (for example the number of confirmations, #626) are
not lines of the formal. They are ``xattrs`` of the contract, and the formal names
their keys. The ``contract_hash`` is the SHA3-256 of the local hash of the formal
(``descriptor_file.local_hash``). It is a key of this node's database. It is not on the wire.

A ``bibliography`` argument is the bibliography of the artifact that holds the protocol.
``None`` says that the protocol is in catalog form (this node built it).

This module imports nothing from the node, so the database and the contracts can use it.
"""
from hashlib import sha3_256
from typing import Optional

from src.utils import descriptor_file
from src.utils.formal_parts import FormalPartsError


def protocol_id(protocol, bibliography=None) -> bytes:
    """What identifies ``protocol`` in this node: the local hash of its formal.

    Empty when the protocol is missing, has no formal, or its bibliography breaks a rule.
    A node does not use such a contract. Two equal protocols give the same id.
    """
    if protocol is None or not len(getattr(protocol, "formal", ())):
        return b""
    try:
        return descriptor_file.local_hash(protocol, bibliography).encode("ascii")
    except FormalPartsError:
        return b""


def contract_protocol_id(contract, bibliography=None) -> bytes:
    """``protocol_id`` of the protocol of a ``Contract``, or empty if it has none."""
    if not contract.HasField("protocol"):
        return b""
    return protocol_id(contract.protocol, bibliography)


def protocol_hash(protocol, bibliography=None) -> Optional[str]:
    """The ``contract_hash`` of ``protocol``, or None when it has no formal."""
    identity = protocol_id(protocol, bibliography)
    return sha3_256(identity).hexdigest() if identity else None


def same_payment_protocol(a, b, a_bibliography=None, b_bibliography=None) -> bool:
    """Whether two payment protocols are equal by structure. Both need a formal."""
    if not len(a.formal) or not len(b.formal):
        return False
    try:
        return descriptor_file.equal(a, a_bibliography, b, b_bibliography)
    except FormalPartsError:
        return False
