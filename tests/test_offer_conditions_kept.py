"""An instance keeps the conditions of the offer that it started with (issue #981).

The starts go through ``launch_service`` with a real signature and a real SQLite file
(``tests.test_offer_one_start``). The clock is set: the hours of this file are in UTC.
"""
import os
import time
import unittest
from datetime import datetime
from unittest.mock import Mock, patch

from tests.test_offer_one_start import (_Node, _metadata, _service, balancer, launcher,
                                        quote_module)

from protos import celaut_pb2 as celaut  # noqa: E402
from src.database.sql_connection import SQLConnection  # noqa: E402
from src.gateway import gateway  # noqa: E402
from src.gateway.client_gate import Caller  # noqa: E402
from src.manager import hibernation, maintain  # noqa: E402
from src.utils import activity_window, dead_instances, terms  # noqa: E402
from src.utils.config import ConfigManager  # noqa: E402

DAY = 1_700_000_000 - 1_700_000_000 % 86400
#: 09:00 to 17:00, as minutes and as the text of the windows.
OFFERED = "540-1020"
FORCE = "activity_window.FORCE_ACTUAL_ON_CLOSE_POLICY"


def _at(hour):
    return DAY + hour * 3600


class _Window(_Node):
    """A node whose activity window and grace period the test sets."""

    def setUp(self):
        self.addCleanup(time.tzset)
        self.enter(patch.dict(os.environ, {"TZ": "UTC"}))
        time.tzset()
        super().setUp()
        self.now = _at(10)
        self.patch(time, "time", side_effect=lambda: self.now)
        test = self

        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return datetime.fromtimestamp(test.now, tz)

        self.patch(activity_window, "datetime", new=Clock)
        self.values = {}
        self.set_window(("09:00", "17:00"), on_close="stop")
        self.patch(activity_window, "env_manager", new=ConfigManager())
        manager = activity_window.env_manager
        real_get = manager.get
        self.patch(manager, "get", side_effect=lambda key, default=None:
                   self.values[key] if key in self.values else real_get(key, default))
        self.patch(maintain, "sc", new=self.sc)
        self.patch(hibernation, "sc", new=self.sc)
        self.patch(maintain, "descends_from_dev_client", return_value=False)
        self.stop = self.patch(maintain, "stop_instance")
        self.patch(hibernation, "check_can_hibernate")
        self.patch(hibernation, "kill", return_value=True)
        self.grace = 3600
        self.patch(dead_instances, "suspended_grace_seconds", side_effect=lambda: self.grace)

    def set_window(self, *windows, on_close="refuse"):
        self.values["activity_window.ENABLED"] = bool(windows)
        self.values["activity_window.WINDOWS"] = [{"START": a, "END": b} for a, b in windows]
        self.values["activity_window.ON_CLOSE"] = on_close

    def row(self, instance):
        return dict(self.sc._execute("SELECT * FROM local_instances WHERE id = ?",
                                     (instance.token,)).fetchone())

    def stopped(self, hour):
        """The instances that the tick at ``hour`` stops."""
        self.stop.reset_mock()
        self.now = _at(hour)
        maintain.enforce_activity_window()
        return [call.kwargs["token"] for call in self.stop.call_args_list]


class AStartTakesTheConditionsOfItsOffer(_Window):
    def test_the_row_has_the_offer_and_not_the_configuration_of_now(self):
        offer = self.offer(self.load)
        self.set_window(("00:00", "02:00"), on_close="hibernate")
        instance = self.launch(offer)
        row = self.row(instance)
        self.assertEqual((row["launch_schedule"], row["launch_on_close"],
                          row["launch_closes_at"]), (OFFERED, "stop", _at(17)))
        self.assertEqual(self.stopped(12), [])
        self.assertEqual(self.stopped(18), [instance.token])

    def test_a_start_with_no_offer_takes_the_current_ones_and_keeps_them(self):
        instance = self.launch()
        self.assertEqual(self.row(instance)["launch_schedule"], OFFERED)
        self.set_window()
        self.assertEqual(self.stopped(18), [instance.token])

    def test_a_window_added_later_does_not_touch_an_instance_with_none(self):
        self.set_window()
        instance = self.launch()
        self.assertIsNone(self.row(instance)["launch_schedule"])
        self.set_window(("00:00", "01:00"), on_close="stop")
        self.assertEqual(self.stopped(18), [])
        self.assertIsNone(hibernation.closed_reason(instance.token))

    def test_the_offer_admits_a_start_at_an_hour_that_is_now_closed(self):
        offer = self.offer(self.load)
        self.set_window(("00:00", "02:00"))
        with self.assertRaisesRegex(Exception, "activity window"):
            self.launch()
        self.assertEqual(self.row(self.launch(offer))["launch_schedule"], OFFERED)

    def test_the_offer_refuses_a_start_outside_its_hours_and_stays_free(self):
        self.now = _at(18)
        offer = self.offer(self.load)
        self.set_window()
        with self.assertRaisesRegex(Exception, "09:00 and 17:00 UTC"):
            self.launch(offer)
        self.assertEqual(self.used(), 0)
        self.assertEqual(self.machines, 0)

    def test_an_offer_with_no_schedule_admits_a_start_on_a_closed_node(self):
        self.set_window()
        offer = self.offer(self.load)
        self.set_window(("00:00", "02:00"), on_close="stop")
        instance = self.launch(offer)
        self.assertIsNone(self.row(instance)["launch_schedule"])
        self.assertEqual(self.stopped(18), [])


class TheWakeAndTheGrowthFollowTheRow(_Window):
    def setUp(self):
        super().setUp()
        self.set_window(("09:00", "17:00"), on_close="hibernate")
        self.instance = self.launch()
        self.set_window(("00:00", "02:00"), on_close="stop")
        self.wake = self.patch(hibernation, "wake_instance", return_value=True)

    def test_it_hibernates_and_wakes_at_the_hours_of_its_offer(self):
        self.assertEqual(self.stopped(18), [])
        self.assertTrue(self.sc.is_local_instance_hibernated(id=self.instance.token))
        self.now = _at(24 + 1)  # The window of now is open, the one of the offer is not.
        maintain.enforce_activity_window()
        self.wake.assert_not_called()
        self.now = _at(24 + 10)
        maintain.enforce_activity_window()
        self.wake.assert_called_once()

    def test_growth_is_refused_while_the_schedule_of_the_offer_is_closed(self):
        self.now = _at(10)
        self.assertIsNone(hibernation.closed_reason(self.instance.token))
        self.now = _at(24 + 1)
        self.assertIn("09:00 and 17:00", hibernation.closed_reason(self.instance.token))

    def test_the_gateway_refuses_the_growth(self):
        request = celaut.ModifyServiceSystemResourcesInput(
            service_token=self.instance.token, hibernated=False)
        self.sc.hibernate_local_instance(self.instance.token)
        self.now = _at(18)
        context = Mock(peer=lambda: "ipv4:10.0.0.9:5555")
        with patch.object(gateway, "sc", self.sc), \
                patch.object(gateway, "parse_with_client", return_value=(request, Caller("", ""))), \
                patch.object(gateway, "require_father"), \
                patch.object(gateway, "descends_from_dev_client", return_value=False), \
                patch.object(gateway, "spend_mu") as spend:
            with self.assertRaisesRegex(Exception, "09:00 and 17:00"):
                list(gateway.Gateway.ModifyServiceSystemResources(Mock(), iter(()), context))
        spend.assert_not_called()


class TheForcedSettingTakesTheConfigurationOfNow(_Window):
    def setUp(self):
        super().setUp()
        self.set_window()
        self.free = self.launch()           # No schedule.
        self.set_window(("09:00", "17:00"), on_close="stop")
        self.bound = self.launch()          # 09:00 to 17:00, stop.
        self.set_window(("17:00", "20:00"), on_close="stop")

    def test_off_the_rows_count(self):
        self.values[FORCE] = False
        self.assertEqual(self.stopped(18), [self.bound.token])
        self.assertIsNotNone(hibernation.closed_reason(self.bound.token))
        self.assertIsNone(hibernation.closed_reason(self.free.token))

    def test_on_the_current_schedule_and_on_close_apply_to_all(self):
        self.values[FORCE] = True
        self.assertEqual(self.stopped(18), [])
        self.assertIsNone(hibernation.closed_reason(self.bound.token))
        self.assertCountEqual(self.stopped(12), [self.free.token, self.bound.token])
        self.assertIn("activity window", hibernation.closed_reason(self.free.token))

    def test_on_a_start_with_an_offer_has_the_current_hours(self):
        self.set_window(("09:00", "17:00"))
        offer = self.offer(self.load)
        self.set_window(("17:00", "20:00"))
        self.values[FORCE] = True
        with self.assertRaisesRegex(Exception, "activity window"):
            self.launch(offer)
        self.assertEqual(self.used(), 0)


class TheReclaimOfHibernatedInstancesFollowsTheOffer(_Window):
    def hibernated(self, grace):
        self.grace = grace
        instance = self.launch()
        self.sc.hibernate_local_instance(instance.token)
        self.sc.mark_hibernated_unpaid(instance.token)
        self.sc._execute("UPDATE local_instances SET balance_mu = '0' WHERE id = ?",
                         (instance.token,))
        return instance.token

    def reclaimable(self):
        return [row["id"] for row in maintain._reclaimable_for_room()]

    def test_only_an_offer_with_the_condition_lets_the_node_make_room(self):
        without = self.hibernated(grace=0)
        with_it = self.hibernated(grace=3600)
        self.assertEqual(self.reclaimable(), [with_it])
        # The setting of now does not change it, and the other one forces it.
        self.grace = 0
        self.assertEqual(self.reclaimable(), [with_it])
        self.values[FORCE] = True
        self.assertEqual(self.reclaimable(), [])
        self.grace = 3600
        self.assertCountEqual(self.reclaimable(), [without, with_it])


class TheBalancerRanksThisNodeByTheOffer(_Window):
    """With delegation on. The peer hibernates inside the funded life: worse than a node
    with no close, better than one that stops. It is a candidate only when the conditions of
    the client have the same hours (#979)."""

    CONFIG = {**_Window.CONFIG, "network__DELEGATE_EXECUTION": True}

    def setUp(self):
        super().setUp()
        self.now = _at(17) - 5
        self.set_window()
        self.peer = quote_module.generate_estimated_cost(
            metadata=_metadata(), config=celaut.Configuration(),
            resources=_service().container.resources, arch="linux/amd64", service=_service())
        del self.peer.conditions[:]
        self.peer.conditions.extend([terms.schedule([(540, 1020)]), terms.on_close("hibernate")])
        self.patch(balancer, "quotes_from_peers", return_value={"peer": self.peer})

    def order(self, offer):
        """The candidates of the launcher, in the order in which it tries them."""
        order, real = [], launcher.execution_balancer

        def candidates(**kwargs):
            order.extend(peer for peer, _ in real(**kwargs))
            return iter(())

        with patch.object(launcher, "execution_balancer", side_effect=candidates):
            with self.assertRaises(Exception):
                self.launch(offer)
        return order

    def test_a_window_added_after_the_offer_does_not_send_the_start_away(self):
        offer = self.offer(self.load)
        self.set_window(("09:00", "17:00"), on_close="stop")
        self.assertEqual(self.order(offer), ["local"])
        self.assertEqual(self.order(None), ["peer", "local"])
        self.values[FORCE] = True
        self.assertEqual(self.order(offer), ["peer", "local"])

    def test_a_window_removed_after_the_offer_still_counts(self):
        self.set_window(("09:00", "17:00"), on_close="stop")
        offer = self.offer(self.load)
        self.set_window()
        self.assertEqual(self.order(offer), ["peer", "local"])
        self.assertEqual(self.order(None), ["local"])
        self.values[FORCE] = True
        self.assertEqual(self.order(offer), ["local"])


class TheRowKeepsTheTermsOfTheOffer(unittest.TestCase):
    def test_the_conditions_of_an_offer_become_the_columns(self):
        conditions = [terms.schedule([(1320, 120), (540, 1020)]), terms.on_close("hibernate"),
                      terms.make(terms.HIBERNATED_RECLAIM, b"")]
        kept = terms.kept_terms(conditions)
        self.assertEqual(kept["launch_on_close"], "hibernate")
        self.assertEqual(terms.parse_spans(kept["launch_schedule"]), [(540, 1020), (1320, 120)])
        self.assertTrue(kept["launch_hibernated_reclaim"])
        self.assertEqual(terms.kept_terms([]), {
            "launch_on_close": "refuse", "launch_schedule": None,
            "launch_hibernated_reclaim": False})


if __name__ == "__main__":
    unittest.main()
