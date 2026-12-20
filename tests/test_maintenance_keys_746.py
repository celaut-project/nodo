"""The keys of the movement maintenance are the ids of the resources (#746)."""
import re
import unittest

from tests.config_bootstrap import load_example_config

load_example_config()

from src.database import ledger  # noqa: E402
from src.manager import closing_check, statement_check  # noqa: E402
from src.manager.statement_check import MaintenanceQuote, Row  # noqa: E402
from src.utils import descriptor_file  # noqa: E402
from src.utils.cost_functions import price_bound  # noqa: E402

SHAPE = {"mem_limit": 536870912, "disk_space": 1073741824, "cpu_period": 100000,
         "cpu_quota": 150000}


def _ids():
    return {name: descriptor_file.file_id(f"quantities/resources/{name}.descriptor")
            for name in ("cpu", "memory", "disk")}


def _maintenance(seq, detail, amount=-10):
    return Row(seq=seq, ts=1700000000 + seq, amount=amount, balance_after=0,
               kind=ledger.MAINTENANCE, ref="", detail=detail)


class TickDetailTests(unittest.TestCase):

    def test_the_keys_are_the_ids_with_their_units(self):
        ids = _ids()
        self.assertEqual(statement_check.tick_detail(SHAPE, 10), {
            "seconds": 10, ids["cpu"]: 1500, ids["memory"]: 536870912,
            ids["disk"]: 1073741824})

    def test_the_example_of_the_descriptor_maintenance_gives_the_bytes_of_the_code(self):
        import os
        text = descriptor_file.read(os.path.join(
            descriptor_file.ROOT, "balance_movements/maintenance.descriptor")).formal
        example = re.search(rb"the 427 bytes ([0-9a-f]+)", text).group(1).decode()
        self.assertEqual(ledger.kind_value(statement_check.tick_detail(SHAPE, 10)),
                         bytes.fromhex(example))


class ReadBothFormsTests(unittest.TestCase):

    def test_the_new_and_the_old_value_give_the_same_shape(self):
        new = {str(k): str(v) for k, v in statement_check.tick_detail(SHAPE, 10).items()}
        old = {key: str(value) for key, value in SHAPE.items()}
        self.assertEqual(statement_check.maintenance_shape(new), SHAPE)
        self.assertEqual(statement_check.maintenance_shape(old), SHAPE)

    def test_no_memory_is_read_in_both_forms(self):
        hibernated = dict(SHAPE, mem_limit=0, cpu_quota=0)
        self.assertTrue(statement_check.charges_no_memory(
            {str(k): str(v) for k, v in statement_check.tick_detail(hibernated, 10).items()}))
        self.assertTrue(statement_check.charges_no_memory({"mem_limit": "0"}))
        self.assertFalse(statement_check.charges_no_memory(
            {str(k): str(v) for k, v in statement_check.tick_detail(SHAPE, 10).items()}))


class FaultReasonTests(unittest.TestCase):
    """The fault reasons find the same faults with the new keys."""

    def _new(self, **shape):
        return {str(k): str(v)
                for k, v in statement_check.tick_detail(dict(SHAPE, **shape), 10).items()}

    def test_a_hibernation_is_found_with_the_new_keys(self):
        for form in (self._new, lambda **s: {k: str(v) for k, v in dict(SHAPE, **s).items()}):
            rows = [_maintenance(2, form()), _maintenance(3, form(mem_limit=0, cpu_quota=0))]
            self.assertEqual([r.seq for r in closing_check.hibernations(rows, None)], [3])

    def test_a_period_within_the_base_gets_the_figure_init(self):
        quote = MaintenanceQuote(max_mu=20, seconds=10, bound=price_bound.PriceBound(0.0, 0),
                                 init_mu=10, base_shape=dict(SHAPE))
        self.assertEqual(quote.figure_for(self._new()), 10)
        self.assertEqual(quote.figure_for(self._new(cpu_quota=200000)), 20)
        self.assertEqual(quote.figure_for(self._new(mem_limit=SHAPE["mem_limit"] + 1)), 20)


if __name__ == "__main__":
    unittest.main()
