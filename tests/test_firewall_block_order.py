"""No action of nodo may make the block of an older guest stop applying (#932).

With the iptables backend, the per-guest drops and the jump into ``NODO_FWD`` are in
the same FORWARD chain. ``NODO_FWD`` accepts all the traffic that a guest sends, so a
jump above a drop removes the isolation of that guest.

``FakeHost`` keeps the chains in order. ``NamespaceHost`` runs the same scenarios on
the real ``iptables`` in a network namespace of its own, and is skipped where the
kernel does not give one. No test reads or writes the firewall of the host.
"""
import shlex
import shutil
import subprocess
import unittest
from unittest.mock import patch

from src.utils.firewall import policy
from src.utils.firewall.backends import COMPAT_CHAIN, IptablesBackend, NftBackend, RejectorScan
from src.utils.firewall.compat import CompatMode, ensure_compat, remove_compat
from src.utils.firewall.legacy import sweep_compat_tables

BRIDGE = "nodo-br-ch"
OLD, NEW = ("old", "192.168.200.10"), ("new", "192.168.200.11")


def _proc(returncode=0, stdout="", stderr=""):
    return subprocess.CompletedProcess(args=[], returncode=returncode, stdout=stdout, stderr=stderr)


class FakeHost:
    """The ``ip filter`` table of a host, with its rules in order."""

    def __init__(self, nft=False, forward=()):
        self.nft = nft
        self.chains = {"INPUT": [], "FORWARD": [shlex.split(line) for line in forward],
                       "PREROUTING": []}

    def __call__(self, command):
        command = [str(part) for part in command]
        if command[0] == "nft":
            return _proc(0 if self.nft else 1, "", "" if self.nft else "Operation not permitted")
        args = command[1:]
        if args[:2] == ["-t", "nat"]:
            args = args[2:]
        verb, name, rest = args[0], args[1], args[2:]
        if verb == "-N":
            self.chains[name] = []
            return _proc(0)
        if name not in self.chains:
            return _proc(1, "", "No chain/target/match by that name")
        rules = self.chains[name]
        if verb == "-S":
            return _proc(0, "\n".join(f"-A {name} {shlex.join(rule)}" for rule in rules))
        if verb == "-I":
            rules.insert(0, rest)
        elif verb == "-A":
            rules.append(rest)
        elif verb == "-D":
            rules.remove(rest)
        elif verb == "-F":
            rules.clear()
        elif verb == "-X":
            del self.chains[name]
        return _proc(0)

    def forward(self):
        return self("iptables -S FORWARD".split()).stdout.splitlines()

    def add_foreign(self, line, head=False):
        self("iptables".split() + ["-I" if head else "-A", "FORWARD"] + shlex.split(line))


class NamespaceHost:
    """The real ``iptables``, in a user and network namespace that this test makes."""

    nft = False

    def __init__(self):
        self.holder = None

    def start(self) -> bool:
        if not all(shutil.which(c) for c in ("unshare", "nsenter", "iptables")):
            return False
        self.holder = subprocess.Popen(
            ["unshare", "-rn", "sh", "-c", "echo ready; exec sleep 300"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
        )
        if self.holder.stdout.readline().strip() != "ready":
            self.stop()
            return False
        return self(["iptables", "-S"]).returncode == 0

    def stop(self):
        if self.holder:
            self.holder.kill()
            self.holder.wait()
            self.holder.stdout.close()
            self.holder = None

    def __call__(self, command):
        if command[0] == "nft":
            return _proc(1, "", "not used here")
        # nsenter fails if the namespace is gone: a command never goes to the host.
        return subprocess.run(
            ["nsenter", "-U", "-n", "--preserve-credentials", "-t", str(self.holder.pid),
             *map(str, command)],
            capture_output=True, text=True, check=False,
        )

    def forward(self):
        return self(["iptables", "-S", "FORWARD"]).stdout.splitlines()[1:]

    def add_foreign(self, line, head=False):
        self(["iptables", "-I" if head else "-A", "FORWARD", *shlex.split(line)])


def _position(forward, *needles):
    return [i for i, line in enumerate(forward) if all(n in line for n in needles)]


class Scenarios:
    """What the node does, in the order in which the node does it."""

    def make_host(self):
        raise NotImplementedError

    def setUp(self):
        self.host = self.make_host()
        which = patch("src.utils.firewall.backends.shutil.which",
                      side_effect=lambda name: f"/usr/sbin/{name}")
        which.start()
        self.addCleanup(which.stop)

    def preflight(self, mode=CompatMode.ON):
        state = ensure_compat(BRIDGE, mode, run=self.host)
        self.assertIsNone(state.error)

    def launch(self, vm, mode=CompatMode.ON):
        vm_id, ip = vm
        self.preflight(mode)
        backend = IptablesBackend(run=self.host)
        backend.ensure_first(policy.forward_related_established_rule())
        for rule in policy.block_all_rules(vm_id, ip):
            backend.ensure(rule)
        backend.ensure(policy.allow_connection_rule(vm_id, ip, "10.1.1.1", 443, "tcp"))
        for rule in policy.port_forward_rules(vm_id, ip, "tcp", 40000 + len(vm_id), 80):
            backend.ensure(rule)

    def assert_each_drop_is_above_the_jump(self, *vms):
        forward = self.host.forward()
        jumps = _position(forward, f"-j {COMPAT_CHAIN}")
        self.assertEqual(len(jumps), 1, forward)
        for vm_id, _ in vms:
            drops = _position(forward, f"vm={vm_id};block_all", "-j DROP")
            self.assertEqual(len(drops), 1, forward)
            self.assertLess(drops[0], jumps[0], forward)

    def test_a_second_launch_keeps_the_block_of_the_first(self):
        self.launch(OLD)
        self.launch(NEW)
        self.assert_each_drop_is_above_the_jump(OLD, NEW)
        # The next launch: the preflight alone, before the guest has its block.
        self.preflight()
        self.assert_each_drop_is_above_the_jump(OLD, NEW)

    def test_a_jump_that_is_above_a_drop_is_moved_below_it(self):
        self.launch(OLD)
        self.host.add_foreign(
            f"-j {COMPAT_CHAIN} -m comment --comment '{policy.COMPAT_JUMP_COMMENT}'", head=True)
        self.preflight()
        self.assert_each_drop_is_above_the_jump(OLD)

    def test_remove_and_apply_again_keeps_the_blocks(self):
        self.launch(OLD)
        self.assertIsNone(remove_compat(BRIDGE, run=self.host).error)
        self.preflight()
        self.assert_each_drop_is_above_the_jump(OLD)

    def test_off_after_on_keeps_the_blocks(self):
        self.launch(OLD)
        self.launch(NEW, mode=CompatMode.OFF)
        self.assert_each_drop_is_above_the_jump(OLD, NEW)

    def test_the_removal_of_one_guest_keeps_the_block_of_the_other(self):
        self.launch(OLD)
        self.launch(NEW)
        IptablesBackend(run=self.host).delete_by_comment_prefix(policy.vm_comment_prefix(NEW[0]))
        self.preflight()
        self.assert_each_drop_is_above_the_jump(OLD)

    def test_rules_of_docker_at_the_head_do_not_move_the_jump_up(self):
        self.launch(OLD)
        self.host.add_foreign("-i docker0 -j ACCEPT", head=True)
        self.launch(NEW)
        self.assert_each_drop_is_above_the_jump(OLD, NEW)


class FakeIptablesBackendTests(Scenarios, unittest.TestCase):
    def make_host(self):
        return FakeHost()


class NamespaceIptablesBackendTests(Scenarios, unittest.TestCase):
    def make_host(self):
        host = NamespaceHost()
        self.addCleanup(host.stop)
        if not host.start():
            self.skipTest("This kernel does not give an unprivileged network namespace.")
        return host


class NftBackendHostTests(unittest.TestCase):
    """With nft, the drops of nodo are in ``inet nodo`` and the jump stays first."""

    def setUp(self):
        for target, value in (
            ("src.utils.firewall.backends.shutil.which", lambda name: f"/usr/sbin/{name}"),
            ("src.utils.firewall.backends.NftBackend.foreign_forward_rejectors",
             lambda backend: RejectorScan(readable=False, hook="forward")),
        ):
            patcher = patch(target, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_the_jump_is_first_in_a_chain_with_no_drop_of_nodo(self):
        host = FakeHost(nft=True, forward=['-j REJECT -m comment --comment "foreign"'])
        ensure_compat(BRIDGE, CompatMode.ON, run=host)
        self.assertIn(f"-j {COMPAT_CHAIN}", host.forward()[0])

    def test_a_drop_that_an_iptables_run_left_stays_above_the_jump(self):
        host = FakeHost(nft=True, forward=[
            f"-s {OLD[1]} -j DROP -m comment --comment 'nodo;vm=old;block_all'",
            f"-s {OLD[1]} -j ACCEPT -m comment --comment 'nodo;vm=old;allow_all_egress'",
        ])
        sweep_compat_tables(NftBackend(run=host))
        ensure_compat(BRIDGE, CompatMode.ON, run=host)

        forward = host.forward()
        self.assertEqual(_position(forward, "allow_all_egress"), [], forward)
        [drop] = _position(forward, "block_all")
        [jump] = _position(forward, f"-j {COMPAT_CHAIN}")
        self.assertLess(drop, jump, forward)


if __name__ == "__main__":
    unittest.main()
