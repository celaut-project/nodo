"""The report of ``nodo inspect`` and ``nodo execute`` with the messages that the node reads.

The other tests of these commands replace the report, so they did not see that it read a
field that ``Metadata`` does not have (nodo#844).
"""
import unittest
from unittest.mock import patch

try:
    from protos import celaut_pb2 as celaut, registry_pb2
    from src.commands import inspect_service
    IMPORT_ERROR = None
except Exception as error:  # pragma: no cover
    IMPORT_ERROR = error


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class ReadReportTests(unittest.TestCase):
    def test_a_service_of_the_registry_has_a_report(self):
        with patch.object(inspect_service, "get_id", return_value="ab" * 32), \
                patch.object(inspect_service, "read_metadata_from_disk",
                             return_value=registry_pb2.Metadata()), \
                patch.object(inspect_service, "load_service_from_disk",
                             return_value=celaut.Service()), \
                patch.object(inspect_service, "is_partial", return_value=False), \
                patch.object(inspect_service, "getsize", return_value=1):
            report = inspect_service.read_report("ab" * 32)
        self.assertTrue(report["sections"])


if __name__ == "__main__":
    unittest.main()
