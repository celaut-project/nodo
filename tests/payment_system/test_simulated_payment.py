"""A node must not send a simulated payment to a peer (#871).

A node never announces the simulated payment and never accepts it from a different node
(``ledgers/simulated.descriptor``). A payer that has no payment system in common with a peer
must not use it: the peer refuses it, and the payer then lowers the reputation of the peer.
"""
import unittest
from unittest import mock

IMPORT_ERROR = None
try:
    from tests.config_bootstrap import load_example_config
    load_example_config()
    from src.payment_system import payment_process
    from src.payment_system.contracts import registry
    from src.payment_system.contracts.simulator import interface as simulator
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc

SCRIPT = b"simulated-wallet"


def _simulation(enabled: bool):
    """This node offers the simulated contract or nothing. No chain is configured."""
    return mock.patch.object(
        registry, "is_configured", lambda name: enabled and name == "simulated")


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class SimulatedPaymentTests(unittest.TestCase):

    def test_the_payer_sends_nothing_to_a_peer_with_no_common_payment_system(self):
        connection = mock.MagicMock()
        connection.get_peer_payment_contracts.return_value = []
        with _simulation(True), \
                mock.patch.object(payment_process, "sc", connection), \
                mock.patch.object(payment_process, "get_peer_contract_instances",
                                  return_value=iter([])), \
                mock.patch.object(payment_process, "_reputation_interface") as reputation, \
                mock.patch.object(payment_process, "__obtain_deposit_token",
                                  return_value="token") as token, \
                mock.patch.object(payment_process, "__attempt_payment_communication",
                                  return_value=False) as payable:
            reason = payment_process.deposit_refusal_reason("peer-1", 1000)
            paid = payment_process.increase_deposit_on_peer("peer-1", 1000)

        self.assertFalse(paid)
        self.assertIn("no common payment system", reason or "")
        token.assert_not_called()
        payable.assert_not_called()
        reputation.assert_not_called()

    def test_a_node_refuses_a_simulated_payment_with_and_without_simulation(self):
        contract = simulator.process_payment(1000, "token", "", SCRIPT)
        for enabled in (False, True):
            with self.subTest(simulation=enabled):
                connection = mock.MagicMock()
                connection.deposit_token_exists.return_value = True
                connection.account_id_from_deposit_token.return_value = "client"
                with _simulation(enabled), \
                        mock.patch.object(payment_process, "sc", connection), \
                        mock.patch.object(payment_process, "_manager_module") as manager:
                    payment = payment_process.payment_message("token", 1000, contract)
                    accepted = payment_process.validate_payment_process(
                        amount=1000, ledger=payment.contract.ledger,
                        contract=simulator.protocol().SerializeToString(), script=SCRIPT,
                        token="token", bibliography=payment.bibliography,
                    )
                self.assertFalse(accepted)
                manager.return_value.increase_local_balance_for_client.assert_not_called()


if __name__ == "__main__":
    unittest.main()
