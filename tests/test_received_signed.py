"""A peer announcement is received, verified and stored with no big text in memory
(``received_signed.ReceivedSigned``).

Each test compares the node with the form that has the ``Signed`` in memory: the same
accept and refuse decisions, the same stored bytes and the same descriptors.
"""
import os
import resource
import shutil
import tempfile

import pytest
from bee_rpc.client import Dir, serialize_to_buffer
from bee_rpc.utils import Enviroment, MessageTooLarge
from cryptography.hazmat.primitives.asymmetric import ed25519
from google.protobuf.message import DecodeError

from tests.config_bootstrap import load_example_config
load_example_config()

from protos import celaut_pb2 as pb
from src.identity import schemas, signed as signed_mod
from src.identity.transport_stack import declare_transport_stack
from src.utils import (descriptor_block_index, descriptor_blocks, descriptor_file,
                       descriptor_store, ledger_descriptors, peer_gossip, received_signed)
from tests.own_process import in_own_process

MB = 1024 * 1024
BIG = b"a big document. " * 8192  # 128 KiB: it stays in the file.
KEY = ed25519.Ed25519PrivateKey.from_private_bytes(bytes(range(32)))


@pytest.fixture(autouse=True)
def directories(monkeypatch):
    made = [tempfile.mkdtemp(prefix=f"received-{name}-") + "/" for name in
            ("blocks", "cache", "store")]
    blocks, cache, store = made
    monkeypatch.setattr(Enviroment, "block_dir", blocks)
    monkeypatch.setattr(Enviroment, "cache_dir", cache)
    monkeypatch.setattr(Enviroment, "block_depth", 3)
    monkeypatch.setattr(Enviroment, "resolve_block", None)
    monkeypatch.setattr(descriptor_store, "store_dir", lambda: store)
    descriptor_blocks._text_ids.clear()
    descriptor_blocks._body_ids.clear()
    descriptor_block_index.use()
    descriptor_block_index.build()
    yield cache, store
    for directory in made:
        shutil.rmtree(directory, ignore_errors=True)


def announcement():
    peer = pb.Peer(ts=100)
    declare_transport_stack(peer.uri.add(ip="8.8.8.8", port=40001))
    contract = peer.payment_contracts.add(mu_per_unit=pb.Amount(n="1")).contract
    contract.ledger.CopyFrom(ledger_descriptors.ergo_payment_ledger())
    contract.protocol.CopyFrom(ledger_descriptors.ergo_payment_protocol())
    return peer


def varint(value, extra=0):
    """``value`` as a varint, with ``extra`` bytes more than necessary."""
    out = bytearray()
    while value > 0x7F or extra:
        if value <= 0x7F:
            extra -= 1
        out.append(value & 0x7F | 0x80)
        value >>= 7
    out.append(value)
    return bytes(out)


def field(number, value, extra=0):
    return varint(number << 3 | 2) + varint(len(value), extra) + value


def text_entry(text, extra=0, more=b""):
    """A field of the bibliography of a body: an entry with one text part."""
    return field(5, field(1, field(1, text, extra)) + more)


def seal(body: bytes, envelope: bytes = b"") -> bytes:
    """The bytes of a ``Signed`` of ``body``."""
    return pb.Signed(body=body, signature=KEY.sign(body)).SerializeToString() + envelope


@pytest.fixture(scope="module")
def good():
    """The body of a real announcement, with its 25 MB of documents."""
    descriptor_block_index.use()
    return signed_mod.wrap_with(announcement(), KEY).body


def cases(good):
    body = pb.Signed.Body.FromString(good)

    def change(**fields):
        other = pb.Signed.Body()
        other.CopyFrom(body)
        for name, value in fields.items():
            other.ClearField(name)
            if name == "bibliography":
                other.bibliography.extend(value)
            elif value is not None and name in ("context", "scheme"):
                getattr(other, name).CopyFrom(value)
            elif value is not None:
                setattr(other, name, value)
        return other.SerializeToString()

    one = good + text_entry(BIG)
    tampered = bytearray(seal(one))
    tampered[-200] ^= 1
    cycle = pb.Descriptor()
    cycle.parts.add().text = BIG
    cycle.parts.add().ref = len(body.bibliography)
    part_text_then_ref = field(5, field(1, field(1, BIG) + bytes([2 << 3, 0])))
    stub = pb.Descriptor()
    stub.parts.add().text = b""
    stub.parts.add().text = b"0" * 64
    return {
        "good": seal(good),
        "a big document": seal(one),
        "the same document two times": seal(one + text_entry(BIG)),
        "tampered": bytes(tampered),
        "bad signature": pb.Signed(body=one, signature=bytes(64)).SerializeToString(),
        "no signature": pb.Signed(body=one).SerializeToString(),
        "no body": pb.Signed(signature=bytes(64)).SerializeToString(),
        "nothing": b"",
        "body that does not parse": seal(one + b"\xff"),
        "cut in a text": seal(one[:-100]),
        "long length of a text": seal(good + text_entry(BIG, extra=1)),
        "very long length of a text": seal(good + text_entry(BIG, extra=8)),
        "unknown field in the body": seal(one + field(9, b"x")),
        "unknown field in an entry": seal(good + text_entry(BIG, more=field(9, b"x"))),
        "group in the body": seal(one + bytes([9 << 3 | 3, 9 << 3 | 4])),
        "unknown field in the envelope": seal(one, envelope=field(9, b"x")),
        "body two times": seal(one, envelope=field(1, one)),
        "field out of order": seal(text_entry(BIG) + good),
        "a text and then a ref": seal(good + part_text_then_ref),
        "cycle": seal(good + field(5, cycle.SerializeToString())),
        "a stub as an entry": seal(one + field(5, stub.SerializeToString())),
        "no bibliography": seal(change(bibliography=[])),
        "other context": seal(change(context=schemas.schema("celaut.Client"))),
        "no signer": seal(change(signer=None)),
        "unknown scheme": seal(change(scheme=body.context)),
        "content that does not parse": seal(change(content=b"\xff")),
    }


def as_file(data: bytes) -> Dir:
    """``data`` as a reader in Dir mode gets an inline message."""
    handle, path = tempfile.mkstemp(dir=Enviroment.cache_dir)
    with os.fdopen(handle, "wb") as f:
        f.write(data)
    return Dir(dir=path, _type=pb.Signed)


def outcome(call):
    try:
        return "value", call()
    except (descriptor_store.DescriptorStoreError, DecodeError) as e:
        return "error", type(e).__name__


def opened(signed):
    found = signed_mod.open_signed(signed, pb.Peer)
    return found and (found.signer_hex, found.content)


def hashes(signed):
    bibliography = peer_gossip.bibliography_of(signed)
    try:
        return [descriptor_file.local_hash(entry, bibliography) for entry in bibliography]
    except ValueError as e:
        return type(e).__name__


def compare(data: bytes, item: Dir):
    old = outcome(lambda: pb.Signed.FromString(data))
    new = outcome(lambda: received_signed.receive(item))
    assert old[0] == new[0], (old, new)
    if old[0] == "error":
        return "refused"
    old, new = old[1], new[1]
    if not isinstance(new, received_signed.ReceivedSigned):
        # The form in memory: the same message, so the same code reads it.
        assert new == old
        assert opened(new) == opened(old)
        return outcome(lambda: descriptor_store.compact(new.SerializeToString()))[0] \
            if opened(old) else "refused"
    assert new.message() == old
    assert new.signature == old.signature
    assert opened(new) == opened(old)
    assert peer_gossip.signer_of(new) == peer_gossip.signer_of(old)
    assert hashes(new) == hashes(old)
    stored = outcome(lambda: descriptor_store.compact(old.SerializeToString()))
    assert outcome(lambda: descriptor_store.compact_received(new)) == stored
    return stored[0] if opened(old) else "refused"


# What the node does with each case: it stores it, it opens it but cannot store it, or it
# refuses it. The last two are the cases that must not change.
EXPECTED = {"good": "value", "a big document": "value", "long length of a text": "error",
            "unknown field in an entry": "error", "tampered": "refused",
            "cycle": "refused", "unknown field in the envelope": "value"}


@pytest.mark.parametrize("name", list(cases(pb.Signed.Body(signer=b"x").SerializeToString())))
def test_a_received_signed_is_read_as_one_in_memory(name, good, directories):
    cache, store = directories
    data = cases(good)[name]
    result = compare(data, as_file(data))
    if name in EXPECTED:
        assert result == EXPECTED[name]
    import gc
    gc.collect()
    assert os.listdir(cache) == []


def test_the_block_form_is_read_as_the_inline_form(good):
    data = seal(good + text_entry(BIG))
    message = pb.Signed.FromString(data)
    item = descriptor_blocks.to_wire(message)
    assert item is not None and os.path.isdir(str(item.dir))
    assert compare(data, item) == "value"


def test_the_files_of_the_store_are_the_same(good, directories):
    store = directories[1]
    data = seal(good + text_entry(BIG))
    stored = descriptor_store.compact(data)
    made = {name: open(store + name, "rb").read() for name in os.listdir(store)}
    assert made
    for name in made:
        os.remove(store + name)
    assert descriptor_store.compact_received(received_signed.receive(as_file(data))) == stored
    assert {name: open(store + name, "rb").read() for name in os.listdir(store)} == made
    assert descriptor_store.expand(stored) == data


def test_a_message_above_the_limit_is_refused(good, monkeypatch, directories):
    data = seal(good)
    monkeypatch.setattr(Enviroment, "max_inline_size", len(data) - 1)
    for item in (as_file(data), descriptor_blocks.to_wire(pb.Signed.FromString(data))):
        with pytest.raises(MessageTooLarge):
            received_signed.receive(item)
        assert not os.path.exists(str(item.dir))
    assert os.listdir(directories[0]) == []


GROUP = bytes([9 << 3 | 3, 9 << 3 | 4])
# What stops the split before it reads the body of a Signed. Each one goes before the body.
STOPS = {"a group": GROUP,
         "a varint with more bytes": bytes([9 << 3, 0x80, 0]),
         "too many fields": bytes([9 << 3, 0]) * received_signed.MAX_FIELDS}


def stopped(good):
    """Messages with a big text that the split cannot read."""
    body = good + text_entry(BIG)
    out = {name: stop + seal(body) for name, stop in STOPS.items()}
    out["a body length with more bytes"] = (
        varint(1 << 3 | 2) + varint(len(body), extra=1) + body + field(2, KEY.sign(body)))
    out["a group in the body"] = seal(GROUP + body)
    out["a group in an entry"] = seal(good + text_entry(BIG, more=GROUP))
    return out


@pytest.mark.parametrize("name", list(STOPS) + [
    "a body length with more bytes", "a group in the body", "a group in an entry"])
def test_a_message_that_the_split_cannot_read_is_in_memory(name, good, directories):
    data = stopped(good)[name]
    # Unsigned bytes before the body: an offset in the body is also an offset in them.
    padded = field(9, b"UNSIGNED BYTES! " * (len(data) // 8)) + data
    for message in (data, padded):
        received = received_signed.receive(as_file(message))
        assert received == pb.Signed.FromString(message)
        compare(message, as_file(message))
    assert os.listdir(directories[0]) == []


def test_unsigned_bytes_at_the_offsets_of_a_text_are_not_read(good, directories):
    body = good + text_entry(BIG)
    evil = b"never signed!!! " * 8192
    header = len(field(9, body)) - len(body)
    # The byte ``o`` of the file is the byte ``o`` of the body, but for the text.
    padding = bytearray(body[header:] + bytes(header))
    at = body.rindex(BIG) - header
    padding[at:at + len(BIG)] = evil
    data = field(9, bytes(padding)) + GROUP + seal(body)
    received = received_signed.receive(as_file(data))
    assert opened(received)
    assert bytes(peer_gossip.bibliography_of(received)[-1].parts[0].text) == BIG
    stored = descriptor_store.compact(received.SerializeToString())
    assert pb.Signed.FromString(descriptor_store.expand(stored)).body == body
    assert compare(data, as_file(data)) == "value"


def test_a_text_must_be_in_the_body(good):
    received = received_signed.receive(as_file(seal(good + text_entry(BIG))))
    offset, length = received._range
    received._range = (offset, length - 1)
    with pytest.raises(RuntimeError):
        received.parsed()


def test_a_text_in_the_file_gives_its_bytes(good):
    received = received_signed.receive(as_file(seal(good + text_entry(BIG))))
    assert isinstance(received, received_signed.ReceivedSigned)
    entry = received.parsed().bibliography[-1]
    del received  # The text keeps the file.
    assert bytes(entry[0][1]) == BIG


def _register(announcements):
    """The rows that the registration of ``announcements`` writes in an empty database."""
    from src.manager import manager
    from tests.test_peer_identity_registration import _PeerFixture

    database = _PeerFixture()
    database.setUp()
    try:
        ids = [manager.add_peer_instance(signed) for signed in announcements]
        refreshed = manager.accept_peer_refresh(announcements[-1], ids[-1])
        rows = {table: sorted(
            tuple(row[c] for c in row.keys() if "time" not in c or c == "expiry_unix_timestamp")
            for row in database.conn.execute(f"SELECT * FROM {table}"))
            for table in ("peer", "uri", "contract_instance")}
        return ids, refreshed, rows
    finally:
        database.tearDown()


@pytest.mark.parametrize("form", ["inline", "blocks"])
def test_introduce_peer_reads_the_announcement_as_files(form, directories, monkeypatch):
    from src.gateway import client_gate, gateway
    from src.manager import manager
    from tests.test_peer_identity_registration import _PeerFixture

    data = seal(signed_mod.wrap_with(announcement(), KEY).body + text_entry(BIG))
    message = pb.Signed.FromString(data)
    # "inline" is a sender with no block form: the same wire.
    items = [pb.Client(client_id="c"),
             message if form == "inline" else descriptor_blocks.to_wire(message)]
    request = serialize_to_buffer(iter(items), indices={1: pb.Signed, 2: pb.Client})
    seen = []
    register = gateway.add_peer_instance
    monkeypatch.setattr(gateway, "add_peer_instance",
                        lambda peer, **kw: seen.append(type(peer)) or register(peer, **kw))
    monkeypatch.setattr(client_gate, "require_caller", lambda context, client_id: client_id)

    database = _PeerFixture()
    database.setUp()
    try:
        answer = list(gateway.Gateway().IntroducePeer(iter(list(request)), None))
        ids = manager.sc.get_peers_id()
    finally:
        database.tearDown()

    assert pb.Ack.FromString(b"".join(part.chunk for part in answer)).accepted
    assert ids == [peer_gossip.signer_of(message)]
    assert seen == [received_signed.ReceivedSigned]


@pytest.mark.parametrize("root", ["tcp", "udp"])
def test_a_received_peer_writes_the_same_rows(root, directories):
    def signed(ts):
        peer = announcement()
        peer.ts = ts
        if root == "udp":  # Refused addresses: the report reads the text of the formals.
            peer.uri[0].protocol[0].above[0].protocol.CopyFrom(
                descriptor_file.load_message("protocols/address/udp.descriptor"))
        data = seal(signed_mod.wrap_with(peer, KEY).body + text_entry(BIG))
        return pb.Signed.FromString(data)

    messages = [signed(100), signed(200)]
    old = _register(messages)
    received = [received_signed.receive(as_file(m.SerializeToString())) for m in messages]
    new = _register(received)
    assert new == old
    ids, _, rows = new
    assert all(ids) and rows["contract_instance"] and bool(rows["uri"]) == (root == "tcp")


def test_the_readers_of_a_claim_take_a_received_one(good):
    old = pb.Signed.FromString(seal(good))
    new = received_signed.receive(as_file(seal(good)))
    signer = peer_gossip.signer_of(old)
    assert peer_gossip.content_of(new) == peer_gossip.content_of(old)
    assert peer_gossip.relayable_peer(new, signer) and peer_gossip.relayable_peer(old, signer)
    from src.commands import protocol
    assert protocol.compare_with(new, signer) == protocol.compare_with(old, signer)
    from src.manager.ledger_discovery import acceptable_claim
    assert acceptable_claim(new, "") == acceptable_claim(old, "")


def _status(name):
    with open("/proc/self/status") as f:
        return next(int(line.split()[1]) * 1024 for line in f if line.startswith(name + ":"))


@in_own_process
def test_the_peak_memory_does_not_grow_with_a_received_text(directories):
    """Receive, verify and store a text of 200 MB with a limit of 48 MB of new private memory.

    The verification reads the whole body through a map of a file: its pages are in the RSS,
    but they are not private memory.
    """
    size = 200 * MB
    # The message goes to a file in pieces, so this process never holds the text.
    body = pb.Signed.Body.FromString(signed_mod.wrap_with(announcement(), KEY).body)
    part = varint(1 << 3 | 2) + varint(size)
    entry = varint(1 << 3 | 2) + varint(len(part) + size)
    head = (body.SerializeToString()
            + varint(5 << 3 | 2) + varint(len(entry) + len(part) + size) + entry + part)
    del body
    handle, path = tempfile.mkstemp(dir=Enviroment.cache_dir)
    with os.fdopen(handle, "w+b") as f:
        start = varint(1 << 3 | 2) + varint(len(head) + size)
        f.write(start + head)
        for _ in range(size // MB):
            f.write(b"x" * MB)
        f.flush()
        import mmap
        with mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as view:
            with memoryview(view) as whole, whole[len(start):] as signed_bytes:
                signature = KEY.sign(signed_bytes)
        f.write(field(2, signature))

    # Once with a small message, so the caches of the files of the contract are full.
    small = received_signed.receive(as_file(seal(signed_mod.wrap_with(announcement(), KEY).body)))
    assert opened(small) and descriptor_store.compact_received(small)
    del small

    soft, hard = resource.getrlimit(resource.RLIMIT_DATA)
    resource.setrlimit(resource.RLIMIT_DATA, (_status("VmData") + 48 * MB, hard))
    try:
        received = received_signed.receive(Dir(dir=path, _type=pb.Signed))
        assert opened(received)
        stored = descriptor_store.compact_received(received)
        # The control: the limit stops a form that has the text in memory.
        with pytest.raises(MemoryError):
            received.message()
    finally:
        resource.setrlimit(resource.RLIMIT_DATA, (soft, hard))
    assert len(stored) < MB
    assert sum(os.path.getsize(directories[1] + name)
               for name in os.listdir(directories[1])) > size


@in_own_process
def test_a_message_in_memory_has_no_more_copies_than_the_old_read(good, directories):
    """A sender can force the form in memory. It needs two copies of the message at most:
    the bytes and the parsed message, which is what ``descriptor_blocks.read_message``
    holds."""
    size = 100 * MB
    handle, path = tempfile.mkstemp(dir=Enviroment.cache_dir)
    with os.fdopen(handle, "wb") as f:
        f.write(GROUP + varint(1 << 3 | 2) + varint(size))
        for _ in range(size // MB):
            f.write(b"x" * MB)
    soft, hard = resource.getrlimit(resource.RLIMIT_DATA)
    resource.setrlimit(resource.RLIMIT_DATA, (_status("VmData") + 2 * size + 48 * MB, hard))
    try:
        received = received_signed.receive(Dir(dir=path, _type=pb.Signed))
    finally:
        resource.setrlimit(resource.RLIMIT_DATA, (soft, hard))
    assert isinstance(received, pb.Signed) and len(received.body) == size
