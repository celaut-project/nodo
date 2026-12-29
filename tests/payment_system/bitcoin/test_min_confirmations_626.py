"""The payee states how many confirmations it needs, and a Payable too early is "not yet" (#626).

Before #626 a payer could not know the number, and a `Payable` that came before it set
the deposit token to 'rejected' for good: the transaction paid the node, and no client
got the MU. Between two nodes the payer waited for its *own* number, so a payee that
needs more refused the payment.

Three changes, tested here:

1. The Bitcoin contract states the number in its ``min_confirmations`` attribute
   (``Contract.xattrs``). The formal of the protocol only names the key, so two nodes
   that select different numbers still declare the same protocol.
2. A transaction that carries the token and pays enough, with fewer confirmations than
   the payee needs, raises `PaymentNotConfirmed`. The token stays 'pending', and the
   payer can call again.
3. A node that pays waits for the payee's number, read from the payee's stored
   announcement.

Only mocked chains here. Nothing is signed or sent.
"""
import os
import sqlite3
import unittest
from decimal import Decimal
from unittest import mock

IMPORT_ERROR = None
try:
    from protos import celaut_pb2
    from src.identity.node_identity import parse_component_formal
    from src.payment_system import payee
    from src.payment_system.contracts.bitcoin import interface as btc
    from src.payment_system.contracts.bitcoin.backend import BackendUnavailable
    from src.payment_system.exceptions import NOT_CONFIRMED_YET, PaymentNotConfirmed
    from src.utils import descriptor_file, ledger_descriptors
    from src.utils import descriptor_blocks
    from src.utils.bitcoin_units import script_pubkey_from_address
    from src.utils.config_validation import ConfigValidationError
    from src.utils.contract_xattrs import (
        get_min_confirmations,
        set_min_confirmations,
        set_script,
        set_token_id,
        set_xattr_text,
    )
    from src.utils.payment_protocol import protocol_id, same_payment_protocol
    from tests.parse_stand_in import stand_in
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc

MANAGER_IMPORT_ERROR = None
try:
    from src.manager import manager
    from src.payment_system import payment_process
except Exception as import_exc:  # pragma: no cover - environment-dependent
    MANAGER_IMPORT_ERROR = import_exc

ADDRESS = "bc1qw508d6qejxtdg4y5r3zarvary0c5xw7kv8f3t4"
TOKEN = "deposit-token-626"
KEY = "min_confirmations"
FORMAL_KEY = "payment.xattr.min_confirmations"
TOO_EARLY = "payment.too_early"
OLD_LINE = "payment.min_confirmations"


def _with_min_confirmations(value):
    """``ledger_descriptors`` reading ``MIN_CONFIRMATIONS: value`` from the config."""
    real = ledger_descriptors.ConfigManager

    class _Config:
        def get(self, key, default=None):
            if key == "ledgers.bitcoin.payments.MIN_CONFIRMATIONS":
                return value
            return real().get(key, default)

    return mock.patch.object(ledger_descriptors, "ConfigManager", _Config)


def _protocol():
    """The Bitcoin p2wpkh payment protocol: one fixed formal for every payee (#671)."""
    return ledger_descriptors.bitcoin_payment_protocol()


def _ledger():
    return ledger_descriptors.bitcoin_payment_ledger()


def _with_xattr(text):
    """A payee contract whose ``min_confirmations`` attribute is ``text`` (None: absent)."""
    contract = celaut_pb2.Contract(ledger=_ledger(), protocol=_protocol())
    if text is not None:
        set_xattr_text(contract, KEY, text)
    return contract


def _declaration(min_confirmations):
    """The contract of a payee that needs ``min_confirmations`` (None: it does not say)."""
    if min_confirmations is None:
        return _with_xattr(None)
    contract = _with_xattr(None)
    set_min_confirmations(contract, min_confirmations)
    return contract


def _text(descriptor):
    """The authoring text of a descriptor: its parts, with each reference as an id."""
    return descriptor_file.formal_text(descriptor)


def _formal(protocol):
    return parse_component_formal(_text(protocol))


def _with_formal_line(protocol, line):
    """``protocol`` with the formal line ``line`` added at the end of its last text part."""
    out = celaut_pb2.Descriptor()
    out.CopyFrom(protocol)
    if len(out.parts) and out.parts[-1].WhichOneof("part") == "text":
        out.parts[-1].text = bytes(out.parts[-1].text) + b"\n" + line
    else:
        out.parts.add().text = b"\n" + line
    return out


def _replace_text(descriptor, old: bytes, new: bytes):
    """A copy of ``descriptor`` whose text parts have ``new`` in place of ``old``."""
    copy = celaut_pb2.Descriptor()
    copy.CopyFrom(descriptor)
    for part in copy.parts:
        if part.WhichOneof("part") == "text":
            part.text = bytes(part.text).replace(old, new)
    return copy


def _announced(min_confirmations):
    """The contract that ``btc.init`` stores for this node when it needs ``min_confirmations``."""
    connection = mock.MagicMock()
    with _with_min_confirmations(min_confirmations), \
            mock.patch.object(btc, "_prepare_backend", lambda: None), \
            mock.patch.object(btc, "ensure_receiving_address", lambda: ADDRESS), \
            mock.patch.object(btc, "NETWORK", lambda: "mainnet"), \
            mock.patch.object(btc.sql_connection, "SQLConnection", return_value=connection):
        btc.init()
    return connection.add_contract.call_args.kwargs["contract"]


# ---------------------------------------------------------------------------------
# 1. The declaration
# ---------------------------------------------------------------------------------


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class DeclarationTests(unittest.TestCase):

    def test_the_bitcoin_protocol_states_the_number(self):
        # The formal names the key; the payee states the number in the attribute.
        self.assertIn(FORMAL_KEY, _formal(_protocol()))
        prose = descriptor_file.read(os.path.join(
            descriptor_file.ROOT, "contracts/payment/bitcoin-p2wpkh.descriptor")).prose
        self.assertIn("min_confirmations attribute", prose)
        self.assertEqual(get_min_confirmations(_announced(3)), "3")
        self.assertEqual(ledger_descriptors.declared_min_confirmations(_announced(3)), 3)

    def test_the_number_is_the_one_the_validator_uses(self):
        for configured, declared in ((None, "1"), ("", "1"), (6, "6"), ("4", "4"), (36, "36")):
            with self.subTest(configured=configured):
                self.assertEqual(get_min_confirmations(_announced(configured)), declared)
                with _with_min_confirmations(configured):
                    self.assertEqual(str(btc.MIN_CONFIRMATIONS()), declared)

    def test_a_wrong_number_in_the_config_is_never_read_as_1(self):
        """The load of the config refuses these (``validate_min_confirmations_config``),
        so the node does not start. 0 was read as 1, and the rest as 1 or as ``int()``
        read them; 37 was declared, and every payer refused it."""
        for configured in (0, 37, -1, True, 3.0, "0", "+3", " 3 ", "1_0", "03",
                           "\u0661\u0662", "\u00b2", "soon"):
            with self.subTest(configured=configured):
                with _with_min_confirmations(configured), self.assertRaisesRegex(
                        ConfigValidationError, "ledgers.bitcoin.payments.MIN_CONFIRMATIONS"):
                    btc.MIN_CONFIRMATIONS()
                with self.assertRaises(ConfigValidationError):
                    _announced(configured)

    def test_the_formal_stays_canonical(self):
        keys = [l.split(b"=", 1)[0] for l in _text(_protocol()).split(b"\n")]
        self.assertEqual(keys, sorted(keys))

    def test_ergo_states_no_payee_parameter(self):
        self.assertNotIn(FORMAL_KEY, _formal(ledger_descriptors.ergo_payment_protocol()))

    def test_two_numbers_are_the_same_protocol(self):
        one, three = _declaration(1), _declaration(3)
        self.assertEqual(list(one.protocol.parts), list(three.protocol.parts))
        self.assertNotEqual(get_min_confirmations(one), get_min_confirmations(three))
        self.assertTrue(same_payment_protocol(one.protocol, three.protocol))
        self.assertEqual(protocol_id(one.protocol), protocol_id(three.protocol))

    def test_a_node_from_before_626_is_the_same_protocol(self):
        old = _declaration(None)
        self.assertEqual(get_min_confirmations(old), "")
        self.assertTrue(same_payment_protocol(old.protocol, _declaration(3).protocol))
        self.assertIsNone(ledger_descriptors.declared_min_confirmations(old))
        self.assertIsNone(ledger_descriptors.payee_parameters_reason(old))

    def test_the_too_early_rule_is_not_a_formal_line(self):
        self.assertNotIn(TOO_EARLY, _formal(_protocol()))
        self.assertNotIn(TOO_EARLY, _formal(ledger_descriptors.ergo_payment_protocol()))
        self.assertFalse(hasattr(ledger_descriptors, "PAYEE_PARAMETERS"))

    def test_a_formal_with_a_too_early_line_is_another_protocol(self):
        # No line of the formal is left out of the identity now.
        other = _with_formal_line(_protocol(), TOO_EARLY.encode() + b"=keeps the token pending")
        self.assertIn(TOO_EARLY, _formal(other))
        self.assertFalse(same_payment_protocol(other, _protocol()))
        self.assertFalse(same_payment_protocol(_protocol(), other))

    def test_a_formal_with_a_min_confirmations_line_is_another_protocol(self):
        # The form of the first #626 release: the number as a line of the formal.
        other = _with_formal_line(_protocol(), OLD_LINE.encode() + b"=3")
        self.assertNotEqual(protocol_id(other), protocol_id(_protocol()))
        self.assertFalse(same_payment_protocol(other, _protocol()))
        self.assertIsNone(ledger_descriptors.declared_min_confirmations(
            celaut_pb2.Contract(ledger=_ledger(), protocol=other)))

    def test_every_other_line_is_still_compared_byte_for_byte(self):
        other = _replace_text(_protocol(), b"satoshi", b"millisatoshi")
        self.assertFalse(same_payment_protocol(other, _protocol()))
        empty = celaut_pb2.Descriptor()
        self.assertFalse(same_payment_protocol(empty, _protocol()))

    def test_a_number_a_payer_cannot_wait_for_is_refused(self):
        for bad in ("0", "-1", "abc", "37", "3.5"):
            with self.subTest(value=bad):
                self.assertIsNotNone(ledger_descriptors.payee_parameters_reason(_with_xattr(bad)))
                with self.assertRaises(ValueError):
                    ledger_descriptors.declared_min_confirmations(_with_xattr(bad))
        self.assertEqual(ledger_descriptors.declared_min_confirmations(_declaration(36)), 36)
        self.assertEqual(ledger_descriptors.declared_min_confirmations(_declaration(1)), 1)

    def test_the_number_is_ascii_digits_only(self):
        """Rule 5.2 of ``contract/descriptors/REASON.md``: ``int()`` took each of these."""
        for bad in ("\u0661\u0662", "\u00b2", "+3", " 3 ", "1_0", "03", "007"):
            with self.subTest(value=bad):
                self.assertIsNotNone(ledger_descriptors.payee_parameters_reason(_with_xattr(bad)))
                with self.assertRaisesRegex(ValueError, "is not an integer"):
                    ledger_descriptors.declared_min_confirmations(_with_xattr(bad))
        self.assertEqual(ledger_descriptors.declared_min_confirmations(_with_xattr("3")), 3)
        self.assertEqual(ledger_descriptors.declared_min_confirmations(_with_xattr("10")), 10)


@unittest.skipIf(
    IMPORT_ERROR is not None or MANAGER_IMPORT_ERROR is not None,
    f"Missing runtime dependencies: {IMPORT_ERROR or MANAGER_IMPORT_ERROR}",
)
class DeclarationMatchingTests(unittest.TestCase):
    """The three places a declaration is compared: store, Payable, `nodo protocol`."""

    def test_a_payee_with_another_number_is_stored(self):
        with _with_min_confirmations(1):
            self.assertTrue(manager._accept_contract(_declaration(3), "peer-min-3"))

    def test_a_payee_from_before_626_is_stored(self):
        with _with_min_confirmations(1):
            self.assertTrue(manager._accept_contract(_declaration(None), "old"))

    def test_a_payee_with_an_unusable_number_is_not_stored(self):
        with _with_min_confirmations(1):
            for bad in ("0", "abc", "1000"):
                with self.subTest(value=bad):
                    self.assertFalse(manager._accept_contract(_with_xattr(bad), "p"))

    def test_a_payer_with_another_number_pays_into_our_ledger(self):
        # On a node that needs 3, a Payable from a payer that needs 1 for itself.
        with _with_min_confirmations(3):
            self.assertEqual(payment_process._ledger_tag(_ledger()),
                             ledger_descriptors.bitcoin_tag())

    def test_nodo_protocol_reports_a_match(self):
        from src.commands import protocol

        peer = celaut_pb2.Peer()
        peer.payment_contracts.add().contract.CopyFrom(_declaration(3))
        with _with_min_confirmations(1):
            report = protocol._compare_ledgers(peer)
        self.assertEqual([r["status"] for r in report], ["match", "match"])


# ---------------------------------------------------------------------------------
# 2. The validator
# ---------------------------------------------------------------------------------

def _tx(token=TOKEN, amount_sat=1_000):
    outputs = [{
        "script_hex": script_pubkey_from_address(ADDRESS).hex(),
        "value_sat": amount_sat,
        "op_return": None,
    }]
    if token is not None:
        outputs.append({
            "script_hex": "6a" + f"{len(token):02x}" + token.encode().hex(),
            "value_sat": 0,
            "op_return": token.encode("utf-8"),
        })
    return {"outputs": outputs}


class _Chain:
    """A wallet that knows how many confirmations each transaction has.

    ``list_received(address, n)`` answers like Core's ``listreceivedbyaddress``: the
    transactions with ``n`` confirmations or more, the mempool (0) included for ``n=0``.
    ``mine()`` adds one confirmation to every transaction.
    """

    def __init__(self, transactions):
        self.transactions = {tx_id: dict(tx) for tx_id, tx in transactions.items()}

    def mine(self, blocks=1):
        for tx in self.transactions.values():
            if tx["confirmations"] >= 0:
                tx["confirmations"] += blocks

    def list_received(self, address, min_conf):
        txids = [t for t, tx in self.transactions.items() if tx["confirmations"] >= min_conf]
        return [{"txids": txids}] if txids else []

    def raw_transaction(self, tx_id):
        return self.transactions[tx_id]["body"]

    def tx_status(self, tx_id):
        return {"confirmations": self.transactions[tx_id]["confirmations"]}


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class ValidatorTests(unittest.TestCase):

    def _validate(self, chain, min_conf=3, amount_mu=1_000):
        with mock.patch.object(btc, "backend", return_value=chain), \
                mock.patch.object(btc, "get_wallet_address", return_value=ADDRESS), \
                mock.patch.object(btc.rate, "mu_per_satoshi", return_value=Decimal(1)), \
                mock.patch.object(btc, "NETWORK", lambda: "mainnet"), \
                mock.patch.object(btc, "MIN_CONFIRMATIONS", lambda: min_conf):
            return btc.payment_process_validator(
                amount=amount_mu, token=TOKEN, ledger=ledger_descriptors.bitcoin_tag(),
                script=script_pubkey_from_address(ADDRESS),
            )

    def test_too_few_confirmations_is_not_yet_then_accepted(self):
        chain = _Chain({"tx-1": {"confirmations": 0, "body": _tx()}})
        for have in (0, 1, 2):
            with self.subTest(confirmations=have):
                with self.assertRaises(PaymentNotConfirmed) as caught:
                    self._validate(chain, min_conf=3)
                self.assertIn(NOT_CONFIRMED_YET, str(caught.exception))
                self.assertEqual(caught.exception.confirmations, have)
                self.assertEqual(caught.exception.wanted, 3)
                self.assertEqual(caught.exception.tx_id, "tx-1")
            chain.mine()
        self.assertTrue(self._validate(chain, min_conf=3))

    def test_an_unknown_token_is_still_no(self):
        chain = _Chain({
            "tx-1": {"confirmations": 0, "body": _tx(token="someone-elses")},
            "tx-2": {"confirmations": 5, "body": _tx(token="another")},
        })
        self.assertFalse(self._validate(chain))

    def test_no_transaction_at_all_is_still_no(self):
        self.assertFalse(self._validate(_Chain({})))

    def test_too_little_is_no_however_few_confirmations_it_has(self):
        # More confirmations will not make it pay more.
        chain = _Chain({"tx-1": {"confirmations": 1, "body": _tx(amount_sat=999)}})
        self.assertFalse(self._validate(chain))

    def test_a_replaced_transaction_is_no_not_not_yet(self):
        chain = _Chain({"tx-1": {"confirmations": -1, "body": _tx()}})
        chain.list_received = lambda address, n: [{"txids": ["tx-1"]}] if n == 0 else []
        self.assertFalse(self._validate(chain))

    def test_a_transaction_confirmed_between_the_two_reads_is_accepted(self):
        chain = _Chain({"tx-1": {"confirmations": 2, "body": _tx()}})
        real = chain.list_received

        def list_received(address, n):
            answer = real(address, n)
            if n > 0:
                chain.mine()  # The block arrives right after the first read.
            return answer

        chain.list_received = list_received
        self.assertTrue(self._validate(chain, min_conf=3))

    def test_unknown_confirmations_are_still_not_yet(self):
        chain = _Chain({"tx-1": {"confirmations": 0, "body": _tx()}})

        def tx_status(tx_id):
            raise BackendUnavailable("down")

        chain.tx_status = tx_status
        with self.assertRaises(PaymentNotConfirmed) as caught:
            self._validate(chain)
        self.assertIsNone(caught.exception.confirmations)

    def test_an_unreadable_mempool_is_the_old_no(self):
        chain = _Chain({"tx-1": {"confirmations": 0, "body": _tx()}})
        real = chain.list_received

        def list_received(address, n):
            if n == 0:
                raise BackendUnavailable("down")
            return real(address, n)

        chain.list_received = list_received
        self.assertFalse(self._validate(chain))

    def test_a_confirmed_payment_does_not_read_the_mempool(self):
        chain = mock.Mock(wraps=_Chain({"tx-1": {"confirmations": 3, "body": _tx()}}))
        self.assertTrue(self._validate(chain))
        self.assertEqual([c.args[1] for c in chain.list_received.call_args_list], [3])


@unittest.skipIf(
    IMPORT_ERROR is not None or MANAGER_IMPORT_ERROR is not None,
    f"Missing runtime dependencies: {IMPORT_ERROR or MANAGER_IMPORT_ERROR}",
)
class DepositTokenTests(unittest.TestCase):
    """What `validate_payment_process` does with the token: pending, then payed."""

    def setUp(self):
        from src.database import migrate
        from src.database.sql_connection import SQLConnection

        self.connection = sqlite3.connect(":memory:", check_same_thread=False)
        self.connection.row_factory = sqlite3.Row
        self.addCleanup(self.connection.close)
        migrate.ensure_tables(self.connection.cursor(), ("deposit_tokens",))
        self.sql = SQLConnection()
        saved = SQLConnection._connection
        SQLConnection._connection = self.connection
        self.addCleanup(lambda: setattr(SQLConnection, "_connection", saved))
        # The singleton is shared with the other tests, so the mock is removed at the end.
        patcher = mock.patch.object(self.sql, "record_payment")
        patcher.start()
        self.addCleanup(patcher.stop)
        self.token = self.sql.add_deposit_token(account_id="client-1", status="pending")
        self.credits = []

    def _status(self):
        return self.connection.execute(
            "SELECT status FROM deposit_tokens WHERE id = ?", (self.token,)
        ).fetchone()["status"]

    def _payable(self, check):
        manager_module = mock.MagicMock()
        manager_module.increase_local_balance_for_client.side_effect = \
            lambda account_id, amount_mu, detail=None: self.credits.append(amount_mu) or True
        with mock.patch.object(payment_process, "sc", self.sql), \
                mock.patch.object(payment_process, "_manager_module",
                                  return_value=manager_module), \
                mock.patch.object(payment_process, "_donation_accrual"), \
                mock.patch.object(payment_process, "__check_payment_process",
                                  side_effect=check, create=True):
            return payment_process.validate_payment_process(
                amount=1000, ledger=_ledger(), contract=protocol_id(_protocol()),
                script=b"script", token=self.token,
            )

    def _not_yet(self, *args, **kwargs):
        raise PaymentNotConfirmed(token=self.token, tx_id="tx-1", confirmations=1, wanted=3)

    def test_too_early_keeps_the_token_pending_then_it_is_credited(self):
        with self.assertRaises(PaymentNotConfirmed):
            self._payable(self._not_yet)
        self.assertEqual(self._status(), "pending")
        self.sql.record_payment.assert_not_called()
        self.assertEqual(self.credits, [])

        # The payer calls again, later: the same token is still there to be paid.
        self.assertTrue(self._payable(lambda *a, **k: True))
        self.assertEqual(self._status(), "payed")
        self.assertEqual(self.credits, [1000])
        self.assertEqual(self.sql.record_payment.call_args.kwargs["status"], "accepted")

    def test_a_payment_that_is_not_there_is_still_rejected(self):
        self.assertFalse(self._payable(lambda *a, **k: False))
        self.assertEqual(self._status(), "rejected")
        self.assertEqual(self.sql.record_payment.call_args.kwargs["status"], "rejected")

    def test_the_claim_is_released_after_not_yet(self):
        with self.assertRaises(PaymentNotConfirmed):
            self._payable(self._not_yet)
        self.assertNotIn(self.token, payment_process._deposit_claims)

    def test_end_to_end_through_the_bitcoin_validator(self):
        """`validate_payment_process` → `__check_payment_process` → the Bitcoin validator."""
        from src.payment_system.contracts.registry import MethodKey

        chain = _Chain({"tx-1": {"confirmations": 0, "body": _tx(token=self.token)}})
        key = MethodKey(ledger_descriptors.bitcoin_tag(), btc.CONTRACT_HASH, "BTC")
        envs = mock.MagicMock()
        envs.payment_process_validators.return_value = {key: btc.payment_process_validator}
        manager_module = mock.MagicMock()
        manager_module.increase_local_balance_for_client.return_value = True
        patcher = mock.patch.object(self.sql, "payable_account", return_value=True)
        patcher.start()
        self.addCleanup(patcher.stop)

        def payable():
            with mock.patch.object(payment_process, "sc", self.sql), \
                    mock.patch.object(payment_process, "_payment_envs", return_value=envs), \
                    mock.patch.object(payment_process, "_manager_module",
                                      return_value=manager_module), \
                    mock.patch.object(payment_process, "_donation_accrual"), \
                    mock.patch.object(btc, "backend", return_value=chain), \
                    mock.patch.object(btc, "get_wallet_address", return_value=ADDRESS), \
                    mock.patch.object(btc, "get_wallet_script",
                                      return_value=script_pubkey_from_address(ADDRESS)), \
                    mock.patch.object(btc.rate, "mu_per_satoshi", return_value=Decimal(1)), \
                    mock.patch.object(btc, "NETWORK", lambda: "mainnet"), \
                    mock.patch.object(btc, "MIN_CONFIRMATIONS", lambda: 3), \
                    _with_min_confirmations(3):
                return payment_process.validate_payment_process(
                    amount=1000, ledger=_ledger(), contract=protocol_id(_protocol()),
                    script=script_pubkey_from_address(ADDRESS), token=self.token,
                    asset="BTC",
                )

        for _ in range(3):  # 0, 1 and 2 confirmations
            with self.assertRaises(PaymentNotConfirmed):
                payable()
            self.assertEqual(self._status(), "pending")
            chain.mine()
        self.assertTrue(payable())
        self.assertEqual(self._status(), "payed")


@unittest.skipIf(
    IMPORT_ERROR is not None or MANAGER_IMPORT_ERROR is not None,
    f"Missing runtime dependencies: {IMPORT_ERROR or MANAGER_IMPORT_ERROR}",
)
class GatewayTests(unittest.TestCase):

    def test_payable_answers_failed_precondition_with_the_reason(self):
        import grpc
        from src.gateway import gateway

        class _Aborted(Exception):
            pass

        context = mock.MagicMock()
        context.abort.side_effect = _Aborted
        error = PaymentNotConfirmed(token=TOKEN, tx_id="tx-1", confirmations=0, wanted=3)
        from src.utils.utils import to_amount

        payment = descriptor_blocks.inline(payment_process.payment_message(TOKEN, 1000, _declaration(1)))
        with mock.patch.object(gateway, "parse_with_client_skipping", side_effect=stand_in(payment)), \
                mock.patch("src.gateway.client_gate.require_caller"), \
                mock.patch.object(gateway, "validate_payment_process", side_effect=error):
            with self.assertRaises(_Aborted):
                list(gateway.Gateway.Payable(mock.MagicMock(), iter(()), context))
        code, message = context.abort.call_args.args
        self.assertEqual(code, grpc.StatusCode.FAILED_PRECONDITION)
        self.assertIn(NOT_CONFIRMED_YET, message)


# ---------------------------------------------------------------------------------
# 3. Node to node: the payer waits for the payee's number
# ---------------------------------------------------------------------------------

def _peer_announcing(announced):
    contract = celaut_pb2.Contract()
    contract.CopyFrom(announced)
    set_token_id(contract, "BTC")
    set_script(contract, script_pubkey_from_address(ADDRESS))
    peer = celaut_pb2.Peer()
    peer.payment_contracts.add(contract=contract)
    return peer


def _stored(peer):
    """A stored advertisement: a serialized Signed whose content is the Peer. The body
    holds the bibliography that the references of the contract index."""
    copy = celaut_pb2.Peer()
    copy.CopyFrom(peer)
    entries = descriptor_file.message_bibliography([copy])
    body = celaut_pb2.Signed.Body(content=copy.SerializeToString())
    body.bibliography.extend(entries)
    return celaut_pb2.Signed(body=body.SerializeToString()).SerializeToString()


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class PayerWaitTests(unittest.TestCase):

    def _await(self, payee_contract, own=1, statuses=range(0, 10)):
        chain = mock.Mock()
        chain.tx_status.side_effect = [{"confirmations": c} for c in statuses]
        with mock.patch.object(btc, "MIN_CONFIRMATIONS", lambda: own), \
                mock.patch.object(btc, "WAIT_TX_ATTEMPTS", len(list(statuses))), \
                mock.patch.object(btc, "sleep", lambda _: None), \
                payee.paying(payee_contract):
            btc.await_payment(tx_id="tx-1", script=script_pubkey_from_address(ADDRESS),
                              chain=chain)
        return chain.tx_status.call_count - 1  # confirmations when it stopped

    def test_a_payer_that_needs_1_waits_for_a_payee_that_needs_3(self):
        self.assertEqual(self._await(_declaration(3), own=1), 3)

    def test_a_payer_that_needs_6_does_not_wait_longer_than_a_payee_that_needs_2(self):
        self.assertEqual(self._await(_declaration(2), own=6), 2)

    def test_a_payee_from_before_626_gets_our_own_number(self):
        self.assertEqual(self._await(_declaration(None), own=4), 4)

    def test_no_known_payee_gets_our_own_number(self):
        self.assertEqual(self._await(None, own=2), 2)

    def test_an_unusable_number_gets_our_own_number(self):
        self.assertEqual(self._await(_with_xattr("many"), own=2), 2)

    def test_the_payee_is_only_in_force_inside_the_block(self):
        with payee.paying(_declaration(5)):
            self.assertEqual(get_min_confirmations(payee.contract()), "5")
        self.assertIsNone(payee.contract())

    def test_the_payee_protocol_is_read_from_its_stored_announcement(self):

        connection = mock.MagicMock()
        connection.get_peer_advertisement.return_value = \
            _stored(_peer_announcing(_declaration(3)))
        found = payee.declared_contract("peer-1", ledger_descriptors.bitcoin_tag(),
                                      btc.CONTRACT_HASH, connection=connection)
        self.assertEqual(ledger_descriptors.declared_min_confirmations(found), 3)
        self.assertIsNone(payee.declared_contract("peer-1", "ergo", "", connection=connection))
        self.assertIsNone(payee.declared_contract("peer-1", ledger_descriptors.bitcoin_tag(), "00" * 32,
                                                connection=connection))
        connection.get_peer_advertisement.return_value = None
        self.assertIsNone(payee.declared_contract("peer-1", ledger_descriptors.bitcoin_tag(), "", connection=connection))


@unittest.skipIf(
    IMPORT_ERROR is not None or MANAGER_IMPORT_ERROR is not None,
    f"Missing runtime dependencies: {IMPORT_ERROR or MANAGER_IMPORT_ERROR}",
)
class PayerFlowTests(unittest.TestCase):

    def test_the_payment_process_gives_the_payee_declaration_to_the_contract(self):
        from contextlib import nullcontext
        from src.payment_system.contracts.registry import MethodKey

        contract_hash = btc.CONTRACT_HASH
        method = MethodKey(ledger_descriptors.bitcoin_tag(), contract_hash, "BTC")
        seen = []

        def process_payment(amount, deposit_token, ledger, script):
            seen.append(ledger_descriptors.declared_min_confirmations(payee.contract()))
            return _declaration(1)

        envs = mock.MagicMock()
        envs.available_payment_process.return_value = {method: process_payment}
        envs.check_sender_balances.return_value = {method: lambda amount: True}
        envs.transaction_url_reporting.side_effect = lambda *a, **k: nullcontext()
        envs.transaction_id_reporting.side_effect = lambda *a, **k: nullcontext()
        connection = mock.MagicMock()
        connection.get_peer_advertisement.return_value = \
            _stored(_peer_announcing(_declaration(3)))
        script = script_pubkey_from_address(ADDRESS)
        with mock.patch.object(payment_process, "_payment_envs", return_value=envs), \
                mock.patch.object(payment_process, "sc", connection), \
                mock.patch.object(payment_process, "get_peer_contract_instances",
                                  return_value=iter([(script, ledger_descriptors.bitcoin_tag(), "BTC")])), \
                mock.patch.object(payment_process, "ledger_balancer",
                                  side_effect=lambda ledger_generator: ledger_generator), \
                mock.patch.object(payment_process, "_reputation_interface"), \
                mock.patch.object(payment_process, "__obtain_deposit_token",
                                  return_value=TOKEN, create=True), \
                mock.patch.object(payment_process, "__attempt_payment_communication",
                                  return_value=True, create=True):
            plan = getattr(payment_process, "__peer_payment_process")(
                peer_id="peer-min-3",
                plans=[payment_process.SettlementPlan(
                    contract_hash=contract_hash, ledger_tag=ledger_descriptors.bitcoin_tag(), asset="BTC",
                    amount=1000, peer_amount=1000,
                )],
            )
        self.assertIsNotNone(plan)
        self.assertEqual(seen, [3])
        self.assertIsNone(payee.contract())

    def _communicate(self, answers, attempts=1):
        channel = mock.MagicMock()
        calls = []

        def payable(*args, **kwargs):
            calls.append(1)
            answer = answers[len(calls) - 1]
            if isinstance(answer, Exception):
                raise answer

        reputation = mock.MagicMock()
        manager_module = mock.MagicMock()
        manager_module.get_client_id_on_other_peer.return_value = "client-at-peer"
        with mock.patch.object(payment_process, "__get_channel", return_value=channel,
                               create=True), \
                mock.patch.object(payment_process, "_manager_module",
                                  return_value=manager_module), \
                mock.patch.object(payment_process.BeeClient, "payable", side_effect=payable), \
                mock.patch.object(payment_process, "_reputation_interface",
                                  return_value=reputation), \
                mock.patch.object(payment_process, "sleep"), \
                mock.patch.object(payment_process, "COMMUNICATION_ATTEMPTS", attempts):
            told = getattr(payment_process, "__attempt_payment_communication")(
                "peer-1", 1000, TOKEN, _declaration(1))
        return told, len(calls), reputation

    def test_a_payee_one_block_behind_is_asked_again_without_a_penalty(self):
        behind = Exception("Payment not confirmed yet: transaction tx-1 has 2 ...")
        told, calls, reputation = self._communicate([behind, behind, None])
        self.assertTrue(told)
        self.assertEqual(calls, 3)
        reputation.update_peer_reputation.assert_not_called()

    def test_not_yet_is_asked_again_only_so_many_times(self):
        behind = Exception("Payment not confirmed yet")
        retries = payment_process.NOT_CONFIRMED_RETRIES
        told, calls, reputation = self._communicate([behind] * (retries + 1))
        self.assertFalse(told)
        self.assertEqual(calls, retries + 1)
        self.assertEqual(reputation.update_peer_reputation.call_count, 1)

    def test_another_error_is_still_an_attempt(self):
        told, calls, reputation = self._communicate([Exception("payment not valid")])
        self.assertFalse(told)
        self.assertEqual(calls, 1)
        reputation.update_peer_reputation.assert_called_once()


if __name__ == "__main__":
    unittest.main()
