"""A node that delegates says so in its quote (#551), at its own price (#577).

What the tests protect:

* the quote is always the price of this node: the local price when it has room, and its
  own price when only a peer that it covers can run the service. It is never the price of
  a peer;
* a peer is a candidate only if the price of this node covers what the peer quoted;
* each hop gives its peers less time than it has, and a node with too little time,
  or one already asking about the same service, answers with its local price only;
* the lists of the operator still end the quote: they refuse the domain everywhere;
* the launch charges the client the price of this node, keeps the build of this node
  out of what it sends the peer, and deposits only that on the peer.
"""
import threading
import time
import unittest
from contextlib import ExitStack
from types import SimpleNamespace
from unittest import mock

IMPORT_ERROR = None
try:
    from tests.config_bootstrap import load_example_config
    load_example_config()
    from protos import celaut_pb2 as celaut
    from src.utils.descriptor_blocks import SignedBlocks
    from protos import registry_pb2
    from src.balancers.execution_balancer import execution_balancer as balancer_mod
    from src.gateway.iterables import estimated_cost_iterable as cost_mod
    from src.gateway.launcher import launch_service as launch_mod
    from src.utils.cost_functions import delegated_quote
    from src.utils.network_policy import HiddenModeRejection, NetworkPolicyRejection, Rejection
    from src.utils.singleton import Singleton
    from src.utils.tools.query_cache import QueryCache
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc


def amount(value):
    return celaut.Amount(n=str(value))


def price(cost, init=None, maximum=None):
    estimated = celaut.EstimatedCost(cost=amount(cost))
    if init is not None:
        estimated.init_maintenance_cost.CopyFrom(amount(init))
    if maximum is not None:
        estimated.max_maintenance_cost.CopyFrom(amount(maximum))
    return estimated


def cheapest_first(estimated_costs, **_):
    """A stand-in for the sorter: by start cost only, no reputation."""
    return iter(sorted(estimated_costs.items(), key=lambda item: int(item[1].cost.n)))


def as_read(answer):
    """The answer of a handler, as the caller gets it."""
    return answer.message() if isinstance(answer, SignedBlocks) else answer


class _FreshCache:
    def setUp(self):
        previous = Singleton._instances.pop(QueryCache, None)

        def restore():
            Singleton._instances.pop(QueryCache, None)
            if previous is not None:
                Singleton._instances[QueryCache] = previous

        self.addCleanup(restore)


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class TimeBudgetTests(unittest.TestCase):
    def test_each_hop_keeps_a_fifth_and_gives_the_rest(self):
        context = SimpleNamespace(time_remaining=lambda: 10.0)
        self.assertAlmostEqual(delegated_quote.delegation_time_budget(context), 8.0)

    def test_a_short_deadline_keeps_at_least_the_minimum_for_this_node(self):
        context = SimpleNamespace(time_remaining=lambda: 0.9)
        self.assertAlmostEqual(delegated_quote.delegation_time_budget(context), 0.7)

    def test_with_too_little_time_the_peers_are_not_asked(self):
        context = SimpleNamespace(time_remaining=lambda: 0.6)
        self.assertIsNone(delegated_quote.delegation_time_budget(context))

    def test_the_budget_ends_the_tree_of_questions(self):
        # Each hop passes on what it gives its peers. The chain stops by itself.
        remaining, hops = 10.0, 0
        while True:
            budget = delegated_quote.delegation_time_budget(SimpleNamespace(time_remaining=lambda: remaining))
            if budget is None:
                break
            remaining, hops = budget, hops + 1
        self.assertLess(hops, 20)

    def test_a_caller_with_no_deadline_gets_the_cost_timeout(self):
        context = SimpleNamespace(time_remaining=lambda: None)
        with mock.patch.object(delegated_quote.env_manager, "get", return_value=5):
            self.assertAlmostEqual(delegated_quote.delegation_time_budget(context), 4.0)
        with mock.patch.object(delegated_quote.env_manager, "get", return_value=5):
            self.assertAlmostEqual(delegated_quote.delegation_time_budget(None), 4.0)

    def test_the_no_deadline_of_grpc_gets_the_cost_timeout(self):
        # What grpcio gives a call with no deadline: not None (#556).
        context = SimpleNamespace(time_remaining=lambda: 9.223372036854776e18)
        with mock.patch.object(delegated_quote.env_manager, "get", return_value=5):
            self.assertAlmostEqual(delegated_quote.delegation_time_budget(context), 4.0)

    def test_the_budget_is_never_too_long_for_wait(self):
        for configured in (9.2e18, float("inf"), float("nan"), "x"):
            with mock.patch.object(delegated_quote.env_manager, "get", return_value=configured):
                budget = delegated_quote.delegation_time_budget(None)
            self.assertAlmostEqual(budget, 8.0)


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class OneRoundPerServiceTests(_FreshCache, unittest.TestCase):
    def test_a_question_that_comes_back_does_not_start_a_second_round(self):
        with delegated_quote.asking_peers_for("svc") as first:
            self.assertTrue(first)
            with delegated_quote.asking_peers_for("svc") as again:
                self.assertFalse(again)
            with delegated_quote.asking_peers_for("other") as other:
                self.assertTrue(other)
        with delegated_quote.asking_peers_for("svc") as later:
            self.assertTrue(later)

    def test_the_round_ends_also_on_an_error(self):
        with self.assertRaises(RuntimeError):
            with delegated_quote.asking_peers_for("svc"):
                raise RuntimeError("peer exploded")
        with delegated_quote.asking_peers_for("svc") as first:
            self.assertTrue(first)

    def test_the_loop_key_does_not_see_the_deposit(self):
        # A -> B -> A converts the deposit twice, with a rounding: 100 comes back as 99.
        # A client that gives no deposit gets one from this node before the peers.
        keys = {
            delegated_quote.loop_key("svc", celaut.Configuration(initial_mu=amount(mu)))
            for mu in (100, 99)
        } | {delegated_quote.loop_key("svc", celaut.Configuration())}
        self.assertEqual(len(keys), 1)

    def test_the_loop_key_sees_the_rest_of_the_question(self):
        base = delegated_quote.loop_key("svc", celaut.Configuration())
        env = celaut.Configuration()
        env.environment_variables.add(key="MODE", value=b"fast")
        self.assertNotEqual(delegated_quote.loop_key("svc", env), base)
        self.assertNotEqual(delegated_quote.loop_key("other", celaut.Configuration()), base)


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class QuotesFromPeersTests(unittest.TestCase):
    def _ask(self, delays, timeout):
        seen = {}

        def estimate(peer_id, timeout=None, **_):
            seen[peer_id] = timeout
            time.sleep(delays[peer_id])
            return price(100)

        with mock.patch.object(balancer_mod, "peers_id_iterator", return_value=iter(list(delays))), \
                mock.patch.object(balancer_mod, "should_skip_peer", return_value=False), \
                mock.patch.object(balancer_mod, "estimate_cost_on_peer", side_effect=estimate):
            started = time.monotonic()
            quotes = balancer_mod.quotes_from_peers(
                resources=registry_pb2.Resources(), metadata=registry_pb2.Metadata(),
                configuration=celaut.Configuration(), timeout=timeout,
            )
            return quotes, seen, time.monotonic() - started

    def test_the_peers_are_asked_at_the_same_time(self):
        quotes, _, elapsed = self._ask({"a": 0.3, "b": 0.3, "c": 0.3}, timeout=None)
        self.assertEqual(set(quotes), {"a", "b", "c"})
        self.assertLess(elapsed, 0.8)

    def test_a_late_peer_does_not_hold_the_answer_and_each_peer_gets_the_deadline(self):
        quotes, seen, elapsed = self._ask({"fast": 0.0, "late": 2.0}, timeout=0.4)
        self.assertEqual(set(quotes), {"fast"})
        self.assertLess(elapsed, 1.5)
        self.assertEqual(seen, {"fast": 0.4, "late": 0.4})

    def test_the_peer_call_gets_the_shorter_timeout(self):
        self.assertEqual(balancer_mod._shorter(10, 0.4), 0.4)
        self.assertEqual(balancer_mod._shorter(10, None), 10)
        self.assertEqual(balancer_mod._shorter(None, 0.4), 0.4)


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class RealGrpcDeadlineTests(unittest.TestCase):
    """The budget and the wait for the peers, on the context of a real grpc call (#556)."""

    def setUp(self):
        try:
            import grpc
        except ImportError as exc:  # pragma: no cover - environment-dependent
            self.skipTest(f"needs grpc: {exc}")
        from concurrent import futures

        def ask_the_peers(request, context):
            budget = delegated_quote.delegation_time_budget(context)
            quotes = balancer_mod.quotes_from_peers(
                resources=registry_pb2.Resources(), metadata=registry_pb2.Metadata(),
                configuration=celaut.Configuration(), timeout=budget,
            )
            return f"{budget!r} {sorted(quotes)}".encode()

        self.server = grpc.server(futures.ThreadPoolExecutor(max_workers=2))
        self.server.add_generic_rpc_handlers((grpc.method_handlers_generic_handler(
            "test.Quote", {"Ask": grpc.unary_unary_rpc_method_handler(ask_the_peers)}),))
        port = self.server.add_insecure_port("127.0.0.1:0")
        self.server.start()
        self.channel = grpc.insecure_channel(f"127.0.0.1:{port}")
        self.ask = self.channel.unary_unary("/test.Quote/Ask")
        self.addCleanup(self.server.stop, None)
        self.addCleanup(self.channel.close)

        settings = {"EXTERNAL_COST_TIMEOUT": 5}
        for patcher in (
            mock.patch.object(delegated_quote.env_manager, "get",
                              side_effect=lambda k, d=None: settings.get(k, d)),
            mock.patch.object(balancer_mod, "peers_id_iterator", side_effect=lambda **_: iter(["peer-a"])),
            mock.patch.object(balancer_mod, "should_skip_peer", return_value=False),
            # A peer that takes a moment, so that wait() waits with the budget.
            mock.patch.object(balancer_mod, "estimate_cost_on_peer",
                              side_effect=lambda **_: time.sleep(0.05) or price(1_200)),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_a_call_with_no_deadline_gets_the_cost_timeout(self):
        self.assertEqual(self.ask(b""), b"4.0 ['peer-a']")

    def test_a_call_with_a_deadline_gets_a_part_of_it(self):
        budget, peers = self.ask(b"", timeout=10).decode().split(" ", 1)
        # The grpc-timeout header rounds up a little: about 8 s.
        self.assertTrue(7.0 < float(budget) < 8.5, budget)
        self.assertEqual(peers, "['peer-a']")


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class BalancerSortTests(unittest.TestCase):
    def _sorted(self, costs, own):
        with mock.patch.object(balancer_mod, "estimated_cost_sorter", side_effect=cheapest_first):
            return balancer_mod._sorted_at_a_profit(costs, own)

    def test_a_peer_that_costs_more_than_this_node_charges_is_not_a_candidate(self):
        own = price(1_300, 100)
        ordered = self._sorted({
            "local": price(1_300, 100),
            "covered": price(1_200, 100),
            "dearer-start": price(1_301, 100),
            "dearer-period": price(1_200, 101),
        }, own)
        self.assertEqual([peer for peer, _ in ordered], ["covered", "local"])

    def test_the_quote_of_the_peer_is_yielded_as_it_is(self):
        # The launcher needs it for what the peer takes, not for what the client pays.
        ordered = self._sorted({"peer-a": price(1_150)}, price(1_300))
        self.assertEqual(dict(ordered)["peer-a"].cost.n, "1150")

    def test_with_no_price_of_this_node_only_the_local_node_is_a_candidate(self):
        ordered = self._sorted({"local": price(1_300), "peer-a": price(1)}, None)
        self.assertEqual([peer for peer, _ in ordered], ["local"])


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class QuoteTests(_FreshCache, unittest.TestCase):
    def _quote(self, peers, *, executes=True, local=None, budget=8.0, delegates=True,
               hidden_rejection=False, policy_rejection=False, client_id="client-1",
               deposit=1_000, metadata=None, own=None):
        it = cost_mod.GetServiceEstimatedCostIterable.__new__(cost_mod.GetServiceEstimatedCostIterable)
        it.configuration = celaut.Configuration(initial_mu=amount(deposit))
        it.service_hash = "svc"
        it.metadata = metadata or registry_pb2.Metadata()
        it.client_id = client_id
        it.context = None
        rejection = Rejection(tag="*", network_index=1, rule="routing.HIDDEN", pattern=None,
                              declared=(("*",),), candidates=(), subject="svc",
                              reason="it opens all egress to the Internet")
        with ExitStack() as stack:
            def patched(target, name, **kwargs):
                return stack.enter_context(mock.patch.object(target, name, **kwargs))

            settings = {"network.DELEGATE_EXECUTION": delegates}
            patched(cost_mod.env_manager, "get", side_effect=lambda k, d=None: settings.get(k, d))
            patched(cost_mod, "executes_locally", return_value=executes)
            patched(cost_mod, "read_service_outline", return_value=celaut.Service())
            patched(cost_mod, "enforce_network_policy",
                    side_effect=NetworkPolicyRejection(rejection) if policy_rejection else None)
            patched(cost_mod, "enforce_hidden_mode",
                    side_effect=HiddenModeRejection(rejection) if hidden_rejection else None)
            patched(cost_mod, "get_arch_tag", return_value="amd64")
            patched(cost_mod, "generate_estimated_cost", return_value=local or price(1_300))
            patched(cost_mod, "get_resource_availability", return_value={"can_execute": True})
            patched(cost_mod.activity_window, "is_open", return_value=True)
            patched(cost_mod.BeeClient, "respond",
                    side_effect=lambda message_iterator, indices: iter([as_read(message_iterator)]))
            patched(cost_mod, "delegation_time_budget", return_value=budget)
            patched(cost_mod, "own_price", return_value=own or price(1_300))
            asked = self.asked = patched(cost_mod, "quotes_from_peers", return_value=peers)
            out = list(it.generate())
        # The offer goes out as a Signed EstimatedCost.
        from src.utils.cost_functions import signed_offer
        return signed_offer.content(out[0]), asked

    def test_a_node_that_does_not_execute_offers_its_own_price_for_a_peer(self):
        offer, asked = self._quote({"peer-a": price(1_200)}, executes=False)
        self.assertEqual(offer.cost.n, "1300")
        asked.assert_called_once()
        self.assertEqual(asked.call_args.kwargs["timeout"], 8.0)
        # The deposit travels to the peer as it is.
        self.assertEqual(asked.call_args.kwargs["configuration"].initial_mu.n, "1000")

    def test_a_peer_that_costs_more_than_this_node_charges_is_not_offered(self):
        # A node that runs services, with no room for this one. A node that only
        # delegates prices from its peers instead (#684, `test_delegating_price.py`).
        with self.assertRaises(HiddenModeRejection):
            self._quote({"peer-a": price(1_400)}, hidden_rejection=True)

    def test_a_node_that_only_delegates_offers_the_price_of_its_peers(self):
        offer, _ = self._quote({"peer-a": price(1_400)}, executes=False)
        self.assertEqual(offer.cost.n, "1400")

    def test_the_local_price_is_offered_even_when_a_peer_is_cheaper(self):
        # The client pays what this node advertises, whoever runs the service.
        offer, _ = self._quote({"peer-a": price(1_200)}, local=price(1_305))
        self.assertEqual(offer.cost.n, "1305")

    def test_with_room_here_the_peers_are_not_asked(self):
        offer, asked = self._quote({"peer-a": price(1)}, local=price(1_300))
        self.assertEqual(offer.cost.n, "1300")
        asked.assert_not_called()

    def test_with_no_peer_answer_the_local_price_is_offered_as_before(self):
        offer, _ = self._quote({}, local=price(1_300))
        self.assertEqual(offer.cost.n, "1300")

    def test_a_hidden_node_offers_what_a_peer_runs(self):
        offer, _ = self._quote({"peer-a": price(1_200)}, hidden_rejection=True)
        self.assertEqual(offer.cost.n, "1300")

    def test_with_no_peer_the_reason_of_this_node_is_given(self):
        with self.assertRaises(HiddenModeRejection):
            self._quote({}, hidden_rejection=True)

    def test_the_lists_of_the_operator_end_the_quote_without_asking_peers(self):
        with self.assertRaises(NetworkPolicyRejection):
            self._quote({"peer-a": price(1_200)}, policy_rejection=True)

    def test_without_time_the_peers_are_not_asked(self):
        offer, asked = self._quote({"peer-a": price(1)}, budget=None)
        self.assertEqual(offer.cost.n, "1300")
        asked.assert_not_called()

    def test_without_delegation_the_peers_are_not_asked(self):
        offer, asked = self._quote({"peer-a": price(1)}, delegates=False)
        self.assertEqual(offer.cost.n, "1300")
        asked.assert_not_called()

    def test_a_question_that_comes_back_through_a_loop_starts_no_second_round(self):
        # The round that is open had the deposit in other MU: 999, not 1 000.
        # The client sent its own metadata, and the question that comes back has the
        # metadata of the registry: the round stops on this node all the same.
        open_round = delegated_quote.loop_key(
            "svc", celaut.Configuration(initial_mu=amount(999)))
        client_metadata = registry_pb2.Metadata()
        client_metadata.hashtag.hash.add(type=b"\x01", value=b"from-the-client")
        with delegated_quote.asking_peers_for(open_round):
            with self.assertRaises(Exception):
                self._quote(executes=False, peers={"peer-a": price(1)}, metadata=client_metadata)
        self.asked.assert_not_called()

    def test_the_round_is_remembered_without_the_metadata(self):
        # The peers get the hashes only, and read the metadata from their registry.
        self._quote(executes=False, peers={"peer-a": price(1_200)})
        other = registry_pb2.Metadata()
        other.hashtag.hash.add(type=b"\x01", value=b"from-the-client")
        _, asked = self._quote(executes=False, peers={"peer-a": price(1)}, metadata=other)
        asked.assert_not_called()

    def test_a_round_on_another_question_does_not_stop_this_one(self):
        env = celaut.Configuration()
        env.environment_variables.add(key="MODE", value=b"fast")
        with delegated_quote.asking_peers_for(delegated_quote.loop_key("svc", env)):
            offer, asked = self._quote(executes=False, peers={"peer-a": price(1_200)})
        self.assertEqual(offer.cost.n, "1300")
        asked.assert_called_once()

    def test_the_same_question_again_does_not_ask_the_peers_again(self):
        first, asked_first = self._quote(executes=False, peers={"peer-a": price(1_200)})
        second, asked_second = self._quote(executes=False, peers={"peer-a": price(1)})
        asked_first.assert_called_once()
        asked_second.assert_not_called()
        self.assertEqual((first.cost.n, second.cost.n), ("1300", "1300"))

    def test_the_round_is_remembered_by_the_full_question(self):
        # Another deposit is another price on the peer: the round is not reused.
        self._quote(executes=False, peers={"peer-a": price(1_200)})
        _, asked = self._quote(executes=False, peers={"peer-a": price(1_300)}, deposit=1_100)
        asked.assert_called_once()

    def test_an_empty_round_is_not_remembered(self):
        with self.assertRaises(Exception):
            self._quote(executes=False, peers={})
        offer, asked = self._quote(executes=False, peers={"peer-a": price(1_200)})
        asked.assert_called_once()
        self.assertEqual(offer.cost.n, "1300")

    def test_with_no_peer_ttl_the_round_is_not_remembered(self):
        with mock.patch.object(delegated_quote, "peer_quote_ttl", return_value=0.0):
            self._quote(executes=False, peers={"peer-a": price(1_200)})
            _, asked = self._quote(executes=False, peers={"peer-a": price(1_200)})
        asked.assert_called_once()


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class LaunchTests(_FreshCache, unittest.TestCase):
    def _launch(self, candidates, initial_mu=None, build_mu=0, minimum_mu=0, own=None,
                own_children=0):
        """Launch with ``candidates``. ``initial_mu`` None is a request with no amount.

        The default balance is 1 000 MU. ``build_mu`` and
        ``minimum_mu`` are what the local node would take for the build and for one
        maintenance period.
        """
        mod = launch_mod
        configuration = celaut.Configuration()
        if initial_mu is not None:
            configuration.initial_mu.CopyFrom(amount(initial_mu))
        with ExitStack() as stack:
            def patched(target, name, **kwargs):
                return stack.enter_context(mock.patch.object(target, name, **kwargs))

            patched(mod, "declarations_for_service", return_value=[])
            patched(mod, "_own_price", return_value=own or price(1_300))
            patched(mod, "_own_children_mu", return_value=own_children)
            patched(mod, "service_requires_parent_colocation", return_value=False)
            patched(mod, "authorize_shares", return_value=[])
            spend = patched(mod, "spend_mu", return_value=True)
            balancer = patched(mod, "execution_balancer")
            local = patched(mod, "local_execution", return_value=SimpleNamespace(token="child", instance=None))
            delegate = patched(mod, "delegate_execution", return_value=SimpleNamespace(token="child", instance=None))
            patched(mod, "enforce_network_policy")
            patched(mod, "hidden_mode_rejection", return_value=None)
            patched(mod, "tor_egress_unready_reason", return_value=None)
            patched(mod, "evaluate_possible_environment_workloads", return_value=None)
            patched(mod, "_detect_local_preflight_failure", return_value=None)
            patched(mod, "descends_from_dev_client", return_value=True)
            patched(mod, "start_build_mu", return_value=build_mu)
            patched(mod, "minimum_runtime_mu", return_value=minimum_mu)
            patched(mod.activity_window, "is_open", return_value=True)
            patched(mod.demand_history, "record_admission")
            patched(mod.demand_history, "record_refusal")
            patched(mod.sc, "pop_forced_execution_peer", return_value=None)
            patched(mod.sc, "internal_instance_exists", return_value=False)
            patched(mod.utils, "get_network_name", return_value="lan")
            patched(mod, "get_arch_tag", return_value="amd64")
            patched(mod, "default_balance_mu", return_value=1_000)
            balancer.return_value = iter(candidates)
            error = None
            try:
                mod.launch_service(service=celaut.Service(), metadata=registry_pb2.Metadata(),
                                   configuration=configuration,
                                   father_id="client-1", father_ip="", service_id="svc")
            except Exception as e:
                error = e
            return SimpleNamespace(error=error, spend=spend, delegate=delegate, local=local)

    def test_the_client_pays_its_initial_mu_and_the_build_of_this_node_comes_out_of_it(self):
        # `cost` is the builds, no balance (#636, 9): the peer quotes a build of 200, and
        # this node a build of 40.
        r = self._launch([("peer-a", price(200))], initial_mu=1_500, own=price(40))
        self.assertIsNone(r.error)
        self.assertEqual(r.spend.call_args.kwargs["amount_mu"], 1_500)
        kwargs = r.delegate.call_args.kwargs
        self.assertEqual(int(kwargs["config"].initial_mu.n), 1_500)
        self.assertEqual(kwargs["own_build_mu"], 40)
        self.assertEqual(kwargs["peer_build_mu"], 200)

    def test_with_no_amount_the_client_pays_the_price_of_this_node_and_not_the_peer(self):
        # The peer quotes 200, and this node advertises 300 for the same service. With no
        # amount, the client pays the cost of this node plus the default balance, 1 000.
        r = self._launch([("peer-a", price(200))], own=price(300))
        self.assertIsNone(r.error)
        self.assertEqual(r.spend.call_args.kwargs["amount_mu"], 1_300)
        kwargs = r.delegate.call_args.kwargs
        self.assertEqual(int(kwargs["config"].initial_mu.n), 1_300)
        # The build of the peer is its whole cost.
        self.assertEqual(kwargs["peer_build_mu"], 200)

    def test_the_initial_children_are_paid_once_and_go_to_the_peer(self):
        # #538: both prices have the builds of the children in `cost`. This node
        # advertises a build of 40 and children of 300; the peer quotes a build of 20 and
        # children of 250 (270, so this node covers it).
        r = self._launch([("peer-a", price(270))], own=price(340), own_children=300)
        self.assertIsNone(r.error)
        # The father pays the cost of this node once, plus the default balance.
        self.assertEqual(r.spend.call_args.kwargs["amount_mu"], 1_340)
        kwargs = r.delegate.call_args.kwargs
        self.assertEqual(int(kwargs["config"].initial_mu.n), 1_340)
        # This node keeps its build alone; the balance and the children go to the peer,
        # which takes its build and the builds of its children.
        self.assertEqual(kwargs["own_build_mu"], 40)
        self.assertEqual(kwargs["peer_build_mu"], 270)
        # The children already go with the balance, and they cover the build of the peer.
        self.assertEqual(kwargs["build_paid_mu"], 0)

    def test_with_no_amount_this_node_pays_the_build_of_the_peer_out_of_its_own(self):
        # A node that only delegates raises its cost to the build of the peer (#684).
        # The build of the peer, 20 000, is more than the default balance, 1 000. The
        # father pays 21 000, and the build that this node charges goes to the peer with
        # the balance: the build of the peer does not come out of the balance.
        r = self._launch([("peer-a", price(20_000, init=50))], own=price(20_000, init=50))
        self.assertIsNone(r.error)
        self.assertEqual(r.spend.call_args.kwargs["amount_mu"], 21_000)
        kwargs = r.delegate.call_args.kwargs
        self.assertEqual(kwargs["own_build_mu"], 20_000)
        self.assertEqual(kwargs["peer_build_mu"], 20_000)
        self.assertEqual(kwargs["build_paid_mu"], 20_000)

    def test_this_node_keeps_the_margin_of_the_build(self):
        # A build of 300 here, 200 on the peer: 200 go to the peer and 100 stay here.
        r = self._launch([("peer-a", price(200))], own=price(300))
        self.assertIsNone(r.error)
        self.assertEqual(r.delegate.call_args.kwargs["build_paid_mu"], 200)

    def test_the_builds_of_the_children_are_not_paid_twice_to_the_peer(self):
        # The children (300 here) already go to the peer with the balance. The peer
        # quotes 320 for its build and the children: this node pays it the other 20.
        r = self._launch([("peer-a", price(320))], own=price(340), own_children=300)
        self.assertIsNone(r.error)
        self.assertEqual(r.delegate.call_args.kwargs["build_paid_mu"], 20)

    def test_this_node_never_pays_the_peer_more_than_its_own_build(self):
        # A peer that this node does not cover: it gets the build of this node, 40, and
        # no more.
        r = self._launch([("peer-a", price(200))], initial_mu=1_500, own=price(40))
        self.assertIsNone(r.error)
        self.assertEqual(r.delegate.call_args.kwargs["build_paid_mu"], 40)

    def test_a_client_that_sets_its_amount_is_never_charged_more_than_it_set(self):
        r = self._launch([("peer-a", price(800))], initial_mu=1_500, own=price(300))
        self.assertIsNone(r.error)
        self.assertEqual(r.spend.call_args.kwargs["amount_mu"], 1_500)

    def test_the_local_node_is_charged_its_quote_and_the_default_balance_with_no_amount(self):
        r = self._launch([("local", price(300))])
        self.assertIsNone(r.error)
        self.assertEqual(r.spend.call_args.kwargs["amount_mu"], 1_300)

    def test_the_local_node_is_charged_the_amount_that_the_client_set_and_no_build(self):
        r = self._launch([("local", price(1_300))], initial_mu=1_100, build_mu=300, minimum_mu=500)
        self.assertIsNone(r.error)
        self.assertEqual(r.spend.call_args.kwargs["amount_mu"], 1_100)
        self.assertEqual(int(r.local.call_args.kwargs["config"].initial_mu.n), 1_100)

    def test_an_amount_that_does_not_fit_the_build_charges_nothing(self):
        r = self._launch([("local", price(1_300))], initial_mu=200, build_mu=300)
        self.assertIsNotNone(r.error)
        self.assertIn("does not cover the build", str(r.error))
        r.spend.assert_not_called()
        r.local.assert_not_called()

    def test_an_amount_that_leaves_less_than_one_period_charges_nothing(self):
        r = self._launch([("local", price(1_300))], initial_mu=700, build_mu=300, minimum_mu=500)
        self.assertIsNotNone(r.error)
        self.assertIn("One maintenance period costs 500 MU", str(r.error))
        r.spend.assert_not_called()

    def test_a_peer_that_the_amount_does_not_fund_is_skipped_and_the_next_one_runs_it(self):
        # After the build of 200 of peer-a, 30 MU is left. One period costs 50 (the sum of
        # one period of an unbounded quote). The quote of peer-b has no build: 230 MU are
        # left.
        cheap = price(200, init=50)
        free = price(0, init=50)
        r = self._launch([("peer-a", cheap), ("peer-b", free)], initial_mu=230, own=price(0))
        self.assertIsNone(r.error)
        self.assertEqual(r.delegate.call_args.kwargs["peer"], "peer-b")
        self.assertEqual(r.spend.call_count, 1)
        self.assertEqual(r.spend.call_args.kwargs["amount_mu"], 230)


if __name__ == "__main__":
    unittest.main()
