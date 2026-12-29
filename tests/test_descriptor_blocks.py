"""The transport form of an artifact with descriptors: documents as bee-rpc blocks.

The writer (``src/utils/descriptor_blocks.py``) must keep one rule: the bytes that a peer reads
after it expands the blocks are the bytes that were signed or hashed.
"""
import hashlib
import inspect
import os
import shutil
import subprocess
import sys
import tempfile
import threading

import grpc
import pytest
from bee_rpc import block_builder, buffer_pb2
from bee_rpc import client as bee
from bee_rpc.client import Dir, parse_from_buffer, serialize_to_buffer
from bee_rpc.control import StreamControl, skip_buffer
from bee_rpc.reader import read_multiblock_directory
from bee_rpc.utils import Enviroment, block_pointer

from tests.config_bootstrap import load_example_config
load_example_config()

from protos import celaut_pb2 as pb
from protos.gateway_bee import rpc_input
from src.identity import signed as signed_mod
from src.utils import descriptor_block_index, descriptor_blocks, descriptor_file
from src.utils.bee_client import BeeClient
from tests.test_gossip import signed_peer


@pytest.fixture(autouse=True)
def block_dir(monkeypatch):
    """A block directory of its own, that nests as deep as a node sends. A test that needs
    the texts of the contract calls ``hold_the_contract``."""
    directory = tempfile.mkdtemp(prefix="descriptor-blocks-") + "/"
    monkeypatch.setattr(Enviroment, "block_dir", directory)
    monkeypatch.setattr(Enviroment, "block_depth", 3)
    monkeypatch.setattr(Enviroment, "resolve_block", None)
    descriptor_blocks._text_ids.clear()
    descriptor_blocks._body_ids.clear()
    yield directory
    shutil.rmtree(directory, ignore_errors=True)


def hold_the_contract():
    """What the node does when it starts."""
    descriptor_block_index.use()
    descriptor_block_index.build()


def copies_of_the_contract(directory):
    """The blocks of ``directory`` that are also a text of the contract."""
    descriptor_block_index.build()
    return set(os.listdir(directory)) & set(descriptor_block_index._rows)


def expanded(directory) -> bytes:
    return b"".join(read_multiblock_directory(str(directory), ignore_blocks=True))


def sha3(data: bytes) -> str:
    return hashlib.sha3_256(data).hexdigest()


def document(size=descriptor_blocks.MIN_BLOCK_TEXT, seed=b"d"):
    """A bibliography with a stone and a document that has the shape of the contract."""
    entries = [pb.Descriptor(), pb.Descriptor()]
    entries[0].parts.add(text=b"stone " * 100)
    entries[1].parts.add(text=(seed * size)[:size])
    entries[1].parts.add(ref=0)
    return entries


def test_a_signed_peer_goes_with_its_documents_as_blocks(block_dir):
    signed = signed_peer()
    original = signed.SerializeToString()
    wire = descriptor_blocks.to_wire(signed)
    try:
        assert wire is not None and wire.type is pb.Signed
        # The expanded bytes are the signed bytes: the signature still verifies. The signature
        # goes first and the body goes last, because a reader that parses a message in memory
        # stops at the end of the first block.
        assert expanded(wire.dir) == (pb.Signed(signature=signed.signature).SerializeToString()
                                      + pb.Signed(body=signed.body).SerializeToString())
        assert pb.Signed.FromString(expanded(wire.dir)) == signed
        assert signed_mod.verify(pb.Signed.FromString(expanded(wire.dir)))
        # The body is a block of its own: its id is the hash of the signed bytes.
        assert os.path.isdir(block_dir + sha3(signed.body))
        # Each big document is a block: the one of 22 MB is a file with its exact bytes.
        body = pb.Signed.Body.FromString(signed.body)
        biggest = max((p.text for e in body.bibliography for p in e.parts if p.WhichOneof("part") == "text"),
                      key=len)
        assert len(biggest) > 20_000_000
        with open(block_dir + sha3(biggest), "rb") as f:
            assert f.read() == biggest
        # The message that the sender frames is small: the documents are in the blocks.
        assert len(open(os.path.join(wire.dir, "wbp.bin"), "rb").read()) < 200
        assert len(open(os.path.join(wire.dir, "1"), "rb").read()) < 200
    finally:
        shutil.rmtree(wire.dir)
    # The caller's message is not changed.
    assert signed.SerializeToString() == original


def test_the_body_that_does_not_parse_again_to_the_same_bytes_goes_inline():
    signed = signed_peer()
    # The fields are in another order than the one that the serializer writes. The parser
    # reads them, but a block of the parsed message would not expand to the signed bytes.
    body = pb.Signed.Body.FromString(signed.body)
    bibliography = pb.Signed.Body(bibliography=body.bibliography).SerializeToString()
    del body.bibliography[:]
    odd = pb.Signed(body=bibliography + body.SerializeToString(), signature=signed.signature)
    assert pb.Signed.Body.FromString(odd.body).SerializeToString() != odd.body
    assert descriptor_blocks.to_wire(odd) is None


def test_a_message_with_no_descriptors_goes_as_it_is():
    assert descriptor_blocks.to_wire(pb.Client(client_id="a" * 32)) is None
    client = pb.Client(client_id="a" * 32)
    assert descriptor_blocks.wire(client) is client
    assert descriptor_blocks.wire([]) == []
    assert descriptor_blocks.wire(None) is None


def service_dir(bibliography, prose=""):
    """A service in the registry: a multiblock directory with a block for its filesystem."""
    filesystem = bytes.fromhex(descriptor_blocks.ensure_block(os.urandom(5000)))
    service = pb.Service(prose=prose)
    service.container.filesystem = block_pointer(block_id=filesystem).SerializeToString()
    service.bibliography.extend(bibliography)
    service_id, directory = block_builder.build_multiblock(service, [filesystem])
    return service, filesystem, service_id, directory


def test_a_payment_goes_with_its_bibliography_as_one_block_at_the_end(block_dir):
    """A message with the bibliography as its last field has the other fields first. One
    block with the bibliography follows. A reader in memory gets the same bytes."""
    payment = pb.Payment(deposit_token="token")
    payment.bibliography.extend(document())
    wire = descriptor_blocks.to_wire(payment)
    try:
        assert wire is not None and wire.type is pb.Payment
        assert expanded(wire.dir) == payment.SerializeToString()
        assert os.path.isfile(block_dir + sha3(payment.bibliography[1].parts[0].text))
    finally:
        shutil.rmtree(wire.dir)
    received = next(parse_from_buffer(iter(_stream(payment)), indices={1: pb.Payment},
                                       partitions_message_mode=True))
    assert received == payment


def test_a_pow_required_and_a_service_go_the_same_way(block_dir):
    # The node writes each field. The bibliography is the last one, so it goes as a block.
    required = pb.PoWRequired(challenge="c", difficulty=3, expires_at=1600, issued_at=1000)
    required.bibliography.extend(document())
    service = pb.Service()
    service.bibliography.extend(document(seed=b"s"))
    for message in (required, service):
        wire = descriptor_blocks.to_wire(message)
        try:
            assert wire is not None and wire.type is type(message)
            # The id of a service is the hash of its bytes: the expanded bytes are the same.
            assert expanded(wire.dir) == message.SerializeToString()
        finally:
            shutil.rmtree(wire.dir)


def test_the_size_of_a_text_decides_if_it_is_a_block_and_not_its_descriptor(block_dir):
    """The entries have the shape of a document, of one text, and of a formal with a
    reference between two texts. Only the size of each text counts."""
    limit = descriptor_blocks.MIN_BLOCK_TEXT
    big = [os.urandom(limit), os.urandom(limit), os.urandom(limit)]
    small = [os.urandom(limit - 1), os.urandom(limit - 1)]
    entries = [pb.Descriptor() for _ in range(4)]
    entries[0].parts.add(text=big[0])
    entries[1].parts.add(text=small[0])
    entries[1].parts.add(ref=0)
    entries[2].parts.add(text=small[1])
    entries[2].parts.add(ref=0)
    entries[2].parts.add(text=big[1])
    entries[3].parts.add(text=big[2])
    entries[3].parts.add(ref=0)
    service, filesystem, _, directory = service_dir(entries)
    wire = descriptor_blocks.to_wire(Dir(dir=directory, _type=pb.Service))
    try:
        assert expanded(wire.dir) == expanded(directory)
        assert all(os.path.isfile(block_dir + sha3(text)) for text in big)
        assert not any(os.path.exists(block_dir + sha3(text)) for text in small)
    finally:
        shutil.rmtree(wire.dir)
        shutil.rmtree(directory)


def test_a_prose_with_characters_that_are_not_ascii_does_not_move_the_blocks(block_dir):
    service, filesystem, _, directory = service_dir(
        document(), prose="Syntax \u2014 \u00e9\u00e8\u00fc \u201cquoted\u201d " + "\u2713" * 20)
    wire = descriptor_blocks.to_wire(Dir(dir=directory, _type=pb.Service))
    try:
        assert expanded(wire.dir) == expanded(directory)
    finally:
        shutil.rmtree(wire.dir)
        shutil.rmtree(directory)


def test_a_block_after_text_that_is_not_ascii_has_the_id_and_the_bytes_of_the_message(block_dir):
    """The block builder gets the message itself. Its ``string`` fields are UTF-8 on the wire, so
    a character that is not ASCII must not move the pointers that follow it."""
    bibliography = document()
    messages = (pb.Service(prose="h\u00e9llo \u2014 \u00f1" * 90, bibliography=bibliography),
                pb.Payment(deposit_token="tok\u00e9n", bibliography=bibliography),
                pb.Signed.Body(bibliography=bibliography))
    for message in messages:
        raw = message.SerializeToString()
        blocks = []
        assert descriptor_blocks.block_texts(message, blocks) and blocks
        block_id, directory = block_builder.build_multiblock(message, blocks)
        try:
            assert block_id.hex() == sha3(raw)
            assert expanded(directory) == raw
            with open(os.path.join(directory, "wbp.bin"), "rb") as f:
                assert f.read() == message.SerializeToString()
        finally:
            shutil.rmtree(directory)


def test_a_service_in_the_registry_goes_with_its_documents_as_blocks(block_dir):
    """The stored service keeps the documents inline. Its filesystem is a block already."""
    service, filesystem, service_id, directory = service_dir(document())
    original = expanded(directory)
    wire = descriptor_blocks.to_wire(Dir(dir=directory, _type=pb.Service))
    try:
        assert wire is not None and wire.dir != directory
        assert expanded(wire.dir) == original
        # The id of the service is the hash of the expanded bytes, and it did not change.
        assert sha3(expanded(wire.dir)) == sha3(original) == service_id.hex()
        assert os.path.isfile(block_dir + sha3(service.bibliography[1].parts[0].text))
        # The filesystem block stays as a block.
        assert filesystem.hex() in open(os.path.join(wire.dir, "_.json")).read()
    finally:
        shutil.rmtree(wire.dir)
        shutil.rmtree(directory)


def test_a_service_that_a_peer_sent_with_blocks_reads_with_its_documents(block_dir):
    service, filesystem, _, directory = service_dir(document())
    text = service.bibliography[1].parts[0].text
    wire = descriptor_blocks.to_wire(Dir(dir=directory, _type=pb.Service))
    try:
        stored = descriptor_blocks.read_stored(wire.dir)
        assert stored.message.bibliography[1].parts[0].text != text
        assert descriptor_blocks.expansion_size(stored) == len(text)
        assert list(descriptor_blocks.expand_bibliographies(stored).bibliography) == list(service.bibliography)
        os.remove(block_dir + sha3(text))
        with pytest.raises(descriptor_blocks.MissingBlock):
            descriptor_blocks.expand_bibliographies(descriptor_blocks.read_stored(wire.dir))
    finally:
        shutil.rmtree(wire.dir)
        shutil.rmtree(directory)


@pytest.mark.parametrize("limit", [512, descriptor_blocks.MIN_BLOCK_TEXT])
def test_the_index_has_exactly_the_blocks_that_the_writer_makes_of_the_contract(
        block_dir, monkeypatch, limit):
    from src.utils import descriptor_file
    monkeypatch.setattr(descriptor_blocks, "MIN_BLOCK_TEXT", limit)
    hold_the_contract()
    made = []
    for entry in descriptor_file.CatalogView():
        descriptor_blocks.block_texts(pb.Service(bibliography=[entry]), made)
    held = {row.block_id for row in descriptor_block_index._rows.values() if row.length >= limit}
    assert {block_id.hex() for block_id in made} == held and len(held) > 40
    # The writer wrote no copy of them.
    assert os.listdir(block_dir) == []


def test_a_body_that_lost_a_block_is_replaced(block_dir):
    """The block of a body stays in the block directory when one of its texts goes away. The
    node cannot read it, so the next writer does not keep it."""
    signed = signed_peer()
    shutil.rmtree(descriptor_blocks.to_wire(signed).dir)
    body = block_dir + sha3(signed.body)
    os.remove(os.path.join(body, "_.json"))
    with open(os.path.join(body, "_.json"), "w") as f:
        f.write('[1, ["%s", []]]' % ("ab" * 32))
    assert not descriptor_blocks._body_block_is_complete(sha3(signed.body))
    descriptor_blocks._body_ids.clear()
    wire = descriptor_blocks.to_wire(signed)
    assert pb.Signed.FromString(expanded(wire.dir)) == signed
    shutil.rmtree(wire.dir)
    assert not [name for name in os.listdir(block_dir) if ".tmp-" in name]


def test_a_block_that_was_lost_is_made_again_from_the_bytes_in_hand(block_dir):
    signed = signed_peer()
    shutil.rmtree(descriptor_blocks.to_wire(signed).dir)
    lost = max(texts(signed), key=len)
    os.remove(block_dir + sha3(lost))
    shutil.rmtree(descriptor_blocks.to_wire(signed).dir)
    assert os.path.isfile(block_dir + sha3(lost))


@pytest.fixture
def sender_dir():
    directory = tempfile.mkdtemp(prefix="sender-blocks-") + "/"
    yield directory
    shutil.rmtree(directory, ignore_errors=True)


@pytest.mark.parametrize("sender, receiver", [(512, 64 * 1024), (64 * 1024, 512), (512, 4096)])
@pytest.mark.parametrize("kind", ["Signed", "Signed in Dir mode", "stored Service", "Payment"])
def test_two_nodes_with_different_limits_read_the_same_bytes(
        block_dir, sender_dir, monkeypatch, sender, receiver, kind):
    """The receiver holds the texts of the contract in its files, and asks the sender to skip
    them. The bytes, the signature and the id of the service do not change."""
    monkeypatch.setattr(descriptor_blocks, "MIN_BLOCK_TEXT", receiver)
    hold_the_contract()
    control = StreamControl()
    for block_id in descriptor_block_index._rows:
        control.observe(skip_buffer(block_id))

    # The blocks of the sender are in another directory.
    monkeypatch.setattr(Enviroment, "block_dir", sender_dir)
    monkeypatch.setattr(descriptor_blocks, "MIN_BLOCK_TEXT", sender)
    signed = signed_peer()
    bibliography = pb.Signed.Body.FromString(signed.body).bibliography
    if kind == "stored Service":
        _, _, service_id, directory = service_dir(bibliography)
        item, expected = Dir(dir=directory, _type=pb.Service), expanded(directory)
        assert sha3(expected) == service_id.hex()
    else:
        item = signed if kind != "Payment" else pb.Payment(
            deposit_token="token", bibliography=bibliography)
        expected = item.SerializeToString()
    stream = list(serialize_to_buffer(
        message_iterator=descriptor_blocks.wire([item]), indices={}, control=control))
    if isinstance(item, Dir):
        shutil.rmtree(directory)
    # The sender did not send the blocks that the receiver holds.
    assert sum(len(b.chunk) for b in stream) < 1_000_000 < len(expected)

    monkeypatch.setattr(Enviroment, "block_dir", block_dir)
    monkeypatch.setattr(descriptor_blocks, "MIN_BLOCK_TEXT", receiver)
    in_memory = kind in ("Signed", "Payment")
    received = descriptor_blocks.read_message(next(parse_from_buffer(
        iter(stream), indices={1: item.type if isinstance(item, Dir) else type(item)},
        partitions_message_mode=in_memory)))
    assert received.SerializeToString() == expected
    if isinstance(received, pb.Signed):
        assert signed_mod.verify(received)


def _stream(item):
    return list(serialize_to_buffer(message_iterator=descriptor_blocks.wire([item]), indices={}))


def test_a_stream_of_a_signed_peer_parses_to_the_same_signed_message():
    signed = signed_peer()
    received = next(parse_from_buffer(iter(_stream(signed)), indices={1: pb.Signed},
                                       partitions_message_mode=True))
    assert received == signed
    assert signed_mod.verify(received)


class _Counter(grpc.StreamStreamClientInterceptor):
    """The bytes of payload that cross the channel, in each direction."""

    def __init__(self):
        self.received = 0
        self.sent = 0

    def reset(self):
        self.received = self.sent = 0

    def intercept_stream_stream(self, continuation, client_call_details, request_iterator):
        def count_sent(requests):
            for buffer in requests:
                self.sent += len(buffer.chunk)
                yield buffer

        def count_received(responses):
            for buffer in responses:
                self.received += len(buffer.chunk)
                yield buffer
        return count_received(continuation(client_call_details, count_sent(request_iterator)))


class Remote:
    """A peer in its own process. Its block directory is not the one of the test."""

    def __init__(self, directory, pace=0.0):
        self.directory = directory
        self.process = subprocess.Popen(
            [sys.executable, "-m", "tests._block_peer_server", directory, str(pace)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
            cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        )
        self.digests = {}
        self.port = None
        ready = threading.Event()

        def read():
            for line in self.process.stdout:
                words = line.split()
                if words[:1] == ["PORT"]:
                    self.port = int(words[1])
                    ready.set()
                elif words[:1] == ["RECEIVED"]:
                    self.digests[words[1]] = " ".join(words[2:])
        threading.Thread(target=read, daemon=True).start()
        assert ready.wait(120), "The peer did not start."

    def stop(self):
        self.process.stdin.close()
        self.process.wait(30)


@pytest.fixture
def remote():
    directory = tempfile.mkdtemp(prefix="remote-blocks-") + "/"
    peer = Remote(directory)
    yield peer
    peer.stop()
    shutil.rmtree(directory, ignore_errors=True)


def _counted_channel(remote):
    counter = _Counter()
    with grpc.insecure_channel(f"127.0.0.1:{remote.port}") as plain:
        yield grpc.intercept_channel(plain, counter), counter


@pytest.fixture
def channel(remote):
    yield from _counted_channel(remote)


# The time that the slow peer waits in an answer (``_block_peer_server``). The skip
# request of the caller needs about 50 ms to come back, in a loaded process more.
SLOW_PEER_PACE_SECONDS = 0.2


@pytest.fixture
def slow_channel():
    """A channel to a peer that sends its answer as slowly as a real link carries it."""
    directory = tempfile.mkdtemp(prefix="remote-blocks-") + "/"
    peer = Remote(directory, pace=SLOW_PEER_PACE_SECONDS)
    try:
        for channel, counter in _counted_channel(peer):
            yield channel, counter, peer
    finally:
        peer.stop()
        shutil.rmtree(directory, ignore_errors=True)


def the_peers():
    return [signed_peer(identity_index=i) for i in range(2)]


def texts(signed):
    body = pb.Signed.Body.FromString(signed.body)
    return [p.text for e in body.bibliography for p in e.parts if p.WhichOneof("part") == "text"]


def test_get_peer_info_sends_a_block_one_time_to_a_caller_that_keeps_it(remote, channel, block_dir):
    channel, counter = channel
    signed = the_peers()[0]
    pdf = max(texts(signed), key=len)
    # The caller holds no block: it receives the 25 MB, and it keeps the blocks.
    assert not os.path.exists(block_dir + sha3(pdf))
    assert BeeClient.get_peer_info(channel, client_id="a" * 32).message() == signed
    assert counter.received > 25_000_000
    with open(block_dir + sha3(pdf), "rb") as f:
        assert f.read() == pdf
    # The second call: the caller tells the peer to skip each block. The stone is not a
    # file of the contract, and a few chunks leave before the request arrives.
    counter.reset()
    received = BeeClient.get_peer_info(channel, client_id="a" * 32)
    assert received.message() == signed and signed_mod.open_signed(received, pb.Peer)
    assert counter.received < 1_000_000


def test_a_node_that_has_the_contract_documents_receives_a_peer_without_them(
        remote, channel, block_dir):
    channel, counter = channel
    hold_the_contract()
    signed = the_peers()[0]
    assert BeeClient.get_peer_info(channel, client_id="a" * 32).message() == signed
    # Some chunks of a big document leave before the skip request arrives. How many depends
    # on the load of the machine. The call receives 25 MB without the skip.
    assert counter.received < 12_000_000
    # Both nodes have the texts in the files of the contract only.
    assert len(os.listdir(block_dir)) == 1 and len(os.listdir(remote.directory)) == 1
    assert not copies_of_the_contract(block_dir) | copies_of_the_contract(remote.directory)


def test_a_peer_skips_the_texts_after_a_prune_of_the_old_copies(
        slow_channel, block_dir, monkeypatch, tmp_path):
    """An older version of the node wrote the texts in the block directory. After the prune
    the node has them in its files only, and the two directions still skip them."""
    from src.commands import storage
    from src.utils import partial_service
    channel, counter, remote = slow_channel
    signed = the_peers()[0]
    for text in texts(signed):
        descriptor_blocks.ensure_block(text)
    hold_the_contract()
    assert copies_of_the_contract(block_dir)
    for module in (storage, partial_service):
        monkeypatch.setattr(module, "BLOCKDIR", block_dir)
        monkeypatch.setattr(module, "REGISTRY", str(tmp_path))
    monkeypatch.setattr(storage, "_database_keys", set)
    assert storage.prune_blocks(remove=True)
    assert os.listdir(block_dir) == []

    assert BeeClient.get_peer_info(channel, client_id="a" * 32).message() == signed
    assert counter.received < 12_000_000
    BeeClient.introduce_peer(channel, signed, client_id="a" * 32, timeout=120)
    assert counter.sent < 5_000_000
    assert _wait_for(remote, "IntroducePeer") == hashlib.sha256(signed.SerializeToString()).hexdigest()
    assert not copies_of_the_contract(block_dir) | copies_of_the_contract(remote.directory)


def test_a_caller_that_holds_only_the_big_document_does_not_receive_that_one(remote, channel):
    channel, counter = channel
    signed = the_peers()[0]
    descriptor_blocks.ensure_block(max(texts(signed), key=len))
    assert BeeClient.get_peer_info(channel, client_id="a" * 32).message() == signed
    # The other documents are 3 MB. A chunk of the big one can leave before the request.
    assert counter.received < 8_000_000


def test_list_peers_sends_the_documents_one_time(remote, channel):
    channel, counter = channel
    peers = the_peers()
    assert [p.message() for p in BeeClient.list_peers(channel, client_id="a" * 32, timeout=120)] == peers
    # Two peers hold the same documents. The caller keeps the blocks of the first peer and
    # asks the sender to skip them for the second. The peer sends the second Signed before
    # that request arrives, so how many chunks of it are already in flight depends on the load
    # of the machine (a run under load received 36.8 MB). The bound does not depend on timing:
    # the call must receive the documents of the first peer, and it must receive less than the
    # two peers in full. The second call below is the exact proof that the blocks are kept.
    full = sum(p.ByteSize() for p in peers) + sum(len(t) for p in peers for t in texts(p))
    assert 25_000_000 < counter.received < full - 2_000_000
    counter.reset()
    received = list(BeeClient.list_peers(channel, client_id="a" * 32, timeout=120))
    assert [p.message() for p in received] == peers
    assert all(signed_mod.open_signed(p, pb.Peer) for p in received)
    # The peer sends the second Signed before the skip request for its blocks arrives, so
    # some chunks are already in flight. Without the skip the call receives 50 MB.
    assert counter.received < 10_000_000


def _call_generate_client(channel, requests, timeout=20, block_skip=False):
    """Call GenerateClient with the exact request messages and the options given."""
    from protos import celaut_pb2_grpc
    from protos.gateway_bee import rpc_output
    return BeeClient.call_one(
        method=celaut_pb2_grpc.GatewayStub(channel).GenerateClient,
        input=requests, indices_parser=rpc_output("GenerateClient"),
        indices_serializer=rpc_input("GenerateClient"), timeout=timeout,
        block_skip=block_skip,
    )


def _binding(client_seed):
    """A Signed Client of the caller, as the manager sends it: no documents inside."""
    return pb.Signed(body=pb.Client(client_seed=client_seed).SerializeToString())


def _wait_for(remote, key, timeout=5):
    import time
    end = time.monotonic() + timeout
    while key not in remote.digests and time.monotonic() < end:
        time.sleep(0.02)
    return remote.digests.get(key)


def test_generate_client_sends_a_small_pow_required_to_a_caller_that_holds_the_blocks(slow_channel):
    """One call is enough: the peer is slow, so the skip request of the caller arrives
    before the peer reads the big document."""
    from src.gateway import client_pow
    channel, counter, _ = slow_channel
    hold_the_contract()
    expected = descriptor_blocks.inline(client_pow.required_message("c" * 32, 3, expires_at=1600, issued_at=1000))
    assert BeeClient.generate_client(channel, client_seed="a" * 32, timeout=60) == expected
    print("GENERATE_CLIENT_BYTES", counter.received)
    # Without the skip, the answer is 2.3 MB (the next test).
    assert counter.received < 300_000


def _the_pow_required():
    """The ``PoWRequired`` of the server, with its texts in memory. ``required_message``
    holds the blocks of its texts, and this test needs a caller that holds none."""
    from src.gateway import client_pow
    required = pb.PoWRequired(
        descriptor=descriptor_file.as_message(client_pow._POW), challenge="c" * 32,
        difficulty=3, expires_at=1600, issued_at=1000)
    required.bibliography.extend(descriptor_file.message_bibliography([required]))
    return required


def test_generate_client_from_a_caller_that_holds_no_block_receives_them_in_full(remote, channel):
    channel, counter = channel
    expected = _the_pow_required()
    assert BeeClient.generate_client(channel, client_seed="a" * 32, timeout=20) == expected
    assert counter.received > 2_000_000
    assert counter.received < expected.ByteSize() + 100_000


def test_generate_client_without_block_skip_gets_the_same_answer_and_the_binding(remote, channel):
    from src.gateway import client_pow
    channel, counter = channel
    expected = descriptor_blocks.inline(client_pow.required_message("c" * 32, 3, expires_at=1600, issued_at=1000))
    binding = _binding("a" * 32)
    client = pb.Client(client_seed="a" * 32)
    # No block_skip, so the request ends with a half-close.
    assert _call_generate_client(channel, [client]) == expected
    assert _wait_for(remote, "GenerateClient") == "a" * 32 + " -"
    remote.digests.clear()
    assert _call_generate_client(channel, [client, binding]) == expected
    digest = hashlib.sha256(binding.SerializeToString()).hexdigest()
    assert _wait_for(remote, "GenerateClient") == "a" * 32 + " " + digest


def test_generate_client_reads_the_binding_after_the_client_with_block_skip(remote, channel):
    channel, counter = channel
    binding = _binding("b" * 32)
    client = pb.Client(client_seed="b" * 32)
    digest = hashlib.sha256(binding.SerializeToString()).hexdigest()
    assert _call_generate_client(channel, [client, binding], block_skip=True) is not None
    assert _wait_for(remote, "GenerateClient") == "b" * 32 + " " + digest


def test_generate_client_without_a_client_reaches_the_manager_with_no_seed(remote, channel):
    # The manager refuses it (client_seed is required, issue #727). Here the manager is a stub.
    channel, counter = channel
    assert _call_generate_client(channel, iter(())) is not None
    assert _wait_for(remote, "GenerateClient") == "- -"


def test_generate_client_ends_when_the_caller_keeps_the_request_open(remote, channel):
    import time
    channel, counter = channel
    started = time.monotonic()
    # With no binding, the sender puts an empty Signed, so that the peer does not wait.
    answer = _call_generate_client(
        channel, [pb.Client(client_seed="c" * 32), pb.Signed()], block_skip=True)
    assert answer is not None
    assert time.monotonic() - started < 10


def _pow_request():
    """A network ``pow:ergo`` whose peers must also give their REST port."""
    from src.identity.transport_stack import layer_descriptor
    from src.utils import network_domain
    from tests import network_fixtures
    return network_fixtures.network("pow:ergo", protocol_stack=[layer_descriptor("ergo-rest")], formal=(
        f"pow.block_id={'ab' * 32}\npow.min_cumulative_difficulty=1000\n"
        f"pow.rules={network_domain.rules_id('ergo')}"))


def _assert_complete(remote, answer, opened):
    """``answer`` is what the peer resolved, with both ports and all its documents."""
    from src.utils import descriptor_file
    assert _wait_for(remote, "ResolveNetwork") == hashlib.sha256(answer.SerializeToString()).hexdigest()
    assert _wait_for(remote, "grant") == opened
    descriptor_file.validate(answer)
    instance, = answer.peer_instances
    assert {slot.port: descriptor_file.formal_id(descriptor_file.formal_text(
                slot.protocol[0].above[0].protocol, answer.bibliography))
            for slot in instance.api.slot} == {
        9030: descriptor_file.file_id("protocols/address/ergo-p2p.descriptor"),
        9053: descriptor_file.file_id("protocols/address/ergo-rest.descriptor")}
    assert answer.ByteSize() > 20_000_000


def test_resolve_network_sends_a_small_answer_to_a_caller_that_holds_the_blocks(slow_channel):
    """The peer is slow, so each skip request arrives before the body of its block."""
    channel, counter, remote = slow_channel
    hold_the_contract()
    answer = BeeClient.resolve_network(channel, _pow_request(), client_id="a" * 32, timeout=120)
    _assert_complete(remote, answer, opened="")
    print("RESOLVE_NETWORK_BYTES", counter.received)
    # Without the skip, the answer is more than 20 MB (the test of the guest).
    assert counter.received < 5_000_000


def test_resolve_network_completes_the_answer_of_a_caller_that_held_no_block(remote, channel):
    """The request writes the blocks of its own documents, so the caller holds those blocks
    when the answer arrives. It receives the other ones."""
    channel, counter = channel
    answer = BeeClient.resolve_network(channel, _pow_request(), client_id="a" * 32, timeout=120)
    _assert_complete(remote, answer, opened="")


def test_resolve_network_gives_a_guest_the_full_answer_and_its_grant(remote, channel):
    """A guest sends no Client and it does not use the skip. The blocks that the caller
    holds do not change its answer."""
    channel, counter = channel
    hold_the_contract()
    answer = BeeClient.resolve_network(channel, _pow_request(), timeout=120)
    _assert_complete(remote, answer, opened="203.0.113.5:9030 203.0.113.5:9053")
    assert counter.received > 20_000_000


def test_resolve_network_answers_a_caller_with_a_client_and_no_block_skip(remote, channel):
    from protos import celaut_pb2_grpc
    from protos.gateway_bee import rpc_output
    from src.utils import descriptor_file
    channel, counter = channel
    hold_the_contract()
    request = pb.NetworkResolutionRequest(network=_pow_request())
    request.bibliography.extend(descriptor_file.message_bibliography([request]))
    answer = BeeClient.call_one(
        method=celaut_pb2_grpc.GatewayStub(channel).ResolveNetwork,
        input=[pb.Client(client_id="a" * 32), request],
        indices_serializer=rpc_input("ResolveNetwork"),
        indices_parser=rpc_output("ResolveNetwork"),
        timeout=120,
    )
    _assert_complete(remote, answer, opened="")
    assert counter.received > 20_000_000


def _the_payment():
    from src.payment_system import payment_process
    from src.utils import ledger_descriptors
    contract = pb.Contract(ledger=ledger_descriptors.ergo_payment_ledger(),
                           protocol=ledger_descriptors.ergo_payment_protocol())
    return descriptor_blocks.inline(payment_process.payment_message("token", 5, contract))


def test_payable_sends_a_small_request_to_a_peer_that_holds_the_blocks(remote, channel):
    """The peer holds the blocks of the contract documents. It asks the sender to skip them
    while it reads, and it stops reading at the Client. The peer reads the same Payment."""
    channel, counter = channel
    payment = _the_payment()
    digest = hashlib.sha256(payment.SerializeToString()).hexdigest()
    hold_the_contract()
    BeeClient.payable(channel, payment, client_id="a" * 32)
    assert counter.sent < payment.ByteSize() // 2
    assert _wait_for(remote, "Payable") == digest


def test_payable_from_a_caller_without_block_skip_sends_each_block_in_full(remote, channel):
    """An old node does not use block_skip. It sends each block in full, and the handler
    still answers with the same Payment."""
    from protos.gateway_bee import rpc_output
    from protos import celaut_pb2_grpc
    channel, counter = channel
    payment = _the_payment()
    hold_the_contract()
    BeeClient.call_one(
        method=celaut_pb2_grpc.GatewayStub(channel).Payable,
        input=[payment, pb.Client(client_id="a" * 32)],
        indices_serializer=rpc_input("Payable"),
        indices_parser=rpc_output("Payable"),
        timeout=120,
    )
    assert counter.sent >= payment.ByteSize()
    assert _wait_for(remote, "Payable") == hashlib.sha256(payment.SerializeToString()).hexdigest()


def test_introduce_peer_sends_a_small_request_to_a_peer_that_holds_the_blocks(remote, channel):
    """The peer holds the blocks of the contract documents. It asks the sender to skip them
    while it reads the request, and it stops reading at the Client. The first and the second
    call send a small request, and the peer reads the same Signed."""
    channel, counter = channel
    signed = the_peers()[0]
    digest = hashlib.sha256(signed.SerializeToString()).hexdigest()
    for _ in range(2):
        counter.reset()
        remote.digests.clear()
        ack = BeeClient.introduce_peer(channel, signed, client_id="a" * 32, timeout=120)
        assert ack.accepted
        assert counter.sent < 5_000_000
        assert _wait_for(remote, "IntroducePeer") == digest


def test_introduce_peer_from_a_caller_without_block_skip_sends_each_block_in_full(remote, channel):
    """An old node does not use block_skip. It ignores the skip requests, and the handler
    still answers."""
    from protos.gateway_bee import rpc_output
    from protos import celaut_pb2_grpc
    channel, counter = channel
    signed = the_peers()[0]
    ack = BeeClient.call_one(
        method=celaut_pb2_grpc.GatewayStub(channel).IntroducePeer,
        input=[pb.Client(client_id="a" * 32), signed],
        indices_serializer=rpc_input("IntroducePeer"),
        indices_parser=rpc_output("IntroducePeer"),
        timeout=120,
    )
    assert ack.accepted
    assert counter.sent > 25_000_000
    assert _wait_for(remote, "IntroducePeer") == hashlib.sha256(signed.SerializeToString()).hexdigest()


def test_introduce_peer_without_a_client_is_refused_as_before(remote, channel):
    channel, counter = channel
    with pytest.raises(grpc.RpcError):
        BeeClient.introduce_peer(channel, the_peers()[0], client_id="", timeout=120)
    assert "IntroducePeer" not in remote.digests


def test_parse_with_client_skipping_returns_what_it_has_when_the_request_ends(monkeypatch):
    from src.gateway import client_gate
    monkeypatch.setattr(client_gate, "require_caller", lambda context, client: client)
    request = list(bee.serialize_to_buffer(
        message_iterator=[pb.Client(client_id="a" * 32)], indices=dict(rpc_input("IntroducePeer"))))
    handler = client_gate.parse_with_client_skipping(iter(request), None, method="IntroducePeer")
    with pytest.raises(StopIteration) as stop:
        while True:
            next(handler)
    payload, caller = stop.value.value
    assert payload is None and caller.client_id == "a" * 32


def test_service_message_is_a_report_and_sends_nothing():
    """``nodo inspect --message`` writes a JSON document for a person. It does not open a
    channel, so it has no send path for the writer."""
    from src.commands import service_message
    source = inspect.getsource(service_message)
    assert "grpc" not in source and "bee_rpc" not in source and "serialize_to_buffer" not in source


def test_the_signature_and_the_peer_are_the_same_with_inline_parts_and_with_blocks(block_dir):
    """The signature covers the expanded bytes. A receiver that reads the blocks gets the
    same Signed, the signature verifies and open_signed gives the same Peer as for the
    inline form. The result does not depend on which parts went as blocks."""
    signed = signed_peer()
    inline_peer = signed_mod.open_signed(signed, pb.Peer)
    received = next(parse_from_buffer(iter(_stream(signed)), indices={1: pb.Signed},
                                       partitions_message_mode=True))
    assert received.SerializeToString() == signed.SerializeToString()
    assert signed_mod.verify(received)
    assert signed_mod.open_signed(received, pb.Peer) == inline_peer
    # A change in a document that a block holds breaks the signature. The blocks are not
    # a way to change the signed content.
    forged = pb.Signed.FromString(received.SerializeToString())
    body = pb.Signed.Body.FromString(forged.body)
    big = max((p for e in body.bibliography for p in e.parts if p.WhichOneof("part") == "text"),
              key=lambda p: len(p.text))
    big.text = big.text[:-1] + bytes([big.text[-1] ^ 1])
    forged.body = body.SerializeToString()
    assert not signed_mod.verify(forged)


def test_the_id_of_a_service_is_the_same_with_inline_parts_and_with_blocks(block_dir):
    """The id of a service is the hash of its bytes. A service with its documents as blocks
    expands to the bytes of the inline form, so a receiver computes the same id."""
    service = pb.Service()
    service.bibliography.extend(document(size=200_000))
    inline_id = sha3(service.SerializeToString())
    wire = descriptor_blocks.to_wire(service)
    try:
        assert wire is not None
        assert os.path.isfile(block_dir + sha3(service.bibliography[1].parts[0].text))
        assert sha3(expanded(wire.dir)) == inline_id
    finally:
        shutil.rmtree(wire.dir)
    received = next(parse_from_buffer(iter(_stream(service)), indices={1: pb.Service},
                                       partitions_message_mode=True))
    assert sha3(received.SerializeToString()) == inline_id
