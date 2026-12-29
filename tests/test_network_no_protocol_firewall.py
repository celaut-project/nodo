"""A network with no ``protocol`` still gets a rule for its peers and host names (#933)."""
import unittest
from unittest.mock import patch

from tests import network_fixtures

try:
    from tests.config_bootstrap import load_example_config

    load_example_config()

    from tests.test_pow_networks import _load_networks_module

    nets = _load_networks_module()
    from src.utils import descriptor_file
    from src.virtualizers.microvm import firewall as microvm
    IMPORT_ERROR = None if nets is not None else RuntimeError("networks.py did not load")
except Exception as exc:  # pragma: no cover
    IMPORT_ERROR = exc
    nets = None


@unittest.skipIf(IMPORT_ERROR, f"Missing runtime dependencies: {IMPORT_ERROR}")
class NoProtocolTests(unittest.TestCase):
    def opened(self, instances):
        """What the firewall opens for ``instances``, in catalog form (the start of the
        guest) and with their references as on the wire. The two must be equal."""
        catalog = self.allowed(instances, lambda instance: None)
        wire = self.allowed(instances, lambda instance: descriptor_file.message_bibliography(
            [instance]))
        self.assertEqual(catalog, wire)
        return catalog

    def allowed(self, instances, bibliography_for):
        opened = []
        for instance in instances:
            with patch.object(microvm, "allow_connection", return_value=True) as allow:
                self.assertTrue(microvm.allow_connection_to_instance(
                    "guest", instance, bibliography=bibliography_for(instance)))
            opened += [(c.kwargs["ip"], c.kwargs["port"], c.kwargs["protocol"].value)
                       for c in allow.call_args_list]
        return opened

    def resolve(self, network, seeds=(), uris=(), suggested=()):
        with patch.object(nets, "_local_peers", return_value=[]), \
             patch.object(nets, "endpoint_addresses", return_value=list(seeds)), \
             patch.object(nets, "hidden_mode", return_value=False), \
             patch.object(nets, "_host_uris", return_value=list(uris)), \
             patch.object(nets, "_reachable", return_value=True), \
             patch("src.manager.network_discovery.ask_peers", return_value=list(suggested)):
            return nets.resolve_network(network)

    def test_a_host_name_gets_tcp_on_its_addresses_only(self):
        network = network_fixtures.network(tag="api.example.com")
        uris = [nets.celaut.Uri(ip="8.8.8.8", port=443)]
        self.assertEqual(self.opened(self.resolve(network, uris=uris)),
                         [("8.8.8.8", 443, "tcp")])

    def test_a_seed_and_an_address_of_a_peer_get_tcp(self):
        network = network_fixtures.network(tag="db")
        found = self.resolve(network, seeds=[("8.8.4.4", 5432)],
                             suggested=[("8.8.8.8", 31000, ())])
        self.assertEqual(self.opened(found),
                         [("8.8.4.4", 5432, "tcp"), ("8.8.8.8", 31000, "tcp")])

    def test_a_declared_protocol_is_not_changed(self):
        network = network_fixtures.network(tag="db")
        network.protocol.add(protocol=nets.layer_descriptor("udp"))
        found = self.resolve(network, seeds=[("8.8.4.4", 53)])
        self.assertEqual(self.opened(found), [("8.8.4.4", 53, "udp")])


if __name__ == "__main__":
    unittest.main()
