"""The details of a refusal for an unknown formal (#738).

The layer ``celaut-gateway`` (key ``error.unknown_formal``): the status of the refusal has
the trailer ``grpc-status-details-bin``, a ``google.rpc.Status`` with one ``Any`` of
``celaut.Descriptor`` for each formal that the node does not know.
"""
import unittest
from concurrent import futures

from tests import network_fixtures

IMPORT_ERROR = None
try:
    import grpc
    from google.protobuf import any_pb2, descriptor_pb2, descriptor_pool, message_factory

    from protos import celaut_pb2 as celaut
    from src.gateway import unknown_formal
    from src.utils import network_policy as np
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc


def _unknown(tag: str):
    """A network whose domain has a formal that no kind of the node has."""
    descriptor = celaut.Descriptor(tags=[tag])
    descriptor.formal.add().text = f"name={tag}".encode()
    return celaut.Service.Network(domain=celaut.Policy(descriptor=descriptor))


def _status_class():
    """``google.rpc.Status``, built from its fields: the client reads the trailer with it."""
    file = descriptor_pb2.FileDescriptorProto(
        name="test_google_rpc_status.proto", package="google.rpc", syntax="proto3",
        dependency=["google/protobuf/any.proto"])
    message = file.message_type.add(name="Status")
    F = descriptor_pb2.FieldDescriptorProto
    message.field.add(name="code", number=1, type=F.TYPE_INT32, label=F.LABEL_OPTIONAL)
    message.field.add(name="message", number=2, type=F.TYPE_STRING, label=F.LABEL_OPTIONAL)
    message.field.add(name="details", number=3, type=F.TYPE_MESSAGE, label=F.LABEL_REPEATED,
                      type_name=".google.protobuf.Any")
    pool = descriptor_pool.DescriptorPool()
    pool.AddSerializedFile(any_pb2.DESCRIPTOR.serialized_pb)
    pool.Add(file)
    return message_factory.GetMessageClass(pool.FindMessageTypeByName("google.rpc.Status"))


def _descriptors(status_bytes: bytes):
    status = _status_class()()
    status.ParseFromString(status_bytes)
    out = []
    for detail in status.details:
        assert detail.type_url == "type.googleapis.com/celaut.Descriptor", detail.type_url
        out.append(celaut.Descriptor.FromString(detail.value))
    return status, out


@unittest.skipIf(IMPORT_ERROR is not None, f"imports unavailable: {IMPORT_ERROR}")
class UnknownFormalDetailsTests(unittest.TestCase):

    def _rejection(self, networks):
        with self.assertRaises(np.NetworkPolicyRejection) as ctx:
            np.enforce_network_policy(networks=networks, policy=np.NetworkPolicy())
        return ctx.exception

    def test_one_unknown_formal_gives_one_any(self):
        net = _unknown("first")
        e = self._rejection([network_fixtures.network("*"), net])
        status, descriptors = _descriptors(
            unknown_formal.status_details(unknown_formal.CODE, str(e), e.unknown_formals))
        self.assertEqual(descriptors, [net.domain.descriptor])
        self.assertEqual(status.code, unknown_formal.CODE.value[0])
        self.assertEqual(status.message, str(e))

    def test_two_unknown_formals_give_two_any(self):
        first, second = _unknown("first"), _unknown("second")
        e = self._rejection([first, second])
        _, descriptors = _descriptors(
            unknown_formal.status_details(unknown_formal.CODE, str(e), e.unknown_formals))
        self.assertEqual(descriptors, [first.domain.descriptor, second.domain.descriptor])

    def test_a_known_kind_has_no_details(self):
        with self.assertRaises(np.NetworkPolicyRejection) as ctx:
            np.enforce_network_policy(networks=[network_fixtures.network("google.com")],
                                      policy=np.NetworkPolicy(blacklist=["google.com"]))
        self.assertEqual(ctx.exception.unknown_formals, [])

    def test_a_grpcio_client_reads_the_details(self):
        first, second = _unknown("first"), _unknown("second")
        refusal = self._rejection([first, second])

        def handler(request, context):
            unknown_formal.refuse(context, str(refusal), refusal.unknown_formals)

        server = grpc.server(futures.ThreadPoolExecutor(max_workers=1))
        server.add_generic_rpc_handlers((grpc.method_handlers_generic_handler(
            "test.Refuse", {"Call": grpc.unary_unary_rpc_method_handler(handler)}),))
        port = server.add_insecure_port("127.0.0.1:0")
        server.start()
        try:
            with grpc.insecure_channel(f"127.0.0.1:{port}") as channel:
                call = channel.unary_unary("/test.Refuse/Call")
                with self.assertRaises(grpc.RpcError) as ctx:
                    call(b"", timeout=10)
        finally:
            server.stop(None)
        error = ctx.exception
        self.assertEqual(error.code(), unknown_formal.CODE)
        trailer = dict(error.trailing_metadata())[unknown_formal.DETAILS_KEY]
        status, descriptors = _descriptors(trailer)
        self.assertEqual(status.code, error.code().value[0])
        self.assertEqual(status.message, error.details())
        self.assertEqual(descriptors, [first.domain.descriptor, second.domain.descriptor])


if __name__ == "__main__":
    unittest.main()
