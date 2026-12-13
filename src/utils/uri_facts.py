"""The facts of an address (``celaut.Uri.facts``): the expiry of an address.

The contract has no ``expiry_unix_timestamp`` field: the time after which an address can
become incorrect is the fact ``address-expiry``
(``contract/descriptors/facts/uri/address-expiry.descriptor``), a ``Policy`` in
``Uri.facts``. Its value is the number of seconds since 1970 in base 10, with no zero at
the start unless the value is 0, at most 20 characters. An absent fact: the node gives
no estimate. A fact is identified by its formal, equal by structure, never by its tags.

A value that does not follow the formal is read as an absent fact: an announcement is
read with the facts that a reader knows, and an expiry is an estimate that binds nobody.
"""
from __future__ import annotations

import os
import re

from protos import celaut_pb2 as celaut
from src.utils import descriptor_file

_FILE = "facts/uri/address-expiry.descriptor"
_DECIMAL = re.compile(rb"^(0|[1-9][0-9]{0,19})$")


def _descriptor() -> celaut.Descriptor:
    return descriptor_file.as_message(
        descriptor_file.read(os.path.join(descriptor_file.ROOT, _FILE)))


ADDRESS_EXPIRY: celaut.Descriptor = _descriptor()
_ADDRESS_EXPIRY_HASH: str = descriptor_file.local_hash(ADDRESS_EXPIRY)


def _is_expiry(fact, bibliography=None) -> bool:
    try:
        return descriptor_file.local_hash(fact.descriptor, bibliography) == _ADDRESS_EXPIRY_HASH
    except ValueError:
        return False


def expiry_fact(seconds: int) -> celaut.Policy:
    """The fact ``address-expiry`` for ``seconds`` since 1970."""
    return celaut.Policy(descriptor=ADDRESS_EXPIRY, value=str(int(seconds)).encode())


def expiry_of(uri, bibliography=None) -> int:
    """The expiry of ``uri`` in seconds since 1970, or 0 if it gives none.
    ``bibliography`` is the one of the artifact that holds ``uri`` (None: catalog form)."""
    for fact in uri.facts:
        if _is_expiry(fact, bibliography):
            value = bytes(fact.value)
            if _DECIMAL.match(value) and int(value) < 2 ** 64:
                return int(value)
            return 0
    return 0


def clear_expiry(uri, bibliography=None) -> None:
    """Remove the fact ``address-expiry`` of ``uri``, and keep its other facts."""
    kept = [celaut.Policy.FromString(f.SerializeToString())
            for f in uri.facts if not _is_expiry(f, bibliography)]
    del uri.facts[:]
    uri.facts.extend(kept)


def set_expiry(uri, seconds: int) -> None:
    """Give ``uri`` the expiry ``seconds`` (0 or less removes it)."""
    clear_expiry(uri)
    if seconds and int(seconds) > 0:
        uri.facts.append(expiry_fact(seconds))
