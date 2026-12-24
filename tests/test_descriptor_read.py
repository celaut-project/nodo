"""Reading a received directory (``src/utils/descriptor_blocks.py``): the tail block, and the
limit for a message that goes to memory.
"""
import json
import os
import shutil
from unittest.mock import patch

import pytest
from bee_rpc import block_builder
from bee_rpc.client import Dir, parse_from_buffer, serialize_to_buffer
from bee_rpc.reader import read_multiblock_directory
from bee_rpc.utils import METADATA_FILE_NAME, Enviroment, MessageTooLarge, block_pointer

from tests.config_bootstrap import load_example_config
load_example_config()

from protos import celaut_pb2 as pb
from protos import celaut_pb2_grpc
from protos.gateway_bee import rpc_output
from src.utils import descriptor_blocks, service_canonical, stored_form
from src.utils.bee_client import BeeClient
from src.utils.block_tree import manifest_block_ids
from tests.test_descriptor_blocks import document


@pytest.fixture(autouse=True)
def block_dir(monkeypatch, tmp_path):
    directory = str(tmp_path / "blocks") + "/"
    os.makedirs(directory)
    monkeypatch.setattr(Enviroment, "block_dir", directory)
    monkeypatch.setattr(Enviroment, "cache_dir", str(tmp_path / "cache") + "/")
    os.makedirs(Enviroment.cache_dir)
    monkeypatch.setattr(Enviroment, "block_depth", 3)
    monkeypatch.setattr(Enviroment, "resolve_block", None)
    descriptor_blocks._text_ids.clear()
    descriptor_blocks._body_ids.clear()
    yield directory
    shutil.rmtree(directory, ignore_errors=True)


def _service():
    service = pb.Service()
    service.container.architecture.parts.add().text = b"an architecture"
    service.bibliography.extend(document())
    return service


def _receive(message, sender_blocks_kept: bool = True) -> Dir:
    """``message`` in its transport form, received to a directory."""
    stream = list(serialize_to_buffer(descriptor_blocks.wire(message),
                                      indices={1: type(message)}))
    if not sender_blocks_kept:  # The receiver holds no block of the sender.
        shutil.rmtree(Enviroment.block_dir)
        os.makedirs(Enviroment.block_dir)
    received, = parse_from_buffer(iter(stream), indices={1: type(message)},
                                  partitions_message_mode=False)
    return received


def _expansion(path: str) -> bytes:
    return b"".join(read_multiblock_directory(path, ignore_blocks=True))


def test_the_reader_refuses_a_tail_block():
    received = _receive(_service(), sender_blocks_kept=False)
    with pytest.raises(stored_form.StoredFormError):
        stored_form.read(received.dir)


@pytest.mark.parametrize("depth", [1, 3])
def test_a_service_with_a_tail_block_is_read_after_the_check(depth, monkeypatch):
    monkeypatch.setattr(Enviroment, "block_depth", depth)
    service = _service()
    received = _receive(service, sender_blocks_kept=False)
    service_canonical.enforce_bibliography_path(received.dir)
    assert _expansion(received.dir) == service.SerializeToString()
    stored = descriptor_blocks.read_stored(received.dir)
    # With framed blocks inside, a text of the tail block stays a block.
    assert bool(stored.texts) == (depth > 1)
    assert descriptor_blocks.expand_bibliographies(stored) == service
    descriptor_blocks.store_texts_as_blocks(received.dir)
    stored = descriptor_blocks.read_stored(received.dir)
    assert stored.texts
    assert descriptor_blocks.expand_bibliographies(stored) == service


def test_a_block_before_the_tail_block_stays_a_block():
    head = pb.Service()
    filesystem = descriptor_blocks.ensure_block(os.urandom(5000))
    head.container.filesystem = block_pointer(
        block_id=bytes.fromhex(filesystem)).SerializeToString()
    _, directory = block_builder.build_multiblock(
        pf_object_with_block_pointers=head, blocks=[bytes.fromhex(filesystem)])
    tail = pb.Service()
    tail.bibliography.extend(document())
    tail_id = descriptor_blocks._block_of(tail, tail.SerializeToString())
    with open(directory + METADATA_FILE_NAME) as f:
        entries = json.load(f)
    last = max(e for e in entries if isinstance(e, int)) + 1
    open(directory + str(last), "wb").close()
    with open(directory + METADATA_FILE_NAME, "w") as f:
        json.dump(entries + [[tail_id.hex(), []], last], f)
    expanded = _expansion(directory)

    service_canonical.enforce_bibliography_path(directory)

    assert _expansion(directory) == expanded
    assert descriptor_blocks.service_blocks(directory)
    assert len(manifest_block_ids(directory)) == 2
    assert filesystem in manifest_block_ids(directory)


def test_a_tail_block_that_the_node_does_not_hold_is_refused():
    received = _receive(_service(), sender_blocks_kept=False)
    shutil.rmtree(Enviroment.block_dir)
    os.makedirs(Enviroment.block_dir)
    with pytest.raises(service_canonical.ServiceNotCanonical):
        service_canonical.enforce_bibliography_path(received.dir)


def test_a_directory_with_no_tail_block_does_not_change(tmp_path):
    received = _receive(_service())
    service_canonical.enforce_bibliography_path(received.dir)
    with open(os.path.join(received.dir, METADATA_FILE_NAME), "rb") as f:
        before = f.read()
    descriptor_blocks.splice_tail_block(received.dir)
    with open(os.path.join(received.dir, METADATA_FILE_NAME), "rb") as f:
        assert f.read() == before


@pytest.mark.parametrize("method, answer, call", [
    ("GenerateClient", pb.PoWRequired(challenge="a:b:1:c", difficulty=1, bibliography=document()),
     lambda: BeeClient.generate_client(None, client_seed="seed")),
    ("ResolveNetwork", pb.ConfigurationFile.NetworkResolution(bibliography=document()),
     lambda: BeeClient.resolve_network(None, pb.Service.Network())),
])
def test_an_answer_with_a_tail_block_is_received_to_a_directory(method, answer, call):
    assert descriptor_blocks.to_wire(answer) is not None

    class Stub:
        def __init__(self, channel):
            setattr(self, method, lambda requests, timeout=None: BeeClient.respond(
                answer, indices=rpc_output(method)))

    with patch.object(celaut_pb2_grpc, "GatewayStub", Stub), \
            patch.object(descriptor_blocks, "read_message",
                         wraps=descriptor_blocks.read_message) as read:
        assert call() == answer
    assert isinstance(read.call_args.args[0], Dir)


def test_read_message_has_the_limit_of_a_message_in_memory(monkeypatch):
    service = _service()
    size = len(service.SerializeToString())
    monkeypatch.setattr(Enviroment, "max_inline_size", size)
    received = _receive(service)
    assert descriptor_blocks.read_message(received) == service
    monkeypatch.setattr(Enviroment, "max_inline_size", size - 1)
    received = _receive(service)
    with pytest.raises(MessageTooLarge):
        descriptor_blocks.read_message(received)
    assert not os.path.exists(received.dir)
