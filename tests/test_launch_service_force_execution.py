"""`nodo force_execution` bypass in `launch_service` (issue #234).

`launch_service` normally iterates `execution_balancer`'s cheapest-first
candidates. When the call carries a forced-peer hint (looked up by
`recursion_guard_token`, see `SQLConnection.set_forced_execution_peer`), it
must instead delegate straight to that one peer via `_force_delegate` --
skipping the balancer entirely, with no fallback if the forced attempt fails.
"""
import unittest
from unittest.mock import patch

IMPORT_ERROR = None
try:
    from src.gateway.launcher import launch_service as launch_service_mod
    from protos import celaut_pb2 as celaut
    from protos import registry_pb2
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc
    launch_service_mod = None  # type: ignore[assignment]


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class ForceDelegateTests(unittest.TestCase):
    def setUp(self):
        self.service = celaut.Service()
        self.metadata = registry_pb2.Metadata()
        # The father sends 1 000 MU, and the peer quoted a build of 100: `cost` is the
        # builds, no balance (#636, 9).
        self.configuration = celaut.Configuration()
        self.configuration.initial_mu.n = "1000"
        self.cost = celaut.EstimatedCost()
        self.cost.cost.n = "100"
        # The price of this node has its own tests: here it has no build.
        own = patch.object(launch_service_mod, "_own_price",
                           side_effect=lambda *_: celaut.EstimatedCost(cost=celaut.Amount(n="0")))
        own.start()
        self.addCleanup(own.stop)

    def _call(self):
        return launch_service_mod._force_delegate(
            forced_peer="peer-a",
            service=self.service,
            service_id="svc-1",
            metadata=self.metadata,
            configuration=self.configuration,
            father_id="dev-client-1",
            father_ip="10.0.0.1",
            recursion_guard_token="tok-1",
        )

    def test_an_unconnected_peer_fails_fast_before_any_gas_is_touched(self):
        with patch.object(launch_service_mod.sc, "peer_exists", return_value=False), patch.object(
            launch_service_mod, "estimate_cost_on_peer"
        ) as mock_estimate, patch.object(launch_service_mod, "spend_mu") as mock_spend, patch.object(
            launch_service_mod, "delegate_execution"
        ) as mock_delegate:
            with self.assertRaises(Exception):
                self._call()

        mock_estimate.assert_not_called()
        mock_spend.assert_not_called()
        mock_delegate.assert_not_called()

    def test_a_colocation_required_service_refuses_to_delegate(self):
        with patch.object(launch_service_mod.sc, "peer_exists", return_value=True), patch.object(
            launch_service_mod, "service_requires_parent_colocation", return_value=True
        ), patch.object(launch_service_mod, "delegate_execution") as mock_delegate:
            with self.assertRaises(Exception):
                self._call()

        mock_delegate.assert_not_called()

    def test_no_cost_estimate_from_the_peer_raises_without_spending_gas(self):
        with patch.object(launch_service_mod.sc, "peer_exists", return_value=True), patch.object(
            launch_service_mod, "service_requires_parent_colocation", return_value=False
        ), patch.object(
            launch_service_mod, "estimate_cost_on_peer", return_value=None
        ), patch.object(launch_service_mod, "spend_mu") as mock_spend:
            with self.assertRaises(Exception):
                self._call()

        mock_spend.assert_not_called()

    def test_a_failed_gas_spend_raises_without_delegating(self):
        with patch.object(launch_service_mod.sc, "peer_exists", return_value=True), patch.object(
            launch_service_mod, "service_requires_parent_colocation", return_value=False
        ), patch.object(
            launch_service_mod, "estimate_cost_on_peer", return_value=self.cost
        ), patch.object(launch_service_mod, "spend_mu", return_value=False), patch.object(
            launch_service_mod, "delegate_execution"
        ) as mock_delegate:
            with self.assertRaises(Exception):
                self._call()

        mock_delegate.assert_not_called()

    def test_the_happy_path_delegates_straight_to_the_forced_peer(self):
        instance = celaut.ServiceInstance()
        with patch.object(launch_service_mod.sc, "peer_exists", return_value=True), patch.object(
            launch_service_mod, "service_requires_parent_colocation", return_value=False
        ), patch.object(
            # autospec: the call must match the real signature of
            # estimate_cost_on_peer, so a removed parameter fails here.
            launch_service_mod, "estimate_cost_on_peer", autospec=True, return_value=self.cost
        ), patch.object(launch_service_mod, "spend_mu", return_value=True), patch.object(
            launch_service_mod, "delegate_execution", return_value=instance
        ) as mock_delegate, patch.object(
            launch_service_mod.sc, "internal_instance_exists", return_value=False
        ):
            result = self._call()

        self.assertIs(result, instance)
        mock_delegate.assert_called_once()
        self.assertEqual(mock_delegate.call_args.kwargs["peer"], "peer-a")
        self.assertEqual(mock_delegate.call_args.kwargs["service_id"], "svc-1")
        self.assertEqual(mock_delegate.call_args.kwargs["recursion_guard_token"], "tok-1")

    def test_the_father_pays_its_initial_mu_and_the_build_of_this_node_comes_out_of_it(self):
        # `initial_mu` is 1 000, the quote has a build of 100 and this node has a build of
        # 40. The charge is 1 000 and not 1 100 or 1 040 (#577).
        with patch.object(launch_service_mod.sc, "peer_exists", return_value=True), patch.object(
            launch_service_mod, "service_requires_parent_colocation", return_value=False
        ), patch.object(
            launch_service_mod, "estimate_cost_on_peer", return_value=self.cost
        ), patch.object(
            launch_service_mod, "spend_mu", return_value=True
        ) as mock_spend, patch.object(
            launch_service_mod, "delegate_execution", return_value=celaut.ServiceInstance()
        ) as mock_delegate, patch.object(
            launch_service_mod.sc, "internal_instance_exists", return_value=False
        ), patch.object(
            launch_service_mod, "_own_price",
            return_value=celaut.EstimatedCost(cost=celaut.Amount(n="40")),
        ):
            self._call()

        self.assertEqual(mock_spend.call_args.kwargs["amount_mu"], 1000)
        kwargs = mock_delegate.call_args.kwargs
        self.assertEqual(int(kwargs["config"].initial_mu.n), 1000)
        self.assertEqual(kwargs["own_build_mu"], 40)
        self.assertEqual(kwargs["peer_build_mu"], 100)

    def test_an_amount_that_does_not_fund_the_peer_charges_nothing(self):
        self.configuration.initial_mu.n = "50"
        self.cost.cost.n = "100"
        self.cost.init_maintenance_cost.n = "60"
        with patch.object(launch_service_mod.sc, "peer_exists", return_value=True), patch.object(
            launch_service_mod, "service_requires_parent_colocation", return_value=False
        ), patch.object(
            launch_service_mod, "estimate_cost_on_peer", return_value=self.cost
        ), patch.object(launch_service_mod, "spend_mu") as mock_spend, patch.object(
            launch_service_mod, "delegate_execution"
        ) as mock_delegate:
            with self.assertRaises(Exception) as caught:
                self._call()

        self.assertIn("does not cover", str(caught.exception))
        mock_spend.assert_not_called()
        mock_delegate.assert_not_called()


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class LaunchServiceDispatchTests(unittest.TestCase):
    """`launch_service` itself: does it consult the hint and route correctly?"""

    def test_a_forced_peer_hint_skips_the_balancer_entirely(self):
        service = celaut.Service()
        metadata = registry_pb2.Metadata()
        instance = celaut.ServiceInstance()

        with patch.object(
            launch_service_mod.sc, "pop_forced_execution_peer", return_value="peer-a"
        ), patch.object(
            launch_service_mod, "_force_delegate", return_value=instance
        ) as mock_force_delegate, patch.object(
            launch_service_mod, "execution_balancer"
        ) as mock_balancer:
            result = launch_service_mod.launch_service(
                service=service,
                metadata=metadata,
                father_ip="10.0.0.1",
                father_id="dev-client-1",
                service_id="svc-1",
                recursion_guard_token="tok-1",
            )

        self.assertIs(result, instance)
        mock_force_delegate.assert_called_once()
        self.assertEqual(mock_force_delegate.call_args.kwargs["forced_peer"], "peer-a")
        mock_balancer.assert_not_called()

    def test_no_hint_falls_through_to_the_normal_balancer_path(self):
        service = celaut.Service()
        metadata = registry_pb2.Metadata()

        with patch.object(
            launch_service_mod.sc, "pop_forced_execution_peer", return_value=None
        ), patch.object(
            launch_service_mod, "_force_delegate"
        ) as mock_force_delegate, patch.object(
            launch_service_mod, "execution_balancer", return_value=iter([])
        ) as mock_balancer:
            # No candidates and no forced hint -> the pre-existing failure path.
            with self.assertRaises(Exception):
                launch_service_mod.launch_service(
                    service=service,
                    metadata=metadata,
                    father_ip="10.0.0.1",
                    father_id="dev-client-1",
                    service_id="svc-1",
                    recursion_guard_token="tok-1",
                )

        mock_force_delegate.assert_not_called()
        mock_balancer.assert_called_once()

    def test_a_forced_local_hint_runs_it_here_and_never_on_a_peer(self):
        # The benchmark core service measures the node that runs it: a cheaper peer
        # winning the balancer would hand back that peer's scores as this node's (#459).
        service = celaut.Service()
        metadata = registry_pb2.Metadata()
        instance = celaut.ServiceInstance()
        cost = celaut.EstimatedCost()
        cost.cost.n = "1"

        with patch.object(
            launch_service_mod.sc, "pop_forced_execution_peer",
            return_value=launch_service_mod.FORCED_LOCAL,
        ), patch.object(launch_service_mod, "_force_delegate") as mock_force_delegate, \
                patch.object(
                    launch_service_mod, "execution_balancer",
                    return_value=iter([("peer-a", cost), ("local", cost)]),
                ), \
                patch.object(launch_service_mod, "_detect_local_preflight_failure", return_value=None), \
                patch.object(launch_service_mod, "_funding_failure", return_value=None), \
                patch.object(launch_service_mod, "spend_mu", return_value=True), \
                patch.object(launch_service_mod, "delegate_execution") as mock_delegate, \
                patch.object(launch_service_mod, "local_execution", return_value=instance) as mock_local, \
                patch.object(launch_service_mod.sc, "internal_instance_exists", return_value=False):
            result = launch_service_mod.launch_service(
                service=service,
                metadata=metadata,
                father_ip="10.0.0.1",
                father_id="dev-client-1",
                service_id="svc-1",
                recursion_guard_token="tok-1",
            )

        self.assertIs(result, instance)
        mock_force_delegate.assert_not_called()
        mock_delegate.assert_not_called()
        mock_local.assert_called_once()


if __name__ == "__main__":
    unittest.main()
