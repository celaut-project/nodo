"""The payment, price offer, balance statement, proof of work, invitation and receipt paths
hold no text of a descriptor in memory (PLAN.md, P16b).

Each test runs with a limit of new private memory that is much smaller than the text. A form
that has the text in memory raises ``MemoryError``.
"""
import contextlib
import hashlib
import resource
import shutil
import tempfile

import pytest
from bee_rpc.client import serialize_to_buffer
from bee_rpc.utils import Enviroment

from tests.config_bootstrap import load_example_config
load_example_config()

from protos import celaut_pb2 as pb
from src.identity import execution_receipt, node_identity, signed as signed_mod
from src.utils import (descriptor_block_index, descriptor_blocks, descriptor_store,
                       ledger_descriptors, stored_signed)
from tests.own_process import in_own_process
from tests.test_signed_blocks import _status, announcement, stream

MB = 1024 * 1024
SIZE = 128 * MB
HEAP = 48 * MB


def _add_document(monkeypatch, size, path):
    """One more document of ``size`` bytes in each bibliography that the node makes, from a
    file, as the ones of the contract."""
    piece = b"x" * MB
    with open(path, "wb") as f:
        for _ in range(size // MB):
            f.write(piece)
    real = descriptor_blocks._replaced_bibliography

    def replaced(messages, extras, replace_text, *rest):
        entries = real(messages, extras, replace_text, *rest)
        entry = pb.Descriptor()
        entry.parts.add().text = replace_text(path, 0, size)
        return entries + [entry]

    monkeypatch.setattr(descriptor_blocks, "_replaced_bibliography", replaced)


@pytest.fixture(autouse=True)
def block_dir(monkeypatch):
    directory = tempfile.mkdtemp(prefix="payment-path-") + "/"
    cache = tempfile.mkdtemp(prefix="payment-path-cache-") + "/"
    monkeypatch.setattr(Enviroment, "block_dir", directory)
    monkeypatch.setattr(Enviroment, "cache_dir", cache)
    monkeypatch.setattr(Enviroment, "block_depth", 3)
    monkeypatch.setattr(Enviroment, "resolve_block", None)
    store = tempfile.mkdtemp(prefix="payment-path-store-")
    monkeypatch.setattr(descriptor_store, "store_dir", lambda: store)
    monkeypatch.setattr(descriptor_block_index, "add_file", lambda path: None)
    # The receipt code holds the key of its first call. ``signed.sign_body`` reads the
    # configuration, which a test before this one can change.
    monkeypatch.setattr(execution_receipt, "_node_key", None)
    descriptor_blocks._text_ids.clear()
    descriptor_blocks._body_ids.clear()
    descriptor_block_index.use()
    descriptor_block_index.build()
    yield directory
    for path in (directory, cache, store):
        shutil.rmtree(path, ignore_errors=True)


@contextlib.contextmanager
def private_memory_limit():
    """At most ``HEAP`` of new private memory. The map of a file does not count."""
    soft, hard = resource.getrlimit(resource.RLIMIT_DATA)
    resource.setrlimit(resource.RLIMIT_DATA, (_status("VmData") + HEAP, hard))
    try:
        yield
    finally:
        resource.setrlimit(resource.RLIMIT_DATA, (soft, hard))


def _sent_bytes(item):
    return sum(len(buffer.chunk)
               for buffer in serialize_to_buffer(descriptor_blocks.wire(item)))


def _whole(item):
    """``item`` with its texts in memory."""
    if isinstance(item, descriptor_blocks.SignedBlocks):
        return item.message()
    return descriptor_blocks.inline(item)


def _payment():
    from src.payment_system.payment_process import payment_message
    return payment_message("token", 5, pb.Contract(
        ledger=ledger_descriptors.ergo_payment_ledger(),
        protocol=ledger_descriptors.ergo_payment_protocol()))


def _pow():
    from src.gateway import client_pow
    return client_pow.required_message("c" * 32, 3, expires_at=1600, issued_at=1000)


@pytest.mark.parametrize("make", [_payment, _pow], ids=["payment", "pow"])
def test_a_message_with_a_bibliography_is_sent_as_the_message_in_memory(make):
    item = make()
    whole = _whole(item)
    sent = stream(item)
    descriptor_blocks._body_ids.clear()
    assert sent == stream(whole)


def _offer():
    from src.utils.cost_functions import signed_offer
    offer = pb.EstimatedCost()
    offer.cost.n = "7"
    return signed_offer.seal(offer, 0, "ab" * 32)


def _statement():
    from src.manager import balance_statement
    return balance_statement._sign(pb.BalanceStatement(head_seq=7))


@pytest.mark.parametrize("make, cls", [(_offer, pb.EstimatedCost),
                                       (_statement, pb.BalanceStatement)],
                         ids=["offer", "statement"])
def test_a_signed_answer_verifies_and_is_sent_as_the_one_in_memory(make, cls):
    item = make()
    whole = _whole(item)
    assert signed_mod.open_signed(whole, cls) is not None
    sent = stream(item)
    descriptor_blocks._body_ids.clear()
    assert sent == stream(whole)


@pytest.mark.parametrize("make", [_payment, _pow, _offer, _statement],
                         ids=["payment", "pow", "offer", "statement"])
@in_own_process
def test_making_and_sending_does_not_hold_the_text(make, monkeypatch, tmp_path):
    _add_document(monkeypatch, SIZE, str(tmp_path / "document"))
    _sent_bytes(make())  # The caches of the files of the contract are full now.
    with private_memory_limit():
        item = make()
        assert _sent_bytes(item) > SIZE
        with pytest.raises(MemoryError):  # The control: the limit stops the text in memory.
            _whole(item)


@in_own_process
def test_the_invitation_does_not_hold_the_text(monkeypatch, tmp_path):
    from src.utils.peer_invite import build_invite

    expected = build_invite(signed_mod.wrap(announcement()))
    _add_document(monkeypatch, SIZE, str(tmp_path / "document"))
    signed_mod.wrap_blocks(announcement())
    with private_memory_limit():
        assert build_invite(signed_mod.wrap_blocks(announcement())) == expected


def _receipt(text: int) -> pb.Signed:
    """A start receipt of this node, with one more bibliography entry of ``text`` bytes."""
    made = execution_receipt.start_receipt(
        "token", pb.Hash(type=b"t", value=b"v"), {}, 5)
    body = pb.Signed.Body.FromString(made.signed.body)
    body.bibliography.add().parts.add().text = b"x" * text
    return signed_mod.sign_body(body.SerializeToString())


def test_a_stored_receipt_reads_as_the_one_in_memory():
    receipt = _receipt(MB)
    stored = descriptor_store.compact(receipt.SerializeToString())
    assert len(stored) < MB
    opened = stored_signed.open_stored(stored)
    assert opened.message() == receipt
    assert execution_receipt.problems(receipt) == []
    assert execution_receipt.problems(opened) == []
    assert execution_receipt.receipt_digest(opened) == execution_receipt.receipt_digest(receipt)
    assert execution_receipt.read(opened)[1:2] == execution_receipt.read(receipt)[1:2]


@in_own_process
def test_the_view_of_a_stored_receipt_does_not_hold_the_text():
    from src.commands.statement import _receipt_view

    receipt = _receipt(SIZE)
    stored = descriptor_store.compact(receipt.SerializeToString())
    peer_id = node_identity.get_node_public_key_hex()
    digest = hashlib.blake2b(receipt.body, digest_size=32).hexdigest()
    del receipt
    with private_memory_limit():
        view = _receipt_view(stored, peer_id)
        with pytest.raises(MemoryError):
            descriptor_store.expand(stored)
    assert view["valid"], view
    assert view["digest"] == digest
