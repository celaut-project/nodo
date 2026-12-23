"""An error of one function of the manager pass does not stop the others (#829)."""
import unittest
from unittest import mock

IMPORT_ERROR = None
try:
    from src.manager import maintain
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc
    maintain = None  # type: ignore[assignment]

LONG_STEPS = ("check_ergo_node_availability", "check_dev_clients", "check_wanted_service")
SHORT_STEPS = (
    "drain_wanted_inbox", "maintain_vmachines", "revive_suspended_instances",
    "reap_expired_suspensions", "sweep_dead_instances", "sweep_balance_movements",
    "maintain_delegated_instances", "close_orphaned_delegated_endpoints",
    "enforce_activity_window", "maintain_clients", "peer_deposits", "scheduler_tick",
    "energy_tick", "donations_tick", "onchain_reputation_tick", "offchain_reputation_tick",
    "gossip_pull_tick", "gossip_push_tick", "chat_sync_tick", "announcement_change_tick",
    "locator_refresh_tick",
)


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class ManagerPassStepTests(unittest.TestCase):

    def setUp(self):
        self.said = []
        self.steps = {}
        for name in LONG_STEPS + SHORT_STEPS:
            self.steps[name] = mock.patch.object(maintain, name).start()
        self.steps["finish_due_stops"] = mock.patch.object(
            maintain.stopping, "finish_due_stops").start()
        mock.patch.object(maintain, "sleep").start()
        mock.patch.object(maintain.log, "LOGGER", self.said.append).start()
        mock.patch.object(maintain, "DEBUG_MODE", lambda: False).start()
        mock.patch.object(maintain, "SHORT_INTERVAL_COUNT", 3).start()
        mock.patch.object(maintain, "wanted_services", set()).start()
        mock.patch.object(maintain, "wanted_services_retry", set()).start()
        self.addCleanup(mock.patch.stopall)

    def test_the_pass_runs_the_other_functions_and_keeps_the_count(self):
        check = self.steps["check_ergo_node_availability"]
        check.side_effect = RuntimeError("cannot schedule new futures")

        count = maintain._manager_pass(3)

        self.assertEqual(count, 1)
        for name, step in self.steps.items():
            if name != "check_wanted_service":
                self.assertEqual(step.call_count, 1, name)
        self.assertIn("cannot schedule new futures", "\n".join(self.said))

        # The next pass does not repeat the long interval.
        self.assertEqual(maintain._manager_pass(count), 2)
        self.assertEqual(check.call_count, 1)

    def test_each_function_can_raise_and_the_others_still_run(self):
        for name, step in self.steps.items():
            step.side_effect = RuntimeError(name)
        maintain.wanted_services.add("a")
        maintain.wanted_services_retry.add("b")

        self.assertEqual(maintain._manager_pass(3), 1)

        for name, step in self.steps.items():
            self.assertEqual(step.call_count, 2 if name == "check_wanted_service" else 1, name)


if __name__ == "__main__":
    unittest.main()
