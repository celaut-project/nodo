"""A proof reads a quote and the numbers of a page as the descriptors say (#704).

The node reads a quote loosely (a text or a float becomes an integer). A proof does not:
a figure with the wrong JSON type gives no fault. A number of a page that is not an
integer gives no fault, in any order of the movements.
"""
import unittest

from tests.reputation_system.test_offchain_reputation import (
    IMPORT_ERROR, NOW, _Signer, _chain, _evidence, _page, _quote, _tick,
)

if IMPORT_ERROR is None:
    from protos import registry_pb2
    from src.database import ledger
    from src.manager import maintain, statement_check
    from src.reputation_system import fault_proofs
    from src.reputation_system.reasons import Reason
    from src.utils.cost_functions import start_quote
    from tests.reputation_system.test_r656_fixes import BASE, MOST, _signed_movements


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class StrictQuoteTests(unittest.TestCase):

    def overcharge(self, **changes):
        """The proof of an overcharge (double price), with ``changes`` in the quote."""
        from src.utils.cost_functions.execution_cost import charge_at_launch_price
        from src.utils.cost_functions.price_bound import PriceBound

        node = _Signer()
        start = registry_pb2.Sysresources(**BASE)
        terms = dict(start_quote.local_terms(
            start, registry_pb2.Sysresources(**MOST), maintain.BASE_LAUNCH_BP,
            PriceBound(0.0, 86400), None, "refuse", 0))
        terms.update(changes)
        loop = int(start_quote.local_terms(
            start, registry_pb2.Sysresources(**MOST), maintain.BASE_LAUNCH_BP,
            PriceBound(0.0, 86400), None, "refuse", 0)["maintenance_seconds_loop"])
        honest = charge_at_launch_price(start, 6 * loop, maintain.BASE_LAUNCH_BP)
        movements = _signed_movements("inst", [
            (0, 10**9, ledger.START, statement_check.start_quote_detail(
                terms, start_quote.shape_of(start))),
            (6 * loop, -2 * honest, ledger.MAINTENANCE,
             statement_check.tick_detail(BASE, 6 * loop)),
        ], NOW - 1000)
        return fault_proofs.check(_evidence(
            Reason.MAINTENANCE_OVERCHARGED, node.peer_id, [_page(node, "inst", movements)]))

    def test_the_exact_types_prove_the_overcharge(self):
        self.assertIsNotNone(self.overcharge())

    def test_a_loose_figure_proves_nothing(self):
        for key, value in (("price_bounded", 1), ("price_bounded", "false"),
                           ("max_maintenance_cost", 3.7), ("max_maintenance_cost", "7"),
                           ("max_maintenance_cost", True),
                           ("init_maintenance_cost", "7"),
                           ("maintenance_seconds_loop", 10.5),
                           ("maintenance_seconds_loop", "10")):
            with self.subTest(key=key, value=value):
                self.assertIsNone(self.overcharge(**{key: value}))

    def test_a_volatility_that_is_not_a_number_reads_as_zero(self):
        # The descriptor reads v as 0 unless the value is a JSON number.
        for value in ("5", True, None):
            with self.subTest(value=value):
                self.assertIsNotNone(self.overcharge(price_volatility=value))
        self.assertIsNotNone(self.overcharge(price_volatility=0.0))

    def test_a_period_that_is_not_an_integer_reads_as_zero(self):
        # The same as 0 for the descriptor: no error, one period for the whole life.
        self.assertEqual(self.overcharge(volatility_period_seconds=3.9) is None,
                         self.overcharge(volatility_period_seconds=0) is None)

    def test_a_close_with_a_loose_type_proves_nothing(self):
        node = _Signer()
        for closes_at in (str(NOW - 500), float(NOW - 500), True):
            movements = _signed_movements("inst", [
                (0, 1000, ledger.START, _quote(on_close="hibernate", closes_at=closes_at)),
                (10, -10, ledger.MAINTENANCE, _tick()),
                (100, 0, ledger.STOP, {"reason": "activity_window", "leftover": 990}),
            ], NOW - 1100)
            with self.subTest(closes_at=closes_at):
                self.assertIsNone(fault_proofs.check(_evidence(
                    Reason.INSTANCE_STOPPED_UNANNOUNCED, node.peer_id,
                    [_page(node, "inst", movements)])))


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class NumberTextTests(unittest.TestCase):

    def proof(self, texts):
        node = _Signer()
        movements = _chain("c", [(100, "start", None)] + [(-1, "build", None)] * len(texts))
        for movement, text in zip(movements[1:], texts):
            movement.amount.n = text
        return fault_proofs.check(_evidence(
            Reason.STATEMENT_INCONSISTENT, node.peer_id, [_page(node, "c", movements)]))

    def test_a_non_canonical_integer_is_not_an_integer_and_gives_no_fault(self):
        for text in ("007", "+5", "-0", "00"):
            with self.subTest(text=text):
                self.assertIsNone(self.proof([text]))

    def test_a_text_that_is_not_an_integer_gives_no_fault_in_any_order(self):
        self.assertIsNone(self.proof(["abc"]))
        self.assertIsNone(self.proof(["007", "abc"]))
        self.assertIsNone(self.proof(["abc", "007"]))


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class TwoPageNumberTests(unittest.TestCase):

    def proof(self, text):
        node = _Signer()
        first = _page(node, "c", _chain("c", [(100, "start", None), (-10, "build", None)]))
        other = _chain("c", [(100, "start", None), (-20, "build", None)])
        if text is not None:
            other[1].amount.n = text
        second = _page(node, "c", other, ts=NOW + 60)
        return fault_proofs.check(_evidence(
            Reason.STATEMENT_INCONSISTENT, node.peer_id, [first, second]))

    def test_two_pages_that_conflict_are_a_fault(self):
        self.assertIsNotNone(self.proof(None))

    def test_two_pages_that_conflict_with_an_unreadable_amount_give_no_fault(self):
        self.assertIsNone(self.proof("abc"))
