"""A full descriptor store (#819) refuses a local start before its guest runs, with no charge.
A failure after the guest ran keeps the charge.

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

launcher, local, delegation = base.launcher, base.local, failed.delegation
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

    def assert_the_charge_stays_and_nothing_runs(self):
        self.assertEqual(self.funds(), base.FUNDS - failed.INITIAL)
        self.assertEqual(self.alive(), [])

    def assert_refused_with_no_charge(self):
        local.execute.assert_not_called()
        self.assertEqual(self.funds(), base.FUNDS)
        self.assertEqual(self.rows(), [])

    def test_a_local_start_is_refused_before_the_guest_runs(self):
        with self.assertRaisesRegex(Exception, "full") as raised:
            self.start()
        self.assertIsNotNone(descriptor_store.full_in(raised.exception))
        self.assert_refused_with_no_charge()

    def start_with_a_build(self):
        with patch.object(local, "build", return_value=base.SERVICE_ID) as build:
            try:
                self.start()
            except Exception as e:
                return build, e
        return build, None

    def test_a_start_that_cannot_fit_builds_nothing(self):
        """#968: else a client makes the node build for free."""
        build, error = self.start_with_a_build()
        self.assertIsNotNone(descriptor_store.full_in(error))
        build.assert_not_called()
        self.assertFalse(os.path.exists(self.store))
        self.assert_refused_with_no_charge()

    def test_the_check_before_the_build_writes_nothing(self):
        self.limit = 10 ** 6
        seen = []

        def build(**kwargs):
            seen.append(os.path.exists(self.store))
            return kwargs["service_id"]

        with patch.object(local, "build", side_effect=build):
            self.start()
        self.assertEqual(seen, [False])
        self.assertTrue(os.listdir(self.store))

    def test_descriptors_that_are_stored_are_not_refused(self):
        self.limit = 10 ** 6
        local.store_definition(service_with_a_new_descriptor())
        self.limit = 1
        build, error = self.start_with_a_build()
        self.assertIsNone(error)
        build.assert_called_once()

    def test_a_store_that_fills_during_the_build_refuses_the_start(self):
        """The check at the store stays."""
        self.limit = 10 ** 6

        def build(**kwargs):
            self.limit = 1
            return kwargs["service_id"]

        with patch.object(local, "build", side_effect=build), \
                self.assertRaisesRegex(Exception, "full"):
            self.start()
        self.assert_refused_with_no_charge()

    def test_with_no_limit_nothing_is_checked(self):
        self.limit = None
        with patch.object(descriptor_store, "check_room") as check:
            build, error = self.start_with_a_build()
        self.assertIsNone(error)
        build.assert_called_once()
        check.assert_not_called()

    def test_no_guest_can_use_the_charge_of_a_refused_start(self):
        """The guest starts a child as soon as it can call the node."""
        children = []

        def execute(register_instance, **kwargs):
            answer = self.execute(register_instance, **kwargs)
            if answer[0] == "vm-1":
                children.append(launcher.launch_service(
                    service=base._service(), metadata=base._metadata(),
                    father_ip=answer[1], father_id=answer[0], service_id=base.SERVICE_ID,
                    configuration=base.celaut.Configuration()))
            return answer

        local.execute.side_effect = execute
        with self.assertRaisesRegex(Exception, "full"):
            self.start()
        self.assertEqual(children, [])
        self.assert_refused_with_no_charge()

    def test_the_start_is_charged_when_it_fits(self):
        """The files are there while the guest boots, and a removal keeps them."""
        self.limit = 10 ** 6
        seen = []

        def execute(register_instance, **kwargs):
            seen.append((os.listdir(self.store), descriptor_store.garbage(set())))
            return self.execute(register_instance, **kwargs)

        local.execute.side_effect = execute
        self.start()
        (files, garbage), = seen
        self.assertTrue(files)
        self.assertEqual(garbage, [])
        self.assertEqual(self.funds(), base.FUNDS - failed.INITIAL)

    def test_with_no_limit_a_launch_that_fails_writes_no_file(self):
        self.limit = None
        local.execute.side_effect = RuntimeError("no boot")
        with self.assertRaisesRegex(Exception, "no boot"):
            self.start()
        self.assertFalse(os.path.exists(self.store))

    def test_a_full_store_after_the_guest_ran_keeps_the_charge(self):
        self.limit = 10 ** 6
        with patch.object(local.sc, "set_local_instance_definition", side_effect=Full("full")), \
                self.assertRaisesRegex(Exception, "full"):
            self.start()
        self.kill.assert_called_once_with(vmachine_id="vm-1", archive=True)
        self.assert_the_charge_stays_and_nothing_runs()

    def delegated(self):
        """A peer that starts the child, and a store that is full after that."""
        for name, kwargs in (
                ("_funding_failure", {"return_value": None}),
                ("_claim_offer", {"side_effect": lambda peer, cost, *a: (cost, None, False)}),
                ("_client_charge_mu", {"return_value": failed.INITIAL}),
                ("_delegation_terms", {"return_value": (0, 0)}),
                ("delegate_execution",
                 {"return_value": base.celaut.ServiceInstance(token="child")}),
                ("bind_child_token", {"side_effect": Full("full")})):
            self.patch(launcher, name, **kwargs)
        self.patch(failed_start, "stop_instance", return_value=0)

    def test_a_delegated_start_that_ran_keeps_the_charge(self):
        self.delegated()
        with self.candidates("peer"), self.assertRaisesRegex(Exception, "full"):
            self.start()
        self.assertEqual(self.funds(), base.FUNDS - failed.INITIAL)

    def test_a_delegated_start_that_does_not_fit_asks_the_peer_for_nothing(self):
        self.patch(launcher, "_funding_failure", return_value=None)
        self.patch(launcher, "_claim_offer",
                   side_effect=lambda peer, cost, *a: (cost, None, False))
        self.patch(launcher, "_client_charge_mu", return_value=failed.INITIAL)
        self.patch(launcher, "_delegation_terms", return_value=(0, 0))
        delegation = failed.delegation
        from types import SimpleNamespace
        self.patch(delegation, "matching_payment_system",
                   return_value=SimpleNamespace(local_mu_per_unit=1, peer_mu_per_unit=1))
        self.patch(delegation, "peer_channel")
        self.patch(delegation, "_connect")
        self.patch(delegation, "get_client_id_on_other_peer", return_value="me")
        self.patch(delegation.utils, "service_extended", side_effect=lambda config, **_: config)
        self.patch(delegation, "balance_on_other_peer", return_value=10 ** 15)
        self.patch(delegation, "priced_shape", return_value={})
        asked = self.patch(delegation.BeeClient, "start_service")
        with patch.object(descriptor_limit, "max_bytes", return_value=1), \
                self.candidates("peer"), self.assertRaisesRegex(Exception, "do not fit|full"):
            self.launch(initial_mu=failed.INITIAL, service=service_with_a_new_descriptor())
        asked.assert_not_called()
        self.assertEqual(self.funds(), base.FUNDS)

    def test_a_forced_start_that_ran_keeps_the_charge(self):
        self.delegated()
        with patch.object(launcher.sc, "pop_forced_execution_peer", return_value="peer"), \
                patch.object(launcher.sc, "peer_exists", return_value=True), \
                patch.object(launcher, "estimate_cost_on_peer"), \
                self.assertRaisesRegex(Full, "full"):
            self.launch(initial_mu=failed.INITIAL, service=service_with_a_new_descriptor(),
                        recursion_guard_token="forced")
        self.assertEqual(self.funds(), base.FUNDS - failed.INITIAL)

    def test_a_reference_that_does_not_fit_keeps_the_charge(self):
        """The answer of a StartReference is stored after the guest ran."""
        iterable = object.__new__(start_service_iterable.StartServiceIterable)
        iterable.start_ref = b"\x01" * 32
        self.limit = 10 ** 6

        with patch.object(iterable, "_caller", return_value=base.FATHER, create=True), \
                patch.object(iterable, "_launch", side_effect=lambda *_: self.start(),
                             create=True), \
                patch.object(self.sc, "finish_start_ref", side_effect=Full("full")), \
                self.assertRaisesRegex(Full, "full"):
            next(iterable.generate())
        self.assertEqual(self.sc.get_start_ref(base.FATHER, "01" * 32)[0], "failed")
        self.assert_the_charge_stays_and_nothing_runs()


if __name__ == "__main__":
    unittest.main()
