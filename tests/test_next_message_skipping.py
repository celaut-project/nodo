"""A handler sends a skip request when it is queued, and it does not poll for it.

Two handlers read a request on a worker thread: ``client_gate.read_request_skipping`` and
``AbstractInputServiceIterable``. Each test of a common rule runs with both. The limits of
time only end a test that fails.
"""
import resource
import threading
import time

import pytest

from tests.config_bootstrap import load_example_config

load_example_config()

from bee_rpc.control import StreamControl, skipped_block_id

from src.gateway import client_gate
from src.gateway.iterables.abstract_input_service_iterable import AbstractInputServiceIterable

LIMIT_SECONDS = 20
FIRST, SECOND = "aa" * 32, "bb" * 32


class Request:
    """A parser that runs the steps of a test: a function, or a message that it yields."""

    def __init__(self, monkeypatch, *steps):
        self.control = StreamControl()
        self.messages = []
        self.thread = None
        self._go_on = threading.Event()
        self._parser = self._parse(steps)
        monkeypatch.setattr(client_gate.BeeClient, "parse", lambda *args, **kwargs: self._parser)

    def _parse(self, steps):
        self.thread = threading.current_thread()
        for step in steps:
            if callable(step):
                step(self)
            else:
                yield step

    def block(self):
        """The parser waits here for the rest of a block."""
        assert self._go_on.wait(LIMIT_SECONDS)

    def go_on(self):
        self._go_on.set()

    def gate(self, more=lambda message: None, timeout=LIMIT_SECONDS):
        def handle(message):
            self.messages.append(message)
            return more(message)
        return client_gate.read_request_skipping(None, None, self.control, handle, timeout=timeout)

    def iterable(self):
        iterable = AbstractInputServiceIterable.__new__(AbstractInputServiceIterable)
        iterable.control, iterable.parser_iterator = self.control, self._parser
        return iterable._parsed()


def ask(block_id):
    return lambda request: request.control.request_skip(block_id)


@pytest.fixture(params=["gate", "iterable"])
def reader(request):
    return request.param


def test_a_skip_request_leaves_while_the_parser_is_blocked(monkeypatch, reader):
    request = Request(monkeypatch, ask(FIRST), Request.block, "message")
    handler = getattr(request, reader)()
    assert skipped_block_id(next(handler)) == FIRST
    # The parser is still in the block. A request of another thread leaves too.
    threading.Timer(0.05, request.control.request_skip, (SECOND,)).start()
    assert skipped_block_id(next(handler)) == SECOND
    assert not request._go_on.is_set()
    request.go_on()
    assert (list(handler) or request.messages) == ["message"]


def test_the_skip_that_the_last_message_queued_goes_before_the_next_answer(monkeypatch):
    request = Request(monkeypatch, ask(FIRST), "message")
    skip, message = request.iterable()
    assert skipped_block_id(skip) == FIRST and message == "message"

    request = Request(monkeypatch, ask(FIRST), "message")
    handler = request.gate()
    assert skipped_block_id(next(handler)) == FIRST
    assert request.messages == []


@pytest.mark.parametrize("error", [ValueError, TimeoutError])
def test_an_error_of_the_parser_arrives(monkeypatch, reader, error):
    def fail(request):
        raise error("of the parser")
    request = Request(monkeypatch, fail)
    with pytest.raises(error, match="of the parser"):
        list(getattr(request, reader)())


def test_the_deadline_ends_the_wait_for_a_message(monkeypatch):
    request = Request(monkeypatch, ask(FIRST), Request.block)
    handler = request.gate(timeout=0.2)
    assert skipped_block_id(next(handler)) == FIRST
    with pytest.raises(TimeoutError, match="No message received within 0.2s"):
        next(handler)
    request.go_on()


def test_the_grace_time_ends_the_request_with_no_error(monkeypatch):
    request = Request(monkeypatch, "message", Request.block, "late")
    assert list(request.gate(more=lambda message: 0.05)) == []
    assert request.messages == ["message"]
    request.go_on()


def test_a_handler_that_waits_uses_almost_no_cpu(monkeypatch, reader):
    request = Request(monkeypatch, Request.block, "message")
    threading.Timer(0.5, request.go_on).start()
    handler = getattr(request, reader)()
    before, cpu = resource.getrusage(resource.RUSAGE_THREAD).ru_nvcsw, time.thread_time()
    messages = list(handler) or request.messages
    cpu = time.thread_time() - cpu
    times_awake = resource.getrusage(resource.RUSAGE_THREAD).ru_nvcsw - before
    assert messages == ["message"]
    assert cpu < 0.1
    # A poll each 5 ms wakes it about 100 times.
    assert times_awake < 30


def test_no_thread_stays_when_the_parser_ends(monkeypatch, reader):
    request = Request(monkeypatch, ask(FIRST), Request.block, "message")
    handler = getattr(request, reader)()
    next(handler)
    handler.close()
    request.go_on()
    request.thread.join(LIMIT_SECONDS)
    assert not request.thread.is_alive()


def test_an_iterable_with_no_control_reads_the_request(monkeypatch):
    request = Request(monkeypatch, "first", "second")
    request.control = None
    assert list(request.iterable()) == ["first", "second"]
