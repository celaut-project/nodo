"""`Payment.xattrs`: the values of a payment that the payer sends (#726).

The formal of the protocol of the payment contract defines the keys
(`payment.payer_xattr.keys`). A node refuses a key that the formal does not define, and
gives the values to the validator of the payment method.
"""
import sqlite3
import unittest
from unittest import mock

IMPORT_ERROR = None
try:
    from tests.config_bootstrap import load_example_config
    load_example_config()
    from protos import celaut_pb2
    from src.database import migrate
    from src.database.sql_connection import SQLConnection
    from src.payment_system import payment_process
    from src.payment_system.contracts.registry import MethodKey
    from src.utils import ledger_descriptors
    from src.utils.contract_xattrs import set_script, set_token_id
    from src.utils.payment_protocol import payer_xattr_keys, unknown_payer_xattrs
    from src.utils.utils import to_amount
    from tests.bibliography_helper import with_bibliography
    from tests.parse_stand_in import stand_in
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc

TOKEN = "deposit-token-1"
SCRIPT = bytes.fromhex("0008cd03" + "77" * 32)


def _protocol(payer_keys=None):
    protocol = celaut_pb2.Descriptor()
    protocol.CopyFrom(ledger_descriptors.ergo_payment_protocol())
    if payer_keys is not None:
        # The formal is a list of parts in normal form: the line joins the last text part,
        # or is a new text part after a reference.
        line = b"\npayment.payer_xattr.keys=" + ", ".join(payer_keys).encode()
        parts = protocol.parts
        if len(parts) and parts[-1].WhichOneof("part") == "text":
            parts[-1].text = bytes(parts[-1].text) + line
        else:
            parts.add(text=line)
    return protocol


def _entries(**values):
    return [celaut_pb2.BytesKeyValue(key=key, value=value)
            for key, value in sorted(values.items())]


def _payment(protocol, xattrs=()):
    contract = celaut_pb2.Contract(ledger=ledger_descriptors.ergo_payment_ledger(),
                                   protocol=protocol)
    set_token_id(contract, "ERG")
    set_script(contract, SCRIPT)
    payment = celaut_pb2.Payment(deposit_token=TOKEN, amount=to_amount(1000),
                                 contract=contract, xattrs=list(xattrs))
    # The references of the contract index Payment.bibliography, as a payer sends them.
    return with_bibliography(payment)


@unittest.skipIf(IMPORT_ERROR is not None, f"imports unavailable: {IMPORT_ERROR}")
class PayerXattrKeysTests(unittest.TestCase):

    def test_the_protocols_that_exist_list_none(self):
        self.assertEqual(payer_xattr_keys(ledger_descriptors.ergo_payment_protocol()), frozenset())
        self.assertEqual(payer_xattr_keys(ledger_descriptors.bitcoin_payment_protocol()), frozenset())

    def test_a_formal_lists_its_keys(self):
        self.assertEqual(payer_xattr_keys(_protocol(["note", "channel"])),
                         frozenset({"note", "channel"}))

    def test_a_key_that_the_formal_does_not_define_is_unknown(self):
        self.assertEqual(unknown_payer_xattrs(_protocol(["note"]), _entries(note=b"1", other=b"2")),
                         ["other"])
        self.assertEqual(unknown_payer_xattrs(_protocol(), _entries(note=b"1")), ["note"])
        self.assertEqual(unknown_payer_xattrs(_protocol(), []), [])

    def test_the_field_is_field_4_of_payment(self):
        self.assertEqual(celaut_pb2.Payment.DESCRIPTOR.fields_by_name["xattrs"].number, 4)


@unittest.skipIf(IMPORT_ERROR is not None, f"imports unavailable: {IMPORT_ERROR}")
class PayableXattrsTests(unittest.TestCase):

    def _payable(self, payment):
        from src.gateway import gateway
        with mock.patch.object(gateway, "parse_with_client_skipping", side_effect=stand_in(payment)), \
                mock.patch("src.gateway.client_gate.require_caller"), \
                mock.patch.object(gateway, "validate_payment_process",
                                  return_value=True) as validate:
            list(gateway.Gateway.Payable(mock.MagicMock(), iter(()), mock.MagicMock()))
        return validate

    def test_a_payment_with_no_xattrs_behaves_as_before(self):
        validate = self._payable(_payment(_protocol()))
        validate.assert_called_once()
        self.assertEqual(list(validate.call_args.kwargs["xattrs"]), [])

    def test_a_payment_with_an_unknown_key_is_refused(self):
        with mock.patch("src.gateway.gateway.validate_payment_process") as validate, \
                self.assertRaises(Exception) as refused:
            self._payable(_payment(_protocol(), _entries(note=b"1")))
        self.assertIn("note", str(refused.exception))
        validate.assert_not_called()

    def test_a_key_that_the_formal_defines_goes_to_the_validation(self):
        validate = self._payable(_payment(_protocol(["note"]), _entries(note=b"abc")))
        sent = {entry.key: entry.value for entry in validate.call_args.kwargs["xattrs"]}
        self.assertEqual(sent, {"note": b"abc"})


@unittest.skipIf(IMPORT_ERROR is not None, f"imports unavailable: {IMPORT_ERROR}")
class ValidatorReceivesXattrsTests(unittest.TestCase):

    def setUp(self):
        connection = sqlite3.connect(":memory:", check_same_thread=False)
        connection.row_factory = sqlite3.Row
        self.addCleanup(connection.close)
        migrate.ensure_tables(connection.cursor(), ("deposit_tokens",))
        self.sql = SQLConnection()
        saved = SQLConnection._connection
        SQLConnection._connection = connection
        self.addCleanup(lambda: setattr(SQLConnection, "_connection", saved))
        # `SQLConnection` is one object for the whole process: the mock must not stay on it.
        patcher = mock.patch.object(self.sql, "record_payment")
        patcher.start()
        self.addCleanup(patcher.stop)
        self.token = self.sql.add_deposit_token(account_id="client-1", status="pending")

    def _validate(self, validator, xattrs):
        from hashlib import sha3_256
        contract = b"contract"
        key = MethodKey("ergo", sha3_256(contract).hexdigest(), "ERG")
        envs = mock.MagicMock()
        envs.payment_process_validators.return_value = {key: validator}
        manager = mock.MagicMock()
        manager.increase_local_balance_for_client.return_value = True
        ledger = ledger_descriptors.ergo_payment_ledger()
        with mock.patch.object(payment_process, "sc", self.sql), \
                mock.patch.object(payment_process, "_payment_envs", return_value=envs), \
                mock.patch.object(payment_process, "_ledger_tag", return_value="ergo"), \
                mock.patch.object(payment_process, "_manager_module", return_value=manager), \
                mock.patch.object(payment_process, "_donation_accrual"), \
                mock.patch.object(self.sql, "payable_account", return_value=True):
            return payment_process.validate_payment_process(
                amount=1000, ledger=ledger, contract=contract, script=SCRIPT,
                token=self.token, asset="ERG", xattrs=xattrs)

    def test_the_validator_gets_the_values_that_the_payer_sent(self):
        validator = mock.MagicMock(return_value=True)
        self.assertTrue(self._validate(validator, _entries(note=b"abc", other=b"x")))
        validator.assert_called_once_with(1000, self.token, "ergo", SCRIPT,
                                          {"note": b"abc", "other": b"x"})

    def test_the_validator_gets_an_empty_dict_without_xattrs(self):
        validator = mock.MagicMock(return_value=True)
        self.assertTrue(self._validate(validator, ()))
        validator.assert_called_once_with(1000, self.token, "ergo", SCRIPT, {})

    def test_every_validator_takes_the_fifth_parameter(self):
        import inspect
        from src.payment_system.contracts.bitcoin import interface as bitcoin
        from src.payment_system.contracts.ergo import interface as ergo
        from src.payment_system.contracts.simulator import interface as simulator
        for module in (ergo, bitcoin, simulator):
            names = list(inspect.signature(module.payment_process_validator).parameters)
            self.assertEqual(names, ["amount", "token", "ledger", "script", "xattrs"], module)

    def test_the_ergo_validator_gives_the_values_to_the_check_and_ignores_them(self):
        from src.payment_system.contracts.ergo import interface as ergo
        with mock.patch.object(ergo, "ledger_tag", return_value="ergo"), \
                mock.patch.object(ergo, "get_wallet_address", return_value="other"):
            # A refusal for the wrong wallet, with the fifth parameter accepted.
            self.assertFalse(ergo.payment_process_validator(
                1, "t", "ergo", SCRIPT, {"note": b"1"}))


if __name__ == "__main__":
    unittest.main()
