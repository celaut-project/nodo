"""Every ledger is declared whole, and the same declaration is used everywhere it appears.

A ``Contract.Ledger`` names a chain, and two nodes settling on it have to agree on far
more than a tag: the network, the units, what each contract attribute holds, how a
payment is bound to a deposit token and -- on Ergo -- how a reputation proof box is
laid out and how its owner attests a peer. These pin that all of it is in ``formal``,
that a payment contract and a reputation proof carry the very same descriptor, and that
a peer declaring something else is refused rather than paid.
"""
import contextlib
import unittest
from unittest import mock

IMPORT_ERROR = None
try:
    from tests.config_bootstrap import load_example_config
    load_example_config()
    from protos import celaut_pb2
    from src.identity.node_identity import parse_component_formal
    from src.utils import descriptor_file, ledger_descriptors
    from src.utils.payment_protocol import protocol_id, same_payment_protocol
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc

MANAGER_IMPORT_ERROR = None
try:
    from src.manager import manager
    from src.payment_system import payment_process
except Exception as import_exc:  # pragma: no cover - environment-dependent
    MANAGER_IMPORT_ERROR = import_exc


def _text(descriptor):
    """The authoring text of a descriptor: its parts, with each reference as an id."""
    return descriptor_file.formal_text(descriptor)


def _formal(ledger):
    return parse_component_formal(_text(ledger))


def _replace_text(descriptor, old: bytes, new: bytes):
    """A copy of ``descriptor`` whose text parts have ``new`` in place of ``old``."""
    copy = celaut_pb2.Descriptor()
    copy.CopyFrom(descriptor)
    for part in copy.formal:
        if part.WhichOneof("part") == "text":
            part.text = bytes(part.text).replace(old, new)
    return copy


NETWORK_KEYS = (
    "chain", "network", "consensus", "asset.native", "asset.native.base_unit", "class", "name",
)


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class DescriptorTests(unittest.TestCase):
    def test_the_ergo_network_is_the_same_in_both_places(self):
        # One ledger, one file: a payment and a reputation proof name the same ledger.
        payment = ledger_descriptors.ergo_payment_ledger()
        reputation = ledger_descriptors.ergo_reputation_ledger()
        self.assertEqual(payment, reputation)
        network = _formal(payment)
        for key in NETWORK_KEYS:
            self.assertIn(key, network)
        self.assertEqual(network["class"], descriptor_file.class_id("ledger"))
        self.assertEqual(network["name"], "ergo-mainnet")

    def test_a_payment_ledger_is_the_network_only(self):
        # How to pay is the payment protocol (#671), not the ledger.
        for ledger in ledger_descriptors.payment_ledgers():
            self.assertFalse(any(k.startswith("payment.") for k in _formal(ledger)))

    def test_each_place_carries_only_its_own_rules(self):
        payment = _formal(ledger_descriptors.ergo_payment_protocol())
        ledger = _formal(ledger_descriptors.ergo_reputation_ledger())
        reputation = _formal(ledger_descriptors.ergo_reputation_protocol())
        self.assertFalse(any(k.startswith(("R4", "contract.")) for k in payment))
        self.assertFalse(any(k.startswith("payment.") for k in reputation))
        self.assertFalse(any(k.startswith(("payment.", "R4", "contract.")) for k in ledger))
        self.assertIn("R4", payment["payment.deposit_token"])
        self.assertIn("contract.ergo_tree", reputation)
        # No owner attestation (REASON 6.8): the identity of a node is on no ledger.
        for formal in (payment, ledger, reputation):
            self.assertFalse([k for k in formal if "attestation" in k])

    def test_the_reputation_ledger_declares_the_layout_of_the_contract(self):
        from src.reputation_system.contracts.ergo import opinion_types
        from src.reputation_system.envs import REPUTATION_PROOF_ERGO_TREE

        ledger = ledger_descriptors.ergo_reputation_protocol()
        reputation = _formal(ledger)
        self.assertEqual(reputation["contract.ergo_tree"], REPUTATION_PROOF_ERGO_TREE)
        # R4 is the digest of the formal of the type. The protocol says so, and the code
        # reads each type that nodo uses from its file.
        self.assertIn("R4", reputation)
        self.assertEqual(len({opinion_types.CELAUT_NODE_R4, opinion_types.CELAUT_NODE_FAULT_R4,
                              opinion_types.CELAUT_NODE_LOCATOR_R4,
                              opinion_types.PLAIN_TEXT_R4}), 4)
        self.assertIn("(Boolean, (Boolean, Boolean))", reputation["R6"])
        self.assertIn("mode id", reputation["R9.digest"])
        self.assertIn("mode digest", reputation["R5.digest"])
        # The type NFTs and the script hash of the old contract are gone, in the attributes
        # and in the prose.
        text = _text(ledger).decode("utf-8", "replace")
        for removed in ("dpg_script_hash", "type NFT", "TYPE_NFT", "protobuf JSON"):
            self.assertNotIn(removed, text)

    def test_the_protocol_defines_the_keys_of_xattrs(self):
        for protocol in ledger_descriptors.payment_protocols():
            formal = _formal(protocol)
            for key in ("script", "address", "token_id"):
                self.assertIn(f"payment.xattr.{key}", formal)
            self.assertEqual(formal["payment.xattr.required"], "script, token_id")
            self.assertNotIn("payment.xattr.contract_type", formal)

    def test_the_protocols_are_not_the_same(self):
        ergo = ledger_descriptors.ergo_payment_protocol()
        bitcoin = ledger_descriptors.bitcoin_payment_protocol()
        self.assertFalse(same_payment_protocol(ergo, bitcoin))
        self.assertTrue(same_payment_protocol(ergo, ledger_descriptors.ergo_payment_protocol()))
        self.assertNotEqual(protocol_id(ergo), protocol_id(bitcoin))

    def test_the_tags_and_the_prose_never_decide(self):
        ergo = ledger_descriptors.ergo_payment_protocol()
        other = celaut_pb2.Descriptor(tags=["other"], prose="other", formal=ergo.formal)
        self.assertTrue(same_payment_protocol(ergo, other))
        self.assertFalse(same_payment_protocol(ergo, celaut_pb2.Descriptor(tags=list(ergo.tags))))

    def test_bitcoin_declares_how_a_payment_is_bound(self):
        formal = _formal(ledger_descriptors.bitcoin_payment_protocol())
        self.assertEqual(_formal(ledger_descriptors.bitcoin_payment_ledger())["name"], "bitcoin-mainnet")
        self.assertIn("OP_RETURN", formal["payment.deposit_token"])
        self.assertIn("a witness program of version 0 and of 20 bytes", formal["payment.kind"])

    def test_the_rate_unit_is_the_base_unit(self):
        # ContractRate.mu_per_unit is MU per nanoERG / satoshi / token base unit; the
        # whole unit is only how an amount is shown to a person.
        for protocol in ledger_descriptors.payment_protocols():
            self.assertIn("base unit", _formal(protocol)["payment.rate.unit"].replace(
                "per satoshi", "per base unit"))

    def test_what_each_node_chooses_is_not_declared(self):
        # A wallet's derivation path, a deposit token's lifetime and a proof's total
        # supply are each node's own.
        for ledger in ledger_descriptors.payment_ledgers() + ledger_descriptors.reputation_ledgers():
            text = _text(ledger).decode()
            self.assertNotIn("m/44'", text)
            self.assertNotIn("ttl", text.lower())
            self.assertNotIn("total", text.lower())

    def test_formal_is_canonical(self):
        for ledger in ledger_descriptors.payment_ledgers() + ledger_descriptors.reputation_ledgers():
            keys = [l.split("=", 1)[0] for l in _text(ledger).decode().splitlines()]
            self.assertEqual(keys, sorted(keys))

    def test_payments_and_proofs_use_their_own_declaration(self):
        from src.payment_system.contracts.ergo import interface as ergo_payments
        from src.reputation_system.envs import ergo_ledger as reputation_ledger

        self.assertEqual(ergo_payments.ledger(), ledger_descriptors.ergo_payment_ledger())
        self.assertEqual(reputation_ledger(), ledger_descriptors.ergo_reputation_ledger())


@unittest.skipIf(
    IMPORT_ERROR is not None or MANAGER_IMPORT_ERROR is not None,
    f"Missing runtime dependencies: {IMPORT_ERROR or MANAGER_IMPORT_ERROR}",
)
class ForeignLedgerTests(unittest.TestCase):
    def _contract(self, ledger, protocol=None):
        if protocol is None:
            # A protocol that this node knows, so a test of the ledger tests the ledger.
            chain = ledger_descriptors.chain_of(ledger.tags[0]) if ledger.tags else ""
            protocol = ledger_descriptors.payment_protocol(chain)
        return celaut_pb2.Contract(ledger=ledger, protocol=protocol)

    def test_a_contract_on_our_ledger_is_stored(self):
        self.assertTrue(
            manager._accept_contract(self._contract(ledger_descriptors.ergo_payment_ledger()), "p")
        )

    def test_a_contract_with_a_protocol_this_node_does_not_know_is_not_stored(self):
        # #671: the node knows a payment protocol only by the bytes of its formal.
        ledger = ledger_descriptors.ergo_payment_ledger()
        ours = ledger_descriptors.ergo_payment_protocol()
        for formal in (b"", _text(ours) + b"\npayment.extra=1",
                       _text(ledger_descriptors.bitcoin_payment_protocol())):
            other = celaut_pb2.Descriptor(tags=list(ours.tags), prose=ours.prose)
            if formal:
                other.formal.add().text = formal
            with self.subTest(formal=formal[:20]):
                self.assertFalse(manager._accept_contract(self._contract(ledger, other), "p"))

    def test_a_contract_with_our_protocol_under_other_tags_and_prose_is_stored(self):
        ledger = ledger_descriptors.ergo_payment_ledger()
        ours = ledger_descriptors.ergo_payment_protocol()
        other = celaut_pb2.Descriptor(tags=["pay-to-key"], prose="Other words.", formal=ours.formal)
        self.assertTrue(manager._accept_contract(self._contract(ledger, other), "p"))

    def test_a_contract_with_no_protocol_is_not_stored(self):
        contract = celaut_pb2.Contract(ledger=ledger_descriptors.ergo_payment_ledger())
        self.assertFalse(manager._accept_contract(contract, "p"))

    def test_a_contract_tagged_ergo_but_declaring_another_network_is_not(self):
        ledger = ledger_descriptors.ergo_payment_ledger()
        ledger = _replace_text(ledger, b"name=ergo-mainnet", b"name=ergo-testnet")
        self.assertFalse(manager._accept_contract(self._contract(ledger), "p"))

    def test_a_ledger_declaring_only_its_tag_is_not_stored(self):
        # A node from before ledgers were declared: its rate is per whole unit, and
        # read here as per base unit it would be wrong by 10^9 (#467).
        for tag in ("ergo", "bitcoin"):
            legacy = celaut_pb2.Descriptor(tags=[tag])
            self.assertFalse(manager._accept_contract(self._contract(legacy), "p"))
            self.assertIsNone(payment_process._ledger_tag(legacy))

    def test_a_proof_ledger_declaring_only_its_tag_does_not_match(self):
        legacy = celaut_pb2.Descriptor(tags=[ledger_descriptors.ergo_tag()])
        ours = ledger_descriptors.reputation_ledger(ledger_descriptors.ergo_tag())
        same = ledger_descriptors.same_payment_ledger
        self.assertFalse(same(legacy, ours))
        self.assertFalse(same(ours, legacy))
        self.assertFalse(same(legacy, legacy))  # two empty formals agree on nothing
        self.assertTrue(same(ours, ours))

    def test_a_ledger_this_node_does_not_know_is_not_stored(self):
        ledger = celaut_pb2.Descriptor(tags=["dogecoin"])
        ledger.formal.add().text = b"chain=dogecoin"
        self.assertFalse(manager._accept_contract(self._contract(ledger), "p"))

    def test_an_incoming_payment_on_another_ledger_has_no_tag(self):
        ledger = ledger_descriptors.bitcoin_payment_ledger()
        self.assertEqual(payment_process._ledger_tag(ledger), ledger_descriptors.bitcoin_tag())
        ledger = _replace_text(ledger, b"satoshi", b"millisatoshi")
        self.assertIsNone(payment_process._ledger_tag(ledger))


def _configured(**overrides):
    """``ledger_descriptors`` reading a config with ``overrides`` on top of this one's."""
    real = ledger_descriptors.ConfigManager

    class _Config:
        def get(self, key, default=None):
            if key in overrides:
                return overrides[key]
            return real().get(key, default)

    stack = contextlib.ExitStack()
    stack.enter_context(mock.patch.object(ledger_descriptors, "ConfigManager", _Config))
    # ``network_domain.first_block_of`` reads the genesis block of the chain (#741).
    stack.enter_context(mock.patch("src.utils.config.ConfigManager", _Config))
    return stack


@unittest.skipIf(
    IMPORT_ERROR is not None or MANAGER_IMPORT_ERROR is not None,
    f"Missing runtime dependencies: {IMPORT_ERROR or MANAGER_IMPORT_ERROR}",
)
class NetworkFromConfigTests(unittest.TestCase):
    """The network a descriptor declares is the one this node is configured on (#467)."""

    def test_a_node_on_a_network_with_no_file_declares_no_bitcoin_ledger(self):
        # The contract has no file for bitcoin-testnet3. A node on it does not announce
        # a network that it is not on, and it does not pay to mainnet.
        mainnet = ledger_descriptors.bitcoin_payment_ledger()
        with _configured(**{"ledgers.bitcoin.NETWORK": "testnet3"}):
            self.assertIsNone(ledger_descriptors.bitcoin_payment_ledger())
            self.assertEqual(ledger_descriptors.bitcoin_tag(), "bitcoin-testnet3")
            self.assertNotIn("bitcoin-testnet3",
                             [d.tags[0] for d in ledger_descriptors.payment_ledgers()])
            self.assertFalse(manager._accept_contract(
                celaut_pb2.Contract(ledger=mainnet,
                                    protocol=ledger_descriptors.bitcoin_payment_protocol()), "p"))
        self.assertEqual(_formal(mainnet)["name"], "bitcoin-mainnet")

    def test_a_signet_node_declares_the_signet_ledger_and_does_not_store_mainnet(self):
        mainnet = ledger_descriptors.bitcoin_payment_ledger()
        with _configured(**{"ledgers.bitcoin.NETWORK": "signet"}):
            signet = ledger_descriptors.bitcoin_payment_ledger()
            self.assertEqual(list(signet.tags), ["bitcoin-signet"])
            self.assertEqual(_formal(signet)["name"], "bitcoin-signet")
            self.assertFalse(ledger_descriptors.same_payment_ledger(signet, mainnet))
            self.assertFalse(manager._accept_contract(
                celaut_pb2.Contract(ledger=mainnet,
                                    protocol=ledger_descriptors.bitcoin_payment_protocol()), "p"))

    def test_a_node_on_another_ergo_chain_declares_no_ergo_ledger(self):
        mainnet = ledger_descriptors.ergo_payment_ledger()
        with _configured(**{"ledgers.ergo.GENESIS_BLOCK_ID": "AB" * 32}):
            self.assertIsNone(ledger_descriptors.ergo_payment_ledger())
            self.assertIsNone(ledger_descriptors.ergo_reputation_ledger())
            self.assertEqual(ledger_descriptors.reputation_ledgers(), [])
            self.assertFalse(manager._accept_contract(
                celaut_pb2.Contract(ledger=mainnet,
                                    protocol=ledger_descriptors.ergo_payment_protocol()), "p"))

    def test_mainnet_genesis_is_named_mainnet(self):
        from src.reputation_system.contracts.ergo.utils import MAINNET_GENESIS_BLOCK_ID

        with _configured(**{"ledgers.ergo.GENESIS_BLOCK_ID": MAINNET_GENESIS_BLOCK_ID.upper()}):
            self.assertEqual(_formal(ledger_descriptors.ergo_payment_ledger())["name"], "ergo-mainnet")


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class ProtocolCommandLedgerTests(unittest.TestCase):
    def test_our_declaration_lists_every_ledger_per_place(self):
        from src.commands import protocol

        declared = protocol.own_declaration(prose=False)
        ergo, bitcoin = ledger_descriptors.ergo_tag(), ledger_descriptors.bitcoin_tag()
        self.assertEqual([d["tags"] for d in declared["payment_ledgers"]], [[ergo], [bitcoin]])
        self.assertEqual([d["tags"] for d in declared["reputation_ledgers"]], [[ergo]])
        self.assertEqual([d["tags"] for d in declared["payment_protocols"]],
                         [["ergo-p2pk"], ["bitcoin-p2wpkh"]])

    def test_a_peer_ledger_that_differs_is_reported_with_the_key(self):
        from src.commands import protocol

        peer = celaut_pb2.Peer()
        rate = peer.payment_contracts.add()
        rate.contract.ledger.CopyFrom(ledger_descriptors.ergo_payment_ledger())
        rate.contract.protocol.CopyFrom(ledger_descriptors.ergo_payment_protocol())
        rate.contract.ledger.CopyFrom(_replace_text(
            rate.contract.ledger, b"name=ergo-mainnet", b"name=ergo-testnet"))
        report = protocol._compare_ledgers(peer)
        self.assertEqual([r["status"] for r in report],
                         ["differs", "match"])
        self.assertEqual(list(report[0]["formal_difference"]), ["name"])
        self.assertEqual(report[1]["where"], "payment_contracts[0].protocol")


if __name__ == "__main__":
    unittest.main()
