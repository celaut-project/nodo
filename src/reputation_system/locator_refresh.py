"""Make the locators of this node on Ergo again when its addresses change (issue #732).

A submission of the reputation proof writes one box ``celaut-node-locator`` for each global
address of the gateway (``contracts/ergo/transaction.py``). After the submission this node
records the digest of those addresses. :func:`locator_refresh_tick`, in the manager loop,
compares it with the addresses of now. If they differ, it submits the proof again: a box
that holds an address that did not change stays where it is, and only the boxes of the
addresses that changed are replaced.

The tick does nothing when no submission recorded a digest. The first publication is the one
at the start of the node, or the one that a person asks for (``nodo reputation``): a node with
no wallet or no Ergo node would try, and fail, every minute. After a submission of the tick,
good or failed, it waits :data:`RETRY_SECONDS` before the next one: an address that changes back
and forth must not send a transaction each minute. The tick never raises.
"""
import hashlib
import os
import time
from typing import Iterable, Optional

from src.utils.config import ConfigManager
from src.utils.logger import LOGGER as logger

DIGEST_FILE = "published_locators_digest"
CHECK_INTERVAL_SECONDS = 60
RETRY_SECONDS = 600

_last_check: Optional[float] = None
_last_try: Optional[float] = None


def digest_of(contents: Iterable[bytes]) -> str:
    """The digest of a set of locator contents, in any order."""
    joined = b"\n\n".join(sorted(bytes(content) for content in contents))
    return hashlib.blake2b(joined, digest_size=32).hexdigest()


def current_digest() -> Optional[str]:
    """The digest of the locators that this node would publish now, or None if it
    publishes none (``general_flags.SUBMIT_NETWORK_ADDRESS_TO_REPUTATION_PROOF`` is false)."""
    from src.reputation_system.contracts.ergo import locator

    if not ConfigManager().get(locator.PUBLISH_KEY, True):
        return None
    return digest_of(locator.own_contents())


def _path() -> str:
    config = ConfigManager()
    cache = str(config.get("CACHE", "") or "").strip()
    if not cache or "${" in cache:
        cache = os.path.dirname(os.path.realpath(config.config_path)) or "."
    return os.path.join(cache, DIGEST_FILE)


def recorded_digest() -> Optional[str]:
    """The digest that the last submission recorded, or None."""
    try:
        with open(_path(), "r") as f:
            return f.read().strip() or None
    except OSError:
        return None


def record_published() -> None:
    """Record the digest of the locators of now: a submission has written them. With
    publication off, the record is removed, so the tick has nothing to compare."""
    try:
        digest = current_digest()
        path = _path()
        if digest is None:
            if os.path.exists(path):
                os.remove(path)
            return
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = f"{path}.{os.getpid()}.tmp"
        with open(tmp, "w") as f:
            f.write(digest)
        os.replace(tmp, path)
    except Exception as e:
        logger(f"[locators] could not record the digest of the published locators: {e}")


def locator_refresh_tick() -> None:
    """Manager-loop hook. Self-gates to its own interval; never raises."""
    global _last_check, _last_try
    try:
        now = time.monotonic()
        if _last_check is not None and now - _last_check < CHECK_INTERVAL_SECONDS:
            return
        _last_check = now
        if _last_try is not None and now - _last_try < RETRY_SECONDS:
            return
        previous = recorded_digest()
        if previous is None:
            return
        current = current_digest()
        if current is None or current == previous:
            return
        logger("[locators] the addresses of this node changed: submitting the reputation "
               "proof to replace its locators on Ergo.")
        from src.reputation_system import interface

        _last_try = now
        if not interface.submit_reputation(force_submit=True):
            logger(f"[locators] the submission failed; trying again in {RETRY_SECONDS} s.")
    except Exception as e:
        _last_try = time.monotonic()
        logger(f"[locators] tick failed: {e}")
