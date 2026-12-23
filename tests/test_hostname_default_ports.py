"""A host name with no ``port`` has the ports 80 and 443, and nobody can add another.

The limit holds for each place that compares a host name with a declared or granted one:
the ancestor rule (``network_domain.grants``), the launch of a descendant, and
``Gateway.ResolveNetwork``. A ``port=${VAR}`` that the author left open stays open.
"""
from tests import network_fixtures
from tests.bibliography_helper import with_bibliography
import unittest
from unittest.mock import patch

from tests.config_bootstrap import load_example_config

load_example_config()

from protos import celaut_pb2 as celaut
from src.manager import networks as nets
from src.utils import network_domain
from src.virtualizers.microvm import rootfs
from tests.test_local_network_instances import _Registry
from tests.test_network_resolution_templates import _config

HOST = "api.example.com"


def _host(port=None, host=HOST):
    formal = b"" if port is None else f"port={port}".encode()
    return network_fixtures.network(host, formal=formal)


def _service(*networks):
    spec = celaut.Service()
    for network in networks:
        spec.network.add().CopyFrom(network)
    with_bibliography(spec)
    return spec


class GrantsTests(unittest.TestCase):
    def test_a_parent_with_no_port_grants_only_80_and_443(self):
        for child in (None, "80", "443", "${PORT}"):
            self.assertTrue(network_domain.grants(_host(), _host(child)), child)
        for child in ("22", "8443", "0", "080"):
            self.assertFalse(network_domain.grants(_host(), _host(child)), child)

    def test_the_port_that_a_template_gets_is_checked(self):
        child = _host("${PORT}")
        self.assertTrue(network_domain.grants(_host(), child, port="443"))
        self.assertFalse(network_domain.grants(_host(), child, port="22"))

    def test_a_parent_with_a_port_or_an_open_port_is_as_before(self):
        self.assertTrue(network_domain.grants(_host("22"), _host("22")))
        self.assertFalse(network_domain.grants(_host("22"), _host("80")))
        self.assertFalse(network_domain.grants(_host("22"), _host()))
        self.assertTrue(network_domain.grants(_host("${P}"), _host("${P}"), port="22"))

    def test_another_kind_is_as_before(self):
        parent = network_fixtures.network("db")
        child = network_fixtures.network("db", formal=b"port=22")
        self.assertTrue(network_domain.grants(parent, child))


class RequestTests(unittest.TestCase):
    def test_a_request_cannot_add_another_port(self):
        self.assertIn("80 and 443", nets.request_fits_declaration(_host(), _host("22")))
        for port in (None, "80", "443"):
            self.assertIsNone(nets.request_fits_declaration(_host(), _host(port)), port)

    def test_an_open_port_stays_open(self):
        self.assertIsNone(nets.request_fits_declaration(_host("${PORT}"), _host("22")))

    def test_the_resolver_and_the_rule_read_the_same_port(self):
        network = _host()
        network.domain.value = b" port=22\nhost=" + HOST.encode()
        self.assertEqual(nets.hostname_ports(network), [80, 443])


class DescendantTests(unittest.TestCase):
    """``father`` declares the host with no port. ``child`` is its instance."""

    def _registry(self, child, father=None):
        registry = _Registry({
            "father": {"spec": _service(father or _host()), "ip": "10.0.0.8"},
            "child": {"spec": _service(child), "ip": "10.0.0.9"},
        })
        registry.internal_instance_exists = lambda id: id in registry.instances
        registry.get_internal_father_id = lambda id: "father" if id == "child" else ""
        return registry

    def _resolve(self, child, requested, father=None):
        registry = self._registry(child, father)
        with patch.object(nets, "sc", registry), \
             patch.object(nets, "load_service_from_disk", registry.load_service_from_disk), \
             patch.object(nets, "resolve_network", return_value=[]) as resolve, \
             patch.object(nets, "grant_resolved_network"):
            nets.resolve_network_for_peer(requested, caller_ip="10.0.0.9")
        return resolve

    def test_a_request_cannot_give_a_descendant_another_port(self):
        for declared in ("22", "${PORT}"):
            with self.assertRaises(nets.NetworkRequestRejected, msg=declared):
                self._resolve(_host(declared), _host("22"))

    def test_a_descendant_can_ask_for_443_and_for_no_port(self):
        self._resolve(_host("${PORT}"), _host("443")).assert_called_once()
        self._resolve(_host(), _host()).assert_called_once()

    def test_a_descendant_keeps_a_port_that_the_father_left_open(self):
        self._resolve(_host("${PORT}"), _host("22"), father=_host("${PORT}")) \
            .assert_called_once()

    def _launch(self, child, **env):
        registry = self._registry(child)
        with patch.object(nets, "sc", registry), \
             patch.object(rootfs, "sc", registry), \
             patch.object(nets, "load_service_from_disk", registry.load_service_from_disk), \
             patch.object(rootfs, "resolve_network", return_value=[]) as resolve:
            rootfs.build_network_resolution(
                service=registry.instances["child"]["spec"], father_id="father",
                config=_config(**env))
        return [nets.hostname_ports(call.args[0]) for call in resolve.call_args_list]

    def test_the_launch_drops_another_port(self):
        self.assertEqual(self._launch(_host("22")), [])
        self.assertEqual(self._launch(_host("${PORT}"), PORT=b"22"), [])

    def test_the_launch_keeps_443(self):
        self.assertEqual(self._launch(_host("443")), [[443]])
        self.assertEqual(self._launch(_host("${PORT}"), PORT=b"443"), [[443]])


if __name__ == "__main__":
    unittest.main()
