"""A Payment holds its own bibliography, and a payee reads it and nothing else.

The contract of a Payment has two descriptors: the ledger and the payment protocol. Their
references index ``Payment.bibliography``. The payer chooses the order of that list, and
the order has no meaning. These tests pin that a payee reads the payment right with a list
in any order, and refuses a list that breaks a rule. They also pin that the payee does not
read a reference as an index of its own files.
"""
import unittest
from unittest import mock

IMPORT_ERROR = None
try:
    from tests.config_bootstrap import load_example_config
    load_example_config()
    from protos import celaut_pb2
    from src.payment_system import payment_process
    from src.utils import descriptor_file, ledger_descriptors
    from src.utils.payment_protocol import contract_protocol_id, same_payment_protocol
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc


def _contract():
    return celaut_pb2.Contract(
        ledger=ledger_descriptors.ergo_payment_ledger(),
        protocol=ledger_descriptors.ergo_payment_protocol(),
    )


def _permuted(payment, order):
    """The same payment, with the bibliography in another order (``order[new] = old``).

    Each reference, in the contract and in the entries, is written again so that it
    names the same entry at its new place."""
    where = {old: new for new, old in enumerate(order)}
    out = celaut_pb2.Payment()
    out.CopyFrom(payment)
    del out.bibliography[:]
    for old in order:
        out.bibliography.add().CopyFrom(payment.bibliography[old])
    holders = [out.contract.ledger, out.contract.protocol] + list(out.bibliography)
    for descriptor in holders:
        for part in descriptor.formal:
            if part.WhichOneof("part") == "ref":
                part.ref = where[part.ref]
    return out



def _parsed(payment):
    """A stand-in for parse_with_client_skipping: a generator that returns what it parsed."""
    return payment, "c"
    yield  # makes this a generator

@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class PaymentBibliographyTests(unittest.TestCase):

    def setUp(self):
        self.contract = _contract()
        self.payment = payment_process.payment_message("token", 5, self.contract)

    def test_the_payer_fills_a_valid_bibliography(self):
        self.assertGreater(len(self.payment.bibliography), 0)
        self.assertIsNone(payment_process.payment_bibliography_error(self.payment))
        self.assertEqual(self.payment.deposit_token, "token")

    def test_the_payer_does_not_change_its_contract(self):
        before = _contract()
        payment_process.payment_message("token", 5, self.contract)
        self.assertEqual(self.contract, before)

    def test_the_payee_reads_the_ledger_and_the_protocol_with_the_bibliography(self):
        bibliography = list(self.payment.bibliography)
        ours = ledger_descriptors.ergo_payment_ledger()
        tag = payment_process._ledger_tag(self.payment.contract.ledger, bibliography)
        self.assertEqual(tag, ledger_descriptors.ergo_tag())
        self.assertTrue(descriptor_file.equal(
            self.payment.contract.ledger, bibliography, ours, None))
        self.assertTrue(same_payment_protocol(
            self.payment.contract.protocol, ledger_descriptors.ergo_payment_protocol(),
            bibliography))

    def test_the_order_of_the_bibliography_does_not_matter(self):
        n = len(self.payment.bibliography)
        self.assertGreater(n, 2)
        orders = [list(reversed(range(n))), list(range(1, n)) + [0]]
        reference = contract_protocol_id(self.payment.contract, list(self.payment.bibliography))
        self.assertTrue(reference)
        for order in orders:
            other = _permuted(self.payment, order)
            self.assertNotEqual(list(other.contract.ledger.formal), list(self.payment.contract.ledger.formal),
                                "the test needs a bibliography in another order")
            self.assertIsNone(payment_process.payment_bibliography_error(other))
            bibliography = list(other.bibliography)
            self.assertEqual(
                payment_process._ledger_tag(other.contract.ledger, bibliography),
                ledger_descriptors.ergo_tag())
            self.assertEqual(contract_protocol_id(other.contract, bibliography), reference)

    def test_a_reference_is_not_read_as_an_index_of_the_files_of_the_payee(self):
        # The payer wrote the references for its own list. A payee that read them as
        # catalog indices (None) would not get the same ledger.
        other = _permuted(self.payment, list(reversed(range(len(self.payment.bibliography)))))
        self.assertIsNone(payment_process._ledger_tag(other.contract.ledger, []))
        self.assertEqual(
            payment_process._ledger_tag(other.contract.ledger, list(other.bibliography)),
            ledger_descriptors.ergo_tag())

    def test_an_empty_bibliography_is_not_a_catalog(self):
        bare = celaut_pb2.Payment()
        bare.CopyFrom(self.payment)
        del bare.bibliography[:]
        self.assertIsNone(payment_process._ledger_tag(bare.contract.ledger, list(bare.bibliography)))
        self.assertEqual(contract_protocol_id(bare.contract, list(bare.bibliography)), b"")

    def test_a_reference_out_of_range_is_refused(self):
        bad = celaut_pb2.Payment()
        bad.CopyFrom(self.payment)
        for part in bad.contract.ledger.formal:
            if part.WhichOneof("part") == "ref":
                part.ref = len(bad.bibliography) + 3
                break
        else:
            self.fail("the ledger has no reference")
        self.assertIsNotNone(payment_process.payment_bibliography_error(bad))

    def test_a_cycle_is_refused(self):
        bad = celaut_pb2.Payment()
        bad.CopyFrom(self.payment)
        entry = bad.bibliography.add()
        entry.formal.add().ref = len(bad.bibliography) - 1
        self.assertIsNotNone(payment_process.payment_bibliography_error(bad))

    def test_a_formal_not_in_normal_form_is_refused(self):
        bad = celaut_pb2.Payment()
        bad.CopyFrom(self.payment)
        entry = bad.bibliography.add()
        entry.formal.add().text = b"a"
        entry.formal.add().text = b"b"
        self.assertIsNotNone(payment_process.payment_bibliography_error(bad))

    def test_the_bibliography_survives_the_wire(self):
        again = celaut_pb2.Payment.FromString(self.payment.SerializeToString())
        self.assertIsNone(payment_process.payment_bibliography_error(again))
        self.assertEqual(
            payment_process._ledger_tag(again.contract.ledger, list(again.bibliography)),
            ledger_descriptors.ergo_tag())


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class PayableTests(unittest.TestCase):
    """The ``Payable`` call hands the bibliography of the payment to the validation."""

    def _call(self, payment):
        from src.gateway import gateway

        context = mock.MagicMock()
        context.abort.side_effect = RuntimeError("aborted")
        with mock.patch.object(gateway, "parse_with_client_skipping", side_effect=lambda *a, **k: _parsed(payment)), \
                mock.patch.object(gateway, "require_caller"), \
                mock.patch.object(gateway, "validate_payment_process", return_value=True) as validate:
            list(gateway.Gateway.Payable(mock.MagicMock(), iter(()), context))
        return validate

    def test_a_bibliography_in_another_order_reaches_the_validation(self):
        payment = payment_process.payment_message("token", 5, _contract())
        n = len(payment.bibliography)
        other = _permuted(payment, list(reversed(range(n))))
        validate = self._call(other)
        kwargs = validate.call_args.kwargs
        self.assertEqual(list(kwargs["bibliography"]), list(other.bibliography))
        self.assertEqual(
            payment_process._ledger_tag(kwargs["ledger"], kwargs["bibliography"]),
            ledger_descriptors.ergo_tag())

    def test_a_payment_with_a_bad_bibliography_is_refused_before_the_validation(self):
        from src.gateway import gateway

        payment = payment_process.payment_message("token", 5, _contract())
        del payment.bibliography[:]
        with mock.patch.object(gateway, "parse_with_client_skipping", side_effect=lambda *a, **k: _parsed(payment)), \
                mock.patch.object(gateway, "require_caller"), \
                mock.patch.object(gateway, "validate_payment_process") as validate:
            with self.assertRaisesRegex(Exception, "bibliography of the payment"):
                list(gateway.Gateway.Payable(mock.MagicMock(), iter(()), mock.MagicMock()))
        validate.assert_not_called()


if __name__ == "__main__":
    unittest.main()
