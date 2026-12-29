"""Two nodes pay each other with the simulated contract only when both of them simulate (#871).

With ``general_flags.SIMULATE_PAYMENTS`` a node announces the simulated contract, stores the
one of a peer and accepts a payment on it. Without it, it does none of these.
tests/test_two_nodes_e2e.py does the same with two nodes.
"""
import unittest
from unittest import mock

IMPORT_ERROR = None
try:
    from tests.config_bootstrap import load_example_config
    load_example_config()
    from src.manager import manager
    from src.payment_system import ledgers, payment_process
    from src.utils import descriptor_blocks
    from src.payment_system.contracts import registry
    from src.payment_system.contracts.simulator import interface as simulator
    from src.utils.payment_protocol import protocol_id
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc

SCRIPT = b"simulated:payee"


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
                mock.patch.object(ledgers, "get_peer_contract_instances",
                                  return_value=iter([(SCRIPT, "simulated", "")])), \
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

    def test_a_node_announces_the_contract_only_when_it_simulates(self):
        row = iter([(SCRIPT, "simulated", "")])
        for enabled in (False, True):
            with self.subTest(simulation=enabled), _simulation(enabled), \
                    mock.patch.object(ledgers, "get_peer_contract_instances",
                                      return_value=row):
                announced = list(ledgers.local_payment_methods())
            self.assertEqual(len(announced), int(enabled))
        self.assertEqual(announced[0].mu_per_unit.n, "1")

    def test_a_node_stores_the_contract_of_a_peer_only_when_it_simulates(self):
        contract = simulator.process_payment(1000, "token", "", SCRIPT)
        for enabled in (False, True):
            with self.subTest(simulation=enabled), _simulation(enabled):
                self.assertEqual(manager._accept_contract(contract, "peer-1"), enabled)

    def test_a_node_accepts_a_simulated_payment_only_when_it_simulates(self):
        contract = simulator.process_payment(1000, "token", "", SCRIPT)
        for enabled in (False, True):
            with self.subTest(simulation=enabled):
                connection = mock.MagicMock()
                connection.deposit_token_exists.return_value = True
                connection.account_id_from_deposit_token.return_value = "client"
                with _simulation(enabled), \
                        mock.patch.object(payment_process, "sc", connection), \
                        mock.patch.object(payment_process, "_donation_accrual"), \
                        mock.patch.object(payment_process, "_manager_module") as manager_module:
                    payment = descriptor_blocks.inline(payment_process.payment_message("token", 1000, contract))
                    accepted = payment_process.validate_payment_process(
                        amount=1000, ledger=payment.contract.ledger,
                        contract=protocol_id(simulator.protocol()), script=SCRIPT,
                        token="token", bibliography=payment.bibliography,
                    )
                self.assertEqual(bool(accepted), enabled)
                credit = manager_module.return_value.increase_local_balance_for_client
                self.assertEqual(credit.call_count, int(enabled))

    def test_the_rate_of_a_chain_comes_before_the_simulated_one(self):
        self.assertEqual(registry.CANDIDATES[-1].name, "simulated")


if __name__ == "__main__":
    unittest.main()
