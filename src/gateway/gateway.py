import grpc

from src.utils import quantities
from protos import celaut_pb2
from protos import celaut_pb2_grpc
from protos.gateway_bee import rpc_input, rpc_output
from src.database import ledger
from src.database.sql_connection import SQLConnection
from src.gateway.iterables.estimated_cost_iterable import GetServiceEstimatedCostIterable
from src.gateway.iterables.get_object_iterable import GetObjectIterable
from src.gateway.iterables.get_service_iterable import GetServiceIterable
from src.gateway.iterables.observe_iterable import ObserveIterable
from src.gateway.iterables.list_peers_iterable import ListPeersIterable
from src.gateway.iterables.reputation_proofs_iterable import ReputationProofsIterable
from src.gateway.iterables.push_reputation_proof_iterable import PushReputationProofIterable
from src.gateway.iterables.resource_availability_iterable import GetResourceAvailabilityIterable
from src.gateway.iterables.start_service_iterable import StartServiceIterable
from src.utils.contract_xattrs import get_script, get_token_id
from src.utils.payment_protocol import contract_protocol_id, unknown_payer_xattrs
from src.tunneling.rpc_tunnel import (
    TunnelError,
    TunnelExhausted,
    TunnelRefused,
    TunnelUnavailable,
    service_tunnel,
)
from src.gateway.utils import generate_full_node_peer_info
from src.gateway.client_gate import ClientRequired, deposit_account, parse_with_client, parse_with_client_skipping, read_request_skipping, require_caller, require_father, require_valid_bibliography, simple_rpc_timeout_seconds
from src.manager import balance_statement, hibernation, stopping
from src.manager.manager import ALLOW_DEBT, actor_of, add_peer_instance, descends_from_dev_client, modify_deposit, stop_instance, generate_client_or_pow_required, get_internal_service_id_by_uri, spend_mu, \
    hotplug, get_sysresources, associate_client_with_peer
from src.manager.chat import ChatError, get_client_thread, receive_chat_message
from src.manager.metrics import get_client_metrics, get_metrics
from src.manager.networks import NetworkRequestRejected, resolve_network_for_peer
from src.payment_system.exceptions import PaymentNotConfirmed
from src.payment_system.payment_process import (
    generate_deposit_token,
    payment_bibliography_error,
    validate_payment_process,
)
from src.utils import activity_window, dead_instances, policies, receive_limits
from src.utils import logger as log
from src.utils.bee_client import BeeClient, StreamControl
from src.utils.utils import from_amount, get_only_the_ip_from_context, to_amount
from src.utils.config import ConfigManager
from src.utils.network_policy import NetworkPolicyRejection
from src.gateway import unknown_formal
from src.utils.monetary import prices

env_manager = ConfigManager()


sc = SQLConnection()



def _network_names(network, bibliography):
    from src.utils.network_domain import names_of
    return names_of(network, bibliography)

def _tunnel_status(error: TunnelError) -> grpc.StatusCode:
    """The status of a refused tunnel: each class of ``TunnelError`` has its own."""
    if isinstance(error, TunnelRefused):
        return grpc.StatusCode.PERMISSION_DENIED
    if isinstance(error, TunnelExhausted):
        return grpc.StatusCode.RESOURCE_EXHAUSTED
    if isinstance(error, TunnelUnavailable):
        return grpc.StatusCode.UNAVAILABLE
    return grpc.StatusCode.INVALID_ARGUMENT


# How long GenerateClient waits for a binding after it holds the Client. The caller sends
# the binding before the Client, so a binding that is not here yet is rare.
GENERATE_CLIENT_BINDING_GRACE_SECONDS = 0.05


class Gateway(celaut_pb2_grpc.Gateway):

    def GetServiceEstimatedCost(self, request_iterator, context, **kwargs):
        yield from GetServiceEstimatedCostIterable(request_iterator, context)

    def GetResourceAvailability(self, request_iterator, context, **kwargs):
        yield from GetResourceAvailabilityIterable(request_iterator, context)

    def StartService(self, request_iterator, context, **kwargs):
        yield from StartServiceIterable(request_iterator, context)

    def StopService(self, request_iterator, context, **kwargs):
        try:
            log.LOGGER('Stopping instance.')
            request, client_id = parse_with_client(request_iterator, method="StopService")
            token = (request or celaut_pb2.TokenMessage()).token
            log.LOGGER(f'    with id {token}')
            require_father(context, token, client_id)
            # A service that declared a notice is marked to stop at its limit and the tick
            # ends it: this call does not wait, and its refund is 0 (#645).
            refunded_amount = stopping.request_stop(token=token, reason=dead_instances.FATHER_STOP)
            if not refunded_amount: refunded_amount = 0

            log.LOGGER(f'Stop of instance {token} accepted.')
            yield from BeeClient.respond(
                    message_iterator=celaut_pb2.Refund(
                        amount=to_amount(refunded_amount)
                    )
            )
        except ClientRequired:
            raise
        except Exception as e:
            raise Exception('Was imposible stop the service. ' + str(e))

    def ModifyDeposit(self, request_iterator, context, **kwargs):
        try:
            log.LOGGER('Modifying deposit on service.')

            _input, client_id = parse_with_client(request_iterator, method="ModifyDeposit")
            _input = _input or celaut_pb2.ModifyDepositInput()
            require_father(context, _input.service_token, client_id)

            success, message = modify_deposit(
                        amount_mu=from_amount(_input.difference),
                        service_token=_input.service_token,
                    )

            log.LOGGER(f"Message on modify deposit: {message}")

            yield from BeeClient.respond(
                    message_iterator=celaut_pb2.Ack(
                        accepted=success,
                        reason="" if success else message,
                    )
            )
        except ClientRequired:
            raise
        except Exception as e:
            raise Exception('Was imposible stop the service. ' + str(e))

    def GetPeerInfo(self, request_iterator, context, **kwargs):
        # The Signed Peer holds its documents as blocks. The control carries the blocks that
        # the caller holds, so this node does not send them again (issue #371).
        control = StreamControl()
        client_id = BeeClient.parse_one(
            request_iterator, indices=rpc_input("GetPeerInfo"), timeout=simple_rpc_timeout_seconds(),
            control=control, max_inline_size=receive_limits.request_inline_bytes("GetPeerInfo"),
        )
        require_caller(context, client_id.client_id if client_id else "")
        log.LOGGER(f'Request for instance by {context.peer()}')
        gateway_instance = generate_full_node_peer_info()
        control.watch()
        yield from BeeClient.respond(gateway_instance, control=control)

    def ListPeers(self, request_iterator, context, **kwargs):
        yield from ListPeersIterable(request_iterator, context)

    def GetReputationProofs(self, request_iterator, context, **kwargs):
        yield from ReputationProofsIterable(request_iterator, context)

    def PushReputationProof(self, request_iterator, context, **kwargs):
        yield from PushReputationProofIterable(request_iterator, context)

    def GetObject(self, request_iterator, context, **kwargs):
        yield from GetObjectIterable(request_iterator, context)

    def ResolveNetwork(self, request_iterator, context, **kwargs):
        """Answer with the peers this node knows in the communication domain asked for.

        Generic on purpose. A caller holds a ``Service.Network`` and wants it turned
        into addresses; which mechanism does the turning -- a DNS lookup, a chain
        crawl, a published endpoint list -- is this node's business, not the caller's,
        and an RPC per mechanism would have every caller decide in advance which one it
        was holding. ``resolve_network`` already dispatches on the tag, so this exposes
        exactly the function the node runs for its own guests (issue #78).

        **Not a grant, for a peer.** To another node asking as a peer -- the RPC's
        older use, no guest and no firewall of ours involved -- the reply is only
        what this node believes; that caller opens nothing on the strength of it and
        verifies each address the way it verifies one from its own config. A lying
        answer therefore costs the caller a wasted request, which is what makes it
        safe to ask a stranger at all.

        **Bounded by what the caller declared, and a grant, when the caller is one of
        this node's own guests** (issue #385, and the firewall side of it, #404). A
        local instance is identified by its address the same way
        ``ModifyServiceSystemResources`` identifies one, its service spec is read, and
        the requested network has to fit inside a network that spec declares: same
        kind, every key the declaration fixed present and unchanged, keys it left as
        ``${VAR}`` free to fill, new keys free to add. Without that, deferred
        resolution would be a way around the declaration it exists to complete -- a
        guest that declared ``pow:ergo`` pinned to block B could ask here for
        ``pow:ergo`` pinned to nothing. A request that fits is, this time, a grant:
        the addresses returned are also opened in that guest's firewall
        (``networks.grant_resolved_network``), the same rules launch itself would have
        written had this network resolved by then -- deferred resolution otherwise
        told a guest where to go and left it unable to get there. A caller this node
        cannot identify as a local instance has no spec here to be measured against,
        nothing granted, and is answered as before.

        The operator's policy and the no-relaying rule live in
        ``networks.resolve_network_for_peer``, with the reasoning for each -- this is the
        gRPC plumbing around them, and a decision buried in a handler is a decision
        nobody can test.
        """
        # The documents of the request and of the answer are blocks. The reader asks the sender
        # to skip the blocks that this node holds, and stops when it has the request and the
        # Client. The control carries the blocks that the caller holds, so this node does not
        # send them again (issue #371).
        control = StreamControl()
        request, client_id = yield from parse_with_client_skipping(
            request_iterator, method="ResolveNetwork", control=control)

        if request is None or not request.HasField("network"):
            raise Exception("ResolveNetwork needs a Service.Network to resolve.")

        # Gated the same way ModifyServiceSystemResources is: a local instance is
        # exempt (it is measured against its own declaration a few lines below
        # instead), anyone else needs a client_id.
        require_caller(context, client_id)
        require_valid_bibliography(context, request)

        log.LOGGER(
            f"Resolve network request by {context.peer()} for "
            f"{_network_names(request.network, request.bibliography)}"
        )

        try:
            resolution = resolve_network_for_peer(
                request.network,
                bibliography=request.bibliography,
                subject=f"peer {context.peer()}",
                caller_ip=get_only_the_ip_from_context(context_peer=context.peer()),
            )
        except NetworkPolicyRejection as e:
            if e.unknown_formals:
                unknown_formal.refuse(context, f"This node does not reach that network. {e}",
                                      e.unknown_formals)
            raise Exception(f"This node does not reach that network. {e}")
        except NetworkRequestRejected as e:
            # Raised as an Exception like every other refusal in this file, so the
            # caller reads it off the gRPC status the same way it reads a policy
            # rejection. The two are separate sentences because they are separate
            # facts: the operator refuses the domain to anyone, versus this request
            # asks for more than the asking instance declared.
            raise Exception(
                f"That request is not permitted to the asking instance. {e}"
            )

        control.watch()
        yield from BeeClient.respond(resolution, control=control)

    def LocateShare(self, request_iterator, context, **kwargs):
        """Say whether this node holds a network share now (#268).

        A node that launches a member of a network share asks its peers this
        before it places the member, and runs it where the share already is: the
        directory is on one host, and a member on another node would get an empty
        one.

        The request holds the share (``ShareLocationRequest``): the domain with its
        bibliography, the name, the variable and its value. The node compares it by
        structure with its own shares (``shared_filesystems.same_share``). A domain
        that the node does not know is not an error: the node cannot hold the share.
        A request that does not describe a complete share is an error.

        The answer reveals only that a share is in use here. To ask takes the domain
        and the share's name and value, which is what joining the share takes anyway.
        A parent share is never reported.
        """
        # The documents of the domain are blocks. The reader asks the sender to skip the
        # blocks that this node holds, and stops when it has the request and the Client.
        request, client_id = yield from parse_with_client_skipping(
            request_iterator, method="LocateShare")
        require_caller(context, client_id)
        from src.utils.shared_filesystems import NetworkShare
        from src.virtualizers.microvm.shares import holds_same_network_share
        if request is None:
            raise Exception("LocateShare needs a ShareLocationRequest.")
        try:
            share = NetworkShare.from_request(request)
        except ValueError as e:
            raise Exception(f"LocateShare needs a complete network share: {e}.")
        held = holds_same_network_share(share)
        log.LOGGER(f"Locate share request by {context.peer()}: share={share.name!r} "
                   f"key={share.local_key()[:12]} held={held}")
        yield from BeeClient.respond(celaut_pb2.ShareLocation(held=held))

    def IntroducePeer(self, request_iterator, context, **kwargs):
        # DDOS protection (issue #428): the signature check below already stops a
        # forged announcement, but minting a fresh Ed25519 keypair is free, so it
        # never stopped a flood of new, validly-signed ones, each still worth a DB
        # write. A client_id is what makes that expensive to repeat -- see
        # client_gate.require_caller.
        # The Signed Peer holds its documents as blocks. The reader asks the sender to skip
        # the blocks that this node holds, and stops when it has the peer and the Client.
        peer, client_id = yield from parse_with_client_skipping(
            request_iterator, method="IntroducePeer")
        require_caller(context, client_id)

        log.LOGGER('Introduce peer method.')
        # Nobody here chose this peer: it came in over the network. Whether the caller is
        # the subject, a known peer or a stranger, the risk is the same as for a relayed
        # claim, so it is filed as one. Only `nodo connect` or a payment makes it chosen
        # (issue #427).
        peer_id = add_peer_instance(peer=peer, learned_via_gossip=True)

        # An Ack: accepted is true if this node knows the caller now. Refusal is a normal
        # outcome: an announcement that is not a Signed Peer that verifies is turned
        # down (issue #236), and a node that self-announces must not read it as stored.
        yield from BeeClient.respond(celaut_pb2.Ack(
            accepted=bool(peer_id),
            reason="" if peer_id else "the announcement is not a Signed Peer that verifies",
        ))

    def GenerateClient(self, request_iterator, context, **kwargs):
        # The DoS protection this used to only have a TODO for (issue #361): the first
        # clients are free, after which the caller pays in Blake2b. The caller sends a
        # client_seed, a UUID4 that it chooses (issue #727). A Client with no challenge
        # is the first attempt, and on a node still below the free limit that is the
        # whole exchange. A request with no client_seed is refused.
        # A Client, and with it a Signed Client of the caller to bind the client to the
        # caller as a peer. Both are optional.
        # The caller can send them in any order. The Client holds the client_seed,
        # and the PoWRequired answer holds blocks that the caller may hold already. The
        # control carries the skip requests for them (issue #371). A caller that asks for
        # them keeps the request open until the answer ends, so the handler does not read
        # to the end: it stops when it holds the Client.
        control = StreamControl()
        state = {"request": None, "binding": None}

        def handle(message):
            if isinstance(message, celaut_pb2.Client):
                state["request"] = message
            elif isinstance(message, celaut_pb2.Signed):
                state["binding"] = message
            if state["request"] is None:
                return None
            if state["binding"] is not None:
                return 0.0
            # The caller sends the binding first. A binding that is already on its way
            # still gets this short wait. A binding that arrives later is lost. That is
            # acceptable: the binding is opportunistic, and AssociateClient binds the
            # client later.
            return GENERATE_CLIENT_BINDING_GRACE_SECONDS

        yield from read_request_skipping(
            request_iterator, rpc_input("GenerateClient"), control, handle,
            timeout=simple_rpc_timeout_seconds(),
        )
        request, binding = state["request"], state["binding"]
        control.watch()
        yield from BeeClient.respond(
                message_iterator=generate_client_or_pow_required(
                    client_seed=request.client_seed if request else "",
                    challenge=request.challenge if request else "",
                    solution=request.pow_solution if request else "",
                    binding=binding,
                ),
                # A copy: bee-rpc adds its own `0: bytes` entry to whatever it is
                # handed, and this one is a module-level constant shared with the
                # calling side.
                indices=rpc_output("GenerateClient"),
                control=control,
        )

    def AssociateClient(self, request_iterator, context, **kwargs):
        # The deferred half of the binding GenerateClient itself already attempts
        # opportunistically (issue #428): that one only succeeds if peer_id was
        # already known *at mint time*, which a peer introducing itself for the first
        # time cannot be -- IntroducePeer now requires a client_id too, so minting has
        # to happen before it, not after. This RPC is what lets that same client_id
        # get bound once IntroducePeer has actually registered the caller.
        # The Signed Client of the caller (the binding) and the Client that it is for.
        binding, client_id = parse_with_client(request_iterator, method="AssociateClient")
        # The client_id being associated is itself the caller's identity here -- the
        # same one client_gate's rate limiter keys on for every other gated RPC -- so
        # there is nothing else to wrap it in.
        require_caller(context, client_id)

        bound, reason = associate_client_with_peer(client_id=client_id, binding=binding)
        yield from BeeClient.respond(celaut_pb2.Ack(accepted=bound, reason=reason))

    def ModifyServiceSystemResources(self, request_iterator, context, **kwargs):
        log.LOGGER('Request for modify service system resources.')
        request, client_id = parse_with_client(request_iterator, method="ModifyServiceSystemResources")
        request = request or celaut_pb2.ModifyServiceSystemResourcesInput()
        require_valid_bibliography(context, request)
        if request.service_token:
            # The token names the instance, whoever sends it (issue #498). While the
            # father is a client, only that client may use it, as for StopService.
            token = request.service_token
            require_father(context, token, client_id)
            if not sc.internal_instance_exists(id=token):
                raise Exception('This node has no local instance with that token.')
        else:
            caller_ip = get_only_the_ip_from_context(context_peer=context.peer())
            token = get_internal_service_id_by_uri(uri=caller_ip)
            # Two different failures used to share one message. Charging an unknown
            # caller fails because there is nobody to charge, and reporting that as
            # "Error charging" pointed at the price of the call instead of at the fact
            # that the node did not recognise the address it came from -- which is what
            # the caller and the operator need to know, and what they were told for a
            # guest that called in before its instance was registered.
            if not token and not caller_ip:
                raise Exception(
                    'This node cannot tell which instance is asking to change its resources: '
                    f'the caller has no IP address ({context.peer()}).'
                )
            if not token:
                raise Exception(
                    f'No local instance is registered at {caller_ip}, so this node cannot tell '
                    f'which instance is asking to change its resources ({context.peer()}).'
                )
        # A closed node takes no growth and starts nothing (issue #344): neither a resize
        # that asks for more than the instance holds nor a wake by hand. Asked before the
        # instance is charged, so there is nothing to refund. Dev work is exempt, as in
        # `launch_service`. Shrinking and hibernating stay open: they give the machine back.
        # The resources as Quantity, only formals of resources (a formal that the node
        # does not know, or a benchmark, is refused); and the state that it asks for.
        sysreq = quantities.read_resources(
            request.resources, "ModifyServiceSystemResourcesInput.resources",
            bibliography=request.bibliography)
        wanted_state = request.hibernated if request.HasField("hibernated") else None
        if not activity_window.is_open() and not descends_from_dev_client(token):
            action_now = hibernation.plan(token, sysreq, wanted_state)
            if action_now == hibernation.WAKE or (
                    action_now == hibernation.RESIZE
                    and hibernation.is_growth(token, sysreq)):
                reason = activity_window.closed_reason()
                log.LOGGER(f'Refusing to resize {token}: {reason}')
                raise Exception(reason)
        # Who asked: the father when the request names the instance by its token, the
        # instance itself when it asks from inside (no token).
        resize_actor = actor_of(sc.father_of(token) or "") if request.service_token \
            else ledger.ACTOR_INSTANCE
        # The instance that changes pays, not the caller: the holder of a token may be a
        # client with no instance of its own, and the cost of waking stays with the
        # instance that gets it.
        refund_container = []
        if not spend_mu(
                id=token,
                amount_mu=prices().modify_resources_mu,
                refund_function_container=refund_container,
                kind=ledger.RESOURCE_CHANGE,
                detail={"actor": resize_actor},
        ): raise Exception('Error charging for the resource change of ' + context.peer())

        def refuse(message: str):
            try:
                refund_container.pop()()
            except IndexError:
                pass
            raise Exception(message)

        action = hibernation.plan(token, sysreq, wanted_state)
        if action == hibernation.HIBERNATE:
            try:
                hibernation.check_can_hibernate(token)
            except hibernation.HibernationRefused as e:
                refuse(str(e))
            # Answered first: an instance that hibernates itself has to get its reply
            # before the node stops it.
            try:
                yield from BeeClient.respond(message_iterator=hibernation.hibernated_view(token))
            finally:
                try:
                    if request.service_token:
                        # A father asks: the service gets a notice first, if it declared
                        # one, and the tick hibernates it at the limit (#645). An
                        # instance that hibernates itself already knows.
                        stopping.request_hibernation(token)
                    else:
                        hibernation.hibernate_instance(token)
                except Exception as e:
                    log.LOGGER(f'Could not hibernate {token}: {e}')
            return
        if action == hibernation.WAKE:
            try:
                woken = hibernation.wake_instance(token, sysreq)
            except hibernation.HibernationRefused as e:
                refuse(str(e))
            if not woken:
                refuse('The instance could not be woken: it stays hibernated.')
        elif action == hibernation.STAY:
            log.LOGGER(f'{token} is hibernated and the request does not wake it.')
        elif not hotplug(vmachine_id=token, system_requeriments_range=sysreq):
            refuse('Exception on service modify method.')

        yield from BeeClient.respond(
                message_iterator=get_sysresources(id=token)
        )

    def GetService(self, request_iterator, context, **kwargs):
        yield from GetServiceIterable(request_iterator, context)

    def GenerateDepositToken(self, request_iterator, context, *kwargs):
        request = BeeClient.parse_one(
            request_iterator, indices=rpc_input("GenerateDepositToken"), timeout=simple_rpc_timeout_seconds(),
            max_inline_size=receive_limits.request_inline_bytes("GenerateDepositToken"),
        )
        client_id = request.client_id if request else ""
        caller = require_caller(context, client_id)  # caller type = client_id or local_instance_id
        # A client_id, or the token of the calling instance (#630): the account.
        account_id = deposit_account(caller, client_id)
        yield from BeeClient.respond(
                message_iterator=celaut_pb2.TokenMessage(
                    token=generate_deposit_token(account_id=account_id)
                )
        )

    def Payable(self, request_iterator, context, **kwargs):
        log.LOGGER('Request for payment.')
        payment, client_id = yield from parse_with_client_skipping(
            request_iterator, method="Payable")
        require_caller(context, client_id)
        raw_script = get_script(payment.contract)
        # Select the payment validator by the formal of the payment protocol (#671); the
        # raw ErgoTree/propositionBytes travels as ``script`` (never a textual address).
        # A node that does not know the formal has no validator for it, and refuses.
        # The references of the contract index Payment.bibliography, never the files of
        # this node. A bibliography that breaks a rule refuses the payment.
        reason = payment_bibliography_error(payment)
        if reason is not None:
            raise Exception(f'Error: the bibliography of the payment is not valid: {reason}.')
        bibliography = list(payment.bibliography)
        protocol_id = contract_protocol_id(payment.contract, bibliography)
        if not protocol_id:
            raise Exception('Error: the payment contract has no payment protocol.')
        # The formal of the protocol defines the keys that the payer can send. A key that
        # it does not define refuses the payment, before anything is validated.
        unknown = unknown_payer_xattrs(payment.contract.protocol, payment.xattrs)
        if unknown:
            raise Exception(
                f"Error: the payment protocol does not define these xattrs: {', '.join(unknown)}."
            )
        try:
            valid = validate_payment_process(
                amount=from_amount(payment.amount),
                ledger=payment.contract.ledger,
                contract=protocol_id,
                script=raw_script,
                token=payment.deposit_token,
                # Which asset this payment settles in is on the wire and used to be
                # dropped here. It is what says whose debt a donation accrues against:
                # one contract can be paid in a chain's native unit and in a token, and
                # inferring the asset from the ledger cannot tell those apart.
                asset=get_token_id(payment.contract),
                bibliography=bibliography,
                # The values that the payer sends, for a validator that needs them.
                xattrs=payment.xattrs,
            )
        except PaymentNotConfirmed as e:
            # Too early, not invalid (#626): the deposit token stays pending, and the
            # message starts with "Payment not confirmed yet" so the payer can tell.
            context.abort(grpc.StatusCode.FAILED_PRECONDITION, str(e))
            return
        if not valid:
            raise Exception('Error: payment not valid.')
        log.LOGGER('Payment is valid.')
        yield from BeeClient.respond()

    def GetMetrics(self, request_iterator, context, **kwargs):
        yield from BeeClient.respond(
                message_iterator=get_metrics(
                    token=BeeClient.parse_one(
                        request_iterator, indices=rpc_input("GetMetrics"),
                        default=celaut_pb2.TokenMessage(),
                        timeout=simple_rpc_timeout_seconds(),
                        max_inline_size=receive_limits.request_inline_bytes("GetMetrics"),
                    ).token
                ),
                indices=rpc_output("GetMetrics"),
        )

    def GetClientMetrics(self, request_iterator, context, **kwargs):
        """The balance of the caller, which is the client that it sends (issue #597).

        Not ``GetMetrics``: that one takes an instance token, a credential for one
        instance, and gave the balance of a client to anyone who sent a ``client_id``
        where the token goes. Free, unlike ``GetBalanceStatement``, because a client
        reads it on every tick, and one with no balance left must still be able to
        learn that.
        """
        client = BeeClient.parse_one(
            request_iterator, indices=rpc_input("GetClientMetrics"),
            default=celaut_pb2.Client(), timeout=simple_rpc_timeout_seconds(),
            max_inline_size=receive_limits.request_inline_bytes("GetClientMetrics"),
        )
        # A local instance passes ``require_caller`` without a client_id, and is not a
        # client: it has no balance to read here, and no other client's to read.
        if require_caller(context, client.client_id) != client.client_id:
            raise ClientRequired("GetClientMetrics reads the balance of a client.")
        yield from BeeClient.respond(
                message_iterator=get_client_metrics(client_id=client.client_id),
                indices=rpc_output("GetClientMetrics"),
        )

    def GetBalanceStatement(self, request_iterator, context, **kwargs):
        """The movements of the caller's account, or of a child of the caller (#570).

        With ``instance_ref``, the movements of a descendant of that account (#631): the
        node finds it through the links in the chains, and the caller needs no token
        of the descendant.

        The caller is identified as for every gated RPC: a local instance by its
        address, anyone else by its client_id. It pays for the answer, and the charge is
        written before the node answers.
        """
        request, client_id = parse_with_client(request_iterator, method="GetBalanceStatement")
        caller = require_caller(context, client_id)
        request = request or celaut_pb2.BalanceStatementRequest()
        require_valid_bibliography(context, request)
        # A refusal carries a status code of its own: the caller tells "you cannot pay
        # for this" from "this is not yours" from a fault of this node, and only the
        # last says anything about the node.
        try:
            statement = balance_statement.answer(
                caller=caller,
                token=request.token,
                from_seq=request.from_seq,
                to_seq=request.to_seq,
                allow_debt=ALLOW_DEBT,
                instance_ref=request.instance_ref,
                remaining_hops=policies.received_hops(
                    request.policies, policies.PLACE_STATEMENT_REQUEST,
                    "the BalanceStatementRequest", bibliography=request.bibliography),
            )
        except policies.PolicyError as e:
            context.abort(grpc.StatusCode.INVALID_ARGUMENT, f"No balance statement. {e}")
            return
        except ledger.InsufficientBalance as e:
            # The exception names the account that pays by its id. For a local instance
            # that is its own token, which the instance does not get from its father.
            log.LOGGER(f"No balance statement: {e}")
            context.abort(grpc.StatusCode.RESOURCE_EXHAUSTED,
                          "No balance statement. The caller cannot pay for it.")
            return
        except balance_statement.StatementRefused as e:
            context.abort(grpc.StatusCode.PERMISSION_DENIED, f"No balance statement. {e}")
            return
        except ledger.NoSuchAccount:
            # The exception names the account by its id, which can be a token.
            context.abort(grpc.StatusCode.NOT_FOUND,
                          "No balance statement. The account does not exist.")
            return
        except balance_statement.StatementUnavailable as e:
            context.abort(grpc.StatusCode.UNIMPLEMENTED, f"No balance statement. {e}")
            return
        except Exception as e:
            log.LOGGER(f"Error answering a balance statement: {e}")
            context.abort(grpc.StatusCode.INTERNAL, "No balance statement.")
            return
        yield from BeeClient.respond(statement)

    def ServiceTunnel(self, request_iterator, context, **kwargs):
        try:
            # The stream carries the leading handshake, a TunnelRequest (index 1) or a
            # TunnelAddress (index 3, #669), and then the raw payload (index 0). All are parsed in
            # memory — `partitions_message_mode=False` would spill every payload chunk
            # to a temporary file, which no byte pipe can afford. The modes have the
            # keys of the table and no other key: the parser refuses a mode for an
            # index that the table does not have.
            indices = rpc_input("ServiceTunnel")
            conn, relay = service_tunnel(
                iterator=BeeClient.parse(
                    request_iterator,
                    indices=indices,
                    partitions_message_mode={index: True for index in indices},
                ),
                is_active=context.is_active,
                caller=context.peer(),
            )
        except TunnelError as e:
            log.LOGGER(f'Tunnel refused: {e}')
            context.abort(_tunnel_status(e), str(e))
            return

        try:
            yield from BeeClient.respond(
                    message_iterator=relay,
                    indices=rpc_output("ServiceTunnel"),
            )
        except TunnelError as e:
            # A relay to a peer learns the refusal of the next node only when the
            # stream runs (#631). The text is of this node and names no peer.
            log.LOGGER(f'Tunnel stopped by a node below: {e}')
            context.abort(_tunnel_status(e), str(e))
        finally:
            # The socket is opened eagerly inside service_tunnel; guarantee it is
            # released even if serialize_to_buffer bails before the relay
            # generator is ever iterated (its own finally would not run then).
            relay.close()
            try:
                conn.close()
            except OSError:
                pass

    # Observe, Chat and GetChatThread are not RPCs of the Gateway: they are the services
    # celaut.observe.Observe and celaut.chat.Chat (src/gateway/extension_services.py).
