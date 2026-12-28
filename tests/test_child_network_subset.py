"""A local instance cannot start a child with more network than it has.

The node of the father refuses the ``StartService``, before any charge, build or
delegation. It identifies the father by the address of the call. A caller that is not a
local instance is not checked.
"""
import contextlib
import json
import unittest
from unittest.mock import patch

from tests.config_bootstrap import load_example_config

load_example_config()

from protos import celaut_pb2 as celaut
from src.gateway.launcher import launch_service as ls
from src.gateway.launcher.local_execution.local_execution import _serialize_envs
from src.manager import networks as nets
from src.manager import shares as ms
from src.virtualizers.microvm import rootfs
from tests import network_fixtures
from src.utils.registry_errors import ServiceNotInRegistry, ServiceSpecUnavailable
from tests.test_local_network_instances import _Registry
from tests.test_network_ancestors_alive import _net, _service
from tests.test_network_resolution_templates import _config
from tests.test_network_shares import _member

FATHER = "10.0.0.5"
SANDBOX = "rundev::/work/service::1"


class _Reached(Exception):
    """The start passed the check, and goes on to its price."""


def _spoken(tag, *protocols, **pairs):
    """A network whose peers speak ``protocols``."""
    formal = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items())).encode()
    return network_fixtures.network(tag, formal=formal, protocol_stack=protocols)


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
             patch.object(nets, "load_service_outline", registry.load_service_from_disk), \
             patch.object(ls, "RecursionGuard",
                          side_effect=lambda **_: contextlib.nullcontext("token")), \
             patch.object(ls.activity_window, "is_open", return_value=True), \
             patch.object(ls, "local_execution") as local, \
             patch.object(ls, "delegate_execution") as delegated, \
             patch.object(ls, "_held_price", side_effect=_Reached) as price:
            try:
                ls.launch_service(
                    service=_service(*networks), metadata=None, father_ip=caller_ip,
                    father_id=client_id, service_id="child",
                    configuration=_config(**(env or {})))
            except _Reached:
                return None
            except Exception as e:
                # No path starts the child: not on this node and not on a peer.
                price.assert_not_called()
                local.assert_not_called()
                delegated.assert_not_called()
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

    def test_a_filled_template_of_the_father_grants_only_that_variable(self):
        registry = _registry(_net("db", cluster="${CLUSTER}"), envs='{"CLUSTER": "a"}')
        same = [_net("db", cluster="${CLUSTER}")]
        self.assertIsNone(self.start(registry, same, env={"CLUSTER": b"a"}))
        # A literal does not use the variable, also with the same value.
        for cluster in ("a", "b"):
            with self.subTest(cluster=cluster):
                self.assertIsNotNone(self.start(registry, [_net("db", cluster=cluster)]))
        # Another variable, and the same variable with no value or at no key.
        self.assertIsNotNone(self.start(registry, [_net("db", cluster="${C}")], env={"C": b"a"}))
        self.assertIsNotNone(self.start(registry, same))
        self.assertIsNotNone(self.start(registry, [_net("db")], env={"CLUSTER": b"a"}))

    def test_a_declaration_with_no_variable_gives_each_value(self):
        for father in ([_net("db")],
                       [_net("db", cluster="${CLUSTER}"), _net("db")]):
            registry = _registry(*father, envs='{"CLUSTER": "a"}')
            for child, env in ((_net("db", cluster="b"), {}),
                               (_net("db", cluster="${C}"), {}),
                               (_net("db", cluster="${CLUSTER}"), {"CLUSTER": b"b"}),
                               (_net("db", cluster="${CLUSTER}"), {})):
                with self.subTest(father=len(father), env=env):
                    self.assertIsNone(self.start(registry, [child], env=env))

    def test_the_open_declaration_of_the_father_is_allowed(self):
        """The declarations are equal: the child gives the same value."""
        registry = _registry(_net("db", cluster="${CLUSTER}"), envs='{"CLUSTER": "a"}')
        self.assertIsNone(self.start(
            registry, [_net("db", cluster="${CLUSTER}")], env={"CLUSTER": b"a"}))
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


class ProtocolTests(_Base):
    """The child asks for at least the layers that the father asks for."""

    def test_a_child_cannot_drop_or_change_the_protocol(self):
        registry = _registry(_spoken("db", "p"))
        for network in (_net("db"), _spoken("db", "q")):
            with self.subTest(network=network):
                self.assertIn("db", self.start(registry, [network]))

    def test_the_same_protocol_or_a_narrower_one_is_allowed(self):
        for father, child in ((_spoken("db", "p"), _spoken("db", "p")),
                              (_spoken("db", "p"), _spoken("db", "p", "q")),
                              (_net("db"), _spoken("db", "p")),
                              (_net("*"), _spoken("db", "p"))):
            with self.subTest(child=child):
                self.assertIsNone(self.start(_registry(father), [child]))

    def test_one_declaration_of_the_father_grants_the_domain_and_the_protocol(self):
        registry = _registry(_spoken("db", "p"), _spoken("cache", "q"))
        self.assertIsNotNone(self.start(registry, [_spoken("db", "q")]))

    def test_each_ancestor_limits_the_protocol(self):
        registry = _registry(_net("db"), grandfather=[_spoken("db", "p")])
        self.assertIsNotNone(self.start(registry, [_net("db")]))


class OtherValueTests(_Base):
    """A ``${VAR}`` that an ancestor filled has one value for its descendants."""

    CHILD = staticmethod(lambda: _net("db", cluster="${CLUSTER}"))

    def family(self, father_envs='{"CLUSTER": "a"}', **kwargs):
        return _registry(self.CHILD(), envs=father_envs, **kwargs)

    def test_another_value_is_refused_without_the_values_in_the_message(self):
        for client_id in (None, "client-1"):
            with self.subTest(client_id=client_id):
                error = self.start(self.family(), [self.CHILD()], client_id=client_id,
                                   env={"CLUSTER": b"zzz"})
                self.assertIn("${CLUSTER}", error)
                self.assertNotIn("zzz", error)

    def test_the_value_of_a_grandfather_holds_through_a_father_that_gave_none(self):
        registry = self.family(father_envs=None, grandfather=[self.CHILD()])
        registry.instances["grandfather"]["envs"] = '{"CLUSTER": "a"}'
        self.assertIsNotNone(self.start(registry, [self.CHILD()], env={"CLUSTER": b"b"}))
        self.assertIsNone(self.start(registry, [self.CHILD()], env={"CLUSTER": b"a"}))

    def test_a_variable_that_the_father_left_open_limits_nothing(self):
        self.assertIsNone(self.start(self.family(father_envs=None), [self.CHILD()],
                                     env={"CLUSTER": b"b"}))

    def test_a_record_that_cannot_be_read_refuses(self):
        self.assertIsNotNone(self.start(self.family(father_envs="{"), [self.CHILD()],
                                        env={"CLUSTER": b"a"}))

    def test_the_launch_on_this_node_refuses_another_value(self):
        registry = self.family()
        with patch.object(nets, "sc", registry), \
             patch.object(nets, "load_service_outline", registry.load_service_from_disk), \
             patch.object(rootfs, "resolve_network", return_value=[]):
            with self.assertRaises(nets.NetworkAuthorizationError):
                rootfs.build_network_resolution(
                    service=_service(self.CHILD()), father_id="father",
                    config=_config(CLUSTER=b"b"))


class ResolveByAChildTests(unittest.TestCase):
    """``ResolveNetwork`` of a child that its father started."""

    def ask(self, father, child, requested, father_envs=None, child_envs=None):
        """``father`` and ``child`` are one network or a list of them."""
        father = father if isinstance(father, list) else [father]
        child = child if isinstance(child, list) else [child]
        registry = _Registry({
            "father": {"spec": _service(*father), "father": "client-1", "envs": father_envs},
            "child": {"spec": _service(*child), "father": "father", "ip": "10.0.0.9",
                      "envs": child_envs},
        })
        with patch.object(nets, "sc", registry), \
             patch.object(nets, "load_service_outline", registry.load_service_from_disk), \
             patch.object(nets, "resolve_network", return_value=[]), \
             patch.object(nets, "grant_resolved_network") as grant:
            try:
                nets.resolve_network_for_peer(requested, caller_ip="10.0.0.9")
            except nets.NetworkRequestRejected:
                grant.assert_not_called()
                return False
        return True

    def test_the_request_cannot_give_a_variable_another_value(self):
        declared = _net("db", cluster="${CLUSTER}")
        envs = '{"CLUSTER": "a"}'
        self.assertTrue(self.ask(declared, declared, _net("db", cluster="a"), envs))
        self.assertFalse(self.ask(declared, declared, _net("db", cluster="b"), envs))
        self.assertTrue(self.ask(declared, declared, _net("db", cluster="b")))

    def test_the_protocol_of_the_request_does_not_pass_the_ancestor(self):
        father = _spoken("db", "p")
        self.assertFalse(self.ask(father, _net("db"), _spoken("db", "p")))
        self.assertTrue(self.ask(father, _spoken("db", "p"), _net("db")))


class OwnValueTests(unittest.TestCase):
    """``ResolveNetwork`` of an instance that a client started, so no ancestor limits it."""

    def ask(self, declared, requested, envs=None):
        registry = _Registry({"i": {"spec": _service(*declared), "father": "client-1",
                                    "ip": "10.0.0.9", "envs": envs}})
        with patch.object(nets, "sc", registry), \
             patch.object(nets, "load_service_outline", registry.load_service_from_disk), \
             patch.object(nets, "resolve_network", return_value=[]), \
             patch.object(nets, "grant_resolved_network") as grant:
            try:
                nets.resolve_network_for_peer(requested, caller_ip="10.0.0.9")
            except nets.NetworkRequestRejected:
                grant.assert_not_called()
                return False
        return True

    def test_an_instance_cannot_ask_for_another_value_than_its_own(self):
        declared = [_net("db", cluster="${C}")]
        envs = '{"C": "a"}'
        self.assertTrue(self.ask(declared, _net("db", cluster="a"), envs))
        self.assertTrue(self.ask(declared, _net("db", cluster="a", shard="1"), envs))
        self.assertFalse(self.ask(declared, _net("db", cluster="b"), envs))
        self.assertFalse(self.ask(declared, _net("db"), envs))

    def test_a_variable_with_no_value_stays_open(self):
        self.assertTrue(self.ask([_net("db", cluster="${C}")], _net("db", cluster="b")))

    def test_a_declaration_with_no_variable_gives_each_value(self):
        declared = [_net("db", cluster="${C}"), _net("db")]
        self.assertTrue(self.ask(declared, _net("db", cluster="b"), '{"C": "a"}'))

    def test_a_secret_is_compared_with_its_digest(self):
        declared = [_net("db", cluster="${CLUSTER_SECRET}")]
        envs = _serialize_envs(_config(CLUSTER_SECRET=b"hunter2"), _service(*declared))
        self.assertTrue(self.ask(declared, _net("db", cluster="hunter2"), envs))
        for value in ("other", "<redacted>"):
            with self.subTest(value=value):
                self.assertFalse(self.ask(declared, _net("db", cluster=value), envs))

    def test_a_record_that_cannot_be_read_refuses(self):
        self.assertFalse(self.ask([_net("db", cluster="${C}")], _net("db", cluster="a"), "{"))


class SeveralDeclarationsTests(ResolveByAChildTests):
    def test_each_declaration_takes_its_own_value(self):
        nets_ = [_net("db", cluster="${PRIMARY}"), _net("db", cluster="${REPLICA}")]
        envs = '{"PRIMARY": "a", "REPLICA": "b"}'
        for cluster, granted in (("a", True), ("b", True), ("c", False)):
            with self.subTest(cluster=cluster):
                self.assertEqual(
                    self.ask(nets_, nets_, _net("db", cluster=cluster), envs), granted)

    def test_a_fixed_declaration_beside_a_template(self):
        nets_ = [_net("db", cluster="${CLUSTER}"), _net("db", cluster="b")]
        self.assertTrue(self.ask(nets_, nets_, _net("db", cluster="b"), '{"CLUSTER": "a"}'))


class LeftOutKeyTests(ResolveByAChildTests):
    def test_a_request_cannot_leave_out_a_key_that_the_father_filled(self):
        for declared, requested, envs in (
                (_net("db", cluster="${C}"), _net("db"), '{"C": "a"}'),
                (_net("example.com", port="${P}"), _net("example.com"), '{"P": "5432"}')):
            with self.subTest(requested=requested):
                self.assertFalse(self.ask(declared, declared, requested, envs))
                self.assertTrue(self.ask(declared, declared, requested))

    def test_one_variable_at_two_keys(self):
        declared = _net("db", cluster="${C}", shard="${C}")
        envs = '{"C": "a"}'
        self.assertTrue(self.ask(declared, declared, _net("db", cluster="a", shard="a"), envs))
        for pairs in ({"cluster": "b", "shard": "a"}, {"cluster": "a", "shard": "b"}):
            with self.subTest(pairs=pairs):
                self.assertFalse(self.ask(declared, declared, _net("db", **pairs), envs))


class SecretVariableTests(ResolveByAChildTests):
    """A secret name has a digest in the record, never its value."""

    DECLARED = staticmethod(lambda: _net("db", cluster="${CLUSTER_SECRET}"))

    def record(self, value):
        return _serialize_envs(_config(CLUSTER_SECRET=value), _service(self.DECLARED()))

    def start_with(self, envs, value):
        return _Base.start(self, _registry(self.DECLARED(), envs=envs),
                           [self.DECLARED()], env={"CLUSTER_SECRET": value})

    def test_the_record_has_no_plain_secret(self):
        self.assertNotIn("hunter2", self.record(b"hunter2"))
        self.assertNotIn("<redacted>", self.record(b"hunter2"))
        # No network of the service uses the name: the marker, as before.
        self.assertIn("<redacted>",
                      _serialize_envs(_config(CLUSTER_SECRET=b"x"), _service(_net("db"))))

    def test_the_same_value_passes_and_another_one_or_the_marker_does_not(self):
        envs = self.record(b"hunter2")
        self.assertIsNone(self.start_with(envs, b"hunter2"))
        for value in (b"other", b"<redacted>", json.loads(envs)["CLUSTER_SECRET"].encode()):
            with self.subTest(value=value):
                self.assertIsNotNone(self.start_with(envs, value))
        declared = self.DECLARED()
        for cluster, granted in (("hunter2", True), ("other", False), ("<redacted>", False)):
            with self.subTest(cluster=cluster):
                self.assertEqual(self.ask(declared, declared, _net("db", cluster=cluster), envs),
                                 granted)

    def test_a_record_with_only_the_marker_accepts_no_value(self):
        envs = '{"CLUSTER_SECRET": "<redacted>"}'
        for value in (b"hunter2", b"<redacted>"):
            with self.subTest(value=value):
                self.assertIsNotNone(self.start_with(envs, value))

    def test_the_marker_and_the_digest_fill_no_declaration(self):
        for envs in ('{"CLUSTER_SECRET": "<redacted>"}', self.record(b"hunter2")):
            literal = _net("db", cluster=json.loads(envs)["CLUSTER_SECRET"])
            with self.subTest(envs=envs):
                self.assertIsNotNone(_Base.start(
                    self, _registry(self.DECLARED(), envs=envs), [literal]))


class AllAddressesShareTests(unittest.TestCase):
    def test_a_child_of_all_addresses_shares_the_disk_of_its_network(self):
        registry = _registry(_net("*"))
        service = _member(networks=[(["db"], b"")])
        with patch.object(nets, "sc", registry), \
             patch.object(nets, "load_service_outline", registry.load_service_from_disk):
            self.assertEqual(len(ms.authorize_network_shares(service, "father")), 1)


class ResolveNetworkTests(unittest.TestCase):
    def test_a_declaration_of_all_addresses_covers_each_request(self):
        declared = _service(_net("*")).network
        bibliography = _service(_net("*")).bibliography
        self.assertIsNone(nets.request_fits_declaration(declared[0], _net("db"), bibliography))
        self.assertIsNotNone(nets.request_fits_declaration(_net("db"), _net("*")))


if __name__ == "__main__":
    unittest.main()
