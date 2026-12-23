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
from bee_rpc.client import Dir, parse_from_buffer, serialize_to_buffer
from bee_rpc.reader import read_multiblock_directory
from bee_rpc.utils import Enviroment, block_pointer

from tests.config_bootstrap import load_example_config
load_example_config()

from protos import celaut_pb2 as pb
from protos.gateway_bee import rpc_input
from src.identity import signed as signed_mod
from src.utils import descriptor_blocks
from src.utils.bee_client import BeeClient
from tests.test_gossip import signed_peer


@pytest.fixture(autouse=True)
def block_dir(monkeypatch):
    """A block directory of its own, that nests as deep as a node sends."""
    directory = tempfile.mkdtemp(prefix="descriptor-blocks-") + "/"
    monkeypatch.setattr(Enviroment, "block_dir", directory)
    monkeypatch.setattr(Enviroment, "block_depth", 3)
    descriptor_blocks._text_ids.clear()
    descriptor_blocks._body_ids.clear()
    yield directory
    shutil.rmtree(directory, ignore_errors=True)


def expanded(directory) -> bytes:
    return b"".join(read_multiblock_directory(str(directory), ignore_blocks=True))


def sha3(data: bytes) -> str:
    return hashlib.sha3_256(data).hexdigest()


def document(size=3000, seed=b"d"):
    """A bibliography with a stone and a document that has the shape of the contract."""
    entries = [pb.Descriptor(tags=["stone"]), pb.Descriptor(tags=["doc"])]
    entries[0].formal.add(text=b"stone " * 100)
    entries[1].formal.add(text=(seed * size)[:size])
    entries[1].formal.add(ref=0)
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
        biggest = max((p.text for e in body.bibliography for p in e.formal if p.WhichOneof("part") == "text"),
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


def service_dir(bibliography, prose=None):
    """A service in the registry: a multiblock directory with a block for its filesystem."""
    filesystem = bytes.fromhex(descriptor_blocks.ensure_block(os.urandom(5000)))
    service = pb.Service()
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
        assert os.path.isfile(block_dir + sha3(payment.bibliography[1].formal[0].text))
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


def test_a_text_part_of_64_kib_is_a_block_in_any_entry(block_dir):
    big = os.urandom(64 * 1024)
    entries = [pb.Descriptor(), pb.Descriptor()]
    entries[0].formal.add(text=big)
    entries[1].formal.add(text=b"x" * 1000)
    service, filesystem, _, directory = service_dir(entries)
    wire = descriptor_blocks.to_wire(Dir(dir=directory, _type=pb.Service))
    try:
        assert expanded(wire.dir) == expanded(directory)
        assert os.path.isfile(block_dir + sha3(big))
        assert not os.path.exists(block_dir + sha3(b"x" * 1000))
    finally:
        shutil.rmtree(wire.dir)
        shutil.rmtree(directory)


def test_a_prose_with_characters_that_are_not_ascii_does_not_move_the_blocks(block_dir):
    entries = document()
    entries[1].prose = "Syntax \u2014 \u00e9\u00e8\u00fc \u201cquoted\u201d"
    entries[0].prose = "\u2713" * 20
    service, filesystem, _, directory = service_dir(entries)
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
    bibliography[0].tags.append("\u00f1" * 130)
    bibliography[0].prose = "\u2713" * 20
    bibliography[1].prose = "h\u00e9llo \u2014 \u00f1" * 90
    messages = (pb.Service(prose="h\u00e9llo \u00f1", bibliography=bibliography),
                pb.Payment(deposit_token="tok\u00e9n", bibliography=bibliography),
                pb.Signed.Body(bibliography=bibliography))
    for message in messages:
        raw = message.SerializeToString()
        blocks = []
        assert descriptor_blocks._block_bibliography(message.bibliography, blocks) and blocks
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
        assert os.path.isfile(block_dir + sha3(service.bibliography[1].formal[0].text))
        # The filesystem block stays as a block.
        assert filesystem.hex() in open(os.path.join(wire.dir, "_.json")).read()
    finally:
        shutil.rmtree(wire.dir)
        shutil.rmtree(directory)


def test_a_service_that_a_peer_sent_with_blocks_reads_with_its_documents(block_dir):
    service = pb.Service()
    service.bibliography.extend(document())
    expected = service.SerializeToString()
    block_id = descriptor_blocks.ensure_block(service.bibliography[1].formal[0].text)
    service.bibliography[1].formal[0].text = block_pointer(block_id=block_id).SerializeToString()
    assert descriptor_blocks.expand_bibliography(service.bibliography) == 1
    assert service.SerializeToString() == expected
    # A text that is not a pointer, or that points to a block that this node lacks, stays.
    assert descriptor_blocks.expand_bibliography(service.bibliography) == 0
    shutil.rmtree(block_dir)
    os.makedirs(block_dir)
    service.bibliography[1].formal[0].text = block_pointer(block_id="ab" * 32).SerializeToString()
    assert descriptor_blocks.expand_bibliography(service.bibliography) == 0


def test_the_blocks_of_the_documents_of_the_contract_are_made_from_its_files(block_dir):
    written = descriptor_blocks.restore_contract_blocks()
    assert written > 50
    assert descriptor_blocks.restore_contract_blocks() == 0
    # A Peer holds the documents and the lexicons of the contract: each text that the wire
    # sends as a block (a document or a lexicon).
    signed = signed_peer()
    body = pb.Signed.Body.FromString(signed.body)
    bibliography = body.bibliography
    lexicons = descriptor_blocks._lexicon_entries(bibliography)
    texts = [p.text for i, e in enumerate(bibliography) for n, p in enumerate(e.formal)
             if p.WhichOneof("part") == "text" and (
                 (i in lexicons and descriptor_blocks._lexicon_part_is_block(p.text))
                 or (n == 0 and len(p.text) >= descriptor_blocks.MIN_DOCUMENT_TEXT
                     and descriptor_blocks._is_document_entry(bibliography, i)))]
    assert len(texts) >= 10 and lexicons
    # The texts of the lexicons are held before the node sends: only the files made them.
    for i in lexicons:
        for p in bibliography[i].formal:
            if p.WhichOneof("part") == "text" and descriptor_blocks._lexicon_part_is_block(p.text):
                assert os.path.exists(block_dir + sha3(p.text))
    # A schema of the Peer has the shape of a document but is not a file: the wire makes it.
    wire = descriptor_blocks.to_wire(signed)
    shutil.rmtree(wire.dir)
    held = [t for t in texts if os.path.exists(block_dir + sha3(t))]
    assert len(held) == len(texts)
    # A block that was lost is made again from the bytes that are in hand.
    lost = max(texts, key=len)
    os.remove(block_dir + sha3(lost))
    wire = descriptor_blocks.to_wire(signed)
    shutil.rmtree(wire.dir)
    assert os.path.isfile(block_dir + sha3(lost))


def _lexicon_texts(bibliography):
    """The text parts of the lexicons of ``bibliography``, by the test of the wire. A text
    under ``MIN_DOCUMENT_TEXT`` bytes (for example the separator of a line ``refs=`` with
    two ids) stays in the body: the wire does not make a block of it."""
    return [p.text for i in sorted(descriptor_blocks._lexicon_entries(bibliography))
            for p in bibliography[i].formal
            if p.WhichOneof("part") == "text" and descriptor_blocks._lexicon_part_is_block(p.text)]


def test_a_peer_sends_the_text_of_a_lexicon_as_a_pointer(block_dir):
    """(a) The line ``class=`` of the lexicon names the class of a lexicon: each text of the
    lexicon goes as a block, at any size."""
    signed = signed_peer()
    body = pb.Signed.Body.FromString(signed.body)
    lexicon = _lexicon_texts(body.bibliography)
    assert lexicon and all(len(t) < descriptor_blocks.MIN_BLOCK_TEXT for t in lexicon)
    wire = descriptor_blocks.to_wire(signed)
    try:
        assert pb.Signed.FromString(expanded(wire.dir)) == signed
        # The body that the sender frames, with the pointers, has no text of the lexicon.
        body_id = sha3(signed.body)
        sent = pb.Signed.Body.FromString(
            open(os.path.join(block_dir + body_id, "wbp.bin"), "rb").read())
        texts = [p.text for e in sent.bibliography for p in e.formal
                 if p.WhichOneof("part") == "text"]
        for text in lexicon:
            assert text not in texts
            assert block_pointer(block_id=bytes.fromhex(sha3(text))).SerializeToString() in texts
            assert os.path.isfile(block_dir + sha3(text))
    finally:
        shutil.rmtree(wire.dir)


def test_a_node_with_the_block_of_a_lexicon_expands_it_to_the_same_bytes(block_dir):
    """(b) The pointer of a lexicon expands to the bytes of the lexicon."""
    signed = signed_peer()
    body = pb.Signed.Body.FromString(signed.body)
    raw = body.SerializeToString()
    assert descriptor_blocks._block_bibliography(body.bibliography, [])
    assert not _lexicon_texts(body.bibliography) or all(
        descriptor_blocks._pointer_id(t) for t in _lexicon_texts(body.bibliography))
    assert descriptor_blocks.expand_bibliography(body.bibliography, strict=True) > 0
    assert body.SerializeToString() == raw


def lexicon_like(class_text):
    """A bibliography: the stone, a class that names only the stone, and an entry of 1000
    bytes whose line ``class=`` names that class."""
    entries = [pb.Descriptor(), pb.Descriptor(), pb.Descriptor()]
    entries[0].formal.add(text=b"stone " * 100)
    entries[1].formal.add(text=class_text)
    entries[1].formal.add(ref=0)
    entries[2].formal.add(text=b"a=" + b"x" * 500 + b"\nclass=")
    entries[2].formal.add(ref=1)
    entries[2].formal.add(text=b"\nz=" + b"y" * 500)
    return entries


def test_a_text_that_is_not_a_lexicon_and_is_under_the_limits_stays_inline(block_dir):
    """(c) A class of the same shape, that is not the class of a lexicon: no text moves."""
    entries = lexicon_like(b"line.a=a text of a class\nrefs=")
    assert descriptor_blocks._lexicon_entries(entries) == set()
    service = pb.Service()
    service.bibliography.extend(entries)
    before = service.SerializeToString()
    assert not descriptor_blocks._block_bibliography(service.bibliography, [])
    assert service.SerializeToString() == before
    assert os.listdir(block_dir) == []


def test_the_class_of_a_lexicon_is_known_by_its_hash_and_not_by_its_size(block_dir):
    """The real class of a lexicon makes a small entry a lexicon, and the node writes the
    blocks of each text of a lexicon file."""
    signed = signed_peer()
    body = pb.Signed.Body.FromString(signed.body)
    index = next(iter(descriptor_blocks._lexicon_entries(body.bibliography)))
    target = descriptor_blocks._class_ref(body.bibliography[index].formal)
    entries = [pb.Descriptor(), pb.Descriptor(), pb.Descriptor()]
    entries[0].CopyFrom(body.bibliography[body.bibliography[target].formal[1].ref])
    entries[1].CopyFrom(body.bibliography[target])
    entries[1].formal[1].ref = 0
    entries[2].formal.add(text=b"word=" + b"a short text of a word " * 30 + b"\nclass=")
    entries[2].formal.add(ref=1)
    assert descriptor_blocks._lexicon_entries(entries) == {2}
    assert descriptor_blocks.MIN_DOCUMENT_TEXT <= len(entries[2].formal[0].text) \
        < descriptor_blocks.MIN_BLOCK_TEXT
    assert descriptor_blocks._block_bibliography(entries, [])
    assert descriptor_blocks._pointer_id(entries[2].formal[0].text)
    # Each text of a lexicon file has its block after restore_contract_blocks.
    descriptor_blocks.restore_contract_blocks()
    for text in _lexicon_texts(body.bibliography):
        assert os.path.isfile(block_dir + sha3(text))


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
    return [p.text for e in body.bibliography for p in e.formal if p.WhichOneof("part") == "text"]


def test_get_peer_info_sends_a_block_one_time_to_a_caller_that_keeps_it(remote, channel, block_dir):
    channel, counter = channel
    signed = the_peers()[0]
    pdf = max(texts(signed), key=len)
    # The caller holds no block: it receives the 25 MB, and it keeps the blocks.
    assert not os.path.exists(block_dir + sha3(pdf))
    assert BeeClient.get_peer_info(channel, client_id="a" * 32) == signed
    assert counter.received > 25_000_000
    with open(block_dir + sha3(pdf), "rb") as f:
        assert f.read() == pdf
    # The second call: the caller tells the peer to skip each block. The stone is not a
    # file of the contract, and a few chunks leave before the request arrives.
    counter.reset()
    received = BeeClient.get_peer_info(channel, client_id="a" * 32)
    assert received == signed and signed_mod.verify(received)
    assert counter.received < 1_000_000


def test_a_node_that_has_the_contract_documents_receives_a_peer_without_them(remote, channel):
    channel, counter = channel
    descriptor_blocks.restore_contract_blocks()
    signed = the_peers()[0]
    assert BeeClient.get_peer_info(channel, client_id="a" * 32) == signed
    # Some chunks of a big document leave before the skip request arrives. How many depends
    # on the load of the machine. The call receives 25 MB without the skip.
    assert counter.received < 12_000_000


def test_a_caller_that_holds_only_the_big_document_does_not_receive_that_one(remote, channel):
    channel, counter = channel
    signed = the_peers()[0]
    descriptor_blocks.ensure_block(max(texts(signed), key=len))
    assert BeeClient.get_peer_info(channel, client_id="a" * 32) == signed
    # The other documents are 3 MB. A chunk of the big one can leave before the request.
    assert counter.received < 8_000_000


def test_list_peers_sends_the_documents_one_time(remote, channel):
    channel, counter = channel
    peers = the_peers()
    assert list(BeeClient.list_peers(channel, client_id="a" * 32, timeout=120)) == peers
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
    assert received == peers
    assert all(signed_mod.verify(p) for p in received)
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
    descriptor_blocks.restore_contract_blocks()
    expected = client_pow.required_message("c" * 32, 3, expires_at=1600, issued_at=1000)
    assert BeeClient.generate_client(channel, client_seed="a" * 32, timeout=60) == expected
    print("GENERATE_CLIENT_BYTES", counter.received)
    # Without the skip, the answer is 2.3 MB (the next test).
    assert counter.received < 300_000


def test_generate_client_from_a_caller_that_holds_no_block_receives_them_in_full(remote, channel):
    from src.gateway import client_pow
    channel, counter = channel
    expected = client_pow.required_message("c" * 32, 3, expires_at=1600, issued_at=1000)
    assert BeeClient.generate_client(channel, client_seed="a" * 32, timeout=20) == expected
    assert counter.received > 2_000_000
    assert counter.received < expected.ByteSize() + 100_000


def test_generate_client_without_block_skip_gets_the_same_answer_and_the_binding(remote, channel):
    from src.gateway import client_pow
    channel, counter = channel
    expected = client_pow.required_message("c" * 32, 3, expires_at=1600, issued_at=1000)
    binding = _binding("a" * 32)
    client = pb.Client(client_seed="a" * 32)
    # The old form: no block_skip, so the request ends with a half-close.
    assert _call_generate_client(channel, [client]) == expected
    assert _wait_for(remote, "GenerateClient") == "a" * 32 + " -"
    remote.digests.clear()
    assert _call_generate_client(channel, [client, binding]) == expected
    after = remote.digests["GenerateClient"]
    remote.digests.clear()
    assert _call_generate_client(channel, [binding, client]) == expected
    before = remote.digests["GenerateClient"]
    digest = hashlib.sha256(binding.SerializeToString()).hexdigest()
    assert after == before == "a" * 32 + " " + digest


def test_generate_client_reads_the_binding_before_and_after_the_client_with_block_skip(remote, channel):
    channel, counter = channel
    binding = _binding("b" * 32)
    client = pb.Client(client_seed="b" * 32)
    digest = hashlib.sha256(binding.SerializeToString()).hexdigest()
    for requests in ([binding, client], [client, binding]):
        remote.digests.clear()
        # The messages go at once, so the binding is in the grace time.
        assert _call_generate_client(channel, requests, block_skip=True) is not None
        assert remote.digests["GenerateClient"] == "b" * 32 + " " + digest


def test_generate_client_without_a_client_reaches_the_manager_with_no_seed(remote, channel):
    # The manager refuses it (client_seed is required, issue #727). Here the manager is a stub.
    channel, counter = channel
    assert _call_generate_client(channel, iter(())) is not None
    assert _wait_for(remote, "GenerateClient") == "- -"


def test_generate_client_ends_when_the_caller_keeps_the_request_open(remote, channel):
    import time
    channel, counter = channel
    started = time.monotonic()
    answer = _call_generate_client(channel, pb.Client(client_seed="c" * 32), block_skip=True)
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
    assert remote.digests["grant"] == opened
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
    descriptor_blocks.restore_contract_blocks()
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
    descriptor_blocks.restore_contract_blocks()
    answer = BeeClient.resolve_network(channel, _pow_request(), timeout=120)
    _assert_complete(remote, answer, opened="203.0.113.5:9030 203.0.113.5:9053")
    assert counter.received > 20_000_000


def test_resolve_network_answers_a_caller_with_a_client_and_no_block_skip(remote, channel):
    from protos import celaut_pb2_grpc
    from protos.gateway_bee import rpc_output
    from src.utils import descriptor_file
    channel, counter = channel
    descriptor_blocks.restore_contract_blocks()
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
    return payment_process.payment_message("token", 5, contract)


def test_payable_sends_a_small_request_to_a_peer_that_holds_the_blocks(remote, channel):
    """The peer holds the blocks of the contract documents. It asks the sender to skip them
    while it reads, and it stops reading at the Client. The peer reads the same Payment."""
    channel, counter = channel
    payment = _the_payment()
    digest = hashlib.sha256(payment.SerializeToString()).hexdigest()
    descriptor_blocks.restore_contract_blocks()
    BeeClient.payable(channel, payment, client_id="a" * 32)
    assert counter.sent < payment.ByteSize() // 2
    assert remote.digests["Payable"] == digest


def test_payable_from_a_caller_without_block_skip_sends_each_block_in_full(remote, channel):
    """An old node does not use block_skip. It sends each block in full, and the handler
    still answers with the same Payment."""
    from protos.gateway_bee import rpc_output
    from protos import celaut_pb2_grpc
    channel, counter = channel
    payment = _the_payment()
    descriptor_blocks.restore_contract_blocks()
    BeeClient.call_one(
        method=celaut_pb2_grpc.GatewayStub(channel).Payable,
        input=[payment, pb.Client(client_id="a" * 32)],
        indices_serializer=rpc_input("Payable"),
        indices_parser=rpc_output("Payable"),
        timeout=120,
    )
    assert counter.sent >= payment.ByteSize()
    assert remote.digests["Payable"] == hashlib.sha256(payment.SerializeToString()).hexdigest()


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
        assert remote.digests["IntroducePeer"] == digest


def test_introduce_peer_from_a_caller_without_block_skip_sends_each_block_in_full(remote, channel):
    """An old node does not use block_skip. It ignores the skip requests, and the handler
    still answers."""
    from protos.gateway_bee import rpc_output
    from protos import celaut_pb2_grpc
    channel, counter = channel
    signed = the_peers()[0]
    ack = BeeClient.call_one(
        method=celaut_pb2_grpc.GatewayStub(channel).IntroducePeer,
        input=[signed, pb.Client(client_id="a" * 32)],
        indices_serializer=rpc_input("IntroducePeer"),
        indices_parser=rpc_output("IntroducePeer"),
        timeout=120,
    )
    assert ack.accepted
    assert counter.sent > 25_000_000
    assert remote.digests["IntroducePeer"] == hashlib.sha256(signed.SerializeToString()).hexdigest()


def test_introduce_peer_without_a_client_is_refused_as_before(remote, channel):
    channel, counter = channel
    with pytest.raises(grpc.RpcError):
        BeeClient.introduce_peer(channel, the_peers()[0], client_id="", timeout=120)
    assert "IntroducePeer" not in remote.digests


def test_parse_with_client_skipping_returns_what_it_has_when_the_request_ends():
    from src.gateway.client_gate import parse_with_client_skipping
    signed = the_peers()[0]
    handler = parse_with_client_skipping(iter(_stream(signed)), method="IntroducePeer")
    with pytest.raises(StopIteration) as stop:
        while True:
            next(handler)
    payload, client_id = stop.value.value
    assert payload == signed and client_id == ""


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
    big = max((p for e in body.bibliography for p in e.formal if p.WhichOneof("part") == "text"),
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
        assert os.path.isfile(block_dir + sha3(service.bibliography[1].formal[0].text))
        assert sha3(expanded(wire.dir)) == inline_id
    finally:
        shutil.rmtree(wire.dir)
    received = next(parse_from_buffer(iter(_stream(service)), indices={1: pb.Service},
                                       partitions_message_mode=True))
    assert sha3(received.SerializeToString()) == inline_id


def test_a_text_of_a_lexicon_under_the_minimum_stays_inline(block_dir):
    """A short text between two references of a lexicon is not worth a block."""
    signed = signed_peer()
    body = pb.Signed.Body.FromString(signed.body)
    index = next(iter(descriptor_blocks._lexicon_entries(body.bibliography)))
    target = descriptor_blocks._class_ref(body.bibliography[index].formal)
    entries = [pb.Descriptor(), pb.Descriptor(), pb.Descriptor()]
    entries[0].CopyFrom(body.bibliography[body.bibliography[target].formal[1].ref])
    entries[1].CopyFrom(body.bibliography[target])
    entries[1].formal[1].ref = 0
    short = b"word=" + b"x" * 60 + b"\nclass="
    assert len(short) < descriptor_blocks.MIN_DOCUMENT_TEXT
    entries[2].formal.add(text=short)
    entries[2].formal.add(ref=1)
    assert descriptor_blocks._lexicon_entries(entries) == {2}
    descriptor_blocks._block_bibliography(entries, [])
    assert entries[2].formal[0].text == short


def test_a_failure_to_read_the_class_of_a_lexicon_is_not_kept(block_dir, monkeypatch):
    """After a failed read, the next call reads the file again."""
    from src.utils import descriptor_file
    monkeypatch.setattr(descriptor_blocks, "_lexicon_class", [])
    real = descriptor_file.file_hash
    calls = []

    def flaky(*args, **kwargs):
        calls.append(1)
        if len(calls) == 1:
            raise OSError("the file is not there yet")
        return real(*args, **kwargs)

    monkeypatch.setattr(descriptor_file, "file_hash", flaky)
    assert descriptor_blocks._lexicon_class_hash() == ""
    assert descriptor_blocks._lexicon_class_hash() == real(
        os.path.join(descriptor_file.CLASSES, "lexicon" + descriptor_file.SUFFIX))
    assert len(calls) >= 2


def test_a_strange_class_entry_is_not_a_lexicon_and_does_not_stop_the_blocks(block_dir, monkeypatch):
    """Any error in the test of the class of an entry makes it 'not a lexicon'."""
    signed = signed_peer()
    body = pb.Signed.Body.FromString(signed.body)
    from src.utils import descriptor_file

    def broken(*args, **kwargs):
        raise RuntimeError("a strange entry")

    monkeypatch.setattr(descriptor_file, "local_hash", broken)
    assert descriptor_blocks._lexicon_entries(body.bibliography) == set()
