"""The announcement carries the conditions of the node: `schedule` (UTC) and `on-close`
(issue #344), and those of the actions that stop or refuse work (issue #969)."""
import os
import time
import unittest
from unittest import mock

IMPORT_ERROR = None
try:
    from tests.config_bootstrap import load_example_config
    load_example_config()
    from protos import celaut_pb2
    from src.gateway import utils as gateway_utils
    from src.utils import terms
    from src.utils import activity_window
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class PeerActivityWindowTests(unittest.TestCase):
    def setUp(self):
        self._tz = os.environ.get("TZ")
        os.environ["TZ"] = "UTC"
        time.tzset()
        self.addCleanup(self._restore)

    def _restore(self):
        if self._tz is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = self._tz
        time.tzset()

    def _peer(self, **window):
        values = {f"activity_window.{key}": value for key, value in window.items()}
        with mock.patch.object(
                activity_window.env_manager, "get",
                side_effect=lambda key, default=None: values.get(key, default)), \
                mock.patch.object(gateway_utils, "_local_payment_contracts", return_value=[]), \
                mock.patch("src.utils.cost_functions.architecture_resources.announced_resources",
                           return_value=[]), \
                mock.patch("src.utils.cost_functions.general_cost_functions.node_advertised_rates",
                           return_value={}):
            return gateway_utils._unsigned_peer([], quiet=True)

    def _spans(self, peer):
        return terms.read_schedule(peer.conditions)

    def _given(self, peer):
        """Which of the conditions with an empty value ``peer`` gives."""
        found = {
            name: terms.find(peer.conditions, rel)
            for name, rel in (("disk", terms.DISK_OVER_AT_MOST),
                              ("reclaim", terms.HIBERNATED_RECLAIM),
                              ("growth", terms.CLOSED_GROWTH))
        }
        self.assertTrue(all(p.value == b"" for p in found.values() if p is not None))
        return {name for name, policy in found.items() if policy is not None}

    def test_a_node_with_a_window_gives_the_three_actions(self):
        peer = self._peer(ENABLED=True, WINDOWS=[{"START": "08:00", "END": "18:00"}])
        self.assertEqual(self._given(peer), {"disk", "reclaim", "growth"})

    def test_closed_growth_needs_an_activity_window(self):
        for window in (dict(ENABLED=False, WINDOWS=[{"START": "08:00", "END": "18:00"}]),
                       dict(ENABLED=True, WINDOWS=[])):
            with self.subTest(window=window):
                self.assertEqual(self._given(self._peer(**window)), {"disk", "reclaim"})

    def test_hibernated_reclaim_needs_a_grace_period(self):
        with mock.patch("src.utils.dead_instances.suspended_grace_seconds", return_value=0):
            self.assertEqual(self._given(self._peer(ENABLED=False)), {"disk"})

    def test_the_conditions_stay_known_in_a_local_copy_of_an_offer(self):
        # `terms.localize` hides the formal of a term that the node does not read.
        peer = self._peer(ENABLED=True, WINDOWS=[{"START": "08:00", "END": "18:00"}])
        offer = celaut_pb2.EstimatedCost()
        offer.conditions.extend(peer.conditions)
        self.assertEqual(self._given(terms.localize(offer, None)), {"disk", "reclaim", "growth"})

    @staticmethod
    def _bytes(peer):
        # The node signs the bytes of the Peer: a different claim is different bytes.
        return peer.SerializeToString(deterministic=True)

    def test_the_spans_are_in_utc_and_carry_on_close(self):
        peer = self._peer(ENABLED=True, WINDOWS=[{"START": "08:00", "END": "18:00"}],
                          ON_CLOSE="hibernate")
        self.assertEqual(self._spans(peer), [(480, 1080)])
        self.assertEqual(terms.read_on_close(peer.conditions), "hibernate")

    def test_a_window_that_passes_midnight_keeps_end_before_start(self):
        peer = self._peer(ENABLED=True, WINDOWS=[{"START": "22:00", "END": "06:00"}])
        self.assertEqual(self._spans(peer), [(1320, 360)])

    def test_two_windows_give_two_spans(self):
        peer = self._peer(ENABLED=True, WINDOWS=[{"START": "12:00", "END": "13:00"},
                                                 {"START": "22:00", "END": "06:00"}])
        self.assertEqual(self._spans(peer), [(720, 780), (1320, 360)])

    def test_no_window_gives_no_schedule_and_no_on_close(self):
        # With no condition schedule the node is always open, so nothing closes and
        # the node says nothing about a close.
        peer = self._peer(ENABLED=False, ON_CLOSE="stop")
        self.assertIsNone(terms.find(peer.conditions, terms.SCHEDULE))
        self.assertEqual(self._spans(peer), [])
        self.assertIsNone(terms.read_on_close(peer.conditions))

    def test_a_changed_schedule_gives_other_bytes(self):
        one = self._peer(ENABLED=True, WINDOWS=[{"START": "08:00", "END": "18:00"}])
        other = self._peer(ENABLED=True, WINDOWS=[{"START": "08:00", "END": "19:00"}])
        self.assertNotEqual(self._bytes(one), self._bytes(other))

    def test_no_schedule_and_a_schedule_are_different_claims(self):
        closed_never = self._peer(ENABLED=False)
        with_hours = self._peer(ENABLED=True, WINDOWS=[{"START": "08:00", "END": "18:00"}])
        self.assertNotEqual(self._bytes(closed_never), self._bytes(with_hours))

    def test_a_change_of_utc_offset_changes_the_bytes(self):
        os.environ["TZ"] = "Europe/Madrid"
        time.tzset()
        window = dict(ENABLED=True, WINDOWS=[{"START": "08:00", "END": "18:00"}])
        with mock.patch.object(activity_window, "datetime") as clock:
            from datetime import datetime as real
            clock.now.return_value = real(2026, 1, 15, 12)
            clock.combine = real.combine
            clock.utcfromtimestamp = real.utcfromtimestamp
            winter = self._peer(**window)
            clock.now.return_value = real(2026, 7, 15, 12)
            summer = self._peer(**window)
        self.assertNotEqual(self._spans(winter), self._spans(summer))
        self.assertNotEqual(self._bytes(winter), self._bytes(summer))


if __name__ == "__main__":
    unittest.main()
