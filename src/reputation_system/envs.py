from __future__ import annotations
import os
import re

from protos import celaut_pb2
from src.utils import descriptor_file
from src.utils.ergo_address import p2s_address


LEDGER = "ergo"

# The identity of the reputation proof contract of Ergo comes from its protocol descriptor
# (contract/descriptors/contracts/reputation/ergo-reputation-proof.descriptor), which holds
# the script and, in its formal, the compiled ErgoTree. The code holds no copy: it reads the
# file when it loads. If the file is missing or has no ErgoTree, the import fails and the
# node does not start. The script tests/ergo_contract/run.sh checks that the script of the
# descriptor compiles to this ErgoTree.
PROTOCOL_DESCRIPTOR = os.path.join(
    descriptor_file.ROOT, "contracts", "reputation", "ergo-reputation-proof.descriptor"
)


def _read_ergo_tree() -> str:
    try:
        tree = descriptor_file.formal_value(descriptor_file.read(PROTOCOL_DESCRIPTOR).formal, "contract.ergo_tree")
    except (OSError, descriptor_file.DescriptorFileError) as e:
        raise RuntimeError(f"Cannot read the ErgoTree of the reputation contract ({PROTOCOL_DESCRIPTOR}): {e}") from e
    if not re.fullmatch(r"(?:[0-9a-f]{2})+", tree):
        raise RuntimeError(f"The line contract.ergo_tree of {PROTOCOL_DESCRIPTOR} is not base 16 text")
    return tree


REPUTATION_PROOF_ERGO_TREE = _read_ergo_tree()

# The mainnet P2S address of the ErgoTree. There is no JVM here: the address comes from
# the bytes of the tree.
REPUTATION_PROOF_ADDRESS = p2s_address(REPUTATION_PROOF_ERGO_TREE)


def ergo_ledger() -> celaut_pb2.Contract.Ledger:
    """The Ergo ledger a reputation proof is declared on.

    The Ergo network, declared exactly as a payment contract on Ergo declares it, plus
    the rules of a proof -- its register layout and how its owner attests a peer
    (``src/utils/ledger_descriptors.py``). A proof repeats the network so it can be
    read on its own, wherever it travels.
    """
    from src.utils import ledger_descriptors
    return ledger_descriptors.ergo_reputation_ledger()
