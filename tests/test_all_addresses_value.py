"""The value of the network all-addresses is empty; a reader refuses any other (#742)."""
import unittest

from tests import network_fixtures

IMPORT_ERROR = None
try:
    from src.utils import network_domain
    from src.utils import network_policy as np
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc


def _with_value(value: bytes):
    """A network of all the addresses made by hand, with ``value``."""
    network = network_fixtures.network("*")
    network.domain.value = value
    return network


@unittest.skipIf(IMPORT_ERROR is not None, f"imports unavailable: {IMPORT_ERROR}")
class AllAddressesValueTests(unittest.TestCase):

    def test_an_empty_value_is_all_the_addresses_and_runs(self):
        network = network_fixtures.network("*")
        self.assertEqual(bytes(network.domain.value), b"")
        self.assertTrue(network_domain.is_all_addresses(network))
        self.assertEqual(network_domain.name_of(network), "*")
        np.enforce_network_policy(networks=[network], policy=np.NetworkPolicy())

    def test_a_value_that_is_not_empty_is_refused(self):
        network = _with_value(b"host=example.com")
        self.assertEqual(network_domain.kind_of(network), network_domain.ALL_ADDRESSES)
        self.assertFalse(network_domain.is_all_addresses(network))
        self.assertIsNone(network_domain.name_of(network))
        with self.assertRaises(np.NetworkPolicyRejection):
            np.enforce_network_policy(networks=[network], policy=np.NetworkPolicy())

    def test_the_packer_still_refuses_a_value_for_the_star(self):
        with self.assertRaises(ValueError):
            network_domain.from_service_json("*", b"host=example.com")


if __name__ == "__main__":
    unittest.main()
