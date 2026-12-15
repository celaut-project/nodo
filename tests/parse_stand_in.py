"""A stand-in for ``client_gate.parse_with_client_skipping`` in tests of a handler.

The real helper is a generator. It sends skip requests to the sender, and it returns
``(payload, client_id)``. A handler uses it with ``yield from``. A test that has the message
already patches the helper with ``parsed``.
"""


def parsed(payload, client="c"):
    """A generator that sends nothing and returns ``(payload, client)``."""
    return payload, client
    yield  # makes this a generator


def stand_in(payload, client="c"):
    """A function to give to ``mock.patch.object`` or ``monkeypatch.setattr`` in place of the helper."""
    return lambda *args, **kwargs: parsed(payload, client)
