"""
`nodo force_execution <peer_id> <service>` -- testing/dev only.

`nodo execute` never lets the caller pick who runs the service: delegation is
fully automatic (`execution_balancer` queries `local` and every connected peer,
sorts by cost, and `launch_service` tries candidates cheapest-first). That makes
peer-to-peer delegation and tunneling hard to test deterministically.

This command bypasses the balancer and delegates straight to a named peer: no
cost comparison against `local` or any other peer, no cheapest-first fallback
if it fails. It still goes through the normal cost accounting for the
delegated instance (the peer's own `GetServiceEstimatedCost`, `spend_mu`,
`balance_on_other_peer`) -- only peer *selection* is skipped.

The bypass is server-side (`launch_service._force_delegate`), correlated via a
one-time token this command generates and stores against the peer id
(`SQLConnection.set_forced_execution_peer`), sent as this call's
`recursion_guard_token` so the gateway can look it up and consume it. See
`launch_service.py` for why it's keyed by that token and not by client id.
"""
import uuid

from src.utils.utils import to_amount
from protos import celaut_pb2

from src.commands.execute import (
    DEV_CLIENT_FUNDING_MU,
    launch_via_gateway,
    acquire_service,
    complete_envs,
    print_endpoints,
    resolve_service_hash,
)
from src.database.sql_connection import SQLConnection
from src.manager.manager import get_execute_client
from src.utils.hashing import get_configured_hash_id
from src.utils.config import ConfigManager
from src.utils import keyvalue
from src.utils.instance_names import inject_instance_name
from src.payment_system.mu_conversion import matching_payment_system

env_manager = ConfigManager()

CONFIGURED_HASH_ID = get_configured_hash_id(env_manager)

sc = SQLConnection()



def _forced_generator(
    _hash: str,
    token: str,
    local_client_balance_mu: int,
    envs: dict[str, str] | None = None,
    instance_name: str | None = None,
    initial_mu: int | None = None,
):
    try:
        client_id = get_execute_client(amount_mu=local_client_balance_mu)
    except Exception:
        raise RuntimeError("No execute client available.")

    try:
        yield celaut_pb2.Client(client_id=client_id)
        # Correlates this call with the forced-peer hint stored under `token`
        # (see `SQLConnection.set_forced_execution_peer`) -- `RecursionGuard`
        # uses a caller-supplied token as-is rather than generating its own.
        yield celaut_pb2.RecursionGuard(token=token)

        # Without `initial_mu` (the default): `launch_service` uses the `cost` of the price of this node plus
        # its default balance as the amount that the client pays (#563, #577, #636). `delegate_execution` sends the peer that amount
        # less the build of this node, converted to the executor's MU. The client's funding above is
        # a local matter and must not travel as the instance's balance -- charging the
        # client is what it is for.
        # With `initial_mu` (`--initial-mu`, `--initial-mu-from-estimate`): that amount is
        # what the client pays, the builds of this node included (#563).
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

    except Exception as e:
        raise RuntimeError(f"Exception on forcing execution of {_hash[:6]}: {e}") from e


def force_execution(
    peer_id: str,
    service: str,
    envs: dict[str, str] | None = None,
    instance_name: str | None = None,
    check_envs: bool = False,
    ask_envs: bool = False,
    initial_mu: int | None = None,
    initial_mu_from_estimate: bool = False,
) -> bool:
    """Returns False when the service did not start (the cause is already printed)."""
    if initial_mu is not None and initial_mu_from_estimate:
        print("❌ Use either an initial MU or --initial-mu-from-estimate, not both.")
        return False
    if initial_mu is not None and initial_mu <= 0:
        print("❌ The initial MU must be more than zero.")
        return False

    if not sc.peer_exists(peer_id):
        print(f"❌ Peer '{peer_id}' is not connected. Check `nodo peers`.")
        return False

    resolved = resolve_service_hash(service)
    if not resolved:
        if acquire_service(service):
            resolved = resolve_service_hash(service)

    if not resolved:
        print("❌ Service not allowed.")
        return False

    service = resolved

    if check_envs:
        envs = complete_envs(service_hash=service, envs=envs, interactive=ask_envs)
        if envs is None:
            return False

    try:
        matching_payment_system(peer_id, connection=sc)
    except ValueError as exc:
        print(f"❌ Cannot force execution onto peer '{peer_id}': {exc}.")
        return False

    if initial_mu_from_estimate:
        # Same quote and same funding as `nodo estimate` shows: cost + default periods.
        from src.commands.estimate import fetch_quote, suggested_initial_mu
        from src.utils.monetary import format_mu

        quote = fetch_quote(service, announce=False)
        if quote is None:
            return False
        initial_mu = suggested_initial_mu(quote)
        print(f"Initial MU suggested by the node: {format_mu(initial_mu)}")

    token = uuid.uuid4().hex
    sc.set_forced_execution_peer(token=token, peer_id=peer_id)
    try:
        response = launch_via_gateway(
            service=service,
            input_generator=_forced_generator(
                _hash=service,
                token=token,
                local_client_balance_mu=DEV_CLIENT_FUNDING_MU,
                envs=envs,
                instance_name=instance_name,
                initial_mu=initial_mu,
            ),
            success_message=f"🚀 Service forced onto peer {peer_id} successfully!\n",
        )
    finally:
        # Best-effort cleanup: `launch_service` already consumes (pops) the hint
        # on the success path, so this is only ever a real delete when the call
        # never reached it (e.g. the gateway wasn't reachable at all). Harmless
        # either way -- the token is single-use and never read again.
        sc.pop_forced_execution_peer(token)

    if response is None:
        return False

    print_endpoints(response)
    return True
