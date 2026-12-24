"""End-to-end test of the GetResourceAvailability wire path.

The two unit-test files around this one both mock the transport away:
`test_workload_admission` patches `check_resource_availability_on_peer`, and
`test_resource_availability_rpc_spec` only inspects the proto descriptor. Neither runs a
byte through it -- and the serialization pairing (the iterable's `serialize_to_buffer`
against the client's `indices_parser` + `partitions_message_mode_parser`) is exactly the
kind of thing that is silently wrong until a real peer is asked.

So this serves the real `GetResourceAvailabilityIterable` over a real grpc server -- with
TLS and this node's own certificate, as `serve.py` does -- and calls it with the real
`check_resource_availability_on_peer`, with only the *address lookup* patched. The peer
being asked is therefore this node itself: `peer_channel` verifies the certificate
against the `peer_id` it was handed (issue #257), so the id and the server have to
belong to the same node for the channel to come up at all. Requires bee_rpc, grpc and
cryptography; skipped where they are not installed.
"""
import unittest
from concurrent import futures
from unittest.mock import patch

try:
    import grpc
    from bee_rpc import client as bee  # noqa: F401

    from tests.config_bootstrap import load_example_config
    load_example_config()
    # Imported, not just checked: `peer_channel` resolves `generate_uris_by_peer_id`
    # out of this module at call time, so patching it requires the module object.
    from src.identity import grpc_transport
    from src.identity.node_identity import get_node_public_key_hex
    _MISSING = None
except Exception as exc:  # pragma: no cover - environment-dependent
    _MISSING = str(exc)

from protos import celaut_pb2 as celaut
from tests import architecture_helper
from protos import registry_pb2
from src.utils import quantities

# bee_rpc reads protobuf descriptor attributes that have changed across protobuf
# versions, so an installed bee_rpc is not necessarily a working one: some releases
# raise `AttributeError: ... no attribute 'label'` on protobuf >= 7 from inside
# `contain_blocks`, which every serialization reaches. That is an environment mismatch
# to skip over rather than a failure of the code under test -- but it is worth probing
# for the *capability* rather than version-checking a proxy for it, so a fixed bee_rpc
# on a modern protobuf actually runs these tests.
if _MISSING is None:
    try:
        list(bee.serialize_to_buffer(message_iterator=celaut.ResourceAvailability(can_execute=True)))
    except Exception as exc:  # pragma: no cover - environment-dependent
        _MISSING = f"installed bee_rpc cannot serialize with this protobuf: {exc!r}"


@unittest.skipIf(_MISSING, f"needs a working grpc/bee_rpc ({_MISSING})")
class ResourceAvailabilityRoundTripTests(unittest.TestCase):
    """One real server, one real client, one real Buffer stream between them."""

    ANSWERS = {}

    @classmethod
    def setUpClass(cls):
        from protos import celaut_pb2_grpc
        from src.gateway.iterables.resource_availability_iterable import (
            GetResourceAvailabilityIterable,
        )

        answers = cls.ANSWERS
        received = cls.RECEIVED = []

        # The iterable under test, wired to a stand-in for the local admission gate so
        # the test controls the answer without depending on the host's real memory.
        # client_gate.require_caller's local-instance lookup is also stood in for --
        # the peer being asked is this node itself (see the module docstring), which
        # is exactly the caller client_gate exempts, and doing it for real would need
        # a `local_instances` row this fixture has no reason to carry.
        class _Servicer(celaut_pb2_grpc.Gateway):
            def GetResourceAvailability(self, request_iterator, context, **kwargs):
                with patch(
                    "src.gateway.iterables.resource_availability_iterable.get_architecture_availability",
                    side_effect=lambda request: (
                        received.append(request) or answers
                    ),
                ), patch(
                    "src.gateway.client_gate.get_internal_service_id_by_uri",
                    return_value="self",
                ):
                    yield from GetResourceAvailabilityIterable(request_iterator, context)

        cls.server = grpc.server(futures.ThreadPoolExecutor(max_workers=2))
        celaut_pb2_grpc.add_GatewayServicer_to_server(_Servicer(), cls.server)
        # The peer-facing port, so the client dials what a peer would dial.
        cls.port = cls.server.add_secure_port(
            "127.0.0.1:0", grpc_transport.server_credentials()
        )
        cls.server.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.stop(None)

    def _ask(self, resources, peer_id=None, target=None):
        from src.utils.cost_functions.workload_admission import (
            check_resource_availability_on_peer,
        )
        uri = target or f"127.0.0.1:{self.port}"
        # Every RPC but GenerateClient carries a client_id (#428). Minting one needs a
        # known, available peer, which this node asking itself is not.
        with patch.object(
            grpc_transport,
            "generate_uris_by_peer_id",
            side_effect=lambda peer_id: iter([uri]),
        ), patch(
            "src.manager.manager.get_client_id_on_other_peer", return_value="client-1"
        ):
            return check_resource_availability_on_peer(
                peer_id or get_node_public_key_hex(), resources
            )

    def setUp(self):
        self.RECEIVED.clear()

    def test_a_yes_survives_the_round_trip(self):
        self.ANSWERS.clear()
        self.ANSWERS.update({"can_execute": True, "reason": ""})
        self.assertIs(self._ask(celaut.ArchitectureResources()), True)

    def test_a_no_survives_the_round_trip(self):
        self.ANSWERS.clear()
        self.ANSWERS.update({"can_execute": False, "reason": "not enough memory"})
        self.assertIs(self._ask(celaut.ArchitectureResources()), False)

    def test_the_declared_resources_arrive_intact(self):
        self.ANSWERS.clear()
        self.ANSWERS.update({"can_execute": True, "reason": ""})
        shape = registry_pb2.Sysresources(
            mem_limit=4 * 1024 ** 3, disk_space=40 * 1024 ** 3,
            cpu_quota=200000, cpu_period=100000,
        )
        shape.benchmark.add(key="int_ops_per_sec", value=500000)
        asked = celaut.ArchitectureResources()
        quantities.set_announcement(asked, shape)
        # The question is per architecture now (#459), and the requirement rides in
        # the minimum benchmark: both have to reach the peer.
        architecture_helper.set_architecture(asked, "linux/amd64")
        self._ask(asked)
        self.assertEqual(len(self.RECEIVED), 1)
        # Not just "an ArchitectureResources arrived" -- the same one, field for field. A partitioning
        # mismatch between the two sides shows up here as a truncated or empty message.
        self.assertEqual(self.RECEIVED[0], asked)

    def test_an_unreachable_peer_is_not_a_no(self):
        # None means "could not ask", which _workload_group_is_satisfiable must not read
        # as a refusal. A closed port is the cheapest way to produce it.
        answer = self._ask(celaut.ArchitectureResources(), target="127.0.0.1:1")
        self.assertIsNone(answer)

    def test_an_address_held_by_another_identity_is_not_a_no(self):
        # The address answers, and answers with a certificate that proves an identity --
        # just not the one we meant to ask. `peer_channel` refuses it, and being unable
        # to ask is None here too, never a "no" the admission gate would act on.
        self.ANSWERS.clear()
        self.ANSWERS.update({"can_execute": True, "reason": ""})
        answer = self._ask(celaut.ArchitectureResources(), peer_id="ab" * 32)
        self.assertIsNone(answer)


if __name__ == "__main__":
    unittest.main()
