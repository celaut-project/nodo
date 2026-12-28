"""``nodo inspect <service> --message --json``: a whole ``Service`` message, its
bibliography and the verdict of this node (issue #701).

``nodo inspect <service> --json`` is a report for a person. This is the message: each
field with the name that ``celaut.proto`` gives it, each descriptor and policy with its id
and its state for this node, the bibliography with the check that it is self-contained,
and a verdict: would this node run the service, and if not, why.

The code is the authority and this module repeats no rule of it:

* the state of a descriptor (``used``, ``unused``, ``unknown``) comes from the document of
  ``nodo offer --json`` (#700), the same registries and the same names;
* the checks of the verdict call what the node calls when it admits a service:
  ``policies.check_list`` and ``policies.slot_access``, ``shared_filesystems``,
  ``architecture_resources.request_misfit`` and ``NetworkPolicy``.

A ``bytes`` field is written as its size and the hash of its content, never as the content:
the filesystem of the service, a large document. The exception is the ``text`` of a part
of a formal and the ``value`` of a policy, which are text for a person, up to
``MAX_TEXT_BYTES``. A reference part is written as its index into the bibliography.

A descriptor has no id on the wire. The ``id`` in this document is the id of the file of the
contract that has an equal formal (``offer._id``), or the id that a file with the text of
the descriptor would have. The bibliography is self-contained if each reference of a formal
has an entry, the references have no cycle, and no formal names an id in its text.

There is no support for an old format. A policy with no formal is a policy that this node
does not know: the verdict refuses it, like any other unknown setting.
"""
import hashlib
from typing import Any, Callable, Dict, Iterator, List, Optional, Tuple
from src.utils import formal_parts
from src.utils.formal_parts import parts_of

SCHEMA = 1

# A formal or a value larger than this is written as its size and hash, not as text.
MAX_TEXT_BYTES = 64 * 1024

# Fields whose bytes are text for a person: (message full name, field name).
_TEXT_FIELDS = {("celaut.Descriptor.Part", "text"), ("celaut.Policy", "value")}

_DESCRIPTOR = "celaut.Descriptor"
_POLICY = "celaut.Policy"


def _bytes_value(raw: bytes, text: bool) -> Any:
    raw = bytes(raw)
    if text and len(raw) <= MAX_TEXT_BYTES:
        try:
            return raw.decode("utf-8")
        except UnicodeDecodeError:
            pass
    return {"size_bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


def _scalar(field, value) -> Any:
    if field.type == field.TYPE_BYTES:
        return _bytes_value(value, (field.containing_type.full_name, field.name) in _TEXT_FIELDS)
    if field.type == field.TYPE_ENUM:
        item = field.enum_type.values_by_number.get(value)
        return item.name if item is not None else int(value)
    return value


def _is_repeated(field) -> bool:
    return field.is_repeated if hasattr(field, "is_repeated") else field.label == field.LABEL_REPEATED


def _is_map(field) -> bool:
    return field.message_type is not None and field.message_type.GetOptions().map_entry


def _parts(descriptor) -> Iterator[Tuple[Optional[str], Any]]:
    """``formal_parts.unpack`` of each part. A part with no text and no ref is
    ``(None, None)``: a report does not raise for a bad message."""
    for part in parts_of(descriptor):
        try:
            yield formal_parts.unpack(part)
        except formal_parts.FormalPartsError:
            yield None, None


def _texts(descriptor) -> Iterator[Any]:
    """The values of the text parts of a descriptor, in any form (``formal_parts``). A value
    can be a ``formal_parts.Content``: a text that stays in its block."""
    for kind, value in _parts(descriptor):
        if kind == formal_parts.TEXT:
            yield value


def _pieces(value) -> Iterator[bytes]:
    return formal_parts.text_chunks((formal_parts.TEXT, value))


def _chunked_bytes(size: int, pieces: Callable[[], Iterator[bytes]], text: bool) -> Any:
    """``_bytes_value`` of the ``size`` bytes that ``pieces`` gives. It holds them in memory
    only if the document shows them as text."""
    if text and size <= MAX_TEXT_BYTES:
        return _bytes_value(b"".join(pieces()), text)
    digest = hashlib.sha256()
    for piece in pieces():
        digest.update(piece)
    return {"size_bytes": size, "sha256": digest.hexdigest()}


def _entry_dict(entry) -> Dict[str, Any]:
    """``to_dict`` of an entry of a bibliography, in any form."""
    if not isinstance(entry, list):
        return to_dict(entry)
    parts = []
    for kind, value in _parts(entry):
        parts.append({} if kind is None else {
            kind: value if kind == formal_parts.REF else _chunked_bytes(
                len(value), lambda: _pieces(value), True)})
    return {"parts": parts} if parts else {}


def _entry_size(entry) -> int:
    """The ``ByteSize`` of an entry of a bibliography, in any form."""
    if not isinstance(entry, list):
        return entry.ByteSize()

    def varint(number: int) -> int:
        return max(1, (number.bit_length() + 6) // 7)

    total = 0
    for kind, value in _parts(entry):
        body = 0 if kind is None else 1 + (
            varint(value) if kind == formal_parts.REF else varint(len(value)) + len(value))
        total += 1 + varint(body) + body
    return total


def _own_entries(artifact):
    return artifact.bibliography


def to_dict(message, entries_of: Callable[[Any], Any] = _own_entries) -> Dict[str, Any]:
    """The fields that are set, by the names of the proto. A ``bytes`` field is its size
    and hash (see the module text). ``entries_of`` gives the bibliography of a message that
    has one (see ``build``)."""
    out: Dict[str, Any] = {}
    for field, value in message.ListFields():
        if field.name == "bibliography" and field.message_type is not None:
            out[field.name] = [_entry_dict(entry) for entry in entries_of(message)]
        elif _is_map(field):
            value_field = field.message_type.fields_by_name["value"]
            out[field.name] = {
                str(key): to_dict(item, entries_of) if value_field.message_type is not None else _scalar(value_field, item)
                for key, item in value.items()
            }
        elif field.message_type is not None:
            out[field.name] = ([to_dict(item, entries_of) for item in value] if _is_repeated(field)
                               else to_dict(value, entries_of))
        elif _is_repeated(field):
            out[field.name] = [_scalar(field, item) for item in value]
        else:
            out[field.name] = _scalar(field, value)
    return out


def walk(message, path: str = "", artifact=None) -> Iterator[Tuple[str, str, Any, Any]]:
    """Each ``Descriptor`` of ``message`` at any depth, as ``(path, kind, descriptor, artifact)``.

    The artifact is the message whose bibliography the references of the descriptor index:
    ``message``, or the nearest nested message that has its own (the service of a workload).
    The path is the one of the message: ``api.slot[0].policies[1]``. The descriptor of a
    ``Policy`` has the path of the policy, and its kind is ``Policy``. ``bibliography`` is not a place: it holds the
    entries, not the uses.
    """
    from src.utils import descriptor_file

    if artifact is None or descriptor_file.has_bibliography(message):
        artifact = message
    for field, value in message.ListFields():
        if field.message_type is None or field.name == "bibliography":
            continue
        if _is_map(field):
            if field.message_type.fields_by_name["value"].message_type is None:
                continue
            pairs = [(f"{field.name}[{key!r}]", item) for key, item in value.items()]
        elif _is_repeated(field):
            pairs = [(f"{field.name}[{i}]", item) for i, item in enumerate(value)]
        else:
            pairs = [(field.name, value)]
        for name, item in pairs:
            where = f"{path}.{name}" if path else name
            kind = item.DESCRIPTOR.full_name
            if kind == _DESCRIPTOR:
                # A Policy holds its descriptor in ``descriptor``: the policy is the place.
                in_policy = message.DESCRIPTOR.full_name == _POLICY
                yield (path if in_policy else where), ("Policy" if in_policy else "Descriptor"), item, artifact
            else:
                yield from walk(item, where, artifact)


def _safe_id(descriptor, bibliography, memo=None, checked: bool = False) -> str:
    """``offer._id``. For a reference with no entry, the id of the text parts only: a
    report does not raise for a bad message, and the bibliography check says what is wrong."""
    from src.commands import offer

    try:
        return offer._id(descriptor, bibliography, memo, checked)
    except (formal_parts.FormalPartsError, IndexError):
        return formal_parts.parts_id(
            [(formal_parts.TEXT, value) for value in _texts(descriptor)], {})


def _shown(descriptor, bibliography) -> Dict[str, Any]:
    """What a person reads of a descriptor: ``name`` (``descriptor_file.label``) and
    ``formal``, the authoring text of its parts. ``formal`` is absent if the text cannot
    be written (the bibliography check says why)."""
    from src.utils import descriptor_file

    out: Dict[str, Any] = {"name": descriptor_file.label(descriptor, bibliography)}
    try:
        out["formal"] = _formal(descriptor, bibliography)
    except (ValueError, KeyError, IndexError):
        pass
    return out


def _formal(descriptor, bibliography) -> Any:
    """``_bytes_value`` of ``descriptor_file.formal_text``, with the errors of that function.
    A text of a block is read in pieces."""
    formal_parts.check_acyclic(bibliography)
    ids: Dict[int, str] = {}
    formal_parts.entry_ids(descriptor, bibliography, ids)
    parts = [formal_parts.unpack(part) for part in parts_of(descriptor)]
    values = [value if kind == formal_parts.TEXT else ids[value].encode()
              for kind, value in parts]
    return _chunked_bytes(sum(map(len, values)),
                          lambda: (piece for value in values for piece in _pieces(value)), True)


def _places(service, entries_of: Callable[[Any], Any] = _own_entries) -> List[Dict[str, Any]]:
    """Each descriptor and policy of the service: path, kind, id and descriptor. ``nested``
    is true for one in a service of a workload, which has its own bibliography."""
    memos: Dict[int, Dict[int, bytes]] = {}
    entries: Dict[int, Any] = {}

    def of(artifact):
        if id(artifact) not in entries:
            entries[id(artifact)] = entries_of(artifact)
        return entries[id(artifact)]

    return [
        {"path": path, "kind": kind, "descriptor": descriptor, "nested": artifact is not service,
         "id": _safe_id(descriptor, of(artifact), memos.setdefault(id(artifact), {})),
         "shown": _shown(descriptor, of(artifact))}
        for path, kind, descriptor, artifact in list(walk(service))
    ]


def EMPTY_ID() -> str:
    from src.utils import descriptor_file

    return descriptor_file.formal_id(b"")


def _node_state(descriptor_id: str, used: Dict[str, str], files: Dict[str, str]) -> Dict[str, Any]:
    if descriptor_id in used:
        return {"state": "used", "code": used[descriptor_id]}
    if descriptor_id in files:
        return {"state": "unused", "file": files[descriptor_id]}
    if descriptor_id == EMPTY_ID():
        return {"state": "unknown", "reason": "the formal is empty"}
    return {"state": "unknown", "reason": "no file of the contract has this id"}


def used_ids(document: Dict[str, Any]) -> Dict[str, str]:
    """The ids that the code uses, with the place of the code, from ``nodo offer --json``."""
    used: Dict[str, str] = {}
    for entries in document["announcement"]["fields"].values():
        for entry in entries:
            code = entry.get("code", "unknown")
            used.setdefault(entry["id"], code)
            if "ledger_id" in entry:
                used.setdefault(entry["ledger_id"], code)
            value = entry.get("value")
            if isinstance(value, dict):
                for item in list(value.get("quantities", [])) + list(value.get("facts", [])):
                    used.setdefault(item["id"], code)
    for entries in document["services"].values():
        for entry in entries:
            used.setdefault(entry["id"], entry.get("code", "unknown"))
    return used


def _refs(descriptor) -> List[int]:
    """The indexes in the reference parts of ``descriptor``, in order, with repeats."""
    return [value for kind, value in _parts(descriptor) if kind == formal_parts.REF]


def _ids_in_text(descriptor) -> List[str]:
    """The ids that the text parts of ``descriptor`` hold. They should be references."""
    from src.utils import descriptor_file

    text = b"".join(piece for value in _texts(descriptor) for piece in _pieces(value))
    return descriptor_file.references(text)


def _bibliography(service, places: List[Dict[str, Any]], files: Dict[str, str],
                  bibliography=None) -> Dict[str, Any]:
    """The entries, who names each one, and what the references and the text name that
    has no entry."""
    from src.identity import schemas
    from src.utils import descriptor_file

    if bibliography is None:
        bibliography = service.bibliography
    problem: Optional[str] = None
    try:
        descriptor_file.validate(service)
    except formal_parts.FormalPartsError as error:
        problem = str(error)

    memo: Dict[int, bytes] = {}
    entries = []
    by_id: Dict[str, int] = {}
    for index, entry in enumerate(bibliography):
        entry_id = _safe_id(entry, bibliography, memo, checked=problem is None)
        by_id.setdefault(entry_id, index)
        entries.append({"index": index, "id": entry_id, "size_bytes": _entry_size(entry), "named_by": [],
                        **_shown(entry, bibliography)})

    def is_document(index: int) -> bool:
        """A document names no id in its text: its bytes are not a formal."""
        rel = files.get(entries[index]["id"])
        if rel is not None and descriptor_file.is_document(rel):
            return True
        entry = bibliography[index]
        parts = list(_parts(entry))
        kinds = [kind for kind, _ in parts]
        # A document that is not a file of the contract (the text of a schema): its text,
        # then a reference to the stone.
        if kinds == ["text", "ref"] and 0 <= parts[1][1] < len(bibliography):
            return files.get(entries[parts[1][1]]["id"]) == schemas.STONE_DOCUMENT
        return False

    named: Dict[int, List[str]] = {}
    missing: Dict[Any, List[str]] = {}

    def name(owner_path: str, descriptor, skip_text: bool) -> None:
        for ref in _refs(descriptor):
            if 0 <= ref < len(entries):
                named.setdefault(ref, []).append(owner_path)
            else:
                missing.setdefault(("ref", ref), []).append(owner_path)
        if not skip_text:
            for fid in _ids_in_text(descriptor):
                missing.setdefault(("id", fid), []).append(owner_path)

    for place in places:
        if place["nested"]:
            continue
        name(place["path"], place["descriptor"],
             sum(map(len, _texts(place["descriptor"]))) > MAX_TEXT_BYTES)
        if place["id"] in by_id:
            named.setdefault(by_id[place["id"]], []).append(place["path"])
    for entry in entries:
        index = entry["index"]
        name(f"bibliography[{index}]", bibliography[index],
             is_document(index) or sum(map(len, _texts(bibliography[index]))) > MAX_TEXT_BYTES)

    for entry in entries:
        entry["named_by"] = sorted(set(named.get(entry["index"], [])) - {f"bibliography[{entry['index']}]"})
    rows = []
    for (kind, value), paths in sorted(missing.items(), key=lambda item: (item[0][0], str(item[0][1]))):
        row: Dict[str, Any] = {kind: value, "named_by": sorted(set(paths))}
        if kind == "id":
            row["file"] = files.get(value)
        rows.append(row)
    return {
        "size_bytes": sum(e["size_bytes"] for e in entries),
        "entries": entries,
        "missing": rows,
        "problem": problem,
        "self_contained": not rows and problem is None,
    }


def _check(name: str, path: str, ok: Optional[bool], message: str, *, code: str = "",
           descriptor_id: Optional[str] = None) -> Dict[str, Any]:
    check: Dict[str, Any] = {"check": name, "path": path, "ok": ok, "message": message}
    if code:
        check["code"] = code
    if descriptor_id:
        check["descriptor_id"] = descriptor_id
    return check


def _policy_checks(name: str, path: str, policy_list, place: str, where: str,
                   bibliography=()) -> List[Dict[str, Any]]:
    """What ``policies.check_list`` says about a list, one check for each policy that it
    refuses, and one for the list if it refuses it with each policy alone accepted."""
    from src.commands.offer import code_of
    from src.utils import policies

    code = code_of(policies.check_list)
    checks: List[Dict[str, Any]] = []
    for index, policy in enumerate(policy_list):
        try:
            policies.check_list([policy], place, where, bibliography)
        except policies.PolicyError as error:
            checks.append(_check(
                name, f"{path}[{index}]", False, str(error), code=code,
                descriptor_id=_safe_id(policy.descriptor, bibliography),
            ))
    if not checks:
        try:
            parsed = policies.check_list(policy_list, place, where, bibliography)
            checks.append(_check(
                name, path, True,
                f"{len(parsed)} of {len(policy_list)} settings known, values valid", code=code,
            ))
        except policies.PolicyError as error:
            checks.append(_check(name, path, False, str(error), code=code))
    return checks


def verdict(service) -> Dict[str, Any]:
    """Would this node run the service? Each check, and the reasons of the ones that fail."""
    from src.commands.offer import code_of
    from src.utils import descriptor_file, policies, quantities, shared_filesystems
    from src.utils.arch_guard import normalize_arch_tag
    from src.utils.architecture_match import canonical_of_service
    from src.utils.container_filesystem import load_container_filesystem
    from src.utils.cost_functions import architecture_resources as resources

    checks: List[Dict[str, Any]] = []

    # Architecture and resources: the same function that a node uses on the announcement
    # of a peer, applied to the announcement of this node.
    shown = descriptor_file.label(
        service.container.architecture, descriptor_file.bibliography_of(service))
    arch = canonical_of_service(service)
    served = {normalize_arch_tag(aliases[0]) for aliases in resources.served_architectures()}
    code = code_of(resources.request_misfit)
    if not resources.executes_locally():
        checks.append(_check(
            "architecture", "container.architecture", False,
            "this node does not run services itself (network.EXECUTE_LOCALLY is false)", code=code,
        ))
    elif arch is None:
        checks.append(_check(
            "architecture", "container.architecture", False,
            f"the formal of the architecture is not one that this node knows ({shown or 'no name'})",
            code=code,
        ))
    elif arch not in served:
        checks.append(_check(
            "architecture", "container.architecture", False,
            f"this node does not run {arch} (it runs {', '.join(sorted(a for a in served if a))})", code=code,
        ))
    else:
        checks.append(_check("architecture", "container.architecture", True, f"{arch} is run by this node", code=code))
        misfit = resources.request_misfit(
            resources.announced_resources(), arch, resources.ask_of(quantities.local_resources(service.container.resources, service.bibliography)))
        checks.append(_check(
            "resources", "container.resources", misfit is None,
            "within what this node announces" if misfit is None else misfit, code=code,
        ))

    checks += _policy_checks("init", "container.init.policies", list(service.container.init.policies),
                             policies.PLACE_INIT, "init", service.bibliography)
    for index, slot in enumerate(service.api.slot):
        path = f"api.slot[{index}]"
        slot_checks = _policy_checks(
            "slot", f"{path}.policies", list(slot.policies), policies.PLACE_API_SLOT, f"slot {slot.port}",
            service.bibliography)
        if all(c["ok"] for c in slot_checks):
            try:
                policies.slot_access(slot, service.bibliography)
            except (policies.PolicyError, ValueError) as error:
                slot_checks.append(_check("slot", path, False, str(error), code=code_of(policies.slot_access)))
        checks += slot_checks

    # The filesystem: its root policies, and then what ``shared_filesystems`` reads in it.
    try:
        filesystem = load_container_filesystem(service)
    except Exception as error:  # a partial service holds no tree: the node cannot judge it
        checks.append(_check(
            "filesystem", "container.filesystem", None, f"the tree is not stored here: {error}"))
    else:
        root = _policy_checks("filesystem", "container.filesystem.policies",
                              list(filesystem.policies), policies.PLACE_ROOT, "the root filesystem",
                              service.bibliography)
        checks += root
        if all(c["ok"] for c in root):
            try:
                shared_filesystems.declarations_for_filesystem(filesystem, service.bibliography)
                checks.append(_check(
                    "filesystem", "container.filesystem", True, "the declarations are valid",
                    code=code_of(shared_filesystems.declarations_for_filesystem)))
            except ValueError as error:
                checks.append(_check(
                    "filesystem", "container.filesystem", False, str(error),
                    code=code_of(shared_filesystems.declarations_for_filesystem)))
            try:
                from src.utils import config_file
                config_file.reject_entry(config_file.path_of(service), filesystem)
            except ValueError as error:
                checks.append(_check(
                    "filesystem", "container.init.policies", False, str(error),
                    code=code_of(config_file.reject_entry)))

    try:
        from src.utils.network_policy import NetworkPolicy

        rejection = NetworkPolicy.from_config().check(networks=service.network)
        checks.append(_check(
            "network", "network", rejection is None,
            "allowed by this node" if rejection is None else str(rejection),
            code=code_of(NetworkPolicy.check)))
    except Exception as error:
        checks.append(_check("network", "network", None, f"could not read the network policy: {error}"))

    reasons = [
        {k: c[k] for k in ("path", "descriptor_id", "message") if k in c}
        for c in checks if c["ok"] is False
    ]
    return {"runs": not reasons, "reasons": reasons, "checks": checks}


def build(service_id: str, service, offer_document: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """The document of ``--message --json``. ``offer_document`` is the output of
    ``offer.build``; without it the command reads it (not signed, no key is touched).

    ``service`` is a ``Service`` or a ``utils.ServiceOutline``. With an outline, the texts
    that are blocks stay in their blocks, and the document is the same."""
    from src.commands import offer

    errors: List[str] = []
    if offer_document is None:
        try:
            offer_document = offer.build(sign=False)
        except Exception as error:
            errors.append(f"offer: {error}")
    used = used_ids(offer_document) if offer_document else {}
    try:
        files = offer._files()
    except Exception as error:
        files = {}
        errors.append(f"contract: {error}")

    message = getattr(service, "message", service)
    of_dependency = getattr(service, "dependency_bibliography", None)

    def entries_of(artifact):
        if of_dependency is None:
            return artifact.bibliography
        if artifact is message:
            return service.bibliography
        return of_dependency(artifact) or []

    places = _places(message, entries_of)
    bibliography = _bibliography(message, places, files, service.bibliography)
    index_of = {e["id"]: e["index"] for e in bibliography["entries"]}

    descriptors = []
    for place in places:
        entry: Dict[str, Any] = {"path": place["path"], "kind": place["kind"], "id": place["id"],
                                 **place["shown"]}
        if place["id"] in index_of and not place["nested"]:
            entry["in_bibliography"] = index_of[place["id"]]
        if offer_document is not None:
            entry["node"] = _node_state(place["id"], used, files)
        descriptors.append(entry)

    document: Dict[str, Any] = {
        "schema": SCHEMA,
        "service_id": service_id,
        "message": to_dict(message, entries_of),
        "descriptors": descriptors,
        "bibliography": bibliography,
        "verdict": verdict(service),
        "errors": errors,
    }
    return document
