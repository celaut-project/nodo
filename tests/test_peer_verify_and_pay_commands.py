"""Unit tests for the `pay` dev command.

These pin the command wiring — arg handling, reuse of the existing reputation /
payment primitives, and the safety guards — with everything on-chain / gRPC
mocked. No JVM, no network, no broadcast. The command `verify_reputation` is removed
with the owner attestation (REASON 6.8), and its tests with it.
"""

import io
import unittest
from contextlib import redirect_stdout
from unittest import mock


from protos import celaut_pb2
from src.payment_system.mu_conversion import MatchingPaymentSystem
from src.utils.config import ConfigManager
from src.utils.contract_xattrs import get_token_id, set_token_id
from src.utils.ledger_descriptors import ergo_payment_protocol, ergo_tag
from src.utils.payment_protocol import protocol_hash


from src.commands import pay as pv


# The peer shares Ergo with us, at the shipped rate on both sides.
PAY_SYSTEM = MatchingPaymentSystem(
    ledger_tag=ergo_tag(),
    contract_hash=protocol_hash(ergo_payment_protocol()),
    local_mu_per_unit=1_000_000_000,
    peer_mu_per_unit=1_000_000_000,
    asset="ERG",
)


class PayCommandTests(unittest.TestCase):
    """`pay(peer_id, amount_erg)` reuses the single-wallet payment flow and, on
    success, reads back this node's balance registered on the peer."""

    def test_the_amount_is_converted_through_the_contracts_own_rate(self):
        """1 MU == 1 nanoERG by default, so 2 ERG is exactly 2e9 MU.

        Converted through `mu_per_unit()` -- the same figure peers are told as
        `ContractRate` -- so what the operator types and what the peer credits are
        related by one number rather than by two conversions that can disagree.
        """
        from src.payment_system.contracts.ergo import interface as ergo

        self.assertEqual(pv._amount_to_mu(ergo, "2"), 2_000_000_000)

    def test_each_ledger_reads_the_amount_in_its_own_unit(self):
        # The same typed string means different money on different chains, which is
        # exactly why --ledger exists once a node offers more than one.
        contract = mock.Mock()
        contract.mu_per_unit.return_value = 200_000_000_000_000  # MU per whole BTC
        contract.NATIVE_ASSET = "BTC"
        self.assertEqual(pv._amount_to_mu(contract, "0.001"), 200_000_000_000)

    def test_an_amount_that_is_not_a_whole_number_of_mu_is_refused(self):
        # MU is the unit of account; there is nothing smaller to express, so a figure
        # that would need a fraction of one is refused rather than rounded.
        contract = mock.Mock()
        contract.mu_per_unit.return_value = 10
        contract.NATIVE_ASSET = "BTC"
        with self.assertRaisesRegex(ValueError, "whole number of MU"):
            pv._amount_to_mu(contract, "0.05")

    def test_several_payment_methods_without_a_selector_is_refused(self):
        """Two methods are two currencies, so the amount is ambiguous.

        Guessing would move money nobody named. See
        tests/test_payment_method_selector.py for the asset dimension of the same
        question, which is where a ledger stops being a sufficient answer.
        """
        from tests.test_payment_method_selector import method, offering

        first, second = method("ergo", "ERG"), method("bitcoin", "BTC")
        with offering(first, second):
            contract, refusal = pv._method_for(None, None, None)
        self.assertIsNone(contract)
        self.assertIn("--payment-method", refusal)

    def test_a_named_ledger_the_node_does_not_offer_is_refused_by_name(self):
        from tests.test_payment_method_selector import method, offering

        only = method("ergo", "ERG")
        with offering(only):
            contract, refusal = pv._method_for("bitcoin", None, None)
            self.assertIsNone(contract)
            self.assertIn("ergo", refusal)
            # And the one it does offer needs no flag at all.
            self.assertIs(pv._method_for(None, None, None)[0], only)

    def test_rejects_invalid_amount(self):
        self.assertFalse(pv.pay("peer-1", "not-a-number"))

    def _wire(self, balance_ok, scripts, paid, readback=None):
        """Patch the deferred payment/ledger imports the command pulls at call time.

        ``readback`` optionally patches ``pay._read_peer_balance`` so the post-payment
        readback is deterministic without a real DB. It is a list consumed as
        successive return values (before, after)."""
        import src.payment_system.contracts.ergo.interface as ergo_iface
        import src.payment_system.payment_process as payment_process
        import src.database.access_functions.ledgers as ledgers
        from src.payment_system.contracts.registry import PaymentMethod

        # A fresh iterator per call, not one shared: the command asks for the peer's
        # instances, and so does the advertisement read behind `deposit_refusal_reason`.
        # A single `iter(...)` is exhausted by whoever gets there first.
        rows = list(scripts)
        patches = [
            mock.patch.object(ergo_iface, "check_sender_balance",
                              return_value=balance_ok),
            mock.patch.object(ledgers, "get_peer_contract_instances",
                              side_effect=lambda *a, **k: iter(list(rows))),
            mock.patch.object(payment_process, "increase_deposit_on_peer",
                              return_value=paid),
            # The peer shares Ergo with us, at the same rate. Patched rather than left
            # to the catalogue: this is a test about the command, and resolving a real
            # payment system would need advertised rows on both sides.
            mock.patch("src.payment_system.mu_conversion.matching_payment_systems",
                       return_value=[PAY_SYSTEM]),
            # Ergo's native method, whatever the machine running the tests can reach:
            # the registry only offers a ledger whose runtime answers, and the payment
            # guards below are the ones the patches above stand in for.
            mock.patch.object(pv, "_method_for",
                              return_value=(PaymentMethod(ergo_iface, "ERG"), None)),
        ]
        if readback is not None:
            patches.append(
                mock.patch.object(pv, "_read_peer_balance", side_effect=list(readback))
            )
        return patches

    def _run(self, balance_ok, scripts, paid, readback=None, capture=False):
        for p in self._wire(balance_ok, scripts, paid, readback):
            p.start()
        self.addCleanup(mock.patch.stopall)
        buf = io.StringIO()
        if capture:
            with redirect_stdout(buf):
                result = pv.pay("peer-1", "1")
            return result, buf.getvalue()
        return pv.pay("peer-1", "1")

    def test_stops_cleanly_on_insufficient_balance(self):
        # No funded wallet -> stop before touching the payment flow.
        self.assertFalse(self._run(balance_ok=False, scripts=[(b"s", object())], paid=True))

    def test_stops_cleanly_when_peer_has_no_contract(self):
        self.assertFalse(self._run(balance_ok=True, scripts=[], paid=True))

    def test_pass_when_payment_completes(self):
        # balance readback stubbed: (before, after) -> it grew by the paid amount.
        before = (5_000, 1000, "2026-07-31T09:00:00")
        after = (7_000, 1000, "2026-07-31T10:00:00")
        self.assertTrue(
            self._run(balance_ok=True, scripts=[(b"s", object())], paid=True,
                      readback=[before, after])
        )

    def test_fail_when_payment_not_accepted(self):
        self.assertFalse(self._run(balance_ok=True, scripts=[(b"s", object())], paid=False))

    def test_prints_balance_readback_on_successful_pay(self):
        # The whole point of the command post-rework: after a successful pay it
        # reads back and prints THIS node's balance registered on the peer.
        before = (5_000, 1000, "2026-07-31T09:00:00")
        after = (7_000, 1000, "2026-07-31T10:00:00")
        result, out = self._run(
            balance_ok=True, scripts=[(b"s", object())], paid=True,
            readback=[before, after], capture=True,
        )
        self.assertTrue(result)
        self.assertIn("now credits you", out)
        self.assertIn("since before this payment", out)
        # And it must NOT claim a local (payer-side) verify happened.
        self.assertNotIn("VERIFIED", out)

    def test_prints_transaction_url_when_payment_reports_it(self):
        before = (5_000, 1000, "2026-07-31T09:00:00")
        after = (7_000, 1000, "2026-07-31T10:00:00")
        transaction_url = "https://sigmaspace.io/en/transaction/abc123"

        patches = self._wire(True, [(b"s", object())], True, [before, after])
        for patch in patches:
            patch.start()
        self.addCleanup(mock.patch.stopall)

        import src.payment_system.payment_process as payment_process
        payment_process.increase_deposit_on_peer.side_effect = (
            lambda **kwargs: kwargs["on_transaction_url"](transaction_url) or True
        )
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertTrue(pv.pay("peer-1", "1"))

        self.assertIn(f"Transaction URL: {transaction_url}", buf.getvalue())

    def test_paying_line_is_in_erg_and_shows_no_internal_unit(self):
        """The operator asked to pay in ERG and should read ERG back.

        This replaces a regression test that asserted the line sci-formatted a ~1e63
        gas integer. That number existed only because the unit was undefined; with the
        peg there is nothing monstrous left to format, and MU must not surface here.
        """
        before = (5_000, 1000, "2026-07-31T09:00:00")
        after = (7_000, 1000, "2026-07-31T10:00:00")
        # The default display unit is MU: this operator reads ERG.
        config = ConfigManager()
        real_get = config.get
        with mock.patch.object(config, "get", side_effect=lambda key, default=None: (
                "erg" if key == "ui.DISPLAY_UNIT" else real_get(key, default))):
            _result, out = self._run(
                balance_ok=True, scripts=[(b"s", object())], paid=True,
                readback=[before, after], capture=True,
            )
        self.assertIn("Paying 1 ERG to peer peer-1", out)
        self.assertNotIn("MU", out)
        self.assertNotIn("gas", out)
        # The readback is ERG too: 7000 MU is 0.000007 ERG.
        self.assertIn("0.000007 ERG", out)


if __name__ == "__main__":
    unittest.main()
