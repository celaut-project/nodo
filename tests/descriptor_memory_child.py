"""The operations of ``test_descriptor_memory_e2e.py``, one for each process.

``python -c "from tests.descriptor_memory_child import main; main()" OP ROOT SIZE``. The
process prepares what is not part of the operation, writes ``@@ready``, waits for a line,
runs the operation, writes ``@@done`` and its result, and waits for the end of its input.
The parent reads the memory of this process between the two marks.

Each big text is written in pieces, so no step holds one.
"""
import hashlib
import json
import mmap
import os
import resource
import shutil
import sys
from unittest.mock import patch

MB = 1024 * 1024
PIECE = MB
#: The most private memory that an operation can take over the start of the process. An
#: operation that loads a text stops here, and does not take the memory of the machine.
CEILING = 1536 * MB

#: The texts of the chain of a big service are not bigger than this.
CHAIN_TEXT = 256 * MB

ANNOUNCEMENT_OPS = ("announcement_build", "announcement_receive", "announcement_introduce",
                    "announcement_validate", "announcement_compare", "announcement_store",
                    "announcement_compare_stored", "announcement_relay")
SERVICE_OPS = ("service_build", "service_send", "service_receive", "service_validate",
               "service_identify", "service_store", "service_compare", "service_decide", "service_define",
               "service_resolve", "service_record", "service_report")
INLINE_OPS = ("inline_build", "inline_import", "inline_validate", "inline_store")


def _paths(root, side):
    base = os.path.join(root, side)
    out = {name: os.path.join(base, name) + os.sep
           for name in ("blocks", "cache", "registry", "metadata", "store")}
    for path in out.values():
        os.makedirs(path, exist_ok=True)
    return out


def _text(seed: str, size: int):
    """``size`` bytes that depend on ``seed``, in pieces."""
    base = hashlib.shake_256(seed.encode()).digest(PIECE)
    for index in range(0, size, PIECE):
        piece = b"%016d" % index + base[16:]
        yield piece[:size - index]


def _state(root, **values):
    path = os.path.join(root, "state.json")
    state = {}
    if os.path.exists(path):
        with open(path) as f:
            state = json.load(f)
    if values:
        state.update(values)
        with open(path, "w") as f:
            json.dump(state, f)
    return state


def _node(root, side):
    """This process is a node in ``root/side``. Call it after the imports: some of them set
    the directories."""
    from bee_rpc.utils import Enviroment, modify_env

    from src.gateway import utils as gateway_utils
    from src.utils import descriptor_block_index, descriptor_store, partial_service
    from src.utils import service_content
    from src.utils import utils as nodo_utils

    paths = _paths(root, side)
    modify_env(cache_dir=paths["cache"], block_dir=paths["blocks"])
    os.makedirs(Enviroment.cache_dir, exist_ok=True)
    for module, name, value in (
            (nodo_utils, "REGISTRY", paths["registry"]),
            (nodo_utils, "METADATA_REGISTRY", paths["metadata"]),
            (gateway_utils, "REGISTRY", paths["registry"]),
            (gateway_utils, "METADATA_REGISTRY", paths["metadata"]),
            (partial_service, "REGISTRY", paths["registry"]),
            (partial_service, "BLOCKDIR", paths["blocks"]),
            (service_content, "REGISTRY", paths["registry"])):
        setattr(module, name, value)
    descriptor_store.store_dir = lambda: paths["store"]
    descriptor_block_index.use()
    descriptor_block_index.build()
    return paths


# -- An announcement: a Signed Peer with big texts in its bibliography -----------------------

def _announcement_file(root):
    return os.path.join(root, "announcement")


def _small_announcement():
    from tests.test_received_signed import KEY, announcement
    from src.identity import signed
    return signed.wrap_with(announcement(), KEY)


def announcement_build(root, size):
    """``size`` bytes of texts, in two entries. The second one names the first one."""
    from protos import celaut_pb2 as pb
    from tests.test_received_signed import KEY, field, varint

    _node(root, "receiver")
    body = pb.Signed.Body.FromString(_small_announcement().body)
    first = len(body.bibliography)
    half = size // 2

    def entry_head(length, more):
        part = varint(1 << 3 | 2) + varint(length)
        whole = varint(1 << 3 | 2) + varint(len(part) + length) + part
        return varint(5 << 3 | 2) + varint(len(whole) + length + len(more)) + whole, more

    ref = pb.Descriptor()
    ref.parts.add().ref = first
    pieces = [(body.SerializeToString(), None)]
    for name, more in (("first", b""), ("second", ref.SerializeToString())):
        head, tail = entry_head(half, more)
        pieces += [(head, name), (tail, None)]
    total = sum(len(data) for data, _ in pieces) + 2 * half

    def operation():
        path = _announcement_file(root)
        start = varint(1 << 3 | 2) + varint(total)
        with open(path, "w+b") as f:
            f.write(start)
            for data, name in pieces:
                f.write(data)
                if name:
                    f.writelines(_text(name, half))
            f.flush()
            with mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as view, \
                    memoryview(view) as whole, whole[len(start):] as signed_bytes:
                signature = KEY.sign(signed_bytes)
            f.write(field(2, signature))
        _state(root, first=first)

    return operation


def _received(root, copy_name):
    """The ``ReceivedSigned`` of a copy of the announcement: the receive removes it."""
    from bee_rpc.client import Dir

    from protos import celaut_pb2 as pb
    from src.utils import received_signed

    path = os.path.join(_paths(root, "receiver")["cache"], copy_name)
    shutil.copyfile(_announcement_file(root), path)
    received = received_signed.receive(Dir(dir=path, _type=pb.Signed))
    assert isinstance(received, received_signed.ReceivedSigned)
    return received


def _warm():
    """The caches of the files of the contract are not part of an operation."""
    from bee_rpc.client import Dir

    from protos import celaut_pb2 as pb
    from src.identity import signed
    from src.utils import descriptor_store, received_signed
    from bee_rpc.utils import Enviroment

    handle = os.path.join(Enviroment.cache_dir, "small")
    with open(handle, "wb") as f:
        f.write(_small_announcement().SerializeToString())
    small = received_signed.receive(Dir(dir=handle, _type=pb.Signed))
    assert signed.open_signed(small, pb.Peer)
    descriptor_store.compact_received(small)


def announcement_receive(root, size):
    """From the stream of a peer (``IntroducePeer``) to a ``ReceivedSigned``."""
    from bee_rpc.client import Dir, serialize_to_buffer

    from protos import celaut_pb2 as pb
    from bee_rpc.buffer_pb2 import Buffer
    from src.utils import received_signed
    from src.utils.bee_client import BeeClient

    _node(root, "receiver")
    _warm()
    stream = os.path.join(root, "announcement.stream")
    with open(stream, "wb") as f:
        for buffer in serialize_to_buffer(
                Dir(dir=_announcement_file(root), _type=pb.Signed), indices={1: pb.Signed}):
            data = buffer.SerializeToString()
            f.write(len(data).to_bytes(4, "big") + data)

    def operation():
        item = next(iter(BeeClient.parse(
            _buffers(stream, Buffer), indices={1: pb.Signed},
            partitions_message_mode={1: False})))
        received = received_signed.receive(item)
        assert isinstance(received, received_signed.ReceivedSigned)

    return operation


def announcement_introduce(root, size):
    """The server side of ``IntroducePeer``: from the request stream of a peer to the rows
    of the database."""
    from bee_rpc.client import Dir, serialize_to_buffer

    from protos import celaut_pb2 as pb
    from bee_rpc.buffer_pb2 import Buffer
    from src.gateway import client_gate
    from src.gateway.gateway import Gateway
    from src.manager import manager
    from src.utils import peer_gossip
    from tests.test_peer_identity_registration import _PeerFixture

    _node(root, "receiver")
    _warm()
    database = _PeerFixture()
    database.setUp()
    small = _small_announcement()
    signer = peer_gossip.signer_of(small)

    def introduce(signed):
        """Write the request with ``signed``, and give the call that serves it."""
        stream = os.path.join(root, "introduce.stream")
        with open(stream, "wb") as f:
            for buffer in serialize_to_buffer(
                    iter([pb.Client(client_id="c"), signed]),
                    indices={1: pb.Signed, 2: pb.Client}):
                data = buffer.SerializeToString()
                f.write(len(data).to_bytes(4, "big") + data)

        def serve():
            with patch.object(client_gate, "require_caller",
                              lambda context, client_id: client_id):
                assert list(Gateway().IntroducePeer(_buffers(stream, Buffer), None))
            assert manager.sc.get_peers_id() == [signer]

        return serve

    introduce(small)()  # The caches of a node are not part of the call.
    database.tearDown()
    database.setUp()
    return introduce(Dir(dir=_announcement_file(root), _type=pb.Signed))


def announcement_validate(root, size):
    """The signature, the schema of the context and the bibliography."""
    from protos import celaut_pb2 as pb
    from src.identity import signed

    _node(root, "receiver")
    _warm()
    received = _received(root, "validate")

    def operation():
        assert signed.open_signed(received, pb.Peer)

    return operation


def _big_entry(bibliography):
    return bibliography[len(bibliography) - 1]


def announcement_compare(root, size):
    """Two received announcements: the entries with the big texts are equal, and have one
    local hash."""
    from src.utils import descriptor_file, peer_gossip

    _node(root, "receiver")
    _warm()
    one, two = _received(root, "one"), _received(root, "two")

    def operation():
        a, b = peer_gossip.bibliography_of(one), peer_gossip.bibliography_of(two)
        assert descriptor_file.equal(_big_entry(a), a, _big_entry(b), b)
        assert descriptor_file.local_hash(_big_entry(a), a) \
            == descriptor_file.local_hash(_big_entry(b), b)

    return operation


def announcement_store(root, size):
    """The bytes of the database row and the files of the descriptor store."""
    from src.database import sql_connection

    _node(root, "receiver")
    _warm()
    received = _received(root, "store")

    def operation():
        stored = sql_connection._compact(received)
        assert len(stored) < MB
        with open(os.path.join(root, "row"), "wb") as f:
            f.write(stored)

    return operation


def _row(root):
    with open(os.path.join(root, "row"), "rb") as f:
        return f.read()


def announcement_compare_stored(root, size):
    """A stored announcement against a received one."""
    from protos import celaut_pb2 as pb
    from src.utils import descriptor_file, descriptor_store, peer_gossip

    _node(root, "receiver")
    _warm()
    received = _received(root, "compare")
    body = pb.Signed.Body.FromString(pb.Signed.FromString(_row(root)).body)

    def operation():
        stored = descriptor_store.lazy_bibliography(body.bibliography)
        other = peer_gossip.bibliography_of(received)
        assert descriptor_file.equal(_big_entry(stored), stored, _big_entry(other), other)

    return operation


def announcement_relay(root, size):
    """The node sends a stored announcement of another peer (``ListPeers``)."""
    from protos import celaut_pb2 as pb
    from protos.gateway_bee import rpc_output
    from src.database import sql_connection
    from src.utils import peer_gossip
    from src.utils.bee_client import BeeClient

    _node(root, "receiver")
    _warm()
    signer = peer_gossip.signer_of(_small_announcement())
    row = _row(root)

    class Rows:
        def get_peers_id(self):
            return [signer]

        def get_peer_advertisement(self, peer_id):
            return sql_connection._open(row)

    def operation():
        sent = 0
        with patch.object(peer_gossip, "relayable_peer", lambda *a, **k: True):
            for buffer in BeeClient.respond(
                    peer_gossip.iter_gossip_peers(Rows(), limit=1),
                    indices=rpc_output("ListPeers")):
                sent += len(buffer.chunk)
        assert sent > size, sent

    return operation


# -- A service: a stored service with big texts that are blocks ------------------------------

def _chain_names(size):
    """The names of the texts of the chain, and the size of each text of the service."""
    links = max(2, -(-size // CHAIN_TEXT) - 1)
    names = [f"chain-{i}" for i in range(links)]
    return names, size // (links + 1)


def _block(paths, name, size):
    from bee_rpc import block_builder

    path = os.path.join(paths["cache"], name)
    with open(path, "wb") as f:
        f.writelines(_text(name, size))
    block, _ = block_builder.create_block(file_path=path, copy=True)
    os.remove(path)
    return block


def service_build(root, size):
    """The service of ``test_start_outline``, which has a descriptor in each part that a
    start reads, with ``size`` bytes of texts. The big entry of the bibliography starts a
    chain of references to other big entries. The services of its workloads name one more
    big text."""
    from bee_rpc import block_builder
    from bee_rpc.utils import block_pointer

    from protos import celaut_pb2 as celaut
    from protos import registry_pb2
    from src.commands import import_bee
    from src.utils import descriptor_blocks, partial_service
    from src.utils.hashing import get_configured_hash_spec
    from src.virtualizers import architecture
    from tests import test_start_outline as start
    from tests.test_service_outline import _extra

    paths = _node(root, "sender")
    architecture._SUPPORTED = {"linux/amd64"}

    def operation():
        small = 4096
        names, each = _chain_names(size)
        service, filesystem = start._service(small)
        service.bibliography.extend(start.descriptor_file.message_bibliography(
            [service, filesystem], extras=[_extra(small)]))
        blocks = {name: _block(paths, name, each) for name in names + ["workload"]}
        marks = {_extra(small).parts[0].text: names[0],
                 _extra(small, b"b").parts[0].text: "workload"}

        first = [part for entry in service.bibliography for part in entry.parts
                 if marks.get(part.text) == names[0]]
        assert len(first) == 1
        index = next(i for i, entry in enumerate(service.bibliography)
                     if any(marks.get(part.text) == names[0] for part in entry.parts))
        for name in names[1:]:
            service.bibliography[index].parts.add().ref = len(service.bibliography)
            index = len(service.bibliography)
            text = name.encode()
            service.bibliography.add().parts.add().text = text
            marks[text] = name

        block_ids = [bytes.fromhex(descriptor_blocks.ensure_block(
            filesystem.SerializeToString()))]
        service.container.filesystem = block_pointer(
            block_id=block_ids[0]).SerializeToString()
        for part in descriptor_blocks._texts(service):
            name = marks.get(part.text)
            if name:
                block_id = blocks[name]
                part.text = block_pointer(block_id=block_id).SerializeToString()
                if block_id not in block_ids:
                    block_ids.append(block_id)
        assert len(block_ids) == len(blocks) + 1, "a big text is not in the service"
        assert descriptor_blocks.block_texts(service, block_ids)
        _, built = block_builder.build_multiblock(service, block_ids)
        built = built.rstrip(os.sep)
        spec = get_configured_hash_spec()
        service_id = import_bee._compute_service_hash(built, spec)
        partial_service.keep_blocks(built)
        shutil.move(built, paths["registry"] + service_id)
        record = registry_pb2.Metadata(hashtag=registry_pb2.Metadata.HashTag(
            hash=[celaut.Hash(type=spec.id_bytes, value=bytes.fromhex(service_id))]))
        with open(paths["metadata"] + service_id, "wb") as f:
            f.write(record.SerializeToString())
        _state(root, id=service_id, links=len(names))

    return operation


def _buffers(path, cls):
    with open(path, "rb") as f:
        while True:
            head = f.read(4)
            if not head:
                return
            yield cls.FromString(f.read(int.from_bytes(head, "big")))


def service_send(root, size):
    """The answer of ``GetService``, as the node serializes it."""
    from protos.gateway_bee import rpc_output
    from src.utils import utils as nodo_utils
    from src.utils.bee_client import BeeClient

    _node(root, "sender")
    service_id = _state(root)["id"]
    stream = os.path.join(root, "service.stream")

    def operation():
        sent = 0
        with open(stream, "wb") as f:
            for buffer in BeeClient.respond(
                    nodo_utils.service_extended(
                        metadata=nodo_utils.read_metadata_from_disk(service_id)),
                    indices=rpc_output("GetService")):
                data = buffer.SerializeToString()
                sent += len(data)
                f.write(len(data).to_bytes(4, "big") + data)
        assert sent > size, sent

    return operation


def service_receive(root, size):
    """The stream to a directory on disk, with its blocks, as the node parses it."""
    from bee_rpc.client import Dir

    from bee_rpc.buffer_pb2 import Buffer
    from protos.gateway_bee import GetService_output_message_mode, rpc_output
    from src.utils.bee_client import BeeClient

    _node(root, "receiver")
    stream = os.path.join(root, "service.stream")

    def operation():
        received = [item for item in BeeClient.parse(
            _buffers(stream, Buffer), indices=rpc_output("GetService"),
            partitions_message_mode=dict(GetService_output_message_mode),
            max_dir_size=2 * size + 64 * MB) if isinstance(item, Dir)]
        assert len(received) == 1
        _state(root, received=str(received[0].dir))
        os.remove(stream)

    return operation


def service_validate(root, size):
    """What the node does before it keeps a received service."""
    from src.utils import service_canonical

    _node(root, "receiver")
    state = _state(root)

    def operation():
        directory = state["received"]
        service_canonical.verify_received_id(directory, state["id"])
        service_canonical.enforce_spec_path(directory, "The service")
        service_canonical.enforce_bibliography_path(directory, "The service")

    return operation


def service_identify(root, size):
    """The id of the service: the hash of its expanded bytes."""
    from src.commands import import_bee
    from src.utils.hashing import get_configured_hash_spec

    _node(root, "receiver")
    state = _state(root)

    def operation():
        assert import_bee._compute_service_hash(
            state["received"], get_configured_hash_spec()) == state["id"]

    return operation


def service_store(root, size):
    """The received service goes to the registry."""
    from src.gateway import utils as gateway_utils
    from src.utils import utils as nodo_utils

    paths = _node(root, "receiver")
    state = _state(root)

    def operation():
        assert gateway_utils.save_service(
            metadata=nodo_utils.read_metadata_from_disk(state["id"]),
            service_dir=state["received"], service_hash=state["id"])
        assert os.path.isdir(paths["registry"] + state["id"])

    return operation


def service_compare(root, size):
    """The big descriptors of the stored service against the ones of a second read."""
    from src.utils import descriptor_file
    from src.utils import utils as nodo_utils

    _node(root, "receiver")
    state = _state(root)

    def operation():
        one, two = (nodo_utils.load_service_outline(state["id"]) for _ in range(2))
        a, b = one.api.slot[0].protocol[0].protocol, two.api.slot[0].protocol[0].protocol
        assert descriptor_file.equal(a, one.bibliography, b, two.bibliography)
        assert descriptor_file.local_hash(a, one.bibliography) \
            == descriptor_file.local_hash(b, two.bibliography)

    return operation


def _started(root, read):
    """The operation that gives the outline of the stored service to ``read``."""
    from src.utils import utils as nodo_utils
    from src.virtualizers import architecture

    _node(root, "receiver")
    architecture._SUPPORTED = {"linux/amd64"}
    state = _state(root)

    def operation():
        spec = nodo_utils.read_service_outline(state["id"])
        assert spec is not None
        read(spec)

    return operation


def service_decide(root, size):
    """What a start decides from the stored service: resources, networks, shares,
    workloads."""
    from tests import test_start_outline as start

    return _started(root, start._decisions)


def service_define(root, size):
    """The definition of the instance, which the start answers and the node stores."""
    from protos import celaut_pb2 as celaut
    from src.gateway.launcher.local_execution import local_execution

    def read(spec):
        with patch.object(local_execution.sc, "get_internal_instance", return_value=b""):
            local_execution._definition(spec, [celaut.Instance.Uri_Slot(internal_port=5432)])

    return _started(root, read)


def service_resolve(root, size):
    """The network resolutions of the ``ConfigurationFile`` of the guest."""
    from src.virtualizers.microvm import rootfs

    def read(spec):
        with patch.object(rootfs, "resolve_network", return_value=[]):
            rootfs.build_network_resolution(spec, father_id="", config=None)

    return _started(root, read)


def service_record(root, size):
    """The record of the variables of the instance and the requests for its shares."""
    from protos import celaut_pb2 as celaut
    from src.gateway.launcher.local_execution import local_execution
    from tests import test_start_outline as start

    def read(spec):
        config = celaut.Configuration()
        config.environment_variables.add(key="DATA", value=b"x")
        local_execution._serialize_envs(config, spec)
        start._network_shares(spec)

    return _started(root, read)


def service_report(root, size):
    """``nodo inspect`` of the stored service."""
    from src.commands import inspect_service
    from src.utils import service_report as reports

    return _started(root, lambda spec: reports.build_report(
        "id", spec, shares=inspect_service._shares(spec),
        node=inspect_service._node_context(spec)))


# -- A service that a peer sends with its big texts inline (#952) ----------------------------

#: The number of big texts of the service.
INLINE_TEXTS = 4


def _inline_pieces(size):
    """The bytes of a service with ``size`` bytes of texts, all inline, in pieces."""
    from protos import celaut_pb2 as celaut
    from tests.test_received_signed import varint

    def head(number, length):
        return varint(number << 3 | 2) + varint(length)

    service = celaut.Service(prose="a service with inline texts")
    service.container.architecture.parts.add().text = b"linux/amd64"
    # ``bibliography`` is the last field of a Service.
    yield service.SerializeToString()
    each = size // INLINE_TEXTS
    number = celaut.Service.DESCRIPTOR.fields_by_name["bibliography"].number
    for index in range(INLINE_TEXTS):
        part = len(head(1, each)) + each  # The text of a Part.
        entry = len(head(1, part)) + part  # The Part of a Descriptor.
        yield head(number, entry) + head(1, part) + head(1, each)
        yield from _text(f"inline-{index}", each)


def inline_build(root, size):
    """The service in one file, as a receive gives it, and as a ``.celaut.bee``."""
    from bee_rpc.client import Dir, serialize_to_buffer

    from protos import celaut_pb2 as celaut
    from protos import registry_pb2
    from src.utils.hashing import get_configured_hash_spec, hash_stream

    paths = _node(root, "receiver")

    def operation():
        spec = get_configured_hash_spec()
        service_id = hash_stream(_inline_pieces(size), spec).hex()
        path = os.path.join(paths["cache"], "received")
        with open(path, "wb") as f:
            f.writelines(_inline_pieces(size))
        record = registry_pb2.Metadata(hashtag=registry_pb2.Metadata.HashTag(
            hash=[celaut.Hash(type=spec.id_bytes, value=bytes.fromhex(service_id))]))
        with open(os.path.join(root, "service.bee"), "wb") as f:
            for buffer in serialize_to_buffer(
                    iter([record, Dir(dir=path, _type=celaut.Service)]),
                    indices={1: registry_pb2.Metadata, 2: celaut.Service}):
                data = buffer.SerializeToString()
                f.write(len(data).to_bytes(4, "big") + data)
        _state(root, id=service_id, received=path)

    return operation


def inline_import(root, size):
    """``nodo import`` of the service: receive, checks and store."""
    from src.commands import import_bee

    paths = _node(root, "importer")
    state = _state(root)
    for name, value in (("REGISTRY", paths["registry"]),
                        ("METADATA_REGISTRY", paths["metadata"]),
                        ("BLOCKDIR", paths["blocks"]), ("VALIDATE_ON_IMPORT", True)):
        setattr(import_bee, name, value)

    def operation():
        with patch("src.utils.partial_service.REGISTRY", paths["registry"]):
            assert import_bee.import_bee(os.path.join(root, "service.bee")) == state["id"]

    return operation


def inline_validate(root, size):
    """What the node does before it keeps a received service."""
    from src.utils import service_canonical

    _node(root, "receiver")
    state = _state(root)

    def operation():
        directory = state["received"]
        service_canonical.verify_received_id(directory, state["id"])
        service_canonical.block_inline_texts(directory, "The service")
        service_canonical.enforce_spec_path(directory, "The service")
        service_canonical.enforce_bibliography_path(directory, "The service")

    return operation


def inline_store(root, size):
    """``save_service`` of the received service."""
    from protos import celaut_pb2 as celaut
    from protos import registry_pb2
    from src.gateway import utils as gateway_utils
    from src.utils.hashing import get_configured_hash_spec

    paths = _node(root, "receiver")
    state = _state(root)
    spec = get_configured_hash_spec()
    record = registry_pb2.Metadata(hashtag=registry_pb2.Metadata.HashTag(
        hash=[celaut.Hash(type=spec.id_bytes, value=bytes.fromhex(state["id"]))]))

    def operation():
        assert gateway_utils.save_service(
            metadata=record, service_dir=state["received"], service_hash=state["id"])
        assert os.path.isdir(paths["registry"] + state["id"])

    return operation


def _status(name):
    with open("/proc/self/status") as f:
        return next(int(line.split()[1]) * 1024 for line in f if line.startswith(name + ":"))


def main():
    name, root, size = sys.argv[1], sys.argv[2], int(sys.argv[3])
    from tests.config_bootstrap import load_example_config
    load_example_config()
    operation = globals()[name](root, size)

    soft, hard = resource.getrlimit(resource.RLIMIT_DATA)
    resource.setrlimit(resource.RLIMIT_DATA, (_status("VmData") + CEILING, hard))
    with open("/proc/self/clear_refs", "w") as f:
        f.write("5")  # The peak of the RSS starts here.
    print("\n@@ready", flush=True)
    sys.stdin.readline()
    error = ""
    try:
        operation()
    except BaseException as e:  # noqa: B036 (the parent reports it)
        import traceback
        traceback.print_exc()
        error = f"{type(e).__name__}: {e}"[:600]
    peak = _status("VmHWM")
    print("\n@@done " + json.dumps({"error": error, "hwm": peak}), flush=True)
    sys.stdin.readline()
