"""``nodo offer``: what this node exposes, and what it agrees to run, by descriptor.

The announcement of a node (``Peer``) and the services that it accepts are made from
descriptors of ``contract/descriptors/``. This command says which descriptors the code
**uses**, and where, and which files of the contract no code uses. The TUI joins that
document with the files of the contract (issue #700). It does not guess: the code is the
authority.

    nodo offer --json
        One JSON document (schema 1) with:

        * ``announcement``: the ``Peer`` that the node signs, field by field. Each entry
          has the ``id`` of its descriptor (``<type>:<digest>`` of the formal), its value
          and ``code``, the function that writes it.
        * ``services``: what the node accepts in a service: settings (``Policy``), the
          architectures, devices, payment protocols and ledgers. Each entry has an ``id``
          and ``code``.
        * ``unused``: each file of the contract whose id is in no list above.
        * ``unknown``: an id that the code uses and that no file of the contract has. It is
          an error of the code.

        ``announcement.errors`` lists a part that could not be read (for example the payment
        contracts of a node whose database is not ready). The rest of the document is still
        true.

    nodo offer
        The same, as a short text.

It works with the daemon stopped and calls no peer. It reads the registries of the code
(``policies.known_settings``, ``gateway.utils.ANNOUNCED_BY``, ``ledger_descriptors``): it
has no list of its own. The ``Peer`` is the one that ``gateway.utils`` builds, so it cannot
describe something other than what peers receive. It writes no secret: the signature is
checked for existence and never copied.

There is no table for old keys. A part of ``src/`` that does not write a formal yet does
not appear (``contract/PENDING.md``); when it does, its entries appear here with no change.
"""
import inspect
import os
import sys
import time
from typing import Any, Callable, Dict, Iterable, List, Optional, Set, Tuple

from src.commands import _catalogue as catalogue

SCHEMA = 1

# The lists of a ``Peer`` that hold descriptors, in the order of the document.
ANNOUNCED_LISTS = (
    "payment_contracts", "rates", "limits", "resources", "devices", "conditions", "promises",
)

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))


def code_of(function: Callable) -> str:
    """The place of ``function`` in the code, ``<file>:<name>`` with the path from the
    repository. For a function that has no name of its own (a closure) it is ``<file>:<line>``."""
    try:
        path = inspect.getsourcefile(function) or ""
        line = inspect.getsourcelines(function)[1]
    except (OSError, TypeError):
        return "unknown"
    relative = os.path.relpath(path, _REPO) if path else "unknown"
    name = getattr(function, "__name__", "")
    if not name or "<locals>" in getattr(function, "__qualname__", ""):
        return f"{relative}:{line}"
    return f"{relative}:{name}"


def _id(descriptor) -> str:
    from src.utils import descriptor_file

    return descriptor_file.formal_id(bytes(descriptor.formal))


def _text(value: Any) -> Any:
    """A value for JSON: bytes as text (a byte that is not UTF-8 shows as a replacement)."""
    if isinstance(value, (bytes, bytearray)):
        return bytes(value).decode("utf-8", errors="replace")
    return value


def _scalars(message, skip: Tuple[str, ...] = ()) -> Dict[str, Any]:
    """The fields of ``message`` that are numbers, text or bytes, by name."""
    out: Dict[str, Any] = {}
    for field, value in message.ListFields():
        if field.name in skip or field.message_type is not None:
            continue
        if field.label == field.LABEL_REPEATED:
            out[field.name] = [_text(item) for item in value]
        else:
            out[field.name] = _text(value)
    return out


class _Use:
    """The ids that the code uses, and what the document says about each list."""

    def __init__(self) -> None:
        self.ids: Dict[str, List[str]] = {}

    def add(self, descriptor_id: str, where: str) -> None:
        self.ids.setdefault(descriptor_id, []).append(where)


def _announcement_entry(name: str, item, use: _Use, code: str) -> Dict[str, Any]:
    """One entry of a list of a ``Peer``."""
    where = f"announcement.{name}"
    if name == "payment_contracts":
        contract = item.contract
        protocol_id, ledger_id = _id(contract.protocol), _id(contract.ledger)
        use.add(protocol_id, where)
        use.add(ledger_id, where)
        return {
            "id": protocol_id,
            "ledger_id": ledger_id,
            "value": {
                "mu_per_unit": item.mu_per_unit.n,
                "xattrs": {entry.key: _text(entry.value) for entry in contract.xattrs},
            },
            "code": code,
        }
    if name in ("resources", "devices"):
        use.add(_id(item.architecture), where)
        quantities = []
        for field in ("resources", "benchmarks"):
            for quantity in getattr(item, field):
                use.add(_id(quantity.descriptor), where)
                quantities.append({
                    "id": _id(quantity.descriptor),
                    "kind": field,
                    "value": quantity.value if quantity.HasField("value") else None,
                })
        facts = []
        for fact in item.facts:
            use.add(_id(fact.descriptor), where)
            facts.append({"id": _id(fact.descriptor), "value": _text(fact.value)})
        return {
            "id": _id(item.architecture),
            "value": {"quantities": quantities, "facts": facts},
            "code": code,
        }
    # Policy (conditions, promises), Rate and Limit: a descriptor and a value.
    use.add(_id(item.descriptor), where)
    return {"id": _id(item.descriptor), "value": _scalars(item, skip=("descriptor",)), "code": code}


def _announcement(use: _Use, sign: bool = True) -> Dict[str, Any]:
    from src.gateway import utils as gateway

    errors: List[str] = []
    try:
        uris = gateway._uris_for_all_interfaces()
    except Exception as e:
        uris = []
        errors.append(f"uris: {e}")
    try:
        peer = gateway._unsigned_peer(uris, quiet=True)
    except Exception as e:
        # A node whose database is not ready cannot read its payment contracts. The other
        # lists do not need it, so the command still reports them, and says what failed.
        errors.append(f"payment_contracts: {e}")
        peer = gateway.celaut_pb2.Peer()
        for uri in uris:
            peer.uri.add(ip=uri.ip, port=uri.port)
        gateway._add_announced_terms(peer, quiet=True)
    digest = gateway._content_digest(peer)

    signed = None
    try:
        if not sign:
            raise RuntimeError("the caller asked for no signature")
        copy = type(peer)()
        copy.CopyFrom(peer)
        signed = gateway._sign_peer(copy)
        if signed is not None:
            peer = copy
    except Exception:
        signed = None

    fields: Dict[str, List[Dict[str, Any]]] = {}
    for name in ANNOUNCED_LISTS:
        writer = gateway.ANNOUNCED_BY.get(name)
        code = code_of(writer) if writer else "unknown"
        fields[name] = [
            _announcement_entry(name, item, use, code) for item in getattr(peer, name)
        ]

    from src.utils import descriptor_file

    bibliography = [
        descriptor_file.formal_id(bytes(d.formal))
        for d in descriptor_file.message_bibliography([peer])
    ]
    return {
        "signed": signed is not None,
        "ts": int(peer.ts),
        "digest": digest,
        "prose_sent": bool(gateway.share_prose_on_get_peer_info()),
        "uris": [{"ip": uri.ip, "port": uri.port} for uri in peer.uri],
        "fields": fields,
        "bibliography": bibliography,
        "errors": errors,
    }


def _services(use: _Use) -> Dict[str, List[Dict[str, Any]]]:
    from src.utils import ledger_descriptors, policies
    from src.utils.cost_functions import architecture_resources

    settings = []
    for setting in policies.known_settings():
        descriptor_id = _id(policies.make(setting.name, b"").descriptor)
        use.add(descriptor_id, "services.settings")
        entry: Dict[str, Any] = {
            "id": descriptor_id,
            "name": setting.name,
            "places": sorted(setting.places),
            "code": code_of(setting.parse),
        }
        if setting.values:
            entry["values"] = list(setting.values)
        if setting.default is not None:
            entry["default"] = setting.default
        settings.append(entry)

    def listed(descriptors: Iterable, where: str, code: str) -> List[Dict[str, Any]]:
        out = []
        for descriptor in descriptors:
            use.add(_id(descriptor), where)
            out.append({"id": _id(descriptor), "code": code})
        return out

    architectures = listed(
        (entry.architecture for entry in architecture_resources.announced_resources()),
        "services.architectures",
        code_of(architecture_resources.announced_resources),
    )
    payment_protocols = listed(
        ledger_descriptors.payment_protocols(), "services.payment_protocols",
        code_of(ledger_descriptors.payment_protocols),
    )
    ledgers = listed(
        list(ledger_descriptors.payment_ledgers()) + list(ledger_descriptors.reputation_ledgers()),
        "services.ledgers",
        code_of(ledger_descriptors.payment_ledgers),
    )
    # No code accepts a device in a service yet: the list stays empty until one does.
    return {
        "settings": settings,
        "architectures": architectures,
        "devices": [],
        "payment_protocols": payment_protocols,
        "ledgers": ledgers,
    }


def _files() -> Dict[str, str]:
    """The id of the formal of each file of the contract, by id: ``{id: relative path}``."""
    from src.utils import descriptor_file

    out: Dict[str, str] = {}
    for rel in descriptor_file.files():
        d = descriptor_file.read(os.path.join(descriptor_file.ROOT, rel))
        out.setdefault(descriptor_file.formal_id(d.formal), rel)
    return out


def build(now: Optional[int] = None, sign: bool = True) -> Dict[str, Any]:
    """The document of ``nodo offer --json``. With ``sign`` false the announcement is not
    signed (``signed`` is false): a caller that only needs the ids does not touch the key."""
    from src.utils import descriptor_file

    use = _Use()
    announcement = _announcement(use, sign)
    services = _services(use)
    files = _files()

    used = set(use.ids)
    unused = [
        {"id": fid, "file": rel} for fid, rel in sorted(files.items(), key=lambda e: e[1])
        if fid not in used
    ]
    empty = descriptor_file.formal_id(b"")
    unknown = [
        {
            "id": fid,
            "where": use.ids[fid][0],
            "reason": "the formal is empty" if fid == empty else "no file of the contract has this id",
        }
        for fid in sorted(used) if fid not in files
    ]
    return {
        "schema": SCHEMA,
        "generated_at": int(time.time() if now is None else now),
        "announcement": announcement,
        "services": services,
        "unused": unused,
        "unknown": unknown,
    }


def _print(document: Dict[str, Any]) -> None:
    announcement = document["announcement"]
    print(f"Announcement ({'signed' if announcement['signed'] else 'not signed: no identity key'}), "
          f"{len(announcement['uris'])} address(es), "
          f"{len(announcement['bibliography'])} descriptors in its bibliography")
    for name, entries in announcement["fields"].items():
        print(f"  {name}: {len(entries)}")
        for entry in entries:
            print(f"    {entry['id']}  {entry['code']}")
    for error in announcement["errors"]:
        print(f"  ! {error}")
    print("Accepted in a service")
    for name, entries in document["services"].items():
        print(f"  {name}: {len(entries)}")
    print(f"Not used by the code: {len(document['unused'])} descriptors")
    if document["unknown"]:
        print(f"! Used and with no file in the contract: {len(document['unknown'])}")
        for entry in document["unknown"]:
            print(f"    {entry['id']}  ({entry['where']}: {entry['reason']})")


def offer_command(argv=None) -> bool:
    """``nodo offer [--json]``. Returns False on a failure."""
    argv = list(argv or [])
    as_json = "--json" in argv
    unknown = [a for a in argv if a != "--json"]
    if unknown:
        return catalogue.emit_error(as_json, "Usage: nodo offer [--json]")
    try:
        document = build()
    except Exception as e:
        return catalogue.emit_error(as_json, f"Could not read what the node offers: {e}")
    if as_json:
        catalogue.emit_json(document)
    else:
        _print(document)
    sys.stdout.flush()
    return True
