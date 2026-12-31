"""Hibernate an instance by setting its CPU or RAM to 0, wake it by giving both back (issue #498).

A hibernated instance is a suspended one (issue #594) with a reason of its own: its VM
is stopped and its disk, row, address and account are kept. What sets it apart is that
nothing but a resize brings it back -- a top-up does not revive it and no grace period
ends it -- and that it is charged for its disk, which is all it holds.

Only the field ``hibernated`` of ``ModifyServiceSystemResources`` hibernates or wakes an
instance. The row of a hibernated instance holds 0 for its CPU and RAM, and keeps the
values that it had as its saved resources. A request that does not wake it changes the
saved resources (``save_resources``), and it wakes with them (#1001).
"""
from __future__ import annotations

import time
from typing import Optional

from protos import celaut_pb2
from protos import registry_pb2
from src.database.sql_connection import HIBERNATION_NOTICE, SQLConnection
from src.manager.manager import _revive_locked, get_sysresources
from src.manager.modify_resources import modify_sysreq
from src.utils import activity_window, dead_instances, descriptor_file, quantities, terms
from src.utils import logger as log
from src.utils.instance_lock import instance_lock
from src.utils.utils import read_service_outline
from src.virtualizers.interface import kill, revivable

sc = SQLConnection()

RESIZE = "resize"
HIBERNATE = "hibernate"
WAKE = "wake"
STAY = "stay"

# The resources that a hibernated instance keeps to wake with.
_WAKE_FIELDS = ("mem_limit", "cpu_period", "cpu_quota")


class HibernationRefused(Exception):
    """The instance cannot be hibernated, and the message says why."""


class VmNotStopped(HibernationRefused):
    """The VM did not stop. The instance can still be hibernated later."""


def plan(token: str, sysreq: registry_pb2.Sysresources,
         hibernated: Optional[bool] = None) -> str:
    """What a ``ModifyServiceSystemResources`` request means for the instance ``token``.

    Only the field ``hibernated`` of the request changes the state (the contract: a
    value of a resource never hibernates or wakes the instance). ``HIBERNATE`` for a
    running instance that asks for ``hibernated = true``, ``WAKE`` for a hibernated one
    that asks for ``hibernated = false``, ``STAY`` for a hibernated one that does not
    ask to wake (the resources are the ones that it gets when it wakes), and
    ``RESIZE`` for a running one that does not ask to hibernate.
    """
    asleep = sc.is_local_instance_hibernated(id=token)
    if hibernated is True:
        return STAY if asleep else HIBERNATE
    if asleep:
        return WAKE if hibernated is False else STAY
    return RESIZE


def check_can_hibernate(token: str) -> None:
    """Raise `HibernationRefused` unless ``token`` can be stopped now and started again.

    Asked before the caller is answered, so a refusal reaches it instead of a reply that
    promised a hibernation. It needs the disk and launch spec a revive reproduces. An
    instance with a shared filesystem can hibernate (issue #690): its share stays while it
    sleeps, and the owner of the instance pays for it.
    """
    if sc.is_local_instance_hibernated(id=token):
        return
    stopping = sc.get_local_stopping(token)
    if stopping and stopping["kind"] != HIBERNATION_NOTICE:
        raise HibernationRefused("This instance is stopping, so it cannot be hibernated.")
    if not revivable(token):
        raise HibernationRefused(
            "This instance cannot be started again from its own disk, so it cannot be hibernated."
        )


def hibernate_instance(token: str, reason: str = dead_instances.HIBERNATED) -> bool:
    """Stop the VM of ``token`` and keep its disk, with its row zeroed to what it keeps.

    The VM goes first and the row is marked after, as in `suspend_instance`: a failure in
    between leaves a live row at its old price, which is charged in full and tried again by
    the next request. True if the instance is hibernated when this returns.

    ``reason`` is `hibernated` when a client asked for it. The activity window passes
    `hibernated_by_window` (issue #344): the row then keeps the CPU and RAM it had, and
    `wake_window_instances` gives them back at the next opening.
    """
    with instance_lock(token):
        if not sc.internal_instance_exists(id=token):
            return False
        if sc.is_local_instance_hibernated(id=token):
            return True
        check_can_hibernate(token)
        log.LOGGER(f"Hibernate instance {token}: keeping its disk.")
        if not kill(vmachine_id=token, archive=False, keep_disk=True):
            raise VmNotStopped("The node could not stop the VM, so it is not hibernated.")
        sc.hibernate_local_instance(token, reason=reason)
        return True


def check_shares_for_wake(token: str) -> None:
    """Raise `HibernationRefused` if ``token`` is a guest whose share ended while it was
    hibernated (issue #690, promise ``share-lifetime``): the node does not make the share
    again, so the instance cannot wake. It stays hibernated, and its client can stop it."""
    from src.virtualizers.microvm.shares import ended_shares

    try:
        ended = ended_shares(token)
    except Exception as e:
        log.LOGGER(f"Could not read the shares of {token}: {e}")
        return
    if ended:
        raise HibernationRefused(
            "The share that this instance mounts ended with its exporter, so it cannot wake. "
            "It stays hibernated."
        )


def _service_id_of(token: str) -> str:
    try:
        return sc.get_service_id_by_container_id(token) or ""
    except Exception:
        return ""


def _check_at_most(token: str, sysreq: registry_pb2.Sysresources) -> None:
    """Raise `HibernationRefused` if ``sysreq`` asks for more than the ``at_most`` of the
    service of ``token``. A resource that the ``at_most`` does not have has no limit."""
    outline = read_service_outline(service_hash=_service_id_of(token))
    if outline is None:
        raise HibernationRefused(
            "The node cannot read the service of this instance, so it cannot check the "
            "resources against its at_most.")
    at_most = quantities.at_most_of(
        outline.container.resources, descriptor_file.bibliography_of(outline))
    if sysreq.HasField("mem_limit") and at_most.HasField("mem_limit") \
            and sysreq.mem_limit > at_most.mem_limit:
        raise HibernationRefused(
            f"The memory of the request, {sysreq.mem_limit} bytes, is more than the at_most "
            f"of the service, {at_most.mem_limit} bytes.")
    asked, limit = quantities.cpu_millis(sysreq), quantities.cpu_millis(at_most)
    if asked is not None and limit is not None and asked > limit:
        raise HibernationRefused(
            f"The CPU of the request, {asked} thousandths of a core, is more than the "
            f"at_most of the service, {limit}.")


def save_resources(token: str, sysreq: registry_pb2.Sysresources) -> None:
    """Keep the CPU and RAM of ``sysreq`` as the ones that the hibernated instance
    ``token`` gets when it wakes (#1001). A resource that is not in ``sysreq`` does not
    change, and the instance stays hibernated for the same reason.

    Raises `HibernationRefused`, before any change, for a value of 0 and for one above the
    ``at_most`` of the service. If the host has room for them is asked at the wake.
    """
    fields = {field: int(getattr(sysreq, field)) for field in _WAKE_FIELDS
              if sysreq.HasField(field)}
    if not fields:
        return
    if not all(fields.values()):
        raise HibernationRefused("An instance cannot wake with no CPU or no memory.")
    _check_at_most(token, sysreq)
    with instance_lock(token):
        if not sc.save_hibernated_resources(token, **fields):
            raise HibernationRefused("The instance is not hibernated now.")
    log.LOGGER(f"Instance {token} stays hibernated; it wakes with {fields}.")


def _resources_to_wake(token: str, sysreq: registry_pb2.Sysresources) -> registry_pb2.Sysresources:
    """The resources that ``token`` wakes with: the ones of ``sysreq``, and the saved value
    for each one that it does not have (#1001)."""
    saved = sc.get_saved_resources(token) or {}
    wanted = registry_pb2.Sysresources()
    for field in _WAKE_FIELDS:
        value = getattr(sysreq, field) if sysreq.HasField(field) else saved.get(field)
        if value is not None:
            setattr(wanted, field, int(value))
    if not wanted.mem_limit or not wanted.cpu_quota:
        raise HibernationRefused(
            "The request and the node have no CPU or no memory for this instance, so it "
            "cannot wake. It stays hibernated.")
    return wanted


def wake_instance(token: str, sysreq: registry_pb2.Sysresources) -> bool:
    """Start a hibernated instance again on its own disk, with the resources of ``sysreq``.
    One that ``sysreq`` does not have is the saved one.

    Raises `HibernationRefused`, before any change, for an instance that did not pay its
    disk (#1001), for a guest whose share ended, and on a host where no instance can start
    because of firewalld (#941).

    The same admission as any growth (the service pool and the host limits, in
    `modify_sysreq`) and as a revive. If any of it fails the row is zeroed again and the
    instance stays hibernated, so the caller can be refunded. True if it is running.
    """
    with instance_lock(token):
        if not sc.is_local_instance_hibernated(id=token):
            return False
        check_shares_for_wake(token)
        from src.virtualizers.microvm.network import firewalld_refusal

        reason = firewalld_refusal()
        if reason:
            raise HibernationRefused(reason)
        if sc.is_local_instance_hibernated_unpaid(id=token):
            raise HibernationRefused(
                "This instance has no balance to pay for its disk, so it cannot wake. Add "
                "balance to it: it can wake after the node charges its disk again.")
        wanted = _resources_to_wake(token, sysreq)
        if not modify_sysreq(id=token, sys_req=wanted):
            return False
        try:
            if _revive_locked(token):
                return True
        except Exception as e:
            log.LOGGER(f"Could not wake {token}: {e}")
        _zero_row(token)
        return False


def wake_saved_instance(token: str) -> bool:
    """Wake the hibernated instance ``token`` with the resources that it had (#669).

    For a request or the activity window. False if the instance is not hibernated, if it has
    no saved resources (a row hibernated before they were saved), or if the wake failed:
    then it stays hibernated. An instance hibernated for no balance is not woken here.
    """
    saved = sc.get_saved_resources(token)
    if saved is None:
        log.LOGGER(f"Instance {token} has no saved resources to wake it; it stays hibernated.")
        return False
    try:
        return wake_instance(token, registry_pb2.Sysresources(**{
            field: int(value) for field, value in saved.items() if value is not None}))
    except HibernationRefused as e:
        log.LOGGER(f"Instance {token} stays hibernated: {e}")
        return False


def wake_window_instances(now: Optional[float] = None) -> int:
    """Wake every instance that the activity window hibernated (issue #344) and that is
    not closed at ``now`` (:func:`is_closed`), with the resources it held when it went
    down. Returns how many are running again.

    Called on each tick. One that cannot be woken (the service
    pool or the host limits have no room for it) stays hibernated and is tried again on
    the next tick; one that a client hibernated (`hibernated`) is not in this list and is
    never touched. Never raises: this runs in the manager loop.
    """
    woken = 0
    try:
        rows = sc.get_window_hibernated_instances()
    except Exception as e:
        log.LOGGER(f"Error reading the instances hibernated by the activity window: {e}")
        return 0
    now = time.time() if now is None else now
    for row in rows:
        token = row["id"]
        if is_closed(row.get("launch_schedule"), now):
            continue
        try:
            if wake_saved_instance(token):
                woken += 1
                log.LOGGER(f"Instance {token} is running again: the activity window opened.")
            else:
                log.LOGGER(f"Instance {token} could not be woken yet; it stays hibernated.")
        except Exception as e:
            log.LOGGER(f"Error waking {token} at opening time: {e}")
    return woken


def is_closed(schedule: Optional[str], now: float) -> bool:
    """Whether an instance whose row keeps ``schedule`` (``launch_schedule``) is closed
    at ``now``. With no schedule it is never closed.

    With ``activity_window.FORCE_ACTUAL_ON_CLOSE_POLICY`` true the row does not count: the
    current ``activity_window`` says it."""
    if activity_window.force_actual_on_close_policy():
        return not activity_window.is_open()
    return not terms.is_open_at(terms.parse_spans(schedule), now)


def closed_reason(token: str) -> Optional[str]:
    """Why ``token`` cannot grow or wake now (condition ``closed-growth``), or None when
    it can."""
    schedule = sc.get_local_schedule(token)
    if not is_closed(schedule, time.time()):
        return None
    if activity_window.force_actual_on_close_policy():
        return activity_window.closed_reason()
    return terms.closed_reason(terms.parse_spans(schedule))


def is_growth(token: str, sysreq: registry_pb2.Sysresources) -> bool:
    """Whether ``sysreq`` asks ``token`` for more of any resource than its row holds.

    A closed node refuses this (issue #344), or an instance could take more of a machine
    that is not taking work. A field the request does not set keeps the row's value, so
    it is never growth.
    """
    row = sc.get_sys_req(id=token)
    return any(
        sysreq.HasField(field) and getattr(sysreq, field) > int(row[field] or 0)
        for field in ("mem_limit", "disk_space", "cpu_period", "cpu_quota")
    )


def _zero_row(token: str) -> None:
    sc.update_sys_req(id=token, mem_limit=0, cpu_period=0, cpu_quota=0)


def hibernated_view(token: str) -> celaut_pb2.InstanceState:
    """The answer to the request that hibernates ``token``, given before it is stopped."""
    state = get_sysresources(id=token)
    state.hibernated = True
    return state
