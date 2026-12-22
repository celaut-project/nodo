"""Each message with a bibliography: its writer, its reader and its RPC handler (#784).

The tests give a reader the same message with the bibliography in another order. A reader
that still uses the indexes of ``descriptor_file.files()`` gives another result.
"""
import tempfile
import unittest
from unittest.mock import patch

from tests.config_bootstrap import load_example_config

load_example_config()

import grpc  # noqa: E402

from protos import celaut_pb2 as celaut  # noqa: E402
from protos import registry_pb2  # noqa: E402
from src.tunneling import rpc_tunnel  # noqa: E402
from src.utils import descriptor_file, network_domain, policies, quantities  # noqa: E402
from src.virtualizers import firewall  # noqa: E402
from tests import network_fixtures  # noqa: E402
from tests.bibliography_helper import broken, reversed_bibliography, with_bibliography  # noqa: E402


def over_the_wire(message):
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
            with patch.object(gateway.BeeClient, "parse", return_value=iter([message])):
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
    out.service_saved = out.generated = out._caller_checked = False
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
            return recursion_guard.recursion_guard_message("tok-784")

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
        return call.call_args.kwargs["input"][0]

    def hops(self, message):
        """The hops that ``GetBalanceStatement`` reads from ``message``."""
        from src.gateway import gateway
        with patch.object(gateway, "parse_with_client", return_value=(message, "client")), \
                patch.object(gateway, "require_caller", return_value="client"), \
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
            return manager.get_sysresources("instance")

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
        with patch.object(gateway, "parse_with_client", return_value=(message, "")), \
                patch.object(gateway, "get_internal_service_id_by_uri", return_value="token"), \
                patch.object(gateway.activity_window, "is_open", return_value=True), \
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
        entry = service.bibliography.add(tags=["foreign"])
        entry.formal.add().text = b"another version of a file"
        above = service.api.slot[0].protocol[0].above.add().protocol
        above.tags.append("mine")
        above.formal.add().text = b"over "
        above.formal.add().ref = len(service.bibliography) - 1
    return reversed_bibliography(service)


class ServiceInstanceTests(MessageCase):

    def assert_same_api(self, instance, service):
        """The slots of ``instance`` (a ServiceInstance) are the ones of ``service``."""
        ours = list(descriptor_file.descriptor_places(instance))
        theirs = list(descriptor_file.descriptor_places(service))
        self.assertEqual(len(ours), len(theirs))
        for a, b in zip(ours, theirs):
            self.assertTrue(descriptor_file.equal(
                a, instance.bibliography, b, service.bibliography), a.tags)

    def assert_stored_in_catalog_form(self, serialized):
        """A reader of the database has no bibliography: it reads the slot in catalog form."""
        stored = celaut.Instance.FromString(serialized)
        slot, = stored.api.slot
        self.assertEqual(firewall.resolve_slot_transport_protocols(slot).value, "tcp")
        self.assertEqual(policies.slot_access(slot).wake, policies.WAKE_ON_TUNNEL)
        grpc_layer, *mine = slot.protocol[0].above
        self.assertEqual(grpc_layer.protocol.formal, descriptor_file.load_message(GRPC).formal)
        for layer in mine:
            self.assertTrue(layer.protocol.formal[0].text.startswith(b"unknown formal "))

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
            self.assert_stored_in_catalog_form(
                case.definition.call_args.kwargs["serialized_instance"])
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
                patch.object(delegate, "peer_channel"), \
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
            self.assert_stored_in_catalog_form(stored)

    def test_a_peer_with_a_bibliography_that_is_not_valid_is_refused_and_stopped(self):
        for name, bad in broken(self.peer_answer()[1]):
            with self.subTest(name), self.assertRaises(descriptor_file.FormalPartsError):
                self.delegate(bad)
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


def network_in(service, tag="db"):
    """Add to ``service`` the network ``tag``, whose peers speak the protocols of its slot."""
    entries = list(service.bibliography)
    network = network_fixtures.network(tag)
    with_bibliography(holder := celaut.RecursionGuard(policies=[network.domain]))
    first = len(entries)
    for d in [*descriptor_file.descriptor_places(holder), *holder.bibliography]:
        for part in d.formal:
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
                "get_internal_instance.return_value": self.stored.SerializeToString(),
                "get_local_instance_id_by_uri.return_value": "guest"}),
            patch.object(networks, "load_service_from_disk", side_effect=lambda **k: self.member),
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
                        a, message.bibliography, b, artifact.bibliography), a.tags)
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
        self.assert_resolution(over_the_wire(resolution), self.guest)
        self.assertEqual(self.guest.SerializeToString(), before, "the service is shared")

    def test_the_answer_of_the_rpc(self):
        """The request is still in catalog form: it has no bibliography yet."""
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
            resolution = networks.resolve_network_for_peer(request, caller_ip="10.0.0.9")
        self.assertEqual(allow.call_args.kwargs["bibliography"], resolution.bibliography)
        self.assertFalse(any(True for d in descriptor_file.descriptor_places(request) if not d.formal))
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
        self.assertEqual(suggested(answer), [("10.0.0.2", 5000, ("tcp",))])
        self.assertEqual(suggested(reversed_bibliography(answer)), suggested(answer))
        for name, bad in broken(answer):
            with self.subTest(name):
                self.assertEqual(suggested(bad), [])


if __name__ == "__main__":
    unittest.main()
