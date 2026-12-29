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
def datagrams(family, address, name):
    server = socket.socket(family, socket.SOCK_DGRAM)
    if family == socket.AF_INET6:
        server.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
    server.bind((address, {PORT}))
    def read():
        while True:
            print(name, server.recvfrom(100)[0].decode(), flush=True)
    threading.Thread(target=read, daemon=True).start()
datagrams(socket.AF_INET6, "::", "ipv6")
datagrams(socket.AF_INET, "0.0.0.0", "ipv4")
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


#: The link-local group addresses that a bridge gives to the host on the port itself,
#: before the port lock. 01 (pause) is the one that the kernel drops.
LINK_LOCAL_MACS = tuple(f"01:80:c2:00:00:0{n}" for n in "023456789abcdef")

#: Send from a guest a frame of each kind to each of those addresses. The source MAC
#: is not the one of the guest: the port lock does not apply to these frames.
FRAMES = r"""
import socket, struct, sys

def checksum(data):
    data += b"\x00" * (len(data) % 2)
    total = sum(struct.unpack("!%dH" % (len(data) // 2), data))
    while total >> 16:
        total = (total & 0xffff) + (total >> 16)
    return struct.pack("!H", ~total & 0xffff)

def udp(pseudo, payload):
    datagram = struct.pack("!HHHH", 4000, PORT, 8 + len(payload), 0) + payload
    return datagram[:6] + checksum(pseudo + datagram) + datagram[8:]

def udp4(source, destination, payload):
    addresses = socket.inet_aton(source) + socket.inet_aton(destination)
    body = udp(addresses + struct.pack("!BBH", 0, 17, 8 + len(payload)), payload)
    header = struct.pack("!BBHHHBBH", 0x45, 0, 20 + len(body), 1, 0, 64, 17, 0) + addresses
    return 0x0800, header[:10] + checksum(header) + header[12:] + body

def ipv6(next_header, body):
    source = socket.inet_pton(socket.AF_INET6, "fe80::bad")
    destination = socket.inet_pton(socket.AF_INET6, "ff02::1")
    pseudo = source + destination + struct.pack("!I3xB", len(body), next_header)
    return source + destination, pseudo, struct.pack("!IHBB", 6 << 28, len(body), next_header, 255)

def udp6(payload):
    addresses, pseudo, header = ipv6(17, b"\x00" * (8 + len(payload)))
    return 0x86dd, header + addresses + udp(pseudo, payload)

def router_advertisement():
    body = struct.pack("!BBHBBHII", 134, 0, 0, 64, 0, 1800, 0, 0)
    addresses, pseudo, header = ipv6(58, body)
    return 0x86dd, header + addresses + body[:2] + checksum(pseudo + body) + body[4:]

def arp_request(mac, source, target):
    return 0x0806, (struct.pack("!HHBBH", 1, 0x0800, 6, 4, 1) + mac + socket.inet_aton(source)
                    + b"\x00" * 6 + socket.inet_aton(target))

PORT, free_ip, gateway = int(sys.argv[1]), sys.argv[2], sys.argv[3]
mac = bytes.fromhex("020000000bad")
link = socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.htons(0x0806))
link.bind(("eth0", 0x0806))
link.settimeout(1)
for destination in sys.argv[4:]:
    for ethertype, packet in (
        udp4(free_ip, gateway, b"unicast"),
        udp4(free_ip, "224.0.0.1", b"multicast"),
        udp4("0.0.0.0", "255.255.255.255", b"broadcast"),
        udp6(b"ipv6"),
        router_advertisement(),
        arp_request(mac, free_ip, gateway),
    ):
        link.send(bytes.fromhex(destination.replace(":", "")) + mac
                  + struct.pack("!H", ethertype) + packet)
try:
    while True:
        if link.recv(100)[20:22] == b"\x00\x02":
            print("arp reply")
            break
except OSError:
    pass
"""


class _Namespace:
    """A process that holds a network namespace, inside the user namespace of the test."""

    def __init__(self, outer=None, mounts=False):
        enter = outer.enter if outer else []
        new = ["unshare", "-n"] if outer else ["unshare", "-rnm" if mounts else "-rn"]
        self.process = subprocess.Popen(
            [*enter, *new, "sh", "-c", "echo ready; exec sleep 300"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
        )
        self.ready = self.process.stdout.readline().strip() == "ready"
        self.pid = self.process.pid
        self.enter = ["nsenter", "-U", "-n", *(["-m"] if mounts else []),
                      "--preserve-credentials", "-t", str(self.pid)]

    def run(self, command, check=True, **_):
        # nsenter fails if the namespace is gone: a command never goes to the host.
        return subprocess.run(
            [*self.enter, *map(str, command)], capture_output=True, text=True, check=check,
        )

    def stop(self):
        self.process.kill()
        self.process.wait()
        self.process.stdout.close()


class Topology:
    """A host with two guests and an outside, each in its own network namespace."""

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
        network.disable_ipv6(BRIDGE)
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
        outside = self.outside = self._namespace(self.host)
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

class Scenarios(Topology):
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

    def test_link_local_frames_of_a_guest_reach_nothing(self):
        """The bridge gives these frames to the host on the tap, not on the bridge."""
        # The loosest reverse path filter: the check must not depend on it.
        self.host.run(["sysctl", "-w", "net.ipv4.conf.all.rp_filter=0",
                       f"net.ipv4.conf.{self.tap_b}.rp_filter=0"])
        reply = self.b.run([sys.executable, "-c", FRAMES,
                            PORT, FREE_IP, GATEWAY, *LINK_LOCAL_MACS]).stdout
        with self.subTest("ARP"):
            self.assertEqual(reply, "")
        with self.subTest("router advertisement"):
            self.assertEqual(self.host.run(["ip", "-6", "route", "show", "default"]).stdout, "")
        # Each server prints a datagram when it gets one. The host sends one after,
        # so the first line of each shows which of the two it got.
        for family, address in (("AF_INET", "127.0.0.1"), ("AF_INET6", "::1")):
            self.host.run([sys.executable, "-c",
                           f"import socket; socket.socket(socket.{family}, socket.SOCK_DGRAM)"
                           f".sendto(b'from-host', ('{address}', {PORT}))"])
        with self.subTest("datagrams"):
            self.assertEqual(
                sorted(self.server.stdout.readline().strip() for _ in range(2)),
                ["ipv4 from-host", "ipv6 from-host"],
            )
        self.assert_guests_keep_their_own_traffic()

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
        expected = (policy.source_check_rule("a", A_IP, A_MAC, BRIDGE),
                    policy.tap_drop_rule("a", self.tap_a))
        self.assertCountEqual(
            [rule.comment for rule in self.backend.list_rules(expected[0].chain)],
            [rule.comment for rule in expected],
        )


class NftSourceAddressTests(Scenarios, unittest.TestCase):
    backend_class = NftBackend


class IptablesSourceAddressTests(Scenarios, unittest.TestCase):
    backend_class = IptablesBackend


if __name__ == "__main__":
    unittest.main()
