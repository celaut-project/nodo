import unittest
from unittest.mock import patch

IMPORT_ERROR = None
try:
    from tests.config_bootstrap import load_example_config
    # The database and the storage of the test, never those of a node on this machine.
    load_example_config()
    from protos import celaut_pb2 as celaut
    from tests.bibliography_helper import stored_instance
    from tests import network_fixtures
    from src.manager import manager
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc
    celaut = None  # type: ignore[assignment]
    manager = None  # type: ignore[assignment]


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class ManagerTransportCleanupTests(unittest.TestCase):
    def test_stop_instance_removes_rules_using_slot_transport(self):
        instance = celaut.Instance(
            api=celaut.Service.Api(
                slot=[
                    network_fixtures.slot(port=8080, transport="udp")
                ]
            ),
            uri_slot=[
                celaut.Instance.Uri_Slot(
                    internal_port=8080,
                    uri=[celaut.Uri(ip="1.1.1.1", port=53)],
                )
            ],
        )
        serialized_instance = stored_instance(instance)

        with patch.object(manager.sc, "internal_instance_exists", side_effect=lambda id: id in {"svc", "father"}), patch.object(
            manager, "kill", return_value=True
        ), patch.object(
            manager.sc, "get_internal_father_id", return_value="father"
        ), patch.object(
            manager.sc, "get_internal_instance", return_value=serialized_instance
        ), patch.object(
            manager.sc, "settle_stop", return_value=42
        ), patch.object(
            manager.sc, "account_exists", return_value=True
        ), patch.object(
            manager.dead_instances, "write_death_record"
        ), patch.object(
            manager, "remove_firewall_rule", return_value=True
        ) as remove_rule_mock:
            refund = manager.stop_instance("svc", reason="father_stop")

        self.assertEqual(refund, 42)
        remove_rule_mock.assert_called_once_with(
            vmachine_id="father",
            ip="1.1.1.1",
            port=53,
            protocol=manager.TransportProtocol.UDP,
        )


if __name__ == "__main__":
    unittest.main()
