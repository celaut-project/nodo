"""A local instance cannot start a child with more network than it has.

The node of the father refuses the ``StartService``, before any charge, build or
delegation. It identifies the father by the address of the call. A caller that is not a
local instance is not checked.
"""
import contextlib
import unittest
from unittest.mock import patch

from tests.config_bootstrap import load_example_config

load_example_config()

from protos import celaut_pb2 as celaut
from src.gateway.launcher import launch_service as ls
from src.manager import networks as nets
from src.utils.registry_errors import ServiceNotInRegistry, ServiceSpecUnavailable
from tests.test_local_network_instances import _Registry
from tests.test_network_ancestors_alive import _net, _service
from tests.test_network_resolution_templates import _config

FATHER = "10.0.0.5"
SANDBOX = "rundev::/work/service::1"


class _Reached(Exception):
    """The start passed the check, and goes on to its price."""


def _registry(*father_networks, envs=None, spec=None, grandfather=None):
    rows = {"father": {"spec": spec if spec is not None else _service(*father_networks),
                       "father": "client-1", "ip": FATHER, "envs": envs}}
    if grandfather is not None:
        rows["grandfather"] = {"spec": _service(*grandfather), "father": "client-1"}
        rows["father"]["father"] = "grandfather"
    return _Registry(rows)


class _Base(unittest.TestCase):
    def start(self, registry, networks, client_id=None, caller_ip=FATHER, env=None):
        """None if the start goes on. If not, the message of the refusal."""
        with patch.object(nets, "sc", registry), \
             patch.object(ls, "sc", registry), \
             patch.object(nets, "load_service_from_disk", registry.load_service_from_disk), \
             patch.object(ls, "RecursionGuard",
                          side_effect=lambda **_: contextlib.nullcontext("token")), \
             patch.object(ls.activity_window, "is_open", return_value=True), \
             patch.object(ls, "_held_price", side_effect=_Reached) as price:
            try:
                ls.launch_service(
                    service=_service(*networks), metadata=None, father_ip=caller_ip,
                    father_id=client_id, service_id="child",
                    configuration=_config(**(env or {})))
            except _Reached:
                return None
            except Exception as e:
                price.assert_not_called()
                return str(e)
        self.fail("launch_service did not stop at the price")


class RefusalTests(_Base):
    def test_a_network_that_the_father_does_not_have_is_refused_by_name(self):
        for client_id in (None, "client-1"):
            with self.subTest(client_id=client_id):
                error = self.start(_registry(_net("db")), [_net("db"), _net("cache")],
                                   client_id=client_id)
                self.assertIn("cache", error)

    def test_a_father_with_no_network_refuses_a_child_with_one(self):
        self.assertIn("db", self.start(_registry(), [_net("db")]))

    def test_the_child_cannot_drop_a_key_of_the_father(self):
        self.assertIsNotNone(
            self.start(_registry(_net("db", cluster="a")), [_net("db")]))

    def test_a_child_with_all_addresses_needs_a_father_with_all_addresses(self):
        self.assertIsNotNone(self.start(_registry(_net("db")), [_net("*")]))

    def test_each_ancestor_has_to_declare_the_network(self):
        registry = _registry(_net("db"), grandfather=[])
        self.assertIsNotNone(self.start(registry, [_net("db")]))

    def test_a_father_that_cannot_be_read_refuses_a_child_with_a_network(self):
        for failure in (ServiceSpecUnavailable("locked"), ServiceNotInRegistry("gone")):
            with self.subTest(failure=type(failure).__name__):
                self.assertIn("db", self.start(_registry(spec=failure), [_net("db")]))
                self.assertIsNone(self.start(_registry(spec=failure), []))

    def test_a_child_of_a_sandbox_with_no_client_is_refused(self):
        registry = _Registry({SANDBOX: {"spec": ServiceNotInRegistry("none"),
                                        "father": "client-1", "ip": FATHER}})
        self.assertIsNotNone(self.start(registry, [_net("db")]))


class OpenKeyTests(_Base):
    """A fixed key or port of an ancestor does not cover an open one of the child."""

    def test_an_open_key_that_the_start_fills_with_the_fixed_value(self):
        for env in ({"C": b"a"}, {}):
            with self.subTest(env=env):
                self.assertIsNotNone(self.start(
                    _registry(_net("db", cluster="a")), [_net("db", cluster="${C}")], env=env))

    def test_an_open_port_under_a_host_with_no_port(self):
        for env in ({}, {"P": b"443"}):
            with self.subTest(env=env):
                self.assertIsNotNone(self.start(
                    _registry(_net("example.com")), [_net("example.com", port="${P}")], env=env))

    def test_an_open_port_under_a_grandparent_with_no_port(self):
        registry = _registry(_net("example.com", port="${P}"),
                             grandfather=[_net("example.com")])
        self.assertIsNotNone(self.start(registry, [_net("example.com", port="${P}")]))


class AllowedTests(_Base):
    def test_the_same_network_or_a_part_of_it(self):
        registry = _registry(_net("db"), _net("cache"))
        for networks in ([], [_net("db")], [_net("db"), _net("cache")],
                         [_net("db", cluster="a")]):
            with self.subTest(networks=len(networks)):
                self.assertIsNone(self.start(registry, networks))

    def test_all_addresses_covers_each_network(self):
        for tag in ("db", "example.com", "pow:ergo", "*"):
            with self.subTest(tag=tag):
                self.assertIsNone(self.start(_registry(_net("*")), [_net(tag)]))

    def test_a_filled_template_of_the_father_covers_the_same_literal_only(self):
        registry = _registry(_net("db", cluster="${CLUSTER}"), envs='{"CLUSTER": "a"}')
        self.assertIsNone(self.start(registry, [_net("db", cluster="a")]))
        self.assertIsNotNone(self.start(registry, [_net("db", cluster="b")]))
        self.assertIsNotNone(self.start(registry, [_net("db", cluster="${C}")], env={"C": b"a"}))

    def test_the_open_declaration_of_the_father_is_allowed(self):
        """The declarations are equal: the value of the launch of the child is free."""
        registry = _registry(_net("db", cluster="${CLUSTER}"), envs='{"CLUSTER": "a"}')
        self.assertIsNone(self.start(registry, [_net("db", cluster="${CLUSTER}")],
                                     env={"CLUSTER": b"b"}))
        self.assertIsNone(self.start(_registry(_net("example.com", port="${P}")),
                                     [_net("example.com", port="${P}")]))

    def test_an_external_caller_is_not_checked(self):
        self.assertIsNone(self.start(_registry(), [_net("db")], client_id="client-9",
                                     caller_ip="203.0.113.7"))
        self.assertIsNone(self.start(_registry(), [_net("db")], client_id="client-9",
                                     caller_ip=None))

    def test_a_client_of_this_host_is_not_the_sandbox(self):
        registry = _Registry({SANDBOX: {"spec": ServiceNotInRegistry("none"),
                                        "father": "client-1", "ip": FATHER}})
        self.assertIsNone(self.start(registry, [_net("db")], client_id="client-9"))


class ResolveNetworkTests(unittest.TestCase):
    def test_a_declaration_of_all_addresses_covers_each_request(self):
        declared = _service(_net("*")).network
        bibliography = _service(_net("*")).bibliography
        self.assertIsNone(nets.request_fits_declaration(declared[0], _net("db"), bibliography))
        self.assertIsNotNone(nets.request_fits_declaration(_net("db"), _net("*")))


if __name__ == "__main__":
    unittest.main()
