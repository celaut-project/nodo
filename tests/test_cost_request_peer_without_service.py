"""A cost request to a peer that does not have the service gets the reason at once (#872).

A real gRPC server and real bee_rpc framing, with the input side of
``GetServiceEstimatedCost``. The request has only the hashes of the service, as
``SEND_ONLY_HASHES_ASKING_COST`` sends it.
"""
import os
from concurrent import futures
from unittest.mock import patch

from tests.own_process import in_own_process

TIMEOUT_S = 8


@in_own_process
def test_the_caller_gets_the_reason_and_not_the_deadline(tmp_path):
    import grpc
    from bee_rpc.utils import modify_env

    from tests.config_bootstrap import load_example_config
    load_example_config()

    from protos import celaut_pb2 as celaut
    from protos import celaut_pb2_grpc, registry_pb2
    from src.balancers.execution_balancer import execution_balancer as balancer
    from src.gateway.gateway import Gateway
    from src.gateway.iterables import abstract_input_service_iterable as input_iterable
    from src.identity.grpc_transport import node_channel, server_credentials
    from src.identity.node_identity import get_node_public_key_hex
    from src.identity.tls_identity import certificate_and_key
    from src.utils.hashing import get_configured_hash_id

    for name in ("registry", "cache", "blocks"):
        (tmp_path / name).mkdir()
    modify_env(cache_dir=str(tmp_path / "cache") + os.sep,
               block_dir=str(tmp_path / "blocks") + os.sep)

    class Probe(input_iterable.AbstractInputServiceIterable):
        RPC = "GetServiceEstimatedCost"

        def final(self):
            pass

    class PeerWithoutService(Gateway):
        def GetServiceEstimatedCost(self, request_iterator, context, **kwargs):
            yield from Probe(request_iterator, context)

    from src.gateway import client_gate
    # This process is only for this test (in_own_process).
    client_gate.require_caller = lambda context, client_id="": client_id

    certificate_and_key.cache_clear()
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=2))
    celaut_pb2_grpc.add_GatewayServicer_to_server(PeerWithoutService(), server)
    port = server.add_secure_port("127.0.0.1:0", server_credentials())
    server.start()
    channel = node_channel(f"127.0.0.1:{port}", expected_peer_id=get_node_public_key_hex())

    metadata = registry_pb2.Metadata()
    metadata.hashtag.hash.add(type=get_configured_hash_id(), value=b"\x01" * 32)
    errors = []
    try:
        with patch.object(input_iterable, "REGISTRY", str(tmp_path / "registry") + os.sep), \
                patch.object(balancer, "SEND_ONLY_HASHES_ASKING_COST", True), \
                patch.object(balancer, "_timeout_for_cost_request", lambda: TIMEOUT_S), \
                patch.object(balancer, "peer_quote_ttl", lambda: 0), \
                patch.object(balancer, "matching_payment_system", lambda peer_id: None), \
                patch.object(balancer, "configuration_for_peer",
                             lambda configuration, **_: celaut.Configuration()), \
                patch.object(balancer, "get_client_id_on_other_peer", lambda **_: "client"), \
                patch.object(balancer, "peer_channel", lambda peer_id: channel), \
                patch.object(balancer, "_log_cost_request_exception",
                             lambda peer_id, exc: errors.append(exc)):
            assert balancer.estimate_cost_on_peer(
                "peer", registry_pb2.Resources(), metadata, celaut.Configuration()) is None
    finally:
        channel.close()
        server.stop(0)

    assert errors, "the request did not fail"
    assert "does not have the service" in str(errors[0]), str(errors[0])
