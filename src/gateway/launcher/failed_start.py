"""A start that fails after its instance exists stops the instance (#830).

The caller of that start does not get the token, so nobody else can stop it.
"""
from contextlib import contextmanager

from src.database.sql_connection import SQLConnection
from src.manager.manager import stop_instance
from src.utils import dead_instances, logger as log


class InstanceStillRuns(Exception):
    """A start failed, and its instance could not be stopped. The launch must not try
    another candidate: one request would then have two instances."""

    def __init__(self, error: BaseException):
        super().__init__(
            f"{type(error).__name__}: {error}. The instance of this start could not be "
            f"stopped and can still run, so no other candidate was tried."
        )


def _stop(token: str) -> bool:
    """Stop the instance ``token``, local or delegated. True if it does not run now.

    ``credit=False``: the charge of the failed start stays (the service can be the
    cause), so what the instance did not use goes to nobody.
    """
    try:
        if stop_instance(token, dead_instances.LAUNCH_FAILED, credit=False) is not None:
            return True
        # None is also the answer for an instance that was dead already.
        sc = SQLConnection()
        if not sc.internal_instance_exists(id=token) and not sc.get_delegated_token_by_id(id=token):
            return True
        log.LOGGER(f"Could not stop the instance {token} of a failed start. It can still run.")
    except Exception as e:
        log.LOGGER(f"Could not stop the instance {token} of a failed start: {e}. It can still run.")
    return False


@contextmanager
def stops_instance_on_failure(token: str):
    """For the steps of a start that come after the instance ``token`` exists."""
    try:
        yield
    except Exception as e:
        log.LOGGER(f"A start failed after its instance {token} was made: {e}. Stopping it.")
        if not _stop(token):
            raise InstanceStillRuns(e) from e
        raise
