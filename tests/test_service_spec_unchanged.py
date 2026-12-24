"""`Service` and `Configuration` do not change for the closing policy (issue #344).

The closing policy belongs to the node, not to the service: a new field in `Service` would
change the hash that is the id of a service. This test pins the fields as they were.
"""
import unittest

IMPORT_ERROR = None
try:
    from protos import celaut_pb2
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc

# The contract (#699): `schema` is field 1, the fields before it move by one, and
# `bibliography` is field 8.
SERVICE = [("schema", 1), ("prose", 2), ("container", 3), ("api", 4), ("network", 5),
           ("possible_environment_workload", 6), ("initial_environment_workload", 7),
           ("bibliography", 8)]
# `offer` is the signed offer that a start carries (#657), and `policies` the settings
# of the start (#699). `bibliography` holds what they name (#784). Not the closing policy, and `Configuration` is not part of the
# hash of a service.
CONFIGURATION = [("environment_variables", 1), ("initial_mu", 2), ("policies", 3),
                 ("offer", 4), ("bibliography", 5)]


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class ServiceSpecUnchangedTests(unittest.TestCase):
    def _fields(self, message):
        return [(f.name, f.number) for f in message.DESCRIPTOR.fields]

    def test_service_has_no_new_field(self):
        self.assertEqual(self._fields(celaut_pb2.Service), SERVICE)

    def test_configuration_has_no_new_field(self):
        self.assertEqual(self._fields(celaut_pb2.Configuration), CONFIGURATION)

    def test_the_bytes_of_a_fixed_service_are_the_same(self):
        service = celaut_pb2.Service(prose="fixed")
        service.container.architecture.parts.add().text = b"linux/amd64"
        self.assertEqual(service.SerializeToString(deterministic=True).hex(),
                         # prose is field 2 and container field 3 (#699).
                         "120566697865641a110a0f0a0d0a0b6c696e75782f616d643634")


if __name__ == "__main__":
    unittest.main()
