"""The values of the condition ``on-close`` (``terms/conditions/on-close.descriptor``, #344).

The configuration, the database rows and the log use the names ("refuse", "stop",
"hibernate"). In a ``Policy`` of the condition, the value is the UTF-8 bytes of the name.
The names and the default are read from the file of the contract: the code holds no copy.
"""
import functools
import os
from typing import Tuple

from src.utils import descriptor_file

REL = "terms/conditions/on-close.descriptor"


def descriptor():
    """The descriptor of the condition, as a new message."""
    return descriptor_file.load_message(REL)


@functools.lru_cache(maxsize=1)
def _values() -> Tuple[Tuple[str, ...], str]:
    formal = descriptor_file.read(os.path.join(descriptor_file.ROOT, REL)).formal
    names = tuple(descriptor_file.formal_value(formal, "values").split(","))
    return names, descriptor_file.formal_value(formal, "default")


def names() -> Tuple[str, ...]:
    return _values()[0]


def default() -> str:
    return _values()[1]


def to_value(name) -> bytes:
    """The value of the condition for ``name``. A name that the formal does not give is the
    default."""
    text = str(name or "").strip().lower()
    return (text if text in names() else default()).encode("utf-8")


def to_name(value) -> str:
    """The name of a value of the condition. A value that the formal does not give is the
    default."""
    try:
        text = bytes(value or b"").decode("utf-8")
    except (TypeError, UnicodeDecodeError):
        return default()
    return text if text in names() else default()
