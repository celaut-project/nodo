"""``nodo help`` -- the command catalogue, grouped by what the operator is doing.

The catalogue is an ordered list of groups; the printer is a pure function of it,
the same split ``src/commands/nat_guide.py`` documents. So the wording can be
tested without a node, and a new command is one line in the group it belongs to.

Two things read the catalogue: ``nodo help``, which prints all of it, and the bare
``nodo``, which prints only the :data:`QUICK_START` commands with their same
descriptions -- so the two can never drift apart.

Keep it in sync with the ``match sys.argv[1]`` dispatch in ``nodo.py`` and with
``COMMANDS`` in ``src/commands/completion.py``; ``tests/test_help.py`` fails when
a command is added to one and not the others.
"""

import textwrap
from typing import List, Optional, Tuple

Entry = Tuple[str, str]
Group = Tuple[str, Optional[str], List[Entry]]

# (title, aside, [(usage, what it does)]). Ordered as an operator meets them: the
# node itself, then the services it holds, running them, the network around it,
# the money that moves, and last the commands only a developer needs.
GROUPS: List[Group] = [
    (
        "This node",
        None,
        [
            ("tui", "status, peers and the config editor"),
            ("status", "the TUI's overview, scriptable (--json)"),
            ("doctor", "check, and fix, what stops it serving"),
            ("daemon start|status|stop|restart", "control the nodo.service systemd unit"),
            ("logs", "follow the log (-n <lines>: tail, exit; --grep <regex>: filter)"),
            ("envs", "print the effective config.yaml"),
            ("config <subcommand>", "get, set, append, remove, profile"),
            ("schedule", "working hours, demand by hour (--json)"),
            ("energy", "power drawn and what it cost (--json)"),
            ("docs [<page>]", "list the installed docs, or print one"),
            ("nat-guide", "reach this node from the Internet"),
            ("firewall-compat status|apply|remove", "rules a coexisting firewall must keep"),
            ("completion bash|zsh|install", "tab-completion for commands and ids"),
            ("update [--check] [--force]", "update nodo itself, only if the node stays compatible"),
            ("uninstall [--yes]", "remove this install (keeps the wallets)"),
            ("help", "this list"),
        ],
    ),
    (
        "Services",
        "the local registry: what this node can run",
        [
            ("pack <dir | https url>", "package a project (--local, --detach, --json)"),
            ("packs [<pack>]", "list/inspect recent packs (--active, --json)"),
            ("pack_cancel <pack>", "stop a running or queued pack"),
            ("download <url> [-o <dir>]", "fetch a published service from its manifest"),
            ("get <service> [--now]", "ask peers for one not held locally"),
            ("import <path>", "read a packaged '.celaut' file in"),
            ("export <service> <path>", "write it out as a file (--raw for the tree)"),
            ("publish <service>", "offer a service to the rest of the network"),
            ("services [<service>]", "list the registry, or one service's reputation"),
            ("inspect <service> [<section>]", "assumptions, env vars, machine, network... (--json, --message)"),
            ("tag <service> <new tag>", "name a service, so its id stays optional"),
            ("remove <service>", "drop a service from the registry"),
            ("integrity [<service>] [--fix]", "check the stored blocks against their hashes"),
        ],
    ),
    (
        "Running services",
        None,
        [
            ("estimate <service>", "what an execution would cost, before paying for it"),
            ("execute <service>", "run it (--name, -e <k> <v>, --no-input, --initial-mu, --for)"),
            ("service_envs <service>", "the env vars it asks for (--json)"),
            ("instances [<search>]", "list what is running (--grouped, --json)"),
            ("observe <instance>", "watch an instance live (--save <path> records it)"),
            ("tunnel <instance> <slot>", "reach its port from here (--detach, --udp, …)"),
            ("tunnels [<tunnel>]", "list/inspect tunnels (--instance <i>, --inbound)"),
            ("tunnel_close <tunnel>", "stop a tunnel (--all: every one)"),
            ("kill <instance>", "stop one instance and its tunnels (--json)"),
            ("hibernate <instance>", "put it in hibernation: VM stopped, disk kept (--json)"),
            ("burnall", "stop every instance, parents first (--yes)"),
            ("prune", "reclaim orphaned runtime dirs (--all, --dry-run)"),
        ],
    ),
    (
        "The network",
        None,
        [
            ("peers [<peer>]", "list peers, or one with its payments (--json)"),
            ("refresh_peers [<peer>]", "re-fetch all peers and our balance there (--json)"),
            ("protocol [<peer>]", "ours, or compare a peer's (adds a client there)"),
            ("offer", "what the node exposes and accepts, by descriptor (--json)"),
            ("peer_reputation <peer> <N>", "move our local score of a peer (+/-)"),
            ("resources", "what this node announces it can run (--json)"),
            ("connect <ip:port>", "introduce this node to a peer (--invite <f>)"),
            ("invite [--raw <file>]", "show this node's invitation as a QR code"),
            ("tor [install|status]", "reach .onion peers via nodo's own Tor"),
            ("disconnect <peer>", "forget a peer"),
            ("chat_open <peer> <topic...>", "open a conversation with a peer's operator (--message)"),
            ("chat_reply <ref> <msg...>", "write in a conversation; <ref> is client_id#number"),
            ("chat_threads [<peer>]", "list conversations, open and closed (--json)"),
            ("chat_thread <ref>", "show the messages of one conversation (--json)"),
            ("chat_close <ref>", "close a conversation (local only)"),
            ("chat_reopen <ref>", "reopen a closed conversation"),
            ("chat_export <ref>", "write a signed conversation (JSON)"),
            ("chat_verify <file>", "check a signed conversation (no node)"),
            ("chat_sync [<peer>]", "copy the answers of peers to our conversations now"),
            ("clients [<client>]", "list clients, or one with its history (--json)"),
            ("reputation [<peer>]", "what the network stakes on us (--json)"),
            ("claims list|accept|remove", "descriptor synonym and subset claims (--json)"),
            ("succession list|publish", "an identity of this node is replaced by another (--json)"),
            ("receipt verify|hops", "check receipts (--statement <acct>), or list those of peers"),
            ("submit_reputation", "publish this node's reputation proof on-chain"),
            ("sync_reputation_proof", "reconcile the proof id with what the chain holds"),
        ],
    ),
    (
        "Money",
        "amounts in ui.DISPLAY_UNIT, MU by default",
        [
            ("earnings", "money taken in, by network (--json)"),
            ("donations", "who we fund, who we count (--json)"),
            ("increase_deposit <instance> <amount>", "fund a running instance"),
            ("decrease_deposit <instance> <amount>", "take funds back out of it"),
            ("increase_peer_deposit <peer> <amount>", "top up what a peer holds for us"),
            ("credit_client <client> <amount>", "give a client balance on this node"),
            ("debit_client <client> <amount>", "take that balance back"),
            ("pay <peer> <amount> [--payment-method]",
             "pay a peer in an asset it accepts"),
            ("tx_history", "payments made and received"),
            ("statement [<account>] [--json]", "balance statements: accounts, movements, faults"),
        ],
    ),
    (
        "Development",
        None,
        [
            ("serve", "run the node in the foreground"),
            ("migrate", "create missing tables and columns; keeps every row"),
            ("db:reset [--yes]", "delete the database (asks first)"),
            ("test <test name>", "run one test from tests/"),
            ("ggconf <repository path>", "gateway config for a local project"),
            ("force_execution <peer> <service>", "no balancer, no fallback: it must run there"),
            ("local_builder <buildctl args>", "talk to nodo's rootless BuildKit builder"),
            ("storage:prune_blocks", "drop blocks nothing references (and, with misc.OMIT_FS, filesystems)"),
            ("prune_containers", "sweep dead VMs without waiting"),
            ("refresh_clients", "settle client and peer deposits now"),
            ("refresh_ergo_nodes", "refresh the list of Ergo nodes"),
        ],
    ),
]

# What a bare `nodo` shows: the shortest path from an empty node to a running
# service. Names only -- the descriptions come from GROUPS.
QUICK_START = ["tui", "pack", "download", "publish", "execute", "instances", "observe"]

# Where the prose behind each of these lives, installed alongside nodo.
LONG_FORM = "docs/USAGE.md"

# Descriptions start here, unless a group's own usages are wider.
MIN_DESCRIPTION_COLUMN = 26
INDENT = "  "
# The widest terminal that the help must fit: a line has fewer columns than this.
TERMINAL_WIDTH = 80


def entries() -> List[Entry]:
    """Every documented ``(usage, description)``, in catalogue order."""
    return [entry for _, _, group_entries in GROUPS for entry in group_entries]


def commands() -> List[str]:
    """Every documented command name, in catalogue order."""
    return [usage.split()[0] for usage, _ in entries()]


def _entry(command: str) -> Entry:
    for usage, description in entries():
        if usage.split()[0] == command:
            return usage, description
    raise KeyError(f"{command} is not in the help catalogue")


def _rows(usage: str, description: str, column: int) -> List[str]:
    """One entry. A description that does not fit in a terminal wraps under itself."""
    prefix = f"{INDENT}{usage.ljust(column)}"
    room = max(TERMINAL_WIDTH - 1 - len(prefix), 20)
    pieces = textwrap.wrap(description, room) or [""]
    return [prefix + pieces[0]] + [" " * len(prefix) + piece for piece in pieces[1:]]


def render_help() -> str:
    """Compose the whole catalogue. Pure: reads nothing but :data:`GROUPS`."""
    lines: List[str] = [
        "nodo -- your node on the Celaut network",
        "",
        "Usage: nodo <command> [arguments]",
        "",
        "A <service> is a service id or a tag. An <instance> is the token that",
        "'execute' printed for it, or the --name it was given.",
    ]

    for title, aside, group_entries in GROUPS:
        lines.append("")
        lines.append(f"{title}  ({aside})" if aside else title)
        # One description column per group, so a single long usage does not push
        # every other group's text off to the right.
        column = max(MIN_DESCRIPTION_COLUMN, max(len(usage) for usage, _ in group_entries) + 2)
        for usage, description in group_entries:
            lines.extend(_rows(usage, description, column))

    lines.append("")
    lines.append(f"The long form of every command is in {LONG_FORM}.")
    return "\n".join(lines) + "\n"


def render_quick_start() -> str:
    """The bare-``nodo`` greeting: a few commands, described as in :func:`render_help`."""
    lines = [
        "Welcome to Nodo -- your node on the Celaut network.",
        "",
        "Getting started",
    ]
    quick = [_entry(command) for command in QUICK_START]
    column = max(MIN_DESCRIPTION_COLUMN, max(len(usage) for usage, _ in quick) + 2)
    for usage, description in quick:
        lines.extend(_rows(usage, description, column))
    lines.append("")
    lines.append("Run 'nodo help' for every command.")
    return "\n".join(lines) + "\n"


def print_help() -> None:
    print(render_help(), flush=True)


def print_quick_start() -> None:
    print(render_quick_start(), flush=True)
