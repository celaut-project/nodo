"""One command of the CLI of a node of the two-node test, in a process of its own.

Usage: ``python -m tests._two_node_cli ROOT INDEX COMMAND [ARGUMENT...]``

Each command calls the function that ``nodo <command>`` calls. ``publish``, ``resolve`` and
``peer-statement`` have no ``nodo`` command that fits: they call the code of the node that does
the work.
"""
import json
import os
import shutil
import sys

from tests import _two_node_env


def publish(tag: str) -> None:
    """Put a small service in the registry of this node, as the packer stores one.

    Print its id.
    """
    from bee_rpc import block_builder
    from bee_rpc.utils import block_pointer

    from protos import celaut_pb2 as celaut
    from protos import registry_pb2
    from src.commands.import_bee import _compute_service_hash
    from src.identity import schemas
    from src.utils import descriptor_blocks, quantities, service_canonical
    from src.utils.config import ConfigManager
    from src.utils.hashing import get_configured_hash_spec
    from src.utils.arch_guard import host_arch_tag
    from tests import network_fixtures
    from tests.architecture_helper import set_architecture

    config = ConfigManager()
    filesystem = os.path.join(config.get("CACHE"), "two-node-filesystem")
    filesystem_message = celaut.Service.Container.Filesystem()
    branch = filesystem_message.branch.add()
    branch.name = "bin"
    branch.file = tag.encode() * 1000
    with open(filesystem, "wb") as f:
        f.write(filesystem_message.SerializeToString())
    block, _ = block_builder.create_block(file_path=filesystem, copy=True)
    os.remove(filesystem)

    service = celaut.Service()
    service.container.init.entry_path.extend(["bin"])
    set_architecture(service.container, host_arch_tag())
    size = registry_pb2.Sysresources(
        mem_limit=256 * 2 ** 20, cpu_period=100000, cpu_quota=50000, disk_space=2 ** 30)
    quantities.set_container(service.container.resources, at_init=size, at_most=size)
    service.api.slot.append(network_fixtures.slot(port=_two_node_env.SLOT))

    service.schema.CopyFrom(schemas.schema(service.DESCRIPTOR.full_name))
    blocks = [block]
    service.bibliography.extend(descriptor_blocks.blocked_bibliography(
        [service], blocks, extras=schemas.documents(service.DESCRIPTOR.full_name)))
    service.container.filesystem = block_pointer(block_id=block).SerializeToString()
    descriptor_blocks.block_texts(service, blocks)
    _, directory = block_builder.build_multiblock(
        pf_object_with_block_pointers=service, blocks=blocks)
    service_canonical.enforce_spec_path(directory, "The test service")

    spec = get_configured_hash_spec()
    service_id = _compute_service_hash(directory, spec)
    shutil.move(directory, os.path.join(config.get("REGISTRY"), service_id))
    metadata = registry_pb2.Metadata(hashtag=registry_pb2.Metadata.HashTag(
        hash=[celaut.Hash(type=spec.id_bytes, value=bytes.fromhex(service_id))], tag=[tag]))
    with open(os.path.join(config.get("METADATA_REGISTRY"), service_id), "wb") as f:
        f.write(metadata.SerializeToString())
    print(f"SERVICE {service_id}")


def resolve(peer_id: str) -> None:
    """Ask ``peer_id`` for the members of the domain of the test (ResolveNetwork)."""
    from src.identity.grpc_transport import peer_channel
    from src.manager.manager import get_client_id_on_other_peer
    from src.utils import network_domain
    from src.utils.bee_client import BeeClient
    from tests import network_fixtures

    extras: list = []
    network = network_domain.local_form(
        network_fixtures.network(_two_node_env.DOMAIN), None, extras)
    answer = BeeClient.resolve_network(
        peer_channel(peer_id), network, timeout=30,
        client_id=get_client_id_on_other_peer(peer_id=peer_id), extras=extras)
    found = [f"{uri.ip}:{uri.port}" for instance in answer.peer_instances
             for slot in instance.uri_slot for uri in slot.uri]
    print("RESOLVED " + json.dumps(found))


def peer_statement(peer_id: str) -> None:
    """Read the statement of this node's account on ``peer_id`` and check its chain."""
    import time

    from src.manager import statement_check
    from src.manager.manager import get_client_id_on_other_peer

    client_id = get_client_id_on_other_peer(peer_id=peer_id)
    statement = statement_check.read(peer_id, client_id, token="", from_seq=1, rows=200)
    start = statement_check.Mark.new_account(client_id, ts=0)
    chain = statement_check.verify_chain(statement, start, now=time.time(), from_seq=1)
    assert chain.rows is not None, chain
    print("STATEMENT " + json.dumps({
        "balance": statement_check.number_of(statement.balance),
        "movements": len(statement.movements)}))


def main(root: str, index: int, command: str, *args: str) -> int:
    _two_node_env.load(root, index)
    if command == "publish":
        publish(*args)
    elif command == "connect":
        from src.commands.connect import connect
        return 0 if connect(args[0]) else 1
    elif command == "deposit":
        from src.commands.increase_peer_deposit import increase_peer_deposit
        increase_peer_deposit(args[0], args[1])
    elif command == "execute":
        from src.commands.execute import execute
        execute(args[0])
    elif command == "force_execution":
        from src.commands.force_execution import force_execution
        force_execution(args[0], args[1], initial_mu=int(args[2]))
    elif command == "tunnel":
        from src.commands.tunnel import tunnel
        return 0 if tunnel(args[0], _two_node_env.SLOT) else 1
    elif command == "resolve":
        resolve(*args)
    elif command == "peer-statement":
        peer_statement(*args)
    elif command == "statement":
        from src.commands.statement import statement_command
        return 0 if statement_command(list(args)) else 1
    elif command == "kill":
        from src.commands.kill import kill
        return 0 if kill(args[0]) else 1
    elif command == "prune":
        from src.commands.prune import prune
        prune(list(args))
    else:
        raise SystemExit(f"unknown command {command}")
    return 0


if __name__ == "__main__":
    code = main(sys.argv[1], int(sys.argv[2]), *sys.argv[3:])
    sys.stdout.flush()
    # The daemon threads of the node must not keep the command alive.
    os._exit(code or 0)
