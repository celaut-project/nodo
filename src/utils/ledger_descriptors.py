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

The formal decides which ledger it is (#782). The *local name* of a ledger
(``ergo-mainnet``, ``bitcoin-mainnet``) is the name of its file. The code of this node calls
it ``ledger_tag``. It is a key of this node and a text for a person. It comes from the
configuration, or from a file with an equal formal (``own_payment_ledger``,
``ledger_name``). It never comes from the tags of a message. The *chain* (``ergo``,
``bitcoin``, ``chain_of``) is the name of the block of the configuration
(``ledgers.<chain>``) and of the command line.
"""
import functools
import os
from typing import Dict, List, Optional, Tuple

from protos import celaut_pb2
from src.utils.config import ConfigManager
from src.utils import descriptor_file, integer_text, network_domain
from src.utils.config_validation import (
    BITCOIN_MIN_CONFIRMATIONS_KEY,
    MAX_PAYEE_MIN_CONFIRMATIONS,
    config_count,
)
from src.utils.formal_parts import FormalPartsError
from src.utils.contract_xattrs import MIN_CONFIRMATIONS_KEY, get_min_confirmations
from src.utils.payment_protocol import protocol_id, same_payment_protocol
from src.utils.formal_parts import parts_of

# Chain names: the config block (`ledgers.<chain>`) and the first part of each local name.
ERGO = "ergo"
BITCOIN = "bitcoin"
# Not a chain: the ledger of a payment that moves nothing.
SIMULATED = "simulated"

# The genesis block of Ergo mainnet: the one constant of `network_domain` (#741).
ERGO_MAINNET_GENESIS_BLOCK_ID = network_domain._FIRST_BLOCKS[ERGO]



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
    return network_domain.first_block_of(network_domain.POW_NAME_PREFIX + ERGO)


def ergo_tag() -> str:
    """``ergo-mainnet``, or ``ergo-`` and the first 16 hex characters of the genesis block.

    16 hex characters (64 bits) are enough to tell two Ergo chains apart, and keep the
    tag short. A node with no genesis block set is on mainnet (``first_block_of``).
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
    if not len(parts_of(a)) or not len(parts_of(b)):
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
# Simulated
# ---------------------------------------------------------------------------------

def _simulator():
    """The simulated contract, or None without ``general_flags.SIMULATE_PAYMENTS``.

    This is the one gate for a peer: with None, the node does not store a simulated
    contract of a peer, does not pay with it, and refuses a payment on it.
    """
    from src.payment_system.contracts import registry
    if not registry.is_configured(SIMULATED):
        return None
    from src.payment_system.contracts.simulator import interface
    return interface


def simulated_payment_ledger():
    simulator = _simulator()
    return simulator.ledger() if simulator else None


def simulated_payment_protocol():
    simulator = _simulator()
    return simulator.protocol() if simulator else None


# ---------------------------------------------------------------------------------
# By local name
# ---------------------------------------------------------------------------------

_PAYMENT_LEDGERS = {ERGO: ergo_payment_ledger, BITCOIN: bitcoin_payment_ledger,
                    SIMULATED: simulated_payment_ledger}
_PAYMENT_PROTOCOLS = {ERGO: ergo_payment_protocol, BITCOIN: bitcoin_payment_protocol,
                      SIMULATED: simulated_payment_protocol}
_REPUTATION_LEDGERS = {ERGO: ergo_reputation_ledger}
_TAGS = {ERGO: ergo_tag, BITCOIN: bitcoin_tag}


def chain_of(tag: str) -> str:
    """The chain of a local name: ``bitcoin-regtest`` -> ``bitcoin``.

    The name of the config block (``ledgers.<chain>``). A chain name gives itself, and a
    name of no known chain (``simulated``) gives itself too.
    """
    tag = str(tag or "")
    chain = tag.split("-", 1)[0]
    return chain if chain in _TAGS else tag


def ledger_tag(chain: str) -> str:
    """The local name of the network this node is configured on for ``chain``.

    ``chain`` may also be a local name: the name of its chain *now* is given back. A name that is
    not a known chain (``simulated``) is given back as it is.
    """
    tag_of = _TAGS.get(chain_of(chain))
    return tag_of() if tag_of else str(chain or "")


def _by_tag(builders, tag: str) -> Optional[celaut_pb2.Descriptor]:
    """This node's declaration of the ledger with the local name ``tag``, or None when
    ``tag`` is not its network now.

    ``tag`` is compared with the name of the file (``ledgers/<name>.descriptor``), not with
    the tags of the file. A name of the same chain on another network (``bitcoin-mainnet``
    on a regtest node) gives None: this node does not settle there.
    """
    build = builders.get(chain_of(tag))
    if build is None or ledger_tag(tag) != tag:
        return None
    return build()


def payment_ledger(tag: str) -> Optional[celaut_pb2.Descriptor]:
    """This node's declaration of ``tag`` for a payment contract, or None."""
    return _by_tag(_PAYMENT_LEDGERS, tag)


def payment_protocol(chain: str) -> Optional[celaut_pb2.Descriptor]:
    """This node's payment protocol for ``chain`` (or a local name of it), or None.

    The protocol does not depend on the network: ``bitcoin-regtest`` and
    ``bitcoin-mainnet`` have the same one. The ledger tells the networks apart.
    """
    build = _PAYMENT_PROTOCOLS.get(chain_of(chain))
    return build() if build else None


def reputation_ledger(tag: str) -> Optional[celaut_pb2.Descriptor]:
    """This node's declaration of ``tag`` for a reputation proof, or None."""
    return _by_tag(_REPUTATION_LEDGERS, tag)


def _own_payment_ledgers() -> List[Tuple[str, celaut_pb2.Descriptor]]:
    """``(local name, ledger)`` for each ledger that this node declares for payments."""
    built = ((ledger_tag(chain), build()) for chain, build in _PAYMENT_LEDGERS.items())
    return [(name, ledger) for name, ledger in built if ledger is not None]


def payment_ledgers():
    return [ledger for _, ledger in _own_payment_ledgers()]


def own_payment_ledger(ledger, bibliography=None) -> Optional[str]:
    """The local name of the payment ledger of this node that is equal to ``ledger``, or None.

    The formal is the only rule (:func:`same_payment_ledger`). ``bibliography`` is the one of
    the message that holds ``ledger``. ``None`` says that ``ledger`` is in catalog form.
    """
    for name, ours in _own_payment_ledgers():
        if same_payment_ledger(ledger, ours, bibliography):
            return name
    return None


def ledger_key(ledger, bibliography=None) -> str:
    """The key of a ledger in the database and in the rates of this node: the local hash of
    its formal (``descriptor_file.local_hash``). Two equal ledgers have the same key.

    Empty when there is no formal, or when the bibliography breaks a rule: such a ledger is
    not registered and has no rate. The key is not a wire id.
    """
    if not len(parts_of(ledger)):
        return ""
    if bibliography is None:
        return _catalog_key(ledger.SerializeToString())
    try:
        return descriptor_file.local_hash(ledger, bibliography)
    except FormalPartsError:
        return ""


@functools.lru_cache(maxsize=32)
def _catalog_key(ledger: bytes) -> str:
    """``ledger_key`` of a ledger in catalog form. The rates read it for each conversion, and
    the files of the contract do not change while the node runs."""
    try:
        return descriptor_file.local_hash(celaut_pb2.Descriptor.FromString(ledger))
    except FormalPartsError:
        return ""


@functools.lru_cache(maxsize=1)
def _names_by_key() -> Dict[str, str]:
    """``{ledger_key: local name}`` for each file of ``ledgers/``."""
    folder = "ledgers/"
    return {
        descriptor_file.file_hash(rel): os.path.basename(rel)[:-len(".descriptor")]
        for rel in descriptor_file.files() if rel.startswith(folder)
    }


def ledger_name(key: str) -> str:
    """The local name of the ledger with the key ``key`` (:func:`ledger_key`): the name of the
    file with that formal. The key itself when no file has it."""
    return _names_by_key().get(key, key)


def payment_protocols():
    return [protocol for protocol in (build() for build in _PAYMENT_PROTOCOLS.values())
            if protocol is not None]


def reputation_ledgers():
    return [ledger for ledger in (build() for build in _REPUTATION_LEDGERS.values()) if ledger]
