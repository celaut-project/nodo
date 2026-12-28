"""Shell completion for the nodo CLI.

This module powers ``<Tab>`` completion of nodo commands and of the service /
instance / peer identifiers (and service tags) that many commands accept.

It is intentionally lightweight: importing it must **not** pull in the
gateway / grpc / virtualizer graph, because the generated shell scripts call it
on every keypress. The only non-stdlib imports (``ConfigManager`` and the
protobuf ``Metadata`` message) are deferred until a dynamic candidate list is
actually requested, and are cheap relative to the full ``nodo.py`` import chain.

Two entry points:

* ``python src/commands/completion.py list <kind>`` — print candidates, one per
  line. Used directly by the bash/zsh scripts for low latency.
* ``nodo completion <bash|zsh|install>`` — print or install the shell scripts.
"""

import os
import shutil
import sqlite3
import sys
from typing import Dict, List, Optional

# --- Command catalogue -------------------------------------------------------
# Keep this in sync with the ``match sys.argv[1]`` dispatch in nodo.py.

# Commands whose first positional argument is a service id or tag.
SERVICE_COMMANDS = [
    "execute",
    "estimate",
    "service_envs",
    "inspect",
    "remove",
    "publish",
    "tag",
    "export",
    "integrity",
    "get",
    "services",
]

# Commands whose first positional argument is an instance id.
INSTANCE_COMMANDS = ["kill", "hibernate", "observe", "increase_deposit", "decrease_deposit", "tunnel"]

# Commands whose first positional argument is a dead local instance (its saved
# logs). `logs` takes no argument otherwise, so the instance is optional.
DEAD_INSTANCE_COMMANDS = ["logs"]

# Commands whose first positional argument is a peer id.
PEER_COMMANDS = [
    "disconnect",
    "increase_peer_deposit",
    "reputation",
    "pay",
    "force_execution",
    "chat_open",
    "chat_threads",
    "chat_sync",
    "peers",
    "refresh_peers",
    "peer_reputation",
    "protocol",
    "offer",
]

# Commands whose first positional argument is a client id.
CLIENT_COMMANDS = ["credit_client", "debit_client", "clients"]

# Commands whose first positional argument is a running tunnel's id.
TUNNEL_COMMANDS = ["tunnels", "tunnel_close"]

# Commands whose first positional argument is a pack's id (`<storage>/packs`).
PACK_COMMANDS = ["packs", "pack_cancel"]

# Commands whose first positional argument is a filesystem path (a project dir,
# a .bee file, a config dir, …). These get file/dir completion, not an id list.
PATH_COMMANDS = ["import", "pack", "ggconf"]

# Commands whose SECOND positional argument is a filesystem path
# (e.g. `export <service> <path>`). The first arg is still an id.
SECOND_ARG_PATH_COMMANDS = ["export"]

# Flags of each command, offered when the word being typed starts with "-".
# Keep this in sync with the flags that nodo.py parses for each command.
COMMAND_FLAGS = {
    "execute": ["--name", "-e", "--no-input", "--receipt", "--initial-mu", "--for"],
    "force_execution": ["--name", "-e", "--no-input", "--initial-mu", "--initial-mu-from-estimate"],
    "get": ["--now"],
    "export": ["--raw"],
    "storage:prune_blocks": ["--remove"],
    "integrity": ["--fix"],
    "service_envs": ["--json"],
    "inspect": ["--json", "--message"],
    "update": ["--check", "--force"],
    "uninstall": ["--yes", "-y", "--no-input", "--delete-wallets"],
    "kill": ["--json"],
    "hibernate": ["--json"],
    "observe": ["--save"],
    "tunnel": ["--json", "--detach", "--udp", "--listen", "--host", "--peer", "--idle"],
    "tunnels": ["--json", "--inbound", "--instance"],
    "tunnel_close": ["--json", "--all"],
    "peer_reputation": ["--json"],
    "claims": ["--json", "--kind", "--note", "--type", "--amount", "--against"],
    "succession": ["--json", "--from", "--to", "--old-mnemonic", "--sequence", "--not-before"],
    "instances": ["--grouped", "--json", "--dead", "--all"],
    "packs": ["--json", "--active"],
    "pack_cancel": ["--json"],
    "ggconf": ["-e"],
    "refresh_peers": ["--invite"],
    "pay": ["--payment-method", "--ledger", "--asset"],
    "chat_open": ["--json", "--message", "--service"],
    "chat_reply": ["--service"],
    "chat_threads": ["--json"],
    "chat_thread": ["--json"],
}


def _flag_cases() -> str:
    """The ``case`` arms that map a command to its flags (shared by bash and zsh)."""
    return "\n".join(
        f'            {command}) flags="{_quote_words(flags)}" ;;'
        for command, flags in COMMAND_FLAGS.items()
    )


DAEMON_SUBCOMMANDS = ["start", "status", "stop", "restart"]
CLAIMS_SUBCOMMANDS = ["list", "accept", "remove", "publish"]

# Every top-level command nodo understands.
COMMANDS = sorted(
    {
        "help",
        "logs",
        "status",
        "config",
        "docs",
        "earnings",
        "energy",
        "schedule",
        "peer_reputation",
        "export",
        "import",
        "publish",
        "download",
        "get",
        "integrity",
        "execute",
        "force_execution",
        "estimate",
        "service_envs",
        "update",
        "uninstall",
        "kill",
        "hibernate",
        "burnall",
        "observe",
        "tunnel",
        "tunnels",
        "tunnel_close",
        "increase_deposit",
        "decrease_deposit",
        "remove",
        "prune",
        "tor",
        "inspect",
        "services",
        "tag",
        "clients",
        "peers",
        "refresh_peers",
        "protocol",
        "offer",
        "instances",
        "connect",
        "invite",
        "disconnect",
        "reputation",
        "donations",
        "claims",
        "succession",
        "resources",
        "submit_reputation",
        "sync_reputation_proof",
        "refresh_ergo_nodes",
        "serve",
        "envs",
        "migrate",
        "db:reset",
        "storage:prune_blocks",
        "test",
        "pack",
        "packs",
        "pack_cancel",
        "tui",
        "ggconf",
        "nat-guide",
        "firewall-compat",
        "prune_containers",
        "refresh_clients",
        "tx_history",
        "increase_peer_deposit",
            "receipt",
        "statement",
        "pay",
        "credit_client",
        "debit_client",
        "local_builder",
        "daemon",
        "doctor",
        "completion",
        "chat_open",
        "chat_reply",
        "chat_threads",
        "chat_thread",
        "chat_close",
        "chat_reopen",
        "chat_export",
        "chat_verify",
        "chat_sync",
    }
)

# Repository root (…/nodo), derived from this file's location so the standalone
# invocation can import ``src`` / ``protos`` regardless of the caller's cwd.
_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


# --- Candidate sources -------------------------------------------------------


def config_paths() -> Dict[str, Optional[str]]:
    """Resolve registry / metadata / database paths via nodo's own config."""
    if _ROOT not in sys.path:
        sys.path.insert(0, _ROOT)
    from src.utils.config import ConfigManager  # deferred: reads config.yaml

    # Load config.yaml from the nodo install dir, NOT the caller's cwd. The shell
    # runs this helper from wherever the user is standing, so a bare relative
    # "config.yaml" would resolve against that cwd, find nothing, and silently kill
    # service / instance / peer id completion everywhere but the nodo directory.
    nodo_dir = os.environ.get("NODO_COMPLETION_DIR", _ROOT)
    env = ConfigManager(os.path.join(nodo_dir, "config.yaml"))
    return {
        "registry": env.get("REGISTRY"),
        "metadata": env.get("METADATA_REGISTRY"),
        "database": env.get("DATABASE_FILE"),
        "storage": env.get("main.STORAGE"),
    }


def _read_tag(metadata_path: str) -> Optional[str]:
    """Return a service's first tag from its protobuf metadata, if any."""
    if _ROOT not in sys.path:
        sys.path.insert(0, _ROOT)
    try:
        from protos import celaut_pb2  # deferred; does not import grpc
        from protos import registry_pb2

        metadata = registry_pb2.Metadata()
        with open(metadata_path, "rb") as handle:
            metadata.ParseFromString(handle.read())
        if metadata.hashtag.tag:
            return metadata.hashtag.tag[0]
    except Exception:
        return None
    return None


def service_candidates(registry: Optional[str], metadata: Optional[str]) -> List[str]:
    """Service content ids plus their (de-duplicated) tags.

    Ids are unique, but a tag is frequently shared by many services, so the list
    is de-duplicated to avoid the same tag appearing dozens of times.
    """
    candidates: List[str] = []
    seen: Dict[str, None] = {}

    def add(value: Optional[str]) -> None:
        if value and value not in seen:
            seen[value] = None
            candidates.append(value)

    if not registry:
        return candidates
    try:
        ids = sorted(os.listdir(registry))
    except OSError:
        return candidates
    for service_id in ids:
        if service_id.startswith(".tmp-"):  # partial_service.STAGING_PREFIX, a slow import
            continue
        add(service_id)
        if metadata:
            tag = _read_tag(os.path.join(metadata, service_id))
            if tag and tag != service_id:
                add(tag)
    return candidates


def _sqlite_column(database: Optional[str], query: str) -> List[str]:
    """Run a read-only query and return the flattened, de-duplicated columns."""
    if not database or not os.path.exists(database):
        return []
    try:
        connection = sqlite3.connect(f"file:{database}?mode=ro", uri=True)
    except sqlite3.Error:
        return []
    seen: Dict[str, None] = {}
    try:
        for row in connection.execute(query):
            for value in row:
                if value:
                    seen.setdefault(str(value), None)
    except sqlite3.Error:
        return []
    finally:
        connection.close()
    return list(seen)


def instance_candidates(database: Optional[str]) -> List[str]:
    """Instance ids and their human-friendly names."""
    return _sqlite_column(database, "SELECT id, name FROM local_instances WHERE killed_at IS NULL")


def dead_instance_candidates(database: Optional[str]) -> List[str]:
    """Ids and names of the dead local instances, for `nodo logs`."""
    return _sqlite_column(
        database, "SELECT id, name FROM local_instances WHERE killed_at IS NOT NULL"
    )


def peer_candidates(database: Optional[str]) -> List[str]:
    """Known peer ids."""
    return _sqlite_column(database, "SELECT id FROM peer")


def client_candidates(database: Optional[str]) -> List[str]:
    """Known client ids."""
    return _sqlite_column(database, "SELECT id FROM clients")


def tunnel_candidates(storage: Optional[str]) -> List[str]:
    """Ids of the tunnels registered under ``<storage>/tunnels`` (see
    ``src/utils/tunnel_registry.py``). File names only: completion has no time to
    check each pid, and ``nodo tunnels`` sweeps the dead ones anyway."""
    directory = os.environ.get("NODO_TUNNELS_DIR") or (
        os.path.join(storage, "tunnels") if storage else None
    )
    if not directory:
        return []
    try:
        names = sorted(os.listdir(directory))
    except OSError:
        return []
    return [name[: -len(".json")] for name in names if name.endswith(".json")]


def pack_candidates(storage: Optional[str]) -> List[str]:
    """Ids of the packs recorded under ``<storage>/packs`` (see
    ``src/utils/pack_registry.py``)."""
    directory = os.environ.get("NODO_PACKS_DIR") or (
        os.path.join(storage, "packs") if storage else None
    )
    if not directory:
        return []
    try:
        names = sorted(os.listdir(directory))
    except OSError:
        return []
    return [name[: -len(".json")] for name in names if name.endswith(".json")]


def candidates(kind: str, paths: Optional[Dict[str, Optional[str]]] = None) -> List[str]:
    """Return completion candidates for a ``kind`` requested by the shell."""
    if kind == "commands":
        return COMMANDS
    if kind == "daemon":
        return DAEMON_SUBCOMMANDS
    if paths is None:
        try:
            paths = config_paths()
        except Exception:
            return []
    if kind == "services":
        return service_candidates(paths.get("registry"), paths.get("metadata"))
    if kind == "instances":
        return instance_candidates(paths.get("database"))
    if kind == "dead_instances":
        return dead_instance_candidates(paths.get("database"))
    if kind == "peers":
        return peer_candidates(paths.get("database"))
    if kind == "clients":
        return client_candidates(paths.get("database"))
    if kind == "tunnels":
        return tunnel_candidates(paths.get("storage"))
    if kind == "packs":
        return pack_candidates(paths.get("storage"))
    if kind == "refs":
        return (
            service_candidates(paths.get("registry"), paths.get("metadata"))
            + instance_candidates(paths.get("database"))
            + peer_candidates(paths.get("database"))
        )
    return []


# --- Shell script generation -------------------------------------------------


def _quote_words(words: List[str]) -> str:
    return " ".join(words)


def bash_script(nodo_dir: str, python_bin: str) -> str:
    """Render the bash completion script with paths baked in."""
    return f"""# nodo bash completion (generated by `nodo completion bash`)
_nodo_completion() {{
    local cur cword
    COMPREPLY=()
    cur="${{COMP_WORDS[COMP_CWORD]}}"
    cword=$COMP_CWORD

    local nodo_py="{python_bin}"
    local nodo_dir="{nodo_dir}"
    # Pass the install dir so the helper loads nodo's config.yaml regardless of the
    # user's current directory.
    _nodo_cand() {{ NODO_COMPLETION_DIR="$nodo_dir" "$nodo_py" "$nodo_dir/src/commands/completion.py" list "$1" 2>/dev/null; }}
    # Path completion that actually descends directories (trailing slash) and keeps
    # filenames intact — `compopt -o filenames` is what plain `compgen -f` lacks.
    _nodo_paths() {{
        compopt -o filenames 2>/dev/null
        COMPREPLY=( $(compgen -f -- "$cur") )
    }}

    # Complete the command itself (static, space-separated list -> default IFS).
    if [ "$cword" -eq 1 ]; then
        COMPREPLY=( $(compgen -W "{_quote_words(COMMANDS)}" -- "$cur") )
        return 0
    fi

    local cmd="${{COMP_WORDS[1]}}"
    # A word that starts with "-" is a flag of the command.
    if [[ "$cur" == -* ]]; then
        local flags=""
        case "$cmd" in
{_flag_cases()}
        esac
        COMPREPLY=( $(compgen -W "$flags" -- "$cur") )
        return 0
    fi
    # First positional argument: an id/tag, a path, or a daemon subcommand.
    if [ "$cword" -eq 2 ]; then
        local kind=""
        case "$cmd" in
            {"|".join(SERVICE_COMMANDS)}) kind="services" ;;
            {"|".join(INSTANCE_COMMANDS)}) kind="instances" ;;
            {"|".join(DEAD_INSTANCE_COMMANDS)}) kind="dead_instances" ;;
            {"|".join(PEER_COMMANDS)}) kind="peers" ;;
            {"|".join(CLIENT_COMMANDS)}) kind="clients" ;;
            {"|".join(TUNNEL_COMMANDS)}) kind="tunnels" ;;
            {"|".join(PACK_COMMANDS)}) kind="packs" ;;
            {"|".join(PATH_COMMANDS)}) _nodo_paths; return 0 ;;
            daemon)
                COMPREPLY=( $(compgen -W "{_quote_words(DAEMON_SUBCOMMANDS)}" -- "$cur") )
                return 0
                ;;
            claims)
                COMPREPLY=( $(compgen -W "{_quote_words(CLAIMS_SUBCOMMANDS)}" -- "$cur") )
                return 0
                ;;
        esac
        if [ -n "$kind" ]; then
            # Candidates come newline-separated; split on newlines only so tags
            # that contain spaces survive as single completions.
            local IFS=$'\\n'
            COMPREPLY=( $(compgen -W "$(_nodo_cand "$kind")" -- "$cur") )
            return 0
        fi
        # Unknown command's first argument -> offer filesystem paths.
        _nodo_paths
        return 0
    fi

    # Second positional argument that is a path (e.g. `export <service> <path>`).
    if [ "$cword" -eq 3 ]; then
        case "$cmd" in
            {"|".join(SECOND_ARG_PATH_COMMANDS)}) _nodo_paths; return 0 ;;
        esac
    fi

    # Everything else falls back to filename completion.
    _nodo_paths
    return 0
}}
complete -o bashdefault -o default -F _nodo_completion nodo
"""


def zsh_script(nodo_dir: str, python_bin: str) -> str:
    """Render the zsh completion script with paths baked in."""
    return f"""#compdef nodo
# nodo zsh completion (generated by `nodo completion zsh`)
_nodo() {{
    local nodo_py="{python_bin}"
    local nodo_dir="{nodo_dir}"
    local -a items
    # Pass the install dir so the helper loads nodo's config.yaml regardless of cwd.
    _nodo_cand() {{ NODO_COMPLETION_DIR="$nodo_dir" "$nodo_py" "$nodo_dir/src/commands/completion.py" list "$1" 2>/dev/null }}

    if (( CURRENT == 2 )); then
        items=({_quote_words(COMMANDS)})
        _describe -t commands 'nodo command' items
        return
    fi

    local cmd=${{words[2]}}
    # A word that starts with "-" is a flag of the command.
    if [[ ${{words[CURRENT]}} == -* ]]; then
        local flags=""
        case $cmd in
{_flag_cases()}
        esac
        items=(${{=flags}})
        compadd -a items
        return
    fi
    if (( CURRENT == 3 )); then
        local kind=""
        case $cmd in
            {"|".join(SERVICE_COMMANDS)}) kind="services" ;;
            {"|".join(INSTANCE_COMMANDS)}) kind="instances" ;;
            {"|".join(DEAD_INSTANCE_COMMANDS)}) kind="dead_instances" ;;
            {"|".join(PEER_COMMANDS)}) kind="peers" ;;
            {"|".join(CLIENT_COMMANDS)}) kind="clients" ;;
            {"|".join(TUNNEL_COMMANDS)}) kind="tunnels" ;;
            {"|".join(PACK_COMMANDS)}) kind="packs" ;;
            {"|".join(PATH_COMMANDS)}) _files; return ;;
            daemon)
                items=({_quote_words(DAEMON_SUBCOMMANDS)})
                _describe -t subcommands 'daemon subcommand' items
                return
                ;;
            claims)
                items=({_quote_words(CLAIMS_SUBCOMMANDS)})
                _describe -t subcommands 'claims subcommand' items
                return
                ;;
        esac
        if [[ -n $kind ]]; then
            items=(${{(f)"$(_nodo_cand $kind)"}})
            _describe -t $kind $kind items
            return
        fi
    fi

    # Second positional path argument (e.g. `export <service> <path>`).
    if (( CURRENT == 4 )); then
        case $cmd in
            {"|".join(SECOND_ARG_PATH_COMMANDS)}) _files; return ;;
        esac
    fi

    _files
}}
_nodo "$@"
"""


def _completion_targets(user: bool) -> Dict[str, str]:
    """Filesystem destinations for the generated scripts."""
    if user:
        home = os.path.expanduser("~")
        return {
            "bash": os.path.join(home, ".local/share/bash-completion/completions/nodo"),
            "zsh": os.path.join(home, ".zsh/completions/_nodo"),
        }
    return {
        "bash": "/etc/bash_completion.d/nodo",
        "zsh": "/usr/local/share/zsh/site-functions/_nodo",
    }


def zsh_fpath_hint(user: bool) -> Optional[str]:
    """Tell the user how to enable zsh completion after a per-user install.

    zsh does not search ``~/.zsh/completions`` by default. Return ``None`` when
    the note is not needed: system install, zsh not installed, or ``.zshrc``
    already names the directory. We never edit ``.zshrc`` ourselves.
    """
    if not user or shutil.which("zsh") is None:
        return None
    zshrc = os.path.join(os.path.expanduser("~"), ".zshrc")
    try:
        with open(zshrc, "r", encoding="utf-8", errors="replace") as handle:
            if ".zsh/completions" in handle.read():
                return None
    except OSError:
        pass
    return (
        "zsh does not search ~/.zsh/completions by default. Add this line to "
        "~/.zshrc, before `compinit`:\n"
        "  fpath=(~/.zsh/completions $fpath)"
    )


def install(nodo_dir: str, python_bin: str, user: Optional[bool] = None) -> List[str]:
    """Write the bash and zsh scripts, returning the paths written.

    ``user=None`` picks system-wide when running as root, else the per-user
    directories. Never edits the user's shell rc files.
    """
    if user is None:
        user = os.geteuid() != 0 if hasattr(os, "geteuid") else True
    targets = _completion_targets(user)
    rendered = {
        "bash": bash_script(nodo_dir, python_bin),
        "zsh": zsh_script(nodo_dir, python_bin),
    }
    written: List[str] = []
    for shell, path in targets.items():
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(rendered[shell])
            written.append(path)
        except OSError as error:
            print(f"Could not write {shell} completion to {path}: {error}", file=sys.stderr)
    return written


# --- CLI ---------------------------------------------------------------------


def main(argv: List[str]) -> int:
    """Entry point for ``python completion.py …`` and ``nodo completion …``."""
    nodo_dir = os.environ.get("NODO_COMPLETION_DIR", _ROOT)
    python_bin = os.environ.get("NODO_COMPLETION_PY", sys.executable)

    action = argv[0] if argv else "help"

    if action == "list":
        kind = argv[1] if len(argv) > 1 else "commands"
        for candidate in candidates(kind):
            print(candidate)
        return 0

    if action == "bash":
        print(bash_script(nodo_dir, python_bin))
        return 0

    if action == "zsh":
        print(zsh_script(nodo_dir, python_bin))
        return 0

    if action == "install":
        user: Optional[bool] = None
        if "--user" in argv:
            user = True
        elif "--system" in argv:
            user = False
        written = install(nodo_dir, python_bin, user=user)
        if not written:
            print("No completion scripts were installed.", flush=True)
            return 1
        print("Installed shell completion:", flush=True)
        for path in written:
            print(f"  {path}", flush=True)
        print(
            "\nOpen a new shell (or `source` the file above) to activate it. "
            "For bash you need the `bash-completion` package; for zsh ensure the "
            "install directory is on your `fpath`.",
            flush=True,
        )
        hint = zsh_fpath_hint(user if user is not None else os.geteuid() != 0)
        if hint:
            print(f"\n{hint}", flush=True)
        return 0

    print(
        "Usage: nodo completion <bash|zsh|install [--user|--system]>\n"
        "       nodo completion list <commands|daemon|services|instances|peers|clients|tunnels|packs|refs>",
        flush=True,
    )
    return 0 if action == "help" else 1


def _drop_own_directory_from_path() -> None:
    """Stop this directory from shadowing standard-library modules.

    Running a script puts its own directory first on ``sys.path``, so every module
    beside this one would take precedence over a stdlib module of the same name --
    for anything we import, and for anything the stdlib imports internally. That
    already cost us once (``src/commands/inspect.py``, since renamed), and the
    shell runs this file on every Tab keypress, so it is the most exposed script
    in the tree. The repository root is added explicitly in ``config_paths``;
    this directory is never needed on the path at all.
    """
    here = os.path.dirname(os.path.abspath(__file__))
    sys.path[:] = [entry for entry in sys.path if os.path.abspath(entry or os.curdir) != here]


if __name__ == "__main__":
    _drop_own_directory_from_path()
    raise SystemExit(main(sys.argv[1:]))
