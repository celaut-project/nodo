"""bash/requirements.txt must pin protobuf to one exact version, from 4.25 and below 6.

bee-rpc sets only a lower limit, 4.25.8. Below 4.25, the node ends with a segmentation
fault when it sends a message with blocks. Without the pin, pip installs protobuf 7, which
removed ``FieldDescriptor.label``, and the node cannot sign a message. The generated code of
``protos/`` is for 4.x, and protobuf supports it in the next major version, 5, but not in 6.
"""
import re
from pathlib import Path

REQUIREMENTS = Path(__file__).resolve().parent.parent / "bash" / "requirements.txt"


def test_protobuf_is_pinned_to_one_exact_version_from_4_25_and_below_6():
    lines = [line.split("#", 1)[0].strip() for line in REQUIREMENTS.read_text().splitlines()]
    entries = [line for line in lines if re.match(r"protobuf(?![\w.-])", line, re.IGNORECASE)]

    assert len(entries) == 1, f"expected one protobuf entry, found {entries}"
    pin = re.fullmatch(r"protobuf\s*==\s*(\d+)\.(\d+)(\.\d+)*", entries[0], re.IGNORECASE)
    assert pin, f"protobuf must have an exact pin, found {entries[0]!r}"
    assert (4, 25) <= (int(pin[1]), int(pin[2])) < (6, 0), (
        f"protobuf must be 4.25 or later and below 6, found {entries[0]!r}")
