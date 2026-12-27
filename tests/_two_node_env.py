"""One node of the two-node test, in a directory of its own (test_two_nodes_e2e.py).

``write_config`` makes the configuration of a node. ``load`` prepares a process to be that
node: it loads the configuration and puts the replacements in place. Call ``load`` before an
import of a module of ``src``, because the modules keep the configuration that they read at
import.

What is replaced:

* The virtualizer: no image is built and no VM starts. A "guest" is a TCP server on a
  loopback address of its own. It first sends the name of its node, and then it echoes.
* The probe of ``/dev/kvm`` (``virtualizers.ch.vgic``), which the node does when it reads
  which architectures it runs. So the node runs the architecture of the host, and the test
  does not need KVM.
* The firewall: the real rule code runs, and a backend in memory keeps the rules.
* The host addresses: the node announces 127.0.0.1, because a test uses only loopback.
* The read of on-chain reputation in the maintenance pass (``_two_node_server``): it goes
  to the explorer of a chain.
* The simulated ledger: the node takes it as a ledger of its own, with a rate and a row of
  its own contract. In ``src``, a simulated contract is never announced.
* The serve code: ``_two_node_server`` makes the gRPC server, and the test asks for each
  maintenance pass.

An audit hook (``_guard``) is a check of the test, not a sandbox. It refuses these actions
of the Python code of a node process, records each one, and the test fails if there is one:

* a ``socket`` connection or datagram to an address that is not loopback (a UDP ``connect``
  is permitted: it sends nothing);
* a ``socket.getaddrinfo`` lookup of another host;
* a ``subprocess`` command that has one of the listed system tools (firewall, network, mount,
  ``sudo``, ``systemctl``) in its first three words. A shell command string is one word;
* an ``open`` for write of a path at or below ``/nodo``;
* an ``open`` of ``/dev/kvm``.

It does not see the connections that the C core of gRPC makes, what a child program does,
``os.system``, or a change below ``/nodo`` that does not open a file (``mkdir``, ``remove``,
``rename``).
"""
import dataclasses
import ipaddress
import os
import socket
import sys
import threading

import yaml

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
#: The internal port of the slot of the test service. The test picks a free port, because a
#: guest listens on it, and a listener of the host on all addresses can have any fixed port.
SLOT = 0
#: A network domain of the test, with one seed that the operator of each node wrote.
DOMAIN = "p15-domain"


def write_config(root: str, index: int, gateway_port: int, seed_port: int,
                 slot_port: int) -> None:
    """Write ``root/config.yaml`` for the node number ``index`` (1 or 2), and the port of
    the slot of the test service."""
    with open(os.path.join(root, "slot_port"), "w", encoding="utf-8") as f:
        f.write(str(slot_port))
    with open(os.path.join(_ROOT, "config.example.yaml"), encoding="utf-8") as f:
        config = yaml.safe_load(f)

    def put(section: str, **values):
        config.setdefault(section, {}).update(values)

    put("main", MAIN_DIR=root, STORAGE=os.path.join(root, "storage"))
    put("network", GATEWAY_PORT=gateway_port, GATEWAY_PLAINTEXT_PORT=0,
        VERIFY_GATEWAY_REACHABILITY=False, PUBLIC_IP="127.0.0.1")
    config["virtualizers"]["ch"].update(
        NETWORK_BRIDGE_NAME="lo", NETWORK_SUBNET=f"127.77.{index}.0/24",
        NETWORK_GATEWAY_IP=f"127.77.{index}.1", CGROUPS_BASE_DIR=os.path.join(root, "cgroup"),
        API_SOCKET_DIR=os.path.join(root, "api"))
    config["virtualizers"]["qemu"]["ENABLE"] = False
    put("general_flags", SIMULATE_PAYMENTS=True)
    # No ledger of a chain: no wallet, no node of a chain, no request outside this host.
    # The database module reads the reputation figures at import, so they stay.
    config["ledgers"] = {"ergo": {"reputation": config["ledgers"]["ergo"]["reputation"]}}
    config["routing"]["tor"]["ENABLED"] = False
    put("communication", DISCOVER_PEERS_ON_LEDGERS=False, DISCOVER_PEERS_VIA_GOSSIP=False)
    put("energy", ENABLED=False)
    put("misc", USE_PRINT=True)  # The log of the node goes to the output of its process.
    put("service_sources", AUTO_ACQUIRE=False)
    put("service_networks",
        default_instances={"celaut-instances": {DOMAIN: [f"tcp://127.0.0.1:{seed_port}"]}})
    put("timing", MANAGER_ITERATION_TIME=1)
    with open(os.path.join(root, "config.yaml"), "w", encoding="utf-8") as f:
        yaml.safe_dump(config, f)


def _guard(root: str) -> None:
    """Refuse and record the actions that the text of this module lists."""
    record = os.path.join(root, "violations.log")
    tools = {"nft", "ip", "iptables", "ip6tables", "sysctl", "firewall-cmd", "sudo",
             "systemctl", "mount", "ebtables"}

    def refuse(what: str):
        with open(record, "a", encoding="utf-8") as f:
            f.write(what + "\n")
        raise PermissionError(f"two-node test guard: {what}")

    def local(host) -> bool:
        if isinstance(host, bytes):
            host = host.decode()
        if host in (None, "", "localhost", socket.gethostname()):
            return True
        try:
            address = ipaddress.ip_address(str(host).split("%")[0])
        except ValueError:
            return False
        mapped = getattr(address, "ipv4_mapped", None)
        return (mapped or address).is_loopback or address.is_unspecified

    def hook(event: str, args):
        if event in ("socket.connect", "socket.sendto"):
            sock, address = args[0], args[-1]
            if sock.family in (socket.AF_INET, socket.AF_INET6) and not local(address[0]):
                # A UDP connect sends nothing: the node uses it to find its own address.
                if not (event == "socket.connect" and sock.type == socket.SOCK_DGRAM):
                    refuse(f"connection to {address}")
        elif event == "socket.getaddrinfo" and not local(args[0]):
            refuse(f"name lookup of {args[0]}")
        elif event == "subprocess.Popen":
            command = args[1]
            words = command.split() if isinstance(command, str) else [str(c) for c in command]
            if any(os.path.basename(word) in tools for word in words[:3]):
                refuse(f"command {words}")
        elif event == "open":
            path, mode, flags = args
            if isinstance(path, bytes):
                path = os.fsdecode(path)
            if not isinstance(path, str):
                return
            path = os.path.abspath(path)
            if path == "/dev/kvm":
                refuse("open of /dev/kvm")
            writes = set(mode) & set("wax+") if mode else (flags or 0) & (
                os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND)
            if writes and (path == "/nodo" or path.startswith("/nodo/")):
                refuse(f"write of {path}")

    sys.addaudithook(hook)


def load(root: str, index: int):
    """Make this process the node in ``root``. Return its gateway port."""
    global SLOT
    _guard(root)
    with open(os.path.join(root, "slot_port"), encoding="utf-8") as f:
        SLOT = int(f.read())
    from src.utils.config import ConfigManager
    config = ConfigManager(config_path=os.path.join(root, "config.yaml"))
    config.load_config()
    _replace_kvm_probe()  # Before an import that reads the architectures of the node.

    from bee_rpc.client import MAX_BLOCK_NESTING
    from bee_rpc.utils import modify_env
    directories = [config.get(key) for key in
                   ("CACHE", "REGISTRY", "METADATA_REGISTRY", "BLOCKDIR")]
    for directory in directories:
        assert directory.startswith(root), directory
        os.makedirs(directory, exist_ok=True)
    assert config.get("DATABASE_FILE").startswith(root)

    from src.manager import resources
    resources.IOBigData().set_log(log=lambda message: None)
    # As nodo.py does.
    modify_env(cache_dir=config.get("CACHE"), mem_manager=resources.mem_manager,
               block_dir=config.get("BLOCKDIR"), block_depth=MAX_BLOCK_NESTING)
    from src.utils import descriptor_block_index
    descriptor_block_index.use()

    if not os.path.exists(config.get("DATABASE_FILE")):
        from src.database.migrate import migrate
        migrate()

    port = int(config.get_gateway_port())
    _recognise_simulated_ledger(index)
    _replace_host_network(port)
    _replace_firewall()
    _replace_virtualizer(index)
    return port


def _replace_kvm_probe() -> None:
    from src.virtualizers.ch import vgic

    vgic.probe = lambda *a, **k: vgic.VgicProbe(vgic.NOT_APPLICABLE, "two-node test")


def _recognise_simulated_ledger(index: int) -> None:
    from protos import celaut_pb2 as celaut
    from src.payment_system.contracts.simulator import interface as simulator
    from src.utils import ledger_descriptors
    from src.utils.contract_xattrs import set_script, set_token_id

    ledger_descriptors._PAYMENT_LEDGERS[simulator.LEDGER] = simulator.ledger
    ledger_descriptors._PAYMENT_PROTOCOLS[simulator.LEDGER] = simulator.protocol
    ledger_descriptors._TAGS[simulator.LEDGER] = lambda: simulator.LEDGER

    def register_own_contract() -> None:
        from src.database.sql_connection import SQLConnection
        contract = celaut.Contract(ledger=simulator.ledger(), protocol=simulator.protocol())
        set_script(contract, f"simulated-wallet-{index}".encode())
        set_token_id(contract, "")
        SQLConnection().add_contract(contract=contract)

    simulator.is_demo = False
    simulator.mu_per_base_unit = lambda: 1
    simulator.init = register_own_contract


def _replace_host_network(port: int) -> None:
    from protos import celaut_pb2 as celaut
    from src.gateway import utils as gateway_utils

    gateway_utils._uris_for_all_interfaces = lambda *a, **k: [
        celaut.Uri(ip="127.0.0.1", port=port)]


def _replace_firewall() -> None:
    from src.utils.firewall.backends import AppliedRule, FirewallBackend
    from src.virtualizers.microvm import firewall

    class MemoryFirewall(FirewallBackend):
        name = "memory"

        def __init__(self):
            super().__init__()
            self.rules = []

        def list_rules(self, chain, comment_prefix=""):
            return [r for r in self.rules
                    if r.chain == chain and r.comment.startswith(comment_prefix)]

        def add(self, rule):
            applied = AppliedRule(chain=rule.chain, comment=rule.comment)
            self.rules.insert(0 if rule.at_head else len(self.rules), applied)

        def delete(self, applied):
            self.rules.remove(applied)

    firewall._BACKEND = MemoryFirewall()


def guest_name(index: int) -> bytes:
    """What a guest of node ``index`` sends first."""
    return f"guest of node {index}: ".encode()


class _Guest:
    """A TCP server in place of a VM: it sends the name of its node, and then it echoes."""

    def __init__(self, ip: str, name: bytes):
        self.name = name
        self.server = socket.create_server((ip, SLOT))
        self.connections = []
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while True:
            try:
                connection, _ = self.server.accept()
            except OSError:
                return
            self.connections.append(connection)
            threading.Thread(target=self._echo, args=(connection,), daemon=True).start()

    def _echo(self, connection):
        with connection:
            try:
                connection.sendall(self.name)
                while data := connection.recv(4096):
                    connection.sendall(data)
            except OSError:
                pass

    def stop(self):
        # shutdown wakes the accept, and the port is free at once.
        for sock in [self.server, *self.connections]:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        self.server.close()


def _replace_virtualizer(index: int) -> None:
    import secrets
    from src.virtualizers import registry
    from src.utils.logger import LOGGER

    built, guests, next_ip = set(), {}, iter(range(10, 250))

    def build(service, metadata, service_id, *args, **kwargs):
        built.add(service_id)
        return service_id

    def execute(system_resources, register_instance=None, **kwargs):
        from protos import registry_pb2
        vmachine_id, ip = secrets.token_hex(32), f"127.77.{index}.{next(next_ip)}"
        guests[vmachine_id] = _Guest(ip, guest_name(index))
        granted = registry_pb2.Sysresources()
        granted.CopyFrom(system_resources.at_init)
        if register_instance:
            register_instance(vmachine_id, ip, granted)
        LOGGER(f"two-node test: guest {vmachine_id[:8]} at {ip}")
        return vmachine_id, ip, granted

    def kill(vmachine_id, *args, **kwargs):
        guest = guests.pop(vmachine_id, None)
        if guest:
            guest.stop()
        LOGGER(f"two-node test: guest {vmachine_id[:8]} stopped")
        return True

    family = registry.FAMILIES[registry.MICROVM]
    registry.FAMILIES[registry.MICROVM] = dataclasses.replace(
        family, build=build, is_built=lambda service_id, *a, **k: service_id in built,
        remove_built=lambda service_id, *a, **k: built.discard(service_id),
        built_rootfs_size_bytes=lambda *a, **k: 0, sweep_orphans=lambda *a, **k: None)
    for name, backend in list(registry.BACKENDS.items()):
        registry.BACKENDS[name] = dataclasses.replace(
            backend, execute=execute, kill=kill, maintain=lambda *a, **k: None,
            hotplug=lambda *a, **k: True)
