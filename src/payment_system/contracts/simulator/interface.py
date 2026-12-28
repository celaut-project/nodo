from __future__ import annotations
from typing import Tuple

from protos import celaut_pb2
from src.identity.node_identity import component_formal
from src.utils import descriptor_file
from src.utils.contract_xattrs import set_script, set_token_id
from src.utils.payment_protocol import protocol_hash
from src.utils.logger import LOGGER

# The payment protocol of a simulated payment (#671). Nothing is paid, but the formal
# still defines the xattrs that `process_payment` writes, as every payment protocol does.
_PROTOCOL = descriptor_file.as_message(descriptor_file.DescriptorFile(
    ["simulated"],
    (
        "Simulated payments: nothing settles, nothing moves. The script attribute is "
        "the script that the payer gives. Nothing is paid to it. The token_id "
        "attribute is empty. The two attributes are always present."
    ),
    component_formal({
        "payment.kind": "simulated",
        "payment.xattr.script": "the script bytes that the payer gives; nothing is paid "
                                "to them",
        "payment.xattr.token_id": "empty: there is no asset",
        "payment.xattr.required": "script, token_id",
    }),
))
CONTRACT_HASH = protocol_hash(_PROTOCOL)


def protocol() -> celaut_pb2.Descriptor:
    return _PROTOCOL


# The local name of the ledger: the name of its file. Its formal says that it has no chain and
# no asset. `ledger_descriptors.payment_ledgers` has it only with SIMULATE_PAYMENTS. Without
# it, this node does not store a simulated contract of a peer and refuses a payment on it.
LEDGER = "simulated"
simulated_ledger = descriptor_file.load_message(f"ledgers/{LEDGER}.descriptor")
# A simulated payment settles on no chain, so nothing here can be double-spent and
# there is no box for a sweep to consume.
needs_unspent_proof = False
is_demo = True


def ledger() -> celaut_pb2.Descriptor:
    """The ledger that says that nothing is paid (``ledgers/simulated.descriptor``).

    Carried so the registry can treat this contract like any other; nothing resolves a
    node URL or a chain from it, because there is neither.
    """
    return simulated_ledger


def init() -> None:
    """Register the contract that this node announces to its peers.

    The registry calls this only with ``SIMULATE_PAYMENTS``. A peer that also simulates
    stores the contract and pays this node with it: no money moves. The script names this
    node, so that two peers do not have the same instance.
    """
    from src.database.sql_connection import SQLConnection
    from src.identity.node_identity import get_node_public_key_hex

    contract = celaut_pb2.Contract(ledger=simulated_ledger, protocol=_PROTOCOL)
    set_token_id(contract, "")
    set_script(contract, f"simulated:{get_node_public_key_hex()}".encode())
    SQLConnection().add_contract(contract=contract)


def mu_per_base_unit() -> int:
    """One MU. There is no asset, so there is no price: the amount of the payer is the
    amount that the payee credits."""
    return 1


def manager() -> None:
    """Nothing to sweep and nothing owed: no wallet, no chain, no fee."""
    return None


def manager_iteration_time() -> int:
    """Daily, like the others, though the job it schedules does nothing."""
    return 86400


def process_payment(amount: int, deposit_token: str, ledger: str, script: bytes) -> celaut_pb2.Contract:
    """Settle nothing, and hand back the `Contract` the peer is told about.

    ``token_id``, ``script`` and ``contract`` are xattrs, not fields of the message --
    passing them as keyword arguments raised ``ValueError`` before the caller ever saw
    the result, so this path could not complete a simulated payment at all. They are
    set through the same helpers every other contract uses.
    """
    LOGGER(f"Process simulated payment for token {deposit_token} of {amount}")
    contract = celaut_pb2.Contract(ledger=simulated_ledger, protocol=_PROTOCOL)
    set_token_id(contract, "")
    set_script(contract, script)
    return contract


def payment_process_validator(amount: int, token: str, ledger: str, script: bytes,
                              xattrs=None) -> bool:
    return True

def check_sender_balance(amount: int) -> bool:
    return True


def settlement_floors_mu() -> Tuple[int, int]:
    """``(fee, smallest payable output)``, both zero: nothing here reaches a chain.

    A simulated payment costs nothing and has no minimum output, so this contract imposes
    no floor on how small a deposit may be. Answering honestly rather than borrowing
    Ergo's box-value floor is the point of asking the contract at all -- deposit sizing
    used to import Ergo's constants directly, so a node running purely on this contract
    still sized its deposits against a chain it never touched.
    """
    return 0, 0