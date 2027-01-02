import math
import time
import secrets
from typing import Callable, List, Optional, Tuple

import grpc

from src.utils.bee_client import BeeClient
from src.utils.config import ConfigManager

from protos import celaut_pb2 as celaut, celaut_pb2
from src.database import ledger
from src.gateway import nothing_ran
from src.manager import balance_statement, orphan_starts, statement_check
from src.manager.manager import get_client_id_on_other_peer
from src.manager.metrics import balance_on_other_peer, instance_balance_on_peer, refresh_balance_on_peer
from src.database.sql_connection import SQLConnection
from src.gateway.launcher.failed_start import InstanceStillRuns
from src.tunneling import delegated_endpoints
from src.utils import descriptor_blocks, descriptor_file, start_ref, utils, logger as log
from src.identity.grpc_transport import peer_channel
from src.utils.monetary import format_mu
from src.payment_system.mu_conversion import (
    configuration_for_peer,
    convert_mu,
    matching_payment_system,
)
from src.utils.cost_functions.delegated_price import priced_shape
from src.utils.cost_functions import signed_offer
from src.utils.cost_functions.peer_quotes import maintenance_terms
from src.utils.cost_functions.start_funding import StartAmountTooSmall
from src.utils.instance_names import extract_instance_name
from src.virtualizers.architecture import get_arch_tag
from src.utils.short_key import short_key


env_manager = ConfigManager()
START_SERVICE_ON_PEER_TIMEOUT = int(env_manager.get("START_SERVICE_ON_PEER_TIMEOUT"))


def _publish_locally_if_needed(
        external_token: str,
        peer: str,
        instance: celaut_pb2.Instance,
        father_id: str,
        father_ip: str,
) -> celaut_pb2.Instance:
    """Return the instance to hand to our client, tunnelled through us if needed."""
    if not delegated_endpoints.should_tunnel(instance):
        return instance

    advertise_ip = delegated_endpoints.advertise_ip_for(father_id=father_id, father_ip=father_ip)
    if not advertise_ip:
        log.LOGGER(
            'Delegated instance needs a local tunnel endpoint but no address of ours '
            f'is usable for {father_id or father_ip}; handing over the peer addresses.'
        )
        return instance

    try:
        peer_gateway = next(utils.generate_uris_by_peer_id(peer))
    except StopIteration:
        log.LOGGER(f'No reachable gateway address for peer {short_key(peer)}; cannot tunnel.')
        return instance

    return delegated_endpoints.publish(
        token=external_token,
        peer_gateway=peer_gateway,
        instance=instance,
        bind_ip=advertise_ip,
        peer_id=peer,
    )


def _mu(amount) -> int:
    """A configuration or quote field as a whole number of MU. Unset fields read as zero.

    `Amount.n` is a string, and a message that leaves the field out carries the empty
    one rather than a zero -- which `from_amount` cannot parse. The same reading
    `estimated_cost_for_local` takes of the same field.
    """
    return int(amount.n or 0)


def _connect(channel) -> None:
    """Wait for ``channel`` to connect. A channel connects only at its first call, and a
    failure there does not say whether the peer got the request. Raises while nothing is
    sent, and then closes the channel."""
    ready = grpc.channel_ready_future(channel)
    try:
        ready.result(timeout=statement_check.peer_call_timeout())
    except grpc.FutureTimeoutError:
        # Without this, gRPC keeps a thread that connects again and again to the peer.
        ready.cancel()
        channel.close()
        raise ConnectionError('Launch service error: cannot connect to the peer.') from None


def _stop_on_peer(peer: str, external_token: str, client_id: str) -> bool:
    """Stop a child that ``peer`` started and that this node will not keep.

    The father got an error, so nobody holds this instance. Left alone it
    would run on the MU that this node sent until they ran out. The peer writes what it
    leaves in our account as a ``refund`` of the ``child_start``. ``client_id`` is ours on
    that peer, the father of the child there. True when the peer stopped it. Never raises:
    the start has failed already, and this is only the cleanup of it.
    """
    try:
        BeeClient.stop_service(peer_channel(peer), token=external_token, client_id=client_id)
        return True
    except Exception as e:
        log.LOGGER(f"Could not stop the child {external_token[:8]} that {short_key(peer)} started: {e}")
        return False


def _child_balance_on_peer(peer: str, external_token: str) -> Optional[int]:
    """The balance that ``peer`` reports for the child after the start, in its own MU."""
    try:
        return int(instance_balance_on_peer(peer_id=peer, token=external_token))
    except Exception as e:
        log.LOGGER(f'Cannot read the balance of the child {external_token[:8]} on {short_key(peer)}: {e}')
        return None


def _check_start(peer: str, client_id: str, external_token: str,
                 started_at: Optional[float] = None
                 ) -> Tuple[Optional[int], Optional[dict], Optional[tuple]]:
    """Read the statement of the new child on ``peer`` and check its chain (#570).

    ``started_at`` is when this node asked the peer to start the child: the account was
    written after that, and a build may take minutes before ``StartService`` answers.

    Returns the balance of the child there, in the MU of the peer, the mark that the
    maintenance tick goes on from: ``seq``, ``hash`` and ``ts``, and the quote that the
    peer signed in the ``start`` movement of the child (#652): ``(columns, page)``, the
    columns of the row (``statement_check.signed_quote_row``) and the serialized page.
    The mark is None when the statement could not be used, and the balance then comes
    from ``GetMetrics``. The quote is None when the peer signed none.

    A statement that does not start from the genesis of the account, or that does not
    come from a peer that just answered ``StartService``, costs the peer the penalty for
    a statement that does not add up. A peer that answers ``UNIMPLEMENTED`` (it
    delegated the child on) or that refuses for lack of balance that our balance, read
    again, does not pay for, costs it nothing. What the start took is not judged: the child holds
    what is left of what was sent, and whoever runs the child is who pays the build. The
    start goes on in both cases: the child runs.
    """
    # The read asks for no more than our balance on the peer pays for: what the start left
    # may be little, and a refusal for lack of balance is then not the peer's fault. The
    # balance is never less than the one that the peer signed, less what this node caused
    # since (``statement_check.signed_floor``).
    try:
        rows_asked = statement_check.page_rows(
            max(refresh_balance_on_peer(peer), statement_check.floor_on(peer, SQLConnection())),
            statement_check.stored_rates(peer))
    except Exception as e:
        log.LOGGER(f'Cannot read our balance on {short_key(peer)} to read the statement of the child: {e}')
        rows_asked = 0
    if rows_asked <= 0:
        return _child_balance_on_peer(peer, external_token), None, None
    try:
        statement = statement_check.read(
            peer, client_id, token=external_token, from_seq=1, rows=rows_asked)
    except Exception as e:
        statement_check.penalise_no_statement(
            peer, external_token, e, seq=1, child=True,
            pays=lambda: statement_check.still_pays(
                peer, rows_asked, statement_check.floor_on(peer, SQLConnection())))
        return _child_balance_on_peer(peer, external_token), None, None

    # A new account: its movement 1 hangs from its genesis.
    now = time.time()
    start = statement_check.Mark.new_account(
        external_token, ts=now if started_at is None else started_at)
    chain = statement_check.verify_chain(statement, start, now=now, from_seq=1)
    if chain.rows is None:
        statement_check.penalise_chain(peer, external_token, chain, 1, statement=statement)
        return _child_balance_on_peer(peer, external_token), None, None

    new = statement_check.mark_after(chain, statement, start)
    mark = {"seq": new.seq, "hash": new.hash, "ts": new.ts} if chain.rows else None
    columns = statement_check.signed_quote_row(chain.rows[0]) if chain.rows else None
    from src.identity.statement_signature import page_bytes
    signed = (columns, page_bytes(statement)) if columns else None
    return statement_check.number_of(statement.balance), mark, signed


_FIGURES = ("init_maintenance_cost", "max_maintenance_cost")


#: The seconds that an offer must have left for this node to send it with the start: the
#: peer checks its time when it begins the start.
MIN_OFFER_REMAINING_SECONDS = 2


def stricter_quote(offered: Optional[dict], signed: dict, kept: bool = False) -> tuple:
    """``(columns, notes)``: the ``quote_*`` columns that the maintenance of the child is
    checked against, from the offer that the peer made before the start (``offered``,
    ``peer_quotes.maintenance_terms``) and the quote that it signed in the ``start``
    movement (``signed``, ``statement_check.signed_quote_row``).

    The signed quote must never loosen the offer: the peer won the sort on the offer, so a
    peer that signs ``price_bounded`` false, a higher figure or an earlier close would turn
    off the check against itself. Each term keeps the stricter value:

    * bounded when either is bounded, with the smaller volatility of the two;
    * each figure is the signed one, but at most the offered one times ``1 + v`` (the price
      can move between the quote and the launch, and ``v`` is that room). With another loop
      length the figures are not comparable, and the offered terms stay. When the offer is
      a commitment that this node sent with the start (``kept``, #657), the peer keeps its
      price until the time of the offer, so there is no room: each figure is at most the
      offered one;
    * the close is the later ``closes_at`` of the two, and its ``on_close``.

    The evidence of a fault can still be the signed quote, because the signed ``start``
    page holds it and binds the peer. ``notes`` says what was made stricter."""
    columns = dict(signed)
    notes: List[str] = []
    if not offered or not offered.get("price_bounded"):
        return columns, notes

    if not signed.get("quote_price_bounded"):
        notes.append("signed price_bounded false after a bounded offer")
    signed_v = signed.get("quote_price_volatility")
    offered_v = offered.get("price_volatility")
    if signed.get("quote_price_bounded") and signed_v is not None and offered_v is not None \
            and float(signed_v) <= float(offered_v):
        pass  # The signed bound is the stricter.
    else:
        columns["quote_price_volatility"] = offered_v
        columns["quote_volatility_period_seconds"] = offered.get("volatility_period_seconds")
    columns["quote_price_bounded"] = 1

    same_loop = signed.get("quote_maintenance_seconds_loop") == offered.get("maintenance_seconds_loop")
    room = 1.0 if kept else 1.0 + float(offered_v or 0.0)
    for key in _FIGURES:
        before, now = offered.get(key), signed.get(f"quote_{key}")
        if before is None:
            continue
        if not same_loop or now is None:
            columns[f"quote_{key}"] = before
            continue
        cap = math.ceil(int(before) * room)
        if int(now) > cap:
            notes.append(f"signed {key} {now}, above the {before} that it quoted "
                         f"(held to {cap})")
        columns[f"quote_{key}"] = min(int(now), cap)
    if not same_loop:
        columns["quote_maintenance_seconds_loop"] = offered.get("maintenance_seconds_loop")
        notes.append("signed another loop length than it quoted")

    offered_close = int(offered.get("closes_at") or 0)
    signed_close = int(signed.get("quote_closes_at") or 0)
    if offered_close and signed_close < offered_close:
        columns["quote_closes_at"] = offered_close
        columns["quote_on_close"] = offered.get("on_close")
        notes.append("signed an earlier close than it quoted")
    return columns, notes


def _keep_signed_start(peer: str, external_token: str,
                       peer_quote: Optional[celaut_pb2.EstimatedCost],
                       columns: dict, page: bytes, kept: bool = False) -> None:
    """Keep the quote that ``peer`` signed in the ``start`` movement of the child, and its
    page (#652). The signed page binds the peer, so a fault against it can be proved to
    other nodes. The maintenance of the child is checked against the stricter of that quote
    and the offer that the peer sent before the start (``stricter_quote``), so the signed
    quote cannot turn off the check against the peer. Never raises.

    ``kept`` says that this node sent the offer with the start. The date of the start is
    from the peer, so it does not change that."""
    try:
        held, notes = stricter_quote(maintenance_terms(peer_quote), columns, kept=kept)
        for note in notes:
            log.LOGGER(f"{short_key(peer)}, child {external_token[:8]}: {note}.")
        SQLConnection().set_delegated_signed_start(external_token, held, page)
    except Exception as e:
        log.LOGGER(f"Cannot keep the signed quote of the child {external_token[:8]} on {short_key(peer)}: {e}")


def delegate_execution(
                        service_id: str,
                        peer: str,
                        father_id: str,
                        metadata, config,
                        recursion_guard_token,
                        refund_container: List[Callable],
                        father_ip: str = "",
                        own_build_mu: int = 0,
                        peer_build_mu: int = 0,
                        build_paid_mu: int = 0,
                        service: Optional[celaut.Service] = None,
                        peer_quote: Optional[celaut_pb2.EstimatedCost] = None,
                        send_offer: bool = True,
                   ) -> celaut_pb2.ServiceInstance:
    """Run this service on ``peer`` and open the child's local account.

    ``config.initial_mu`` is what the father paid, in local MU (#563). The child is
    charged what this node advertises (#577), as a local one is: this node keeps its own
    build, ``own_build_mu``, and the rest is the balance of the child. That balance is what
    the father can get back. This node sends the peer that balance plus ``build_paid_mu``,
    the part of its own build that pays the build of the peer
    (``launch_service._build_paid_to_peer``), in the MU of the peer. The peer takes its own
    build from it, ``peer_build_mu`` as it quoted it (its ``cost``: its build and the
    builds of the initial children, no balance, #636), in local MU, and the rest is the
    balance of the child there. So the build of the peer does not come out of the balance
    of the father. The account of the child here
    opens with the ``start`` and the ``build`` of this node, and shows nothing of the
    peer.

    ``service`` gives the shape that the maintenance tick prices the child by
    (``delegated_price.priced_shape``).

    ``peer_quote`` is the quote of the peer for this start, as the peer sent it, in its
    MU (``peer_quotes.signed``). Its maintenance figures go on the row, not converted:
    the tick checks the charge of the peer against them (#567). None: the row has no
    quote, and that charge is not checked. It also goes with the start as the offer, but
    not with ``send_offer`` false: another launch sent it already (#821). Then the peer is
    not held to it with no room.

    The balance of the child on the peer comes from its statement (#570), which also
    shows what the peer took for the start: ``_check_start`` checks it, and the mark it
    returns is where the tick goes on from. It is what the peer charges this node, and the
    margin of the delegation is what the child is charged less that.

    A start that fails gives the charge back, and another candidate can be tried, only
    when nothing ran for sure: the request was not sent, or the peer says that it started
    no instance (``nothing_ran``). Else the charge stays (#852), and it raises
    ``InstanceStillRuns``: no other candidate is tried, because it would charge again.

    The start goes with a new reference of this node (#578). When the peer does not
    answer in time, it is asked again with the same reference and a short deadline, and
    the child that it started, if any, is stopped: the father already got an error. If
    that fails too, the check of our account on the peer finds the ``child_start`` of
    the reference and does the same (``orphan_starts``). It does so too for a child whose
    token this node got, that it did not record, and that the peer did not stop (#992).
    """
    # The token of the child once the peer has started it.
    external_token: Optional[str] = None
    client_id: Optional[str] = None
    reference = start_ref.new()
    reference_hex = reference.hex()
    attempted = False
    # The row of the child is written: the tick, and not ``orphan_starts``, looks after it.
    recorded = False
    try:
        log.LOGGER('The service is launched on node ' + str(peer))

        initial_mu = _mu(config.initial_mu) if config.HasField("initial_mu") else 0
        # What the father can get back: the balance of the child, as a local one has it.
        balance_mu = initial_mu - int(own_build_mu)
        if balance_mu <= 0:
            # Nothing is left for the peer after the build of this node: the same
            # rejection as an amount that does not fit the build, and nothing was
            # charged to the peer.
            raise StartAmountTooSmall(
                f'initial_mu {initial_mu} MU does not cover the build of this node, '
                f'{int(own_build_mu)} MU, and a start on {peer}.'
            )
        # What the peer gets: the balance of the child, and the part of the build of this
        # node that pays the build of the peer. That part is not the father's to get back.
        sent_mu = balance_mu + max(int(build_paid_mu), 0)

        # The configuration travels to the peer's Gateway, which reads MU on its
        # own scale, so it is translated here -- with the amount that the peer gets,
        # not the amount that the father paid. The balance check is not: `sent_mu` and
        # `balance_on_other_peer` are both already in our MU (the balance is
        # converted where it enters the node, in `manager.metrics`), and
        # converting one side of a comparison whose other side is local was how
        # this check came to compare two different scales.
        payment_system = matching_payment_system(peer)
        peer_config = configuration_for_peer(
            config, payment_system=payment_system, initial_mu=sent_mu
        )
        sent_peer_mu = _mu(peer_config.initial_mu) if peer_config.HasField("initial_mu") else 0
        # The offer of the peer is a commitment when it is signed, and its time is not past
        # (#657): the peer keeps its price until then, if the start carries the offer. The
        # launcher gives each offer to one start only (`peer_quotes.claim`, #821). What the
        # caller put in `offer` is not the offer of this peer, so it never goes on.
        peer_config.ClearField("offer")
        offer_kept = False
        if send_offer and peer_quote is not None and signed_offer.committed_until(peer_quote, peer) \
                >= time.time() + MIN_OFFER_REMAINING_SECONDS:
            peer_config.offer.CopyFrom(peer_quote)
            offer_kept = True

        peer_balance = balance_on_other_peer(peer_id=peer)
        if peer_balance is None:
            # Not "Current: 0": the read failed, and the user must not take a network
            # error for an empty account (#683).
            raise Exception(
                'Launch service error: could not read the balance on ' + peer + '. '
                'Required: ' + format_mu(sent_mu) + '.'
            )
        if peer_balance <= sent_mu:
            raise Exception(
                'Launch service error: not enough balance on ' + peer + '. '
                'Current: ' + format_mu(peer_balance) + ', required: ' + format_mu(sent_mu) + '.'
            )

        log.LOGGER('Go to launch the service on ' + str(peer))
        # A full store refuses the start before the peer runs anything (#819).
        if service is not None:
            from src.gateway.launcher.local_execution.local_execution import store_definition
            store_definition(service)
        client_id = get_client_id_on_other_peer(peer_id=peer)
        # Before the attempt: a peer that does not connect gets nothing, so the charge
        # goes back and the next candidate is tried (#852).
        channel = peer_channel(peer)
        _connect(channel)
        # Written down before the peer is asked: the peer takes MU from our account for
        # this start, and the movement may show before this node knows the child, or when
        # it never does (a timeout). See `statement_check.account_faults`.
        started_at = time.time()
        start_ref.begin(reference_hex)
        SQLConnection().add_start_attempt(peer, reference_hex, sent_peer_mu)
        attempted = True
        service_instance = BeeClient.start_service(
            channel,
            utils.service_extended(
                metadata=metadata,
                config=peer_config,
                # TODO: Could pass only the previously selected configuration with the estimate cost
                #  request, now is allowing to select another (that could be reasonable).
                client_id=client_id,
                recursion_guard_token=recursion_guard_token,
                start_ref=reference,
            ),
            timeout=START_SERVICE_ON_PEER_TIMEOUT if START_SERVICE_ON_PEER_TIMEOUT > 0 else None,
        )
        if service_instance is None:
            raise RuntimeError(f'{peer} closed the start with no answer.')
        external_token = service_instance.token
        SQLConnection().bind_start_attempt(peer, reference_hex, external_token)
        # The references of the instance index the bibliography of the peer. This node reads
        # and stores the instance in catalog form, and builds a bibliography for its answer.
        descriptor_file.validate(service_instance)
        extras: list = []
        descriptor_file.into_catalog_form(service_instance, service_instance.bibliography, extras)
        service_instance.ClearField("bibliography")
        # The alias is a bearer credential on this node, so it is a random value of its
        # own: derived from the peer's token, a leak of one would be a leak of both (#576).
        alias: str = secrets.token_hex(32)

        build_peer_mu = convert_mu(
            int(peer_build_mu),
            from_mu_per_unit=payment_system.local_mu_per_unit,
            to_mu_per_unit=payment_system.peer_mu_per_unit,
            round_up=True,
        )
        # What the peer says the child holds now: the amount that we sent, less the build
        # that it took. Read, not computed: the peer sets its own build, and the tick
        # below measures the consumption from this very figure.
        child_balance_peer, mark, signed_start = _check_start(
            peer, client_id, external_token, started_at)
        if child_balance_peer is None:
            # The peer could not be read: use what its quote says. The tick corrects the
            # mark at the next reading, and the instance is not lost over a failed read.
            peer_balance_mu = max(sent_peer_mu - build_peer_mu, 0)
        else:
            peer_balance_mu = child_balance_peer

        # The peer advertised its own addresses. If our client cannot reach them,
        # stand in for the service locally and hand over our endpoints instead —
        # the client speaks the service's protocol, not beeRPC, so only this node
        # can front the tunnel for it. Policy: network.DELEGATION_TUNNEL_POLICY.
        # TODO adapt for ipv6 too.
        published_instance = _publish_locally_if_needed(
            external_token=external_token,
            peer=peer,
            instance=service_instance.instance,
            father_id=father_id,
            father_ip=father_ip,
        )

        # The instance that the node stores has only these two fields.
        service_instance = celaut_pb2.ServiceInstance(instance=published_instance)
        service_instance = descriptor_blocks.add_bibliography(service_instance, extras)

        # Imported here: local_execution pulls in the virtualizer stack.
        from src.gateway.launcher.local_execution.local_execution import (
            _start_receipt, attach_receipt, execution_cause,
        )
        # The client does not know about the delegation, so this node signs a normal
        # start receipt as the executor (#419): the alias is the token, the service and
        # the envs are those of the request, and initial_mu is the credit that this node
        # gives to the client (the `start` movement), not the balance of the child on
        # the peer. It is signed before the row of the start, which holds its digest.
        # The receipt of the peer names the peer's token and is not passed on.
        receipt = _start_receipt(
            token=alias, service_id=service_id,
            config=extract_instance_name(config)[1] or celaut_pb2.Configuration(),
            initial_mu=initial_mu,
        )
        # What the ticks of the child charge its father. The ``start`` movement holds no
        # quote: no one reads an alias account (``balance_statement.answer`` never serves
        # it), and the correction rows of ``settle_child`` are not bounded by a quote (#662).
        shape = priced_shape(service, metadata, service_id,
                             get_arch_tag(service=service)
                             if service is not None else None)
        SQLConnection().add_delegated_instance(
            father_id=father_id,
            peer_id=peer,  # Add node_uri.
            alias=alias,
            external_token=external_token,
            # Store what the client is told, so tunnels can be restored after a
            # restart and firewall cleanup targets the address actually handed out.
            serialized_instance=descriptor_blocks.to_store(service_instance),
            service_id=service_id,
            # What the father can get back, in our MU: what he paid, less the build of
            # this node. The maintenance tick spends it down by our price, and what the
            # peer takes for the child is no part of it.
            balance_mu=balance_mu,
            # The balance of the child as the peer reports it, on its scale. This is the
            # mark the first tick measures against, so it is what the peer holds after
            # it took its build: anything the child spends before the first tick is
            # still the client's to pay, and the build is not, because the build was
            # taken from the amount before the child had a balance.
            peer_balance_mu=peer_balance_mu,
            movements=(
                ledger.Movement(ledger.START, initial_mu,
                                detail=execution_cause(alias, receipt) or None),
                ledger.Movement(ledger.BUILD, -int(own_build_mu)),
            ),
            sent_peer_mu=sent_peer_mu,
            mark=mark,
            shape=shape,
            # What the peer signed for one maintenance period, in its MU (#567).
            quote=maintenance_terms(peer_quote),
        )
        recorded = True
        if signed_start is not None:
            _keep_signed_start(peer, external_token, peer_quote, *signed_start,
                               kept=offer_kept)
        service_instance.token = alias
        attach_receipt(service_instance, receipt)
        return service_instance
    except Exception as e:
        log.LOGGER('Failed starting a service on peer, occurs the error: ' + str(e))
        # Only the peer knows that nothing ran there.
        peer_ran_nothing = external_token is None and nothing_ran.said(e)
        if external_token:
            if not _stop_on_peer(peer, external_token, client_id) and not recorded:
                # Nothing else on this node knows the child: the check of our account on
                # the peer asks for it again and stops it (#992).
                try:
                    SQLConnection().unbind_start_attempt(peer, reference_hex)
                except Exception as unbind_error:
                    log.LOGGER(f'Could not open the start attempt on {short_key(peer)} '
                               f'again: {unbind_error}')
            # A tunnel that was opened for the child has no owner now.
            delegated_endpoints.close(token=external_token)
        elif peer_ran_nothing:
            # The peer also gave back what it took: this node expects that
            # (`statement_check.account_faults`).
            try:
                SQLConnection().refuse_start_attempt(peer, reference_hex)
            except Exception as refuse_error:
                log.LOGGER(f'Could not close the start attempt on {short_key(peer)}: {refuse_error}')
        elif attempted:
            # No answer, or an error that does not say that nothing ran: the peer may
            # have the start still, or have finished it. It may keep its charge, so the
            # attempt is not marked as refused.
            orphan_starts.stop_orphan(peer, client_id, reference_hex,
                                      statement_check.peer_call_timeout())
        if attempted and not peer_ran_nothing:
            # The guest ran on the peer, or may have run: it could use what the father
            # paid, so the charge stays, also when this node stopped it.
            raise InstanceStillRuns(e) from e
        try:
            refund_container.pop()()
        except IndexError:
            pass
        raise e
    finally:
        start_ref.end(reference_hex)
