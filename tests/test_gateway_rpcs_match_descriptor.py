"""protos/gateway_bee.GATEWAY_RPCS gives the rpc.* lines of the layer celaut-gateway.

contract/scripts/gateway.py writes each line with protos.gateway_bee.rpc_line.

The server and the client read the table. The layer that every address announces is the
file contract/descriptors/protocols/address/celaut-gateway.descriptor. Both must give the
same type at each bee-rpc index, in each direction, and the same kind of authentication.
"""
import os
import unittest

from src.utils import descriptor_file as df

IMPORT_ERROR = None
try:
    from protos import celaut_pb2
    from protos.gateway_bee import AUTH_KINDS, GATEWAY_RPCS, rpc_line
    from contract.scripts import gateway
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc


def _objects(table) -> str:
    return ", ".join(
        f"index {i} is {'bytes' if t is bytes else t.DESCRIPTOR.full_name}"
        for i, t in sorted(table.items())
    )


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing dependencies: {IMPORT_ERROR}")
class GatewayRpcTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        formal = df.read(gateway.PATH).formal.decode()
        cls.pairs = dict(line.split("=", 1) for line in formal.split("\n"))

    def test_the_table_and_the_layer_have_the_same_rpcs(self):
        layer = {k[len("rpc."):] for k in self.pairs
                 if k.startswith("rpc.") and not k.endswith(".doc")}
        self.assertEqual(set(GATEWAY_RPCS), layer)
        self.assertEqual(
            set(GATEWAY_RPCS),
            {m.name for m in celaut_pb2.DESCRIPTOR.services_by_name["Gateway"].methods},
        )

    def test_each_rpc_has_the_same_indices_and_the_same_authentication(self):
        for name, rpc in GATEWAY_RPCS.items():
            with self.subTest(rpc=name):
                self.assertEqual(self.pairs[f"rpc.{name}"], rpc_line(name))
                self.assertEqual(
                    rpc_line(name),
                    f"the client sends objects with these types: {_objects(rpc.input)}; "
                    f"the server sends objects with these types: {_objects(rpc.output)}; "
                    f"the authentication is auth.{rpc.auth}",
                )

    def test_each_kind_of_authentication_is_known(self):
        for name, rpc in GATEWAY_RPCS.items():
            with self.subTest(rpc=name):
                self.assertIn(rpc.auth, AUTH_KINDS)

    def test_the_layer_defines_each_kind_that_an_rpc_uses_and_no_other(self):
        # An auth.<kind> line says what the node checks for the kind.
        declared = {k[len("auth."):] for k in self.pairs if k.startswith("auth.")}
        self.assertEqual(declared, {rpc.auth for rpc in GATEWAY_RPCS.values()})


if __name__ == "__main__":
    unittest.main()
