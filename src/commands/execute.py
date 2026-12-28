import os
import sys
import threading
import time
from typing import Any, Generator
import contextlib
import io

import grpc

from protos import celaut_pb2
from protos import registry_pb2

from src.commands.inspect_service import inspect as inspect_service
from src.utils.bee_client import BeeClient
from src.commands.__by_tag import get_id
from src.core_services.source_application import acquire_service
from src.manager.manager import get_execute_client
from src.identity.grpc_transport import local_channel
from src.utils.hashing import get_configured_hash_id
from src.utils.config import ConfigManager
from src.utils import keyvalue
from src.utils.host_interface import HOST_EXPOSURE_KEY, HostInterfaceUnresolved, resolve_from_config
from src.utils.instance_names import inject_instance_name
from src.utils.registry_errors import ServiceRegistryError
from src.utils import service_envs
from src.utils.utils import load_service_outline, to_amount

env_manager = ConfigManager()

METADATA_REGISTRY = env_manager.get("METADATA_REGISTRY")
REGISTRY = env_manager.get("REGISTRY")
CONFIGURED_HASH_ID = get_configured_hash_id(env_manager)


def resolve_service_hash(service: str) -> str:
    resolved_service = get_id(service)
    service = resolved_service if resolved_service else service

    if os.path.exists(os.path.join(REGISTRY, service)):
        return service

    try:
        for selected in os.listdir(METADATA_REGISTRY):
            with open(os.path.join(METADATA_REGISTRY, selected), "rb") as f:
                metadata = registry_pb2.Metadata()
                metadata.ParseFromString(f.read())
                first_tag = metadata.hashtag.tag[0] if len(metadata.hashtag.tag) > 0 else ""
                if str(first_tag) == str(service):
                    return selected
    except Exception:
        return ""

    return ""


# What the throwaway local dev client is funded with, in *our* MU.
#
# Not a price, and deliberately not an ERG figure: no real money moves for a dev
# client, so this only has to sit comfortably above whatever the node quotes. The
# node funds a start with no `initial_mu` with `cost` (the builds) plus the default
# balance (`start_funding.default_balance_mu`), which the `pricing` config puts in the
# millions of MU per hour. The client pays `initial_mu` and nothing else (#563).
#
# It is emphatically *not* the instance's balance. The node sets `initial_mu` from the
# builds plus the resources actually requested, for `deposits.DEFAULT_INITIAL_PERIODS`
# maintenance periods, and takes the build out of it. When the service is delegated, `delegate_execution` sends
# the peer that amount less the build of this node, in the executor's own MU scale. Passing one
# figure for both -- as this did -- made the quote come out above the very balance meant
# to pay it, and shipped a local MU figure to a peer that reads MU on a different scale.
DEV_CLIENT_FUNDING_MU = 10**12


def generator(
    _hash: str,
    client_funding_mu: int = DEV_CLIENT_FUNDING_MU,
    envs: dict[str, str] | None = None,
    instance_name: str | None = None,
    initial_mu: int | None = None,
) -> Generator[Any, None, None]:
    try:
        client_id = get_execute_client(amount_mu=client_funding_mu)
    except Exception:
        raise RuntimeError("No execute client available.")

    try:
        yield celaut_pb2.Client(client_id=client_id)

        # No initial_mu: the node uses the builds plus a balance that it fills from the
        # requested resources, for deposits.DEFAULT_INITIAL_PERIODS periods, in its own MU.
        # The client pays that amount, and the node takes the build out of it (#563).
        # With initial_mu (`--initial-mu`, `--for`): that amount is what the client pays,
        # the build of this node included, in the MU of this node.
        config = celaut_pb2.Configuration()
        if initial_mu:
            config.initial_mu.CopyFrom(to_amount(initial_mu))
        if envs:
            keyvalue.update(config.environment_variables, {
                k: v.encode() for k, v in envs.items()
            })
        inject_instance_name(config=config, instance_name=instance_name)
        yield config

        yield celaut_pb2.Hash(
                type=CONFIGURED_HASH_ID,
                value=bytes.fromhex(_hash)
            )

        # Don't need to send metadata or service because it's on local.

    except Exception as e:
        raise RuntimeError(f"Exception on executing {_hash[:6]}: {e}") from e


def rocket_animation(stop_event: threading.Event):
    frames = [
        "🚀      ",
        " 🚀     ",
        "  🚀    ",
        "   🚀   ",
        "    🚀  ",
        "     🚀 ",
        "      🚀",
        "     🚀 ",
        "    🚀  ",
        "   🚀   ",
        "  🚀    ",
        " 🚀     ",
    ]

    index = 0
    while not stop_event.is_set():
        frame = frames[index % len(frames)]
        sys.stdout.write(f"\rLaunching service... {frame}")
        sys.stdout.flush()
        time.sleep(0.1)
        index += 1

    sys.stdout.write("\r" + " " * 50 + "\r")
    sys.stdout.flush()


def launch_via_gateway(service: str, input_generator, success_message: str):
    """Run a `StartService` call against this node's own gateway daemon.

    Shared by `execute()` and `force_execution()`: same channel setup,
    launching animation, and friendly error mapping either way -- they only
    differ in how `input_generator` steers peer selection server-side.
    Returns the `ServiceInstance` response, or None (having already printed
    why) on any failure.
    """
    channel = None
    stop_event = threading.Event()
    animation_thread = threading.Thread(
        target=rocket_animation,
        args=(stop_event,),
        daemon=True,
    )
    try:
        channel = local_channel()

        try:
            inspect_service(service)
        except ServiceRegistryError as e:
            stop_event.set()
            print("❌ Failed to read service data during launch service.")
            print(f"Reason: {e}", file=sys.stderr)
            return None
    
        animation_thread.start()

        response = BeeClient.start_service(channel, input_generator)
        stop_event.set()
        animation_thread.join()
        print(success_message)
        return response

    except grpc.RpcError as e:
        stop_event.set()
        if animation_thread.is_alive():
            animation_thread.join()

        status_code = e.code()
        details = e.details()

        FRIENDLY_ERRORS = {
            grpc.StatusCode.NOT_FOUND: "Service not found.",
            grpc.StatusCode.UNAVAILABLE: "Gateway is unavailable.",
            grpc.StatusCode.PERMISSION_DENIED: "Permission denied.",
            grpc.StatusCode.DEADLINE_EXCEEDED: "Request timed out."
        }

        print("❌ Failed to launch service.")
        # With no status of its own (UNKNOWN, for one), the details are the reason.
        # gRPC puts this prefix before the exception of the gateway.
        cause = (details or "").removeprefix("Exception iterating responses: ")
        message = FRIENDLY_ERRORS.get(status_code)
        # On stderr: the TUI shows the first line of stderr for a command that fails.
        print(f"Reason: {message or cause or 'The gateway gave no reason.'}", file=sys.stderr)

        if message and details:
            print(f"Details: {details}")

        return None

    except Exception as e:
        stop_event.set()
        if animation_thread.is_alive():
            animation_thread.join()
        print("❌ Unexpected error while launching service.")
        print(f"Reason: {e}", file=sys.stderr)
        return None
    finally:
        if channel is not None:
            channel.close()


_DURATION_UNITS = {"s": 1, "m": 60, "h": 3600, "d": 86400}


def parse_duration(text: str) -> int:
    """Seconds of a time such as ``90m``, ``6h``, ``2d`` or ``1h30m``. ``ValueError`` if not.

    A unit (``s``, ``m``, ``h``, ``d``) is required on every part: ``30`` alone is refused,
    so that nobody has to guess whether it is minutes or seconds.
    """
    import re
    text = (text or "").strip().lower()
    if not re.fullmatch(r"(\d+[smhd])+", text):
        raise ValueError(f"'{text}' is not a time; use a number and a unit, such as 30m, 6h, 2d or 1h30m")
    total = sum(int(n) * _DURATION_UNITS[u] for n, u in re.findall(r"(\d+)([smhd])", text))
    if total <= 0:
        raise ValueError("the time must be more than zero")
    return total


def format_duration(seconds: int) -> str:
    """``parse_duration`` backwards: 5400 is ``1h30m``."""
    seconds = int(seconds)
    parts = []
    for unit, size in (("d", 86400), ("h", 3600), ("m", 60), ("s", 1)):
        n, seconds = divmod(seconds, size)
        if n:
            parts.append(f"{n}{unit}")
    return "".join(parts) or "0s"


#: `execute --remote` is gone (#437): the address `execute` hands back is only
#: meaningful on the machine that ran it, and `nodo tunnel` is the one way to reach
#: an instance from anywhere else. Refused loudly rather than ignored, so a script
#: still passing it learns why instead of getting a loopback address that looks right.
REMOVED_REMOTE_FLAG_ERROR = (
    "Error: `nodo execute --remote` was removed. The address `execute` prints is only "
    "reachable from this host; to reach the instance from elsewhere use "
    "`nodo tunnel <instance> <slot> --peer <node address>:<gateway port>` "
    "(see docs/TUNNELING.md). To have `execute` also publish on this host's own "
    f"interface, set {HOST_EXPOSURE_KEY}."
)


def reject_removed_remote_flag(args: list[str]) -> None:
    """Exit with ``REMOVED_REMOTE_FLAG_ERROR`` if ``args`` still carries `--remote`."""
    if "--remote" in args:
        print(REMOVED_REMOTE_FLAG_ERROR, flush=True)
        sys.exit(1)


def save_start_receipt(response, path: str) -> None:
    """Keep the start receipt of ``response`` in ``path`` (one JSON line, appended)."""
    if not response.HasField("receipt"):
        print("⚠️  The node gave no start receipt.", flush=True)
        return
    from src.commands.receipt import write_receipt
    try:
        write_receipt(path, response.receipt)
    except OSError as e:
        # The instance runs, and the node does not keep the receipt: print it, so that
        # the client does not lose it.
        import json
        from src.identity.execution_receipt import to_json_dict
        print(f"⚠️  Cannot write the start receipt to {path}: {e}. Keep this line "
              f"in a file for `nodo receipt verify`:", flush=True)
        print(json.dumps(to_json_dict(response.receipt), sort_keys=True), flush=True)
        return
    print(f"\n🧾 Start receipt saved to {path} (check it with: nodo receipt verify {path} "
          f"--token {response.token}).", flush=True)


def print_endpoints(response) -> None:
    """Print the addresses (if any) of the ports a `ServiceInstance` response exposes."""
    endpoints: list[str] = []
    for slot in response.instance.api.slot:
        # TODO(#802): print the link ``http://`` for a port that speaks HTTP. A descriptor
        # has no tags, and the contract has no descriptor of HTTP to compare with, so the
        # node cannot tell which port speaks it. Print the address with no scheme until
        # there is a rule.
        for _exp in response.instance.uri_slot:
            if _exp.internal_port == slot.port:
                for _uri in _exp.uri:
                    endpoints.append(f"{_uri.ip}:{_uri.port}")
                break

    if endpoints:
        print("🌐 Endpoints available:\n")
        for endpoint in endpoints:
            print(f"  • {endpoint}")
    else:
        print("No endpoints available")


def print_host_exposure_note(response) -> None:
    """With ``HOST_EXPOSURE_KEY`` on, say whether the instance made it onto the host interface.

    The gateway resolves the address from the same config this process reads, so the
    CLI re-resolves it to tell a published instance (its URIs carry that address)
    from one that stayed internal -- and says why, instead of letting an internal
    address pass for a host one.
    """
    if not env_manager.get(HOST_EXPOSURE_KEY, False) or not response.instance.uri_slot:
        return
    advertised = {uri.ip for uri_slot in response.instance.uri_slot for uri in uri_slot.uri}
    try:
        host_ip = resolve_from_config(env_manager.get)
    except HostInterfaceUnresolved as e:
        reason = f"no host interface address resolves ({e}); set network.EXTERNAL_INTERFACE or network.PUBLIC_IP"
    else:
        if host_ip in advertised:
            print(f"\n  Published on this host's interface ({host_ip}) by {HOST_EXPOSURE_KEY}.")
            return
        reason = "the gateway kept it internal (see the gateway log)"

    slot = next((uri_slot.internal_port for uri_slot in response.instance.uri_slot), "<slot>")
    token = response.token or "<instance>"
    print(
        f"\n  Warning: {HOST_EXPOSURE_KEY} is on, but the instance was not published on "
        f"this host's interface: {reason}.\n"
        "  The address above is internal to the node's host. To reach the instance from "
        "elsewhere:\n"
        f"      nodo tunnel {token} {slot} --peer <node address>:<gateway port>"
    )


def _describe_env(spec: service_envs.EnvSpec) -> str:
    lines = [f"  {spec.name}"]
    if spec.tags:
        lines.append(f"    format: {', '.join(spec.tags)}")
    if spec.description:
        lines.append(f"    {spec.description}")
    return "\n".join(lines)


def complete_envs(
    service_hash: str,
    envs: dict[str, str] | None,
    interactive: bool,
) -> dict[str, str] | None:
    """``envs`` plus whatever the service declares and the caller left out, or None to abort.

    Interactive: asks for each missing variable, one by one; Enter leaves it unset. The
    node does not say which ones the service needs, so none is forced. Otherwise nothing
    is asked and the missing ones are reported.

    Values are never printed, only names: one of them may be a secret.
    """
    envs = dict(envs or {})
    try:
        specs = service_envs.env_specs(load_service_outline(service_hash=service_hash))
    except ServiceRegistryError:
        # The launch reports why the spec cannot be read; the check has nothing to say.
        return envs

    missing = service_envs.missing_envs(specs, envs)
    if not missing:
        return envs

    if not interactive:
        print(
            f"⚠️  Env vars not given, so not set: {', '.join(spec.name for spec in missing)}. "
            "The service may not work without them. Give each with -e <key> <value>.",
            flush=True,
        )
        return envs

    print("The service declares env vars that were not given with -e. Enter leaves one unset:", flush=True)
    skipped = []
    for index, spec in enumerate(missing, start=1):
        print(f"[{index}/{len(missing)}]", flush=True)
        print(_describe_env(spec), flush=True)
        try:
            value = input(f"  {spec.name} = ")
        except (EOFError, KeyboardInterrupt):
            print("\n❌ Cancelled.", flush=True)
            return None
        if value == "":
            skipped.append(spec.name)
        else:
            envs[spec.name] = value
    if skipped:
        print(f"⚠️  Not set: {', '.join(skipped)}. The service may not work without them.", flush=True)
    return envs


def execute(
    service: str,
    envs: dict[str, str] | None = None,
    instance_name: str | None = None,
    silent: bool = False,
    check_envs: bool = False,
    ask_envs: bool = False,
    receipt_path: str | None = None,
    show_closing: bool = False,
    initial_mu: int | None = None,
    lifetime_seconds: int | None = None,
) -> bool:
    """Launch ``service`` through this node's gateway.

    ``show_closing`` prints what this node does at closing time before the launch (#344).
    Only `nodo execute` asks for it: ``core_services.runtime`` calls this from inside the
    node, and it must not ask its own gateway for a price.

    ``receipt_path``, when given, gets the signed start receipt (#419) as one JSON line,
    the shape ``nodo receipt verify`` reads.

    ``check_envs`` compares ``envs`` with the variables the service declares
    (:func:`complete_envs`), asking for the missing ones when ``ask_envs`` is set. Both
    are off by default so a programmatic caller (``core_services.runtime``) launches
    exactly as before; ``nodo execute`` turns them on.

    ``initial_mu`` is what the client pays at the start, in MU (``--initial-mu``).
    ``lifetime_seconds`` (``--for``) asks this node for its quote and funds the start for
    that time: the ``initial_mu`` is the one that ``nodo estimate`` suggests for that many
    maintenance periods. It is a budget, not a promise of a life: the node can stop the
    instance for a cause that is not the balance. The two do not go together.

    Returns False when the service did not start (the cause is already printed).
    """
    if initial_mu is not None and lifetime_seconds is not None:
        print("❌ Use either --initial-mu or --for, not both.")
        return False
    if initial_mu is not None and initial_mu <= 0:
        print("❌ The initial MU must be more than zero.")
        return False
    if lifetime_seconds is not None and lifetime_seconds <= 0:
        print("❌ The time of --for must be more than zero.")
        return False

    sink = open(os.devnull, "w") if silent else None

    try:
        resolved = resolve_service_hash(service)
        if not resolved:
            # The service isn't in the local registry. Before refusing, try to acquire it:
            # first from the known peers, then through the 'source-application' core
            # service, which maps the requested service id to its published sources and
            # downloads it via the existing download/import path. If neither provides it,
            # we fall through to the error below.
            if acquire_service(service):
                resolved = resolve_service_hash(service)

        if not resolved:
            print("❌ Service not allowed.", file=sys.stderr)
            return False

        service = resolved

        if check_envs:
            envs = complete_envs(service_hash=service, envs=envs, interactive=ask_envs)
            if envs is None:
                return False

        if lifetime_seconds is not None:
            # The same quote and the same funding as `nodo estimate`, for that time.
            from src.commands.estimate import fetch_quote, initial_mu_for_seconds, periods_for_seconds
            from src.utils.monetary import format_mu

            quote = fetch_quote(service, announce=False)
            if quote is None:
                return False
            initial_mu = initial_mu_for_seconds(quote, lifetime_seconds)
            print(
                f"Initial MU for {format_duration(lifetime_seconds)} "
                f"({periods_for_seconds(quote, lifetime_seconds)} maintenance periods): "
                f"{format_mu(initial_mu)}",
                flush=True,
            )

        # What this node does at closing time, before the launch (#344). Never a reason
        # to stop the launch.
        if show_closing and not silent:
            from src.commands.closing_display import print_closing_before_launch
            print_closing_before_launch(service)

        response = launch_via_gateway(
            service=service,
            input_generator=generator(
                _hash=service,
                envs=envs,
                instance_name=instance_name,
                initial_mu=initial_mu,
            ),
            success_message="🚀 Service launched successfully!\n",
        )
        if response is None:
            return False

        print_endpoints(response)
        print_host_exposure_note(response)
        if receipt_path:
            save_start_receipt(response, receipt_path)
        return True

    finally:
        if sink:
            sink.close()