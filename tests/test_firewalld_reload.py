"""With the iptables backend and firewalld, the node starts no instance (#941).

A ``firewall-cmd --reload`` can remove the drops of the guests. The tests run a
private firewalld, with its own bus and its own configuration, in the namespace of
the host. They send real packets, with the topology of
``test_guest_source_address``. No test reaches the firewalld of the host.
"""
import shutil
import subprocess
import time
import unittest

from src.utils.firewall import firewalld_bridge as fwd
from src.utils.firewall import firewalld_conflict
from tests import test_guest_source_address as fixture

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
echo $firewalld > /run/firewalld.pid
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

    def _zone(self):
        """The zone and policy of the installer, then the rules of two guests."""
        fwd.apply(fixture.BRIDGE, [], run=self._run)
        self.backend.ensure_first(fixture.policy.forward_related_established_rule())
        for vm_id, ip in (("a", fixture.A_IP), ("b", fixture.B_IP)):
            for rule in fixture.policy.block_all_rules(vm_id, ip):
                self.backend.ensure(rule)

    def test_a_reload_removes_the_drop(self):
        """The fault itself. If this stops being true, the refusal has no reason."""
        self._zone()
        self.assertFalse(self.ping(self.b, fixture.B_IP))
        self.host.run(["firewall-cmd", "--reload"])
        self.assertTrue(self.ping(self.b, fixture.B_IP))

    def test_a_running_firewalld_refuses_the_iptables_backend(self):
        reason = firewalld_conflict.refusal(self.backend, run=self._run)
        self.assertIn("firewalld is running", reason)
        self.assertIn(firewalld_conflict.FIX, reason)

    def test_a_stopped_firewalld_refuses_nothing(self):
        self.host.run(["sh", "-c", "kill $(cat /run/firewalld.pid)"])
        deadline = time.monotonic() + 30
        while self._run(["firewall-cmd", "--state"]).returncode == 0:
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.2)
        self.assertEqual(self._run(["firewall-cmd", "--state"]).returncode,
                         firewalld_conflict.NOT_RUNNING)
        self.assertIsNone(firewalld_conflict.refusal(self.backend, run=self._run))


if __name__ == "__main__":
    unittest.main()
