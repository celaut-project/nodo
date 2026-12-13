"""The ledgers and the payment protocols that this node uses, read from the contract.

Each one is a file of ``contract/descriptors/`` (``ledgers/``, ``contracts/payment/``,
``contracts/reputation/``). This module reads the files and holds no copy of their bytes
(``contract/PENDING.md`` section 1). A node compares two of them by the structure of
their formals (REASON 2.2).

The ledger (``Contract.ledger``) is the network only: the chain, the network, the units
and the rules. The protocol (``Contract.protocol``) is the kind of contract on that
ledger. Its formal defines the keys of ``xattrs`` and the way to pay. A node that does not
know the formal of a protocol does not use the contract.

A **payee parameter** is a value that the payee selects and states for the payer, for
example the number of confirmations on Bitcoin (#626). It is an ``xattr`` of the
contract (``min_confirmations``), and the formal of the protocol names its key
(``payment.xattr.min_confirmations``). The formal does not change with it.

The tag of a ledger is its name (``ergo-mainnet``, ``bitcoin-mainnet``). The *chain*
(``ergo``, ``bitcoin``, ``chain_of``) is the name of the block of the configuration
(``ledgers.<chain>``) and of the command line.
"""
from typing import Optional

from protos import celaut_pb2
from src.utils.config import ConfigManager
from src.utils import descriptor_file, integer_text
from src.utils.config_validation import (
    BITCOIN_MIN_CONFIRMATIONS_KEY,
    MAX_PAYEE_MIN_CONFIRMATIONS,
    config_count,
)
from src.utils.formal_parts import FormalPartsError
from src.utils.contract_xattrs import MIN_CONFIRMATIONS_KEY, get_min_confirmations
from src.utils.payment_protocol import protocol_id, same_payment_protocol

# Chain names: the config block (`ledgers.<chain>`) and the first part of each tag.
ERGO = "ergo"
BITCOIN = "bitcoin"

# The genesis block of Ergo mainnet. Also in `reputation_system.contracts.ergo.utils`,
# which needs a JVM to import; this module must not.
ERGO_MAINNET_GENESIS_BLOCK_ID = (
    "b0244dfc267baca974a4caee06120321562784303a8a688976ae56170e4d175b"
)



# ---------------------------------------------------------------------------------
# Ergo
# ---------------------------------------------------------------------------------

def _ergo_network_name() -> str:
    """Which Ergo network this node is on, from ``ledgers.ergo.GENESIS_BLOCK_ID``.

    The genesis block is what the config already uses to say which chain this node
    belongs on (``manager.ergo`` refuses an Ergo node that reports another one). Only
    mainnet's id is known to the code, so any other chain is named by its genesis id
    itself: two nodes on the same testnet or private chain declare the same network,
    and neither declares mainnet.
    """
    genesis = _ergo_genesis()
    if genesis == ERGO_MAINNET_GENESIS_BLOCK_ID:
        return "mainnet"
    return f"genesis {genesis or 'unset'}"


def _ergo_genesis() -> str:
    return str(ConfigManager().get("ledgers.ergo.GENESIS_BLOCK_ID") or "").strip().lower()


def ergo_tag() -> str:
    """``ergo-mainnet``, or ``ergo-`` and the first 16 hex characters of the genesis block.

    16 hex characters (64 bits) are enough to tell two Ergo chains apart, and keep the
    tag short. A node with no genesis block set gives ``ergo-unset``.
    """
    genesis = _ergo_genesis()
    if genesis == ERGO_MAINNET_GENESIS_BLOCK_ID:
        return f"{ERGO}-mainnet"
    return f"{ERGO}-{genesis[:16] or 'unset'}"


def _ledger_file(tag: str):
    """The file ``ledgers/<tag>.descriptor``, or None when the contract has no file for it.

    The contract has files for ``ergo-mainnet`` and ``bitcoin-mainnet`` only. A node
    configured on another network (a testnet, signet, regtest or another genesis block)
    declares no ledger for that chain: it does not announce a network that it is not on,
    and it does not accept a contract on another network.
    """
    try:
        return descriptor_file.load_message(f"ledgers/{tag}.descriptor")
    except (OSError, ValueError):
        return None


def ergo_payment_ledger():
    """Ergo, as a payment contract carries it: the network, and nothing more. None on a
    network that has no file (:func:`_ledger_file`)."""
    return _ledger_file(ergo_tag())


def ergo_payment_protocol():
    """The Ergo P2PK payment contract: its keys and how a payment is made."""
    return descriptor_file.load_message("contracts/payment/ergo-p2pk.descriptor")


def ergo_reputation_protocol():
    """The protocol of a reputation proof on Ergo: the layout of the contract."""
    return descriptor_file.load_message("contracts/reputation/ergo-reputation-proof.descriptor")


def ergo_reputation_ledger():
    """The Ergo ledger of a reputation proof. The proof protocol is a separate descriptor."""
    return _ledger_file(ergo_tag())


# ---------------------------------------------------------------------------------
# Bitcoin
# ---------------------------------------------------------------------------------

def _bitcoin_network_name() -> str:
    """``ledgers.bitcoin.NETWORK``: mainnet, testnet, signet or regtest.

    Read with the same default as ``payment_system.contracts.bitcoin.interface.NETWORK``,
    which is what this node derives its own addresses and scripts with. A scriptPubKey
    is the same bytes on every network, so this line is the only thing that keeps a
    mainnet payer from paying a signet node real BTC it will never see.
    """
    return str(ConfigManager().get("ledgers.bitcoin.NETWORK") or "mainnet").strip().lower()


def bitcoin_tag() -> str:
    """``bitcoin-`` and the network: ``bitcoin-mainnet``, ``bitcoin-regtest``, ..."""
    return f"{BITCOIN}-{_bitcoin_network_name()}"


def bitcoin_min_confirmations() -> int:
    """``ledgers.bitcoin.payments.MIN_CONFIRMATIONS``: 1 to ``MAX_PAYEE_MIN_CONFIRMATIONS``,
    1 when it is not set.

    The one place this value is read. The Bitcoin contract validates with it
    (``contracts.bitcoin.interface.MIN_CONFIRMATIONS``) and the declaration states it, so
    the two cannot be different.

    Read by ``config_validation.config_count``, the rule the load of the config checks
    (``validate_min_confirmations_config``): a node with a wrong value does not start,
    so this raises ``ConfigValidationError`` only on a config that was never loaded.
    """
    value = config_count(ConfigManager().get(BITCOIN_MIN_CONFIRMATIONS_KEY),
                         BITCOIN_MIN_CONFIRMATIONS_KEY,
                         minimum=1, maximum=MAX_PAYEE_MIN_CONFIRMATIONS)
    return 1 if value is None else value


def bitcoin_payment_ledger():
    """Bitcoin, as a payment contract carries it. None on a network that has no file."""
    return _ledger_file(bitcoin_tag())


def bitcoin_payment_protocol():
    """The Bitcoin p2wpkh payment contract: its keys and how a payment is made."""
    return descriptor_file.load_message("contracts/payment/bitcoin-p2wpkh.descriptor")


# ---------------------------------------------------------------------------------
# Payee parameters
# ---------------------------------------------------------------------------------

def same_payment_ledger(a, b, a_bibliography=None, b_bibliography=None) -> bool:
    """Whether two payment declarations name the same ledger: the same network.

    Both sides must have a formal that is not empty, and the two formals must be equal by
    structure (``descriptor_file.equal``). Tags and prose do not count. A bibliography is
    the one of the artifact that holds its descriptor. ``None`` says that the descriptor
    is in catalog form (a descriptor that this node built). A bibliography that breaks a
    rule gives False. A payment ledger has no payee parameters since #671: they are xattrs
    of the payment contract (``min_confirmations``), not lines of a formal.
    """
    if not len(a.formal) or not len(b.formal):
        return False
    try:
        return descriptor_file.equal(a, a_bibliography, b, b_bibliography)
    except FormalPartsError:
        return False


def declared_min_confirmations(contract) -> Optional[int]:
    """The ``min_confirmations`` attribute of a payee's contract, or None if it gives none.

    Raises ValueError for a value that is not an integer from 1 to
    ``MAX_PAYEE_MIN_CONFIRMATIONS``. Such a payee cannot be paid correctly, and the
    payer must not guess a number for it.

    The value is read with ``integer_text.integer_of`` (rule 5.2 of
    ``contract/descriptors/REASON.md``): ASCII digits only, no sign, no space, no ``_``
    and no leading zero. ``int()`` took ``"+3"``, ``" 3 "``, ``"1_0"`` and ``"١٢"``.
    """
    value = get_min_confirmations(contract) if contract is not None else ""
    if not value:
        return None
    number = integer_text.integer_of(value)
    if number is None:
        raise ValueError(f"{MIN_CONFIRMATIONS_KEY}={value!r} is not an integer")
    if not 1 <= number <= MAX_PAYEE_MIN_CONFIRMATIONS:
        raise ValueError(
            f"{MIN_CONFIRMATIONS_KEY}={number} is not from 1 to "
            f"{MAX_PAYEE_MIN_CONFIRMATIONS}"
        )
    return number


def payee_parameters_reason(contract) -> Optional[str]:
    """Why the payee parameters of ``contract`` cannot be used, or None when they can."""
    try:
        declared_min_confirmations(contract)
    except ValueError as e:
        return str(e)
    return None


# ---------------------------------------------------------------------------------
# By tag
# ---------------------------------------------------------------------------------

_PAYMENT_LEDGERS = {ERGO: ergo_payment_ledger, BITCOIN: bitcoin_payment_ledger}
_PAYMENT_PROTOCOLS = {ERGO: ergo_payment_protocol, BITCOIN: bitcoin_payment_protocol}
_REPUTATION_LEDGERS = {ERGO: ergo_reputation_ledger}
_TAGS = {ERGO: ergo_tag, BITCOIN: bitcoin_tag}


def chain_of(tag: str) -> str:
    """The chain of a ledger tag: ``bitcoin-regtest`` -> ``bitcoin``.

    The name of the config block (``ledgers.<chain>``). A chain name gives itself, and a
    tag of no known chain (``simulated``) gives itself too.
    """
    tag = str(tag or "")
    chain = tag.split("-", 1)[0]
    return chain if chain in _TAGS else tag


def ledger_tag(chain: str) -> str:
    """The tag of the network this node is configured on for ``chain``.

    ``chain`` may also be a tag: the tag of its chain *now* is given back. A name that is
    not a known chain (``simulated``) is given back as it is.
    """
    tag_of = _TAGS.get(chain_of(chain))
    return tag_of() if tag_of else str(chain or "")


def _by_tag(builders, tag: str) -> Optional[celaut_pb2.Descriptor]:
    """This node's declaration on ``tag``, or None when ``tag`` is not its network now.

    A tag of the same chain on another network (``bitcoin-mainnet`` on a regtest node)
    gives None: this node does not settle there.
    """
    build = builders.get(chain_of(tag))
    if build is None:
        return None
    ledger = build()
    return ledger if ledger is not None and list(ledger.tags) == [tag] else None


def payment_ledger(tag: str) -> Optional[celaut_pb2.Descriptor]:
    """This node's declaration of ``tag`` for a payment contract, or None."""
    return _by_tag(_PAYMENT_LEDGERS, tag)


def payment_protocol(chain: str) -> Optional[celaut_pb2.Descriptor]:
    """This node's payment protocol for ``chain`` (or a tag of it), or None.

    The protocol does not depend on the network: ``bitcoin-regtest`` and
    ``bitcoin-mainnet`` have the same one. The ledger tells the networks apart.
    """
    build = _PAYMENT_PROTOCOLS.get(chain_of(chain))
    return build() if build else None


def reputation_ledger(tag: str) -> Optional[celaut_pb2.Descriptor]:
    """This node's declaration of ``tag`` for a reputation proof, or None."""
    return _by_tag(_REPUTATION_LEDGERS, tag)


def payment_ledgers():
    return [ledger for ledger in (build() for build in _PAYMENT_LEDGERS.values()) if ledger]


def payment_protocols():
    return [build() for build in _PAYMENT_PROTOCOLS.values()]


def reputation_ledgers():
    return [ledger for ledger in (build() for build in _REPUTATION_LEDGERS.values()) if ledger]
