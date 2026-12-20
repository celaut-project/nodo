"""The two score keys of descriptor claims (#758): the readers and the validation."""
import unittest
from unittest import mock

IMPORT_ERROR = None
try:
    from tests.config_bootstrap import load_example_config
    load_example_config()

    from src.reputation_system import offchain_credit
    from src.utils.config_validation import (
        ConfigValidationError,
        validate_balancers_config,
    )
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc


def _read(values):
    """Run the two readers with these ``balancers`` values."""
    def get(key, default=None):
        return values.get(key.split(".", 1)[1], default)
    with mock.patch.object(offchain_credit, "ConfigManager") as manager, \
            mock.patch.object(offchain_credit, "LOGGER") as log:
        manager.return_value.get.side_effect = get
        return (offchain_credit.claim_enter_score(),
                offchain_credit.claim_leave_score(), log)


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class ClaimScoreReaderTests(unittest.TestCase):

    def test_absent_keys_give_the_defaults(self):
        enter, leave, log = _read({})
        self.assertEqual((enter, leave), (0.5, 0.25))
        log.assert_not_called()

    def test_set_values_are_read(self):
        enter, leave, _ = _read({"DESCRIPTOR_CLAIM_ENTER_SCORE": 0.7,
                                 "DESCRIPTOR_CLAIM_LEAVE_SCORE": "0.1"})
        self.assertEqual((enter, leave), (0.7, 0.1))

    def test_a_value_that_is_not_a_number_gives_a_log_line_and_the_default(self):
        enter, leave, log = _read({"DESCRIPTOR_CLAIM_ENTER_SCORE": "high"})
        self.assertEqual((enter, leave), (0.5, 0.25))
        log.assert_called()

    def test_a_score_of_one_or_more_gives_the_default(self):
        enter, _, log = _read({"DESCRIPTOR_CLAIM_ENTER_SCORE": 1.0})
        self.assertEqual(enter, 0.5)
        log.assert_called()

    def test_a_leave_score_above_the_enter_score_gives_a_value_in_the_band(self):
        enter, leave, log = _read({"DESCRIPTOR_CLAIM_ENTER_SCORE": 0.2,
                                   "DESCRIPTOR_CLAIM_LEAVE_SCORE": 0.4})
        self.assertEqual(enter, 0.2)
        self.assertLessEqual(leave, enter)
        log.assert_called()

    def test_the_shipped_example_gives_the_defaults(self):
        from src.utils.config import ConfigManager
        balancers = ConfigManager().get("balancers", {})
        self.assertEqual(balancers["DESCRIPTOR_CLAIM_ENTER_SCORE"], 0.5)
        self.assertEqual(balancers["DESCRIPTOR_CLAIM_LEAVE_SCORE"], 0.25)


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class ClaimScoreValidationTests(unittest.TestCase):

    def test_valid_scores_pass(self):
        validate_balancers_config({"balancers": {
            "DESCRIPTOR_CLAIM_ENTER_SCORE": 0.5, "DESCRIPTOR_CLAIM_LEAVE_SCORE": 0.5}})

    def test_a_score_out_of_range_is_refused(self):
        for key in ("DESCRIPTOR_CLAIM_ENTER_SCORE", "DESCRIPTOR_CLAIM_LEAVE_SCORE"):
            for bad in (-0.1, 1, 2, "x"):
                with self.subTest(key=key, bad=bad):
                    with self.assertRaises(ConfigValidationError):
                        validate_balancers_config({"balancers": {key: bad}})

    def test_a_leave_score_above_the_enter_score_is_refused(self):
        with self.assertRaises(ConfigValidationError):
            validate_balancers_config({"balancers": {
                "DESCRIPTOR_CLAIM_ENTER_SCORE": 0.3,
                "DESCRIPTOR_CLAIM_LEAVE_SCORE": 0.4}})


if __name__ == "__main__":
    unittest.main()
