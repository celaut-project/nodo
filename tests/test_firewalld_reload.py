"""What nodo runs or advises does not remove the drop of a guest (#941).

With the ``iptables`` backend, the drops of the guests are rules of FORWARD, and a
``firewall-cmd --reload`` can remove them. The tests run a private firewalld, with
its own bus and its own configuration, in the namespace of the host. They send
real packets, with the topology of ``test_guest_source_address``. No test reaches
the firewalld of the host.
"""
import shutil
import subprocess
import time
import unittest

from src.utils.firewall import firewalld_bridge as fwd
from src.utils.firewall import frontend
from tests import test_guest_source_address as fixture

PORT = 12345

# The tmpfs on /run hides the bus of the host. "set -e" stops before the bus and
# firewalld if a mount fails.
FIREWALLD = """
set -e
mount -t tmpfs none /run
mount -t tmpfs none /var/log
mount -t tmpfs none /etc/firewalld
mkdir /run/dbus
printf 'DefaultZone=public\\nFirewallBackend=iptables\\n' > /etc/firewalld/firewalld.conf
cat > /run/bus.conf <<END
<busconfig><type>system</type><listen>unix:path=/run/dbus/system_bus_socket</listen>
<auth>EXTERNAL</auth><policy context="default"><allow user="*"/><allow own="*"/>
<allow send_destination="*"/><allow receive_sender="*"/></policy></busconfig>
END
dbus-daemon --config-file=/run/bus.conf --fork --print-pid > /run/bus.pid
trap 'kill "$firewalld" $(cat /run/bus.pid)' TERM
firewalld --nofork --nopid > /var/log/out 2>&1 &
firewalld=$!
wait
"""


class FirewalldReloadTests(fixture.Topology, unittest.TestCase):
    backend_class = fixture.IptablesBackend

    def setUp(self):
        if not all(shutil.which(t) for t in ("firewalld", "firewall-cmd", "dbus-daemon", "mount")):
            self.skipTest("firewalld is missing")
        super().setUp()

    def _namespace(self, outer=None):
        if outer:
            return super()._namespace(outer)
        namespace = fixture._Namespace(mounts=True)
        self.addCleanup(namespace.stop)
        if not namespace.ready:
            self.skipTest("the kernel does not give a network namespace")
        return namespace

    def _outside(self):
        super()._outside()
        # A packet that leaves with the address of a guest also gets its answer.
        self.outside.run(["ip", "route", "add", str(fixture.SUBNET), "via", "198.51.100.1"])

    def _node_start(self):
        # firewalld starts first, as on a host that boots.
        daemon = subprocess.Popen([*self.host.enter, "sh", "-c", FIREWALLD],
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        def stop():
            daemon.terminate()
            daemon.wait(timeout=30)

        self.addCleanup(stop)
        deadline = time.monotonic() + 30
        while self.host.run(["firewall-cmd", "--state"], check=False).returncode != 0:
            if daemon.poll() is not None or time.monotonic() > deadline:
                self.skipTest("a private firewalld does not start here")
            time.sleep(0.2)
        super()._node_start()

    def _run(self, command):
        return self.host.run(command, check=False)

    def _loaded(self, port):
        """Whether the running firewalld has ``port`` in the zone of the guests."""
        return self._run(["firewall-cmd", f"--zone={fwd.GUEST_ZONE}",
                          f"--query-port={port}/tcp"]).returncode == 0

    def _stop_guests(self):
        for applied in self.backend.list_rules(fixture.policy.Chain.FORWARD, "nodo;vm="):
            self.backend.delete(applied)

    def _zone(self):
        """The setup of the installer, on a host where no guest runs."""
        self._stop_guests()
        fwd.apply(fixture.BRIDGE, [], run=self._run)
        self.backend.ensure_first(fixture.policy.forward_related_established_rule())
        for vm_id, ip in (("a", fixture.A_IP), ("b", fixture.B_IP)):
            for rule in fixture.policy.block_all_rules(vm_id, ip):
                self.backend.ensure(rule)
        self.backend.ensure(fixture.policy.allow_all_egress_rule("a", fixture.A_IP))

    def test_a_reload_removes_the_drop(self):
        """The fault itself. If this stops being true, the other tests show nothing."""
        self._zone()
        self.assertFalse(self.ping(self.b, fixture.B_IP))
        self.host.run(["firewall-cmd", "--reload"])
        self.assertTrue(self.ping(self.b, fixture.B_IP))

    def test_the_setup_does_not_reload_while_a_guest_has_a_drop(self):
        self._zone()
        steps = fwd.apply(fixture.BRIDGE, [PORT], run=self._run)
        self.assertIn("did not run 'firewall-cmd --reload'", steps[-1])
        self.assertFalse(self.ping(self.b, fixture.B_IP))
        self.assertFalse(self._loaded(PORT))
        self.assertTrue(fwd.reload_is_pending(fixture.BRIDGE, [PORT], run=self._run))
        # A second run with the guests gone loads what the first one wrote.
        self._stop_guests()
        self.assertEqual(fwd.apply(fixture.BRIDGE, [PORT], run=self._run), ["reloaded firewalld"])
        self.assertTrue(self._loaded(PORT))
        self.assertEqual(fwd.apply(fixture.BRIDGE, [PORT], run=self._run), [])

    def test_the_setup_line_does_not_reload_while_a_guest_has_a_drop(self):
        """The line of the installer and of the notice, run as install.sh runs it."""
        self._zone()
        line = fwd.one_line(fwd.setup_commands(fixture.BRIDGE, [PORT], sudo=False))
        out = self.host.run(["sh", "-c", line]).stdout
        self.assertIn(fwd.RELOAD_SKIPPED, out)
        self.assertFalse(self.ping(self.b, fixture.B_IP))
        self.assertFalse(self._loaded(PORT))
        # An iptables that cannot list FORWARD: the drops may be there.
        self._stop_guests()
        broken = self.host.run(["mktemp", "-d", "-p", "/run"]).stdout.strip()
        self.host.run(["sh", "-c", f"printf '#!/bin/sh\\nexit 4\\n' > {broken}/iptables"
                                   f" && chmod +x {broken}/iptables"])
        out = self.host.run(["sh", "-c", f'PATH={broken}:"$PATH"; {line}']).stdout
        self.assertIn(fwd.RELOAD_SKIPPED, out)
        self.assertFalse(self._loaded(PORT))
        # No guest and a list that can be read: the line reloads.
        self.host.run(["sh", "-c", line])
        self.assertTrue(self._loaded(PORT))

    def test_the_advised_commands_keep_the_drop(self):
        self._zone()
        for advice in (
            frontend.detect_frontend(PORT, run=self._run),
            frontend.detect_scoped_frontend(PORT + 1, str(fixture.SUBNET), run=self._run),
        ):
            self.host.run(["sh", "-c", advice.command.replace("sudo ", "")])
            self.assertFalse(self.ping(self.b, fixture.B_IP))
        for mode in ((), ("--permanent",)):
            self.host.run(["firewall-cmd", *mode, f"--query-port={PORT}/tcp"])


if __name__ == "__main__":
    unittest.main()
