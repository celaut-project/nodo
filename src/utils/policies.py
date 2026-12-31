"""Policies: the settings of a service, identified by their ``formal`` bytes (#670).

A setting of a service (a shared directory, a read-only root filesystem) is a
``celaut.Policy``: ``tags`` and ``prose`` for a reader, a ``formal`` that defines the
setting, and a ``value``. Two policies are the same setting only if their ``formal``
fields have the same bytes. ``tags`` and ``prose`` never decide: two authors can use one
tag for two meanings, and for a restriction a different meaning can open what the
author closed.

This module is the one reader of policies. The packer and the node both use it, so the
packer cannot write what a node refuses. The rules, all fail-closed:

* a policy with an empty ``formal`` is invalid (old data in the field number of the old
  ``xattrs`` is read as such a policy, so a service packed in the old form is refused);
* a policy whose ``formal`` the node does not know is refused, and so is a known one
  with a ``value`` that is not valid for it, or in a place where it is not defined;
* in one list two policies do not have the same ``formal``. A sender sorts the list by
  ``formal``; the order does not change the meaning, so a reader does not require it.

The ``formal`` bytes of each setting are in this file and in ``contract/descriptors/policies/``. A test
pins them to each other. A published ``formal`` never changes: a new meaning is a new
``formal``, therefore a new setting.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Callable, Dict, FrozenSet, Iterable, List, Optional, Tuple

from protos import celaut_pb2 as celaut
from src.identity.node_identity import (
    ComponentFormalError,
    component_formal,
    parse_component_formal,
)
from src.utils import descriptor_file
from src.utils.formal_parts import parts_of

# Places where a policy can be.
PLACE_ENTRY_DIRECTORY = "filesystem.directory"  # a directory entry of a filesystem
PLACE_ENTRY_FILE = "filesystem.file"            # a file, a link or a device entry
PLACE_ROOT = "filesystem.root"                  # the filesystem that Container.filesystem holds
PLACE_NESTED = "filesystem.nested"              # the filesystem of a subdirectory
PLACE_INIT = "init"                             # Container.Init
PLACE_API_SLOT = "api.slot"                     # Service.Api.Slot (#669)
PLACE_TUNNEL_REQUEST = "tunnel_request"         # TunnelRequest.policies
PLACE_RECURSION_GUARD = "recursion_guard"       # RecursionGuard.policies
PLACE_STATEMENT_REQUEST = "balance_statement_request"  # BalanceStatementRequest.policies

SHARE = "share"
READ_MODE = "read_mode"
ENTRY_METADATA = "entry_metadata"
ACCESS = "access"
TUNNEL_AUTH = "tunnel_auth"
WAKE = "wake"
RECEIPTS = "receipts"
REMAINING_HOPS = "remaining-hops"
NOTICE = "notice"
CONFIG_FILE = "config-file"

_SETTING_FILES = {
    SHARE: "policies/filesystem_entry/share.descriptor",
    READ_MODE: "policies/filesystem_root/read_mode.descriptor",
    ENTRY_METADATA: "policies/filesystem_root/entry_metadata.descriptor",
    ACCESS: "policies/api_slot/access.descriptor",
    TUNNEL_AUTH: "policies/api_slot/tunnel_auth.descriptor",
    WAKE: "policies/api_slot/wake.descriptor",
    RECEIPTS: "policies/tunnel_request/receipts.descriptor",
    REMAINING_HOPS: "policies/tunnel_request/remaining-hops.descriptor",
    NOTICE: "policies/container_init/notice.descriptor",
    CONFIG_FILE: "policies/container_init/config-file.descriptor",
}


def _setting_file(name: str):
    return descriptor_file.read(os.path.join(descriptor_file.ROOT, _SETTING_FILES[name]))


SHARE_FORMAL: bytes = _setting_file(SHARE).formal
READ_MODE_FORMAL: bytes = _setting_file(READ_MODE).formal
ENTRY_METADATA_FORMAL: bytes = _setting_file(ENTRY_METADATA).formal
ACCESS_FORMAL: bytes = _setting_file(ACCESS).formal
TUNNEL_AUTH_FORMAL: bytes = _setting_file(TUNNEL_AUTH).formal
WAKE_FORMAL: bytes = _setting_file(WAKE).formal
RECEIPTS_FORMAL: bytes = _setting_file(RECEIPTS).formal
REMAINING_HOPS_FORMAL: bytes = _setting_file(REMAINING_HOPS).formal
NOTICE_FORMAL: bytes = _setting_file(NOTICE).formal
CONFIG_FILE_FORMAL: bytes = _setting_file(CONFIG_FILE).formal

# The keys that `entry_metadata` defines for `ItemBranch.xattrs`, from its formal.
_entry_keys = descriptor_file.formal_value(ENTRY_METADATA_FORMAL, "keys")
ENTRY_METADATA_KEYS = tuple(k.strip() for k in _entry_keys.split(",") if k.strip())

# Values of the settings of a slot (#669).
ACCESS_DIRECT = "direct"
ACCESS_TUNNEL = "tunnel"
ACCESS_ANY = "any"
ACCESS_SLOT_VALUES = (ACCESS_ANY, ACCESS_DIRECT, ACCESS_TUNNEL)
TUNNEL_AUTH_TOKEN = "token"
TUNNEL_AUTH_ADDRESS = "address"
TUNNEL_AUTH_VALUES = (TUNNEL_AUTH_ADDRESS, TUNNEL_AUTH_TOKEN)
WAKE_NEVER = "never"
WAKE_ON_TUNNEL = "on_tunnel"
WAKE_VALUES = (WAKE_NEVER, WAKE_ON_TUNNEL)

# Keys of the value of a `share` policy.
ROLE_SHARED = "shared"
ROLE_GUEST = "guest"
ROLE_NETWORK = "network"
ROLES = (ROLE_GUEST, ROLE_NETWORK, ROLE_SHARED)
ACCESS_RO = "ro"
ACCESS_RW = "rw"
ACCESS_VALUES = (ACCESS_RO, ACCESS_RW)
SHARE_KEYS = frozenset({"access", "env", "network", "role", "size", "tag"})

READ_MODE_RW = "rw"
READ_MODE_RO = "ro"
READ_MODES = (READ_MODE_RW, READ_MODE_RO)

# A tag is matched literally, so what it may contain is pinned down: the match is
# case-sensitive, and the charset excludes anything that could make two tags look alike
# (no whitespace, no control characters, no separators). An env var name is a POSIX one.
TAG_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._@:+-]*$")
ENV_NAME_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
# The key ``network`` of a ``share`` is a position in ``Service.network``: base 10, no sign,
# no leading zero (``policies/filesystem_entry/share``). Nine digits at most: a service has
# no such number of networks, and a longer text is refused here, not read as a number.
POSITION_PATTERN = re.compile(r"(?:0|[1-9][0-9]{0,8})")
# The key ``size`` of a ``share``: bytes, larger than 0. 18 digits fit in an int64.
SIZE_PATTERN = re.compile(r"[1-9][0-9]{0,17}")


class PolicyError(ValueError):
    """A policy that a node does not accept. The message names it and its place."""


def describe(policy: celaut.Policy, bibliography=None) -> str:
    """How an error names a policy: by the label of its descriptor
    (``descriptor_file.label``), or by saying that it has none."""
    shown = descriptor_file.label(policy.descriptor, bibliography)
    return "policy " + (repr(shown) if shown else "(no name)")


def _text(value: bytes, what: str) -> str:
    try:
        return bytes(value).decode("utf-8")
    except UnicodeDecodeError:
        raise ValueError(f"{what} is not UTF-8") from None


def parse_share_value(value: bytes) -> Dict[str, str]:
    """The value of a ``share`` policy as ``{key: value}``, or ``ValueError``.

    ``key=value`` lines, sorted by key, UTF-8, joined by a newline, with no empty and
    no repeated key. ``role`` is required. ``network`` is only valid with
    ``role=network``. Another key makes the value not valid.
    """
    try:
        pairs = parse_component_formal(value)
    except ComponentFormalError as e:
        raise ValueError(str(e)) from None
    if component_formal(pairs) != bytes(value):
        raise ValueError(
            "the value is not in canonical form: 'key=value' lines sorted by key, "
            "joined by a newline, with nothing else"
        )
    unknown = sorted(set(pairs) - SHARE_KEYS)
    if unknown:
        raise ValueError(f"unknown key(s) {unknown}; the keys are {sorted(SHARE_KEYS)}")
    role = pairs.get("role")
    if role is None:
        raise ValueError("'role' is required")
    if role not in ROLES:
        raise ValueError(f"'role' must be one of {list(ROLES)}, got {role!r}")
    if "network" in pairs and role != ROLE_NETWORK:
        raise ValueError(f"'network' is only valid with role={ROLE_NETWORK}, got role={role}")
    if role == ROLE_NETWORK and not pairs.get("network"):
        raise ValueError(
            f"role={ROLE_NETWORK} requires 'network': the position of the network in "
            f"Service.network")
    if role == ROLE_SHARED and "size" not in pairs:
        raise ValueError(f"role={ROLE_SHARED} requires 'size': the bytes of the share")
    if role == ROLE_GUEST and "size" in pairs:
        raise ValueError(f"'size' is not valid with role={ROLE_GUEST}: its exporter gives it")
    if "size" in pairs and not SIZE_PATTERN.fullmatch(pairs["size"]):
        raise ValueError(
            f"'size' is {pairs['size']!r}, which is not a number of bytes: a base 10 integer "
            f"larger than 0, with no sign and no leading zero")
    if "access" in pairs and pairs["access"] not in ACCESS_VALUES:
        raise ValueError(f"'access' must be one of {list(ACCESS_VALUES)}, got {pairs['access']!r}")
    for key, pattern in (("tag", TAG_PATTERN), ("env", ENV_NAME_PATTERN)):
        if key in pairs and not pattern.match(pairs[key]):
            raise ValueError(f"'{key}' is {pairs[key]!r}, which does not match {pattern.pattern}")
    if "network" in pairs and not POSITION_PATTERN.fullmatch(pairs["network"]):
        raise ValueError(
            f"'network' is {pairs['network']!r}, which is not a position: a base 10 integer "
            f"with no sign and no leading zero")
    return pairs


def parse_read_mode_value(value: bytes) -> str:
    """The value of a ``read_mode`` policy: ``"ro"`` or ``"rw"``, or ``ValueError``."""
    text = _text(value, "the value")
    if text not in READ_MODES:
        raise ValueError(f"expected one of {list(READ_MODES)}, got {text!r}")
    return text


def parse_entry_metadata_value(value: bytes) -> bytes:
    """The value of an ``entry_metadata`` policy: empty, or ``ValueError``.

    The setting is a declaration that the tree carries the metadata keys, so it has
    nothing to say in its value. Any content is refused now, because a value that a
    node ignores today would mean something else the day a node reads it.
    """
    if bytes(value):
        raise ValueError("expected an empty value")
    return b""


def _word_parser(values):
    def parse(value: bytes) -> str:
        text = _text(value, "the value")
        if text not in values:
            raise ValueError(f"expected one of {list(values)}, got {text!r}")
        return text
    return parse


def parse_empty_value(value: bytes) -> bool:
    """A setting with no value (``value=empty``): its presence is the setting."""
    if bytes(value):
        raise ValueError("expected an empty value")
    return True


def parse_path_value(value: bytes) -> str:
    """``config-file``: a path, as UTF-8 text: ``/`` and then one or more names separated by
    ``/``. A name is one or more bytes that are not ``/`` and not the byte 0, and it is
    not ``.`` or ``..``."""
    text = _text(value, "the value")
    if not text.startswith("/"):
        raise ValueError(f"expected a path that starts with '/', got {text!r}")
    for name in text[1:].split("/"):
        if not name or name in (".", "..") or "\x00" in name:
            raise ValueError(f"expected names separated by '/', got {text!r}")
    return text


def parse_hops_value(value: bytes) -> int:
    """``remaining-hops``: a number of nodes, at most 10 digits 0 to 9 in base 10, no zero at
    the start unless the number is 0."""
    text = _text(value, "the value")
    if (not text or len(text) > 10 or not (text.isascii() and text.isdigit())
            or (len(text) > 1 and text[0] == "0")):
        raise ValueError(f"expected a number in base 10, got {text!r}")
    return int(text)


def parse_seconds_value(value: bytes) -> int:
    """``notice``: a number of seconds, digits 0 to 9 in base 10, no zero at the start
    unless the number is 0."""
    text = _text(value, "the value")
    if (not text or not (text.isascii() and text.isdigit())
            or (len(text) > 1 and text[0] == "0")):
        raise ValueError(f"expected a number of seconds in base 10, got {text!r}")
    return int(text)


@dataclass(frozen=True)
class Setting:
    name: str
    formal: bytes
    places: FrozenSet[str]
    parse: Callable[[bytes], object]
    # The values that a word setting accepts, and the one that applies when a slot does
    # not set it. ``nodo offer`` reports them; both stay empty for a setting that is not a word.
    values: Tuple[str, ...] = ()
    default: Optional[str] = None


_SETTINGS: Dict[bytes, Setting] = {
    s.formal: s
    for s in (
        Setting(SHARE, SHARE_FORMAL, frozenset({PLACE_ENTRY_DIRECTORY}), parse_share_value),
        Setting(READ_MODE, READ_MODE_FORMAL, frozenset({PLACE_ROOT}), parse_read_mode_value),
        Setting(ENTRY_METADATA, ENTRY_METADATA_FORMAL, frozenset({PLACE_ROOT}),
                parse_entry_metadata_value),
        Setting(ACCESS, ACCESS_FORMAL, frozenset({PLACE_API_SLOT}), _word_parser(ACCESS_SLOT_VALUES),
                values=tuple(ACCESS_SLOT_VALUES), default=ACCESS_ANY),
        Setting(TUNNEL_AUTH, TUNNEL_AUTH_FORMAL, frozenset({PLACE_API_SLOT}),
                _word_parser(TUNNEL_AUTH_VALUES),
                values=tuple(TUNNEL_AUTH_VALUES), default=TUNNEL_AUTH_TOKEN),
        Setting(WAKE, WAKE_FORMAL, frozenset({PLACE_API_SLOT}), _word_parser(WAKE_VALUES),
                values=tuple(WAKE_VALUES), default=WAKE_NEVER),
        Setting(RECEIPTS, RECEIPTS_FORMAL, frozenset({PLACE_TUNNEL_REQUEST}), parse_empty_value),
        # One formal at three places: policies/{tunnel_request,recursion_guard,
        # balance_statement_request}/remaining-hops have the same bytes.
        Setting(REMAINING_HOPS, REMAINING_HOPS_FORMAL,
                frozenset({PLACE_TUNNEL_REQUEST, PLACE_RECURSION_GUARD, PLACE_STATEMENT_REQUEST}),
                parse_hops_value),
        Setting(NOTICE, NOTICE_FORMAL, frozenset({PLACE_INIT}), parse_seconds_value),
        Setting(CONFIG_FILE, CONFIG_FILE_FORMAL, frozenset({PLACE_INIT}), parse_path_value),
    )
}


def known_settings() -> List[Setting]:
    return sorted(_SETTINGS.values(), key=lambda s: s.formal)


_BY_HASH: Dict[str, Setting] = {}


def _setting_by_hash() -> Dict[str, Setting]:
    """The known settings by the local hash of their descriptor (catalog form). The hash
    is an index of this node. The identity of a setting is the structure of its formal."""
    if not _BY_HASH:
        for setting in _SETTINGS.values():
            message = descriptor_file.as_message(_setting_file(setting.name))
            _BY_HASH[descriptor_file.local_hash(message)] = setting
    return _BY_HASH


def _local_hash(descriptor, bibliography) -> str:
    """The local hash of ``descriptor``. ``bibliography`` is the one of the artifact that
    holds it, or ``None`` for catalog form. A bibliography that breaks a rule is a
    :class:`PolicyError`."""
    try:
        return descriptor_file.local_hash(descriptor, bibliography)
    except ValueError as e:
        raise PolicyError(f"a policy has a formal that cannot be read: {e}") from None


def is_setting(policy: celaut.Policy, name: str, bibliography=None) -> bool:
    """True if the formal of ``policy`` is equal, by structure, to the formal of the setting
    ``name``. ``bibliography`` is as in :func:`check_list`."""
    try:
        found = _setting_by_hash().get(_local_hash(policy.descriptor, bibliography))
    except PolicyError:
        return False
    return found is not None and found.name == name


def check_list(
    policies: Iterable[celaut.Policy],
    place: str,
    where: str,
    bibliography,
) -> Dict[str, object]:
    """Validate one ``policies`` list and return ``{setting name: parsed value}``.

    ``where`` names the place in the service for the error (``"directory '/data'"``).
    ``bibliography`` is the bibliography of the artifact that holds the policies. ``None``
    says that they are in catalog form (policies that this node built). It has no default:
    a caller that forgets it would read the references as indexes of the files of this node.
    Raises :class:`PolicyError` for an empty ``formal``, a repeated one (equal by
    structure), one that is not known, a known one in the wrong ``place``, and a value that
    is not valid.
    """
    out: Dict[str, object] = {}
    seen = set()
    for policy in policies:
        if not len(parts_of(policy.descriptor)):
            raise PolicyError(f"{describe(policy, bibliography)} on {where} has an empty formal, so it is not valid")
        key = _local_hash(policy.descriptor, bibliography)
        if key in seen:
            raise PolicyError(
                f"{describe(policy, bibliography)} on {where} repeats the formal of another policy of the same list"
            )
        seen.add(key)
        setting = _setting_by_hash().get(key)
        if setting is None:
            raise PolicyError(f"{describe(policy, bibliography)} on {where}: this node does not know this setting")
        if place not in setting.places:
            raise PolicyError(
                f"{describe(policy, bibliography)} on {where}: the setting '{setting.name}' is not valid in this place "
                f"(valid: {', '.join(sorted(setting.places))})"
            )
        try:
            out[setting.name] = setting.parse(policy.value)
        except ValueError as e:
            raise PolicyError(
                f"{describe(policy, bibliography)} on {where}: the value {bytes(policy.value)!r} is not valid for "
                f"'{setting.name}': {e}"
            ) from None
    return out


def hops_policy(hops: int) -> celaut.Policy:
    """The setting ``remaining-hops`` with the value ``hops``."""
    return make(REMAINING_HOPS, str(int(hops)).encode())


def received_hops(policies, place: str, where: str, bibliography) -> Optional[int]:
    """The setting ``remaining-hops`` of a list of ``policies`` at ``place``, None if it is
    absent. ``bibliography`` is the one of the message that holds the list. It has no
    default: a caller that forgets it would read the references as indexes of the files of
    this node. Raises :class:`PolicyError` for a setting that is not known or not valid."""
    return check_list(policies, place, where, bibliography).get(REMAINING_HOPS)


def make(name: str, value: bytes) -> celaut.Policy:
    """A policy for a known setting, with its ``formal``. For the packer."""
    for setting in _SETTINGS.values():
        if setting.name == name:
            # Catalog form: each reference is an index of ``descriptor_file.files()``.
            return celaut.Policy(
                descriptor=descriptor_file.as_message(_setting_file(name)),
                value=value,
            )
    raise KeyError(name)


def entry_metadata_declared(filesystem, bibliography) -> bool:
    """Whether the root filesystem declares ``entry_metadata`` (raises :class:`PolicyError`).

    Pass the Filesystem that ``Container.filesystem`` points at, and ``bibliography``, like
    ``read_mode``.
    """
    parsed = check_list(
        getattr(filesystem, "policies", None) or [],
        PLACE_ROOT,
        "the root filesystem",
        bibliography,
    )
    return ENTRY_METADATA in parsed


def share_value(
    role: str,
    access: Optional[str] = None,
    tag: Optional[str] = None,
    env: Optional[str] = None,
    network: Optional[int] = None,
    size: Optional[int] = None,
) -> bytes:
    """The canonical value of a ``share`` policy. Keys that are ``None`` are not written.

    ``network`` is the position of the network in ``Service.network``, and ``size`` the
    bytes of the share."""
    if network is not None and not isinstance(network, str):
        network = str(int(network))
    pairs = {"role": role, "access": access, "tag": tag, "env": env, "network": network,
             "size": None if size is None else str(size)}
    return component_formal({k: v for k, v in pairs.items() if v is not None})


def set_policy(policies, policy: celaut.Policy) -> None:
    """Put ``policy`` in a ``repeated Policy`` field, replacing one of an equal ``formal``,
    and leave the list sorted. The policies are in catalog form (as :func:`make` writes
    them). The order is the one of the local hash of the formal: it has no meaning."""
    def key(p):
        return descriptor_file.local_hash(p.descriptor)

    kept = [p for p in policies if key(p) != key(policy)]
    kept.append(policy)
    kept.sort(key=key)
    copies = [celaut.Policy.FromString(p.SerializeToString()) for p in kept]
    del policies[:]
    policies.extend(copies)


@dataclass(frozen=True)
class SlotAccess:
    """The settings of one slot, with the default of each one that the slot does not set."""
    access: str = ACCESS_ANY
    tunnel_auth: str = TUNNEL_AUTH_TOKEN
    wake: str = WAKE_NEVER


def slot_access(slot: celaut.Service.Api.Slot, bibliography=None) -> SlotAccess:
    """The settings of ``slot`` (#669). Raises :class:`PolicyError` if the slot is not valid.
    ``bibliography`` is as in :func:`check_list`.

    Two pairs are not valid, because the tunnel is the only way for both: ``wake=on_tunnel``
    and ``tunnel_auth=address`` need an ``access`` other than ``direct``.
    """
    where = f"slot {slot.port}"
    parsed = check_list(slot.policies, PLACE_API_SLOT, where, bibliography)
    result = SlotAccess(
        access=parsed.get(ACCESS, ACCESS_ANY),
        tunnel_auth=parsed.get(TUNNEL_AUTH, TUNNEL_AUTH_TOKEN),
        wake=parsed.get(WAKE, WAKE_NEVER),
    )
    if result.access == ACCESS_DIRECT:
        if result.wake == WAKE_ON_TUNNEL:
            raise PolicyError(f"{where}: wake=on_tunnel is not valid with access=direct")
        if result.tunnel_auth == TUNNEL_AUTH_ADDRESS:
            raise PolicyError(f"{where}: tunnel_auth=address is not valid with access=direct")
    return result


def check_service_slots(service: celaut.Service) -> None:
    """Refuse a service that has a slot that this node does not accept (#669)."""
    for slot in service.api.slot:
        slot_access(slot, descriptor_file.bibliography_of(service))
