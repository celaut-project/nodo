"""The gate for real payments (#871).

With ``general_flags.SIMULATE_PAYMENTS`` no money leaves the node. Each function that signs a
transaction on a chain calls :func:`require_real_payments` first: payments to peers, cold
wallet sweeps, donations and reputation proofs, on each ledger.

The node also uses no payment contract on a chain: it does not announce one, does not store
one of a peer and does not credit a payment on one. It uses only the simulated contract.
"""
from src.utils.config import ConfigManager


class RealPaymentsBlocked(Exception):
    """A transaction on a chain was asked for while the node simulates its payments."""


def real_payments_blocked() -> bool:
    return bool(ConfigManager().get("general_flags.SIMULATE_PAYMENTS"))


def require_real_payments() -> None:
    """Raise :class:`RealPaymentsBlocked` while the node simulates its payments."""
    if real_payments_blocked():
        raise RealPaymentsBlocked(
            "SIMULATE_PAYMENTS is on: this node signs no transaction on a chain.")
