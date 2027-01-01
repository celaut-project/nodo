"""A start that fails after its instance exists stops that instance (#830).

The starts go through ``launch_service``, ``local_execution``, ``delegate_execution`` and
``stop_instance``, with a real SQLite file. Only the virtualizer, the load of the node and
the peers are simulated.
"""
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import grpc

from tests import test_offer_one_start as base

from protos import celaut_pb2 as celaut  # noqa: E402
from src.gateway.iterables import start_service_iterable  # noqa: E402
from src.gateway.launcher import failed_start  # noqa: E402
from src.manager import maintain, manager  # noqa: E402
from src.utils import dead_instances  # noqa: E402

launcher, local, delegation = base.launcher, base.local, base.delegation
REAL_START = delegation.BeeClient.start_service
REAL_CONNECT = getattr(delegation, "_connect", None)
INITIAL = 10 ** 9


class _Failed(base._Node):
    def setUp(self):
        super().setUp()
        self.kill = self.patch(manager, "kill")
        self.patch(manager, "IOBigData")
        self.patch(manager, "_death_record", return_value={})
        self.patch(manager.dead_instances, "write_death_record")

    def rows(self, table="local_instances"):
        return [dict(r) for r in self.sc._execute(f"SELECT * FROM {table}").fetchall()]

    def alive(self, table="local_instances"):
        return [r for r in self.rows(table) if r["killed_at"] is None]

    def fail_the_slots(self):
        return patch.object(local.utils, "get_local_ip_from_network",
                            side_effect=RuntimeError("no address"))

    def candidates(self, *peers):
        quote = celaut.EstimatedCost(cost=celaut.Amount(n="0"))
        return patch.object(launcher, "execution_balancer",
                            return_value=iter([(peer, quote) for peer in peers]))

    def assert_the_charge_stays(self, initial_mu=INITIAL, table="local_instances"):
        self.assertEqual(self.funds(), base.FUNDS - initial_mu)
        row, = self.rows(table)
        self.assertEqual(int(row["balance_mu"]), 0)
        self.assertEqual(row["death_reason"], dead_instances.LAUNCH_FAILED)


class ALocalStart(_Failed):
    def test_a_failure_in_the_uri_slots_stops_the_instance(self):
        with self.fail_the_slots(), self.assertRaisesRegex(Exception, "no address"):
            self.launch(initial_mu=INITIAL)
        self.kill.assert_called_once_with(vmachine_id="vm-1", archive=True)
        self.assertEqual(self.alive(), [])
        self.assert_the_charge_stays()

    def test_a_failure_to_store_the_definition_stops_the_instance(self):
        with patch.object(local.sc, "set_local_instance_definition",
                          side_effect=RuntimeError("no disk")), \
                self.assertRaisesRegex(Exception, "no disk"):
            self.launch(initial_mu=INITIAL)
        self.assertEqual(self.alive(), [])
        self.assert_the_charge_stays()

    def test_a_failure_after_the_launch_returns_stops_the_instance(self):
        with patch.object(launcher.demand_history, "record_admission",
                          side_effect=RuntimeError("late")), \
                self.assertRaisesRegex(Exception, "late"):
            self.launch(initial_mu=INITIAL)
        self.assertEqual(self.alive(), [])
        self.assert_the_charge_stays()

    def test_the_offer_stays_used(self):
        offer = self.offer(base.IDLE)
        with self.fail_the_slots(), self.assertRaises(Exception):
            self.launch(offer)
        self.assertEqual(self.used(), 1)

    def next_candidate(self):
        """A second candidate, a peer, that records what is alive when it starts."""
        seen = []

        def delegate(**_):
            seen.append(len(self.alive()))
            return celaut.ServiceInstance(token="on-the-peer")

        self.patch(launcher, "_funding_failure", return_value=None)
        self.patch(launcher, "_claim_offer", side_effect=lambda peer, cost, *a: (cost, None, False))
        self.patch(launcher, "_delegation_terms", return_value=(0, 0))
        self.patch(launcher, "delegate_execution", side_effect=delegate)
        return seen

    def test_no_next_candidate_after_a_guest_that_ran(self):
        seen = self.next_candidate()
        with self.fail_the_slots(), self.candidates("local", "peer"), \
                self.assertRaises(failed_start.InstanceStillRuns):
            self.launch(initial_mu=INITIAL)
        self.assertEqual(seen, [])
        self.assertEqual(self.alive(), [])
        self.assert_the_charge_stays()

    def check_no_next_candidate(self, broken):
        seen = self.next_candidate()
        with broken, self.fail_the_slots(), self.candidates("local", "peer"), \
                patch.object(failed_start.log, "LOGGER") as logger, \
                self.assertRaises(failed_start.InstanceStillRuns) as raised:
            self.launch(initial_mu=INITIAL)
        self.assertIn("no address", str(raised.exception))
        self.assertEqual(seen, [])
        self.assertEqual(len(self.alive()), 1)
        self.assertTrue(any("vm-1" in str(c) and "can still run" in str(c)
                            for c in logger.call_args_list))
        self.assertEqual(self.funds(), base.FUNDS - INITIAL)

    def test_a_stop_that_raises_ends_the_launch(self):
        self.check_no_next_candidate(
            patch.object(manager, "kill", side_effect=RuntimeError("kill failed")))

    def test_a_stop_that_does_nothing_ends_the_launch(self):
        self.check_no_next_candidate(
            patch.object(local.sc, "settle_stop", side_effect=RuntimeError("locked")))


class _Delegated(_Failed):
    CONFIG = base.TheCallerSendsEachOfferOnce.CONFIG

    def setUp(self):
        super().setUp()
        self.figures, self.launch_ts = {}, None
        self.peer, self.other = base._Peer(self), base._Peer(self, price=200)
        peers = {p.signer.peer_id: p for p in (self.peer, self.other)}
        self.enter(patch.dict(base.peer_quotes._claimed, clear=True))
        same = SimpleNamespace(local_mu_per_unit=1, peer_mu_per_unit=1)
        self.patch(delegation, "matching_payment_system", return_value=same)
        self.patch(delegation, "peer_channel", side_effect=peers.get)
        # A simulated peer has no channel to connect.
        self.patch(delegation, "_connect", side_effect=lambda channel: (
            REAL_CONNECT(channel) if isinstance(channel, grpc.Channel) else None))
        self.patch(delegation, "get_client_id_on_other_peer", return_value="me")
        self.patch(delegation.utils, "service_extended", side_effect=lambda config, **_: config)
        self.patch(delegation.BeeClient, "start_service",
                   side_effect=lambda peer, *a, **k: peer.start(peer, *a, **k))
        self.patch(delegation, "balance_on_other_peer", return_value=10 ** 15)
        self.patch(delegation.delegated_endpoints, "should_tunnel", return_value=False)
        self.patch(delegation, "_check_start", side_effect=self.check_start)
        self.patch(delegation, "priced_shape", return_value={})
        # The balancer and the price of this node are not what these tests look at.
        self.patch(launcher, "_funding_failure", return_value=None)
        self.patch(launcher, "_claim_offer",
                   side_effect=lambda peer, cost, *a: (cost, self.peer.sign(self.peer.price), False))
        self.patch(launcher, "_delegation_terms", return_value=(0, 0))
        self.patch(launcher, "estimate_cost_on_peer",
                   return_value=celaut.EstimatedCost(cost=celaut.Amount(n="0")))
        self.kill = self.patch(manager, "kill")
        self.patch(manager, "_death_record", return_value={})
        self.patch(manager.utils, "generate_uris_by_peer_id", side_effect=lambda *_: iter(["peer:1"]))
        self.patch(manager, "node_channel")
        self.patch(maintain, "close_delegated_charge")
        self.stop = self.patch(manager.BeeClient, "stop_service",
                               return_value=SimpleNamespace(amount=celaut.Amount(n="0")))

    check_start = base.TheCallerSendsEachOfferOnce.check_start

    def candidates_of_one_peer(self):
        return self.candidates(self.peer.signer.peer_id)


class ADelegatedStart(_Delegated):
    def fail_after_the_start(self):
        return patch.object(launcher.demand_history, "record_admission",
                            side_effect=RuntimeError("late"))

    def check_stopped(self):
        stopped, = {c.kwargs["token"] for c in self.stop.call_args_list}
        self.assertIn(stopped, self.figures)
        row, = self.rows("delegated_instances")
        self.assertIsNotNone(row["killed_at"])
        self.assertEqual(int(row["balance_mu"]), 0)

    def test_a_failure_after_the_start_returns_stops_the_child(self):
        with self.fail_after_the_start(), self.candidates_of_one_peer(), \
                self.assertRaisesRegex(Exception, "late"):
            self.launch(initial_mu=INITIAL)
        self.check_stopped()
        self.assertEqual(self.funds(), base.FUNDS - INITIAL)

    def test_a_full_descriptor_store_after_the_peer_ran_keeps_the_charge(self):
        """#819: the guest could use what the father paid. No other peer is tried."""
        from src.utils.descriptor_store import DescriptorStoreFull
        full = DescriptorStoreFull("full")
        with patch.object(delegation.SQLConnection, "add_delegated_instance", side_effect=full), \
                self.candidates_of_one_peer(), self.assertRaisesRegex(Exception, "full"):
            self.launch(initial_mu=INITIAL)
        self.assertEqual(len(self.figures), 1)
        self.assertEqual(self.funds(), base.FUNDS - INITIAL)

    def test_a_forced_start_stops_the_child(self):
        with patch.object(launcher.sc, "pop_forced_execution_peer",
                          return_value=self.peer.signer.peer_id), \
                patch.object(launcher.sc, "peer_exists", return_value=True), \
                patch.object(launcher, "bind_child_token", side_effect=RuntimeError("late")), \
                self.assertRaisesRegex(Exception, "late"):
            self.launch(initial_mu=INITIAL, recursion_guard_token="forced")
        self.check_stopped()
        self.assertEqual(self.funds(), base.FUNDS - INITIAL)

    def test_a_child_that_the_peer_does_not_stop_ends_the_launch(self):
        self.stop.side_effect = RuntimeError("peer is down")
        with self.fail_after_the_start(), self.candidates_of_one_peer(), \
                self.assertRaises(failed_start.InstanceStillRuns) as raised:
            self.launch(initial_mu=INITIAL)
        self.assertIn("late", str(raised.exception))
        self.assertEqual(len(self.alive("delegated_instances")), 1)
        self.assertEqual(self.funds(), base.FUNDS - INITIAL)

    def test_a_child_that_is_not_recorded_and_not_stopped_ends_the_launch(self):
        with patch.object(delegation.SQLConnection, "add_delegated_instance",
                          side_effect=RuntimeError("no disk")), \
                patch.object(delegation.BeeClient, "stop_service",
                             side_effect=RuntimeError("peer is down")), \
                patch.object(delegation.delegated_endpoints, "close") as close, \
                self.candidates(self.peer.signer.peer_id, self.other.signer.peer_id), \
                self.assertRaises(failed_start.InstanceStillRuns) as raised:
            self.launch(initial_mu=INITIAL)
        self.assertIn("no disk", str(raised.exception))
        self.assertEqual(len(self.figures), 1)
        close.assert_called_once()


class _NoAnswer(grpc.RpcError):
    def code(self):
        return grpc.StatusCode.DEADLINE_EXCEEDED


class ADelegatedStartThatRanKeepsTheCharge(_Delegated):
    """#852: the charge goes back only when nothing ran and the failure is of this node."""

    def two_peers(self):
        return self.candidates(self.peer.signer.peer_id, self.other.signer.peer_id)

    def assert_kept_and_no_other_candidate(self, broken, error):
        with broken, self.two_peers(), self.assertRaisesRegex(Exception, error):
            self.launch(initial_mu=INITIAL)
        self.assertEqual(self.funds(), base.FUNDS - INITIAL)
        self.assertEqual(delegation.BeeClient.start_service.call_count, 1)

    def test_a_child_that_this_node_cannot_record(self):
        self.assert_kept_and_no_other_candidate(
            patch.object(delegation.SQLConnection, "add_delegated_instance",
                         side_effect=RuntimeError("no disk")), "no disk")
        self.stop.assert_called_once()

    def test_a_child_that_cannot_be_recorded_or_stopped(self):
        with patch.object(delegation.BeeClient, "stop_service",
                          side_effect=RuntimeError("peer is down")):
            self.assert_kept_and_no_other_candidate(
                patch.object(delegation.SQLConnection, "add_delegated_instance",
                             side_effect=RuntimeError("no disk")), "no disk")

    def test_a_start_with_no_answer(self):
        with patch.object(delegation.orphan_starts, "stop_orphan", return_value=False) as orphan:
            self.assert_kept_and_no_other_candidate(
                patch.object(self.peer, "start", side_effect=_NoAnswer("late answer")),
                "late answer")
        orphan.assert_called_once()

    def test_a_peer_with_a_closed_port(self):
        """Nothing is sent: the charge goes back and the next candidate is tried."""
        channel = grpc.insecure_channel("127.0.0.1:1")
        self.addCleanup(channel.close)
        closed, other = self.peer.signer.peer_id, self.other
        delegation.peer_channel.side_effect = lambda peer: channel if peer == closed else other
        # A real channel is asked as in the node.
        delegation.BeeClient.start_service.side_effect = lambda peer, *a, **k: (
            REAL_START(peer, *a, **k) if isinstance(peer, grpc.Channel)
            else peer.start(peer, *a, **k))
        self.patch(delegation.statement_check, "peer_call_timeout", return_value=1.0)
        with patch.object(channel, "close", wraps=channel.close) as close, \
                self.candidates(closed, other.signer.peer_id):
            self.launch(initial_mu=INITIAL)
        close.assert_called_once()
        self.assertEqual(self.funds(), base.FUNDS - INITIAL)
        self.assertEqual(len(self.figures), 1)

    def test_a_peer_that_this_node_did_not_ask(self):
        with patch.object(delegation, "balance_on_other_peer", return_value=None), \
                self.candidates_of_one_peer(), self.assertRaisesRegex(Exception, "balance"):
            self.launch(initial_mu=INITIAL)
        self.assertEqual(self.funds(), base.FUNDS)


class TheReferenceOfAStart(unittest.TestCase):
    def test_a_reference_that_cannot_be_stored_stops_the_instance(self):
        iterable = object.__new__(start_service_iterable.StartServiceIterable)
        iterable.start_ref = b"\x01" * 32
        instance = celaut.ServiceInstance(token="vm-1")
        with patch.object(iterable, "_caller", return_value="client-1", create=True), \
                patch.object(iterable, "_launch", return_value=instance, create=True), \
                patch.object(start_service_iterable, "SQLConnection") as sql, \
                patch.object(failed_start, "stop_with_notice", return_value=0) as stop:
            sql.return_value.finish_start_ref.side_effect = RuntimeError("locked")
            with self.assertRaisesRegex(RuntimeError, "locked"):
                next(iterable.generate())
        stop.assert_called_once_with("vm-1", dead_instances.LAUNCH_FAILED, credit=False)
        sql.return_value.fail_start_ref.assert_called_once()


if __name__ == "__main__":
    unittest.main()
