import unittest
from unittest.mock import patch

IMPORT_ERROR = None
try:
    from protos import celaut_pb2 as celaut
    from src.identity.transport_stack import layers_of_stack, transport_descriptor
    from src.virtualizers import firewall as vm_firewall
    from src.virtualizers.microvm import firewall as ch_firewall
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc
    celaut = None  # type: ignore[assignment]
    vm_firewall = None  # type: ignore[assignment]
    ch_firewall = None  # type: ignore[assignment]


def _slot(port, transport_tags):
    """A slot with one root for each transport: the formal of the contract for the ones
    that this node knows, and a formal that it does not know for the others."""
    slot = celaut.Service.Api.Slot(port=port)
    for tag in transport_tags:
        descriptor = transport_descriptor(tag)
        if not descriptor.formal:
            # A transport of a formal that this node does not know.
            descriptor.formal.add().text = f"class=protocol\nname={tag}".encode("utf-8")
        slot.protocol.extend(layers_of_stack([descriptor]))
    return slot


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class TransportResolverTests(unittest.TestCase):
    def test_missing_transport_is_strict_error(self):
        slot = celaut.Service.Api.Slot(port=8080)
        with self.assertRaisesRegex(ValueError, "missing required transport"):
            vm_firewall.resolve_slot_transport_protocols(slot, context="[TEST]")

    def test_tcp_transport_is_resolved_by_its_formal_not_its_tag(self):
        # The formal decides (REASON 2.5): a tag in other letters does not change it.
        slot = _slot(8080, ["tcp"])
        slot.protocol[0].protocol.tags[:] = ["TCP"]
        protocol = vm_firewall.resolve_slot_transport_protocols(slot, context="[TEST]")
        self.assertEqual(protocol, vm_firewall.TransportProtocol.TCP)

    def test_udp_transport_is_resolved(self):
        slot = _slot(8080, ["udp"])
        protocol = vm_firewall.resolve_slot_transport_protocols(slot, context="[TEST]")
        self.assertEqual(protocol, vm_firewall.TransportProtocol.UDP)

    def test_unsupported_transport_is_ignored(self):
        slot = _slot(8080, ["sctp"])
        messages = []
        protocol = vm_firewall.resolve_slot_transport_protocols(
            slot,
            logger_fn=messages.append,
            context="[TEST]",
        )
        self.assertIsNone(protocol)
        self.assertTrue(any("unsupported" in message.lower() for message in messages))

    def test_mixed_supported_and_unsupported_transport_keeps_supported(self):
        slot = _slot(8080, ["tcp", "sctp"])
        messages = []
        protocol = vm_firewall.resolve_slot_transport_protocols(
            slot,
            logger_fn=messages.append,
            context="[TEST]",
        )
        self.assertEqual(protocol, vm_firewall.TransportProtocol.TCP)
        self.assertTrue(any("unsupported" in message.lower() for message in messages))

    def test_multiple_supported_transport_families_is_error(self):
        slot = _slot(8080, ["tcp", "udp"])
        with self.assertRaisesRegex(ValueError, "single transport"):
            vm_firewall.resolve_slot_transport_protocols(slot, context="[TEST]")


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class TransportFirewallApplicationTests(unittest.TestCase):
    def _instance_with_transport(self, transport_tags):
        slot = _slot(80, transport_tags)
        uri_slot = celaut.Instance.Uri_Slot(
            internal_port=80,
            uri=[celaut.Uri(ip="1.1.1.1", port=80)],
        )
        return celaut.Instance(
            api=celaut.Service.Api(slot=[slot]),
            uri_slot=[uri_slot],
        )

    def test_ch_firewall_applies_supported_transport_in_mixed_tags(self):
        instance = self._instance_with_transport(["tcp", "sctp"])
        with patch.object(ch_firewall, "allow_connection", return_value=True) as allow_connection_mock:
            result = ch_firewall.allow_connection_to_instance(
                vmachine_id="vm-1",
                instance=instance,
                source_ip="192.168.200.10",
                bibliography=None,  # The slot is in catalog form.
            )
        self.assertTrue(result)
        allow_connection_mock.assert_called_once_with(
            vmachine_id="vm-1",
            ip="1.1.1.1",
            port=80,
            protocol=vm_firewall.TransportProtocol.TCP,
            source_ip="192.168.200.10",
        )


if __name__ == "__main__":
    unittest.main()
