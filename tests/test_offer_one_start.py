"""An offer is for one service and for one start, and the amount is checked at its price (#821).

The starts go through ``launch_service``, the balancer, ``local_execution`` and the pricing
functions, with a real signature and a real SQLite file. Only the virtualizer, the load of
the node and the peers are simulated.
"""
import os
import sqlite3
import tempfile
import threading
import time
import unittest
from collections import Counter
from types import SimpleNamespace
from unittest.mock import patch

from tests.config_bootstrap import load_example_config

load_example_config()

from protos import celaut_pb2 as celaut  # noqa: E402
from protos import registry_pb2
from src.balancers.execution_balancer import execution_balancer as balancer  # noqa: E402
from src.database.migrate import create_tables  # noqa: E402
from src.database.sql_connection import TRACEABILITY_TABLES, SQLConnection  # noqa: E402
from src.gateway.iterables import estimated_cost_iterable, start_service_iterable  # noqa: E402
from src.gateway.launcher import launch_service as launcher  # noqa: E402
from src.gateway.launcher.delegate_execution import delegate_execution as delegation  # noqa: E402
from src.gateway.launcher.local_execution import local_execution as local  # noqa: E402
from src.manager import maintain, statement_check  # noqa: E402
from src.utils import quantities  # noqa: E402
from src.utils.config import ConfigManager  # noqa: E402
from src.utils.cost_functions import (  # noqa: E402
    architecture_resources, delegated_price, execution_cost, offer_honor, peer_quotes, price_bound, signed_offer,
    start_funding, workload_admission,
)
from src.utils.cost_functions import generate_estimated_cost as quote_module  # noqa: E402
from src.utils.hashing import get_configured_hash_id  # noqa: E402
from tests import network_fixtures  # noqa: E402
from tests.reputation_system.test_offchain_reputation import _Signer  # noqa: E402
from tests.test_price_volatility import GIB, IDLE, _config, _guest  # noqa: E402

BUSY = {"cpu": 0.9, "mem": 0.9, "disk": 0.9}
SERVICE_ID = "5e" * 32
FATHER = "client-1"
FUNDS = 10 ** 12
MU = 1_000_000


def _service(guest=None):
    service = celaut.Service(api=celaut.Service.Api(
        slot=[network_fixtures.slot(port=5000, transport="tcp")]))
    quantities.set_container(service.container.resources, at_init=guest or _guest())
    quantities.set_container(service.container.resources, at_most=guest or _guest())
    return service


def _metadata(service_id=SERVICE_ID):
    metadata = registry_pb2.Metadata()
    metadata.hashtag.hash.add(type=get_configured_hash_id(), value=bytes.fromhex(service_id))
    return metadata


def _figure(offer):
    return int(signed_offer.content(offer).init_maintenance_cost.n)


class _Node(unittest.TestCase):
    """This node, with its own database file, its own identity and a father with funds."""

    CONFIG = {
        "network__DELEGATE_EXECUTION": False,
        "network__EXECUTE_LOCALLY": True,
        "network__ISOLATE_INTERNAL_CHILDREN": True,
        "network__CONSIDER_DEV_AS_INTERNAL": True,
        "network__DISABLE_EXPOSE_OUTSIDE": False,
        "network__FREE_PORTS_RANGE": [],
        "network__OFFER_VALIDITY_SECONDS": 60,
    }

    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="nodo-test-offer-")
        self.addCleanup(folder.cleanup)
        self.db_file = os.path.join(folder.name, "database.sqlite")
        original = SQLConnection._connection
        self.addCleanup(setattr, SQLConnection, "_connection", original)
        self.connect()
        create_tables(SQLConnection._connection.cursor())
        SQLConnection._connection.commit()
        self.addCleanup(lambda: SQLConnection._connection.close())
        self.sc = SQLConnection()
        self.sc.add_client(client_id=FATHER, balance_mu=FUNDS, last_usage=None)

        self.load = IDLE
        self.build_mu = 0
        self.machines = 0
        self.lock = threading.Lock()
        self.node = _Signer()
        self.enter(self.node)
        self.enter(_config(**self.CONFIG))
        # Each of these modules keeps the ConfigManager of its import, and another test
        # module can load another one after that.
        for module in (balancer, local, estimated_cost_iterable, architecture_resources):
            self.patch(module, "env_manager", new=ConfigManager())

        def plain(resources, *_, **__):
            return resources

        self.patch(execution_cost, "system_scarcity", side_effect=lambda *a, **k: self.load)
        self.patch(start_funding, "resolve_billable_resources", side_effect=plain)
        self.patch(quote_module, "resolve_billable_resources", side_effect=plain)
        self.patch(local, "resolve_billable_resources", side_effect=plain)
        self.patch(delegated_price, "resolve_billable_resources", side_effect=plain)
        self.patch(delegated_price, "system_scarcity", side_effect=lambda *a, **k: self.load)
        self.patch(delegated_price, "own_build_mu", side_effect=lambda *_: self.build_mu)
        self.patch(start_funding, "build_charge_mu", side_effect=lambda **_: self.build_mu)
        self.patch(quote_module, "availability_reclaiming_disk", return_value={"can_execute": True})
        self.patch(launcher, "evaluate_possible_environment_workloads", return_value=None)
        self.patch(launcher, "hidden_mode_rejection", return_value=None)
        self.patch(launcher, "tor_egress_unready_reason", return_value=None)
        self.patch(launcher, "is_partial", return_value=False)
        self.patch(launcher, "get_arch_tag", return_value="linux/amd64")
        self.patch(local, "get_arch_tag", return_value="linux/amd64")
        self.patch(launcher.utils, "get_network_name", return_value="lan")
        self.patch(local.utils, "get_network_name", return_value="lan")
        self.patch(local.utils, "get_local_ip_from_network", return_value="10.0.0.1")
        self.patch(local, "get_configured_virtualizer", return_value="ch")
        self.patch(local, "select_virtualizer", return_value="ch")
        self.patch(local, "get_free_port", return_value=51000)
        self.patch(local, "build", side_effect=lambda service_id, **_: service_id)
        self.patch(local, "execute", side_effect=self.execute)

    def connect(self):
        """A new connection to the same file, as after a restart of the node."""
        connection = sqlite3.connect(self.db_file, check_same_thread=False, timeout=30)
        connection.row_factory = sqlite3.Row
        SQLConnection._connection = connection

    def enter(self, context):
        context.__enter__()
        self.addCleanup(context.__exit__, None, None, None)

    def patch(self, target, name, **kwargs):
        patcher = patch.object(target, name, **kwargs)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def execute(self, register_instance, **_):
        with self.lock:
            self.machines += 1
            name = f"vm-{self.machines}"
        register_instance(name, f"192.168.200.{self.machines}", _guest())
        return name, f"192.168.200.{self.machines}", _guest()

    def offer(self, load, service_id=SERVICE_ID, service=None, now=None, node=None):
        """The offer that the node signs at ``load``."""
        before, self.load = self.load, load
        try:
            service = service or _service()
            price = quote_module.generate_estimated_cost(
                metadata=_metadata(service_id), config=celaut.Configuration(),
                resources=service.container.resources, arch="linux/amd64", service=service)
        finally:
            self.load = before
        if node is None:
            return offer_honor.sign(price, service_id, now=now).message()
        with node:
            return offer_honor.sign(price, service_id, now=now).message()

    def launch(self, offer=None, initial_mu=None, service_id=SERVICE_ID, service=None, **kwargs):
        configuration = celaut.Configuration()
        if offer is not None:
            configuration.offer.CopyFrom(offer)
        if initial_mu is not None:
            configuration.initial_mu.n = str(initial_mu)
        return launcher.launch_service(
            service=service or _service(), metadata=_metadata(service_id), father_ip="10.0.0.9",
            father_id=FATHER, service_id=service_id, configuration=configuration, **kwargs)

    def figure(self, instance):
        """``init_maintenance_cost`` of the quote that the node signs for ``instance``."""
        row = self.sc._execute("SELECT * FROM local_instances WHERE id = ?",
                               (instance.token,)).fetchone()
        return execution_cost.charge_at_launch_price(
            _guest(), 10, {k: row[f"launch_{k}_bp"] for k in ("cpu", "mem", "disk")}, "linux/amd64")

    def used(self):
        return self.sc._execute("SELECT COUNT(*) FROM used_offers").fetchone()[0]

    def funds(self):
        return self.sc.get_client_balance(FATHER)[0]


class AnOfferIsForItsService(_Node):
    def test_the_start_has_the_price_of_the_offer(self):
        self.load = BUSY
        offer = self.offer(IDLE)
        self.assertEqual(self.figure(self.launch(offer)), _figure(offer))
        self.assertGreater(self.figure(self.launch()), _figure(offer))

    def test_the_balancer_compares_this_node_at_the_price_of_the_offer(self):
        self.load = BUSY
        offer = self.offer(IDLE)
        with patch.object(balancer, "estimated_cost_sorter",
                          wraps=balancer.estimated_cost_sorter) as sorter:
            self.launch(offer)
        quote = (sorter.call_args.args or list(sorter.call_args.kwargs.values()))[0]["local"]
        self.assertEqual(int(quote.init_maintenance_cost.n), _figure(offer))

    def test_the_row_and_the_quote_have_the_load_and_the_bound_of_the_offer(self):
        with _config(**self.CONFIG, pricing__PRICE_VOLATILITY=0.5,
                     pricing__PRICE_VOLATILITY_PERIOD_HOURS=1):
            offer = self.offer(BUSY)
        with patch.object(local.sc, "add_local_instance",
                          wraps=self.sc.add_local_instance) as add:
            self.launch(offer)
        self.assertEqual(add.call_args.kwargs["launch_bound"], price_bound.PriceBound(0.5, 3600))
        self.assertEqual(add.call_args.kwargs["launch_bp"], execution_cost.launch_price_bp(BUSY))
        quote = add.call_args.kwargs["movements"][0].detail["quote"]
        self.assertEqual(quote["init_maintenance_cost"], _figure(offer))

    def test_an_offer_that_is_not_valid_has_the_price_of_now_and_writes_no_row(self):
        from src.identity import signed
        large = _guest()
        large.mem_limit = 8 * GIB
        now = _figure(self.offer(IDLE))
        for name, offer in (
                ("another service with the same figures", self.offer(BUSY, service_id="6f" * 32)),
                ("other resources", self.offer(BUSY, service=_service(large))),
                ("another node", self.offer(BUSY, node=_Signer())),
                ("past its time", self.offer(BUSY, now=time.time() - 3600)),
                ("another message", signed.wrap(celaut.Peer(uri=[celaut.Uri(ip="10.0.0.1")]))),
                ("a body that cannot be read", signed.sign_body(b"\xff\xff")),
                ("bytes", celaut.Signed(body=b"\xff\xff", signature=b"\xff")),
                ("empty", celaut.Signed())):
            with self.subTest(name), \
                    patch.object(SQLConnection, "take_offer") as take:
                self.assertEqual(self.figure(self.launch(offer)), now)
                take.assert_not_called()
        self.assertEqual(self.used(), 0)

    def test_the_instance_does_not_get_the_offer(self):
        self.launch(self.offer(BUSY))
        self.assertFalse(local.execute.call_args.kwargs["config"].HasField("offer"))


class AnOfferIsForOneStart(_Node):
    def test_a_second_start_has_the_price_of_now(self):
        self.load = BUSY
        offer = self.offer(IDLE)
        first, second = self.launch(offer), self.launch(offer)
        self.assertEqual(self.figure(first), _figure(offer))
        self.assertEqual(self.figure(second), _figure(self.offer(BUSY)))

    def test_it_is_used_after_a_new_connection(self):
        self.load = BUSY
        offer = self.offer(IDLE)
        self.launch(offer)
        SQLConnection._connection.close()
        self.connect()
        self.assertEqual(self.used(), 1)
        self.assertEqual(self.figure(self.launch(offer)), _figure(self.offer(BUSY)))
        # The table works: a new offer is taken.
        other = self.offer(IDLE)
        self.assertEqual(self.figure(self.launch(other)), _figure(other))

    def test_of_two_starts_at_the_same_time_one_has_the_price_of_the_offer(self):
        self.load = BUSY
        offer = self.offer(IDLE)
        both_valid = threading.Barrier(2, timeout=20)
        real = offer_honor.honored

        def honored(*args, **kwargs):
            price = real(*args, **kwargs)
            both_valid.wait()
            return price

        instances, errors = [], []

        def start():
            try:
                instances.append(self.launch(offer))
            except Exception as e:
                errors.append(e)

        with patch.object(offer_honor, "honored", side_effect=honored):
            threads = [threading.Thread(target=start) for _ in range(2)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(30)
        self.assertEqual(errors, [])
        self.assertEqual(sorted(self.figure(i) for i in instances),
                         sorted([_figure(offer), _figure(self.offer(BUSY))]))

    def test_the_first_connection_that_takes_an_offer_has_it(self):
        """The CLI writes to the same file from another process."""
        other = sqlite3.connect(self.db_file, timeout=30)
        self.addCleanup(other.close)
        nonce, until = b"n" * 16, int(time.time()) + 60
        other.execute("INSERT INTO used_offers VALUES (?, ?)", (nonce, until))
        other.commit()
        self.assertFalse(self.sc.take_offer(nonce, until))
        self.assertTrue(self.sc.take_offer(b"m" * 16, until))

    def test_two_callers_with_one_question_get_two_offers_that_work(self):
        def ask(accepted=None):
            question = estimated_cost_iterable.GetServiceEstimatedCostIterable.__new__(
                estimated_cost_iterable.GetServiceEstimatedCostIterable)
            question.configuration = celaut.Configuration(offer=accepted)
            question.service_hash, question.metadata = SERVICE_ID, _metadata()
            question.client_id, question.context = FATHER, None
            return list(question.generate())[0].message()

        module = estimated_cost_iterable
        self.patch(module, "read_service_outline", return_value=_service())
        self.patch(module, "get_arch_tag", return_value="linux/amd64")
        self.patch(module, "is_partial", return_value=False)
        self.patch(module, "tor_egress_unready_reason", return_value=None)
        self.patch(module, "get_resource_availability", return_value={"can_execute": True})
        self.patch(module.BeeClient, "respond",
                   side_effect=lambda message_iterator, indices: iter([message_iterator]))
        with patch.object(module, "generate_estimated_cost",
                          wraps=module.generate_estimated_cost) as computed:
            one, two = ask(), ask(accepted=self.offer(IDLE))
        computed.assert_called_once()    # The second price comes from the quote cache.
        self.assertNotEqual(signed_offer.content(one).nonce, signed_offer.content(two).nonce)
        self.assertEqual(signed_offer.content(one).service_id.value.hex(), SERVICE_ID)
        self.load = BUSY
        for offer in (one, two):
            self.assertEqual(self.figure(self.launch(offer)), _figure(offer))

    def test_an_expired_row_goes_away_and_another_one_stays(self):
        now = int(time.time())
        for nonce, until in ((b"a" * 16, now - 5), (b"b" * 16, now + 60)):
            self.sc._execute("INSERT INTO used_offers VALUES (?, ?)", (nonce, until))
        with patch.object(maintain, "sc", self.sc):
            maintain.sweep_balance_movements(force=True)
        rows = self.sc._execute("SELECT nonce FROM used_offers").fetchall()
        self.assertEqual([bytes(r["nonce"]) for r in rows], [b"b" * 16])

    def test_an_offer_whose_time_is_past_is_not_taken(self):
        """A sweep can delete its first row before a slow second start takes it."""
        self.assertFalse(self.sc.take_offer(b"n" * 16, int(time.time()) - 5))
        self.assertEqual(self.used(), 0)

    def test_a_node_that_is_updated_gets_the_table(self):
        self.assertIn("used_offers", TRACEABILITY_TABLES)


class AStartThatFailsGivesTheOfferBack(_Node):
    def setUp(self):
        super().setUp()
        self.load = BUSY
        self.accepted = self.offer(IDLE)

    def assert_free(self, **launch):
        """The start fails and took the offer, and the offer is free after it."""
        with patch.object(SQLConnection, "take_offer", autospec=True,
                          side_effect=SQLConnection.take_offer) as take:
            with self.assertRaises(Exception) as raised:
                self.launch(self.accepted, **launch)
        take.assert_called_once()
        self.assertEqual(self.used(), 0)
        return str(raised.exception)

    def assert_works(self):
        self.assertEqual(self.figure(self.launch(self.accepted)), _figure(self.accepted))
        self.assertEqual(self.used(), 1)

    def test_each_exit_before_the_instance(self):
        def failing(target, name, error="planned"):
            return patch.object(target, name, side_effect=RuntimeError(error))

        def answer(target, name, value):
            return patch.object(target, name, return_value=value)

        no_disk = _guest()
        no_disk.ClearField("disk_space")
        exits = {
            "the default balance": failing(launcher, "default_balance_mu"),
            "the network policy": failing(launcher, "enforce_network_policy"),
            "the admission": answer(launcher, "evaluate_possible_environment_workloads", "planned"),
            "the shares": patch.object(launcher, "authorize_shares",
                                       side_effect=launcher.ShareAuthorizationError("planned")),
            "the forced peer": answer(launcher.sc, "pop_forced_execution_peer", "peer"),
            "the balancer": failing(launcher, "execution_balancer"),
            "no candidate": answer(launcher, "execution_balancer", iter(())),
            "the charge": answer(launcher, "spend_mu", False),
            "the name": failing(local, "reserve_instance_name"),
            "the balance after the build": failing(local, "balance_after_build"),
            "the build": failing(local, "build"),
            "the ports": failing(local, "get_free_port"),
            "the virtualizer": failing(local, "select_virtualizer"),
            "the machine": failing(local, "execute"),
            "the addresses": failing(local, "execute", "No available IPs"),
            "the record": failing(local.sc, "add_local_instance"),
        }
        for name, broken in exits.items():
            with self.subTest(name), broken, \
                    patch.object(maintain, "reclaim_suspended_address", return_value=False):
                self.assert_free()
        self.assert_works()

    def test_an_amount_that_is_too_small(self):
        self.assertIn("One maintenance period costs", self.assert_free(initial_mu=1))
        self.assert_works()

    def test_the_builds_of_the_children(self):
        with patch.object(launcher, "evaluate_start_funding", return_value="planned"):
            self.assert_free(initial_mu=10 * MU)
        self.assert_works()

    def test_a_service_with_no_disk(self):
        with patch.object(local, "resolve_billable_resources", side_effect=lambda r, *a, **k: r):
            guest = _guest()
            guest.ClearField("disk_space")
            service = _service(guest)
            self.accepted = self.offer(IDLE, service=service)
            self.assertIn("Disk space is not specified", self.assert_free(service=service))

    def test_a_start_on_a_peer(self):
        """The instance has the price of a delegated instance, not the one of the offer."""
        cheap = celaut.EstimatedCost(cost=celaut.Amount(n="0"))
        with patch.object(launcher, "execution_balancer", return_value=iter([("peer", cheap)])), \
                patch.object(launcher, "delegate_execution",
                             return_value=celaut.ServiceInstance(token="alias")) as delegate:
            self.launch(self.accepted, initial_mu=100 * MU)
        self.assertFalse(delegate.call_args.kwargs["config"].HasField("offer"))
        self.assertEqual(self.used(), 0)
        self.assert_works()

    def test_a_failure_after_the_instance_exists_does_not_give_it_back(self):
        def execute(register_instance, **_):
            register_instance("vm-lost", "192.168.200.77", _guest())
            raise RuntimeError("the guest does not answer")

        with patch.object(local, "execute", side_effect=execute), self.assertRaises(Exception):
            self.launch(self.accepted)
        self.assertEqual(self.used(), 1)

    def test_an_error_of_the_database_does_not_hide_the_result(self):
        with patch.object(SQLConnection, "give_back_offer", side_effect=sqlite3.OperationalError):
            with self.assertRaisesRegex(Exception, "One maintenance period costs"):
                self.launch(self.accepted, initial_mu=1)

    def test_an_offer_that_cannot_be_marked_is_not_kept(self):
        with patch.object(SQLConnection, "take_offer", side_effect=sqlite3.OperationalError):
            instance = self.launch(self.accepted)
        self.assertEqual(self.figure(instance), _figure(self.offer(BUSY)))

    def test_a_request_that_its_reference_answers_uses_no_offer(self):
        reference = b"r" * 16
        self.sc.claim_start_ref(FATHER, reference.hex())
        self.sc.finish_start_ref(FATHER, reference.hex(),
                                 celaut.ServiceInstance(token="vm").SerializeToString(), "vm")
        request = start_service_iterable.StartServiceIterable.__new__(
            start_service_iterable.StartServiceIterable)
        request.client_id, request.start_ref = FATHER, reference
        request._open_request = lambda: None
        request.configuration = celaut.Configuration(offer=self.accepted)
        with patch.object(start_service_iterable, "launch_service") as start, \
                patch.object(start_service_iterable.BeeClient, "respond", return_value=iter(())):
            list(request.repeat())
            list(request.generate())
        start.assert_not_called()
        self.assertTrue(request.answered)
        self.assert_works()


class TheAmountIsCheckedAtThePriceOfTheOffer(_Node):
    def least(self, load):
        """The least ``initial_mu`` of a start at ``load``."""
        with patch.object(execution_cost, "system_scarcity", return_value=load):
            return start_funding.minimum_runtime_mu(
                _service().container.resources, arch="linux/amd64", scarcity=load)

    def test_a_busy_offer_on_an_idle_node_is_refused_before_the_charge(self):
        offer, amount = self.offer(BUSY), self.least(IDLE)
        self.assertLess(amount, self.least(BUSY))
        movements = "SELECT COUNT(*) FROM balance_movements WHERE account_id = ?"
        before = self.sc._execute(movements, (FATHER,)).fetchone()[0]
        with self.assertRaisesRegex(Exception, "One maintenance period costs"):
            self.launch(offer, initial_mu=amount)
        self.assertEqual(self.funds(), FUNDS)
        # Not a charge and a refund: no movement.
        self.assertEqual(self.sc._execute(movements, (FATHER,)).fetchone()[0], before)
        self.launch(initial_mu=amount)   # With no offer the same amount starts.

    def test_an_idle_offer_on_a_busy_node_starts_with_the_amount_of_the_offer(self):
        self.load = BUSY
        offer, amount = self.offer(IDLE), self.least(IDLE)
        instance = self.launch(offer, initial_mu=amount)
        self.assertEqual(self.figure(instance), _figure(offer))
        self.assertEqual(self.funds(), FUNDS - amount)
        with self.assertRaisesRegex(Exception, "One maintenance period costs"):
            self.launch(initial_mu=amount)

    def test_the_default_amount_is_at_the_price_of_the_offer(self):
        for now, then in ((BUSY, IDLE), (IDLE, BUSY)):
            with self.subTest(now=now["cpu"]):
                self.load = now
                before = self.funds()
                self.launch(self.offer(then))
                self.assertEqual(before - self.funds(), start_funding.default_balance_mu(
                    _guest(), arch="linux/amd64", scarcity=then))

    def test_the_build_is_free_when_the_offer_was_free(self):
        """The default amount has the build at the load of the offer too."""
        self.build_mu = 7 * MU
        with _config(**self.CONFIG, free_tier__FREE_WHILE_SCARCITY_BELOW=0.5):
            for now, then, build in ((BUSY, IDLE, 0), (IDLE, BUSY, 7 * MU)):
                with self.subTest(now=now["cpu"]):
                    self.load = now
                    before = self.funds()
                    self.launch(self.offer(then))
                    self.assertEqual(before - self.funds() - build, start_funding.default_balance_mu(
                        _guest(), arch="linux/amd64", scarcity=then))

    def test_the_check_of_the_children_has_the_load_of_the_offer(self):
        with _config(**self.CONFIG, free_tier__FREE_WHILE_SCARCITY_BELOW=0.5), \
                patch.object(start_funding, "initial_children_mu", return_value=5 * MU):
            self.load = BUSY
            check = dict(service=_service(), metadata=_metadata(), initial_mu=1)
            self.assertIsNotNone(workload_admission.evaluate_start_funding(**check))
            self.assertIsNone(workload_admission.evaluate_start_funding(
                **check, price=(IDLE, price_bound.current_bound())))
            # The same through the launch: the amount pays no build of a child.
            offer, amount = self.offer(IDLE), self.least(IDLE)
            self.assertEqual(self.figure(self.launch(offer, initial_mu=amount)), _figure(offer))


class _Peer:
    """A peer that keeps each of its offers for one start, and signs an honest quote."""

    def __init__(self, test, price=100):
        self.test, self.signer, self.price = test, _Signer(), price
        self.quotes = 0
        self.sent, self.seen = [], []
        self.lock = threading.Lock()

    def quote(self, _channel, message, timeout=None, block_skip=True):
        with self.lock:
            self.quotes += 1
        self.seen.append(message)
        return self.sign(self.price)

    def sign(self, price, valid_until=None):
        from src.identity import signed
        from src.utils import terms
        content = celaut.EstimatedCost(
            cost=celaut.Amount(n="0"), init_maintenance_cost=celaut.Amount(n=str(price)),
            max_maintenance_cost=celaut.Amount(n=str(price)), maintenance_seconds_loop=10,
            valid_until=int(time.time()) + 60 if valid_until is None else valid_until,
            service_id=signed_offer.service_hash(SERVICE_ID), nonce=os.urandom(16),
            promises=[terms.price_bound(0, 0)])
        return signed.wrap_with(content, self.key())

    def key(self):
        from src.identity.node_identity import _cached_keypair
        return _cached_keypair(self.signer.mnemonic)[1]

    def start(self, _channel, configuration, timeout=None):
        """The price of the offer for its first start, and else ten times the price."""
        with self.lock:
            offer = bytes(configuration.offer.body)
            kept = bool(offer) and offer not in self.sent
            self.sent.append(offer)
            token = os.urandom(8).hex()
            figure = int(signed_offer.content(configuration.offer).init_maintenance_cost.n) \
                if kept else 10 * self.price
        self.test.figures[token] = figure
        return celaut.ServiceInstance(token=token)


class TheCallerSendsEachOfferOnce(_Node):
    CONFIG = {**_Node.CONFIG, "network__DELEGATE_EXECUTION": True,
              "network__EXECUTE_LOCALLY": False, "network__QUERY_CACHE_PEER_TTL_SECONDS": 10}

    def setUp(self):
        super().setUp()
        self.figures = {}
        self.launch_ts = None
        self.peer = _Peer(self)
        self.other = _Peer(self, price=200)
        peers = {p.signer.peer_id: p for p in (self.peer, self.other)}
        self.enter(patch.dict(peer_quotes._claimed, clear=True))
        same = SimpleNamespace(local_mu_per_unit=1, peer_mu_per_unit=1)
        for module in (balancer, delegation):
            self.patch(module, "matching_payment_system", return_value=same)
            self.patch(module, "peer_channel", side_effect=peers.get)
            self.patch(module, "get_client_id_on_other_peer", return_value="me")
        self.patch(balancer, "peers_id_iterator", side_effect=lambda **_: iter(peers))
        self.patch(balancer, "should_skip_peer", return_value=False)
        self.patch(balancer, "service_extended", side_effect=lambda config, **_: config)
        self.patch(delegation.utils, "service_extended", side_effect=lambda config, **_: config)
        self.patch(delegation, "_connect")
        self.patch(balancer.BeeClient, "get_service_estimated_cost",
                   side_effect=lambda peer, *a, **k: peer.quote(peer, *a, **k))
        self.patch(delegation.BeeClient, "start_service",
                   side_effect=lambda peer, *a, **k: peer.start(peer, *a, **k))
        self.patch(delegation, "balance_on_other_peer", return_value=10 ** 15)
        self.patch(delegation.delegated_endpoints, "should_tunnel", return_value=False)
        self.patch(delegation, "_check_start", side_effect=self.check_start)
        self.patch(delegation, "priced_shape", return_value={})

    def check_start(self, _peer, _client, token, _started_at):
        figure = self.figures[token]
        return 1000, None, ({
            "quote_init_maintenance_cost": figure, "quote_max_maintenance_cost": figure,
            "quote_maintenance_seconds_loop": 10, "quote_price_bounded": 1,
            "quote_price_volatility": 0.0, "quote_volatility_period_seconds": 0,
            "quote_on_close": "refuse", "quote_closes_at": 0,
            "quote_launch_ts": self.launch_ts or int(time.time())}, b"page")

    def assert_no_fault(self):
        """The maintenance that each peer signed is not an overcharge for this node."""
        rows = self.sc._execute("SELECT * FROM delegated_instances").fetchall()
        self.assertEqual(len(rows), len(self.figures))
        for row in map(dict, rows):
            quote = statement_check.MaintenanceQuote.of_row(row)
            charge = statement_check.Row(
                seq=2, ts=int(row["quote_launch_ts"]) + 100,
                amount=-10 * self.figures[row["token_delegation"]], balance_after=0,
                kind="maintenance", ref="", detail={"seconds": "100"})
            self.assertIsNone(statement_check.maintenance_overcharge(
                [charge], quote, int(row["quote_launch_ts"])))

    def test_two_launches_in_the_time_of_the_cache_send_two_offers(self):
        self.start(), self.start(), self.start()
        self.assertEqual(max(Counter(self.peer.sent).values()), 1)
        self.assertEqual(len(self.peer.sent), 3)
        self.assertNotIn(b"", self.peer.sent)
        self.assert_no_fault()
        # The peer that is selected gives one offer for each launch. The other one still
        # answers one question for all of them.
        self.assertEqual((self.peer.quotes, self.other.quotes), (3, 1))

    def test_two_launches_at_the_same_time_send_two_offers(self):
        self.start()
        both = threading.Barrier(2, timeout=20)
        real = peer_quotes.signed
        waited = threading.local()

        def signed(*args):
            offer = real(*args)
            if not getattr(waited, "done", False):
                waited.done = True
                both.wait()
            return offer

        errors = []

        def start():
            try:
                self.start()
            except Exception as e:
                errors.append(e)

        self.peer.sent.clear()
        peer_quotes._claimed.clear()
        with patch.object(peer_quotes, "signed", side_effect=signed):
            threads = [threading.Thread(target=start) for _ in range(2)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(30)
        self.assertEqual(errors, [])
        self.assertEqual(len(set(self.peer.sent)), 2)
        self.assert_no_fault()

    def test_a_refusal_for_the_amount_asks_the_peer_nothing_more(self):
        for _ in range(3):
            with self.assertRaisesRegex(Exception, "The least initial_mu"):
                self.launch(initial_mu=1)
        self.assertEqual((self.peer.quotes, self.other.quotes), (1, 1))

    def test_a_new_offer_that_costs_more_than_this_node_charges_is_not_taken(self):
        self.start()
        self.peer.price = self.other.price = 10 ** 9
        self.start()    # The offer of the other peer is not sent yet, at its old price.
        self.assertEqual((len(self.peer.sent), len(self.other.sent)), (1, 1))
        with self.assertRaisesRegex(Exception, "more than it charges"):
            self.start()

    def start_with_no_new_offer(self, answer):
        """A first start, and a second one for which the peer gives no new offer."""
        from src.utils import terms

        def sign(price, sign=self.peer.sign):
            content = signed_offer.content(sign(price))
            del content.promises[:]
            content.promises.append(terms.price_bound(0.5, 3600))
            from src.identity import signed
            return signed.wrap_with(content, self.peer.key())

        first = sign(self.peer.price)
        self.other.quote = lambda *a, **k: None
        with patch.object(self.peer, "sign", return_value=first):
            self.start()
        with patch.object(self.peer, "quote", side_effect=answer(first)) as quote, \
                patch.object(delegation, "_check_start", side_effect=self.check_dearer_start):
            before = self.funds()
            self.start()
        quote.assert_called_once()
        self.assertEqual(self.peer.sent[1:], [b""])
        self.assertEqual(before - self.funds(), self.first_charge)
        rows = self.sc._execute("SELECT * FROM delegated_instances").fetchall()
        self.assertEqual(len(rows), 2)
        # The second start is not held to the offered price: the room is that of a start
        # with no offer.
        self.assertEqual(sorted(int(r["quote_init_maintenance_cost"]) for r in rows), [100, 140])

    def check_dearer_start(self, *args):
        """The peer signs a start at 140, in the room of its quote."""
        balance, mark, (columns, page) = self.check_start(*args)
        columns.update(quote_init_maintenance_cost=140, quote_max_maintenance_cost=140,
                       quote_price_volatility=0.5, quote_volatility_period_seconds=3600)
        return balance, mark, (columns, page)

    def start(self):
        before = self.funds()
        instance = self.launch(initial_mu=100 * MU)
        self.first_charge = getattr(self, "first_charge", before - self.funds())
        return instance

    def test_a_peer_that_does_not_answer_for_a_new_offer_starts_with_none(self):
        self.start_with_no_new_offer(lambda first: lambda *a, **k: None)

    def test_a_peer_whose_request_for_a_new_offer_fails_starts_with_none(self):
        def answer(first):
            def fail(*a, **k):
                raise TimeoutError("planned")
            return fail

        self.start_with_no_new_offer(answer)

    def test_a_peer_that_repeats_its_offer_starts_with_none(self):
        self.start_with_no_new_offer(lambda first: lambda *a, **k: first)

    def test_a_forced_start_with_no_new_offer_starts_with_none(self):
        self.patch(launcher.sc, "peer_exists", return_value=True)
        self.patch(launcher.sc, "pop_forced_execution_peer",
                   return_value=self.peer.signer.peer_id)
        self.start_with_no_new_offer(lambda first: lambda *a, **k: None)

    def test_a_forced_start_sends_a_new_offer_too(self):
        self.patch(launcher.sc, "peer_exists", return_value=True)
        self.patch(launcher.sc, "pop_forced_execution_peer",
                   return_value=self.peer.signer.peer_id)
        self.start(), self.start()
        self.assertEqual(len(set(self.peer.sent)), 2)
        self.assert_no_fault()

    def test_an_offer_with_no_promise_is_a_price_for_many_launches(self):
        with patch.object(self.peer, "sign", side_effect=lambda price, sign=self.peer.sign:
                          sign(price, valid_until=0)):
            self.start(), self.start()
        self.assertEqual(self.peer.quotes, 1)
        self.assertEqual(self.peer.sent, [b"", b""])

    def assert_the_offer_of_the_caller_does_not_set_the_default_amount(self):
        """The peer runs at its price of now, so the child gets the balance of now."""
        for now, then in ((BUSY, IDLE), (IDLE, BUSY)):
            with self.subTest(now=now["cpu"]):
                self.load = now
                before = self.funds()
                self.launch()
                plain = before - self.funds()
                offer, before = self.offer(then), self.funds()
                with patch.object(SQLConnection, "take_offer", autospec=True,
                                  side_effect=SQLConnection.take_offer) as take:
                    self.launch(offer)
                take.assert_called_once()
                self.assertEqual(before - self.funds(), plain)

    def test_a_start_on_a_peer_has_the_default_amount_of_now(self):
        self.assert_the_offer_of_the_caller_does_not_set_the_default_amount()

    def test_a_forced_start_has_the_default_amount_of_now(self):
        self.patch(launcher.sc, "peer_exists", return_value=True)
        self.patch(launcher.sc, "pop_forced_execution_peer",
                   return_value=self.peer.signer.peer_id)
        self.assert_the_offer_of_the_caller_does_not_set_the_default_amount()

    def test_the_offer_of_the_caller_does_not_go_to_the_peers(self):
        # In a start, and in a question for a price.
        self.launch(self.offer(IDLE), initial_mu=100 * MU)
        asked = celaut.Configuration(offer=self.offer(IDLE))
        balancer.quotes_from_peers(resources=registry_pb2.Resources(), metadata=_metadata(),
                                   configuration=asked)
        self.assertTrue(asked.HasField("offer"))
        for peer in (self.peer, self.other):
            self.assertGreaterEqual(len(peer.seen), 1)
            for message in peer.seen:
                self.assertFalse(message.HasField("offer"))
        self.assertNotIn(b"", self.peer.sent)

    def test_the_date_of_the_peer_does_not_remove_the_offered_price(self):
        """The peer writes the date of the start. A date after ``valid_until`` must not let
        it charge more than it offered."""
        offer = self.peer.sign(100)
        content = signed_offer.content(offer)
        del content.promises[:]
        from src.utils import terms
        content.promises.append(terms.price_bound(0.5, 3600))
        columns = {"quote_init_maintenance_cost": 140, "quote_max_maintenance_cost": 140,
                   "quote_maintenance_seconds_loop": 10, "quote_price_bounded": 1,
                   "quote_price_volatility": 0.5, "quote_volatility_period_seconds": 3600}
        for after in (0, 3600):
            with self.subTest(after=after), \
                    patch.object(delegation, "SQLConnection") as books:
                delegation._keep_signed_start("peer", "child", content, {
                    **columns, "quote_launch_ts": content.valid_until + after}, b"page", kept=True)
                kept = books().set_delegated_signed_start.call_args.args[1]
                self.assertEqual(kept["quote_init_maintenance_cost"], 100)

    def test_the_marks_of_past_offers_go_away(self):
        self.assertTrue(peer_quotes.claim("p", self.peer.sign(1, valid_until=int(time.time()) - 5)))
        self.assertTrue(peer_quotes.claim("p", self.peer.sign(1)))
        self.assertEqual(len(peer_quotes._claimed), 1)


if __name__ == "__main__":
    unittest.main()
