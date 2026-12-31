"""``nodo claims`` -- the claims of synonym and of subset between descriptors.

A claim says that a remote descriptor is equal to a local one, or that one is a subset of
the other. The id of a descriptor is its local hash. A person can give the local hash, or,
for a descriptor file of the contract, its name (``folder/name``) or its file id. The node
keeps three tables: the claims, the claims that each derived claim needs (the basis), and
the sources of each claim.

Four subcommands:

- ``nodo claims list [--json]`` shows the three tables. It reads only.
- ``nodo claims accept <remote_id> <local_id> --kind <kind> [--note TEXT]`` marks a
  claim as ``root``. The source is ``operator``. ``local_id`` must be a descriptor of the
  local catalogue, and ``remote_id`` must not. If the remote id is equal to another local
  one only by reputation, that claim is removed and this one takes its place.
- ``nodo claims remove <remote_id> <local_id> --kind <kind>`` removes the ``operator``
  source. If the claim has no other source, the node removes it and starts the cascade.
- ``nodo claims publish <first> <second> --type synonym|subset --amount TOKENS [--against]``
  writes the claim on the ledger (``claim_publication``). Each descriptor is a name or a
  file id of the contract, or the path of a ``.descriptor`` file. For a subset, ``first`` is
  the subset. It does not change the tables of this node.

The TUI reads ``list --json`` and calls ``accept`` and ``remove``. The cascade is in
Python, so the TUI does not write the tables.
"""

import os
import re
import sys
from typing import List, Optional

USAGE = (
    "Usage: nodo claims list [--json]\n"
    "       nodo claims accept <remote_id> <local_id> --kind <kind> [--note TEXT] [--json]\n"
    "       nodo claims remove <remote_id> <local_id> --kind <kind> [--json]\n"
    "       nodo claims publish <first> <second> --type synonym|subset --amount TOKENS "
    "[--against] [--json]\n"
    "Kinds: equal, remote_subset, local_subset."
)

TABLES = ("claims", "basis", "sources")
_TABLE_OF = {
    "claims": "descriptor_claim",
    "basis": "descriptor_claim_basis",
    "sources": "descriptor_claim_source",
}


def _flushed(result: bool) -> bool:
    """Return ``result`` with stdout on the wire: ``nodo.py`` exits via ``os._exit``."""
    sys.stdout.flush()
    return result


def read_tables(connection) -> dict:
    """Read the three tables with no write. A table that does not exist gives ``[]``."""
    from src.commands import _catalogue as catalogue

    tables = {}
    for name in TABLES:
        table = _TABLE_OF[name]
        if not catalogue.table_exists(connection, table):
            tables[name] = []
            continue
        rows = connection.execute(f"SELECT * FROM {table} ORDER BY 1, 2, 3").fetchall()
        tables[name] = [dict(row) for row in rows]
    return tables


def _take_value(argv: List[str], flag: str) -> Optional[str]:
    """The value of ``--flag VALUE`` or ``--flag=VALUE``. Raise ValueError if it is empty."""
    for index, argument in enumerate(argv):
        if argument == flag:
            if index + 1 >= len(argv):
                raise ValueError(f"{flag} needs a value.")
            return argv[index + 1]
        if argument.startswith(flag + "="):
            return argument.split("=", 1)[1]
    return None


def _print_tables(tables: dict) -> None:
    for name in TABLES:
        print(f"{name} ({len(tables[name])})")
        for row in tables[name]:
            print("  " + "  ".join(f"{key}={value}" for key, value in row.items()
                                   if value is not None))


def _list(as_json: bool) -> bool:
    from src.commands import _catalogue as catalogue
    from src.utils.config import ConfigManager

    try:
        connection = catalogue.connect(ConfigManager().get("DATABASE_FILE"))
        try:
            tables = read_tables(connection)
        finally:
            connection.close()
    except Exception as e:
        return catalogue.emit_error(as_json, f"Could not read the claims: {e}")
    if as_json:
        catalogue.emit_json(tables)
    else:
        _print_tables(tables)
    return True


def _local_hash_of(value: str) -> str:
    """The local hash that ``value`` names: a local hash, or a descriptor file of the
    contract by its name or by its file id ``<type>:<digest>``."""
    from src.utils import descriptor_file

    if re.fullmatch(r"[0-9a-f]{64}", value):
        return value
    rel = _contract_file(value)
    if rel is None:
        raise ValueError(
            f"No descriptor file of the contract is {value!r}. Give its local hash.")
    return descriptor_file.file_hash(rel)


def _contract_file(value: str) -> Optional[str]:
    """The descriptor file of the contract with the name or the file id ``value``, or None."""
    from src.utils import descriptor_file

    if descriptor_file.ID.fullmatch(value.encode()):
        rel = descriptor_file.resolve(value)
    else:
        name = value if value.endswith(descriptor_file.SUFFIX) else value + descriptor_file.SUFFIX
        name = os.path.normpath(name)
        rel = name if name in descriptor_file.files(descriptor_file.ROOT) else None
    return rel


def _descriptor_of(value: str):
    """The descriptor that ``value`` names: the path of a descriptor file, or a descriptor
    of the contract by its name or by its file id."""
    from src.utils import descriptor_file

    # The wrapper of ``nodo`` changes to the install directory: a relative path is one of
    # the directory of the shell (``ORIGINAL_DIR``).
    path = os.path.join(os.environ.get("ORIGINAL_DIR") or os.getcwd(), value)
    try:
        if value.endswith(descriptor_file.SUFFIX) and os.path.isfile(path):
            return descriptor_file.load_external(path)
    except KeyError as e:
        raise ValueError(f"{value} names {e.args[0]}, and no file of the contract has it.")
    except (OSError, descriptor_file.DescriptorFileError) as e:
        raise ValueError(f"Cannot read {value}: {e}")
    rel = _contract_file(value)
    if rel is None:
        raise ValueError(f"{value!r} is no descriptor file and no descriptor of the contract.")
    return descriptor_file.load_message(rel)


def _ids_and_kind(argv: List[str]):
    from src.commands import _catalogue as catalogue

    ids = catalogue.positionals(argv[1:], valued_flags=("--kind", "--note"))
    kind = _take_value(argv, "--kind")
    if len(ids) != 2 or kind is None:
        raise ValueError(USAGE)
    return _local_hash_of(ids[0]), _local_hash_of(ids[1]), kind


def _accept(argv: List[str], as_json: bool) -> bool:
    from src.commands import _catalogue as catalogue
    from src.utils import descriptor_claims

    try:
        remote_id, local_id, kind = _ids_and_kind(argv)
        note = _take_value(argv, "--note")
        descriptor_claims.require_local_side(remote_id, local_id)
        claim = descriptor_claims.add_claim(
            remote_id, local_id, kind, descriptor_claims.OPERATOR, note=note)
    except (ValueError, descriptor_claims.ClaimRefused) as e:
        return catalogue.emit_error(as_json, str(e))
    if as_json:
        catalogue.emit_json({"claim": claim})
    else:
        print(f"Accepted: {remote_id} {kind} {local_id} (trust {claim['trust']})")
    return True


def _remove(argv: List[str], as_json: bool) -> bool:
    from src.commands import _catalogue as catalogue
    from src.database.sql_connection import SQLConnection
    from src.utils import descriptor_claims

    try:
        remote_id, local_id, kind = _ids_and_kind(argv)
        sql = SQLConnection()
        sources = [row["source"] for row in
                   sql.get_descriptor_claim_sources(remote_id, local_id, kind)]
        if descriptor_claims.OPERATOR not in sources:
            raise ValueError("The claim has no operator source. Nothing to remove.")
        claim = descriptor_claims.remove_source(
            remote_id, local_id, kind, descriptor_claims.OPERATOR, sql)
    except (ValueError, descriptor_claims.ClaimRefused) as e:
        return catalogue.emit_error(as_json, str(e))
    if as_json:
        catalogue.emit_json({"removed": True, "claim": claim})
    elif claim is None:
        print(f"Removed: {remote_id} {kind} {local_id}")
    else:
        print(f"Removed the operator source. The claim stays (trust {claim['trust']}).")
    return True


def _publish(argv: List[str], as_json: bool) -> bool:
    from src.commands import _catalogue as catalogue
    from src.reputation_system import claim_publication

    try:
        against = "--against" in argv
        argv = [a for a in argv if a != "--against"]
        values = catalogue.positionals(argv[1:], valued_flags=("--type", "--amount"))
        type_name = claim_publication.TYPES.get(_take_value(argv, "--type"))
        amount = _take_value(argv, "--amount")
        if len(values) != 2 or type_name is None or amount is None \
                or not re.fullmatch(r"[1-9][0-9]*", amount):
            raise ValueError(USAGE)
        digest = claim_publication.publish(
            type_name, _descriptor_of(values[0]), _descriptor_of(values[1]),
            int(amount), not against)
    except ValueError as e:
        return catalogue.emit_error(as_json, str(e))
    if as_json:
        catalogue.emit_json({"published": digest})
    else:
        print(f"Published. The digest of the Signed of the claim is {digest}.")
    return True


def claims(argv: Optional[List[str]] = None) -> bool:
    """Run ``nodo claims``. Give ``True`` on success."""
    argv = list(argv or [])
    as_json = "--json" in argv
    argv = [a for a in argv if a != "--json"]
    if not argv or argv[0] not in ("list", "accept", "remove", "publish"):
        from src.commands import _catalogue as catalogue
        return _flushed(catalogue.emit_error(as_json, USAGE))
    if argv[0] == "list":
        return _flushed(_list(as_json))
    if argv[0] == "accept":
        return _flushed(_accept(argv, as_json))
    if argv[0] == "publish":
        return _flushed(_publish(argv, as_json))
    return _flushed(_remove(argv, as_json))
