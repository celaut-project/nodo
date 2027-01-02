"""A failed start keeps the charge, unless the failure is known to be the node's own (#923).

The starts are those of ``tests/test_single_charge.py``.
"""
import subprocess
import unittest
from unittest.mock import patch

from tests import test_single_charge as single
from tests import test_failed_start_stops as failed
from tests import test_offer_one_start as base

from src.gateway.launcher import failed_start  # noqa: E402
from src.utils import network as host_network  # noqa: E402
from src.utils.node_failure import node_failure_in  # noqa: E402
from src.virtualizers.architecture import NoUsableBackend  # noqa: E402
from src.virtualizers.microvm import build  # noqa: E402
from src.virtualizers.microvm import network as guest_network  # noqa: E402
from src.virtualizers.microvm import share_images  # noqa: E402
from src.virtualizers.microvm.errors import HostFailure, MicroVMError  # noqa: E402

launcher, local = base.launcher, base.local
INITIAL = failed.INITIAL


def no_address():
    return HostFailure("No available IPs in subnet 10.0.0.0/30")


class TheFailureIsTheNodes(single._Charged):
    def setUp(self):
        super().setUp()
        self.patch(local, "_no_free_address", return_value=False)

    def assert_given_back(self):
        self.assertEqual(self.funds(), base.FUNDS)
        self.assertEqual(self.open_charges(), [])
        self.assert_statement_is_clean()

    def fail_local(self, error, *peers):
        local.execute.side_effect = error
        with self.candidates("local", *peers), self.assertRaises(Exception):
            self.launch(initial_mu=INITIAL, outcome=self.outcome)
        return self.outcome

    def test_no_free_guest_address(self):
        self.assertTrue(self.fail_local(no_address()).nothing_ran())
        self.assert_given_back()

    def test_no_usable_virtualizer(self):
        with patch.object(local, "select_virtualizer",
                          side_effect=NoUsableBackend(arch="linux/arm64")):
            self.assertTrue(self.fail_local(None).nothing_ran())
        self.assert_given_back()

    def test_a_share_that_does_not_mount(self):
        """The check before the charge passes, and the mount fails after it (#1011)."""
        failed_mount = subprocess.CompletedProcess(
            [], 1, stdout="", stderr="share-mount: no free loop device")

        def execute(**_):
            with patch.object(share_images.subprocess, "run", return_value=failed_mount):
                share_images.mount("/shares", "a" * 64)

        self.assertTrue(self.fail_local(execute).nothing_ran())
        self.assert_given_back()

    def test_no_free_port(self):
        """The port of a father on the network of this node, before the guest."""
        with patch.object(local, "get_free_port",
                          side_effect=host_network.NodeFailure("No free port")) as port, \
                patch.object(local.utils, "get_network_name", return_value="lo"):
            self.assertTrue(self.fail_local(None).nothing_ran())
        port.assert_called()
        local.execute.assert_not_called()
        self.assert_given_back()

    def test_a_failure_that_is_not_known_to_be_the_nodes_keeps_the_charge(self):
        self.assertFalse(self.fail_local(MicroVMError("bad entrypoint")).nothing_ran())
        self.assert_charged(INITIAL)

    def test_one_refund_after_several_candidates(self):
        """The peers ran nothing: only the node's own failure left the charge."""
        with patch.object(self.peer, "start", side_effect=single._NothingRan("refused")), \
                patch.object(self.other, "start", side_effect=single._NothingRan("refused")):
            self.fail_local(no_address(), self.peer.signer.peer_id, self.other.signer.peer_id)
        self.assertEqual(self.asked.call_count, 2)
        self.assert_given_back()

    def test_a_dearer_candidate_then_one_refund(self):
        with patch.object(self.peer, "start", side_effect=single._NothingRan("refused")):
            self.assertGreater(self.peer_mu, INITIAL)
            self.fail_local(no_address(), self.peer.signer.peer_id)
        self.assert_given_back()

    def test_the_node_fails_after_an_unknown_failure(self):
        """A charge that an unknown failure left stays."""
        local.execute.side_effect = MicroVMError("bad entrypoint")
        self.patch(launcher, "delegate_execution", side_effect=RuntimeError("unknown"))
        self.fails("local", "peer")
        self.assert_charged(INITIAL)

    def test_a_node_failure_after_the_guest_ran_keeps_the_charge(self):
        def execute(on_guest, **_):
            on_guest()
            raise no_address()

        local.execute.side_effect = execute
        self.fails("local")
        self.assert_charged(INITIAL)


class ABuildThatFails(single._Charged):
    def fail_the_build(self, error):
        with patch.object(local, "build", side_effect=error), \
                self.candidates("local"), self.assertRaises(Exception):
            self.launch(initial_mu=INITIAL, outcome=self.outcome)

    def test_for_the_node_gives_the_charge_back(self):
        self.fail_the_build(HostFailure("no guest kernel"))
        self.assert_charged(0)
        self.assertEqual(self.open_charges(), [])

    def test_for_the_service_keeps_the_charge(self):
        self.fail_the_build(RuntimeError("bad read_mode"))
        self.assert_charged(INITIAL)

    def test_for_the_service_and_a_peer_that_ran_nothing(self):
        with patch.object(self.peer, "start", side_effect=single._NothingRan("refused")), \
                patch.object(local, "build", side_effect=RuntimeError("bad read_mode")):
            self.fails("local", "peer")
        self.assert_charged(INITIAL)
        self.assertEqual(self.open_charges(), [INITIAL])


class TheBuildSaysWhatIsTheNodes(unittest.TestCase):
    def test_no_guest_kernel(self):
        with patch.object(build, "KERNEL_PATHS", {}), self.assertRaises(HostFailure):
            build._validate_guest_assets("linux/arm64")

    def test_a_bad_security_configuration(self):
        with patch.object(build, "DEVICE_NODES_POLICY", "maybe"), \
                self.assertRaises(HostFailure):
            build._build_security_context("ab")

    def test_no_image_tool(self):
        with patch.object(build.subprocess, "run", side_effect=FileNotFoundError), \
                self.assertRaises(HostFailure):
            build._mkfs_erofs(None, None)


class TheSourcesSayThatTheyAreTheNodes(unittest.TestCase):
    def test_no_free_port(self):
        with patch.object(host_network, "_is_port_free", return_value=False), \
                self.assertRaises(host_network.NodeFailure):
            host_network.get_free_port([{"START": 1, "END": 2}])

    def test_the_host_preflight(self):
        with patch.object(guest_network, "ensure_command_available",
                          side_effect=MicroVMError("no ip")), \
                patch.object(guest_network, "NETWORK_MODE", "tap_bridge"), \
                self.assertRaises(HostFailure):
            guest_network.preflight()

    def test_no_free_guest_address(self):
        with patch.object(guest_network, "used_ips", return_value={"10.0.0.2"}), \
                patch.object(guest_network, "_probe_held_ips", return_value=set()), \
                patch.object(guest_network, "reserved_ip", return_value=None), \
                patch.object(guest_network, "NETWORK_SUBNET", "10.0.0.0/30"), \
                patch.object(guest_network, "NETWORK_GATEWAY_IP", "10.0.0.1"), \
                self.assertRaisesRegex(HostFailure, "No available IPs"):
            guest_network.deterministic_ip_and_mac("a" * 32)

    def test_a_wrapped_cause_is_found(self):
        try:
            try:
                raise NoUsableBackend(arch="x")
            except Exception as e:
                raise MicroVMError(str(e)) from e
        except MicroVMError as wrapped:
            self.assertTrue(node_failure_in(wrapped))


if __name__ == "__main__":
    unittest.main()
