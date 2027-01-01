"""Stop, hibernate or suspend an instance after a notice to its service (#645).

A service with the setting ``notice`` has a virtio console. Before the node stops its VM,
for any reason but its own request, it writes ``STOP <t>`` or ``HIBERNATE <t>`` there, and
waits until ``<t>`` or until the VM ends. Then it stops, hibernates or suspends the
instance as it did before. ``stop_instance``, ``hibernate_instance`` and
``suspend_instance`` are not changed: they stop at once. This module is the part before
them.

The stop has two phases:

1. ``begin_notice`` marks the row as stopping (``stopping_until``, the unix time of the
   end, and what to do then), and writes the line. It holds ``instance_lock`` only for
   this.
2. The end comes at ``stopping_until``, or when the VM ends before. A stop has a caller
   that waits for this, with no lock held, and then ends the stop: ``StopService``
   (``request_stop``), and ``nodo kill``, a start that failed or that nobody waits for,
   and the benchmark of the node (``stop_with_notice``). So the answer of a stop
   says that the instance is stopped (#980). ``nodo burnall`` writes all its notices, waits
   once, and then stops. ``request_hibernation`` and the callers in the tick (the activity
   window, an instance that cannot pay, the low-demand service) only mark the row and
   return (``gave_notice``). The maintenance tick (``finish_due_stops``) ends
   each stop that is due, also one with a caller that waits: the first of the two ends
   it, and the other reads the leftover from the ledger.

A stopping instance is not a lost instance. The row says it, so the tick does not score
``INSTANCE_LOST`` when the VM ends by itself, and it ends the stop instead
(``finish_stop``). The instance is alive and the tick charges it as it always does, so the
wait costs what it lasts, and the limit bounds it.

With ``instances.STOP_GRACE_SECONDS: 0`` the line has the present time, and the stop comes
at once (#972): the limit is over when ``begin_notice`` returns.

No notice for an instance that has no process: one that is suspended or hibernated
already, one whose VM ended (``process_lost``, ``guest_panic``, the janitor), and a stop that
is tried again because the VM did not stop. No notice for an instance that asks for its own
hibernation: it knows. They call ``stop_instance`` or ``hibernate_instance`` and never come
here.
"""

import time
from typing import Optional

from src.database.sql_connection import HIBERNATION_NOTICE, SUSPENSION_NOTICE, SQLConnection
from src.manager import hibernation
from src.manager.manager import stop_instance, suspend_instance
from src.utils import dead_instances, notice
from src.utils import logger as log
from src.utils.instance_lock import instance_lock
from src.virtualizers.microvm.maintain import vm_has_ended

sc = SQLConnection()

STOP = "stop"
#: A stop that gives what is left to nobody: a start that failed keeps its charge (#972).
STOP_UNCREDITED = "stop_uncredited"
HIBERNATE = HIBERNATION_NOTICE
#: The suspension of an instance that cannot pay (#972). Its line is ``HIBERNATE``, but it
#: ends in ``suspend_instance``: a top-up starts the instance again.
SUSPEND = SUSPENSION_NOTICE

#: How often a caller that waits looks at the VM.
POLL_SECONDS = 0.25

_VERB = {STOP: notice.STOP, STOP_UNCREDITED: notice.STOP,
         HIBERNATE: notice.HIBERNATE, SUSPEND: notice.HIBERNATE}

#: The kinds that keep the instance. A stop replaces them.
_KEEPS = (HIBERNATE, SUSPEND)
#: The kinds that each kind replaces while their notice is not over. A hibernation that the
#: father asks for replaces a suspension: a top-up must not start the instance.
_REPLACES = {STOP: _KEEPS, STOP_UNCREDITED: _KEEPS, HIBERNATE: (SUSPEND,), SUSPEND: ()}


def is_stopping(token: str) -> bool:
    """Whether the instance ``token`` has a notice that is not over."""
    try:
        return sc.get_local_stopping(token) is not None
    except Exception:
        return False


def is_stop_out(token: str) -> bool:
    """Whether the instance ``token`` is stopping. A hibernation or a suspension that is not
    complete does not count: a stop replaces it."""
    try:
        mark = sc.get_local_stopping(token)
        return mark is not None and mark["kind"] not in _KEEPS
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
    instance is not a local one that runs, its VM ended, or its VM has no console of the
    notice (its service declares none, or it started before this existed). With a wait of 0
    the line has the present time, and the limit that this returns is over. If a notice is
    already out, it returns the limit of that one. The exception (#977): a ``STOP`` replaces
    a hibernation or a suspension that is not complete, and a hibernation replaces a
    suspension. The service gets the new line with the whole wait, or, with no notice for a
    stop, the old mark goes and the caller stops at once. Nothing replaces a stop.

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


def gave_notice(token: str, kind: str, reason: str) -> bool:
    """``begin_notice`` for a caller that does not wait, such as the tick.

    True if a notice is out: the caller does nothing more, and the tick ends the stop. With
    a limit that is over already (a wait of 0) it ends here. False if there is no notice:
    the caller stops, hibernates or suspends the instance at once, as it does without one.
    """
    deadline = begin_notice(token, kind, reason)
    if deadline is None:
        return False
    if deadline <= time.time():
        mark = sc.get_local_stopping(token)
        if mark:
            finish_stop(token, mark)
    return True


def _drop_kept(token: str) -> None:
    """Take off the mark of a hibernation or a suspension that is not complete, so that the
    tick does not do it to an instance that a stop asked for. Called under the lock of the
    instance."""
    mark = sc.get_local_stopping(token)
    if mark and mark["kind"] in _KEEPS:
        sc.clear_local_stopping(token)


def _begin_notice(
    token: str, kind: str, reason: str, grace_seconds: Optional[int]
) -> Optional[float]:
    grace = notice.stop_grace_seconds() if grace_seconds is None else grace_seconds
    if not sc.internal_instance_exists(id=token):
        return None
    with instance_lock(token):
        stopping = sc.get_local_stopping(token)
        replaces = _REPLACES[kind]
        if stopping and stopping["kind"] not in replaces:
            if kind == STOP_UNCREDITED and stopping["kind"] == STOP:
                # The first notice stays, but the charge of a failed start is not given back.
                sc.begin_local_stopping(
                    token, stopping["until"], kind, stopping["reason"], replaces=(STOP,))
            return stopping["until"]
        if not notice.has_device(token) or vm_has_ended(token):
            if kind in (STOP, STOP_UNCREDITED):
                _drop_kept(token)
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


def _stop_under_way(token: str) -> Optional[dict]:
    """The mark of a stop that is under way, or None."""
    mark = sc.get_local_stopping(token)
    return mark if mark and mark["kind"] not in _KEEPS else None


def credits_nobody(token: str) -> bool:
    """Whether the stop of ``token`` that is under way is one of a failed start, which gives
    what is left to nobody (``STOP_UNCREDITED``). Never raises: it does not keep a stop
    from its end."""
    try:
        mark = _stop_under_way(token)
    except Exception:
        return False
    return bool(mark) and mark["kind"] == STOP_UNCREDITED


def _stop_now(token: str, reason: str, credit: bool) -> Optional[int]:
    if credit:
        return stop_instance(token=token, reason=reason)
    return stop_instance(token=token, reason=reason, credit=False)


def stop_with_notice(
    token: str,
    reason: str = dead_instances.OPERATOR_KILL,
    credit: bool = True,
) -> Optional[int]:
    """``stop_instance``, after a notice when the service has one. Returns the refund.

    It waits for the end of the notice, with no lock held. A delegated instance has no VM
    here, so it gets no notice here: the ``StopService`` call to its peer answers when the
    instance is stopped there, and ``stop_instance`` settles the row after that.

    A stop that is under way already (the activity window, another caller) keeps its
    reason: this call only waits for it and ends it. With ``credit=False`` what is left goes
    to nobody, also when the tick ends the stop.

    None if nothing was stopped: the instance is unknown, or it is not stopped.
    """
    was_alive = _is_alive(token)
    deadline = begin_notice(token, STOP if credit else STOP_UNCREDITED, reason)
    under_way = _stop_under_way(token)
    if under_way:
        reason = under_way["reason"]
        credit = credit and under_way["kind"] != STOP_UNCREDITED
    if deadline is not None:
        wait_until(token, deadline)
    refund = _stop_now(token, reason, credit)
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
    instance is hibernated or marked. False if it is not there any more: with a wait of 0,
    a hibernation that fails stops it here.
    """
    if not sc.internal_instance_exists(id=token) or sc.is_local_instance_hibernated(id=token):
        return hibernation.hibernate_instance(token, reason=reason)
    hibernation.check_can_hibernate(token)
    if not gave_notice(token, HIBERNATE, reason):
        return hibernation.hibernate_instance(token, reason=reason)
    return sc.internal_instance_exists(id=token)


def _finish_hibernation(token: str) -> None:
    """End a hibernation whose notice is over. One that fails becomes a stop."""
    with instance_lock(token):
        current = sc.get_local_stopping(token)
        if not current or current["kind"] != HIBERNATE:
            # The hibernation is off the row since the caller read it (#977): a stop
            # replaced it, or a stop with no notice took it off and has not stopped the
            # instance yet.
            return
        try:
            hibernation.hibernate_instance(token, reason=current["reason"])
            return
        except hibernation.VmNotStopped as e:
            log.LOGGER(f"Instance {token} is not hibernated yet ({e}); the tick tries again.")
            return
        except Exception as e:
            # Refused, or any other failure (the VM ended in a state that the hibernation
            # cannot save, a full disk). The row must not stay marked for the tick to try
            # again at each pass, so the instance is stopped. Its service heard HIBERNATE:
            # it gets a STOP too, if it still runs (#972).
            log.LOGGER(f"Instance {token} could not be hibernated ({e}); stopping it.")
        # The reason `activity_window` says that the node closed (#344), so a hibernation
        # that the father asked for has its own.
        reason = (dead_instances.ACTIVITY_WINDOW
                  if current["reason"] == dead_instances.HIBERNATED_BY_WINDOW
                  else dead_instances.HIBERNATION_FAILED)
        if not gave_notice(token, STOP, reason):
            stop_instance(token=token, reason=reason)


def _finish_suspension(token: str) -> None:
    """End the suspension of an instance that could not pay, when its notice is over (#972).

    If the VM does not stop, the mark stays and the tick tries again. A top-up that came
    during the notice does not cancel it: the service heard the line. The next pass of the
    tick starts the instance again.
    """
    with instance_lock(token):
        current = sc.get_local_stopping(token)
        if not current or current["kind"] != SUSPEND:
            return  # A stop or a hibernation replaced it since the caller read it.
        father_id = sc.get_internal_father_id(id=token)
        if not suspend_instance(token=token, reason=current["reason"]):
            if sc.is_local_instance_suspended(id=token):
                sc.clear_local_stopping(token)
            else:
                log.LOGGER(f"Instance {token} is not suspended yet; the tick tries again.")
            return
    # Not under the lock: this can stop other instances of the father.
    from src.manager.maintain import enforce_suspension_caps
    enforce_suspension_caps(father_id)


def finish_stop(token: str, stopping: dict) -> None:
    """End the stop of a stopping instance, as its row says. Never raises.

    Called by the tick when the limit has passed or the VM ended. Safe if ``nodo kill``,
    which waits in its own process, ends it too: a stop on an instance that is dead does
    nothing.
    """
    try:
        if stopping["kind"] == HIBERNATE:
            _finish_hibernation(token)
        elif stopping["kind"] == SUSPEND:
            _finish_suspension(token)
        else:
            _stop_now(token, stopping["reason"],
                      stopping["kind"] != STOP_UNCREDITED and not credits_nobody(token))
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
