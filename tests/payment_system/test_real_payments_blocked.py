"""With ``general_flags.SIMULATE_PAYMENTS`` no money leaves the node (#871).

One test for each function that signs a transaction on a chain.
test_simulation_no_real_contracts.py tests the contracts.
"""
import unittest
from unittest import mock

IMPORT_ERROR = None
try:
    from tests.config_bootstrap import load_example_config
    load_example_config()
    from src.payment_system import real_payments
    from src.payment_system.contracts.bitcoin import backend, explorer
    from src.payment_system.contracts.ergo import interface as ergo
    from src.payment_system.real_payments import RealPaymentsBlocked
    from src.reputation_system.contracts.ergo import transaction
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class RealPaymentsBlockedTests(unittest.TestCase):

    def setUp(self):
        patcher = mock.patch.object(real_payments, "real_payments_blocked", return_value=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_an_ergo_payment_to_a_peer(self):
        for asset in (None, mock.Mock()):
            with self.subTest(token=asset is not None), \
                    mock.patch.object(ergo, "_ergo_runtime") as runtime:
                with self.assertRaises(RealPaymentsBlocked):
                    ergo._settle(amount=10**9, deposit_token="token", ledger="ergo-mainnet",
                                 script=b"script", asset=asset)
                runtime.assert_not_called()

    def test_an_ergo_sweep_or_donation(self):
        with mock.patch.object(ergo, "_ergo_runtime") as runtime:
            with self.assertRaises(RealPaymentsBlocked):
                ergo._send_assets([("address", 10**9, [])], 1000000)
        runtime.assert_not_called()

    def test_a_bitcoin_core_transaction(self):
        node = mock.MagicMock(spec_set=["_call"])
        with self.assertRaises(RealPaymentsBlocked):
            backend.ChainBackend.send_many(node, [("address", 1000)])
        node._call.assert_not_called()

    def test_a_bitcoin_explorer_transaction(self):
        node = mock.MagicMock()
        with mock.patch.object(explorer.signer, "build_transaction") as build:
            with self.assertRaises(RealPaymentsBlocked):
                explorer.ExplorerBackend.send_many(
                    node, [("address", 1000)], fee_rate_sat_vb=1.0)
        build.assert_not_called()
        node._post.assert_not_called()

    def test_a_reputation_proof(self):
        create = getattr(transaction, "__create_reputation_proof_tx")
        with mock.patch.object(transaction, "require_java_module") as java:
            with self.assertRaises(RealPaymentsBlocked):
                create("http://node", "mnemonic", None, [(None, 1, None)])
        java.assert_not_called()


if __name__ == "__main__":
    unittest.main()
