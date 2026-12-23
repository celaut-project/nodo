"""What the payee of the payment in progress declared (#626).

A payer pays through a peer's payment contract, and some values of that contract are the
payee's own choice: the payee states them as ``xattrs`` of the contract it announces
(``min_confirmations``).
The payment process knows which peer it pays; the contract that waits for the
transaction does not. This module carries the payee's declaration from one to the
other, for the duration of one payment, without a change to the contract interface
(``process_payment`` and the awaiters keep their signatures).
"""
from __future__ import annotations
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Optional

from protos import celaut_pb2

_payee_contract: ContextVar = ContextVar("payee_contract", default=None)


@contextmanager
def paying(contract: Optional[celaut_pb2.Contract]):
    """Make ``contract`` the payee's declaration while the block runs.

    ``None`` is allowed: a peer whose declaration is not known. A contract then uses its
    own values, as it did before #626.
    """
    token = _payee_contract.set(contract)
    try:
        yield
    finally:
        _payee_contract.reset(token)


def contract() -> Optional[celaut_pb2.Contract]:
    """The payment contract announced by the payee of the payment in progress, or None."""
    return _payee_contract.get()


def declared_contract(peer_id: str, ledger_tag: str, contract_hash: str,
                      connection=None) -> Optional[celaut_pb2.Contract]:
    """The contract ``contract_hash`` on ``ledger_tag`` that ``peer_id`` announced.

    ``ledger_tag`` is the local name of a ledger of this node. The contract is on it only if
    its ledger has an equal formal (``ledger_descriptors.same_payment_ledger``).

    Read from the peer's last stored announcement (``peer.advertisement``), which is
    the message exactly as it arrived and is refreshed on every update of the peer. None
    when there is no announcement or no such contract in it. Never raises: a payment
    must not fail because this cannot be read.
    """
    from src.database.sql_connection import SQLConnection
    from src.utils.ledger_descriptors import payment_ledger, same_payment_ledger
    from src.utils.payment_protocol import protocol_hash

    try:
        from src.utils.peer_gossip import bibliography_of, peer_of_advertisement

        ours = payment_ledger(ledger_tag)
        if ours is None:
            return None
        blob = (connection or SQLConnection()).get_peer_advertisement(peer_id)
        peer = peer_of_advertisement(blob)
        if peer is None:
            return None
        bibliography = bibliography_of(celaut_pb2.Signed.FromString(blob))
        for rate in peer.payment_contracts:
            contract = rate.contract
            if not same_payment_ledger(contract.ledger, ours, bibliography):
                continue
            # The hash `SQLConnection.add_contract` keyed the stored contract by.
            hashed = protocol_hash(contract.protocol, bibliography)
            if hashed is None or (contract_hash and hashed != contract_hash):
                continue
            return contract
    except Exception:
        return None
    return None
