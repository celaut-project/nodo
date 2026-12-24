"""A start that the node cannot do because its descriptor store is full is not charged (#819).

The starts are those of ``tests/test_failed_start_stops.py``.
"""
import os
import tempfile
import unittest
from unittest.mock import patch

from tests import test_failed_start_stops as failed
from tests import test_offer_one_start as base
from tests.test_descriptor_store import descriptor

from bee_rpc.utils import Enviroment
from src.gateway.iterables import start_service_iterable  # noqa: E402
from src.gateway.launcher import failed_start  # noqa: E402
from src.utils import descriptor_file, descriptor_limit, descriptor_store  # noqa: E402
from tests import network_fixtures  # noqa: E402

launcher, local = base.launcher, base.local
Full = descriptor_store.DescriptorStoreFull


def service_with_a_new_descriptor():
    """A service whose slot has a layer that names a descriptor that is not in the contract."""
    custom = descriptor(b"a formal that only this service has " * 100)
    layer = descriptor(b"class=layer\n", len(descriptor_file.files()))
    service = base._service()
    del service.api.slot[:]
    service.api.slot.append(network_fixtures.slot(port=5000, protocol_stack=[layer]))
    service.bibliography.extend(
        descriptor_file.message_bibliography([service], extras=[custom]))
    return service


class AFullDescriptorStore(failed._Failed):
    def setUp(self):
        super().setUp()
        folder = tempfile.TemporaryDirectory(prefix="nodo-test-full-")
        self.addCleanup(folder.cleanup)
        self.store = os.path.join(folder.name, "descriptors")
        blocks = os.path.join(folder.name, "blocks")
        os.makedirs(blocks)
        self.patch(descriptor_store, "store_dir", new=lambda: self.store)
        self.patch(Enviroment, "block_dir", new=blocks + os.sep)
        self.limit = 1
        self.patch(descriptor_limit, "max_bytes", new=lambda: self.limit)

    def start(self):
        return self.launch(initial_mu=failed.INITIAL, service=service_with_a_new_descriptor())

    def assert_no_charge_and_nothing_runs(self):
        self.assertEqual(self.funds(), base.FUNDS)
        self.assertEqual(self.alive(), [])
        self.kill.assert_called_once_with(vmachine_id="vm-1", archive=True)

    def test_a_local_start_is_not_charged(self):
        with self.assertRaisesRegex(Exception, "full") as raised:
            self.start()
        self.assertIsNotNone(descriptor_store.full_in(raised.exception))
        self.assert_no_charge_and_nothing_runs()

    def test_the_start_is_charged_when_it_fits(self):
        self.limit = 10 ** 6
        self.start()
        self.assertEqual(self.funds(), base.FUNDS - failed.INITIAL)

    def test_a_forced_start_is_not_charged(self):
        with patch.object(launcher.sc, "pop_forced_execution_peer", return_value="peer"), \
                patch.object(launcher.sc, "peer_exists", return_value=True), \
                patch.object(launcher, "estimate_cost_on_peer"), \
                patch.object(launcher, "_funding_failure", return_value=None), \
                patch.object(launcher, "_claim_offer",
                             side_effect=lambda peer, cost, *a: (cost, None, False)), \
                patch.object(launcher, "_client_charge_mu", return_value=failed.INITIAL), \
                patch.object(launcher, "_delegation_terms", return_value=(0, 0)), \
                patch.object(launcher, "delegate_execution",
                             return_value=base.celaut.ServiceInstance(token="child")), \
                patch.object(launcher, "bind_child_token", side_effect=Full("full")), \
                patch.object(failed_start, "stop_instance", return_value=0), \
                self.assertRaisesRegex(Full, "full"):
            self.start()
        self.assertEqual(self.funds(), base.FUNDS)

    def test_the_charge_of_the_candidate_before_stays(self):
        """Only the candidate that fails because the store is full is free."""
        def delegate(**_):
            raise RuntimeError("the peer failed")

        with self.candidates("a", "b"), \
                patch.object(launcher, "_client_charge_mu",
                             side_effect=[failed.INITIAL, Full("full")]), \
                patch.object(launcher, "_funding_failure", return_value=None), \
                patch.object(launcher, "_claim_offer",
                             side_effect=lambda peer, cost, *a: (cost, None, False)), \
                patch.object(launcher, "_delegation_terms", return_value=(0, 0)), \
                patch.object(launcher, "delegate_execution", side_effect=delegate), \
                self.assertRaisesRegex(Exception, "the peer failed"):
            self.start()
        self.assertEqual(self.funds(), base.FUNDS - failed.INITIAL)

    def test_an_instance_that_cannot_be_stopped_keeps_its_charge(self):
        self.kill.side_effect = RuntimeError("kill failed")
        with self.assertRaises(failed_start.InstanceStillRuns):
            self.start()
        self.assertEqual(self.funds(), base.FUNDS - failed.INITIAL)

    def refer(self, error):
        """A start with a StartReference, whose answer cannot be stored."""
        iterable = object.__new__(start_service_iterable.StartServiceIterable)
        iterable.start_ref = b"\x01" * 32
        self.limit = 10 ** 6
        service = service_with_a_new_descriptor()

        def launch(*args):
            return launcher.launch_service(
                service=service, metadata=base._metadata(), father_ip="10.0.0.9",
                father_id=base.FATHER, service_id=base.SERVICE_ID,
                configuration=base.celaut.Configuration(
                    initial_mu=base.celaut.Amount(n=str(failed.INITIAL))),
                refunds=args[1])

        with patch.object(iterable, "_caller", return_value=base.FATHER, create=True), \
                patch.object(iterable, "_launch", side_effect=launch, create=True), \
                patch.object(self.sc, "finish_start_ref", side_effect=error), \
                self.assertRaises(type(error)):
            next(iterable.generate())
        self.assertEqual(self.alive(), [])
        self.assertEqual(self.sc.get_start_ref(base.FATHER, "01" * 32)[0], "failed")

    def test_a_reference_that_does_not_fit_is_not_charged(self):
        self.refer(Full("full"))
        self.assertEqual(self.funds(), base.FUNDS)

    def test_another_failure_of_a_reference_keeps_the_charge(self):
        self.refer(RuntimeError("locked"))
        self.assertEqual(self.funds(), base.FUNDS - failed.INITIAL)


if __name__ == "__main__":
    unittest.main()
