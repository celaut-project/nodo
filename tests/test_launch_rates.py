"""The price bound of an instance is measured from the rates of its launch (#985).

An instance pays its rate times its multiplier. The row keeps both from the launch, so a
change of ``pricing`` by the operator does not move the ceiling. The rows and the ticks are
the ones of the node, with an in-memory database.
"""
import sqlite3
import unittest
from unittest.mock import patch

from tests import test_price_bound as base

from protos import celaut_pb2 as celaut  # noqa: E402
from src.database.migrate import create_tables  # noqa: E402
from src.database.sql_connection import SQLConnection  # noqa: E402
from src.manager import maintain  # noqa: E402
from src.utils import quantities  # noqa: E402
from src.utils.cost_functions import delegated_price  # noqa: E402
from src.utils.cost_functions.execution_cost import launch_price_bp, launch_rates  # noqa: E402
from src.utils.cost_functions.price_bound import funding_sum_mu  # noqa: E402

GIB, HOUR, DAY, IDLE = base.GIB, base.HOUR, base.DAY, base.IDLE
RAM, CPU, DISK, KEPT = 1_000_000, 4_000_000, 100_000, 40_000
LAUNCH = {"pricing__KEPT_STATE_MU_PER_GIB_HOUR": KEPT, "pricing__BY_ARCH": {}}
TICK = RAM + CPU + DISK   # an hour of the guest: 1 GiB, 1 vCPU, 1 GiB of disk


def _rates(ram=RAM, cpu=CPU, disk=DISK, kept=KEPT, **more):
    return base._config(**{
        **LAUNCH, "pricing__RAM_MU_PER_GIB_HOUR": ram, "pricing__CPU_MU_PER_VCPU_HOUR": cpu,
        "pricing__DISK_MU_PER_GIB_HOUR": disk, "pricing__KEPT_STATE_MU_PER_GIB_HOUR": kept, **more})


class _Rows(unittest.TestCase):
    def setUp(self):
        self.sc = SQLConnection()
        original = SQLConnection._connection
        self.addCleanup(setattr, SQLConnection, "_connection", original)
        connection = sqlite3.connect(":memory:", check_same_thread=False)
        connection.row_factory = sqlite3.Row
        create_tables(connection.cursor())
        connection.commit()
        SQLConnection._connection = connection
        self.addCleanup(connection.close)
        maintain._local_charged_at.clear()
        self.addCleanup(maintain._local_charged_at.clear)
        for name, value in (("MANAGER_ITERATION_TIME", HOUR), ("system_scarcity", lambda: IDLE)):
            patcher = patch.object(maintain, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def launch(self, bound=base.TENTH_A_DAY, arch=None, **config):
        with _rates(**config):
            self.sc.add_local_instance(
                father_id="father", container_ip="192.168.200.7", container_id="a", name="web",
                balance_mu=10 ** 12, serialized_instance=b"", service_id="svc", virtualizer="ch",
                mem_limit=GIB, disk_space=GIB, cpu_period=100_000, cpu_quota=100_000, envs="{}",
                arch=arch, launch_bp=launch_price_bp(IDLE), launch_bound=bound,
                launch_rates=launch_rates(arch),
            )

    def tick(self, scarcity=IDLE, **config):
        with _rates(**config):
            return maintain.tick_price_mu("a", scarcity)


class ALocalInstance(_Rows):
    def test_a_rise_of_the_rates_stops_at_the_bound(self):
        self.launch()
        self.assertEqual(self.tick(), TICK)
        self.assertEqual(self.tick(ram=3 * RAM, cpu=3 * CPU, disk=3 * DISK), TICK * 11 // 10)

    def test_a_rise_inside_the_bound_reaches_the_instance(self):
        self.launch()
        self.assertEqual(self.tick(ram=RAM * 105 // 100), TICK + RAM * 5 // 100)

    def test_a_fall_of_a_rate_reaches_the_instance(self):
        self.launch()
        self.assertEqual(self.tick(cpu=CPU // 2), TICK - CPU // 2)

    def test_each_resource_has_its_own_ceiling(self):
        """A fall of the CPU rate does not make room for a rise of the memory rate."""
        self.launch()
        self.assertEqual(self.tick(ram=3 * RAM, cpu=CPU // 2), RAM * 11 // 10 + CPU // 2 + DISK)

    def test_a_rise_of_the_load_and_of_the_rates_together_stops_at_the_bound(self):
        self.launch()
        self.assertEqual(self.tick(scarcity=base.FULL, ram=3 * RAM, cpu=3 * CPU, disk=3 * DISK),
                         TICK * 11 // 10)

    def test_the_bound_holds_after_a_resize(self):
        self.launch()
        self.sc.update_sys_req(id="a", mem_limit=3 * GIB, cpu_period=100_000, cpu_quota=200_000)
        self.assertEqual(self.tick(ram=3 * RAM, cpu=3 * CPU, disk=3 * DISK),
                         (3 * RAM + 2 * CPU + DISK) * 11 // 10)

    def test_the_memory_rate_is_the_one_of_its_architecture(self):
        def by_arch(ram):
            return {"pricing__BY_ARCH": {"linux/arm64": {"RAM_MU_PER_GIB_HOUR": ram}}}

        self.launch(arch="linux/arm64", **by_arch(500_000))
        self.assertEqual(self.tick(**by_arch(500_000)), 500_000 + CPU + DISK)
        self.assertEqual(self.tick(**by_arch(5_000_000)), 550_000 + CPU + DISK)

    def test_with_no_bound_it_pays_the_rates_of_now(self):
        self.launch(bound=None)
        self.assertEqual(self.tick(ram=3 * RAM), TICK + 2 * RAM)
        self.assertEqual(self.tick(ram=RAM // 2), TICK - RAM // 2)

    def test_the_ticks_never_charge_more_than_the_funding_sum_of_the_launch(self):
        self.launch()
        paid = 0
        for hour in range(1, 73):
            with patch.object(maintain, "_row_elapsed", return_value=hour * HOUR):
                paid += self.tick(scarcity=base.FULL, ram=RAM * hour, cpu=CPU * hour, disk=DISK * hour)
        self.assertLessEqual(paid, funding_sum_mu(TICK, HOUR, base.TENTH_A_DAY, 72))


class AHibernatedInstance(_Rows):
    def setUp(self):
        super().setUp()
        self.launch()
        self.sc.hibernate_local_instance("a")

    def charge(self, **config):
        """The charge of the tick of the hibernated instances."""
        with _rates(**config), patch.object(maintain, "_seconds_to_charge", return_value=HOUR), \
                patch.object(maintain, "spend_mu", return_value=True) as spend:
            maintain._charge_hibernated(self.sc.get_kept_state_local_instances(), IDLE)
        return spend.call_args.kwargs["amount_mu"]

    def test_a_rise_of_the_kept_state_rate_stops_at_the_bound(self):
        self.assertEqual(self.charge(), KEPT)
        self.assertEqual(self.charge(kept=5 * KEPT), KEPT * 11 // 10)
        self.assertEqual(self.tick(kept=5 * KEPT), KEPT * 11 // 10)

    def test_a_fall_reaches_it_and_the_disk_rate_does_not(self):
        self.assertEqual(self.charge(kept=KEPT // 2), KEPT // 2)
        self.assertEqual(self.charge(disk=5 * DISK), KEPT)


class ADelegatedInstance(_Rows):
    """A price that never rises: the promise is ``price-bound`` with no volatility."""

    def setUp(self):
        super().setUp()
        service = celaut.Service()
        shape = base._guest()
        quantities.set_container(service.container.resources, at_init=shape, at_most=shape)
        with _rates(), patch.object(delegated_price, "system_scarcity", return_value=IDLE), \
                patch.object(delegated_price, "billable_shapes", return_value=(shape, shape)):
            priced = delegated_price.priced_shape(service, None, "svc", None)
        self.sc.add_delegated_instance(
            father_id="father", alias="alias", external_token="token", peer_id="peer",
            serialized_instance=b"", service_id="svc", balance_mu=10 ** 12, shape=priced)

    def price(self, mem=GIB, **config):
        row, = self.sc.get_delegated_instances()
        with _rates(**config):
            return maintain._delegated_price(row, dict(maintain._shape(row), mem_limit=mem), HOUR)

    def test_a_rise_of_the_rates_does_not_reach_it(self):
        self.assertEqual(self.price(), TICK)
        self.assertEqual(self.price(ram=3 * RAM, cpu=3 * CPU, disk=3 * DISK), TICK)

    def test_a_fall_of_a_rate_reaches_it(self):
        self.assertEqual(self.price(ram=RAM // 2, cpu=3 * CPU), TICK - RAM // 2)

    def test_the_rates_of_the_launch_price_it_after_a_resize(self):
        self.assertEqual(self.price(mem=2 * GIB, ram=3 * RAM), TICK + RAM)


if __name__ == "__main__":
    unittest.main()
