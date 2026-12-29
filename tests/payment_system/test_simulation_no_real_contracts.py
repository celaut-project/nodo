"""With ``general_flags.SIMULATE_PAYMENTS`` the node uses no payment contract on a chain.

It announces only the simulated contract, does not store a contract of a peer on a chain,
shares no chain with a peer and credits no payment on a chain. Without the flag nothing
changes.
"""
import contextlib
import io
import sqlite3
import unittest
from hashlib import sha3_256
from types import SimpleNamespace
from unittest import mock

IMPORT_ERROR = None
try:
    from tests.config_bootstrap import load_example_config
    load_example_config()
    from protos import celaut_pb2
    from src.commands import pay
    from src.database import migrate
    from src.database.sql_connection import SQLConnection
    from src.manager import manager
    from src.payment_system import ledgers, mu_conversion, payment_process, real_payments
    from src.utils import descriptor_blocks
    from src.payment_system.contracts import registry
    from src.payment_system.contracts.simulator import interface as simulator
    from src.payment_system.real_payments import RealPaymentsBlocked
    from src.utils import descriptor_file, ledger_descriptors
    from src.utils.contract_xattrs import set_script, set_token_id
    from src.utils.payment_protocol import protocol_id
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc

PEER = "peer-1"
SCRIPT = bytes.fromhex("0008cd03" + "77" * 32)


def _flag(on: bool):
    """The value of SIMULATE_PAYMENTS, for each module that reads it."""
    patches = [mock.patch.object(module, "real_payments_blocked", return_value=on)
               for module in (real_payments, ledgers, mu_conversion, payment_process)]
    patches.append(mock.patch.object(
        registry, "is_configured", lambda name: on and name == "simulated"))

    @contextlib.contextmanager
    def apply():
        with contextlib.ExitStack() as stack:
            for patch in patches:
                stack.enter_context(patch)
            yield

    return apply()


def _ergo_contract():
    contract = celaut_pb2.Contract(ledger=ledger_descriptors.ergo_payment_ledger(),
                                   protocol=ledger_descriptors.ergo_payment_protocol())
    set_script(contract, SCRIPT)
    set_token_id(contract, "ERG")
    return contract


def _simulated_contract():
    return simulator.process_payment(1000, "token", "", b"simulated:peer")


def _peer(*contracts):
    """A ``Peer`` as a signed body holds it: references into its bibliography."""
    peer = celaut_pb2.Peer()
    for contract in contracts:
        rate = peer.payment_contracts.add(contract=contract)
        rate.mu_per_unit.n = "1"
    bibliography = descriptor_file.message_bibliography([peer])
    return peer, bibliography


def _method(name: str, demo: bool):
    """A payment method that announces one contract."""
    contract = _simulated_contract() if demo else _ergo_contract()
    return SimpleNamespace(
        LEDGER=name, CONTRACT_HASH=name, asset="", is_demo=demo,
        mu_per_base_unit=lambda: 1,
        ledger=lambda: contract.ledger, protocol=lambda: contract.protocol)


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class NoRealContractsTests(unittest.TestCase):

    def setUp(self):
        conn = sqlite3.connect(":memory:", check_same_thread=False)
        conn.row_factory = sqlite3.Row
        migrate.create_tables(conn.cursor())
        conn.commit()
        self.sc = SQLConnection()
        original = SQLConnection._connection
        SQLConnection._connection = conn
        self.addCleanup(setattr, SQLConnection, "_connection", original)
        self.conn = conn
        conn.execute("INSERT INTO peer (id, advertisement, remote_client_id, balance_mu) "
                     "VALUES (?, ?, '', '0')", (PEER, b""))
        conn.commit()

    def _ledgers_of_peer(self):
        return sorted(row["ledger_tag"] for row in self.sc.get_peer_payment_contracts(PEER))

    def _rows(self):
        return [(r["direction"], r["status"]) for r in
                self.conn.execute("SELECT direction, status FROM payments")]

    def _update(self, *contracts):
        peer, bibliography = _peer(*contracts)
        with mock.patch.object(manager, "sc", self.sc), \
                mock.patch.object(manager, "bibliography_of", return_value=bibliography), \
                mock.patch.object(manager, "_advertisement", return_value=b""), \
                mock.patch.object(manager, "_store_peer_uris", return_value=[]):
            manager.update_peer_instance(peer=peer, peer_id=PEER, signed=celaut_pb2.Signed())

    def test_the_node_announces_only_the_simulated_contract(self):
        methods = {"ergo": _method("ergo", demo=False),
                   "simulated": _method("simulated", demo=True)}
        rows = lambda *args, **kwargs: iter([(SCRIPT, "", "")])
        for on, expected in ((False, 2), (True, 1)):
            with self.subTest(simulation=on), _flag(on), \
                    mock.patch.object(registry, "methods", return_value=methods), \
                    mock.patch.object(ledgers, "get_peer_contract_instances", rows):
                announced = list(ledgers.local_payment_methods())
                self.assertEqual(len(announced), expected)
                self.assertEqual(announced[-1].contract.ledger, simulator.ledger())

    def test_the_node_accepts_no_contract_of_a_peer_on_a_chain(self):
        for on in (False, True):
            with self.subTest(simulation=on), _flag(on):
                self.assertEqual(manager._accept_contract(_ergo_contract(), PEER), not on)
                self.assertEqual(manager._accept_contract(_simulated_contract(), PEER), on)

    def test_a_peer_that_starts_to_simulate_loses_its_contract_on_a_chain(self):
        with _flag(False):
            self._update(_ergo_contract())
            self.assertEqual(self._ledgers_of_peer(), ["ergo-mainnet"])
            self._update(_simulated_contract())
        # This node does not simulate, so it stores no simulated contract either.
        self.assertEqual(self._ledgers_of_peer(), [])

    def test_a_simulating_node_keeps_the_stored_contract_and_does_not_use_it(self):
        with _flag(False):
            self._update(_ergo_contract())
        with _flag(True):
            self._update(_ergo_contract(), _simulated_contract())
            self.assertEqual(self._ledgers_of_peer(), ["ergo-mainnet", "simulated"])

        peer_rows = self.sc.get_peer_payment_contracts(PEER)
        ergo_key = (peer_rows[0]["ledger"], peer_rows[0]["contract_hash"], "ERG")
        with _flag(True), mock.patch.object(registry, "methods", return_value={}):
            with self.assertRaisesRegex(ValueError, "SIMULATE_PAYMENTS is on"):
                mu_conversion.matching_payment_systems(PEER, connection=self.sc)
        with _flag(False), \
                mock.patch.object(mu_conversion, "_local_rates", return_value={ergo_key: 1}):
            systems = mu_conversion.matching_payment_systems(PEER, connection=self.sc)
        self.assertIn("ergo-mainnet", [system.ledger_tag for system in systems])

    def test_nodo_pay_stops_before_the_wallet_and_the_peer(self):
        output = io.StringIO()
        with _flag(True), mock.patch.object(pay, "_method_for") as method, \
                contextlib.redirect_stdout(output):
            self.assertFalse(pay.pay(PEER, "1", ledger="ergo"))
        method.assert_not_called()
        self.assertIn("SIMULATE_PAYMENTS is on", output.getvalue())

    def _claim(self, contract, validator, token):
        payment = descriptor_blocks.inline(payment_process.payment_message(token, 1000, contract))
        ledger_tag = payment_process._ledger_tag(payment.contract.ledger, payment.bibliography)
        key = registry.MethodKey(ledger_tag, sha3_256(protocol_id(contract.protocol)).hexdigest(),
                                 "ERG")
        envs = mock.MagicMock()
        envs.payment_process_validators.return_value = {key: validator}
        with mock.patch.object(payment_process, "sc", self.sc), \
                mock.patch.object(payment_process, "_payment_envs", return_value=envs), \
                mock.patch.object(payment_process, "_donation_accrual"), \
                mock.patch.object(payment_process, "_manager_module"):
            return payment_process.validate_payment_process(
                amount=1000, ledger=payment.contract.ledger,
                contract=protocol_id(contract.protocol), script=SCRIPT, token=token,
                asset="ERG", bibliography=payment.bibliography)

    def test_a_payment_on_a_chain_is_refused_and_its_token_stays_pending(self):
        validator = mock.Mock(return_value=True)
        with mock.patch.object(self.sc, "payable_account", return_value=True):
            token = self.sc.add_deposit_token(account_id="client-1", status="pending")
            with _flag(True):
                for _ in range(3):  # The payer calls again.
                    with self.assertRaisesRegex(RealPaymentsBlocked, "not credited"):
                        self._claim(_ergo_contract(), validator, token)
            validator.assert_not_called()
            self.assertEqual(self._rows(), [("in", "rejected")])
            self.assertTrue(self.sc.deposit_token_exists(token_id=token, status="pending"))

            # The flag is off again before the token expires: the payment is credited.
            with _flag(False):
                self.assertTrue(self._claim(_ergo_contract(), validator, token))
        validator.assert_called_once()

    def test_a_payment_sent_before_the_flag_is_still_told_to_the_peer(self):
        self.sc.record_payment(
            direction="out", status="broadcast", amount_mu=1000, peer_amount_mu=2000,
            tx_id="ab" * 32, peer_id=PEER, deposit_token="token", ledger="ergo-mainnet",
            contract_hash="cd" * 32, token_id="ERG", address=SCRIPT.hex())
        key = registry.MethodKey("ergo-mainnet", "cd" * 32, "ERG")
        awaiter = mock.Mock(return_value=_ergo_contract())
        envs = mock.MagicMock()
        envs.deposit_token_ttls.return_value = {key: 3600}
        envs.payment_awaiters.return_value = {key: awaiter}
        row = self.sc.outgoing_payments_to_resume()[0]
        with _flag(True), mock.patch.object(payment_process, "sc", self.sc), \
                mock.patch.object(payment_process, "_payment_envs", return_value=envs), \
                mock.patch.object(payment_process, "_reputation_interface"), \
                mock.patch.object(payment_process, "__attempt_payment_communication",
                                  return_value=True) as payable:
            getattr(payment_process, "_resume_outgoing_payment")(row)
        payable.assert_called_once()
        self.assertEqual(self._rows(), [("out", "communicated")])


if __name__ == "__main__":
    unittest.main()
