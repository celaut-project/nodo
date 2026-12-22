"""The short form of a public key, for text that a person reads.

No imports, so that each module can use it.
"""
from typing import Final

SHORT_KEY_LENGTH: Final[int] = 12
# It shows that the text is a summary and not the key.
SHORT_KEY_MARK: Final[str] = "..."


def short_key(peer_id: str, length: int = SHORT_KEY_LENGTH) -> str:
    """The first ``length`` hexadecimal characters of a public key, then ``...``.

    A text of ``length`` characters or less comes back with no change and no mark. The
    result is not an identifier: two keys can share it, and no command accepts it. Use the
    full key to name a peer.
    """
    text = str(peer_id)
    return text if len(text) <= length else text[:length] + SHORT_KEY_MARK
