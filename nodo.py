import sys, os, subprocess
from bee_rpc.client import MAX_BLOCK_NESTING
from bee_rpc.utils import modify_env
from src.commands.daemon import config_digest, is_serving, restart_after_config_write
from src.manager.manager import resolve_instance_token
from src.utils import logger as log
import src.manager.resources as iobd
from src.utils.config import ConfigManager
from src.utils.java_dependency import JavaDependencyMissing
from src.utils.privileges import sudo_nodo, sudo_rerun
from src.utils.network import get_local_ip, resolve_public_host, resolve_public_port

env_manager = ConfigManager(log=log.LOGGER)

# A change staged while the node could not be restarted onto it (config.pending.yaml)
# is swapped in as the node starts, before anything below reads the configuration.
if len(sys.argv) > 1 and sys.argv[1] == "serve":
    try:
        from src.commands.config_edit import apply_pending_config

        _pending_note = apply_pending_config(env_manager)
    except Exception as _pending_error:
        # The node must start on the config.yaml it has. A staged file that cannot
        # be swapped in (a permission, a full disk) stays where it is.
        _pending_note = (f"Staged configuration not applied: {_pending_error}. "
                         "The node starts on config.yaml.")
    if _pending_note:
        print(_pending_note, flush=True)

MEMORY_LOGS = env_manager.get("MEMORY_LOGS")
REGISTRY = env_manager.get("REGISTRY")
CACHE = env_manager.get("CACHE")
BLOCKDIR = env_manager.get("BLOCKDIR")
METADATA_REGISTRY = env_manager.get("METADATA_REGISTRY")
DATABASE_FILE = env_manager.get("DATABASE_FILE")
MAIN_DIR = env_manager.get("MAIN_DIR")
# The install this file belongs to. `update` and `doctor` run install.sh and
# render the unit from here, as root, and not from main.MAIN_DIR: on a node whose
# daemon is a service user, that user can write config.yaml.
INSTALL_DIR = os.path.dirname(os.path.realpath(__file__))


def _exit(code):
    """End the process now, with what the command printed already on the wire.

    Commands end in ``os._exit`` so that a thread still alive cannot hold the process
    open -- the JVM that the Ergo commands start through jpype leaves non-daemon
    threads behind (see the end of the dispatch). It skips interpreter shutdown, and
    with it the flush of ``sys.stdout``: on a terminal Python line-buffers, so nothing
    is lost, but through a pipe, a redirect or ``$(...)`` the buffer is dropped and the
    caller reads an empty answer that looks like success (#489). Flush here, once,
    rather than in every command.
    """
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.flush()
        except Exception:
            # A closed pipe must not turn into a traceback in place of the exit code.
            pass
    os._exit(code)


def _serve(serve):
    """Run ``serve()``. When the node refuses to start, end the process (#829).

    A refusal is a ``SystemExit``. The interpreter then waits for each thread that is
    not a daemon, for example the threads of the JVM. The process stays alive, does not
    serve, and the service manager does not start it again. ``_exit`` does not run the
    ``atexit`` hooks, so write the operator notices first.
    """
    try:
        serve()
    except SystemExit as refusal:
        from src.utils.firewall.gateway import flush_operator_notices

        flush_operator_notices()
        _exit(refusal.code)


def take_options(argv, *flags):
    """Split ``argv`` into its positionals and the values of the named options.

    Written here rather than reached for with argparse: this dispatcher is a `match` on
    `sys.argv[1]` and every other command reads its arguments positionally, so one
    option parser keeps that shape instead of half-converting it.

    Every flag is consumed in one pass, which is what a second flag needs: an option's
    *value* is a bare word, so parsing one flag at a time would leave the next one's
    value looking exactly like a positional -- and `nodo pay peer 5 --ledger ergo
    --asset sigusd` would read "ergo" as a third argument.

    Accepts both `--flag value` and `--flag=value`. An unknown `--option` is left out of
    the positionals rather than treated as one, so a typo cannot silently become an
    amount.

    A flag still waiting for its value at the end of the input raises, for the same
    reason. Dropped in silence, `nodo pay <peer> 1 --ledger` behaves as though no ledger
    had been named, and the operator is told the amount is ambiguous rather than that
    they did not finish naming the ledger.
    """
    wanted = set(flags)
    positionals, values, expecting = [], {}, None
    for argument in argv:
        if expecting:
            values[expecting], expecting = argument, None
            continue
        if argument in wanted:
            expecting = argument
        elif argument.startswith("--") and "=" in argument:
            flag, value = argument.split("=", 1)
            if flag in wanted:
                values[flag] = value
        elif not argument.startswith("--"):
            positionals.append(argument)
    if expecting:
        raise ValueError(f"{expecting} needs a value: `{expecting} <value>`.")
    return positionals, values


def take_option(argv, flag):
    """One option's value, for a command that takes exactly one."""
    positionals, values = take_options(argv, flag)
    return positionals, values.get(flag)


def gateway_port():
    """The assigned gateway port, or None -- resolved on demand, never at import.

    An unassigned port is a hard error carrying instructions (see
    src/utils/firewall/gateway.py), which is right for anything that talks to the
    node and wrong as a module-level constant: reading it here made *every*
    command abort before dispatch, including `nodo migrate` (which the installer
    runs, so a fresh install could not finish) and `nodo doctor` (which that very
    error message tells the operator to run next).
    """
    return env_manager.gateway_port_or_none()


def get_git_commit():
    try:
        # Get the latest commit hash
        commit_hash = subprocess.check_output(['git', 'rev-parse', 'HEAD']).decode('utf-8').strip()
        return commit_hash
    except Exception as e:
        return f"Error getting git commit: {e}"

def check_rust_installation():
    """This node's own cargo, under MAIN_DIR -- never one found on `$PATH`.

    Kept as a name because it is what the rest of the CLI calls; everything it
    used to do is now in `src.utils.rust_toolchain`, which resolves fixed paths
    under the installation root instead of searching `$PATH` and `$HOME`. The
    search was the bug (issue #375): the setup script installed rustup into
    `$HOME/.cargo` and sourced its env in its own subshell, so every later
    `nodo tui` decided Rust was missing and installed it again.
    """
    from src.utils.rust_toolchain import ensure_toolchain

    return ensure_toolchain(MAIN_DIR)

def resolve_user_path(user_path: str) -> str:
    """
    Resolve a user-provided path against the original shell directory.
    """
    original_directory = os.environ.get("ORIGINAL_DIR", os.getcwd())
    if os.path.isabs(user_path):
        return user_path
    return os.path.abspath(os.path.join(original_directory, user_path))


def resolve_service_input(service_input: str) -> str:
    if ".celaut" not in service_input:
        return service_input

    from src.commands.import_bee import import_bee

    absolute_path = resolve_user_path(service_input)
    if not os.path.exists(absolute_path):
        raise FileNotFoundError(f"The file {absolute_path} does not exist")

    return import_bee(path=absolute_path)


def print_java_dependency_error(exc: JavaDependencyMissing) -> None:
    log.LOGGER(str(exc))
    print(str(exc), flush=True)


def warn_if_not_serving() -> None:
    """Footnote for the help screens: the commands listed need a serving node."""
    try:
        if not is_serving():
            print("\nNote: Nodo service is not running.", flush=True)
    except Exception as e:
        print(f"Error checking nodo.service status: {e}", flush=True)


if __name__ == '__main__':

    # The first run asks what the install no longer does: the KyA, and the share of
    # earnings this node donates. The installer cannot ask on Windows -- it pipes curl
    # into bash, and Nodo-Setup.exe has no console at all -- so the questions live
    # here, at the first moment there is reliably a terminal and a person.
    #
    # The exit status is honoured, unlike the os.system call this replaces: refusing
    # the KyA returned 1 into nothing, so "no" started the node exactly like "yes".
    from src.commands.onboarding import run as run_onboarding

    if not run_onboarding(MAIN_DIR):
        sys.exit(1)

    os.umask(0o002)

    # Create __cache__ if it does not exist.
    if not os.path.exists(CACHE):
        os.makedirs(CACHE)

    # Create __registry__ if it does not exist.
    if not os.path.exists(REGISTRY):
        os.makedirs(REGISTRY)

    # Create __metadata__ if it does not exist.
    if not os.path.exists(METADATA_REGISTRY):
        os.makedirs(METADATA_REGISTRY)

    # Create __block__ if it does not exist.
    if not os.path.exists(BLOCKDIR):
        os.makedirs(BLOCKDIR)

    iobd.IOBigData().set_log(
        log=log.LOGGER if MEMORY_LOGS else lambda message: None
    )

    modify_env(
        cache_dir=CACHE,
        mem_manager=iobd.mem_manager,
        block_dir=BLOCKDIR,
        # Send every level of blocks framed, as deep as a receiver reads: a block
        # that holds blocks then arrives in the form it is stored in (#524).
        block_depth=MAX_BLOCK_NESTING
    )
    # The node reads the texts of the catalogue from its files, with no copy in BLOCKDIR.
    from src.utils import descriptor_block_index
    descriptor_block_index.use()

    if len(sys.argv) == 1:
        from src.commands.help import print_quick_start
        print_quick_start()

        # Reused by the alert block below, so the firewall notice can say
        # whether the node is down or up-and-unreachable without asking the
        # same question a second time.
        serving = None
        try:
            serving = is_serving()
            status = "running" if serving else "not running"
            print(f"Nodo service is currently {status}.", flush=True)
        except Exception as e:
            print(f"Error checking nodo.service status: {e}", flush=True)

        print(f"Nodo version: {get_git_commit()}", flush=True)

        # The node's identity key, printed here because this is where an
        # operator looks for "who am I on the network". It is not cosmetic:
        # the reputation system keys every opinion this node publishes and
        # every opinion published *about* it by exactly this hex string
        # (`node_id` in src/reputation_system/interface.py), so an operator
        # asking a peer to vouch for them, or reading a proof that names
        # them, has no other way to find the string to compare against.
        # Wrapped like its neighbours: identity lives behind a mnemonic that
        # may not exist yet, and bare `nodo` must still print the rest.
        try:
            from src.identity.node_identity import get_node_public_key_hex
            node_id = get_node_public_key_hex()
            # None is a real, ordinary state -- a node that has not been
            # given an identity mnemonic yet -- and it is worth naming as
            # such rather than printing an empty value that reads like a bug.
            print(
                f"Node id: {node_id}" if node_id
                else "Node id: unavailable (no identity mnemonic yet)",
                flush=True
            )
        except Exception as e:
            log.LOGGER(f"Error getting node identity: {e}.")
            print(f"Node id: unavailable ({e})", flush=True)

        port = gateway_port()
        if port:
            # The same address GetPeerInfo/IntroducePeer actually announce to peers
            # (src/gateway/utils.py:_uris_for_all_interfaces): the configured public
            # IP/DNS name with its NAT port when set, or the outbound-interface IP
            # with the internal port when this node has no public address to give.
            # Printing anything else here would tell the operator a different
            # address than the one the network actually uses to reach them.
            try:
                outbound_ip = get_local_ip()
            except Exception as e:
                log.LOGGER(f"Error getting local IP: {e}.")
                outbound_ip = None
            public_host = resolve_public_host(
                configured=str(env_manager.get("network.PUBLIC_IP", "") or ""),
                outbound_ip=outbound_ip,
            )
            if public_host:
                public_port = resolve_public_port(
                    env_manager.get("network.PUBLIC_TCP_PORT", ""), port
                )
                print(f"Nodo address: {public_host}:{public_port} (public)", flush=True)
            elif outbound_ip:
                print(f"Nodo address: {outbound_ip}:{port} (local network)", flush=True)
            else:
                print("Nodo address: unavailable -- could not determine an address.", flush=True)
        else:
            print(
                "Nodo address: unavailable -- network.GATEWAY_PORT is not "
                f"assigned yet. Start the node once as root ('{sudo_nodo('serve')}') "
                "so it can pick a port and open it, then run 'nodo doctor'.",
                flush=True
            )

        reputation_proof_id = env_manager.get('ledgers.ergo.reputation.REPUTATION_PROOF_ID')

        try:
            from src.payment_system.contracts.envs import print_payment_info
            payment_info = print_payment_info()
        except JavaDependencyMissing as e:
            log.LOGGER(f"Payment info unavailable without Java: {e}.")
            payment_info = str(e)
        except Exception as e:
            log.LOGGER(f"Error getting payment info and reputation proof {e}.")
            payment_info = "N/A"

        print(f"Reputation Proof ID: {reputation_proof_id or 'N/A'} \n{payment_info}", flush=True)

        # What the operator has to *do*, last and separated, because in a
        # terminal the last thing printed is the first thing read. Both of
        # these conditions were previously announced only to app.log and to
        # the tail of a `nodo serve` that systemd swallowed, so a node whose
        # gateway port is shut or whose Java is missing looked, from here,
        # exactly like a healthy one.
        try:
            from src.utils.operator_alerts import collect as collect_alerts
            alerts = collect_alerts(serving=serving)
            if alerts:
                print(flush=True)
                for alert in alerts:
                    print(alert.as_line(), flush=True)
                print(
                    f"\nRun `{sudo_nodo('daemon restart')}` to restart it in the background.",
                    flush=True
                )
        except Exception as e:
            # Never the thing that breaks bare `nodo`: this block exists to
            # add a warning, and a warning system that can take down the
            # command it warns through is worse than no warning.
            log.LOGGER(f"Error collecting operator alerts: {e}.")

    else:
        match sys.argv[1]:

            case "help" | "-h" | "--help":
                from src.commands.help import print_help
                print_help()
                warn_if_not_serving()

            case "logs":
                # Bare: follow forever. `-n <lines>` / `--json`: a bounded tail that exits.
                from src.commands.logs import logs
                ok = logs(main_dir=MAIN_DIR, argv=sys.argv[2:])
                _exit(0 if ok else 1)

            case "status":
                # OVERVIEW as one report (`--json` for one object); bare `nodo` in prose.
                from src.commands.status import status
                ok = status(argv=sys.argv[2:])
                _exit(0 if ok else 1)

            case "config":
                # get/set/append/remove/profile -- the TUI's config transaction, scriptable.
                from src.commands.config_edit import config_command
                ok = config_command(argv=sys.argv[2:])
                _exit(0 if ok else 1)

            case "docs":
                from src.commands.docs import docs
                ok = docs(main_dir=MAIN_DIR, argv=sys.argv[2:])
                _exit(0 if ok else 1)

            case "export":
                if len(sys.argv) < 4:
                    print("Missing export dir. Usage: nodo export <service> <dir> [--raw]")
                    _exit(1)

                if len(sys.argv) > 4 and sys.argv[4] == "--raw":

                    from src.commands.export_raw import export_raw
                    import os

                    # Get the path provided by the user
                    user_path = sys.argv[3]
                    absolute_path = resolve_user_path(user_path)

                    # Create the directory structure if it doesn't exist
                    os.makedirs(os.path.dirname(absolute_path), exist_ok=True)

                    # Call the export_raw function
                    export_raw(service=sys.argv[2], path=absolute_path)
                
                else:
                    from src.commands.export_bee import export_bee
                    import os

                    # Get the path provided by the user
                    user_path = sys.argv[3]
                    absolute_path = resolve_user_path(user_path)

                    # Create the directory structure if it doesn't exist
                    os.makedirs(os.path.dirname(absolute_path), exist_ok=True)

                    # Call the export_bee function
                    export_bee(service=sys.argv[2], path=absolute_path)

            case "import":
                from src.commands.import_bee import import_bee
                import os
                import sys

                # Get the path provided by the user
                user_path = sys.argv[2]
                absolute_path = resolve_user_path(user_path)

                # Check if the file exists
                if not os.path.exists(absolute_path):
                    print(f"Error: The file {absolute_path} does not exist")
                    sys.exit(1)

                # Call the import_bee function
                import_bee(path=absolute_path)

            case "publish":
                from src.commands.publish import publish_command
                import sys

                if len(sys.argv) < 3:
                    print(
                        "Usage: nodo publish <service id|service tag>",
                        flush=True,
                    )
                    sys.exit(1)

                service_ref = sys.argv[2]
                publish_command(service_ref=service_ref)

            case "download":
                from src.commands.download import download_command
                import sys

                if len(sys.argv) < 3:
                    print(
                        "Usage: nodo download <manifest url | .celaut.bee https url> [-o <output dir>]",
                        flush=True,
                    )
                    sys.exit(1)

                manifest_url = sys.argv[2]
                output_dir = None
                if "-o" in sys.argv:
                    try:
                        output_dir = sys.argv[sys.argv.index("-o") + 1]
                    except IndexError:
                        print("Error: -o requires a value", flush=True)
                        sys.exit(1)

                download_command(url=manifest_url, output_dir=output_dir)

            case "get":
                from src.commands.get_service import get_service

                args = sys.argv[2:]
                now = "--now" in args
                if now:
                    args.remove("--now")

                if len(args) != 1:
                    print("Usage: nodo get <service id|service tag> [--now]", flush=True)
                    sys.exit(1)

                get_service(service=args[0], now=now)

            case "integrity":
                from src.commands.integrity import integrity_command
                import sys

                args = sys.argv[2:]
                fix = "--fix" in args
                args = [arg for arg in args if arg != "--fix"]

                if len(args) > 1:
                    print("Usage: nodo integrity [<service id|service tag>] [--fix]", flush=True)
                    sys.exit(1)

                service_ref = args[0] if args else None
                integrity_command(service_ref=service_ref, fix=fix)
                
            case "execute":
                from src.commands.execute import execute, reject_removed_remote_flag
                import sys

                args = sys.argv[2:]
                reject_removed_remote_flag(args)

                envs = {}
                if "-e" in args:
                    # Foreach -e get the subsequent key and value and add to envs dict
                    while "-e" in args:
                        try:
                            e_index = args.index("-e")
                            key = args[e_index + 1]
                            value = args[e_index + 2]
                            envs[key] = value
                            # Remove the processed -e, key, and value from args
                            args = args[:e_index] + args[e_index + 3:]
                        except IndexError:
                            print("Error: -e requires a key and a value", flush=True)
                            sys.exit(1)

                instance_name = None
                if "--name" in args:
                    try:
                        name_index = args.index("--name")
                        instance_name = args[name_index + 1]
                        args = args[:name_index] + args[name_index + 2:]
                    except IndexError:
                        print("Error: --name requires a value", flush=True)
                        sys.exit(1)

                # Without a terminal to ask on, or with --no-input, a missing env var
                # is not asked for: a required one aborts, an optional one is reported.
                no_input = "--no-input" in args and not args.remove("--no-input")

                # Where to keep the signed start receipt (#419), for `nodo receipt verify`.
                receipt_path = None
                if "--receipt" in args:
                    try:
                        receipt_index = args.index("--receipt")
                        receipt_path = args[receipt_index + 1]
                        args = args[:receipt_index] + args[receipt_index + 2:]
                    except IndexError:
                        print("Error: --receipt requires a file path", flush=True)
                        sys.exit(1)

                # What the client pays at the start: an amount (--initial-mu), or a time
                # that the node turns into an amount from its own quote (--for).
                from src.commands.execute import parse_duration
                initial_mu = None
                if "--initial-mu" in args:
                    from src.utils.monetary import parse_to_mu
                    try:
                        mu_index = args.index("--initial-mu")
                        initial_mu = parse_to_mu(args[mu_index + 1])
                        args = args[:mu_index] + args[mu_index + 2:]
                    except IndexError:
                        print("Error: --initial-mu requires an amount", flush=True)
                        sys.exit(1)
                    except ValueError as e:
                        print(f"Error: --initial-mu: {e}", flush=True)
                        sys.exit(1)

                lifetime_seconds = None
                if "--for" in args:
                    try:
                        for_index = args.index("--for")
                        lifetime_seconds = parse_duration(args[for_index + 1])
                        args = args[:for_index] + args[for_index + 2:]
                    except IndexError:
                        print("Error: --for requires a time, such as 30m, 6h or 2d", flush=True)
                        sys.exit(1)
                    except ValueError as e:
                        print(f"Error: --for: {e}", flush=True)
                        sys.exit(1)

                if initial_mu is not None and lifetime_seconds is not None:
                    print("Error: use either --initial-mu or --for, not both", flush=True)
                    sys.exit(1)

                if len(args) != 1:
                    print("Usage: nodo execute [--name instance-name] [-e key value] [--no-input] [--receipt file] [--initial-mu amount | --for time] <service id|service tag|'.celaut' file path>", flush=True)
                    sys.exit(1)

                try:
                    arg = resolve_service_input(args[0])
                except FileNotFoundError as e:
                    print(f"Error: {str(e)}")
                    sys.exit(1)

                started = execute(
                    service=arg,
                    envs=envs,
                    instance_name=instance_name,
                    check_envs=True,
                    ask_envs=sys.stdin.isatty() and not no_input,
                    receipt_path=receipt_path,
                    show_closing=True,
                    initial_mu=initial_mu,
                    lifetime_seconds=lifetime_seconds,
                )
                if not started:
                    _exit(1)

            case "force_execution":
                # Testing/dev only: bypasses execution_balancer and delegates
                # straight to <peer_id>, no cost comparison, no fallback. See
                # `nodo help` -- this is deliberately separate from `execute`.
                from src.commands.force_execution import force_execution
                import sys

                args = sys.argv[2:]

                envs = {}
                if "-e" in args:
                    while "-e" in args:
                        try:
                            e_index = args.index("-e")
                            key = args[e_index + 1]
                            value = args[e_index + 2]
                            envs[key] = value
                            args = args[:e_index] + args[e_index + 3:]
                        except IndexError:
                            print("Error: -e requires a key and a value", flush=True)
                            sys.exit(1)

                instance_name = None
                if "--name" in args:
                    try:
                        name_index = args.index("--name")
                        instance_name = args[name_index + 1]
                        args = args[:name_index] + args[name_index + 2:]
                    except IndexError:
                        print("Error: --name requires a value", flush=True)
                        sys.exit(1)

                no_input = "--no-input" in args and not args.remove("--no-input")

                initial_mu_from_estimate = "--initial-mu-from-estimate" in args \
                    and not args.remove("--initial-mu-from-estimate")

                initial_mu = None
                if "--initial-mu" in args:
                    from src.utils.monetary import parse_to_mu
                    try:
                        mu_index = args.index("--initial-mu")
                        initial_mu = parse_to_mu(args[mu_index + 1])
                        args = args[:mu_index] + args[mu_index + 2:]
                    except IndexError:
                        print("Error: --initial-mu requires an amount", flush=True)
                        sys.exit(1)
                    except ValueError as e:
                        print(f"Error: --initial-mu: {e}", flush=True)
                        sys.exit(1)

                if len(args) != 2:
                    print(
                        "Usage: nodo force_execution <peer_id> [--name instance-name] [-e key value] "
                        "[--initial-mu amount | --initial-mu-from-estimate] "
                        "[--no-input] <service id|service tag|'.celaut' file path>",
                        flush=True,
                    )
                    sys.exit(1)

                try:
                    service_arg = resolve_service_input(args[1])
                except FileNotFoundError as e:
                    print(f"Error: {str(e)}")
                    sys.exit(1)

                started = force_execution(
                    peer_id=args[0],
                    service=service_arg,
                    envs=envs,
                    instance_name=instance_name,
                    check_envs=True,
                    ask_envs=sys.stdin.isatty() and not no_input,
                    initial_mu=initial_mu,
                    initial_mu_from_estimate=initial_mu_from_estimate,
                )
                if not started:
                    _exit(1)

            case "estimate":
                from src.commands.estimate import estimate
                import sys

                try:
                    arg = resolve_service_input(sys.argv[2])
                except FileNotFoundError as e:
                    print(f"Error: {str(e)}")
                    sys.exit(1)

                estimate(service=arg)

            case "service_envs":
                args = sys.argv[2:]
                as_json = "--json" in args and not args.remove("--json")
                if len(args) != 1:
                    print("Usage: nodo service_envs <service id|service tag> [--json]", flush=True)
                    _exit(1)
                from src.commands.service_envs import service_envs_command
                _exit(0 if service_envs_command(service=args[0], as_json=as_json) else 1)

            case "update":
                # A node installed without sudo runs as its operator and updates the
                # same way: install.sh then asks for the root steps it needs. The
                # directory is passed on, or install.sh would update its default.
                import getpass
                from src.utils.privileges import installed_service_user

                try:
                    service_user = installed_service_user()
                except (OSError, ValueError) as e:
                    print(f"Error: {e}")
                    sys.exit(1)
                if os.geteuid() != 0 and service_user != getpass.getuser():
                    print(f"This script requires superuser privileges. Please run: {sudo_rerun()}")
                else:
                    args = sys.argv[2:]
                    if any(a not in ("--check", "--force") for a in args):
                        print("Usage: nodo update [--check] [--force]", flush=True)
                        _exit(1)
                    from src.commands.update import update_command
                    _exit(0 if update_command(INSTALL_DIR, check_only="--check" in args,
                                              force="--force" in args) else 1)

            case "uninstall":
                # uninstall.sh does both modes itself: with sudo it removes all, and
                # without it, it removes what the user owns and offers the root steps.
                # The directory is passed on, as for `update`, and the script starts
                # from /, because it removes the directory it was started from.
                # It asks before it removes anything (--yes skips that), and keeps
                # the wallet mnemonics unless --delete-wallets.
                args = sys.argv[2:]
                if any(a not in ("--yes", "-y", "--no-input", "--delete-wallets", "-h", "--help") for a in args):
                    print("Usage: nodo uninstall [--yes] [--no-input] [--delete-wallets]", flush=True)
                    _exit(1)
                script = os.path.join(INSTALL_DIR, "uninstall.sh")
                if not os.path.isfile(script):
                    print(f"Error: {script} was not found.", flush=True)
                    _exit(1)
                _exit(subprocess.run(
                    ["/bin/bash", script, "--target-dir", INSTALL_DIR, *args],
                    cwd="/",
                ).returncode)

            case "kill":
                args = sys.argv[2:]
                as_json = "--json" in args and not args.remove("--json")
                if len(args) != 1:
                    print("Usage: nodo kill <instance id> [--json]", flush=True)
                    _exit(1)
                from src.commands.kill import kill
                _exit(0 if kill(instance=args[0], as_json=as_json) else 1)

            case "hibernate":
                args = sys.argv[2:]
                as_json = "--json" in args and not args.remove("--json")
                if len(args) != 1:
                    print("Usage: nodo hibernate <instance id> [--json]", flush=True)
                    _exit(1)
                from src.commands.hibernate import hibernate
                _exit(0 if hibernate(instance=args[0], as_json=as_json) else 1)

            case "burnall":
                from src.commands.burnall import burnall
                burnall(argv=sys.argv[2:])

            case "observe":
                from src.commands.observe import observe
                import sys

                args = sys.argv[2:]
                save_path = None
                if "--save" in args:
                    try:
                        save_index = args.index("--save")
                        save_path = resolve_user_path(args[save_index + 1])
                        args = args[:save_index] + args[save_index + 2:]
                    except IndexError:
                        print("Error: --save requires a path", flush=True)
                        sys.exit(1)

                if len(args) != 1:
                    print("Usage: nodo observe <instance id> [--save <path>]", flush=True)
                    sys.exit(1)

                instance = args[0]
                instance_id = resolve_instance_token(reference=instance, allow_uri_fallback=True)

                if not instance_id:
                    print(f"Error: Could not resolve instance reference '{instance}' to a valid instance ID.", flush=True)
                    sys.exit(1)

                observe(instance_id=instance_id, save_path=save_path)

            case "tunnel":
                from src.commands.tunnel import detach, tunnel

                args = sys.argv[2:]
                usage = (
                    "Usage: nodo tunnel <instance id> <slot> [--udp] "
                    "[--listen <port>] [--host <addr>] [--peer <host:port>] "
                    "[--idle <seconds>] [--detach] [--json]"
                )

                as_json = "--json" in args and not args.remove("--json")
                detached = "--detach" in args and not args.remove("--detach")
                udp = "--udp" in args
                if udp:
                    args.remove("--udp")

                valued_flags = {"--listen": None, "--host": None, "--peer": None, "--idle": None}
                try:
                    for flag in valued_flags:
                        if flag not in args:
                            continue
                        index = args.index(flag)
                        valued_flags[flag] = args[index + 1]
                        args = args[:index] + args[index + 2:]
                except IndexError:
                    print(f"Error: missing value for a flag.\n{usage}", flush=True)
                    sys.exit(1)

                if len(args) != 2:
                    print(usage, flush=True)
                    sys.exit(1)

                try:
                    slot = int(args[1])
                    listen_port = int(valued_flags["--listen"]) if valued_flags["--listen"] else None
                    idle_timeout = float(valued_flags["--idle"]) if valued_flags["--idle"] else None
                except ValueError:
                    print(
                        "Error: <slot> and --listen take a port number, --idle takes seconds.",
                        flush=True,
                    )
                    sys.exit(1)

                if detached:
                    # The same arguments, minus --detach/--json, for the background
                    # process; it registers itself and this one reports it.
                    child_args = [a for a in sys.argv[2:] if a not in ("--detach", "--json")]
                    _exit(0 if detach(child_args, as_json=as_json) else 1)

                tunnel_kwargs = {
                    "instance": args[0],
                    "slot": slot,
                    "listen_port": listen_port,
                    "listen_host": valued_flags["--host"] or "127.0.0.1",
                    "peer": valued_flags["--peer"],
                    "udp": udp,
                    "as_json": as_json,
                }
                if idle_timeout is not None:
                    tunnel_kwargs["idle_timeout"] = idle_timeout

                _exit(0 if tunnel(**tunnel_kwargs) else 1)

            case "tunnels":
                from src.commands.tunnels import list_tunnels
                args = sys.argv[2:]
                as_json = "--json" in args and not args.remove("--json")
                usage = (
                    "Usage: nodo tunnels [<tunnel id> | --instance <instance> | --inbound] "
                    "[--json]"
                )
                if "--inbound" in args:
                    args.remove("--inbound")
                    if args:
                        print(usage, flush=True)
                        sys.exit(1)
                    from src.commands.tunnels import list_inbound
                    _exit(0 if list_inbound(as_json=as_json) else 1)
                instance = ""
                if "--instance" in args:
                    index = args.index("--instance")
                    if index + 1 >= len(args):
                        print(usage, flush=True)
                        sys.exit(1)
                    instance = args[index + 1]
                    args = args[:index] + args[index + 2:]
                if len(args) > 1 or (instance and args):
                    print(usage, flush=True)
                    sys.exit(1)
                ok = list_tunnels(
                    reference=args[0] if args else "", as_json=as_json, instance=instance,
                )
                _exit(0 if ok else 1)

            case "tunnel_close":
                from src.commands.tunnels import close_tunnels
                args = sys.argv[2:]
                as_json = "--json" in args and not args.remove("--json")
                close_all = "--all" in args and not args.remove("--all")
                ok = close_tunnels(args, close_all=close_all, as_json=as_json)
                _exit(0 if ok else 1)

            case "increase_deposit":
                from src.commands.modify_deposit import modify_instance_deposit
                modify_instance_deposit(instance=sys.argv[2], amount=sys.argv[3], decrement=False)

            case "decrease_deposit":
                from src.commands.modify_deposit import modify_instance_deposit
                modify_instance_deposit(instance=sys.argv[2], amount=sys.argv[3], decrement=True)

            case "remove":
                from src.commands.remove import remove
                remove(service=sys.argv[2])

            case "tor":
                from src.commands.tor import tor
                sys.exit(tor(argv=sys.argv[2:]))

            case "prune":
                from src.commands.prune import prune
                prune(argv=sys.argv[2:])

            case "inspect":
                from src.commands.inspect_service import inspect_command
                _exit(0 if inspect_command(sys.argv[2:]) else 1)

            case "services":
                from src.commands.services import services_command
                ok = services_command(argv=sys.argv[2:])
                _exit(0 if ok else 1)
            
            case "tag":
                from src.commands.services import modify_tag
                tag = sys.argv[3] if len(sys.argv) == 4 else ""
                modify_tag(service=sys.argv[2], tag=tag)
                
            case 'clients':
                from src.commands.clients import clients_command
                ok = clients_command(argv=sys.argv[2:])
                _exit(0 if ok else 1)
                
            case "peers":
                from src.commands.peers import peers_command
                ok = peers_command(argv=sys.argv[2:])
                _exit(0 if ok else 1)

            case "offer":
                from src.commands.offer import offer_command
                ok = offer_command(argv=sys.argv[2:])
                _exit(0 if ok else 1)

            case "protocol":
                from src.commands.protocol import protocol_command
                ok = protocol_command(argv=sys.argv[2:])
                _exit(0 if ok else 1)

            case "peer_reputation":
                # The TUI's `+`/`-` on PEERS: move our local score of a peer, with an event.
                peer_reputation_args = [a for a in sys.argv[2:] if a != "--json"]
                if len(peer_reputation_args) != 2:
                    print("Usage: nodo peer_reputation <peer_id> <+N|-N> [--json]", flush=True)
                    _exit(1)
                from src.commands.peers import adjust_peer_reputation
                ok = adjust_peer_reputation(
                    peer_id=peer_reputation_args[0], delta=peer_reputation_args[1],
                    as_json="--json" in sys.argv[2:],
                )
                _exit(0 if ok else 1)

            case "instances":
                from src.commands.instances import list_dead_instances, list_instances
                args = sys.argv[2:]
                groupable = "--grouped" in args and not args.remove("--grouped")
                as_json = "--json" in args and not args.remove("--json")
                dead = "--dead" in args and not args.remove("--dead")
                everything = "--all" in args and not args.remove("--all")
                search = " ".join(args)
                ok = list_instances(
                    groupable=groupable, search=search, as_json=as_json,
                    dead=dead, include_dead=everything,
                )
                if everything and not as_json and not dead:
                    print("\nDead instances:\n")
                    list_dead_instances(search=search)
                _exit(0 if ok is not False else 1)

            case "refresh_peers":
                from src.commands.peers import refresh_peers_command
                _exit(0 if refresh_peers_command(sys.argv[2:]) else 1)

            case 'connect':
                if len(sys.argv) < 3:
                    print("Usage: nodo connect <ip:port> | nodo connect --invite <file|->", flush=True)
                    _exit(1)
                if sys.argv[2] == "--invite":
                    if len(sys.argv) < 4:
                        print("Usage: nodo connect --invite <file|->", flush=True)
                        _exit(1)
                    from src.commands.connect import connect_invite
                    _exit(0 if connect_invite(sys.argv[3]) else 1)
                from src.commands.connect import connect
                connect(sys.argv[2])

            case 'invite':
                from src.commands.invite import invite_command
                _exit(0 if invite_command(argv=sys.argv[2:]) else 1)

            case 'disconnect':
                from src.commands.disconnect import disconnect
                disconnect(sys.argv[2])

            case 'submit_reputation':
                # Submitting stores the proof id in config.yaml, from a process that is
                # not the daemon -- so the daemon has to be restarted onto it. See
                # restart_after_config_write.
                config_before = config_digest()
                try:
                    from src.reputation_system.interface import submit_reputation
                    result: bool = submit_reputation(force_submit=True)
                except JavaDependencyMissing as e:
                    print_java_dependency_error(e)
                    _exit(1)
                if result:
                    print("Reputation proof submitted successfully.", flush=True)
                else:
                    print("Failed to submit reputation proof.", flush=True)
                restart_after_config_write(config_before)

            case 'sync_reputation_proof':
                # Reconciling writes the proof id it settled on into config.yaml, so a
                # serving node has to be restarted onto it. See restart_after_config_write.
                config_before = config_digest()
                try:
                    from src.reputation_system.contracts.ergo.proof_validation import sync_reputation_proof_ownership
                    sync_reputation_proof_ownership()
                except JavaDependencyMissing as e:
                    print_java_dependency_error(e)
                    _exit(1)
                restart_after_config_write(config_before)
                
            case 'refresh_ergo_nodes':
                from src.manager.ergo import get_refresh_peers
                get_refresh_peers()

            case 'serve':
                if not is_serving():
                    from src.serve import serve

                    check_integrity_on_serve = bool(env_manager.get("hashing.CHECK_INTEGRITY_ON_SERVE", False))
                    if check_integrity_on_serve:
                        from src.manager.integrity import check_integrity

                        startup_report = check_integrity(fix=True)
                        if startup_report["issues"]:
                            print(
                                f"Integrity startup check found {len(startup_report['issues'])} issue(s). "
                                f"Fixed: {startup_report['fixed']}",
                                flush=True,
                            )

                    _serve(serve)
                else:
                    print("Nodo service is already running in the background. Cannot start serve.", flush=True)

            case 'envs':
                os.system(f"yq . {MAIN_DIR}/config.yaml")

            case 'migrate':
                # Additive only: it never deletes the database (#518). `db:reset` does.
                from src.database.migrate import migrate
                migrate()

            case 'db:reset':
                args = sys.argv[2:]
                if any(a not in ("--yes", "-y") for a in args):
                    print("Usage: nodo db:reset [--yes]", flush=True)
                    _exit(1)
                from src.commands.db_reset import db_reset_command
                _exit(0 if db_reset_command(DATABASE_FILE, assume_yes=bool(args)) else 1)

            case 'storage:prune_blocks':
                args = sys.argv[2:]
                if any(a != "--remove" for a in args):
                    print("Usage: nodo storage:prune_blocks [--remove]", flush=True)
                    _exit(1)
                from src.commands.storage import prune_blocks
                if not prune_blocks(remove=bool(args)):
                    _exit(1)

            case 'test':
                _t = sys.argv[2]
                getattr(__import__(f"tests.{_t}", fromlist=[_t]), _t)()  # Import the test passed on param.

            case 'pack':
                # A project directory (relative to the shell it was typed in) or an
                # https git URL. Every pack is recorded under <main.STORAGE>/packs, so
                # `nodo packs` and the TUI's PACKS page see it; --detach runs it in
                # the background (src/commands/packs.py).
                from src.commands.packs import pack_command
                code = pack_command(sys.argv[2:])
                sys.stdout.flush()
                sys.stderr.flush()
                _exit(code)

            case "packs":
                from src.commands.packs import list_packs
                args = sys.argv[2:]
                as_json = "--json" in args and not args.remove("--json")
                active_only = "--active" in args and not args.remove("--active")
                if len(args) > 1 or (args and args[0].startswith("--")):
                    print("Usage: nodo packs [<pack id>] [--active] [--json]", flush=True)
                    sys.exit(1)
                ok = list_packs(reference=args[0] if args else "", as_json=as_json,
                                active_only=active_only)
                _exit(0 if ok else 1)

            case "pack_cancel":
                from src.commands.packs import cancel_packs
                args = sys.argv[2:]
                as_json = "--json" in args and not args.remove("--json")
                ok = cancel_packs(args, as_json=as_json)
                _exit(0 if ok else 1)

            case "tui":
                # A binary built by CI for this host's target, when there was a
                # release pipeline to watch it, is the normal case; a source
                # checkout compiles once and is a prebuilt from then on. What the
                # binary is NOT allowed to depend on is the invoking shell:
                # resolution goes prebuilt (marker must name this host) ->
                # nodo's own cargo under MAIN_DIR -> install that cargo, and
                # never onto a `cargo` from `$PATH`. See
                # src/utils/rust_toolchain.py and issue #375.
                from src.utils.rust_toolchain import resolve_tui

                tui_binary = resolve_tui(MAIN_DIR)
                if not tui_binary:
                    print(
                        "Could not obtain a TUI binary for this host. See the messages "
                        "above; `nodo doctor` reports the toolchain paths.",
                        flush=True,
                    )
                    sys.exit(1)
                # The binary was compiled on a CI runner, so the checkout path it
                # was built at does not exist here: tell it where config.yaml and
                # docs/ really are.
                tui_env = {
                    **os.environ,
                    "NODO_ROOT": os.path.dirname(os.path.abspath(__file__)),
                }
                sys.exit(subprocess.call([tui_binary], env=tui_env))

            case "ggconf":
                from src.commands.ggconf import generate_gateway_config_dev
                import os
                import sys

                absolute_path = resolve_user_path(sys.argv[2])
                if not os.path.isdir(absolute_path):
                    print(f"Error: The directory {absolute_path} does not exist")
                    sys.exit(1)

                args = sys.argv[3:]
                envs = {}
                if "-e" in args:
                    # Foreach -e get the subsequent key and value and add to envs dict
                    while "-e" in args:
                        try:
                            e_index = args.index("-e")
                            key = args[e_index + 1]
                            value = args[e_index + 2]
                            envs[key] = value
                            # Remove the processed -e, key, and value from args
                            args = args[:e_index] + args[e_index + 3:]
                        except IndexError:
                            print("Error: -e requires a key and a value", flush=True)
                            sys.exit(1)

                generate_gateway_config_dev(path=absolute_path, envs=envs)
                
            case "prune_containers":
                # Check if script is run as root
                if os.geteuid() != 0:
                    print(f"This script requires superuser privileges. Please run: {sudo_rerun()}")
                    exit()
                
                from src.manager.maintain import maintain_vmachines
                maintain_vmachines(debug_mode=True)
                
            case "refresh_clients":
                from src.manager.maintain import maintain_clients, peer_deposits
                maintain_clients(debug_mode=True)
                peer_deposits(debug_mode=True)

            case "tx_history":
                try:
                    from src.commands.tx_history import tx_history
                    tx_history(argv=sys.argv[2:])
                except JavaDependencyMissing as e:
                    print_java_dependency_error(e)
                    _exit(1)

            case "increase_peer_deposit":
                from src.commands.increase_peer_deposit import increase_peer_deposit
                increase_peer_deposit(peer_id=sys.argv[2], amount=sys.argv[3])

            case "credit_client":
                from src.commands.credit_client import credit_client
                credit_client(client_id=sys.argv[2], amount=sys.argv[3], decrement=False)

            case "debit_client":
                from src.commands.credit_client import credit_client
                credit_client(client_id=sys.argv[2], amount=sys.argv[3], decrement=True)

            case "reputation":
                from src.commands.reputation import reputation
                ok = reputation(argv=sys.argv[2:])
                _exit(0 if ok else 1)

            case "earnings":
                from src.commands.history import earnings
                ok = earnings(argv=sys.argv[2:])
                _exit(0 if ok else 1)

            case "energy":
                from src.commands.history import energy
                ok = energy(argv=sys.argv[2:])
                _exit(0 if ok else 1)

            case "schedule":
                from src.commands.history import schedule
                ok = schedule(argv=sys.argv[2:])
                _exit(0 if ok else 1)

            case "donations":
                from src.commands.donations import donations
                ok = donations(argv=sys.argv[2:])
                _exit(0 if ok else 1)

            case "claims":
                from src.commands.claims import claims
                ok = claims(argv=sys.argv[2:])
                _exit(0 if ok else 1)

            case "succession":
                from src.commands.succession import succession
                ok = succession(argv=sys.argv[2:])
                _exit(0 if ok else 1)

            case "resources":
                from src.commands.resources import resources
                ok = resources(argv=sys.argv[2:])
                _exit(0 if ok else 1)

            case "statement":
                from src.commands.statement import statement_command
                ok = statement_command(argv=sys.argv[2:])
                _exit(0 if ok else 1)

            case "receipt":
                from src.commands.receipt import receipt_command
                ok = receipt_command(argv=sys.argv[2:])
                _exit(0 if ok else 1)

            case "pay":
                # The amount is in the asset's own unit -- ERG for Ergo, BTC for
                # Bitcoin, whole SigUSD for that token -- because what moves is an
                # on-chain transfer and the asset denominates it.
                #
                # A payment method is a ledger AND an asset, so the ledger alone is not
                # a selector: one Ergo contract is paid in ERG and in every configured
                # token, at different rates. Naming one is only needed when this node
                # offers more than one, and then it *is* needed -- guessing would move
                # money nobody named.
                try:
                    pay_args, pay_options = take_options(
                        sys.argv[2:], "--payment-method", "--ledger", "--asset"
                    )
                except ValueError as e:
                    print(str(e), flush=True)
                    _exit(1)
                if len(pay_args) < 2:
                    print(
                        "Usage: nodo pay <peer_id> <amount> "
                        "[--payment-method <ledger>:<asset>] [--ledger <name>] "
                        "[--asset <symbol|token id>]",
                        flush=True,
                    )
                    _exit(1)
                try:
                    from src.commands.pay import pay
                    ok = pay(
                        peer_id=pay_args[0], amount=pay_args[1],
                        ledger=pay_options.get("--ledger"),
                        asset=pay_options.get("--asset"),
                        payment_method=pay_options.get("--payment-method"),
                    )
                except JavaDependencyMissing as e:
                    print_java_dependency_error(e)
                    _exit(1)
                _exit(0 if ok else 1)

            case "chat_open":
                # A conversation is always opened by a client against a node: this node
                # is the client, and the peer gives the number. `--message` is the first
                # message; without it the topic is sent.
                chat_open_args, chat_open_opts = take_options(
                    [a for a in sys.argv[2:] if a != "--json"], "--message", "--service")
                if len(chat_open_args) < 2:
                    print(
                        "Usage: nodo chat_open <peer_id> <topic...> [--message body] "
                        "[--service <id|tag>]",
                        flush=True,
                    )
                    _exit(1)
                from src.commands.chat import open_thread
                ok = open_thread(
                    peer_id=chat_open_args[0],
                    topic=" ".join(chat_open_args[1:]),
                    body=chat_open_opts.get("--message"),
                    service=chat_open_opts.get("--service"),
                    as_json="--json" in sys.argv[2:],
                )
                _exit(0 if ok else 1)

            case "chat_reply":
                # `<ref>` is client_id#number. It works on both kinds: it answers a client
                # of this node, or writes to the peer where this node opened it.
                chat_reply_args, chat_reply_service = take_option(sys.argv[2:], "--service")
                if len(chat_reply_args) < (1 if chat_reply_service else 2):
                    print(
                        "Usage: nodo chat_reply <client_id#number> <message...> "
                        "[--service <id|tag>]",
                        flush=True,
                    )
                    _exit(1)
                from src.commands.chat import reply_in_thread
                ok = reply_in_thread(
                    ref=chat_reply_args[0],
                    body=" ".join(chat_reply_args[1:]),
                    service=chat_reply_service,
                )
                _exit(0 if ok else 1)

            case "chat_threads":
                # `nodo chat_threads` lists every conversation; `nodo chat_threads
                # <peer_id>` narrows to one peer's.
                chat_threads_args = [a for a in sys.argv[2:] if a != "--json"]
                from src.commands.chat import list_threads
                ok = list_threads(
                    peer_id=chat_threads_args[0] if chat_threads_args else None,
                    as_json="--json" in sys.argv[2:],
                )
                _exit(0 if ok else 1)

            case "chat_thread":
                # Singular: the messages of one conversation, not the list.
                if len(sys.argv) < 3:
                    print("Usage: nodo chat_thread <client_id#number>", flush=True)
                    _exit(1)
                from src.commands.chat import show_thread
                ok = show_thread(ref=sys.argv[2], as_json="--json" in sys.argv[3:])
                _exit(0 if ok else 1)

            case "chat_close":
                if len(sys.argv) < 3:
                    print("Usage: nodo chat_close <client_id#number>", flush=True)
                    _exit(1)
                from src.commands.chat import close_thread
                ok = close_thread(ref=sys.argv[2])
                _exit(0 if ok else 1)

            case "chat_reopen":
                if len(sys.argv) < 3:
                    print("Usage: nodo chat_reopen <client_id#number>", flush=True)
                    _exit(1)
                from src.commands.chat import reopen_thread
                ok = reopen_thread(ref=sys.argv[2])
                _exit(0 if ok else 1)

            case "chat_export":
                # The conversation as a document with the signatures of the node that
                # keeps it, to show to others. It has no client_id (a credential).
                if len(sys.argv) < 3:
                    print("Usage: nodo chat_export <client_id#number> > conversation.json", flush=True)
                    _exit(1)
                from src.commands.chat import export_thread
                ok = export_thread(ref=sys.argv[2])
                _exit(0 if ok else 1)

            case "chat_verify":
                # Checks an exported conversation. It needs no node and no database.
                if len(sys.argv) < 3:
                    print("Usage: nodo chat_verify <conversation.json>", flush=True)
                    _exit(1)
                from src.commands.chat import verify_thread
                ok = verify_thread(path=sys.argv[2])
                _exit(0 if ok else 1)

            case "chat_sync":
                # Copies the answers of the peers to the conversations that this node
                # opened there. The daemon does it on a timer; this does it now.
                from src.commands.chat import sync_chats
                ok = sync_chats(peer_id=sys.argv[2] if len(sys.argv) > 2 else None)
                _exit(0 if ok else 1)

            case "local_builder":
                # Run buildctl against nodo's rootless builder (the optional local
                # packer's toolchain). Import lazily so this never loads on CH-only
                # nodes that have no builder installed. No privilege check: the
                # builder runs as the invoking user, so sudo would be wrong here.
                from src.utils.buildkit_env import BUILDCTL_COMMAND, BUILDKIT_ENV
                builder_args = sys.argv[2:] if len(sys.argv) > 2 else []
                if not builder_args:
                    print("Usage: nodo local_builder <buildctl command>", flush=True)
                    print("Example: nodo local_builder debug workers", flush=True)
                    print("Example: nodo local_builder du", flush=True)
                    print("\nThis uses nodo's rootless BuildKit builder.", flush=True)
                else:
                    result = subprocess.run(
                        BUILDCTL_COMMAND + builder_args,
                        env=BUILDKIT_ENV,
                    )
                    if result.returncode != 0:
                        sys.exit(result.returncode)

            case "daemon":
                from src.commands.daemon import daemon_command
                subcommand = sys.argv[2] if len(sys.argv) > 2 else None
                # Exit non-zero when the service command did not do what it says, so
                # a caller can tell "restarted" from "printed an error" -- see the
                # docstring on daemon_command.
                if not daemon_command(subcommand=subcommand, main_dir=MAIN_DIR):
                    sys.exit(1)

            case "doctor":
                from src.commands.doctor import doctor_command
                doctor_command(main_dir=INSTALL_DIR)

            case "nat-guide":
                from src.commands.nat_guide import nat_guide
                nat_guide()

            case "firewall-compat":
                from src.commands.firewall_compat import firewall_compat_command
                subcommand = sys.argv[2] if len(sys.argv) > 2 else None
                firewall_compat_command(subcommand=subcommand)

            case "completion":
                # Shell tab-completion for commands and service/instance/peer ids.
                from src.commands.completion import main as completion_main
                os.environ.setdefault("NODO_COMPLETION_DIR", MAIN_DIR)
                os.environ.setdefault("NODO_COMPLETION_PY", sys.executable)
                _exit(completion_main(sys.argv[2:]))

            case other:
                # Never a dead end: point at the catalogue, and at the command
                # the operator most likely meant to type.
                from difflib import get_close_matches
                from src.commands.help import commands

                print(f"Unknown command: {other}", flush=True)
                for suggestion in get_close_matches(other, commands(), n=1):
                    print(f"Did you mean '{suggestion}'?", flush=True)
                print("Run 'nodo help' to see every command.", flush=True)
                sys.exit(1)

    # Hand the console back when a one-shot command finishes. The Ergo / reputation
    # commands (sync_reputation_proof, submit_reputation, tx_history, …)
    # start a JVM through jpype, whose non-daemon threads otherwise keep the
    # interpreter alive and hang the shell after the command has already done its
    # work. `serve` blocks in wait_for_termination() and never reaches here. The atexit
    # handlers of the codebase belong to `serve`, so exit hard; _exit flushes the streams.
    _exit(0)
