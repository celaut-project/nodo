"""The requests of ResolveNetwork, GetResourceAvailability and ServiceTunnel on a real gRPC
server (#784).

The first two have a message with the bibliography of their descriptors. The node reads each
descriptor with that bibliography, never with the files of its contract. The third one has
the address of a slot, and it holds no descriptor.
"""
import socket
import threading
import unittest
from concurrent import futures
from unittest.mock import patch

from tests.config_bootstrap import load_example_config

load_example_config()

import grpc  # noqa: E402

from protos import celaut_pb2 as celaut  # noqa: E402
from protos import celaut_pb2_grpc, registry_pb2  # noqa: E402
from protos.gateway_bee import rpc_input, rpc_output  # noqa: E402
from src.gateway import gateway  # noqa: E402
from src.gateway.iterables import resource_availability_iterable as availability  # noqa: E402
from src.manager import networks  # noqa: E402
from src.tunneling import rpc_tunnel  # noqa: E402
from src.utils import (  # noqa: E402
    architecture_match, descriptor_blocks, descriptor_file, network_domain, policies, quantities)
from src.utils.bee_client import BeeClient  # noqa: E402
from src.utils.tools import query_cache  # noqa: E402
from src.gateway import client_gate  # noqa: E402
from tests import network_fixtures  # noqa: E402
from tests.bibliography_helper import (  # noqa: E402
    broken, reversed_bibliography, stored_instance, with_bibliography)

TIMEOUT = 60


class RpcCase(unittest.TestCase):

    def setUp(self):
        self.patch(client_gate, "require_caller", side_effect=lambda context, client_id: client_id)
        server = grpc.server(futures.ThreadPoolExecutor(max_workers=4))
        celaut_pb2_grpc.add_GatewayServicer_to_server(gateway.Gateway(), server)
        port = server.add_insecure_port("127.0.0.1:0")
        server.start()
        self.channel = grpc.insecure_channel(f"127.0.0.1:{port}")
        self.addCleanup(lambda: (self.channel.close(), server.stop(None)))

    def patch(self, target, name, **kwargs):
        patcher = patch.object(target, name, **kwargs)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def send(self, method, message, block_skip=True):
        """The answer of ``method`` to exactly ``message``, with a ``Client``."""
        return BeeClient.call_one(
            method=getattr(celaut_pb2_grpc.GatewayStub(self.channel), method),
            input=[celaut.Client(client_id="c"), message],
            indices_serializer=rpc_input(method), indices_parser=rpc_output(method),
            timeout=TIMEOUT, block_skip=block_skip)

    def sent_by(self, call):
        """The request that ``call`` gives to the transport."""
        with patch.object(BeeClient, "call_one") as call_one:
            call()
        return descriptor_blocks.inline(call_one.call_args.kwargs["input"][-1])

    def assert_refused(self, method, message):
        """The RPC refuses ``message`` with each fault of its bibliography."""
        empty = type(message)()
        empty.CopyFrom(message)
        del empty.bibliography[:]
        for name, bad in (*broken(message), ("empty", empty)):
            with self.subTest(name), self.assertRaises(grpc.RpcError) as caught:
                self.send(method, bad)
            self.assertEqual(caught.exception.code(), grpc.StatusCode.INVALID_ARGUMENT)
            self.assertIn("bibliography", caught.exception.details())


FOREIGN = b"another version of a protocol"


def foreign_network():
    """``(network, extras)``: a network whose peers speak a protocol that names a descriptor
    that is not in the contract."""
    network = network_fixtures.network("db", protocol_stack=["mine"])
    foreign = celaut.Descriptor()
    foreign.parts.add().text = FOREIGN
    protocol = network.protocol[0].protocol
    protocol.parts.add().text = b"over "
    protocol.parts.add().ref = len(descriptor_file.catalog_view())
    return network, [foreign]


class ResolveNetworkTests(RpcCase):

    def setUp(self):
        super().setUp()
        self.patch(networks, "declared_networks_of_caller", return_value=None)
        sc = self.patch(networks, "sc")
        sc.get_all_internal_containers_ids.return_value = []
        sc.get_local_instance_id_by_uri.return_value = None
        self.seeds = self.patch(networks, "configured_endpoints", return_value=["8.8.8.8:5432"])
        self.policy = self.patch(networks, "enforce_network_policy")

    def request(self, network, extras=()):
        return self.sent_by(lambda: BeeClient.resolve_network(
            self.channel, network, client_id="c", extras=extras))

    def assert_answer(self, answer, network, extras):
        peer, = answer.peer_instances
        self.assertEqual([(u.ip, u.port) for s in peer.uri_slot for u in s.uri], [("8.8.8.8", 5432)])
        view = descriptor_file.catalog_view(extras=extras)
        for ours in (answer.network.protocol[0], peer.api.slot[0].protocol[0]):
            self.assertTrue(descriptor_file.equal(
                ours.protocol, answer.bibliography, network.protocol[0].protocol, view))
        self.assertTrue(any(d.parts[0].text == FOREIGN for d in answer.bibliography))

    def test_the_answer_does_not_depend_on_the_order_of_the_bibliography(self):
        network, extras = foreign_network()
        before = network.SerializeToString()
        self.assert_answer(BeeClient.resolve_network(
            self.channel, network, client_id="c", timeout=TIMEOUT, extras=extras), network, extras)
        self.assertEqual(network.SerializeToString(), before, "the network is of the caller")
        request = self.request(network, extras)
        descriptor_file.validate(request)
        for message in (request, reversed_bibliography(request)):
            self.assert_answer(self.send("ResolveNetwork", message), network, extras)
            # The name of the domain comes from its formal.
            self.assertEqual(self.seeds.call_args.args, ("celaut-instances", "db"))

    def test_the_policy_reads_the_domain_with_the_bibliography_of_the_request(self):
        from src.utils.network_policy import enforce_network_policy
        self.policy.side_effect = enforce_network_policy
        network, extras = foreign_network()
        request = self.request(network, extras)
        for message in (request, reversed_bibliography(request)):
            self.assert_answer(self.send("ResolveNetwork", message), network, extras)
        self.assertEqual(self.policy.call_count, 2)

    def test_a_bibliography_that_is_not_valid_is_refused(self):
        self.assert_refused("ResolveNetwork", self.request(*foreign_network()))
        self.policy.assert_not_called()

    def test_a_request_with_no_network_is_an_error(self):
        # bee-rpc sends nothing for an empty message, so the request must end.
        with self.assertRaises(grpc.RpcError) as caught:
            self.send("ResolveNetwork", celaut.NetworkResolutionRequest(), block_skip=False)
        self.assertIn("needs a Service.Network", caught.exception.details())

    def test_a_refusal_gives_the_unknown_formal_as_the_request_gave_it(self):
        from google.protobuf import any_pb2

        from src.gateway.unknown_formal import DETAILS_KEY
        from src.utils.network_policy import enforce_network_policy
        self.policy.side_effect = enforce_network_policy
        network, extras = foreign_network()
        network.domain.descriptor.CopyFrom(network.protocol[0].protocol)
        request = reversed_bibliography(self.request(network, extras))
        with self.assertRaises(grpc.RpcError) as caught:
            self.send("ResolveNetwork", request)
        self.assertEqual(caught.exception.code(), grpc.StatusCode.FAILED_PRECONDITION)
        details = dict(caught.exception.trailing_metadata())[DETAILS_KEY]
        detail = any_pb2.Any()
        detail.Pack(request.network.domain.descriptor)
        self.assertIn(detail.SerializeToString(), details)

    def test_the_question_to_the_peers_keeps_a_descriptor_that_is_not_in_the_contract(self):
        """A launch and a guest ask the peers with the network in catalog form and its extras."""
        from src.manager import network_discovery, pow_networks
        network, extras = foreign_network()
        self.patch(network_discovery, "peer_channel", return_value=self.channel)
        self.patch(network_discovery, "sc").get_peers_id.return_value = ["peer"]
        self.patch(networks, "_reachable", return_value=True)
        self.patch(networks, "hidden_mode", return_value=False)
        with patch("src.manager.manager.get_client_id_on_other_peer", return_value="c"):
            # The seed of the peer (this same server) is what the peer offers.
            self.seeds.side_effect = [[], ["8.8.8.8:5432"]]
            peer, = networks.resolve_network(network, extras=extras)
            self.assertEqual(networks._addresses_of([peer]), {("8.8.8.8", 5432)})
            self.seeds.side_effect = None
            self.assertEqual(
                pow_networks._peer_suggested_endpoints(network, extras),
                pow_networks._peer_suggested_endpoints(network_fixtures.network("db")))
            self.assertTrue(pow_networks._peer_suggested_endpoints(network, extras))

    def test_the_question_for_a_pow_network_keeps_the_extras(self):
        from src.manager import network_discovery, pow_networks
        ask_peers = self.patch(network_discovery, "ask_peers", return_value=[])
        self.patch(pow_networks, "_max_peers", return_value=0)
        _, extras = foreign_network()
        network = network_fixtures.network("pow:ergo", formal=(
            f"pow.block_id={'ab' * 32}\npow.min_cumulative_difficulty=1000\n"
            f"pow.rules={network_domain.rules_id('ergo')}"))
        networks.resolve_network(network, extras=extras)
        ask_peers.assert_called_once_with(network, extras=extras)


class ResourceAvailabilityTests(RpcCase):

    def setUp(self):
        super().setUp()
        self.patch(availability, "executes_locally", return_value=True)
        self.patch(availability.activity_window, "is_open", return_value=True)
        self.patch(query_cache, "availability_ttl", return_value=60)
        self.patch(availability, "availability_ttl", return_value=60)
        query_cache.QueryCache().invalidate("GetResourceAvailability")
        self.addCleanup(query_cache.QueryCache().invalidate, "GetResourceAvailability")
        self.computed = self.patch(availability, "get_architecture_availability",
                                   return_value={"can_execute": True})

    def question(self):
        question = celaut.ArchitectureResources()
        quantities.set_announcement(question, registry_pb2.Sysresources(
            mem_limit=4096, cpu_quota=50_000, cpu_period=100_000))
        return question

    def request(self):
        return self.sent_by(lambda: BeeClient.get_resource_availability(
            self.channel, self.question(), client_id="c"))

    def test_two_orders_are_one_question_of_the_cache(self):
        self.assertTrue(BeeClient.get_resource_availability(
            self.channel, self.question(), client_id="c", timeout=TIMEOUT).can_execute)
        request = self.request()
        descriptor_file.validate(request)
        for message in (request, reversed_bibliography(request)):
            self.assertTrue(self.send("GetResourceAvailability", message).can_execute)
        self.computed.assert_called_once()
        asked = quantities.announcement_of(self.computed.call_args.args[0])
        self.assertEqual((asked.mem_limit, asked.cpu_quota), (4096, 50_000))

    def test_a_bibliography_that_is_not_valid_is_refused(self):
        self.assert_refused("GetResourceAvailability", self.request())
        self.computed.assert_not_called()


class ArchitectureOfAContainerTests(unittest.TestCase):
    """The closure of an architecture is about 100 MB, so this test does not use the wire."""

    def test_the_architecture_is_read_in_the_two_orders(self):
        from src.utils.cost_functions.architecture_resources import question_of_container
        known = architecture_match.ANNOUNCED_FORMALS["linux/arm64"][0]
        request = celaut.ResourceAvailabilityRequest()
        request.container.architecture.CopyFrom(architecture_match.formal_descriptor(known))
        with_bibliography(request)
        questions = [question_of_container(r.container, r.bibliography)
                     for r in (request, reversed_bibliography(request))]
        self.assertEqual(questions[0], questions[1])
        self.assertEqual(architecture_match.canonical_of(questions[0].architecture), "linux/arm64")


class ServiceTunnelTests(RpcCase):

    def test_an_address_at_index_3_opens_the_tunnel(self):
        listener = socket.create_server(("127.0.0.1", 0))
        self.addCleanup(listener.close)
        port = listener.getsockname()[1]

        def echo():
            conn, _ = listener.accept()
            with conn:
                while data := conn.recv(1024):
                    conn.sendall(data)
        threading.Thread(target=echo, daemon=True).start()

        slot = network_fixtures.slot(port)
        policies.set_policy(slot.policies, policies.make(policies.TUNNEL_AUTH, b"address"))
        sc = self.patch(rpc_tunnel, "sc")
        sc.find_instance_by_uri.return_value = ("token", port)
        sc.get_internal_instance.return_value = stored_instance(celaut.Instance(
            api=celaut.Service.Api(slot=[slot]),
            uri_slot=[celaut.Instance.Uri_Slot(internal_port=port)]))
        sc.get_internal_ip.return_value = "127.0.0.1"
        sc.is_local_instance_hibernated.return_value = False
        with patch("src.manager.manager.spend_mu", return_value=True):
            replies = list(BeeClient.service_tunnel(self.channel, iter(
                [celaut.TunnelAddress(ip="203.0.113.5", port=18333), b"through"])))
        self.assertEqual(b"".join(c for c in replies if isinstance(c, bytes)), b"through")
        sc.find_instance_by_uri.assert_called_once_with("203.0.113.5", 18333)


if __name__ == "__main__":
    unittest.main()
