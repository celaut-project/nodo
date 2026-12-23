"""What a node advertises as its payment contract must be what a payer can use.

The whole Ergo payment path exchanges the wallet's raw ErgoTree/propositionBytes
as the ``script`` xattr: ``process_payment`` feeds it to
``ergo_contract_from_proposition_bytes`` to build the output box, and
``payment_process_validator`` turns it back into an address to check the payment
landed on the receiving node's wallet. ``local_payment_methods`` was instead
advertising the ErgoScript type string as the script — and crashing on the way
there, taking every GetPeerInfo down with it.
"""
import atexit
import shutil
import tempfile
import unittest
from hashlib import sha3_256
from pathlib import Path
from unittest import mock

import yaml

# The payment chain reads settings while being imported (src/utils/logger.py needs
# STORAGE, sql_connection needs the reputation amounts, …), so a config has to be
# in place first. Build it from config.example.yaml — a partial one would leave
# unrelated modules in the chain holding None.
_TMPDIR = tempfile.mkdtemp(prefix="nodo-test-payment-adv-")
atexit.register(shutil.rmtree, _TMPDIR, ignore_errors=True)

_example = yaml.safe_load(Path("config.example.yaml").read_text(encoding="utf-8"))
_example.setdefault("main", {}).update(
    {"STORAGE": _TMPDIR, "DATABASE_FILE": f"{_TMPDIR}/database.sqlite"}
)
# Keep load_config side-effect free: no free-port scan, no generated mnemonic.
_example.setdefault("network", {})["GATEWAY_PORT"] = 4040
for _ledger in (_example.get("ledgers") or {}).values():
    if isinstance(_ledger, dict) and _ledger.get("WALLET_MNEMONIC") == "auto":
        _ledger["WALLET_MNEMONIC"] = ""

_CONFIG = Path(_TMPDIR) / "config.yaml"
_CONFIG.write_text(yaml.safe_dump(_example, indent=2), encoding="utf-8")

from src.utils.config import ConfigManager  # noqa: E402
from src.utils.singleton import Singleton  # noqa: E402

_saved_manager = Singleton._instances.pop(ConfigManager, None)
ConfigManager(config_path=str(_CONFIG)).load_config()
try:
    from protos import celaut_pb2 as celaut  # noqa: E402
    from src.payment_system import ledgers  # noqa: E402
    from src.utils.payment_protocol import protocol_id, same_payment_protocol  # noqa: E402
    from src.utils.contract_xattrs import (  # noqa: E402
        get_address,
        get_script,
        get_token_id,
    )
finally:
    Singleton._instances.pop(ConfigManager, None)
    if _saved_manager is not None:
        Singleton._instances[ConfigManager] = _saved_manager

# A real P2PK ErgoTree: 0008cd + 33-byte compressed pubkey. Not UTF-8 decodable,
# which is exactly what used to crash local_payment_methods.
PROPOSITION_BYTES = bytes.fromhex("0008cd03927647d5fab8e2e718601177a3528468fc97b9a495be1b7e" + "00" * 8)
# A stored instance carries the chain's TAG (issue #82); the full `Contract.Ledger`
# a peer receives is assembled by the contract module from its own constants, which is
# what `local_payment_methods` now asks it for.
ERGO_LEDGER = "ergo"
BITCOIN_LEDGER = "bitcoin"

# The stable, wallet-independent formal Ergo's contract is identified by. Stated
# here rather than imported: the point of the type is that it is a fixed value both
# sides derive the same hash from, so a test that read it from the code under test
# could not notice it changing.
ERGO_CONTRACT = "proveDlog(decodePoint())"

def _expected_protocol():
    """The protocol that the fake module builds: one text part, with no reference."""
    return celaut.Descriptor(parts=[celaut.Descriptor.Part(text=ERGO_CONTRACT.encode("utf-8"))])


# The key of the database for a protocol: sha3 of its local hash (not on the wire).
ERGO_CONTRACT_HASH = sha3_256(protocol_id(_expected_protocol())).hexdigest()


def _contract(contract=ERGO_CONTRACT, ledger="ergo", asset="ERG", rate=1,
              is_demo=False):
    """One registered payment **method**, as `local_payment_methods` reads it.

    A method, not a contract: one contract carries `1 + N` of them on Ergo, and the
    asset is what tells them apart -- so it is on the object rather than derived from
    the module.
    """
    module = mock.Mock()
    # The formal of the payment protocol is the identity of the contract type (#671).
    module.protocol.return_value = celaut.Descriptor(
        tags=[f"{ledger}-test"],
        parts=[celaut.Descriptor.Part(text=contract.encode("utf-8"))],
    )
    module.CONTRACT_HASH = sha3_256(contract.encode("utf-8")).hexdigest()
    module.LEDGER = ledger
    module.PROSE = f"{ledger} chain"
    module.FORMAL = []
    # What peers receive. A real module builds this from LEDGER/PROSE/FORMAL; the point
    # is that it comes from the contract rather than from the database.
    module.ledger.return_value = celaut.Descriptor(
        tags=[ledger], prose=module.PROSE, parts=module.FORMAL
    )
    module.NATIVE_ASSET = asset
    module.asset = asset
    module.is_demo = is_demo
    # What travels is MU per BASE unit (nanoERG, satoshi, a token's smallest unit);
    # the per-whole-unit figure is for a person and never reaches the wire.
    module.mu_per_base_unit.return_value = rate
    module.mu_per_unit.side_effect = AssertionError("the whole-unit rate is not advertised")
    return module


def advertised(instances, offered=None):
    """What this node advertises, given a registry and the rows it has stored.

    The registry is patched rather than taken from the environment: what a node offers
    depends on which ledgers are configured and which runtimes are present, and this is
    a test about the shape of the advertisement.

    ``instances`` rows are ``(script, ledger_tag)``, optionally with a third element
    naming which contract stored them -- so one call can give two methods a row each.
    """
    from src.payment_system.contracts.registry import MethodKey

    offered = offered if offered is not None else [_contract()]
    registry = {
        MethodKey(m.LEDGER, m.CONTRACT_HASH, m.asset): m for m in offered
    }
    by_method = {}
    for module in offered:
        by_method[(module.CONTRACT_HASH, module.asset)] = [
            row for row in instances
            if len(row) < 3 or row[2] == module.CONTRACT_HASH
        ]

    def rows(contract_hash, peer_id="LOCAL", asset=None, **_kwargs):
        stored = by_method.get((contract_hash, asset or ""), [])
        if not stored:
            # A method whose asset was not named in the fixture still gets its rows,
            # so a single-asset test does not have to spell the asset out.
            stored = next(
                (v for (h, _a), v in by_method.items() if h == contract_hash), []
            )
        return iter([(row[0], row[1], asset or "") for row in stored])

    with mock.patch(
        "src.payment_system.contracts.registry.methods", return_value=registry
    ), mock.patch.object(ledgers, "get_peer_contract_instances", side_effect=rows):
        return list(ledgers.local_payment_methods())


class PaymentContractAdvertisementTests(unittest.TestCase):
    def _advertised(self, instances, offered=None):
        return advertised(instances, offered)

    def test_binary_proposition_bytes_do_not_crash(self):
        # The regression: `script.decode("utf-8")` raised UnicodeDecodeError on
        # every call, so a node with a wallet could not answer GetPeerInfo at all.
        methods = self._advertised([(PROPOSITION_BYTES, ERGO_LEDGER)])
        self.assertEqual(len(methods), 1)

    def test_the_script_travels_untouched(self):
        [method] = self._advertised([(PROPOSITION_BYTES, ERGO_LEDGER)])
        self.assertEqual(get_script(method.contract), PROPOSITION_BYTES)

    def test_the_type_string_is_not_advertised_as_the_script(self):
        # It used to be, which would have made a paying peer build the output box
        # from b"proveDlog(decodePoint())" instead of the wallet's ErgoTree.
        [method] = self._advertised([(PROPOSITION_BYTES, ERGO_LEDGER)])
        self.assertNotEqual(get_script(method.contract), ERGO_CONTRACT.encode("utf-8"))

    def test_the_protocol_carries_the_stable_identity(self):
        # add_contract keys on sha3(protocol formal), so the receiving peer must
        # derive the same CONTRACT_HASH this node looks its instances up by.
        [method] = self._advertised([(PROPOSITION_BYTES, ERGO_LEDGER)])
        identity = protocol_id(method.contract.protocol)
        self.assertEqual(identity, protocol_id(_expected_protocol()))
        self.assertTrue(same_payment_protocol(method.contract.protocol, _expected_protocol()))
        self.assertEqual(sha3_256(identity).hexdigest(), ERGO_CONTRACT_HASH)
        self.assertNotIn("contract_type", [kv.key for kv in method.contract.xattrs])

    def test_no_textual_address_is_advertised(self):
        # A readable address is derived at the AppKit boundary, never exchanged.
        [method] = self._advertised([(PROPOSITION_BYTES, ERGO_LEDGER)])
        self.assertEqual(get_address(method.contract), "")

    def test_ledger_and_token_are_preserved(self):
        [method] = self._advertised([(PROPOSITION_BYTES, ERGO_LEDGER)])
        self.assertEqual(list(method.contract.ledger.tags), ["ergo"])
        self.assertEqual(get_token_id(method.contract), "ERG")

    def test_every_instance_is_advertised(self):
        other = bytes.fromhex("0008cd02" + "11" * 32)
        methods = self._advertised([(PROPOSITION_BYTES, ERGO_LEDGER), (other, ERGO_LEDGER)])
        self.assertEqual(
            [get_script(m.contract) for m in methods], [PROPOSITION_BYTES, other]
        )

    def test_no_instances_advertises_nothing(self):
        self.assertEqual(self._advertised([]), [])



class MultipleContractAdvertisementTests(unittest.TestCase):
    """A node advertises every contract it can settle through, not just Ergo's.

    This is what "nodo allows the simultaneous use of multiple ledgers"
    (`docs/ERGO.md`, first line) means on the wire, and until the registry existed it
    was aspiration: `local_payment_methods` named Ergo literally and yielded its rate.
    """

    def _advertised(self, instances, offered):
        return advertised(instances, offered)

    def test_two_assets_on_one_contract_are_advertised_separately(self):
        """The advertisement side of the asset dimension.

        Same contract, same script, same address; two assets, two rates. Yielded as one
        `ContractRate` each -- as rows rather than as a nested field, which needs no
        proto change and keeps ERG's advertisement byte-identical to what it always was.
        """
        native = _contract()
        token = _contract(asset="ab" * 32, rate=200)
        methods = self._advertised(
            [(PROPOSITION_BYTES, ERGO_LEDGER, native.CONTRACT_HASH)],
            [native, token],
        )

        by_asset = {get_token_id(m.contract): m for m in methods}
        self.assertEqual(set(by_asset), {"ERG", "ab" * 32})
        self.assertEqual(int(by_asset["ERG"].mu_per_unit.n), 1)
        self.assertEqual(int(by_asset["ab" * 32].mu_per_unit.n), 200)
        # One contract: the script and the type are the same for both, because on Ergo
        # they genuinely are.
        self.assertEqual(
            {get_script(m.contract) for m in methods}, {PROPOSITION_BYTES}
        )
        self.assertEqual(
            {protocol_id(m.contract.protocol) for m in methods},
            {protocol_id(_expected_protocol())},
        )

    def test_each_contract_carries_its_own_asset_and_rate(self):
        ergo = _contract()
        bitcoin = _contract(contract="p2wpkh", ledger="bitcoin", asset="BTC",
                            rate=2_000_000)
        script = bytes.fromhex("0014" + "22" * 20)
        methods = self._advertised(
            [
                (PROPOSITION_BYTES, ERGO_LEDGER, ergo.CONTRACT_HASH),
                (script, BITCOIN_LEDGER, bitcoin.CONTRACT_HASH),
            ],
            [ergo, bitcoin],
        )

        by_asset = {get_token_id(method.contract): method for method in methods}
        self.assertEqual(set(by_asset), {"ERG", "BTC"})
        self.assertEqual(int(by_asset["ERG"].mu_per_unit.n), 1)
        self.assertEqual(int(by_asset["BTC"].mu_per_unit.n), 2_000_000)
        # Each one's own script, untouched, and its own ledger tag.
        self.assertEqual(get_script(by_asset["BTC"].contract), script)
        self.assertEqual(list(by_asset["BTC"].contract.ledger.tags), ["bitcoin"])

    def test_a_contract_that_settles_on_no_chain_is_never_advertised(self):
        # A peer that read the simulated contract out of GetPeerInfo and paid through
        # it would have paid into nothing.
        demo = _contract(contract="simulated", ledger="simulated", asset="", is_demo=True)
        methods = self._advertised(
            [(PROPOSITION_BYTES, ERGO_LEDGER, demo.CONTRACT_HASH)], [demo]
        )
        self.assertEqual(methods, [])

    def test_a_contract_whose_rate_cannot_be_read_is_not_advertised(self):
        """Better silent than priced by guesswork.

        `mu_per_unit` is the only thing that makes a price quoted in MU actionable to
        the peer reading it. Advertised without one -- or with zero -- the peer converts
        this node's prices by dividing by nothing.
        """
        broken = _contract()
        broken.mu_per_base_unit.side_effect = ValueError("MU_PER_NANOERG is not a number")
        self.assertEqual(
            self._advertised([(PROPOSITION_BYTES, ERGO_LEDGER, broken.CONTRACT_HASH)],
                             [broken]),
            [],
        )

        zero = _contract(rate=0)
        self.assertEqual(
            self._advertised([(PROPOSITION_BYTES, ERGO_LEDGER, zero.CONTRACT_HASH)],
                             [zero]),
            [],
        )


if __name__ == "__main__":
    unittest.main()
