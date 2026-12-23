"""The price of a running instance may rise only so far above its launch price (#335, #636).

Scarcity is read from the load of the moment, so without a bound an instance funded at
1x could be charged at 10x, run out of balance and be stopped for a price it never saw.
The price bound of a launch (`pricing.PRICE_VOLATILITY` v per
`pricing.PRICE_VOLATILITY_PERIOD_HOURS` T) bounds the rise. These are the tests of #335,
run with v = 1.0 and T = 0, which is the old `MAX_PRICE_VOLATILITY: 2.0`: the clamp,
that the funding comes from the same figure as the tick, the free launch, and the
columns that record the launch price. The tests of the periods are in
tests/test_price_bound.py.

The imports are not guarded, for the reason given in tests/test_pricing_model.py: a
test of money that is skipped says that the sums were checked when they were not.
"""

import sqlite3
import unittest
from unittest.mock import MagicMock, patch

from tests.config_bootstrap import load_example_config

load_example_config()

from protos import celaut_pb2 as celaut  # noqa: E402

from tests import network_fixtures
from protos import registry_pb2
from src.database.migrate import create_tables
from src.database.sql_connection import SQLConnection
from src.manager.maintain import _row_launch_bound, _row_launch_bp
from src.utils.config import ConfigManager
from src.utils.config_validation import ConfigValidationError, validate_pricing_config
from src.utils.cost_functions import execution_cost
from src.utils.cost_functions.execution_cost import (
    CPU,
    DISK,
    MEM,
    launch_charge_mu,
    launch_price_bp,
    maintenance_charge_mu,
)
from src.utils.cost_functions import price_bound
from src.utils.cost_functions.price_bound import PriceBound, current_bound, funding_sum_mu
from src.utils.cost_functions.start_funding import default_balance_mu
from src.utils.monetary import prices
from src.utils.utils import from_amount

GIB = 1024 ** 3
HOUR = 3600
IDLE = {CPU: 0.0, MEM: 0.0, DISK: 0.0}
FULL = {CPU: 1.0, MEM: 1.0, DISK: 1.0}
HALF = {CPU: 0.5, MEM: 0.5, DISK: 0.5}

BASE = {
    "pricing.RAM_MU_PER_GIB_HOUR": 1_000_000,
    "pricing.CPU_MU_PER_VCPU_HOUR": 4_000_000,
    "pricing.DISK_MU_PER_GIB_HOUR": 100_000,
    "pricing.NET_MU_PER_GIB": 2_000_000,
    "pricing.BUILD_MU": 10_000_000,
    "pricing.TUNNEL_OPEN_MU": 10_000,
    "pricing.MODIFY_RESOURCES_MU": 10_000,
    "pricing.SCARCITY_MAX_MULTIPLIER": 10,
    "pricing.SCARCITY_CURVE": 1.0,
    "pricing.PRICE_BOUNDED": True,
    "pricing.PRICE_VOLATILITY": 1.0,
    "pricing.PRICE_VOLATILITY_PERIOD_HOURS": 0,
    "free_tier.FREE_WHILE_SCARCITY_BELOW": 0.0,
    "deposits.DEFAULT_INITIAL_PERIODS": 360,
    "MANAGER_ITERATION_TIME": 10,
}


def _config(**overrides):
    values = dict(BASE)
    values.update({key.replace("__", "."): value for key, value in overrides.items()})
    manager = ConfigManager()
    real_get = manager.get

    def get(key, default=None):
        return values[key] if key in values else real_get(key, default)

    return patch.object(manager, "get", side_effect=get)


def _guest() -> "registry_pb2.Sysresources":
    return registry_pb2.Sysresources(mem_limit=GIB, cpu_period=100000, cpu_quota=100000, disk_space=GIB)


def _launch(scarcity, config=None):
    """Start a service through ``local_execution``, on a node at the load ``scarcity``.

    Returns what the node records for the instance (``add_local_instance``) and what the
    virtualizer gets (``execute``)."""
    import src.gateway.launcher.local_execution.local_execution as local_execute

    values = {
        "network.ISOLATE_INTERNAL_CHILDREN": True,
        "network.CONSIDER_DEV_AS_INTERNAL": True,
        "network.DISABLE_EXPOSE_OUTSIDE": False,
        "network.FREE_PORTS_RANGE": [],
    }
    resolved = registry_pb2.Sysresources(
        mem_limit=GIB, disk_space=GIB, cpu_period=100000, cpu_quota=100000
    )

    def execute(**kwargs):
        kwargs["register_instance"]("vm-1", "192.168.200.38", resolved)
        return ("vm-1", "192.168.200.38", resolved)

    resources = registry_pb2.Resources(at_init=_guest())
    service = celaut.Service(api=celaut.Service.Api(slot=[
        network_fixtures.slot(port=5000, transport="tcp")
    ]))
    add = MagicMock(return_value=True)
    with _config(**values), \
            patch.object(local_execute, "system_scarcity", return_value=scarcity), \
            patch.object(local_execute, "get_configured_virtualizer", return_value="ch"), \
            patch.object(local_execute, "select_virtualizer", return_value="ch"), \
            patch.object(local_execute, "build", return_value="svc-hash"), \
            patch.object(local_execute, "start_build_mu", return_value=0), \
            patch.object(local_execute, "reserve_instance_name", return_value="tidy-island"), \
            patch.object(local_execute.sc, "internal_instance_exists", return_value=False), \
            patch.object(local_execute, "resolve_slot_transport_protocols", return_value="tcp"), \
            patch.object(local_execute, "get_free_port", return_value=51000), \
            patch.object(local_execute.sc, "add_local_instance", add), \
            patch.object(local_execute.sc, "set_local_instance_definition"), \
            patch.object(local_execute.sc, "mark_local_killed"), \
            patch.object(local_execute, "execute", side_effect=execute) as executed:
        local_execute.local_execution(
            config=config or celaut.Configuration(), resources=resources,
            father_id="dev-1", father_ip="127.0.0.1", metadata=registry_pb2.Metadata(),
            service=service, service_id="svc-hash", refund_container=[],
        )
    add.assert_called_once()
    executed.assert_called_once()
    return add.call_args.kwargs, executed.call_args.kwargs


# The old `MAX_PRICE_VOLATILITY: 2.0`: twice the launch price, for the whole life.
TWICE = PriceBound(1.0, 0)


def _tick(scarcity, launch_bp=None, bound=TWICE) -> int:
    return maintenance_charge_mu(_guest(), HOUR, scarcity=scarcity, launch_bp=launch_bp,
                                 bound=bound)


class TheKeyTests(unittest.TestCase):
    def test_the_bound_is_read(self):
        with _config():
            self.assertEqual(current_bound(), PriceBound(1.0, 0))

    def test_price_bounded_false_means_no_bound(self):
        with _config(pricing__PRICE_BOUNDED=False):
            self.assertIsNone(current_bound())

    def test_a_negative_or_not_finite_value_is_refused(self):
        for bad in (-0.5, float("nan"), float("inf")):
            with self.subTest(bad=bad), _config(pricing__PRICE_VOLATILITY=bad):
                with self.assertRaisesRegex(ValueError, "PRICE_VOLATILITY"):
                    prices()

    def test_the_config_check_takes_what_prices_takes(self):
        for good in (0, 0.1, 1, 2.5, 10):
            validate_pricing_config({"pricing": {"PRICE_VOLATILITY": good}})

    def test_the_config_check_refuses_the_rest(self):
        for bad in (-1, "fast", True, float("nan"), float("inf")):
            with self.subTest(bad=bad), self.assertRaises(ConfigValidationError):
                validate_pricing_config({"pricing": {"PRICE_VOLATILITY": bad}})


class TheClampTests(unittest.TestCase):
    def test_a_rise_reaches_the_instance_only_up_to_the_bound(self):
        with _config():
            launch = launch_price_bp(IDLE)
            at_launch = _tick(IDLE, launch)
            # The node is full, which is 10x unbounded. The instance pays 2x.
            self.assertEqual(_tick(FULL, launch), 2 * at_launch)
            self.assertEqual(_tick(FULL), 10 * at_launch)

    def test_a_rise_below_the_bound_passes_whole(self):
        with _config():
            launch = launch_price_bp(IDLE)
            # Half full is 5.5x unbounded: over the bound. A small rise is below it.
            slight = {CPU: 0.05, MEM: 0.05, DISK: 0.05}
            self.assertEqual(_tick(slight, launch), _tick(slight))

    def test_a_fall_reaches_the_instance_in_full(self):
        # Ceiling only: launched at a loaded node, an empty node is cheaper for it.
        with _config():
            launch = launch_price_bp(FULL)
            self.assertEqual(_tick(IDLE, launch), _tick(IDLE))
            self.assertLess(_tick(IDLE, launch), _tick(FULL, launch))

    def test_the_bound_is_of_the_launch_price_not_of_the_idle_price(self):
        with _config():
            launch = launch_price_bp(HALF)
            at_launch = _tick(HALF, launch)
            # 5.5x launch, times 2, is over the maximum: the maximum of 10x is the limit.
            self.assertEqual(_tick(FULL, launch), _tick(FULL))
            self.assertGreater(_tick(FULL, launch), at_launch)

    def test_a_volatility_of_zero_fixes_the_price(self):
        with _config():
            launch = launch_price_bp(HALF)
            fixed = PriceBound(0.0, 0)
            self.assertEqual(_tick(FULL, launch, fixed), _tick(HALF, launch, fixed))

    def test_the_bound_works_per_resource(self):
        with _config():
            launch = launch_price_bp({CPU: 0.0, MEM: 0.0, DISK: 0.0})
            memory_only = {CPU: 0.0, MEM: 1.0, DISK: 0.0}
            idle = _tick(IDLE, launch)
            ram = 1_000_000  # one GiB for one hour, at 1x
            # Only memory rose; it is held at 2x, and the other two stay at 1x.
            self.assertEqual(_tick(memory_only, launch), idle + ram)

    def test_no_bound_is_the_old_behaviour(self):
        with _config():
            launch = launch_price_bp(IDLE)
            self.assertEqual(_tick(FULL, launch, None), _tick(FULL))
        # A bound above the maximum multiplier never clamps.
        with _config():
            self.assertEqual(_tick(FULL, launch, PriceBound(9.0, 0)), _tick(FULL))

    def test_a_row_with_no_launch_price_is_not_bounded(self):
        with _config():
            self.assertEqual(_tick(FULL, None), _tick(FULL))

    def test_an_instance_launched_free_is_anchored_at_the_base_price(self):
        with _config(free_tier__FREE_WHILE_SCARCITY_BELOW=0.5):
            launch = launch_price_bp(IDLE)
            self.assertEqual(launch, {CPU: 10000, MEM: 10000, DISK: 10000})
            self.assertEqual(_tick(IDLE, launch), 0)
            # The node crosses the threshold: the instance pays, but only up to 2x base.
            capped = _tick(FULL, launch)
        with _config():
            self.assertEqual(capped, 2 * _tick(IDLE, bound=None))

    def test_a_free_launch_is_charged_when_there_is_no_bound(self):
        with _config(free_tier__FREE_WHILE_SCARCITY_BELOW=0.5):
            launch = launch_price_bp(IDLE)
            self.assertGreater(_tick(FULL, launch, None), 0)


class TheQuoteAndTheFundingTests(unittest.TestCase):
    def test_the_default_balance_is_what_no_ticks_can_exceed(self):
        # v = 1, T = 0: every period at twice the launch price, at most.
        with _config():
            for load in (IDLE, HALF, FULL):
                with self.subTest(load=load):
                    launch = launch_price_bp(load)
                    balance = default_balance_mu(_guest(), scarcity=load)
                    for later in (IDLE, HALF, FULL):
                        spent = sum(maintenance_charge_mu(_guest(), 10, scarcity=later,
                                                          launch_bp=launch, bound=TWICE,
                                                          elapsed_seconds=10 * i)
                                    for i in range(1, 361))
                        self.assertLessEqual(spent, balance)

    def test_the_default_balance_of_an_idle_launch_is_twice_its_price(self):
        with _config():
            init = launch_charge_mu(_guest(), 10, scarcity=IDLE)
            self.assertEqual(default_balance_mu(_guest(), scarcity=IDLE), 2 * 360 * init)

    def test_the_default_balance_is_the_formula_of_the_client_at_any_load(self):
        # The sum does not know SCARCITY_MAX_MULTIPLIER: a launch at the maximum is
        # funded at twice it, as a client funds it from the quote. It only over-funds.
        with _config():
            init = launch_charge_mu(_guest(), 10, scarcity=FULL)
            self.assertEqual(default_balance_mu(_guest(), scarcity=FULL),
                             funding_sum_mu(init, 10, TWICE, 360))

    def test_with_no_bound_the_default_balance_is_the_price_now(self):
        with _config(pricing__PRICE_BOUNDED=False):
            init = launch_charge_mu(_guest(), 10, scarcity=HALF)
            self.assertEqual(default_balance_mu(_guest(), scarcity=HALF), 360 * init)

    def test_an_instance_launched_free_is_funded_the_ceiling_of_the_anchor(self):
        # #636, H: it was funded nothing, and stopped when the node left the free state.
        with _config(free_tier__FREE_WHILE_SCARCITY_BELOW=0.5):
            balance = default_balance_mu(_guest(), scarcity=IDLE)
        with _config():
            init = launch_charge_mu(_guest(), 10, scarcity=IDLE)
            self.assertEqual(balance, 2 * 360 * init)
            # The balance lasts the default periods even if the node fills up at once.
            launch = launch_price_bp(IDLE)
            spent = sum(maintenance_charge_mu(_guest(), 10, scarcity=FULL, launch_bp=launch,
                                              bound=TWICE, elapsed_seconds=10 * i)
                        for i in range(1, 361))
            self.assertLessEqual(spent, balance)

    def test_the_quote_is_the_price_now_with_the_bound(self):
        from src.utils.cost_functions import generate_estimated_cost as module

        resources = registry_pb2.Resources()
        resources.at_init.CopyFrom(_guest())
        resources.at_most.CopyFrom(_guest())
        with _config(), \
                patch.object(execution_cost, "system_scarcity", return_value=IDLE), \
                patch.object(module, "resolve_billable_resources", side_effect=lambda r, *a, **k: r), \
                patch.object(module, "compute_start_service_cost", return_value=0), \
                patch.object(module, "_service_hash_or_none", return_value=None), \
                patch.object(module, "MANAGER_ITERATION_TIME", HOUR):
            quote = module.generate_estimated_cost(
                metadata=registry_pb2.Metadata(), config=celaut.Configuration(),
                resources=resources, check_availability=False,
            )
        # Both figures are the price at the estimate; the bound is in the new fields.
        self.assertEqual(
            from_amount(quote.max_maintenance_cost), from_amount(quote.init_maintenance_cost)
        )
        with _config():
            self.assertEqual(from_amount(quote.init_maintenance_cost), _tick(IDLE, bound=None))
        # The bound is the promise price-bound of the quote.
        bound = price_bound.of_quote(quote)
        self.assertIsNotNone(bound)
        self.assertAlmostEqual(bound.volatility, 1.0)
        self.assertEqual(bound.period_seconds, 0)


class TheWiringTests(unittest.TestCase):
    """The two places where the bound is connected to the node.

    The tests above call the cost functions and the row reader by themselves. These
    run the tick and the launch, so that a call without its `launch_bp` argument turns
    a test red: the bound would stop, and no other test would show it.
    """

    ROW = {
        "mem_limit": GIB, "disk_space": GIB, "cpu_period": 100000, "cpu_quota": 100000,
    }

    def _sweep(self, row, scarcity):
        from src.manager import maintain

        spend = MagicMock(return_value=True)
        with _config(), \
                patch.object(maintain.sc, "get_running_internal_containers_ids", return_value=["vm-1"]), \
                patch.object(maintain.sc, "get_sys_req", return_value=row), \
                patch.object(maintain.sc, "record_instance_consumption"), \
                patch.object(maintain, "vm_maintain"), \
                patch.object(maintain, "spend_mu", spend), \
                patch.object(maintain, "system_scarcity", return_value=scarcity), \
                patch.object(maintain, "price_history"), \
                patch.object(maintain, "_reputation_interface"), \
                patch.object(maintain, "vm_janitor_cleanup_orphans"), \
                patch.object(maintain, "MANAGER_ITERATION_TIME", HOUR):
            maintain.maintain_vmachines(debug_mode=False)
        spend.assert_called_once()
        return spend.call_args.kwargs["amount_mu"]

    def test_the_tick_charges_a_row_up_to_its_bound(self):
        with _config():
            launch = launch_price_bp(IDLE)
            at_launch = _tick(IDLE)
        row = dict(self.ROW, launch_cpu_bp=launch[CPU], launch_mem_bp=launch[MEM],
                   launch_disk_bp=launch[DISK], launch_volatility=1.0, launch_period_seconds=0)
        # The node is full, which is 10x unbounded. The row holds the tick at 2x.
        self.assertEqual(self._sweep(row, FULL), 2 * at_launch)

    def test_the_tick_does_not_bound_a_row_with_no_launch_price(self):
        with _config():
            at_launch = _tick(IDLE)
        self.assertEqual(self._sweep(dict(self.ROW), FULL), 10 * at_launch)

    def test_the_launch_records_its_price_and_funds_the_sum_of_it(self):
        recorded, _ = _launch(IDLE)
        with _config():
            self.assertEqual(recorded["launch_bp"], launch_price_bp(IDLE))
            self.assertEqual(recorded["launch_bound"], PriceBound(1.0, 0))
            # One sample prices both: the balance is the funding sum of the recorded
            # price for the default periods.
            init = launch_charge_mu(_guest(), 10, scarcity=IDLE)
            self.assertEqual(recorded["balance_mu"], 2 * 360 * init)

    def test_a_launch_on_a_loaded_node_records_the_loaded_price(self):
        recorded, _ = _launch(FULL)
        with _config():
            self.assertEqual(recorded["launch_bp"], launch_price_bp(FULL))
            init = launch_charge_mu(_guest(), 10, scarcity=FULL)
            self.assertEqual(recorded["balance_mu"], 2 * 360 * init)


class TheRecordTests(unittest.TestCase):
    def setUp(self):
        self.sc = SQLConnection()
        self._original = SQLConnection._connection
        connection = sqlite3.connect(":memory:", check_same_thread=False)
        connection.row_factory = sqlite3.Row
        create_tables(connection.cursor())
        connection.commit()
        SQLConnection._connection = connection

    def tearDown(self):
        SQLConnection._connection.close()
        SQLConnection._connection = self._original

    def _add(self, instance_id, **extra):
        self.sc.add_local_instance(
            father_id="father", container_ip="10.0.0.2", container_id=instance_id,
            name=instance_id, balance_mu=100, serialized_instance=b"", service_id="svc",
            virtualizer="ch", disk_space=0, envs="{}", **extra,
        )

    def test_the_launch_price_is_recorded_and_read_back(self):
        self._add("a", launch_bp={CPU: 10000, MEM: 25000, DISK: 0})
        self.assertEqual(
            _row_launch_bp(self.sc.get_sys_req("a")), {CPU: 10000, MEM: 25000, DISK: 0}
        )

    def test_the_launch_bound_is_recorded_and_read_back(self):
        self._add("a", launch_bp={CPU: 10000, MEM: 10000, DISK: 10000},
                  launch_bound=PriceBound(0.1, 86400))
        row = self.sc.get_sys_req("a")
        self.assertEqual(_row_launch_bound(row), PriceBound(0.1, 86400))
        self.assertIsNotNone(row["launched_ts"])

    def test_no_launch_price_reads_as_no_bound(self):
        self._add("a")
        self.assertIsNone(_row_launch_bp(self.sc.get_sys_req("a")))
        self.assertIsNone(_row_launch_bound(self.sc.get_sys_req("a")))

    def test_a_row_without_the_columns_reads_as_no_bound(self):
        self.assertIsNone(_row_launch_bp({"arch": None}))

    def test_an_old_table_gets_the_columns(self):
        from src.database.migrate import ensure_columns

        connection = sqlite3.connect(":memory:")
        cursor = connection.cursor()
        cursor.execute("CREATE TABLE local_instances (id TEXT PRIMARY KEY)")
        cursor.execute("INSERT INTO local_instances (id) VALUES ('old')")
        ensure_columns(cursor, "local_instances", {
            "launch_cpu_bp": "INTEGER DEFAULT NULL",
            "launch_mem_bp": "INTEGER DEFAULT NULL",
            "launch_disk_bp": "INTEGER DEFAULT NULL",
        })
        row = cursor.execute("SELECT launch_cpu_bp, launch_mem_bp, launch_disk_bp FROM local_instances").fetchone()
        self.assertEqual(row, (None, None, None))


if __name__ == "__main__":
    unittest.main()
