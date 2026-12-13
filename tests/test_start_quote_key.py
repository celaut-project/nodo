"""The quote of a start is the key ``quote`` of the formal of ``start`` (#652, #699).

The formal of ``balance_movements/start.descriptor`` gives the key ``quote``: a JSON
object in one line, with its keys sorted, no space and only ASCII characters, with the
keys of the maintenance terms and ``base``. The node writes the quote of a local start
in that key.
"""
import json
import os
import unittest

IMPORT_ERROR = None
try:
    from tests.config_bootstrap import load_example_config
    load_example_config()
    from src.database import ledger
    from src.manager import statement_check
    from src.utils import descriptor_file
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc

TERMS = {
    "init_maintenance_cost": 5, "max_maintenance_cost": 9, "maintenance_seconds_loop": 10,
    "price_bounded": True, "price_volatility": 0.05, "volatility_period_seconds": 3600,
    "on_close": "stop", "closes_at": 0,
}
SHAPE = {"mem_limit": 1024, "disk_space": 2048, "cpu_period": 100000, "cpu_quota": 50000}


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class StartQuoteKeyTests(unittest.TestCase):
    def _value(self, detail):
        policy = ledger.kind_policy(ledger.START, detail)
        return policy, ledger.parse_kind_value(policy.value)

    def test_the_formal_of_start_gives_the_key_quote(self):
        formal = descriptor_file.read(os.path.join(
            descriptor_file.ROOT, "balance_movements/start.descriptor")).formal.decode("utf-8")
        self.assertIn("quote (optional) is the quote of the node for the instance", formal)
        for key in (*statement_check.QUOTE_TERMS, "base"):
            self.assertIn(key, formal)

    def test_the_start_is_written_with_the_formal_of_start(self):
        policy, _ = self._value(statement_check.start_quote_detail(TERMS, SHAPE))
        written = descriptor_file.load_message("balance_movements/start.descriptor")
        self.assertTrue(descriptor_file.equal(policy.descriptor, None, written, None))

    def test_the_quote_is_one_line_of_sorted_compact_ascii_json(self):
        policy, keys = self._value({"execution_name": "ab",
                                    **statement_check.start_quote_detail(TERMS, SHAPE)})
        line = [part for part in bytes(policy.value).split(b"\n") if part.startswith(b"quote=")]
        self.assertEqual(len(line), 1)
        text = keys["quote"]
        text.encode("ascii")
        self.assertNotIn(" ", text)
        quote = json.loads(text)
        self.assertEqual(json.dumps(quote, sort_keys=True, separators=(",", ":")), text)
        self.assertEqual(set(quote), {*statement_check.QUOTE_TERMS, "base"})
        self.assertEqual(set(quote["base"]), {"mem_limit", "disk_space", "cpu_period", "cpu_quota"})
        self.assertIs(quote["price_bounded"], True)

    def test_an_unbounded_quote_has_null_volatility_and_period(self):
        terms = dict(TERMS, price_bounded=False, price_volatility=None,
                     volatility_period_seconds=None)
        _, keys = self._value(statement_check.start_quote_detail(terms, None))
        quote = json.loads(keys["quote"])
        self.assertIsNone(quote["price_volatility"])
        self.assertIsNone(quote["volatility_period_seconds"])
        self.assertNotIn("base", quote)

    def test_with_no_quote_there_is_no_quote_line(self):
        _, keys = self._value({"execution_name": "ab",
                               **statement_check.start_quote_detail(None, SHAPE)})
        self.assertNotIn("quote", keys)

    def test_the_quote_line_is_read_back_as_the_columns_of_the_row(self):
        # A statement of a peer gives the value of its start: the quote is the text of
        # the line, and the reader takes the same columns as from the local detail.
        _, keys = self._value(statement_check.start_quote_detail(TERMS, SHAPE))
        row = statement_check.Row(seq=1, ts=1_700_000_000, amount=100, balance_after=100,
                                  kind=ledger.START, ref="", detail=keys)
        columns = statement_check.signed_quote_row(row)
        self.assertEqual(columns["quote_max_maintenance_cost"], 9)
        self.assertEqual(columns["quote_on_close"], "stop")
        self.assertEqual(columns["quote_launch_ts"], 1_700_000_000)
        self.assertEqual(columns["peer_base_mem_limit"], 1024)


if __name__ == "__main__":
    unittest.main()
