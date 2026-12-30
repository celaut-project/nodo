"""Each message with a bibliography: its writer, its reader and its RPC handler (#784).

The tests give a reader the same message with the bibliography in another order. A reader
that still uses the indexes of ``descriptor_file.files()`` gives another result.
"""
import hashlib
import os
import tempfile
import unittest
from unittest.mock import patch

from tests.config_bootstrap import load_example_config

load_example_config()
from src.gateway.client_gate import Caller

import grpc  # noqa: E402

from protos import celaut_pb2 as celaut  # noqa: E402
from protos import registry_pb2  # noqa: E402
from src.gateway.launcher import failed_start  # noqa: E402
from src.tunneling import rpc_tunnel  # noqa: E402
from src.utils import descriptor_blocks, descriptor_file, network_domain, policies, quantities  # noqa: E402
from tests import network_fixtures  # noqa: E402
from tests.bibliography_helper import (  # noqa: E402
    broken, descriptor_of, reversed_bibliography, stored_instance, with_bibliography)


def over_the_wire(message):
    message = descriptor_blocks.inline(message)
    return type(message).FromString(message.SerializeToString())


class Aborted(Exception):
    def __init__(self, code, details):
        super().__init__(details)
        self.code, self.details = code, details


class Context:
    def peer(self):
        return "ipv4:9.9.9.9:4442"

    def abort(self, code, details):
        raise Aborted(code, details)


class MessageCase(unittest.TestCase):

    def assert_written(self, message):
        """The message is self-contained and it has no index of the catalog."""
        self.assertTrue(len(message.bibliography))
        descriptor_file.validate(message)
        entries = [descriptor_file.local_hash(d, message.bibliography) for d in message.bibliography]
        self.assertEqual(len(entries), len(set(entries)))

    def assert_refused(self, call, message):
        """``call`` of each broken copy of ``message`` ends with INVALID_ARGUMENT."""
        for name, bad in broken(message):
            with self.subTest(name), self.assertRaises(Aborted) as caught:
                call(bad)
            self.assertEqual(caught.exception.code, grpc.StatusCode.INVALID_ARGUMENT)
            self.assertIn("bibliography", caught.exception.details)


class TunnelRequestTests(MessageCase):

    def request(self):
        return rpc_tunnel.tunnel_request("token", 80, receipts=True, remaining_hops=4)

    def test_the_round_trip_in_two_orders(self):
        request = over_the_wire(self.request())
        self.assert_written(request)
        for message in (request, reversed_bibliography(request)):
            handshake = rpc_tunnel._handshake(iter([message]))
            self.assertEqual((handshake.receipts, handshake.hops), (True, 4))

    def test_a_request_with_no_setting_has_no_bibliography(self):
        request = rpc_tunnel.tunnel_request("token", 80)
        self.assertFalse(len(request.bibliography))
        self.assertIsNone(rpc_tunnel._handshake(iter([request])).hops)

    def test_a_request_in_catalog_form_is_refused(self):
        request = self.request()
        del request.policies[:], request.bibliography[:]
        request.policies.append(policies.hops_policy(4))
        with self.assertRaises(rpc_tunnel.TunnelError):
            rpc_tunnel._handshake(iter([request]))

    def test_the_rpc_refuses_a_bibliography_that_is_not_valid(self):
        from src.gateway import gateway

        def call(message):
            with patch.object(gateway, "request_messages", return_value=iter([message])):
                list(gateway.Gateway().ServiceTunnel(iter(()), ActiveContext()))
        self.assert_refused(call, self.request())


class ActiveContext(Context):
    def is_active(self):
        return True


def iterable_for(messages, cls=None):
    """An input iterable (``StartService``) that reads ``messages``, with no node behind it."""
    from src.gateway.iterables.abstract_input_service_iterable import AbstractInputServiceIterable

    out = (cls or AbstractInputServiceIterable).__new__(cls or AbstractInputServiceIterable)
    out.parser_iterator, out.context = iter(messages), Context()
    out.configuration = out.client_id = out.metadata = out.service_hash = None
    out.recursion_guard_token = out.recursion_guard_hops = None
    out.service_saved = out.generated = False
    # The messages are the parse of the request after the check of the Client.
    out._open_request = lambda: None
    out.hashes = set()
    return out


def read_input(message):
    """The iterable after it read only ``message``. The request has no service."""
    iterable = iterable_for([message])
    try:
        list(iterable)
    except Aborted:
        raise
    except Exception as e:
        assert "service" in str(e), e
    return iterable


class RecursionGuardTests(MessageCase):

    def guard(self):
        from src.utils.tools import recursion_guard
        with recursion_guard.RecursionGuard("tok-784", True, remaining_hops=5):
            return descriptor_blocks.inline(recursion_guard.recursion_guard_message("tok-784"))

    def test_the_round_trip_in_two_orders(self):
        guard = over_the_wire(self.guard())
        self.assert_written(guard)
        for message in (guard, reversed_bibliography(guard)):
            self.assertEqual(read_input(message).recursion_guard_hops, 4)

    def test_the_rpc_refuses_a_bibliography_that_is_not_valid(self):
        self.assert_refused(read_input, self.guard())


class BalanceStatementRequestTests(MessageCase):

    def request(self):
        """What ``BeeClient.get_balance_statement`` sends."""
        from src.utils.bee_client import BeeClient
        with patch.object(BeeClient, "call_one") as call, \
                patch("src.utils.bee_client.celaut_pb2_grpc.GatewayStub"):
            BeeClient.get_balance_statement(None, "client", token="child", remaining_hops=6)
        return call.call_args.kwargs["input"][1]

    def hops(self, message):
        """The hops that ``GetBalanceStatement`` reads from ``message``."""
        from src.gateway import gateway
        with patch.object(gateway, "parse_with_client", return_value=(message, Caller("client", "client"))), \
                patch("src.gateway.client_gate.require_caller", return_value="client"), \
                patch.object(gateway.BeeClient, "respond", return_value=iter(())), \
                patch.object(gateway.balance_statement, "answer") as answer:
            list(gateway.Gateway().GetBalanceStatement(iter(()), Context()))
        return answer.call_args.kwargs["remaining_hops"]

    def test_the_round_trip_in_two_orders(self):
        request = over_the_wire(self.request())
        self.assert_written(request)
        for message in (request, reversed_bibliography(request)):
            self.assertEqual(self.hops(message), 6)

    def test_the_rpc_refuses_a_bibliography_that_is_not_valid(self):
        self.assert_refused(self.hops, self.request())

    def test_a_reader_of_the_hops_must_give_the_bibliography(self):
        with self.assertRaises(TypeError):
            policies.received_hops([], policies.PLACE_RECURSION_GUARD, "the guard")


class InstanceStateTests(MessageCase):

    def state(self):
        from src.manager import manager
        held = {"mem_limit": 1024, "disk_space": 2048, "cpu_period": 100_000, "cpu_quota": 50_000}
        with patch.object(manager, "sc") as sc:
            sc.get_sys_req.return_value = held
            sc.get_instance_balance.return_value = 7
            sc.is_local_instance_hibernated.return_value = False
            return descriptor_blocks.inline(manager.get_sysresources("instance"))

    def test_the_round_trip_in_two_orders(self):
        state = over_the_wire(self.state())
        self.assert_written(state)
        for message in (state, reversed_bibliography(state)):
            held = quantities.read_resources(message.resources, bibliography=message.bibliography)
            self.assertEqual((held.mem_limit, held.disk_space, held.cpu_quota), (1024, 2048, 50_000))


class ModifyServiceSystemResourcesTests(MessageCase):
    """No code of the node writes this message: a client does."""

    def request(self):
        return with_bibliography(celaut.ModifyServiceSystemResourcesInput(
            resources=[quantities.resource("memory", 4096), quantities.resource("cpu", 250)]))

    def asked(self, message):
        """The resources that the handler reads from ``message``."""
        from src.gateway import gateway

        class Stop(Exception):
            pass
        with patch.object(gateway, "parse_with_client", return_value=(message, Caller("", ""))), \
                patch.object(gateway, "get_internal_service_id_by_uri", return_value="token"), \
                patch.object(gateway.hibernation, "closed_reason", return_value=None), \
                patch.object(gateway, "sc"), patch.object(gateway, "spend_mu", return_value=True), \
                patch.object(gateway.hibernation, "plan", side_effect=Stop) as plan:
            with self.assertRaises(Stop):
                list(gateway.Gateway().ModifyServiceSystemResources(iter(()), Context()))
        return plan.call_args.args[1]

    def test_the_handler_reads_the_two_orders(self):
        request = over_the_wire(self.request())
        for message in (request, reversed_bibliography(request)):
            asked = self.asked(message)
            self.assertEqual((asked.mem_limit, asked.cpu_quota), (4096, 25_000))

    def test_the_rpc_refuses_a_bibliography_that_is_not_valid(self):
        self.assert_refused(self.asked, self.request())


TCP = "protocols/address/tcp.descriptor"
GRPC = "protocols/address/grpc.descriptor"


def service_with_api(foreign=True):
    """A service whose slot speaks tcp, grpc, and with ``foreign`` a protocol whose
    descriptor names one that this node has not. It has its own bibliography, in an order
    that is not the one of this node."""
    layers = [celaut.Layer(protocol=descriptor_file.load_message(TCP), above=[
        celaut.Layer(protocol=descriptor_file.load_message(GRPC))])]
    service = celaut.Service(api=celaut.Service.Api(slot=[celaut.Service.Api.Slot(
        port=5000, protocol=layers, policies=[policies.make(policies.WAKE, b"on_tunnel")])]))
    with_bibliography(service)
    if foreign:
        entry = service.bibliography.add()
        entry.parts.add().text = b"another version of a file"
        above = service.api.slot[0].protocol[0].above.add().protocol
        above.parts.add().text = b"over "
        above.parts.add().ref = len(service.bibliography) - 1
    return reversed_bibliography(service)


class ServiceInstanceTests(MessageCase):

    def assert_same_api(self, instance, service):
        """The slots of ``instance`` (a ServiceInstance) are the ones of ``service``."""
        ours = list(descriptor_file.descriptor_places(instance))
        theirs = list(descriptor_file.descriptor_places(service))
        self.assertEqual(len(ours), len(theirs))
        for a, b in zip(ours, theirs):
            self.assertTrue(descriptor_file.equal(
                a, instance.bibliography, b, service.bibliography), a)

    def assert_stored(self, serialized, answer):
        """The node stores the instance of ``answer`` with its bibliography, and nothing else."""
        if isinstance(serialized, descriptor_blocks.BlockedMessage):
            # The node stored it before it put the token in the same message.
            held = serialized.inline()
            held.ClearField("token")
            serialized = held.SerializeToString()
        stored = celaut.ServiceInstance.FromString(serialized)
        self.assertEqual([f.name for f, _ in stored.ListFields()], ["instance", "bibliography"])
        self.assertEqual(stored.instance, answer.instance)
        self.assertEqual(stored.bibliography, answer.bibliography)

    def allowed(self, instance):
        """What the firewall of the father opens for ``instance``."""
        from src.virtualizers.microvm import firewall as microvm
        with patch.object(microvm, "allow_connection", return_value=True) as allow:
            microvm.allow_connection_to_instance(
                "father", instance.instance, bibliography=instance.bibliography)
        return [(c.kwargs["ip"], c.kwargs["port"], c.kwargs["protocol"].value)
                for c in allow.call_args_list]

    def test_the_firewall_reads_the_two_orders(self):
        service = service_with_api()
        instance = celaut.ServiceInstance(instance=celaut.Instance(
            api=service.api, uri_slot=[celaut.Instance.Uri_Slot(
                internal_port=5000, uri=[celaut.Uri(ip="10.0.0.2", port=5000)])]),
            bibliography=service.bibliography)
        for message in (instance, reversed_bibliography(instance)):
            self.assertEqual(self.allowed(message), [("10.0.0.2", 5000, "tcp")])

    def test_the_answer_of_a_local_start(self):
        import tests.test_local_execution_host_exposure as host
        for foreign in (False, True):
            case = host.LocalExecutionHostExposureTests()
            case.setUp()
            service = service_with_api(foreign)
            before = service.SerializeToString()
            instance = over_the_wire(case._run(service=service))
            self.assert_written(instance)
            self.assert_same_api(instance, service)
            self.assertEqual(self.allowed(instance), [(host.VM_IP, 5000, "tcp")])
            self.assert_stored(
                case.definition.call_args.kwargs["serialized_instance"], instance)
            self.assertEqual(service.SerializeToString(), before, "the service is shared")

    def delegate(self, answer):
        """``(result, stored instance)`` of a start on a peer that answers ``answer``."""
        from types import SimpleNamespace

        from protos import registry_pb2
        from src.gateway.launcher.delegate_execution import delegate_execution as delegate
        self.addCleanup(delegate.delegated_endpoints.close, token="peer-token")
        config = celaut.Configuration()
        config.initial_mu.n = "1000000"
        rates = SimpleNamespace(local_mu_per_unit=1, peer_mu_per_unit=1)
        with patch.object(delegate, "matching_payment_system", return_value=rates), \
                patch.object(delegate, "configuration_for_peer", return_value=config), \
                patch.object(delegate, "balance_on_other_peer", return_value=2_000_000), \
                patch.object(delegate, "get_client_id_on_other_peer", return_value="client"), \
                patch.object(delegate, "peer_channel"), patch.object(delegate, "_connect"), \
                patch.object(delegate, "_stop_on_peer") as self.stop, \
                patch.object(delegate.BeeClient, "start_service", return_value=answer), \
                patch.object(delegate.delegated_endpoints, "advertise_ip_for", return_value="10.9.9.9"), \
                patch.object(delegate.delegated_endpoints, "should_tunnel", return_value=True), \
                patch.object(delegate.utils, "generate_uris_by_peer_id",
                             side_effect=lambda *a, **k: iter(["peer:5000"])), \
                patch.object(delegate.delegated_endpoints, "_open_endpoint",
                             side_effect=lambda **k: SimpleNamespace(
                                 local_port=6000, close=lambda: None)) as self.opened, \
                patch.object(delegate, "_child_balance_on_peer", return_value=None), \
                patch.object(delegate, "SQLConnection") as sql:
            result = delegate.delegate_execution(
                service_id="service", peer="peer", father_id="client",
                metadata=registry_pb2.Metadata(), config=config,
                recursion_guard_token="token", refund_container=[])
        return result, sql.return_value.add_delegated_instance.call_args.kwargs["serialized_instance"]

    def peer_answer(self):
        service = service_with_api()
        return service, celaut.ServiceInstance(
            token="peer-token", instance=celaut.Instance(api=service.api),
            bibliography=service.bibliography)

    def test_the_answer_of_a_start_on_a_peer_is_built_again(self):
        service, answer = self.peer_answer()
        for sent in (answer, reversed_bibliography(answer)):
            result, stored = self.delegate(over_the_wire(sent))
            result = over_the_wire(result)
            self.assert_written(result)
            self.assert_same_api(result, service)
            # The node read the transport of the slot, so it stands in for the peer.
            self.assertEqual(self.opened.call_args.kwargs["transport"].value, "tcp")
            self.assertEqual(self.allowed(result), [("10.9.9.9", 6000, "tcp")])
            self.assert_stored(stored, result)

    def test_a_peer_with_a_bibliography_that_is_not_valid_is_refused_and_stopped(self):
        for name, bad in broken(self.peer_answer()[1]):
            # The peer ran it, so the charge stays and no other candidate is tried (#852).
            with self.subTest(name), self.assertRaises(failed_start.InstanceStillRuns) as raised:
                self.delegate(bad)
            self.assertIsInstance(raised.exception.__cause__, descriptor_file.FormalPartsError)
            self.stop.assert_called_once()

    def test_the_database_holds_a_reference_and_not_the_bytes_of_the_bibliography(self):
        from src.utils import descriptor_store
        _, answer = self.peer_answer()
        data = answer.SerializeToString()
        with tempfile.TemporaryDirectory() as folder, \
                patch.object(descriptor_store, "store_dir", return_value=folder):
            stored = descriptor_store.compact(data, celaut.ServiceInstance)
            self.assertLess(len(stored), 10_000)
            self.assertEqual(descriptor_store.expand(stored, celaut.ServiceInstance), data)


class ResourceAvailabilityTests(MessageCase):

    def test_the_round_trip_in_two_orders(self):
        from src.gateway.iterables import resource_availability_iterable as iterable
        unknown = policies.hops_policy(1).descriptor
        answer = over_the_wire(iterable._answer(
            {"can_execute": False, "reason": "no", "unknown_formals": [unknown]}, 9))
        self.assert_written(answer)
        self.assertEqual((answer.can_execute, answer.reason, answer.opens_at), (False, "no", 9))
        for message in (answer, reversed_bibliography(answer)):
            self.assertTrue(descriptor_file.equal(
                message.unknown_formals[0], message.bibliography, unknown, None))

    def test_an_answer_with_no_descriptor_has_no_bibliography(self):
        from src.gateway.iterables import resource_availability_iterable as iterable
        self.assertFalse(len(iterable._answer({"can_execute": True}, 0).bibliography))


class PoWRequiredTests(MessageCase):
    """The node that solves the work reads no descriptor of this message."""

    def test_the_two_orders_give_the_same_rule(self):
        from src.gateway import client_pow
        required = over_the_wire(client_pow.required_message(
            "c", 3, expires_at=1600, issued_at=1000))
        self.assert_written(required)
        rule = descriptor_file.load_message("proof_of_work/blake2b-trailing-zeros.descriptor")
        for message in (required, reversed_bibliography(required)):
            self.assertTrue(descriptor_file.equal(
                message.descriptor, message.bibliography, rule, None))
        for name, bad in broken(required):
            with self.subTest(name), self.assertRaises(descriptor_file.FormalPartsError):
                descriptor_file.validate(bad)


def network_in(service, tag="db"):
    """Add to ``service`` the network ``tag``, whose peers speak the protocols of its slot."""
    entries = list(service.bibliography)
    network = network_fixtures.network(tag)
    with_bibliography(holder := celaut.RecursionGuard(policies=[network.domain]))
    first = len(entries)
    for d in [*descriptor_file.descriptor_places(holder), *holder.bibliography]:
        for part in d.parts:
            if part.WhichOneof("part") == "ref":
                part.ref += first
    added = service.network.add(domain=holder.policies[0], protocol=service.api.slot[0].protocol)
    service.bibliography.extend(holder.bibliography)
    descriptor_file.validate(service)
    return added


class NetworkResolutionTests(MessageCase):
    """A member runs here. Its service and the service of the guest have bibliographies in
    different orders, with an entry that this node has not."""

    def setUp(self):
        self.member = service_with_api()
        network_in(self.member)
        self.guest = reversed_bibliography(service_with_api())
        network_in(self.guest)
        self.stored = celaut.Instance(uri_slot=[celaut.Instance.Uri_Slot(
            internal_port=5000, uri=[celaut.Uri(ip="10.0.0.2", port=5000)])])
        from src.manager import networks
        for patcher in (
            patch.object(networks, "sc", **{
                "get_all_internal_containers_ids.return_value": ["member"],
                "get_internal_instance.return_value": stored_instance(self.stored),
                "get_local_instance_id_by_uri.return_value": "guest"}),
            patch.object(networks, "load_service_outline", side_effect=lambda **k: self.member),
            patch.object(networks, "_peer_members", return_value=[]),
            patch.object(networks, "configured_endpoints", return_value=[]),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def opened(self, resolution):
        """What the firewall opens for ``resolution`` at the start of the guest."""
        from src.virtualizers.microvm import network
        with patch.object(network, "vm_block_all", return_value=True), \
                patch.object(network, "vm_allow_host_connection", return_value=True), \
                patch("src.virtualizers.firewall.ensure_forward_related_established_rule",
                      return_value=True), \
                patch("src.virtualizers.microvm.firewall.allow_connection",
                      return_value=True) as allow:
            network.configure_guest_firewall_policy("", "guest", "10.0.0.9", [resolution])
        return [(c.kwargs["ip"], c.kwargs["protocol"].value) for c in allow.call_args_list]

    def assert_resolution(self, resolution, service):
        """``resolution`` has the network of ``service`` and the slot of the member."""
        self.assert_written(resolution)
        for message in (resolution, reversed_bibliography(resolution)):
            def same(ours, theirs, artifact):
                ours, theirs = (list(descriptor_file.descriptor_places(m)) for m in (ours, theirs))
                self.assertEqual(len(ours), len(theirs))
                for a, b in zip(ours, theirs):
                    self.assertTrue(descriptor_file.equal(
                        a, message.bibliography, b, artifact.bibliography), a)
            same(message.network, service.network[0], service)
            peer, = message.peer_instances
            same(peer.api, self.member.api, self.member)
            self.assertEqual(
                network_domain.name_of(message.network, message.bibliography), "db")
            self.assertEqual(self.opened(message), [("10.0.0.2", "tcp")])

    def test_the_resolutions_of_a_launch(self):
        from src.virtualizers.microvm import rootfs
        before = self.guest.SerializeToString()
        with patch.object(rootfs, "enforce_network_policy"), \
                patch.object(rootfs, "enforce_hidden_mode"):
            resolution, = rootfs.build_network_resolution(self.guest, "")
        # With extras, the launch keeps the catalog form: no document is read.
        self.assertIsInstance(resolution, descriptor_file.CatalogForm)
        self.assertEqual(self.opened(resolution), [("10.0.0.2", "tcp")])
        written = celaut.ConfigurationFile.NetworkResolution()
        written.CopyFrom(resolution.message)
        written.bibliography.extend(descriptor_file.message_bibliography(
            [written], extras=resolution.bibliography._extras))
        self.assertEqual(descriptor_file.digest_form(resolution),
                         descriptor_file.digest_form(written))
        self.assert_resolution(over_the_wire(written), self.guest)
        self.assertEqual(self.guest.SerializeToString(), before, "the service is shared")

    def test_a_launch_with_only_files_of_the_contract_loads_no_document(self):
        from src.virtualizers.microvm import rootfs
        self.member = with_bibliography(celaut.Service(
            api=celaut.Service.Api(slot=[network_fixtures.slot(5000)]),
            network=[network_fixtures.network("db")]))
        guest = with_bibliography(celaut.Service(network=[network_fixtures.network("db")]))
        with patch.object(rootfs, "enforce_network_policy"), \
                patch.object(rootfs, "enforce_hidden_mode"):
            resolution, = rootfs.build_network_resolution(guest, "")
        self.assertFalse(len(resolution.bibliography))
        self.assertEqual(self.opened(resolution), [("10.0.0.2", "tcp")])
        file = rootfs.build_configuration_file(None, None, [resolution], uses_gateway=False)
        self.assertEqual(
            file.network_resolution[0].network.domain.descriptor.parts[0].text.decode(),
            descriptor_file.file_id("networks/celaut-instances.descriptor"))

    def test_the_answer_of_the_rpc(self):
        """``tests/test_bibliography_rpcs.py`` has the request on the wire."""
        from src.manager import networks
        self.member = with_bibliography(celaut.Service(
            api=celaut.Service.Api(slot=[network_fixtures.slot(5000)]),
            network=[network_fixtures.network("db")]))
        request = network_fixtures.network("db")
        with patch.object(networks, "enforce_network_policy"), \
                patch.object(networks, "enforce_hidden_resolution"), \
                patch.object(networks, "declared_networks_of_caller", return_value=[request]), \
                patch.object(networks, "allow_connection_to_instance", return_value=True) as allow:
            networks.sc.get_local_instance_id_by_uri.return_value = "guest"
            networks.sc.get_internal_father_id.return_value = ""
            resolution = networks.resolve_network_for_peer(request, caller_ip="10.0.0.9")
        # The grant reads the catalog form: this request names no extra.
        self.assertIsNone(allow.call_args.kwargs["bibliography"])
        resolution = descriptor_blocks.inline(resolution)
        self.assertFalse(any(True for d in descriptor_file.descriptor_places(request) if not d.parts))
        declared = with_bibliography(celaut.Service(network=[request]))
        self.assert_resolution(over_the_wire(resolution), declared)

    def test_the_answer_of_a_peer(self):
        from src.manager import network_discovery
        network = network_fixtures.network("db")
        answer = with_bibliography(celaut.ConfigurationFile.NetworkResolution(
            network=network, peer_instances=[celaut.Instance(
                api=celaut.Service.Api(slot=[network_fixtures.slot(5000)]),
                uri_slot=self.stored.uri_slot)]))

        def suggested(message):
            with patch.object(network_discovery.BeeClient, "resolve_network", return_value=message), \
                    patch.object(network_discovery, "peer_channel"), \
                    patch("src.manager.manager.get_client_id_on_other_peer", return_value="c"):
                return network_discovery.ask_peer("peer", network)
        self.assertEqual(suggested(answer), [("10.0.0.2", 5000, (descriptor_file.file_hash("protocols/address/tcp.descriptor"),))])
        self.assertEqual(suggested(reversed_bibliography(answer)), suggested(answer))
        for name, bad in broken(answer):
            with self.subTest(name):
                self.assertEqual(suggested(bad), [])


class ConfigurationTests(MessageCase):

    def config(self):
        return with_bibliography(celaut.Configuration(
            environment_variables=[celaut.BytesKeyValue(key="A", value=b"1")],
            policies=[policies.make(policies.READ_MODE, b"ro")]))

    def test_the_node_keeps_the_configuration_of_the_caller(self):
        for config in (self.config(), reversed_bibliography(self.config())):
            read = read_input(over_the_wire(config)).configuration
            self.assertEqual(read.SerializeToString(), config.SerializeToString())

    def test_the_rpc_refuses_a_bibliography_that_is_not_valid(self):
        self.assert_refused(read_input, self.config())

    def test_the_configuration_for_a_peer_keeps_its_descriptors(self):
        from types import SimpleNamespace

        from src.payment_system.mu_conversion import configuration_for_peer
        config = reversed_bibliography(self.config())
        sent = configuration_for_peer(
            config, payment_system=SimpleNamespace(local_mu_per_unit=1, peer_mu_per_unit=2),
            initial_mu=10)
        self.assertEqual(sent.bibliography, config.bibliography)
        self.assertEqual(sent.policies, config.policies)


OWN = b"name=mine\ntext=a descriptor that is not a file\nuses="


def config_with(formal):
    """A ``Configuration`` with a setting that is not a file. Its formal names ``formal``."""
    config = celaut.Configuration(
        environment_variables=[celaut.BytesKeyValue(key="A", value=b"1")],
        policies=[policies.make(policies.READ_MODE, b"ro")])
    config.policies.add(value=b"v").descriptor.CopyFrom(descriptor_of(formal))
    return with_bibliography(config)


def all_descriptors(message):
    """Each ``Descriptor`` in a field of ``message``, at any depth, the entries too."""
    for field, value in message.ListFields():
        if field.message_type is None:
            continue
        for item in value if field.label == field.LABEL_REPEATED else [value]:
            if field.message_type is celaut.Descriptor.DESCRIPTOR:
                yield item
            else:
                yield from all_descriptors(item)


class ConfigurationFileTests(MessageCase):
    """The file for a guest: each descriptor is only its id (the setting ``config-file``)."""

    def setUp(self):
        self.formal = OWN + descriptor_file.file_id("documents/stone.descriptor").encode()
        self.config = config_with(self.formal)
        self.resolutions = [with_bibliography(celaut.ConfigurationFile.NetworkResolution(
            network=network_fixtures.network(tag),
            peer_instances=[celaut.Instance(
                api=celaut.Service.Api(slot=[network_fixtures.slot(5000)]),
                uri_slot=[celaut.Instance.Uri_Slot(
                    internal_port=5000, uri=[celaut.Uri(ip="10.0.0.2", port=5000)])])],
        )) for tag in ("db", "*")]

    def files(self, config, resolutions):
        """The file of a launch, and the one of ``nodo ggconf``, which has no resources."""
        from src.utils import configuration_file
        from src.virtualizers.microvm import rootfs
        peer = celaut.Peer(uri=[celaut.Uri(ip="10.0.0.1", port=1)])
        held = registry_pb2.Sysresources(mem_limit=1024, disk_space=2048)
        with patch.object(rootfs, "generate_node_peer_info", return_value=peer):
            yield over_the_wire(rootfs.build_configuration_file(config, held, resolutions))
        with patch.object(configuration_file, "generate_node_peer_info", return_value=peer):
            yield over_the_wire(configuration_file.get_config(config, resolutions))

    def assert_digest_form(self, message):
        found = list(all_descriptors(message))
        self.assertTrue(found)
        for d in found:
            self.assertEqual(len(d.parts), 1)
            self.assertRegex(d.parts[0].text, rb"\A[0-9a-f]{64}:[0-9a-f]{64}\Z")
        for artifact in (message, *descriptor_file.nested_artifacts(message)):
            self.assertFalse(len(artifact.bibliography))

    def test_each_descriptor_is_only_its_id(self):
        given = [m.SerializeToString() for m in (self.config, *self.resolutions)]
        launch, dev = self.files(self.config, self.resolutions)
        self.assert_digest_form(launch)
        without_resources = celaut.ConfigurationFile()
        without_resources.CopyFrom(launch)
        without_resources.ClearField("initial_resources")
        self.assertEqual(without_resources, dev)
        self.assertLess(launch.ByteSize(), 64 * 1024)

        def text(d):
            return d.parts[0].text.decode()
        file_id = descriptor_file.file_id
        self.assertEqual(text(launch.gateway.api.slot[0].protocol[0].protocol),
                         file_id("protocols/address/tcp.descriptor"))
        self.assertEqual([text(q.descriptor) for q in launch.initial_resources],
                         [file_id(f"quantities/resources/{n}.descriptor") for n in ("memory", "disk")])
        self.assertEqual([text(r.network.domain.descriptor) for r in launch.network_resolution],
                         [file_id(f"networks/{n}.descriptor") for n in ("celaut-instances", "all-addresses")])
        self.assertEqual(text(launch.config.policies[1].descriptor),
                         descriptor_file.formal_id(self.formal))
        # What is not a descriptor does not change.
        self.assertEqual(launch.config.environment_variables, self.config.environment_variables)
        self.assertEqual([p.value for p in launch.config.policies], [b"ro", b"v"])
        self.assertEqual(launch.network_resolution[0].peer_instances[0].uri_slot,
                         self.resolutions[0].peer_instances[0].uri_slot)
        self.assertEqual([q.value for q in launch.initial_resources], [1024, 2048])
        # The messages of the caller do not change.
        self.assertEqual([m.SerializeToString() for m in (self.config, *self.resolutions)], given)

    def test_another_order_of_the_bibliographies_gives_the_same_file(self):
        first, _ = self.files(self.config, self.resolutions)
        second, _ = self.files(reversed_bibliography(self.config),
                               [reversed_bibliography(r) for r in self.resolutions])
        self.assertEqual(first.SerializeToString(), second.SerializeToString())

    def test_the_id_of_each_file_is_the_one_of_the_index(self):
        """In catalog form. The bibliographies of the other tests give the same ids."""
        for rel in descriptor_file.files():
            if not descriptor_file.is_document(rel):
                holder = celaut.Policy(descriptor=descriptor_file.load_message(rel))
                self.assertEqual(descriptor_file.digest_form(holder).descriptor.parts[0].text.decode(),
                                 descriptor_file.file_id(rel), rel)

    def test_the_example_of_the_setting(self):
        formal = descriptor_file.read(os.path.join(
            descriptor_file.ROOT, "policies/container_init/config-file.descriptor")).formal
        example = descriptor_file.formal_value(formal, "content.example")
        message = celaut.Configuration()
        message.policies.add().descriptor.parts.add(text=b"name=one")
        q = message.policies.add().descriptor
        q.parts.add(text=b"of=")
        q.parts.add(ref=0)
        message.bibliography.add().parts.add(text=b"name=one")
        for policy in descriptor_file.digest_form(message).policies:
            typ, digest = policy.descriptor.parts[0].text.decode().split(":")
            self.assertIn(typ, example)
            self.assertIn(digest, example)

    def test_a_guest_finds_each_port_of_a_pow_peer_by_its_id(self):
        """In the file, and in the spec that a wake reads."""
        from pathlib import Path

        from src.manager import pow_networks
        from src.virtualizers.microvm import launch_spec, rootfs
        network = network_fixtures.network(
            "pow:ergo", protocol_stack=[pow_networks._slot_layer("ergo-rest").above[0].protocol],
            formal=(f"pow.block_id={'ab' * 32}\npow.min_cumulative_difficulty=1000\n"
                    f"pow.rules={network_domain.rules_id('ergo')}"))
        service = with_bibliography(celaut.Service(network=[network]))
        with patch.object(rootfs, "enforce_network_policy"), \
                patch.object(rootfs, "enforce_hidden_mode"), \
                patch.object(pow_networks, "candidate_urls", return_value=["http://203.0.113.5:9053"]), \
                patch.object(pow_networks, "ergo_peer_satisfies", return_value=True), \
                patch.object(pow_networks, "crawled_p2p_addresses", return_value={}):
            resolutions = rootfs.build_network_resolution(service, "")

        def ids(message):
            peer, = descriptor_file.digest_form(message).network_resolution[0].peer_instances
            return {s.port: s.protocol[0].above[0].protocol.parts[0].text.decode() for s in peer.api.slot}
        with open(os.path.join(descriptor_file.ROOT, descriptor_file.INDEX), encoding="utf-8") as f:
            index = f.read()
        expected = {}
        for port, name in ((9030, "ergo-p2p"), (9053, "ergo-rest")):
            row, = (line for line in index.splitlines() if f"(protocols/address/{name}.descriptor)" in line)
            expected[port] = row.split("`")[-2]
        self.assertEqual(len(set(expected.values())), 2)
        for file in self.files(None, resolutions):
            peer, = file.network_resolution[0].peer_instances
            self.assertEqual({s.port: s.protocol[0].above[0].protocol.parts[0].text.decode()
                              for s in peer.api.slot}, expected)
        with tempfile.TemporaryDirectory() as folder:
            launch_spec.write(Path(folder), launch_spec.LaunchSpec(network_resolution=resolutions))
            woken = launch_spec.read(Path(folder)).network_resolution
        self.assertEqual(ids(celaut.ConfigurationFile(network_resolution=woken)), expected)

    def test_the_id_of_an_empty_formal_names_nothing(self):
        """Its digest is the one of 0 bytes. A wake gets the empty formal back, so two of them
        are not the same protocol, and the firewall refuses what it refused at the launch."""
        from pathlib import Path

        from src.identity.transport_stack import same_layer_protocol
        from src.virtualizers import firewall
        from src.virtualizers.microvm import launch_spec
        resolution = celaut.ConfigurationFile.NetworkResolution()
        resolution.CopyFrom(self.resolutions[0])
        slot = resolution.peer_instances[0].api.slot[0]
        for _ in ("one", "two"):
            slot.protocol[0].above.add(protocol=celaut.Descriptor())
        slot.protocol.add(protocol=celaut.Descriptor())
        digest = hashlib.blake2b(b"", digest_size=32).hexdigest()
        written = descriptor_file.digest_form(resolution).peer_instances[0].api.slot[0]
        for layer in (*written.protocol[0].above, written.protocol[1]):
            self.assertEqual(layer.protocol.parts[0].text.decode(), f"{digest}:{digest}")
        with tempfile.TemporaryDirectory() as folder:
            launch_spec.write(Path(folder), launch_spec.LaunchSpec(network_resolution=[resolution]))
            woken, = launch_spec.read(Path(folder)).network_resolution
        one, two = woken.peer_instances[0].api.slot[0].protocol[0].above
        self.assertFalse(same_layer_protocol(one.protocol, two.protocol))
        for message, bibliography in ((resolution, resolution.bibliography), (woken, None)):
            with self.assertRaisesRegex(ValueError, "empty formal"):
                firewall.resolve_slot_transport_protocols(
                    message.peer_instances[0].api.slot[0], logger_fn=lambda _: None, context="",
                    bibliography=bibliography)

    def test_the_signed_offer_is_not_in_the_file(self):
        self.config.offer.body = b"signed bytes with descriptors"
        launch, _ = self.files(self.config, [])
        self.assertFalse(launch.config.HasField("offer"))

    def test_a_field_that_is_present_and_empty_stays_present(self):
        config = celaut.Configuration(initial_mu=celaut.Amount())
        self.assertTrue(descriptor_file.digest_form(config).HasField("initial_mu"))

    def test_a_reference_that_is_not_valid_is_refused(self):
        for name, bad in broken(self.config):
            with self.subTest(name), self.assertRaises(descriptor_file.FormalPartsError):
                descriptor_file.digest_form(bad)

    def test_the_wake_opens_what_the_launch_opened(self):
        """The spec is in digest form too, and the firewall reads the files by their ids."""
        from pathlib import Path

        from src.virtualizers.microvm import launch_spec, network
        catalog = celaut.ConfigurationFile.NetworkResolution()
        catalog.CopyFrom(self.resolutions[0])
        descriptor_file.into_catalog_form(catalog, list(catalog.bibliography))
        del catalog.bibliography[:]

        def opened(resolutions):
            with patch.object(network, "vm_block_all", return_value=True), \
                    patch.object(network, "vm_allow_host_connection", return_value=True), \
                    patch.object(network, "vm_allow_all_egress", return_value=True) as egress, \
                    patch("src.virtualizers.firewall.ensure_forward_related_established_rule",
                          return_value=True), \
                    patch("src.virtualizers.microvm.firewall.allow_connection",
                          return_value=True) as allow:
                network.configure_guest_firewall_policy("", "guest", "10.0.0.9", resolutions)
            return (egress.call_count,
                    [(c.kwargs["ip"], c.kwargs["protocol"].value) for c in allow.call_args_list])

        launch = [self.resolutions[0], catalog, self.resolutions[1]]
        with tempfile.TemporaryDirectory() as folder:
            launch_spec.write(Path(folder), launch_spec.LaunchSpec(network_resolution=launch))
            self.assertLess(launch_spec.spec_path(Path(folder)).stat().st_size, 64 * 1024)
            (Path(folder) / "rootfs.ext4").touch()
            spec, _ = launch_spec.load_for_revive(
                Path(folder), Path(folder) / "rootfs.ext4", False, "guest")
        self.assertEqual(opened(launch), (1, [("10.0.0.2", "tcp")] * 3))
        self.assertEqual(opened(spec.network_resolution), opened(launch))
        self.assertEqual([network_domain.name_of(r.network) for r in spec.network_resolution],
                         ["db", "db", "*"])


class StartServiceOverGrpcTests(unittest.TestCase):
    """The bibliographies of the messages of one ``StartService`` cross a real call."""

    def test_the_guard_the_configuration_and_the_answer_arrive_whole(self):
        from concurrent import futures

        from protos import celaut_pb2_grpc
        from protos.gateway_bee import rpc_output
        from src.gateway import gateway
        from src.gateway.iterables import abstract_input_service_iterable as abstract
        from src.identity.grpc_transport import node_channel, server_credentials
        from src.identity.node_identity import get_node_public_key_hex
        from src.utils.bee_client import BeeClient
        from src.utils.tools import recursion_guard

        config = with_bibliography(celaut.Configuration(policies=[policies.make(policies.READ_MODE, b"ro")]))
        answer = with_bibliography(celaut.ServiceInstance(token="t", instance=celaut.Instance(
            api=celaut.Service.Api(slot=[celaut.Service.Api.Slot(
                port=1, policies=[policies.make(policies.WAKE, b"never")])]))))
        seen = {}

        class Probe(abstract.AbstractInputServiceIterable):
            def generate(self):
                seen.update(hops=self.recursion_guard_hops, config=self.configuration)
                yield from BeeClient.respond(answer, indices=rpc_output("StartService"))

        class ProbeGateway(gateway.Gateway):
            def StartService(self, request_iterator, context, **kwargs):
                yield from Probe(request_iterator, context)

        with recursion_guard.RecursionGuard("tok-785", True, remaining_hops=5):
            guard = descriptor_blocks.inline(recursion_guard.recursion_guard_message("tok-785"))
        server = grpc.server(futures.ThreadPoolExecutor(max_workers=4))
        celaut_pb2_grpc.add_GatewayServicer_to_server(ProbeGateway(), server)
        port = server.add_secure_port("127.0.0.1:0", server_credentials())
        server.start()
        self.addCleanup(server.stop, None)
        channel = node_channel(f"127.0.0.1:{port}", expected_peer_id=get_node_public_key_hex())
        self.addCleanup(channel.close)
        with patch.object(abstract, "find_service_hash", return_value=("ab" * 32, True)), \
                patch("src.gateway.client_gate.require_caller", return_value="client"):
            got = BeeClient.start_service(channel, iter([
                celaut.Client(client_id="client"), guard, config,
                celaut.Hash(type=b"t", value=b"v")]), timeout=30)
        self.assertEqual(seen["hops"], 4)
        self.assertEqual(seen["config"].SerializeToString(), config.SerializeToString())
        self.assertEqual(got.SerializeToString(), answer.SerializeToString())


if __name__ == "__main__":
    unittest.main()
