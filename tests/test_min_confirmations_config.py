"""The numbers of confirmations in ``config.yaml``: a wrong one stops the node at start.

``ledgers.bitcoin.payments.MIN_CONFIRMATIONS`` and each ledger's
``DONATION_MIN_CONFIRMATIONS``. Their two readers took a value that ``int()`` refused as
the default (1 and 10), and ``int()`` took ``"+3"``, ``" 3 "``, ``"1_0"`` and ``"١٢"``.
Now a value that is set is a whole number in range, an integer of YAML or ASCII digits
(``integer_text.integer_of``), and the load of the config refuses any other.
"""
import tempfile
import unittest
from pathlib import Path

IMPORT_ERROR = None
try:
    from src.payment_system.donations import config as donation_config
    from src.utils import ledger_descriptors
    from src.utils.config import ConfigManager
    from src.utils.config_validation import (
        ConfigValidationError,
        config_count,
        validate_min_confirmations_config,
    )
    from src.utils.singleton import Singleton
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc

MNEMONIC = "abandon " * 11 + "about"  # shape only; never a real funded seed

# Each of these was read by ``int()`` (or by the fallback) as a number.
NOT_ASCII_DIGITS = (
    "١٢", "²", "８", "+3", "-3", " 3 ", "3\n", "1_0", "03", "007",
    "3.0", "soon", True, False, 3.0,
)


def _config(*, bitcoin=None, ergo_donation=None, bitcoin_donation=None):
    """A config mapping with the three keys set to these values (None: absent)."""
    ergo, btc = {}, {}
    if ergo_donation is not None:
        ergo["DONATION_MIN_CONFIRMATIONS"] = ergo_donation
    if bitcoin is not None:
        btc["MIN_CONFIRMATIONS"] = bitcoin
    if bitcoin_donation is not None:
        btc["DONATION_MIN_CONFIRMATIONS"] = bitcoin_donation
    return {"ledgers": {"ergo": {"payments": ergo}, "bitcoin": {"payments": btc}}}


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class ConfigCountTests(unittest.TestCase):

    def test_an_integer_of_yaml_and_ascii_digits_are_read(self):
        self.assertEqual(config_count(6, "k", minimum=1), 6)
        self.assertEqual(config_count("6", "k", minimum=1), 6)
        self.assertEqual(config_count("36", "k", minimum=1, maximum=36), 36)
        self.assertEqual(config_count("0", "k", minimum=0), 0)

    def test_an_unset_key_is_none(self):
        for raw in (None, ""):
            with self.subTest(raw=raw):
                self.assertIsNone(config_count(raw, "k", minimum=1))

    def test_a_value_that_is_not_ascii_digits_names_the_key_and_the_value(self):
        for raw in NOT_ASCII_DIGITS:
            with self.subTest(raw=raw):
                with self.assertRaises(ConfigValidationError) as raised:
                    config_count(raw, "ledgers.x.payments.K", minimum=0)
                self.assertIn("ledgers.x.payments.K", str(raised.exception))
                self.assertIn(repr(raw), str(raised.exception))

    def test_a_number_out_of_range_is_refused(self):
        for raw in (0, "0", 37, "37", -1):
            with self.subTest(raw=raw):
                with self.assertRaisesRegex(ConfigValidationError, "from 1 to 36"):
                    config_count(raw, "k", minimum=1, maximum=36)


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class ValidateMinConfirmationsTests(unittest.TestCase):

    def test_the_shipped_values_and_absent_keys_are_valid(self):
        validate_min_confirmations_config(_config(bitcoin=1, ergo_donation=10, bitcoin_donation=6))
        validate_min_confirmations_config(_config())
        validate_min_confirmations_config({})
        validate_min_confirmations_config({"ledgers": {"ergo": {}}})

    def test_bitcoins_number_is_one_a_payer_can_wait_for(self):
        """This node declares it to payers, and a payer refuses one out of 1 to 36."""
        validate_min_confirmations_config(_config(bitcoin="36"))
        for raw in (0, 37, "0", "37") + NOT_ASCII_DIGITS:
            with self.subTest(raw=raw):
                with self.assertRaisesRegex(ConfigValidationError,
                                            "ledgers.bitcoin.payments.MIN_CONFIRMATIONS"):
                    validate_min_confirmations_config(_config(bitcoin=raw))

    def test_a_donation_number_is_checked_on_every_ledger(self):
        validate_min_confirmations_config(_config(ergo_donation=0, bitcoin_donation="0"))
        for raw in (-1,) + NOT_ASCII_DIGITS:
            with self.subTest(raw=raw):
                with self.assertRaisesRegex(
                        ConfigValidationError, "ledgers.ergo.payments.DONATION_MIN_CONFIRMATIONS"):
                    validate_min_confirmations_config(_config(ergo_donation=raw))
                with self.assertRaisesRegex(
                        ConfigValidationError, "ledgers.bitcoin.payments.DONATION_MIN_CONFIRMATIONS"):
                    validate_min_confirmations_config(_config(bitcoin_donation=raw))


def _body(*, bitcoin="", ergo_donation=""):
    """A config.yaml. ``bitcoin`` and ``ergo_donation`` are YAML scalars, or "" for absent."""
    ergo_line = f"      DONATION_MIN_CONFIRMATIONS: {ergo_donation}\n" if ergo_donation else ""
    bitcoin_line = f"      MIN_CONFIRMATIONS: {bitcoin}\n" if bitcoin else ""
    return (
        "network:\n"
        "  GATEWAY_PORT: 4040\n"
        "ledgers:\n"
        "  ergo:\n"
        '    NODE_URL: "https://node.example"\n'
        f'    WALLET_MNEMONIC: "{MNEMONIC}"\n'
        "    payments:\n"
        '      HOT_WALLET_LIMITS: "100"\n'
        '      COLD_WALLET: ""\n'
        '      COLD_WALLET_MIN_TRANSFER: "1"\n'
        f"{ergo_line}"
        "  bitcoin:\n"
        "    BACKEND: core\n"
        "    payments:\n"
        f"{bitcoin_line}"
    )


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class TheNodeDoesNotStartTests(unittest.TestCase):
    """Through ``ConfigManager.load_config``, which every start of the node runs."""

    def setUp(self):
        self._previous = Singleton._instances.pop(ConfigManager, None)

    def tearDown(self):
        Singleton._instances.pop(ConfigManager, None)
        if self._previous is not None:
            Singleton._instances[ConfigManager] = self._previous

    def _load(self, body):
        path = Path(tempfile.mkdtemp()) / "config.yaml"
        path.write_text(body, encoding="utf-8")
        Singleton._instances.pop(ConfigManager, None)
        manager = ConfigManager(config_path=str(path))
        manager.load_config(force_reload=True)
        return manager

    def test_a_wrong_bitcoin_number_stops_the_load(self):
        # YAML scalars as an operator writes them: \\u escapes keep this file ASCII.
        for scalar in ('"\\u0661\\u0662"', '"+3"', '"03"', '"1_0"', "0", "37", "1.0", "yes"):
            with self.subTest(scalar=scalar):
                with self.assertRaisesRegex(ConfigValidationError,
                                            "ledgers.bitcoin.payments.MIN_CONFIRMATIONS"):
                    self._load(_body(bitcoin=scalar))

    def test_a_wrong_donation_number_stops_the_load(self):
        for scalar in ('"\\u0661\\u0662"', '"+3"', '" 3 "', "-1", "2.5"):
            with self.subTest(scalar=scalar):
                with self.assertRaisesRegex(
                        ConfigValidationError, "ledgers.ergo.payments.DONATION_MIN_CONFIRMATIONS"):
                    self._load(_body(ergo_donation=scalar))

    def test_the_readers_give_the_set_value_or_the_default(self):
        self._load(_body(bitcoin='"6"', ergo_donation="3"))
        self.assertEqual(ledger_descriptors.bitcoin_min_confirmations(), 6)
        self.assertEqual(donation_config.min_confirmations("ergo"), 3)
        self._load(_body())
        self.assertEqual(ledger_descriptors.bitcoin_min_confirmations(), 1)
        self.assertEqual(donation_config.min_confirmations("ergo"),
                         donation_config.DEFAULT_MIN_CONFIRMATIONS)
        self.assertEqual(donation_config.min_confirmations("bitcoin-mainnet"),
                         donation_config.DEFAULT_MIN_CONFIRMATIONS)


if __name__ == "__main__":
    unittest.main()
