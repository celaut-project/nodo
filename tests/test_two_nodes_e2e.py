"""Two nodes from scratch, each in its own processes, on loopback (P15).

Each node has a temporary configuration, database, storage, registry and block directory.
Its daemon serves the real gateway, and each command runs in a process of its own, as the
CLI does. ``tests/_two_node_env.py`` says what is replaced.

The two nodes do the same steps two times: connect, pay with the simulator, start a service
locally, start it on the other node, tunnel to both instances, ResolveNetwork, read the
balance statements, stop and prune.
"""
import json
import os
import re
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest

import pytest
import yaml

from tests import _two_node_env, node_isolation

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TIMEOUT_S = 180
DEPOSIT_MU = 500_000_000
START_MU = 100_000_000


def _free_port(host: str = "127.0.0.1") -> int:
    with socket.socket() as s:
        s.bind((host, 0))
        return s.getsockname()[1]


class Node:
    def __init__(self, base: str, index: int, port: int, seed_port: int, slot_port: int):
        self.index, self.port = index, port
        self.root = os.path.join(base, f"node{index}")
        os.makedirs(self.root)
        self.address = f"127.0.0.1:{port}"
        _two_node_env.write_config(self.root, index, port, seed_port, slot_port)
        # No NODO_* variable of the caller reaches a node. With no proxy, each request goes
        # direct, and the guard sees the connections that the Python code makes.
        self.environment = {k: v for k, v in os.environ.items()
                            if (not k.startswith("NODO_") or k == node_isolation.RECORD_VARIABLE)
                            and not k.lower().endswith("_proxy")}
        self.environment.update(PYTHONPATH=node_isolation.python_path(_ROOT), PYTHONUNBUFFERED="1")
        self.daemon = None

    def _log(self) -> str:
        with open(os.path.join(self.root, "daemon.log"), errors="replace") as f:
            return f.read()

    def _wait(self, done, what: str) -> None:
        deadline = time.monotonic() + TIMEOUT_S
        while not done():
            if self.daemon.poll() is not None or time.monotonic() > deadline:
                raise AssertionError(f"node {self.index}: {what}:\n{self._log()[-6000:]}")
            time.sleep(0.1)

    def start(self) -> None:
        with open(os.path.join(self.root, "daemon.log"), "w") as log:
            self.daemon = subprocess.Popen(
                [sys.executable, "-m", "tests._two_node_server", self.root, str(self.index)],
                cwd=_ROOT, env=self.environment, stdin=subprocess.PIPE, stdout=log,
                stderr=subprocess.STDOUT, text=True)
        self._wait(lambda: os.path.exists(os.path.join(self.root, "ready")),
                   "the daemon did not start")
        self.ticks = 0

    def tick(self) -> None:
        self.daemon.stdin.write("tick\n")
        self.daemon.stdin.flush()
        self.ticks += 1
        path = os.path.join(self.root, "ticks")

        def done():
            if not os.path.exists(path):
                return False
            with open(path) as f:
                return f.read() == str(self.ticks)

        self._wait(done, "the maintenance pass did not end")

    def stop(self) -> None:
        if self.daemon is None:
            return
        try:
            self.daemon.communicate(timeout=30)
        except subprocess.TimeoutExpired:
            self.daemon.kill()
            self.daemon.wait()

    def command_line(self, *args: str) -> list:
        return [sys.executable, "-m", "tests._two_node_cli", self.root, str(self.index), *args]

    def cli(self, *args: str) -> str:
        """Run a command of this node. Return what it printed."""
        done = subprocess.run(
            self.command_line(*args), cwd=_ROOT, env=self.environment, text=True,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=TIMEOUT_S,
            stdin=subprocess.DEVNULL)
        with open(os.path.join(self.root, "cli.log"), "a") as f:
            f.write(f"$ {' '.join(args)}\n{done.stdout}\n")
        if done.returncode:
            raise AssertionError(
                f"node {self.index}: {args} ended with {done.returncode}:\n{done.stdout[-6000:]}"
                f"\n--- daemon ---\n{self._log()[-4000:]}")
        return done.stdout

    def rows(self, query: str, *values) -> list:
        path = os.path.join(self.root, "storage", "database.sqlite")
        connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=30)
        connection.row_factory = sqlite3.Row
        try:
            return [dict(r) for r in connection.execute(query, values)]
        finally:
            connection.close()

    def live(self, table: str) -> list:
        return self.rows(f"SELECT * FROM {table} WHERE killed_at IS NULL")

    def client_balances(self) -> dict:
        return {r["id"]: int(r["balance_mu"])
                for r in self.rows("SELECT id, balance_mu FROM clients")}

    def movements(self, account: str, kind: str) -> list:
        """The amounts of the movements of ``kind`` of ``account``, in order."""
        return [int(r["amount_mu"]) for r in self.rows(
            "SELECT amount_mu FROM balance_movements WHERE account_id = ? AND kind = ? "
            "ORDER BY seq", account, kind)]

    def violations(self) -> str:
        path = os.path.join(self.root, "violations.log")
        if not os.path.exists(path):
            return ""
        with open(path) as f:
            return f.read()


class TwoNodesTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="nodo-two-")
        self.addCleanup(directory.cleanup)
        seed = socket.create_server(("127.0.0.1", 0))
        self.addCleanup(seed.close)
        self.seed = f"127.0.0.1:{seed.getsockname()[1]}"
        # Free on all addresses: each guest listens on it, on an address of its own.
        slot_port = _free_port("0.0.0.0")
        self.a, self.b = (
            Node(directory.name, i, _free_port(), seed.getsockname()[1], slot_port)
            for i in (1, 2))
        for node in (self.a, self.b):
            self.addCleanup(node.stop)
            node.start()

    def echo(self, port: int, text: str, node: Node) -> None:
        """Send ``text`` to the guest behind ``127.0.0.1:port``, and read it back after
        the name of the guest: it must be a guest of ``node``."""
        message = text.encode()
        expected = _two_node_env.guest_name(node.index) + message
        with socket.create_connection(("127.0.0.1", port), timeout=30) as connection:
            connection.sendall(message)
            received = b""
            while len(received) < len(expected):
                data = connection.recv(4096)
                if not data:
                    break
                received += data
        self.assertEqual(received, expected, f"no echo at port {port}")

    def echo_through_tunnel(self, node: Node, instance: str) -> None:
        process = subprocess.Popen(
            node.command_line("tunnel", instance), cwd=_ROOT, env=node.environment, text=True,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
        try:
            printed, port = [], None
            # A tunnel that never listens must not keep the test for ever.
            deadline = threading.Timer(TIMEOUT_S, process.kill)
            deadline.start()
            for line in process.stdout:
                printed.append(line)
                found = re.search(r"listening on 127\.0\.0\.1:(\d+)", line)
                if found:
                    port = int(found.group(1))
                    break
            deadline.cancel()
            self.assertIsNotNone(port, "".join(printed))
            self.echo(port, f"{instance} through nodo tunnel", node)
        finally:
            process.terminate()
            try:
                process.communicate(timeout=30)
            except subprocess.TimeoutExpired:
                process.kill()
                process.communicate()

    def scenario(self, round_number: int, service_id: str) -> None:
        a, b = self.a, self.b

        # Introduce each other.
        printed = a.cli("connect", b.address)
        peer_b = re.search(r"Added peer \S+ with id (\S+)", printed).group(1)
        printed = b.cli("connect", a.address)
        peer_a = re.search(r"Added peer \S+ with id (\S+)", printed).group(1)
        self.assertNotEqual(peer_a, peer_b)

        # Pay with the simulator. B credits the account of A with all of the amount.
        payments_before = len(b.rows("SELECT * FROM payments WHERE direction = 'in'"))
        balances_before = b.client_balances()
        printed = a.cli("deposit", peer_b, str(DEPOSIT_MU))
        self.assertIn("Successfully increased the deposit", printed)
        payments = b.rows("SELECT * FROM payments WHERE direction = 'in'")
        self.assertEqual(len(payments), payments_before + 1)
        self.assertEqual({p["status"] for p in payments}, {"accepted"})
        self.assertEqual(int(payments[-1]["amount_mu"]), DEPOSIT_MU)
        account = payments[-1]["account_id"]
        self.assertEqual(b.movements(account, "deposit"), [DEPOSIT_MU] * round_number)
        self.assertEqual(
            b.client_balances()[account] - balances_before.get(account, 0), DEPOSIT_MU)

        # Start the service locally.
        printed = a.cli("execute", service_id)
        self.assertIn("Endpoints available", printed)
        local = a.live("local_instances")
        self.assertEqual([r["service_id"] for r in local], [service_id], printed)

        # Start it on the other node. In the first round B does not have the service: the
        # quote gets no answer before its deadline (B waits for the end of the request),
        # B puts the service in its wanted list, and its maintenance pass gets it from A.
        # Then the same command starts it.
        if round_number == 1:
            printed = a.cli("force_execution", peer_b, service_id, str(START_MU))
            self.assertIn("did not return a cost estimate", printed)
            stored = os.path.join(b.root, "storage", "__registry__", service_id)
            for _ in range(5):
                if os.path.exists(stored):
                    break
                b.tick()
            self.assertTrue(os.path.exists(stored), "B did not get the service from A")
        # With an explicit amount. Without it, A sends B only the default balance when A
        # has the build of the service already, and that does not pay the build on B.
        printed = a.cli("force_execution", peer_b, service_id, str(START_MU))
        self.assertIn("forced onto peer", printed, printed[-2000:])
        endpoints = printed.split("Endpoints available", 1)[1]
        delegated = a.live("delegated_instances")
        self.assertEqual([r["peer_id"] for r in delegated], [peer_b], printed)
        remote = b.live("local_instances")
        self.assertEqual([r["service_id"] for r in remote], [service_id], printed)
        # A holds the amount of the father for the child, and B took it from A's account.
        self.assertEqual(int(delegated[0]["balance_mu"]), START_MU)
        self.assertEqual(b.movements(account, "child_start")[-1], -START_MU)

        # A tunnel to each instance. The local one: `nodo tunnel`. The delegated one: the
        # address that A gave to the client. It is a relay of A into a tunnel of B,
        # because nothing answers at the address of B (the firewall is replaced).
        self.echo_through_tunnel(a, local[0]["id"])
        endpoint = re.search(r"127\.0\.0\.1:(\d+)", endpoints)
        self.assertIsNotNone(endpoint, endpoints[-2000:])
        # The guest that answers is the one of B.
        self.echo(int(endpoint.group(1)), "through the relay of the delegated instance", b)

        # ResolveNetwork: B answers with the seed of its operator.
        printed = a.cli("resolve", peer_b)
        found = json.loads(re.search(r"^RESOLVED (.*)$", printed, re.M).group(1))
        self.assertEqual(found, [self.seed])

        # One maintenance pass on each node charges each instance. A tunnel also charges,
        # so look for the movement of the maintenance, and not only at the balance.
        charged = [(a, "local_instances", local[0]["id"]),
                   (a, "delegated_instances", delegated[0]["id"]),
                   (b, "local_instances", remote[0]["id"])]

        def state(node, table, instance):
            balance = node.rows(f"SELECT balance_mu FROM {table} WHERE id = ?", instance)
            return int(balance[0]["balance_mu"]), node.movements(instance, "maintenance")

        time.sleep(2)  # A charge is for the time that went by.
        before = [state(*c) for c in charged]
        a.tick()
        b.tick()
        for (node, table, instance), (balance, rows) in zip(charged, before):
            label = f"node {node.index} {table}"
            new_balance, new_rows = state(node, table, instance)
            added = new_rows[len(rows):]
            self.assertTrue(added and all(amount < 0 for amount in added), f"{label}: {added}")
            self.assertGreaterEqual(balance - new_balance, -sum(added), label)

        # The balance statement: of the account on B, and the own ledger of A.
        printed = a.cli("peer-statement", peer_b)
        statement = json.loads(re.search(r"^STATEMENT (.*)$", printed, re.M).group(1))
        self.assertGreater(statement["movements"], 0)
        self.assertEqual(statement["balance"], b.client_balances()[account])
        printed = a.cli("statement")
        self.assertIn("client", printed)

        # Stop both instances.
        a.cli("kill", local[0]["id"])
        a.cli("kill", delegated[0]["id"])
        for node in (a, b):
            self.assertEqual(node.live("local_instances"), [], f"node {node.index}")
        self.assertEqual(a.live("delegated_instances"), [])

        # Prune, on each node: a failed launch that was left behind, and the dead instances.
        for node in (a, b):
            label = f"node {node.index}"
            debris = os.path.join(node.root, "storage", "__cache__", "microvm", "failures",
                                  f"round{round_number}")
            os.makedirs(debris)
            with open(os.path.join(debris, "rootfs"), "wb") as f:
                f.write(b"x" * 4096)
            self.assertNotEqual(node.rows("SELECT * FROM local_instances"), [], label)
            printed = node.cli("prune", "--all")
            self.assertFalse(os.path.exists(debris), f"{label}: {printed}")
            self.assertEqual(node.rows("SELECT * FROM local_instances"), [], label)
        self.assertEqual(a.rows("SELECT * FROM delegated_instances"), [])

    def set_simulation(self, node: Node, simulate: bool) -> None:
        """Restart ``node`` with ``SIMULATE_PAYMENTS`` set to ``simulate``."""
        node.stop()
        os.remove(os.path.join(node.root, "ready"))
        # Only the flag changes: the file also holds the identity of the node.
        path = os.path.join(node.root, "config.yaml")
        with open(path, encoding="utf-8") as f:
            config = yaml.safe_load(f)
        config["general_flags"]["SIMULATE_PAYMENTS"] = simulate
        with open(path, "w", encoding="utf-8") as f:
            yaml.safe_dump(config, f)
        node.start()

    def test_no_simulated_payment_if_one_node_does_not_simulate(self):
        a, b = self.a, self.b

        def stored() -> int:
            return len(a.rows("SELECT * FROM contract_instance WHERE peer_id = ?", peer_b))

        printed = a.cli("connect", b.address)
        peer_b = re.search(r"Added peer \S+ with id (\S+)", printed).group(1)
        self.assertEqual(stored(), 1)

        # First the payee stops, then only the payer. A connect reads the peer again.
        for simulate_a, simulate_b in ((True, False), (False, True)):
            with self.subTest(payer=simulate_a, payee=simulate_b):
                self.set_simulation(a, simulate_a)
                self.set_simulation(b, simulate_b)
                a.cli("connect", b.address)
                if not simulate_b:
                    self.assertEqual(stored(), 0)
                self.assertIn("no common payment system",
                              a.cli("deposit", peer_b, str(DEPOSIT_MU)))
                self.assertEqual(b.rows("SELECT * FROM payments"), [])
                self.assertEqual(b.rows("SELECT * FROM deposit_tokens"), [])
        self.assertEqual(a.violations() + b.violations(), "")

    @pytest.mark.timeout(600)  # longer than a usual limit for one test
    def test_two_nodes_do_the_steps_two_times(self):
        started = time.monotonic()
        service_id = re.search(
            r"^SERVICE (\w+)$", self.a.cli("publish", "two-node-service"), re.M).group(1)
        for round_number in (1, 2):
            # A round leaves state, so the second one has no meaning after a failure.
            print(f"round {round_number}", flush=True)
            self.scenario(round_number, service_id)
        self.assertEqual(self.a.violations() + self.b.violations(), "")
        print(f"two nodes, two rounds: {time.monotonic() - started:.0f} s")


if __name__ == "__main__":
    unittest.main()
