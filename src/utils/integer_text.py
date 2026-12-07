"""The one reader of an integer that a peer wrote as text.

A movement and a page of a balance statement hold integers as text: the ``Amount``, the
``balance_after`` and the ``balance`` are ``Amount.n``, and the keys of the value of a
movement (``leftover``, ``tick``, ``seconds``, ``from_seq``) are text in lines
``key=value``. A node and a third party that read the same text must find the same
integer, or the same lack of one. So every reader of such a text calls this module.

The rule is rule 5.2 of ``contract/descriptors/REASON.md``: the bytes 48 to 57 only, no
leading zero (``0`` is an integer, ``00`` and ``007`` are not), no sign, no space, no
underscore, no digit of another script, no ``+``. There is no limit of length.

Three fields can be below 0 in what the node writes: the ``Amount`` of a movement (a
charge is negative), its ``balance_after`` and the ``balance`` of a page (an account can
be in debt). A reader of these three passes ``signed=True``. The text is then also valid
when it is a ``-`` and then an integer above 0 (``-0`` is not valid).
"""
import re
from typing import Optional

# ``re.ASCII`` and ``fullmatch`` keep out a digit of another script and a line end.
_UNSIGNED = re.compile(r"0|[1-9][0-9]*", re.ASCII)

# Python ``int`` refuses a text of more than 4300 digits. A text is read in parts of this
# size, so that a long text that is valid does not raise.
_PART = 2000


def _value_of(digits: str) -> int:
    if len(digits) <= _PART:
        return int(digits)
    value = 0
    for start in range(0, len(digits), _PART):
        part = digits[start:start + _PART]
        value = value * 10 ** len(part) + int(part)
    return value


def integer_of(text, *, signed: bool = False) -> Optional[int]:
    """The integer that ``text`` writes, or None when ``text`` is not an integer under
    the rule of this module (a value that is not text is not an integer)."""
    if not isinstance(text, str):
        return None
    negative = signed and text.startswith("-")
    digits = text[1:] if negative else text
    if not _UNSIGNED.fullmatch(digits) or (negative and digits == "0"):
        return None
    value = _value_of(digits)
    return -value if negative else value


def is_integer_text(text, *, signed: bool = False) -> bool:
    """True when ``text`` is an integer under the rule of this module."""
    return integer_of(text, signed=signed) is not None


def shown(value: int) -> str:
    """``value`` as text for a message. ``str`` of an integer with more than 4300 digits
    raises, so such a value is shown by its size in bits."""
    try:
        return str(value)
    except ValueError:
        return f"{'-' if value < 0 else ''}a number of {abs(value).bit_length()} bits"
