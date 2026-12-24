"""The index of the domains of the local instances: ``local_network_instances`` reads the
service of an instance again only when it declares the domain that is asked."""
import unittest
from unittest.mock import patch

from tests.test_local_network_instances import (
    IMPORT_ERROR, _Registry, _member, _network, _spec, _stored, nets,
)


def _declaring(tag, ip="10.0.0.1", **kwargs):
    spec = _spec(networks=[_network(tags=(tag,))], slots=[(5432, [])])
    return _member(spec, _stored((5432, [(ip, 1)])), **kwargs)


@unittest.skipIf(IMPORT_ERROR, f"Missing runtime dependencies: {IMPORT_ERROR}")
class MemberIndexTests(unittest.TestCase):

    def setUp(self):
        self.registry = _Registry({"a": _declaring("postgres"), "b": _declaring("redis")})
        self.reads = []

    def _members(self, tag):
        def load(service_hash):
            self.reads.append(service_hash)
            return self.registry.load_service_from_disk(service_hash)

        with patch.object(nets, "sc", self.registry), \
                patch.object(nets, "load_service_from_disk", load):
            return [i for i, _ in nets.local_network_instances(_network(tags=(tag,)))]

    def test_only_the_members_are_read_again(self):
        self.assertEqual(self._members("postgres"), ["a"])
        self.reads.clear()

        self.assertEqual(self._members("postgres"), ["a"])
        self.assertEqual(self.reads, ["svc-a"])
        self.reads.clear()

        self.assertEqual(self._members("redis"), ["b"])
        self.assertEqual(self.reads, ["svc-b"])

    def test_a_new_instance_is_found_and_a_dead_one_leaves(self):
        self._members("postgres")
        self.registry.instances["c"] = _declaring("postgres", ip="10.0.0.3")
        del self.registry.instances["b"]

        self.assertEqual(self._members("postgres"), ["a", "c"])
        self.assertNotIn("b", nets._member_domains[self.registry])

    def test_an_id_with_another_service_is_read_again(self):
        self._members("postgres")
        self.registry.instances["b"] = _declaring("postgres", ip="10.0.0.2")
        self.registry.get_service_id_by_container_id = \
            lambda id: f"new-{id}" if id == "b" else f"svc-{id}"
        with patch.object(self.registry, "load_service_from_disk",
                          lambda h: self.registry.instances[h[4:]]["spec"]):
            self.assertEqual(self._members("postgres"), ["a", "b"])

    def test_a_template_with_no_environment_gets_no_entry(self):
        spec = _spec(networks=[_network(tags=("redis",))], slots=[(5432, [])])
        self.registry.instances["b"] = _member(spec, _stored((5432, [("10.0.0.2", 1)])))
        with patch.object(nets.network_domain, "template_keys", return_value=["CLUSTER"]), \
                patch.object(nets, "substitute", side_effect=lambda value, envs: value):
            self._members("postgres")
            self.assertNotIn("b", nets._member_domains[self.registry])

            self.registry.instances["b"]["envs"] = '{"CLUSTER": "x"}'
            self._members("postgres")
            self.assertIn("b", nets._member_domains[self.registry])


if __name__ == "__main__":
    unittest.main()
