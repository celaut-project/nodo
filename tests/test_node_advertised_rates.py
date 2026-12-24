"""Tests for the prices a node advertises to its peers.

The rates ride in ``Peer.rates`` -- node-wide, not per-address, since
they do not depend on which of a node's addresses you reach it through. A receiving
peer stores the whole message verbatim in ``peer.advertisement``
(``manager.add_peer_instance``) and ``submit_to_ledger`` republishes it for the
reputation JSON. So the test that matters is the round trip: the rates have to
survive being serialized and parsed back the way those two paths do it, or the whole
mechanism is decoration.

Every rate is in MU. What an MU is worth travels alongside them as
`ContractRate.mu_per_unit`, which is what makes a rate actionable to the peer reading
it. The model this replaced advertised an undefined "gas", for which nothing anywhere
declared a rate.
"""

import json
import unittest
from unittest.mock import patch

IMPORT_ERROR = None
try:

    from protos import celaut_pb2 as celaut
    from src.utils import descriptor_file, keyvalue, rates
    from tests.layers_for_tests import layer
    from src.utils.config import ConfigManager
    from src.utils.cost_functions import general_cost_functions as rates_module
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc
    celaut = None  # type: ignore[assignment]
    rates_module = None  # type: ignore[assignment]
    ConfigManager = None  # type: ignore[assignment]


def _config(**overrides):
    """Override only the pricing keys; ConfigManager is a shared singleton."""
    values = {
        "pricing.RAM_MU_PER_GIB_HOUR": 1_000_000,
        "pricing.CPU_MU_PER_VCPU_HOUR": 4_000_000,
        "pricing.DISK_MU_PER_GIB_HOUR": 100_000,
        "pricing.NET_MU_PER_GIB": 2_000_000,
        "pricing.BUILD_MU": 10_000_000,
        "pricing.TUNNEL_OPEN_MU": 10_000,
        "pricing.MODIFY_RESOURCES_MU": 10_000,
        "pricing.SCARCITY_MAX_MULTIPLIER": 10,
        "pricing.SCARCITY_CURVE": 1.0,
    }
    values.update(overrides)
    # Patch the singleton itself: pricing resolves ConfigManager() per call, so a
    # module-level reference would be the wrong object depending on import order.
    manager = ConfigManager()
    real_get = manager.get

    def get(key, default=None):
        return values[key] if key in values else real_get(key, default)

    return patch.object(manager, "get", side_effect=get)


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class NodeAdvertisedRatesTests(unittest.TestCase):
    def test_every_priced_resource_is_advertised_separately(self):
        with _config():
            advertised = rates_module.node_advertised_rates()

        self.assertEqual(
            advertised,
            {
                # 1e6 MU per GiB-hour / 3600s.
                "ram_mu_per_gib_second": 277,
                "cpu_mu_per_vcpu_second": 1111,
                "disk_mu_per_gib_second": 27,
                "net_mu_per_gib": 2_000_000,
                "build_mu": 10_000_000,
                "tunnel_open_mu": 10_000,
                "modify_resources_mu": 10_000,
                "statement_query_mu": 100,
                "statement_row_mu": 1,
                "scarcity_max_multiplier": 10,
            },
        )

    def test_resources_are_priced_independently(self):
        """A node short on memory can charge for it without touching disk.

        This is the property the single `EXECUTION_COST` scalar could not express.
        """
        with _config(**{"pricing.RAM_MU_PER_GIB_HOUR": 100_000_000}):
            advertised = rates_module.node_advertised_rates()

        self.assertEqual(advertised["ram_mu_per_gib_second"], 27_777)
        self.assertEqual(advertised["disk_mu_per_gib_second"], 27)

    def test_a_zero_price_is_omitted_rather_than_advertised_as_free(self):
        with _config(**{"pricing.TUNNEL_OPEN_MU": 0}):
            advertised = rates_module.node_advertised_rates()

        self.assertNotIn("tunnel_open_mu", advertised)
        self.assertIn("net_mu_per_gib", advertised)

    def test_a_malformed_price_is_rejected_not_silently_zeroed(self):
        """Reading a broken price as 0 would give the node's resources away."""
        with _config(**{"pricing.RAM_MU_PER_GIB_HOUR": "cheap"}):
            with self.assertRaises(ValueError):
                rates_module.node_advertised_rates()

    def test_rates_below_one_mu_per_second_are_omitted(self):
        """An integer per-second rate cannot express a fraction; 0 would read as free."""
        with _config(**{"pricing.DISK_MU_PER_GIB_HOUR": 1}):
            advertised = rates_module.node_advertised_rates()

        self.assertNotIn("disk_mu_per_gib_second", advertised)
        self.assertIn("ram_mu_per_gib_second", advertised)

    def test_every_one_off_charge_is_advertised(self):
        """A charge a peer cannot discover any other way belongs in this map.

        `modify_resources_mu` was the only one-off price left out of it while
        `Gateway.ModifyServiceSystemResources` charged it, so a peer could be billed for
        a resize at a price it had no way to read beforehand.
        """
        with _config():
            advertised = rates_module.node_advertised_rates()

        for rate in (
            rates_module.RATE_BUILD,
            rates_module.RATE_TUNNEL_OPEN,
            rates_module.RATE_MODIFY_RESOURCES,
        ):
            self.assertIn(rate, advertised)

    def test_the_scarcity_ceiling_is_advertised_with_the_base_prices(self):
        """A base price alone does not bound what a peer may be charged."""
        with _config(**{"pricing.SCARCITY_MAX_MULTIPLIER": 4}):
            advertised = rates_module.node_advertised_rates()

        self.assertEqual(advertised["scarcity_max_multiplier"], 4)


# The name of each advertised rate, as the price descriptor that a Peer carries
# (contract/descriptors/prices/node/), and the seconds of the base of that descriptor:
# the time prices are for 3600 seconds, node_advertised_rates gives them for one second.
# scarcity_max_multiplier has no price descriptor, so a Peer does not carry it.
_PRICE_DESCRIPTORS = {
    "ram_mu_per_gib_second": ("memory-time", 3600),
    "cpu_mu_per_vcpu_second": ("cpu-time", 3600),
    "disk_mu_per_gib_second": ("disk-time", 3600),
    "net_mu_per_gib": ("network-bytes", 1),
    "build_mu": ("build", 1),
    "tunnel_open_mu": ("tunnel-open", 1),
    "modify_resources_mu": ("modify-resources", 1),
    "statement_query_mu": ("statement-query", 1),
    "statement_row_mu": ("statement-row", 1),
}


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class AdvertisedRatesSurviveTheWireTests(unittest.TestCase):
    """The rates must survive the two paths a peer's advertisement goes through.

    They are node-wide, so they live on ``Peer`` itself rather than on any one
    address: ``add_peer_instance`` stores the whole serialized ``Peer`` in
    ``peer.advertisement``, and ``peers.py`` / ``submit_to_ledger`` read it back.
    """

    def _peer_with_rates(self) -> "celaut.Peer":
        peer = celaut.Peer()
        uri = peer.uri.add(ip="1.2.3.4", port=8090)
        # The transport is the root of the tree of the address.
        uri.protocol.append(layer("tcp"))
        with _config():
            advertised = rates_module.node_advertised_rates()
        for old_name, (name, seconds) in _PRICE_DESCRIPTORS.items():
            peer.rates.append(rates.rate(name, str(advertised[old_name] * seconds)))
        rates.sort_rates(peer.rates)
        return peer

    def test_rates_survive_the_advertisement_round_trip(self):
        """add_peer_instance stores the Peer bytes; peers.py parses them back."""
        stored = self._peer_with_rates().SerializeToString()

        parsed = celaut.Peer()
        parsed.ParseFromString(stored)

        self.assertEqual(
            {name: amount.n for name, amount in rates.rates_by_name(parsed.rates).items()},
            {
                "memory-time": str(277 * 3600),
                "cpu-time": str(1111 * 3600),
                "disk-time": str(27 * 3600),
                "network-bytes": "2000000",
                "build": "10000000",
                "tunnel-open": "10000",
                "modify-resources": "10000",
                "statement-query": "100",
                "statement-row": "1",
            },
        )
        # The addresses are untouched by carrying rates alongside them.
        self.assertEqual(parsed.uri[0].port, 8090)
        self.assertEqual([descriptor_file.label(node.protocol) for node in parsed.uri[0].protocol],
                         ["tcp"])

    def test_rates_reach_the_reputation_json(self):
        """submit_to_ledger republishes the stored Peer and JSON-encodes it."""
        parsed = celaut.Peer()
        parsed.ParseFromString(self._peer_with_rates().SerializeToString())

        published = keyvalue.message_to_json(parsed)

        # A descriptor has no name. The JSON holds each rate: its amount and its parts.
        written = json.loads(published)["rates"]
        self.assertEqual([entry["value"]["n"] for entry in written],
                         [rate.value.n for rate in parsed.rates])
        self.assertTrue(written and all(entry["descriptor"]["parts"] for entry in written))


if __name__ == "__main__":
    unittest.main()
