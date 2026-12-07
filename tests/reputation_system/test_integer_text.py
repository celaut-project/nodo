"""One rule for an integer that a peer wrote as text (#704).

``integer_text.integer_of`` is the only reader. Rule 5.2 of ``contract/descriptors/REASON.md``
gives the rule: ASCII digits only, no leading zero, no sign, no limit of length. The
``Amount`` and ``balance_after`` of a movement and the ``balance`` of a page can also be
one ``-`` and an integer above 0. Every reader of a movement or a page uses this function.
"""
import unittest

from tests.reputation_system.test_offchain_reputation import (
    IMPORT_ERROR, _Signer, _chain, _evidence, _page, _quote, _tick,
)

if IMPORT_ERROR is None:
    from src.database import ledger
    from src.identity import statement_signature
    from src.manager import closing_check, statement_check
    from src.manager.statement_check import MaintenanceQuote, Row
    from src.reputation_system import fault_proofs
    from src.reputation_system.reasons import Reason
    from src.utils.cost_functions.price_bound import PriceBound
    from src.utils.integer_text import integer_of, is_integer_text, shown

# A text that is not an integer: a digit of another script, a space, an underscore, a
# plus sign, a leading zero, a very long text with a bad byte at its end.
NOT_AN_INTEGER = ("٣", "٨٠", "８０", " 80", "80 ", "8_0", "+80", "080", "00", "007", "-80",
                  "-0", "", "-", "80\n", "1e2", "0x50", "9" * 5000 + "x")
LONG = "1" + "0" * 5000
# The three signed fields (Amount, balance_after, balance) accept "-80".
SIGNED_BAD = tuple(text for text in NOT_AN_INTEGER if text != "-80")


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class TheFunctionTests(unittest.TestCase):

    def test_a_canonical_text_is_an_integer(self):
        for text, value in (("0", 0), ("7", 7), ("10", 10), ("123456789", 123456789)):
            with self.subTest(text=text):
                self.assertEqual(integer_of(text), value)

    def test_no_other_text_is_an_integer(self):
        for text in NOT_AN_INTEGER + ("-5",):
            with self.subTest(text=text[:12]):
                self.assertIsNone(integer_of(text))
                self.assertFalse(is_integer_text(text))

    def test_a_value_that_is_not_text_is_not_an_integer(self):
        for value in (None, 5, 5.0, True, b"5", [5]):
            with self.subTest(value=value):
                self.assertIsNone(integer_of(value))

    def test_a_text_of_more_than_4300_digits_is_valid_and_has_no_limit(self):
        self.assertEqual(integer_of(LONG), 10 ** 5000)
        self.assertEqual(integer_of("9" * 20000), 10 ** 20000 - 1)
        self.assertEqual(integer_of("-" + LONG, signed=True), -(10 ** 5000))

    def test_a_very_long_text_that_is_not_valid_does_not_raise(self):
        self.assertIsNone(integer_of("0" + "1" * 5000))
        self.assertIsNone(integer_of("1" * 5000 + "٣"))
        self.assertIsNone(integer_of("-" + "1" * 5000))

    def test_a_signed_text_is_one_minus_and_an_integer_above_0(self):
        for text, value in (("-1", -1), ("-10", -10), ("5", 5), ("0", 0)):
            with self.subTest(text=text):
                self.assertEqual(integer_of(text, signed=True), value)
        for text in ("-0", "--5", "+5", "-05", "- 5", "-٣", "-", "5-"):
            with self.subTest(text=text):
                self.assertIsNone(integer_of(text, signed=True))

    def test_a_message_can_show_a_huge_value(self):
        self.assertEqual(shown(12), "12")
        self.assertIn("bits", shown(10 ** 5000))


def _killed_rows(leftover, reason="process_lost", tick=None):
    stop = {"reason": reason, "leftover": leftover}
    if tick is not None:
        stop["tick"] = tick
    return [Row(seq=1, ts=1, amount=100, balance_after=100, kind="start", ref="", detail={}),
            Row(seq=2, ts=2, amount=-80, balance_after=20, kind="refund", ref="",
                detail={"lost": "father_gone"}),
            Row(seq=3, ts=3, amount=0, balance_after=20, kind="stop", ref="", detail=stop)]


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class LeftoverAndTickTests(unittest.TestCase):

    def test_a_leftover_that_is_an_integer_is_a_fault(self):
        self.assertEqual(len(fault_proofs.killed_with_mu(_killed_rows("80"))), 1)

    def test_a_leftover_that_is_not_an_integer_is_no_fault(self):
        for text in NOT_AN_INTEGER:
            with self.subTest(text=text[:12]):
                self.assertEqual(fault_proofs.killed_with_mu(_killed_rows(text)), [])

    def test_a_leftover_of_5000_digits_is_a_fault_and_does_not_raise(self):
        found = fault_proofs.killed_with_mu(_killed_rows(LONG))

        self.assertEqual([seq for seq, _ in found], [3])

    def test_a_tick_that_is_an_integer_is_read(self):
        rows = _killed_rows("80", "out_of_balance", tick="10")
        self.assertEqual(len(fault_proofs.killed_with_mu(rows)), 1)
        rows = _killed_rows("5", "out_of_balance", tick="10")
        self.assertEqual(fault_proofs.killed_with_mu(rows), [])

    def test_a_tick_that_is_not_an_integer_reads_as_0_and_gives_no_fault(self):
        for text in NOT_AN_INTEGER:
            with self.subTest(text=text[:12]):
                rows = _killed_rows("80", "out_of_balance", tick=text)
                self.assertEqual(fault_proofs.killed_with_mu(rows), [])

    def test_a_tick_of_5000_digits_is_read_without_error(self):
        rows = _killed_rows("1" + "0" * 5001, "out_of_balance", tick=LONG)

        self.assertEqual(len(fault_proofs.killed_with_mu(rows)), 1)
        rows = _killed_rows("80", "out_of_balance", tick=LONG)
        self.assertEqual(fault_proofs.killed_with_mu(rows), [])

    def test_a_proof_with_a_leftover_that_is_not_an_integer_proves_nothing(self):
        for text in ("٣", " 80", "8_0", "+80", "080"):
            with self.subTest(text=text):
                node = _Signer()
                rows = _chain("c", [(100, "start", None), (-80, "refund", {"lost": "father_gone"}),
                                    (0, "stop", {"reason": "process_lost", "leftover": text})])
                self.assertIsNone(fault_proofs.check(_evidence(
                    Reason.KILLED_WITH_MU, node.peer_id, [_page(node, "c", rows)])))


def _hibernation_rows(seconds, closes_at):
    def tick(seq, mem, secs):
        return Row(seq=seq, ts=1000 + seq, amount=-1, balance_after=0, kind="maintenance",
                   ref="", detail={"seconds": secs, "mem_limit": mem})
    return [tick(3, "1024", "10"), tick(4, "0", seconds)], closes_at


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class SecondsOfAHibernationTests(unittest.TestCase):

    def faults(self, seconds):
        # The hibernation is dated 1004. The quote closes at 1004 + 100: with 0 s the
        # period starts at the date of the row, and that is inside the 120 s of margin.
        rows, closes_at = _hibernation_rows(seconds, 1104)
        return closing_check.judge(rows, "hibernate", closes_at)

    def test_seconds_that_are_an_integer_move_the_start_of_the_period(self):
        self.assertEqual(self.faults("0"), [])
        self.assertEqual(len(self.faults("5000")), 1)

    def test_seconds_that_are_not_an_integer_read_as_0(self):
        for text in NOT_AN_INTEGER:
            with self.subTest(text=text[:12]):
                self.assertEqual(self.faults(text), [])

    def test_seconds_of_5000_digits_are_read_without_error(self):
        self.assertEqual(len(self.faults(LONG)), 1)


def _overcharge(seconds):
    rows = [Row(seq=3 + i, ts=1000 + 10 * (i + 1), amount=-100, balance_after=0,
                kind="maintenance", ref="", detail={"seconds": seconds}) for i in range(2)]
    quote = MaintenanceQuote(max_mu=100, seconds=10, bound=PriceBound(0.0, 0))
    return statement_check.maintenance_overcharge(rows, quote, 1000)


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class SecondsOfAnOverchargeTests(unittest.TestCase):

    def test_seconds_that_are_an_integer_are_priced(self):
        self.assertIsNone(_overcharge("10"))
        self.assertIsNotNone(_overcharge("1"))

    def test_seconds_that_are_not_an_integer_read_as_0(self):
        zero = _overcharge("0")
        for text in NOT_AN_INTEGER:
            with self.subTest(text=text[:12]):
                self.assertEqual(_overcharge(text), zero)

    def test_seconds_of_5000_digits_are_read_without_error(self):
        self.assertIsNone(_overcharge(LONG))


BAD_SHAPE = ("٣", "+5", " 5", "007", "abc", "9" * 5000 + "x")
SHAPE_KEYS = ("mem_limit", "disk_space", "cpu_period", "cpu_quota")
BASE = {"mem_limit": 1024, "disk_space": 2048, "cpu_period": 100000, "cpu_quota": 100000}


def _shape_rows(key, text):
    detail = {"seconds": "10", "mem_limit": "1024", "disk_space": "2048",
              "cpu_period": "100000", "cpu_quota": "100000", key: text}
    return [Row(seq=3 + i, ts=1000 + 10 * (i + 1), amount=-15, balance_after=0,
                kind="maintenance", ref="", detail=dict(detail)) for i in range(3)]


def _overcharged_by_shape(key, text):
    quote = MaintenanceQuote(max_mu=20, seconds=10, bound=PriceBound(0.0, 0), init_mu=10,
                             base_shape=dict(BASE))
    return statement_check.maintenance_overcharge(_shape_rows(key, text), quote, 1000)


def _proof_by_shape(key, text):
    node = _Signer()
    tick = {"seconds": 10, "mem_limit": 1024, "disk_space": 2048, "cpu_period": 100000,
            "cpu_quota": 100000, key: text}
    page = _page(node, "c", _chain("c", [
        (1000, "start", _quote(init=10)), (-15, "maintenance", tick),
        (-15, "maintenance", tick), (-15, "maintenance", tick)]))
    return fault_proofs.check(_evidence(Reason.MAINTENANCE_OVERCHARGED, node.peer_id, [page]))


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class ShapeOfAMaintenanceTests(unittest.TestCase):
    """The four resource keys of a maintenance movement: an integer, else 0."""

    def test_a_shape_inside_the_base_is_charged_the_start_figure(self):
        for key in SHAPE_KEYS:
            with self.subTest(key=key):
                self.assertIsNotNone(_overcharged_by_shape(key, BASE[key]))
                self.assertIsNotNone(_proof_by_shape(key, BASE[key]))

    def test_a_key_that_is_not_an_integer_reads_as_0_and_does_not_raise(self):
        for key in SHAPE_KEYS:
            for text in BAD_SHAPE:
                with self.subTest(key=key, text=text[:12]):
                    self.assertEqual(_overcharged_by_shape(key, text),
                                     _overcharged_by_shape(key, "0"))
                    self.assertEqual(_proof_by_shape(key, text) is None,
                                     _proof_by_shape(key, "0") is None)

    def test_a_valid_text_of_5000_digits_is_read_without_error(self):
        for key in ("mem_limit", "disk_space", "cpu_quota"):
            with self.subTest(key=key):
                # Above the base: the most figure is allowed, so there is no fault.
                self.assertIsNone(_overcharged_by_shape(key, LONG))
                self.assertIsNone(_proof_by_shape(key, LONG))
        # A very long period makes a cpu share near 0: inside the base.
        self.assertIsNotNone(_overcharged_by_shape("cpu_period", LONG))
        self.assertIsNotNone(_proof_by_shape("cpu_period", LONG))


def _held_rows(second_kind, key, text):
    start = Row(seq=1, ts=1000, amount=-100, balance_after=0, kind=ledger.CHILD_START,
                ref="", detail={"start_ref": "r1"})
    link = Row(seq=2, ts=1001, amount=100 if second_kind == ledger.REFUND else 0,
               balance_after=0, kind=second_kind,
               ref="ab" if second_kind == ledger.CHILD_BOUND else "", detail={key: text})
    return [start, link]


def _attempt_after(second_kind, key, text):
    attempt = statement_check.StartAttempt(None, "r1", 1000, None)
    return statement_check.account_faults(
        _held_rows(second_kind, key, text), {"ab": None}, [attempt], [], 1002.0,
        ours=lambda reference: reference == "r1").attempts["r1"]


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class LinkedSeqTests(unittest.TestCase):
    """``refunds_seq`` and ``starts_seq`` use the one reader: a bad text links nothing."""

    def test_refunds_seq_that_is_an_integer_gives_the_start_back(self):
        self.assertIsNone(_attempt_after(ledger.REFUND, "refunds_seq", "1")[0])

    def test_refunds_seq_that_is_not_an_integer_is_skipped(self):
        for text in ("٣", "+1", " 1", "01", "abc", LONG):
            with self.subTest(text=text[:12]):
                self.assertEqual(_attempt_after(ledger.REFUND, "refunds_seq", text)[0], 1)

    def test_starts_seq_that_is_an_integer_closes_the_attempt(self):
        self.assertTrue(_attempt_after(ledger.CHILD_BOUND, "starts_seq", "1")[2])

    def test_starts_seq_that_is_not_an_integer_is_skipped(self):
        for text in ("١", "+1", " 1", "01", "abc", LONG):
            with self.subTest(text=text[:12]):
                self.assertFalse(_attempt_after(ledger.CHILD_BOUND, "starts_seq", text)[2])


def _movements(amount_texts=(), balance_after_texts=()):
    movements = _chain("c", [(100, "start", None), (-10, "build", None)])
    for movement, text in zip(movements, amount_texts):
        movement.amount.n = text
    for movement, text in zip(movements, balance_after_texts):
        movement.balance_after.n = text
    return movements


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class AmountsOfAPageTests(unittest.TestCase):

    def proof(self, movements, *, balance=None, other=None):
        node = _Signer()
        page = _page(node, "c", movements)
        if balance is not None:
            page.balance.n = balance
        pages = [page] if other is None else [page, _page(node, "c", other, ts=page.ts + 60)]
        return page, fault_proofs.check(_evidence(Reason.STATEMENT_INCONSISTENT, node.peer_id, pages))

    def test_an_amount_that_is_not_an_integer_gives_no_fault(self):
        for text in SIGNED_BAD:
            with self.subTest(text=text[:12]):
                page, proven = self.proof(_movements(["100", text]))
                self.assertIsNone(proven)
                chain = statement_check.verify_chain(
                    page, statement_check.NO_MARK, now=page.ts, from_seq=1)
                self.assertTrue(chain.unreadable)
                self.assertIsNone(chain.rows)

    def test_a_balance_after_that_is_not_an_integer_gives_no_fault(self):
        for text in SIGNED_BAD:
            with self.subTest(text=text[:12]):
                _page_, proven = self.proof(_movements(balance_after_texts=["100", text]))
                self.assertIsNone(proven)

    def test_a_balance_that_is_not_an_integer_gives_no_fault(self):
        for text in SIGNED_BAD:
            with self.subTest(text=text[:12]):
                _page_, proven = self.proof(_movements(), balance=text)
                self.assertIsNone(proven)

    def test_the_text_of_an_amount_decides_in_every_order_and_with_two_pages(self):
        for text in ("007", "+5", "٣"):
            with self.subTest(text=text):
                other = _chain("c", [(100, "start", None), (-20, "build", None)])
                self.assertIsNone(self.proof(_movements(["100", text]), other=other)[1])
                self.assertIsNone(self.proof(other, other=_movements(["100", text]))[1])

    def test_a_negative_amount_and_a_balance_in_debt_are_readable(self):
        movements = _chain("c", [(100, "start", None), (-300, "build", None)])

        page, proven = self.proof(movements)

        self.assertEqual(movements[1].balance_after.n, "-200")
        self.assertIsNone(proven)
        chain = statement_check.verify_chain(
            page, statement_check.NO_MARK, now=page.ts, from_seq=1)
        self.assertIsNotNone(chain.rows)
        self.assertEqual(chain.rows[-1].balance_after, -200)

    def test_a_minus_zero_is_not_an_integer(self):
        _page_, proven = self.proof(_movements(["100", "-0"]))
        self.assertIsNone(proven)

    def test_a_valid_text_of_5000_digits_is_read_and_does_not_raise(self):
        movements = _chain("c", [(100, "start", None), (-10, "build", None)])
        movements[0].amount.n = LONG
        movements[0].balance_after.n = LONG
        movements[1].prev_hash.CopyFrom(
            ledger.to_hash(statement_signature.movement_hash(movements[0])))
        movements[1].amount.n = "-5"
        movements[1].balance_after.n = "7"

        page, proven = self.proof(movements)

        # The second movement does not add up to the first one: a fault of the page.
        self.assertIsNotNone(proven)
        self.assertEqual(proven.seq, 2)
        self.assertEqual(statement_check.number_of(page.movements[0].amount), 10 ** 5000)

    def test_a_page_with_a_valid_text_of_5000_digits_that_holds_gives_no_fault(self):
        movements = _chain("c", [(100, "start", None)])
        movements[0].amount.n = LONG
        movements[0].balance_after.n = LONG

        page, proven = self.proof(movements)

        self.assertIsNone(proven)
        chain = statement_check.verify_chain(
            page, statement_check.NO_MARK, now=page.ts, from_seq=1)
        self.assertEqual(chain.rows[0].amount, 10 ** 5000)

    def test_a_text_of_5000_digits_that_is_not_valid_gives_no_fault(self):
        _page_, proven = self.proof(_movements(["100", "1" * 5000 + "x"]))
        self.assertIsNone(proven)

    def test_an_own_read_does_not_score_a_page_that_is_unreadable(self):
        node = _Signer()
        page = _page(node, "c", _movements(["100", "007"]))
        chain = statement_check.verify_chain(
            page, statement_check.NO_MARK, now=page.ts, from_seq=1)

        from unittest.mock import patch
        with patch.object(statement_check, "penalise_once") as scored:
            statement_check.penalise_chain(node.peer_id, "c", chain, 1, statement=page)

        scored.assert_not_called()


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class FormalsSayTheRuleTests(unittest.TestCase):
    """The formals and the docs say what the code does."""

    def test_no_formal_has_the_limit_of_40_digits_or_an_optional_sign(self):
        import glob
        import os
        root = os.path.dirname(os.path.abspath(ledger.__file__))
        folder = os.path.join(root, "..", "..", "contract", "descriptors", "fault_reasons")
        files = glob.glob(os.path.join(folder, "*.descriptor"))
        self.assertTrue(files)
        for path in files:
            with open(path, encoding="utf-8") as handle:
                text = handle.read()
            with self.subTest(path=os.path.basename(path)):
                self.assertNotIn("40 digits", text)
                self.assertNotIn("optional sign", text)
                self.assertNotIn("1 to 40", text)

    def test_the_common_key_gives_the_rule_in_plain_words(self):
        from src.utils import descriptor_file
        import os
        root = os.path.dirname(os.path.abspath(ledger.__file__))
        path = os.path.join(root, "..", "..", "contract", "descriptors", "fault_reasons",
                            "statement-inconsistent.descriptor")
        common = descriptor_file.formal_value(descriptor_file.read(path).formal, "common")
        for words in ("rule 5.2", "no leading zero", "no limit of length", "-0 is not an integer"):
            self.assertIn(words, common)


if __name__ == "__main__":
    unittest.main()
