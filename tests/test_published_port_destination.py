"""A published port takes only the packets that are addressed to the host (#940).

The tests use the real firewall backends in network namespaces and send real
packets, with the topology of ``test_guest_source_address``.
"""
import subprocess
import sys
import unittest

from src.utils.firewall import policy
from src.virtualizers.microvm import network
from tests import test_guest_source_address as fixture

PUBLIC_IP = "198.51.100.1"  # The address of the host on its uplink.
INTERNAL = 7000
EXTERNAL = 8080

ECHO = """
import socket, sys, threading
name, port = sys.argv[1].encode(), int(sys.argv[2])
datagrams = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
datagrams.bind(("0.0.0.0", port))
def read():
    while True:
        _, peer = datagrams.recvfrom(100)
        datagrams.sendto(name, peer)
threading.Thread(target=read, daemon=True).start()
server = socket.socket()
server.bind(("0.0.0.0", port))
server.listen()
print("ready", flush=True)
while True:
    peer, _ = server.accept()
    peer.send(name)
    peer.close()
"""

ASK = """
import socket, sys
kind = socket.SOCK_STREAM if sys.argv[1] == "tcp" else socket.SOCK_DGRAM
client = socket.socket(socket.AF_INET, kind)
client.settimeout(2)
try:
    client.connect((sys.argv[2], int(sys.argv[3])))
    if sys.argv[1] == "udp":
        client.send(b"?")
    print(client.recv(100).decode())
except OSError:
    print("")
"""


class Published(fixture.Topology):
    """Guest a publishes a port. Guests a and b and the outside have a server on it."""

    def setUp(self):
        super().setUp()
        self.b_all = policy.allow_all_egress_rule("b", fixture.B_IP)
        self.backend.ensure(self.b_all)
        for protocol in ("tcp", "udp"):
            network.add_dnat_rule("a", protocol, EXTERNAL, fixture.A_IP, INTERNAL)
        self._serve(self.a, "guest-a", INTERNAL)
        self._serve(self.outside, "outside", EXTERNAL)

    def _serve(self, namespace, name, port):
        server = subprocess.Popen(
            [*namespace.enter, sys.executable, "-c", ECHO, name, str(port)],
            stdout=subprocess.PIPE, text=True,
        )

        def stop():
            server.kill()
            server.wait()
            server.stdout.close()

        self.addCleanup(stop)
        self.assertEqual(server.stdout.readline().strip(), "ready")

    def ask(self, namespace, protocol, address):
        return namespace.run(
            [sys.executable, "-c", ASK, protocol, address, EXTERNAL]
        ).stdout.strip()

    def test_a_guest_reaches_the_same_port_elsewhere(self):
        for protocol in ("tcp", "udp"):
            for name, guest in (("a", self.a), ("b", self.b)):
                with self.subTest(protocol=protocol, guest=name):
                    self.assertEqual(self.ask(guest, protocol, fixture.OUTSIDE), "outside")

    def test_the_published_port_answers_on_each_address_of_the_host(self):
        for protocol in ("tcp", "udp"):
            for name, namespace, address in (
                ("outside", self.outside, PUBLIC_IP),
                ("guest b", self.b, fixture.GATEWAY),
                ("guest b, uplink", self.b, PUBLIC_IP),
            ):
                with self.subTest(protocol=protocol, client=name):
                    self.assertEqual(self.ask(namespace, protocol, address), "guest-a")


class NftPublishedPortTests(Published, unittest.TestCase):
    backend_class = fixture.NftBackend


class IptablesPublishedPortTests(Published, unittest.TestCase):
    backend_class = fixture.IptablesBackend

    def _node_start(self):
        # A foreign REJECT that is in FORWARD before the node writes its rules.
        self.host.run(["iptables", "-A", "FORWARD", "-j", "REJECT"])
        super()._node_start()


if __name__ == "__main__":
    unittest.main()
