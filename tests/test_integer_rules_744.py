"""The integer rules of the promise price-bound and the condition scarcity-curve (#744).

Two nodes must compute the same value, so the code uses the integers of each rule. The
examples are the ones of the descriptors terms/promises/price-bound and
terms/conditions/scarcity-curve, and each rule is checked against a program with Python
integers only.
"""
import random
import unittest
from fractions import Fraction
from types import SimpleNamespace

from tests.config_bootstrap import load_example_config

load_example_config()

from src.utils import terms  # noqa: E402
from src.utils.cost_functions import execution_cost, price_bound  # noqa: E402

CAP = 10 ** 300


def _bound(num: int, den: int, period: int = 3600) -> price_bound.PriceBound:
    """The bound that a node reads from a promise price-bound with these integers."""
    promise = terms.price_bound(Fraction(num, den), period)
    return price_bound.strict(*terms.read_price_bound([promise]))


def _ceiling(num, den, price, k):
    """floor(P * (num + den)^k / den^k), with Python integers only."""
    return price * (num + den) ** k // den ** k


def _multiplier(num, den, load, maximum):
    """The multiplier of scarcity-curve. S is decided by the integer inequality of the
    descriptor; a float only gives the first guess of the search."""
    def fits(s):
        return s ** den * 10 ** (6 * num) <= load ** num * 10 ** (6 * den)
    shape = max(0, int(10 ** 6 * (load / 10 ** 6) ** (num / den)) - 2)
    while shape > 0 and not fits(shape):
        shape -= 1
    while fits(shape + 1):
        shape += 1
    return (10000 * 10 ** 6 + (maximum - 1) * 10000 * shape) // 10 ** 6


def _prices(num, den, maximum):
    return SimpleNamespace(scarcity_curve=num / den, scarcity_max_multiplier=maximum)


class PriceBoundTests(unittest.TestCase):

    def test_the_example_of_the_descriptor(self):
        bound = _bound(1, 10)
        # The example says 80730 in the period 20, but its rule gives
        # floor(12000 * 11^20 / 10^20) = floor(80729.9993...) = 80729.
        self.assertEqual([bound.ceiling_bp(12000, k, CAP) for k in (1, 2, 3, 20)],
                         [13200, 14520, 15972, 80729])
        self.assertEqual(bound.ceiling_bp(12000, 20, 50000), 50000)

    def test_a_third_gives_the_integer_of_the_rule(self):
        # The float 1/3 gave 39999.
        self.assertEqual(_bound(1, 3).ceiling_bp(30000, 1, CAP), 40000)

    def test_the_bound_of_this_node_is_the_one_of_its_promise(self):
        # A node reads its own volatility as the num / den that it promises.
        own = price_bound.PriceBound(1 / 3, 3600)
        self.assertEqual(own.fraction(), Fraction(1, 3))
        self.assertEqual(own.ceiling_bp(30000, 1, CAP), 40000)

    def test_large_values_are_the_integers_of_the_rule(self):
        rng = random.Random(744)
        for _ in range(300):
            den = rng.randint(1, 10 ** 6)
            num = rng.randint(0, den)
            price = rng.randint(1, 10 ** 12)
            k = rng.randint(1, 90)
            with self.subTest(num=num, den=den, price=price, k=k):
                self.assertEqual(_bound(num, den).ceiling_bp(price, k, CAP),
                                 _ceiling(num, den, price, k))


class ScarcityCurveTests(unittest.TestCase):

    def test_the_examples_of_the_descriptor(self):
        self.assertEqual(execution_cost.scarcity_bp(0.1, _prices(2, 1, 5)), 10400)
        self.assertEqual(execution_cost.scarcity_bp(0.666667, _prices(1, 1, 5)), 36666)
        self.assertEqual(execution_cost.scarcity_bp(0.25, _prices(1, 2, 5)), 30000)
        for num, den in ((2, 1), (1, 1), (1, 2)):
            self.assertEqual(execution_cost.scarcity_bp(1.0, _prices(num, den, 5)), 50000)

    def test_the_load_is_in_millionths_rounded_to_the_closest(self):
        self.assertEqual(execution_cost.scarcity_bp(0.6666666, _prices(1, 1, 5)), 36666)

    def test_other_values_are_the_integers_of_the_rule(self):
        rng = random.Random(744)
        for num, den in ((1, 1), (2, 1), (3, 1), (1, 2), (3, 2), (5, 4)):
            for _ in range(20):
                load = rng.randint(0, 10 ** 6)
                maximum = rng.randint(1, 50)
                with self.subTest(num=num, den=den, load=load, maximum=maximum):
                    self.assertEqual(
                        execution_cost.scarcity_bp(load / 10 ** 6, _prices(num, den, maximum)),
                        _multiplier(num, den, load, maximum))


if __name__ == "__main__":
    unittest.main()
