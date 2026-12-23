"""A child reaches at most what each of its ancestors declares, or a part of it, at its
start and while it is alive.

``Gateway.ResolveNetwork`` of a local instance uses the function of the start
(``filter_networks_with_ancestors``), so the two cannot give different answers.
"""
from tests import network_fixtures
from tests.bibliography_helper import with_bibliography
import unittest
from unittest.mock import patch

from tests.config_bootstrap import load_example_config

load_example_config()

from protos import celaut_pb2 as celaut
from src.manager import networks as nets
from src.utils.registry_errors import ServiceNotInRegistry, ServiceSpecUnavailable
from src.virtualizers.microvm import rootfs
from tests.test_local_network_instances import _Registry
from tests.test_network_resolution_templates import _config

KINDS = ("*", "pow:ergo", "db")


def _net(tag, **pairs):
    formal = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items())).encode()
    return network_fixtures.network(tag, formal=formal)


def _service(*networks):
    spec = celaut.Service()
    for network in networks:
        spec.network.add().CopyFrom(network)
    with_bibliography(spec)
    return spec


def _family(child, parent, grandparent):
    """The registry of a child, its parent and its grandparent. Each argument is the list
    of the networks that the instance declares."""
    return _Registry({
        "grandparent": {"spec": _service(*grandparent), "father": "client-1"},
        "parent": {"spec": _service(*parent), "father": "grandparent"},
        "child": {"spec": _service(*child), "father": "parent", "ip": "10.0.0.9"},
    })


class _Base(unittest.TestCase):
    def ask(self, registry, requested):
        """True if ``ResolveNetwork`` of the child answers and can open the firewall."""
        with patch.object(nets, "sc", registry), \
             patch.object(nets, "load_service_from_disk", registry.load_service_from_disk), \
             patch.object(nets, "resolve_network", return_value=[]), \
             patch.object(nets, "allow_all_egress") as everything, \
             patch.object(nets, "grant_resolved_network") as grant:
            try:
                nets.resolve_network_for_peer(requested, caller_ip="10.0.0.9")
            except nets.NetworkRequestRejected:
                grant.assert_not_called()
                everything.assert_not_called()
                return False
        grant.assert_called_once()
        return True

    def start(self, registry, **env):
        """The number of networks that the start of the child resolves."""
        with patch.object(nets, "sc", registry), \
             patch.object(nets, "load_service_from_disk", registry.load_service_from_disk), \
             patch.object(rootfs, "resolve_network", return_value=[]):
            return len(rootfs.build_network_resolution(
                service=registry.instances["child"]["spec"], father_id="parent",
                config=_config(**env)))


class EachKindTests(_Base):
    def test_both_ancestors_have_to_declare_the_network(self):
        for tag in KINDS:
            net = [_net(tag)]
            for parent, grandparent, granted in (
                (net, net, True), (net, [], False), ([], net, False), ([], [], False),
            ):
                with self.subTest(tag=tag, parent=bool(parent), grandparent=bool(grandparent)):
                    registry = _family(net, parent, grandparent)
                    self.assertEqual(self.ask(registry, _net(tag)), granted)
                    self.assertEqual(self.start(registry), int(granted))

    def test_a_narrower_request_works(self):
        for tag in ("pow:ergo", "db"):
            with self.subTest(tag=tag):
                registry = _family([_net(tag)], [_net(tag)], [_net(tag)])
                self.assertTrue(self.ask(registry, _net(tag, room="1")))

    def test_a_request_can_narrow_a_declaration_that_is_too_wide(self):
        """The child declares more than its parent. The start drops the network, and a
        request for the part that the ancestors declare works."""
        for tag in ("pow:ergo", "db"):
            with self.subTest(tag=tag):
                part = [_net(tag, room="1")]
                registry = _family([_net(tag)], part, part)
                self.assertEqual(self.start(registry), 0)
                self.assertTrue(self.ask(registry, _net(tag, room="1")))
                self.assertFalse(self.ask(registry, _net(tag)))
                self.assertFalse(self.ask(registry, _net(tag, room="2")))

    def test_a_template_gets_the_same_answer_at_the_start_and_later(self):
        for tag in ("pow:ergo", "db"):
            with self.subTest(tag=tag):
                part = [_net(tag, room="1")]
                registry = _family([_net(tag, room="${ROOM}")], part, part)
                self.assertEqual(self.start(registry, ROOM=b"1"), 1)
                self.assertTrue(self.ask(registry, _net(tag, room="1")))
                self.assertEqual(self.start(registry, ROOM=b"2"), 0)
                self.assertFalse(self.ask(registry, _net(tag, room="2")))


class AncestorThatCannotGrantTests(_Base):
    def _check_denied(self, registry, tag):
        self.assertFalse(self.ask(registry, _net(tag)))
        with self.assertRaises(nets.NetworkAuthorizationError):
            self.start(registry)

    def _all(self, tag):
        return _family([_net(tag)], [_net(tag)], [_net(tag)])

    def test_a_gone_grandparent(self):
        for tag in KINDS:
            with self.subTest(tag=tag):
                registry = self._all(tag)
                del registry.instances["grandparent"]
                self._check_denied(registry, tag)

    def test_an_ancestor_whose_specification_cannot_be_read(self):
        for tag in KINDS:
            with self.subTest(tag=tag):
                registry = self._all(tag)
                read = registry.load_service_from_disk

                def fail(service_hash):
                    if service_hash == "svc-grandparent":
                        raise ServiceSpecUnavailable("locked")
                    return read(service_hash)

                registry.load_service_from_disk = fail
                self._check_denied(registry, tag)

    def test_a_caller_whose_own_specification_cannot_be_read(self):
        registry = self._all("db")
        read = registry.load_service_from_disk

        def fail(service_hash):
            if service_hash == "svc-child":
                raise ServiceSpecUnavailable("locked")
            return read(service_hash)

        registry.load_service_from_disk = fail
        self.assertFalse(self.ask(registry, _net("db")))


class SandboxTests(_Base):
    """``nodo ggconf`` records a sandbox as a local instance with no specification."""

    SANDBOX = "rundev::/work/service::1"

    def _registry(self, child=None):
        rows = {self.SANDBOX: {"father": "client-1", "ip": "192.168.1.2"}}
        if child:
            rows["child"] = {"spec": _service(*child), "father": self.SANDBOX, "ip": "10.0.0.9"}
        registry = _Registry(rows)
        read = registry.load_service_from_disk

        def load(service_hash):
            if service_hash == f"svc-{self.SANDBOX}":
                raise ServiceNotInRegistry("a sandbox has no specification")
            return read(service_hash)

        registry.load_service_from_disk = load
        return registry

    def test_a_sandbox_gets_addresses_and_no_grant(self):
        registry = self._registry()
        for tag in KINDS:
            with self.subTest(tag=tag), \
                 patch.object(nets, "sc", registry), \
                 patch.object(nets, "load_service_from_disk", registry.load_service_from_disk), \
                 patch.object(nets, "resolve_network", return_value=[]) as resolve, \
                 patch.object(nets, "allow_all_egress") as everything, \
                 patch.object(nets, "grant_resolved_network") as grant:
                nets.resolve_network_for_peer(_net(tag), caller_ip="192.168.1.2")
                self.assertFalse(resolve.call_args.kwargs["ask_peers"])
                grant.assert_not_called()
                everything.assert_not_called()

    def test_a_child_of_a_sandbox_gets_no_grant(self):
        for tag in KINDS:
            with self.subTest(tag=tag):
                self.assertFalse(self.ask(self._registry([_net(tag)]), _net(tag)))


class HibernatedAncestorTests(_Base):
    """A hibernated ancestor limits as a running one."""

    def test_the_child_is_judged_by_its_specification(self):
        for tag in KINDS:
            for ancestor in ("parent", "grandparent"):
                for declares in (True, False):
                    with self.subTest(tag=tag, ancestor=ancestor, declares=declares):
                        net = [_net(tag)]
                        lists = {"parent": net, "grandparent": net}
                        lists[ancestor] = net if declares else []
                        registry = _family(net, lists["parent"], lists["grandparent"])
                        registry.instances[ancestor]["hibernated"] = True
                        self.assertEqual(self.ask(registry, _net(tag)), declares)
                        self.assertEqual(self.start(registry), int(declares))


if __name__ == "__main__":
    unittest.main()
