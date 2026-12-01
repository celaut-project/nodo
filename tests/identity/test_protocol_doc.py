"""Every RPC, message and field of ``celaut.proto`` has a description (``protocol_doc``).

The descriptions come from the comments of ``celaut.proto`` and no other place, and
``protos/celaut_doc.binpb`` is current. The ``celaut-gateway`` layer is a file of the
contract: its prose is the prose of the file, and it does not copy the comments.
"""
import os
import subprocess
import sys
import tempfile
import unittest

IMPORT_ERROR = None
try:
    from tests.config_bootstrap import load_example_config
    load_example_config()
    from google.protobuf import descriptor_pb2
    from protos import celaut_pb2
    from protos.gateway_bee import GATEWAY_RPCS
    from src.identity import protocol_doc, transport_stack
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc

PROTO_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "contract")


def _without_source_info(file):
    """``file`` as the gencode has it: no comments and no ``json_name``."""
    copy = descriptor_pb2.FileDescriptorProto()
    copy.CopyFrom(file)
    copy.ClearField("source_code_info")

    def clear(messages):
        for message in messages:
            for field in message.field:
                field.ClearField("json_name")
            clear(message.nested_type)

    clear(copy.message_type)
    return copy


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class CoverageTests(unittest.TestCase):
    def test_every_message_field_and_rpc_has_a_description(self):
        self.assertEqual(protocol_doc.undescribed(), [])

    def test_the_doc_descriptor_has_the_schema_of_the_gencode(self):
        # Run bash/generate_protos.sh after a change to celaut.proto.
        gencode = descriptor_pb2.FileDescriptorProto()
        gencode.ParseFromString(celaut_pb2.DESCRIPTOR.serialized_pb)
        self.assertEqual(
            _without_source_info(protocol_doc.load_file_descriptor()),
            _without_source_info(gencode),
        )

    def test_the_doc_descriptor_has_the_comments_of_celaut_proto(self):
        # Also run bash/generate_protos.sh after a change to a comment only.
        try:
            import grpc_tools  # noqa: F401
        except ImportError:
            self.skipTest("grpcio-tools is not installed")
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "celaut_doc.binpb")
            subprocess.run(
                [sys.executable, "-m", "grpc_tools.protoc", f"-I{PROTO_DIR}",
                 "--include_source_info", f"--descriptor_set_out={out}",
                 os.path.join(PROTO_DIR, "celaut.proto"),
                 "--experimental_allow_proto3_optional"],
                check=True,
            )
            fresh = protocol_doc.load_file_descriptor(out)
        committed = protocol_doc.load_file_descriptor()
        self.assertEqual(
            {tuple(l.path): l.leading_comments for l in fresh.source_code_info.location},
            {tuple(l.path): l.leading_comments for l in committed.source_code_info.location},
        )


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class GatewayProseTests(unittest.TestCase):
    def setUp(self):
        self.prose = transport_stack.gateway_component()[1]

    def test_each_rpc_has_a_description_in_the_proto(self):
        for name in GATEWAY_RPCS:
            with self.subTest(rpc=name):
                self.assertTrue(protocol_doc.method_prose("Gateway", name))

    def test_the_prose_is_the_prose_of_the_file(self):
        # The layer is a file of the contract (INDEX.md part 2). The code holds no copy.
        from src.utils import descriptor_file
        path = os.path.join(
            descriptor_file.ROOT, "protocols/address/celaut-gateway.descriptor"
        )
        self.assertEqual(self.prose, descriptor_file.read(path).prose)

    def test_the_prose_does_not_copy_the_comments_of_the_proto(self):
        # The proto is a document that the schema names. The layer does not repeat it.
        for name in GATEWAY_RPCS:
            with self.subTest(rpc=name):
                self.assertNotIn(protocol_doc.method_prose("Gateway", name), self.prose)

    def test_the_prose_is_not_part_of_formal(self):
        # The descriptions are for a reader. A reworded comment must not change what
        # nodes compare.
        formal = transport_stack.gateway_component()[2].decode()
        self.assertNotIn(protocol_doc.descriptions()["celaut.Client.client_id"], formal)


if __name__ == "__main__":
    unittest.main()
