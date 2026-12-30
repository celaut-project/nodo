"""Stop or hibernate an instance after a notice to its service (#645).

A service with the setting ``notice`` has a virtio console. Before the node stops
or hibernates it for a father (``StopService``, ``nodo kill``, a hibernation that a father
asks for) or for the close of the activity window, it writes ``STOP <t>`` or
``HIBERNATE <t>`` there, and waits until ``<t>`` or until the VM ends. Then it stops or
hibernates the instance as it did before. ``stop_instance`` and ``hibernate_instance`` are
not changed: they stop at once. This module is the part before them.

The stop has two phases:

1. ``begin_notice`` marks the row as stopping (``stopping_until``, the unix time of the
   end, and what to do then), and writes the line. It holds ``instance_lock`` only for
   this.
2. The end comes at ``stopping_until``, or when the VM ends before. A stop has a caller
   that waits for this, with no lock held, and then ends the stop: ``StopService``
   (``request_stop``) and ``nodo kill`` (``stop_with_notice``). So the answer of a stop
   says that the instance is stopped (#980). ``request_hibernation`` and the activity
   window only mark the row and return. The maintenance tick (``finish_due_stops``) ends
   each stop that is due, also one with a caller that waits: the first of the two ends
   it, and the other reads the leftover from the ledger.

A stopping instance is not a lost instance. The row says it, so the tick does not score
``INSTANCE_LOST`` when the VM ends by itself, and it ends the stop instead
(``finish_stop``). The instance is alive and the tick charges it as it always does, so the
wait costs what it lasts, and the limit bounds it.

No notice, and the stop at once, for the callers that this does not serve: ``burnall``,
``out_of_balance``, ``process_lost``, ``guest_panic``, ``launch_failed``, the janitor, and an
instance that asks for its own hibernation. They call ``stop_instance`` or
``hibernate_instance`` and never come here.
"""

import time
from typing import Optional

from src.database.sql_connection import HIBERNATION_NOTICE, SQLConnection
from src.manager import hibernation
from src.manager.manager import stop_instance
from src.utils import dead_instances, notice
from src.utils import logger as log
from src.utils.instance_lock import instance_lock
from src.virtualizers.microvm.maintain import vm_has_ended

sc = SQLConnection()

STOP = "stop"
HIBERNATE = HIBERNATION_NOTICE

#: How often a caller that waits looks at the VM.
POLL_SECONDS = 0.25

_VERB = {STOP: notice.STOP, HIBERNATE: notice.HIBERNATE}


def is_stopping(token: str) -> bool:
    """Whether the instance ``token`` has a notice that is not over."""
    try:
        return sc.get_local_stopping(token) is not None
    except Exception:
        return False


def is_stop_out(token: str) -> bool:
    """Whether the instance ``token`` is stopping. A hibernation that is not complete does
    not count: a stop replaces it."""
    try:
        mark = sc.get_local_stopping(token)
        return mark is not None and mark["kind"] != HIBERNATE
    except Exception:
        return False


def begin_notice(
    token: str,
    kind: str,
    reason: str,
    *,
    grace_seconds: Optional[int] = None,
) -> Optional[float]:
    """Mark the instance as stopping and write the notice. Returns the limit (unix time).

    None means that there is no notice, and the caller stops the instance at once: the
    wait is 0, the instance is not a local one that runs, or its VM has no console of the
    notice (its service declares none, or it started before this existed). If a notice is
    already out, it returns the limit of that one. The exception (#977): a ``STOP`` replaces
    a hibernation that is not complete. The service gets the ``STOP`` line with the whole
    wait, or, with no notice, the mark of the hibernation goes and the caller stops at once.
    A ``HIBERNATE`` never replaces a stop.

    The service declared a notice, so the node does not stop it before the limit just
    because the line did not arrive: it could be in the middle of a write. The row stays
    marked, the node logs the failure, and the caller waits for the whole limit (or for
    the end of the VM).
    """
    if kind not in _VERB:
        raise ValueError(f"unknown kind of stop: {kind!r}")
    # A failure of the notice never keeps the node from stopping the instance.
    try:
        return _begin_notice(token, kind, reason, grace_seconds)
    except Exception as e:
        log.LOGGER(f"Could not give a notice to {token} ({e}); it is stopped with no notice.")
        try:
            sc.clear_local_stopping(token)
        except Exception:
            pass
        return None


def _drop_hibernation(token: str) -> None:
    """Take off the mark of a hibernation that is not complete, so that the tick does not
    hibernate an instance that a stop asked for. Called under the lock of the instance."""
    mark = sc.get_local_stopping(token)
    if mark and mark["kind"] == HIBERNATE:
        sc.clear_local_stopping(token)


def _begin_notice(
    token: str, kind: str, reason: str, grace_seconds: Optional[int]
) -> Optional[float]:
    grace = notice.stop_grace_seconds() if grace_seconds is None else grace_seconds
    if not sc.internal_instance_exists(id=token):
        return None
    if grace <= 0:
        if kind == STOP:
            with instance_lock(token):
                _drop_hibernation(token)
        return None
    with instance_lock(token):
        stopping = sc.get_local_stopping(token)
        replaces = HIBERNATE if kind == STOP else None
        if stopping and stopping["kind"] != replaces:
            return stopping["until"]
        if not notice.has_device(token):
            if kind == STOP:
                _drop_hibernation(token)
            return None
        deadline = notice.grace_deadline(grace)
        if not sc.begin_local_stopping(token, deadline, kind, reason, replaces=replaces):
            return None
        delivered = notice.deliver(token, _VERB[kind], deadline)
    if delivered:
        log.LOGGER(
            f"Wrote {_VERB[kind]} to {token}: the node stops it at {int(deadline)} at the latest."
        )
    else:
        log.LOGGER(
            f"Could not write {_VERB[kind]} to {token}. Its service declared a notice, so the "
            f"node still waits until {int(deadline)} before it stops it."
        )
    return deadline


def wait_until(token: str, deadline: float) -> None:
    """Wait until ``deadline``, or until the VM ends, or until the instance is gone.

    Not called with a lock held. The instance is alive here, and the tick charges it.
    """
    while time.time() < deadline:
        if vm_has_ended(token) or not sc.internal_instance_exists(id=token):
            return
        time.sleep(min(POLL_SECONDS, max(0.0, deadline - time.time())))


def _is_alive(token: str) -> bool:
    """Whether ``token`` is an instance, local or delegated, that is not stopped."""
    return bool(sc.internal_instance_exists(id=token) or sc.get_delegated_token_by_id(id=token))


def _reason_of_the_stop(token: str) -> Optional[str]:
    """The reason on the row of a stop that is under way, or None."""
    mark = sc.get_local_stopping(token)
    return mark["reason"] if mark and mark["kind"] != HIBERNATE else None


def stop_with_notice(
    token: str,
    reason: str = dead_instances.OPERATOR_KILL,
) -> Optional[int]:
    """``stop_instance``, after a notice when the service has one. Returns the refund.

    It waits for the end of the notice, with no lock held. A delegated instance has no VM
    here, so it gets no notice here: the ``StopService`` call to its peer answers when the
    instance is stopped there, and ``stop_instance`` settles the row after that.

    A stop that is under way already (the activity window, another caller) keeps its
    reason: this call only waits for it and ends it.

    None if nothing was stopped: the instance is unknown, or it is not stopped.
    """
    was_alive = _is_alive(token)
    deadline = begin_notice(token, STOP, reason)
    reason = _reason_of_the_stop(token) or reason
    if deadline is not None:
        wait_until(token, deadline)
    refund = stop_instance(token=token, reason=reason)
    if refund is None and was_alive:
        # Another caller (the tick, a second stop) can end the stop first. The leftover
        # is then on the ledger. None here says that the instance is not stopped.
        return sc.get_stop_leftover(token)
    return refund


def request_stop(
    token: str,
    reason: str = dead_instances.FATHER_STOP,
) -> Optional[int]:
    """The stop that a father asks for through ``StopService``.

    It returns only when the instance is stopped: it waits for the end of the notice, when
    there is one, and returns the refund (None for a token that is not an instance here).
    It raises if the instance is not stopped: its VM did not stop (the tick tries again),
    the peer that runs it did not answer, or the settlement failed.
    """
    refund = stop_with_notice(token, reason)
    if refund is None and _is_alive(token):
        raise RuntimeError(f"The instance {token} is not stopped; it can still run.")
    return refund


def request_hibernation(token: str, reason: str = dead_instances.HIBERNATED) -> bool:
    """The hibernation that a father asks for. It never waits.

    A refusal (``HibernationRefused``) comes before any notice, as it does without one. A
    service that declared a notice gets it, and the instance is marked to hibernate at
    the limit: the tick ends it. With no notice it is hibernated at once. True if the
    instance is hibernated or marked.
    """
    if not sc.internal_instance_exists(id=token) or sc.is_local_instance_hibernated(id=token):
        return hibernation.hibernate_instance(token, reason=reason)
    hibernation.check_can_hibernate(token)
    if begin_notice(token, HIBERNATE, reason) is None:
        return hibernation.hibernate_instance(token, reason=reason)
    return True


def finish_stop(token: str, stopping: dict) -> None:
    """End the stop of a stopping instance, as its row says. Never raises.

    Called by the tick when the limit has passed or the VM ended. Safe if ``nodo kill``,
    which waits in its own process, ends it too: a stop on an instance that is dead does
    nothing.
    """
    try:
        if stopping["kind"] == HIBERNATE:
            with instance_lock(token):
                current = sc.get_local_stopping(token)
                if not current or current["kind"] != HIBERNATE:
                    # The hibernation is off the row since the caller read it (#977): a
                    # stop replaced it, or a stop with no notice took it off and has not
                    # stopped the instance yet.
                    return
                try:
                    hibernation.hibernate_instance(token, reason=stopping["reason"])
                    return
                except hibernation.VmNotStopped as e:
                    log.LOGGER(f"Instance {token} is not hibernated yet ({e}); the tick tries again.")
                    return
                except Exception as e:
                    # Refused, or any other failure (the VM ended in a state that the
                    # hibernation cannot save, a full disk). The row must not stay marked for
                    # the tick to try again at each pass, so the instance is stopped.
                    log.LOGGER(f"Instance {token} could not be hibernated ({e}); stopping it.")
                    stop_instance(token=token, reason=dead_instances.ACTIVITY_WINDOW)
                    return
        stop_instance(
            token=token,
            reason=stopping["reason"],
        )
    except Exception as e:
        log.LOGGER(f"Error ending the stop of {token}: {e}")


def finish_due_stops(now: Optional[float] = None) -> int:
    """End the stop of each instance whose notice is over. Returns how many it ended.

    An instance is over when its limit passed or its VM ended. Called on each tick. Never
    raises: it runs in
    the manager loop.
    """
    now = time.time() if now is None else now
    try:
        rows = sc.get_stopping_local_instances()
    except Exception as e:
        log.LOGGER(f"Error reading the instances that are stopping: {e}")
        return 0
    ended = 0
    for token, stopping in rows.items():
        if now >= stopping["until"] or vm_has_ended(token):
            finish_stop(token, stopping)
            ended += 1
    return ended
