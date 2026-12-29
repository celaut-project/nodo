"""A guest cannot use an address that is not its own (#939).

Each rule of a guest matches its IPv4 address, and the gateway identifies an instance
by it. These tests run the real ``create_tap`` and the real firewall backends in
network namespaces, and send real packets. A veth replaces the tap: it is the same
bridge port, with no hypervisor behind it. No test reads or writes the firewall of
the host, and all are skipped where the kernel does not give a namespace.
"""
import os
import shutil
import subprocess
import sys
import unittest
from unittest.mock import patch

from src.utils.firewall import policy
from src.utils.firewall.backends import IptablesBackend, NftBackend
from src.virtualizers.microvm import firewall, host, network

BRIDGE = network.NETWORK_BRIDGE_NAME
GATEWAY = network.NETWORK_GATEWAY_IP
SUBNET = network.ip_network()
A_IP, B_IP, FREE_IP = (str(SUBNET.network_address + n) for n in (10, 11, 50))
A_MAC, B_MAC = "02:00:00:00:00:0a", "02:00:00:00:00:0b"
OUTSIDE = "198.51.100.2"
PORT = 50051

SERVER = f"""
import socket, threading
six = socket.socket(socket.AF_INET6, socket.SOCK_DGRAM)
six.bind(("::", {PORT}))
def datagrams():
    while True:
        print("ipv6", six.recvfrom(100)[0].decode(), flush=True)
threading.Thread(target=datagrams, daemon=True).start()
server = socket.socket()
server.bind(("0.0.0.0", {PORT}))
server.listen()
print("ready", flush=True)
while True:
    peer, address = server.accept()
    peer.send(address[0].encode())
    peer.close()
"""

CLIENT = """
import socket, sys
client = socket.socket()
client.settimeout(2)
try:
    client.bind((sys.argv[1], 0))
    client.connect((sys.argv[2], int(sys.argv[3])))
    print(client.recv(100).decode())
except OSError:
    print("")
"""


class _Namespace:
    """A process that holds a network namespace, inside the user namespace of the test."""

    def __init__(self, outer=None):
        enter = outer.enter if outer else []
        new = ["unshare", "-n"] if outer else ["unshare", "-rn"]
        self.process = subprocess.Popen(
            [*enter, *new, "sh", "-c", "echo ready; exec sleep 300"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
        )
        self.ready = self.process.stdout.readline().strip() == "ready"
        self.pid = self.process.pid
        self.enter = ["nsenter", "-U", "-n", "--preserve-credentials", "-t", str(self.pid)]

    def run(self, command, check=True, **_):
        # nsenter fails if the namespace is gone: a command never goes to the host.
        return subprocess.run(
            [*self.enter, *map(str, command)], capture_output=True, text=True, check=check,
        )

    def stop(self):
        self.process.kill()
        self.process.wait()
        self.process.stdout.close()


class Scenarios:
    backend_class = None

    def setUp(self):
        tools = ("unshare", "nsenter", "ip", "bridge", "sysctl", "ping", "nft", "iptables")
        if not all(shutil.which(tool) for tool in tools):
            self.skipTest("a network tool is missing")
        self.host = self._namespace()
        self.backend = self.backend_class(run=lambda c: self.host.run(c, check=False))
        for target, name, value in (
            (network, "run", self._node_run),
            (host, "run", self._node_run),
            (firewall, "backend", lambda: self.backend),
        ):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

        self.host.run(["ip", "link", "set", "lo", "up"])
        self._node_start()
        self.peers = {}
        self.a, self.tap_a = self._guest("a", A_IP, A_MAC)
        self.b, self.tap_b = self._guest("b", B_IP, B_MAC)
        # Guest a has all egress. Guest b has none.
        self.backend.ensure(policy.allow_all_egress_rule("a", A_IP))
        self._outside()
        self.server = subprocess.Popen(
            [*self.host.enter, sys.executable, "-c", SERVER], stdout=subprocess.PIPE, text=True,
        )
        self.addCleanup(self._stop_server)
        self.assertEqual(self.server.stdout.readline().strip(), "ready")

    def _namespace(self, outer=None):
        namespace = _Namespace(outer)
        self.addCleanup(namespace.stop)
        if not namespace.ready:
            self.skipTest("the kernel does not give a network namespace")
        return namespace

    def _node_run(self, command, check=True, **_):
        """A command of the node, in the namespace of the host. A veth replaces the tap."""
        if command[:3] == ["ip", "tuntap", "add"]:
            tap = command[4]
            command = ["ip", "link", "add", tap, "type", "veth", "peer", "name", "eth0",
                       "netns", str(self.next_guest.pid)]
        return self.host.run(command, check=check)

    def _node_start(self):
        """What the node does before each launch. A restart does it again."""
        network.ensure_guest_bridge()
        network.ensure_guest_l2_isolation()
        self.host.run(["sysctl", "-w", "net.ipv4.ip_forward=1"])
        network.disable_bridge_ipv6()
        self.backend.ensure(policy.masquerade_rule(SUBNET.with_prefixlen))
        self.backend.ensure_first(policy.forward_related_established_rule())

    def _guest(self, vm_id, ip, mac):
        guest = self.next_guest = self._namespace(self.host)
        tap = network.create_tap(vm_id, ip, mac)
        for rule in policy.block_all_rules(vm_id, ip):
            self.backend.ensure(rule)
        for command in (
            ["ip", "link", "set", "lo", "up"],
            ["ip", "link", "set", "eth0", "address", mac],
            ["ip", "addr", "add", f"{ip}/{SUBNET.prefixlen}", "dev", "eth0"],
            ["ip", "link", "set", "eth0", "up"],
            ["ip", "route", "add", "default", "via", GATEWAY],
        ):
            guest.run(command)
        return guest, tap

    def _outside(self):
        outside = self._namespace(self.host)
        self.host.run(["ip", "link", "add", "up0", "type", "veth", "peer", "name", "eth0",
                       "netns", str(outside.pid)])
        for command in (["ip", "addr", "add", "198.51.100.1/24", "dev", "up0"],
                        ["ip", "link", "set", "up0", "up"],
                        ["ip", "addr", "add", "fd00::1/64", "dev", "up0", "nodad"]):
            self.host.run(command)
        outside.run(["ip", "addr", "add", f"{OUTSIDE}/24", "dev", "eth0"])
        outside.run(["ip", "link", "set", "eth0", "up"])

    def _stop_server(self):
        if self.server.poll() is None:
            self.server.kill()
        self.server.wait()
        self.server.stdout.close()

    # --- what a guest does ---------------------------------------------------

    def ping(self, guest, source):
        return guest.run(["ping", "-c1", "-W1", "-I", source, OUTSIDE], check=False).returncode == 0

    def seen_by_the_gateway(self, guest, source):
        """The address that the host reads for a connection, or '' if there is none."""
        return guest.run([sys.executable, "-c", CLIENT, source, GATEWAY, PORT]).stdout.strip()

    def host_mac_of(self, ip):
        words = self.host.run(["ip", "neigh", "show", ip]).stdout.split()
        return words[words.index("lladdr") + 1]

    def take_address(self, ip):
        self.b.run(["ip", "addr", "add", f"{ip}/32", "dev", "eth0"])
        # ARP from this address, so that the host learns it.
        self.b.run(["ping", "-c1", "-W1", "-I", ip, GATEWAY], check=False)

    def take_mac(self, mac):
        self.b.run(["ip", "link", "set", "eth0", "down"])
        self.b.run(["ip", "link", "set", "eth0", "address", mac])
        self.b.run(["ip", "link", "set", "eth0", "up"])
        self.b.run(["ip", "route", "replace", "default", "via", GATEWAY])

    def assert_guests_keep_their_own_traffic(self):
        self.assertTrue(self.ping(self.a, A_IP))
        self.assertEqual(self.seen_by_the_gateway(self.a, A_IP), A_IP)
        self.assertEqual(self.seen_by_the_gateway(self.b, B_IP), B_IP)
        self.assertFalse(self.ping(self.b, B_IP))

    # --- the tests -----------------------------------------------------------

    def test_each_guest_keeps_its_own_traffic(self):
        self.assert_guests_keep_their_own_traffic()

    def test_an_address_with_no_guest_reaches_nothing(self):
        self.take_address(FREE_IP)
        self.assertFalse(self.ping(self.b, FREE_IP))
        self.assertEqual(self.seen_by_the_gateway(self.b, FREE_IP), "")

    def test_the_address_of_a_different_guest_reaches_nothing(self):
        self.assertTrue(self.ping(self.a, A_IP))
        self.take_address(A_IP)
        self.assertFalse(self.ping(self.b, A_IP))
        self.assertEqual(self.seen_by_the_gateway(self.b, A_IP), "")
        # ARP did not move the address: guest a still gets its packets.
        self.assertEqual(self.host_mac_of(A_IP), A_MAC)
        self.assertTrue(self.ping(self.a, A_IP))

    def test_the_mac_of_a_different_guest_reaches_nothing(self):
        self.take_mac(A_MAC)
        self.take_address(A_IP)
        self.assertFalse(self.ping(self.b, A_IP))
        self.assertEqual(self.seen_by_the_gateway(self.b, A_IP), "")
        self.assertEqual(self.seen_by_the_gateway(self.b, B_IP), "")
        self.assertTrue(self.ping(self.a, A_IP))

    def test_a_guest_reaches_nothing_over_ipv6(self):
        words = self.host.run(["ip", "-o", "link", "show", "dev", BRIDGE]).stdout.split()
        mac = words[words.index("link/ether") + 1]
        self.b.run(["ip", "addr", "add", "fd00:1::b/64", "dev", "eth0", "nodad"])
        self.b.run(["ip", "neigh", "add", "fe80::1", "lladdr", mac, "dev", "eth0"])
        self.b.run(["ip", "route", "add", "fd00::1/128", "via", "fe80::1", "dev", "eth0"])
        self.b.run([sys.executable, "-c",
                    "import socket; socket.socket(socket.AF_INET6, socket.SOCK_DGRAM)"
                    f".sendto(b'from-b', ('fd00::1', {PORT}))"])
        # The server prints a datagram when it gets one. The host sends one after,
        # so the first line shows which of the two it got.
        self.host.run([sys.executable, "-c",
                       "import socket; socket.socket(socket.AF_INET6, socket.SOCK_DGRAM)"
                       f".sendto(b'from-host', ('::1', {PORT}))"])
        self.assertEqual(self.server.stdout.readline().strip(), "ipv6 from-host")

    def test_a_restart_of_the_node_keeps_the_check(self):
        self._node_start()
        self.take_address(FREE_IP)
        self.assertFalse(self.ping(self.b, FREE_IP))
        self.take_mac(A_MAC)
        self.take_address(A_IP)
        self.assertEqual(self.seen_by_the_gateway(self.b, A_IP), "")
        self.assertEqual(self.host_mac_of(A_IP), A_MAC)

    def test_the_removal_of_a_guest_removes_its_state_only(self):
        network.delete_tap(self.tap_b, B_IP)
        self.backend.delete_by_comment_prefix(policy.vm_comment_prefix("b"))
        self.assertEqual(self.host.run(["ip", "neigh", "show", B_IP]).stdout, "")
        self.assertEqual(self.host_mac_of(A_IP), A_MAC)
        chain = policy.source_check_rule("a", A_IP, A_MAC, BRIDGE).chain
        self.assertEqual(
            [rule.comment for rule in self.backend.list_rules(chain)],
            [policy.source_check_rule("a", A_IP, A_MAC, BRIDGE).comment],
        )


class NftSourceAddressTests(Scenarios, unittest.TestCase):
    backend_class = NftBackend


class IptablesSourceAddressTests(Scenarios, unittest.TestCase):
    backend_class = IptablesBackend


if __name__ == "__main__":
    unittest.main()
