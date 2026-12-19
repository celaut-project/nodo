"""The integers of the terms of an offer are ASCII digits only (rule 5.2 of
``contract/descriptors/REASON.md``).

``terms.read_launch_load`` read a value with ``str.isdigit()`` and ``int()``: it took
``"١٢"`` (ARABIC-INDIC DIGIT ONE, TWO) as 12, and a superscript ``"²"`` raised in
``int()``. Now the promises ``launch-load`` and ``price-bound`` and the condition
``schedule`` read their integers with ``integer_text.integer_of``. A value that is not
valid has the result that a value that is not valid always had: the entry of the load is
left out, the bound is 0 in one period, the schedule is empty. Nothing raises.
"""
import unittest

from tests.config_bootstrap import load_example_config

load_example_config()

from protos import celaut_pb2 as celaut  # noqa: E402
from src.identity.node_identity import component_formal  # noqa: E402
from src.utils import terms  # noqa: E402
from src.utils.cost_functions import signed_offer  # noqa: E402

ARABIC_INDIC_12 = "١٢"
SUPERSCRIPT_2 = "²"


def _launch_load(value: str) -> celaut.EstimatedCost:
    cpu = terms._resource_ids()["cpu"]
    offer = celaut.EstimatedCost()
    offer.promises.append(terms.make(terms.LAUNCH_LOAD, component_formal({cpu: value})))
    return offer


def _price_bound(num: str, den: str = "4", period: str = "3600") -> celaut.EstimatedCost:
    offer = celaut.EstimatedCost()
    offer.promises.append(terms.make(terms.PRICE_BOUND, component_formal(
        {"den": den, "num": num, "period": period})))
    return offer


def _schedule(text: str) -> celaut.EstimatedCost:
    offer = celaut.EstimatedCost()
    offer.conditions.append(terms.make(terms.SCHEDULE, text.encode("utf-8")))
    return offer


class LaunchLoadDigits(unittest.TestCase):

    def test_ascii_digits_are_read(self):
        self.assertEqual(terms.read_launch_load(_launch_load("12").promises), {"cpu": 12})
        self.assertEqual(signed_offer.scarcity_of(_launch_load("12")), {"cpu": 12})

    def test_arabic_indic_digits_are_refused(self):
        self.assertTrue(ARABIC_INDIC_12.isdigit())
        self.assertEqual(int(ARABIC_INDIC_12), 12)
        self.assertEqual(terms.read_launch_load(_launch_load(ARABIC_INDIC_12).promises), {})

    def test_superscript_is_refused_with_no_exception(self):
        self.assertTrue(SUPERSCRIPT_2.isdigit())
        with self.assertRaises(ValueError):
            int(SUPERSCRIPT_2)
        self.assertEqual(terms.read_launch_load(_launch_load(SUPERSCRIPT_2).promises), {})
        self.assertEqual(signed_offer.scarcity_of(_launch_load(SUPERSCRIPT_2)), {})

    def test_other_text_that_int_accepts_is_refused(self):
        for value in (" 12", "+12", "1_2", "012", "-0", ""):
            with self.subTest(value=value):
                self.assertEqual(terms.read_launch_load(_launch_load(value).promises), {})

    def test_the_limit_is_unchanged(self):
        self.assertEqual(terms.read_launch_load(_launch_load("1000000").promises),
                         {"cpu": 1_000_000})
        self.assertEqual(terms.read_launch_load(_launch_load("1000001").promises), {})


class PriceBoundDigits(unittest.TestCase):

    def test_ascii_digits_are_read(self):
        self.assertEqual(terms.read_price_bound(_price_bound("12").promises), (3.0, 3600))

    def test_other_digits_are_the_strictest_bound(self):
        for value in (ARABIC_INDIC_12, SUPERSCRIPT_2, " 12", "+12", "1_2", "-1"):
            with self.subTest(value=value):
                self.assertEqual(terms.read_price_bound(_price_bound(value).promises),
                                 (0.0, 0))
        self.assertEqual(terms.read_price_bound(
            _price_bound("1", den=ARABIC_INDIC_12).promises), (0.0, 0))
        self.assertEqual(terms.read_price_bound(
            _price_bound("1", period=SUPERSCRIPT_2).promises), (0.0, 0))

    def test_volatility_over_the_largest_float_is_the_strictest_bound(self):
        # terms.py:read_price_bound: num / den raised OverflowError for a num of 309 or
        # more digits; on dev int() refused a num of more than 4300 digits.
        for digits in (309, 400, 5000):
            with self.subTest(digits=digits):
                self.assertEqual(terms.read_price_bound(
                    _price_bound("9" * digits, den="1").promises), (0.0, 0))

    def test_large_integers_with_a_finite_volatility_are_read(self):
        self.assertEqual(terms.read_price_bound(
            _price_bound("1" + "0" * 308, den="1").promises), (10 ** 308, 3600))
        self.assertEqual(terms.read_price_bound(
            _price_bound("1" + "0" * 400, den="1" + "0" * 399).promises), (10.0, 3600))


class ScheduleDigits(unittest.TestCase):

    def test_ascii_digits_are_read(self):
        self.assertEqual(terms.read_schedule(_schedule("12-600").conditions), [(12, 600)])

    def test_other_digits_are_no_schedule(self):
        for text in (ARABIC_INDIC_12 + "-600", "12-6" + SUPERSCRIPT_2, " 12-600", "+12-600"):
            with self.subTest(text=text):
                self.assertEqual(terms.read_schedule(_schedule(text).conditions), [])


if __name__ == "__main__":
    unittest.main()
