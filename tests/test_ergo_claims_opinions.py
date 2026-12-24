"""The on-chain claims about a pair of descriptors (#758, #791).

A claim of a ledger has no weight: the protocol of the ledger does not give where a box
holds the digest of the ``Signed`` whose bibliography the two descriptors need
(``contract/PENDING.md``).
"""
import unittest
from unittest import mock

from tests.config_bootstrap import load_example_config

load_example_config()

from src.reputation_system.contracts.ergo import opinions as ergo_opinions  # noqa: E402


class ClaimsOpinionsTests(unittest.TestCase):
    def test_a_claim_of_a_ledger_has_no_weight_and_no_box_is_read(self):
        read = AssertionError("the node read a box")
        with mock.patch.object(ergo_opinions, "iter_unspent_boxes_by_registers", side_effect=read), \
             mock.patch.object(ergo_opinions, "iter_unspent_boxes_by_address", side_effect=read):
            self.assertEqual(ergo_opinions.claims_opinions({"a" * 64}), [])
            self.assertEqual(ergo_opinions.claims_opinions(), [])


class ClaimReaderEntryTests(unittest.TestCase):
    def test_the_claim_reader_is_apart_from_the_reader_by_node(self):
        from src.reputation_system.envs import LEDGER
        from src.reputation_system.interface import _claim_readers, _opinion_readers

        self.assertIs(_claim_readers()[LEDGER], ergo_opinions.claims_opinions)
        self.assertIsNot(_opinion_readers()[LEDGER], ergo_opinions.claims_opinions)


if __name__ == "__main__":
    unittest.main()
