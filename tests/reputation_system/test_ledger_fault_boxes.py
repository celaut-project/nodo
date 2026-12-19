"""Fault reports stay off the Ergo ledger until the file by digest exists.

The type ``celaut-node-fault`` has a serialized ``FaultEvidence`` in the off-chain proof, and
a big content needs the mode id (contract/PENDING.md). So the node writes no fault box, and
the transaction code has no way to add one.
"""
import unittest
from unittest.mock import patch

from tests.reputation_system.test_offchain_reputation import IMPORT_ERROR

if IMPORT_ERROR is None:
    from src.reputation_system import interface, offchain_proof
    from src.reputation_system.contracts.ergo import transaction


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class LedgerFaultBoxesWaitTests(unittest.TestCase):

    def test_the_transaction_code_has_no_fault_box(self):
        self.assertFalse(hasattr(transaction, "add_fault_boxes"))
        self.assertFalse(hasattr(offchain_proof, "ledger_fault_reports"))

    def test_the_submission_takes_only_the_opinions(self):
        with patch.object(interface.sc, "submit_to_ledger", return_value=True) as submit, \
                patch("src.reputation_system.locator_refresh.record_published"):
            self.assertTrue(interface.submit_reputation(force_submit=True))
        submit.assert_called_once_with(
            submit=transaction.submit_reputation_proof, force_submit=True)

    def test_the_node_says_one_time_that_the_faults_wait(self):
        with patch.object(interface, "_fault_wait_logged", False), \
                patch.object(interface, "LOGGER") as log:
            interface._note_faults_stay_off_the_ledger()
            interface._note_faults_stay_off_the_ledger()
        self.assertEqual(log.call_count, 1)
        self.assertIn("PENDING", log.call_args.args[0])
