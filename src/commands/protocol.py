"""``nodo protocol``: the protocol this node speaks, and whether a peer speaks it too.

Every address a node announces declares, in ``Uri.protocol``, what it speaks layer by
layer, and the ``Signed`` that holds the announcement names the cryptography it is signed
in (``Signed.Body.scheme``). Nodes
compare those declarations on their own (``manager.add_peer_instance`` skips an address
whose stack differs), but until now nobody could *read* one: an operator saw a peer's
address skipped with a hex dump in the log, and a developer could not see what their
change did to the declaration before peers started refusing it.

    nodo protocol [--json]
        This node's own declaration -- signature scheme, transport, the stack of
        layers and every ledger it uses, each with its name and its formal.

    nodo protocol <peer_id | ip:port> [--json]
        Asks the peer for its announcement (``GetPeerInfo``) and compares it with this
        node's, layer by layer, and each ledger its payment contracts and reputation
        proofs declare. Exits 0 when the announcement's signature verifies, it is
        signed by the identity that holds the address, and the peer speaks this
        node's protocol on at least one address -- what ``add_peer_instance`` needs
        to store the peer -- and 1 otherwise. A ledger that differs is reported, and
        is what this node will not pay into, but does not by itself make the peer
        unreachable. Two layers match only with the exact bytes of their formals
        (REASON 2.5).

        Not read-only on the remote side: ``GetPeerInfo`` refuses a caller without a
        client, so given an ``ip:port`` it mints one on that node first -- the same
        first contact ``nodo connect`` makes -- and given a peer id it reuses this
        node's client there or mints one. Either way the client stays registered on
        the peer.

The comparison is the one that the node makes: the descriptors, equal by structure. The
names are only for the person who reads the report. A name never makes a ``match``.
"""
from typing import Dict, List, Optional, Tuple

from src.commands import _catalogue as catalogue
from src.utils import integer_text
from src.utils.formal_parts import parts_of


def _component(component, *, bibliography=None) -> Dict:
    from src.utils import descriptor_file

    shown = descriptor_file.label(component, bibliography)
    entry = {
        "tags": [shown] if shown else [],
        "formal": descriptor_file.formal_text(component, bibliography).decode(
            "utf-8", errors="replace"),
    }
    return entry


# The keys of a formal that select the descriptor of this node to explain a difference.
# A report uses them; a node decides nothing from them.
_NEAREST_KEYS = ("name", "asset.native")


def _nearest(local, descriptor, bibliography):
    """The descriptor of ``local`` that names what ``descriptor`` names, or None."""
    from src.utils import descriptor_file

    def values(item, item_bibliography):
        try:
            text = descriptor_file.formal_text(item, item_bibliography)
        except descriptor_file.FormalPartsError:
            return set()
        found = set()
        for key in _NEAREST_KEYS:
            try:
                found.add((key, descriptor_file.formal_value(text, key)))
            except (descriptor_file.DescriptorFileError, UnicodeDecodeError):
                pass
        return found

    wanted = values(descriptor, bibliography)
    return next((o for o in local if wanted & values(o, None)), None)


def own_declaration() -> Dict:
    """What this node announces about how to talk to it, as one document.

    Built from the same functions the announcement is (``gateway.utils._build_peer``),
    so it cannot describe something other than what peers receive -- with the one
    difference that the prose is always available here, whatever the announcement does.
    """
    from src.identity.signed import signature_scheme
    from src.identity.transport_stack import node_transport, node_transport_stack
    from src.utils.ledger_descriptors import (
        payment_ledgers,
        payment_protocols,
        reputation_ledgers,
    )

    return {
        "signature_scheme": [_component(signature_scheme())],
        "transport": _component(node_transport()),
        "protocol_stack": [
            _component(c) for c in node_transport_stack()
        ],
        # Every ledger this node declares, as each place carries it: a payment contract
        # declares the network, and its payment protocol says the keys and how to pay
        # (#671); a reputation proof, the network and how a proof is laid out
        # (ledger_descriptors).
        "payment_ledgers": [
            _component(ledger) for ledger in payment_ledgers()
        ],
        "payment_protocols": [
            _component(protocol) for protocol in payment_protocols()
        ],
        "reputation_ledgers": [
            _component(ledger) for ledger in reputation_ledgers()
        ],
    }


def _compare_ledgers(peer, bibliography=None) -> List[Dict]:
    """Each ledger and payment protocol that ``peer`` declares, against the ones of this node.

    Only an equal formal is a ``match``, as when the node stores a contract of a peer
    (``manager._accept_contract``). The protocol of a contract whose ledger matches must be
    the one of that ledger. When there is no match, a shared tag only selects the
    descriptor of this node whose difference a person can read: ``differs``. With no
    shared tag too, the status is ``unknown``. The ledgers of the proofs of a peer are not
    in its ``Peer`` (they are in its ``ReputationProof``), so they are not compared here.
    ``bibliography`` is the bibliography of the ``Signed`` that holds ``peer``. ``None`` says
    that ``peer`` is in catalog form.
    """
    from src.utils import descriptor_file
    from src.identity.transport_stack import formal_difference
    from src.utils.ledger_descriptors import (
        own_payment_ledger,
        payment_ledgers,
        payment_protocol,
        payment_protocols,
        same_payment_ledger,
    )
    from src.utils.payment_protocol import same_payment_protocol

    # A payment declaration is compared by its formal only; the payee parameters are
    # xattrs (#626), as when the node stores a peer's contract.
    declared = [
        (f"payment_contracts[{i}]", rate.contract.ledger, payment_ledgers(),
         same_payment_ledger)
        for i, rate in enumerate(peer.payment_contracts)
    ]
    for i, rate in enumerate(peer.payment_contracts):
        name = own_payment_ledger(rate.contract.ledger, bibliography)
        declared.append((f"payment_contracts[{i}].protocol", rate.contract.protocol,
                         [payment_protocol(name)] if name else payment_protocols(),
                         same_payment_protocol))
    report: List[Dict] = []
    for where, ledger, local, same in declared:
        shown = descriptor_file.label(ledger, bibliography)
        entry = {"where": where, "tags": [shown] if shown else []}
        if any(same(ledger, ours, bibliography, None) for ours in local):
            entry["status"] = "match"
        elif (ours := _nearest(local, ledger, bibliography)) is None:
            entry["status"] = "unknown"
        else:
            entry["status"] = "differs"
            try:
                entry["formal_difference"] = formal_difference(
                    descriptor_file.formal_text(ours),
                    descriptor_file.formal_text(ledger, bibliography),
                )
            except descriptor_file.FormalPartsError as e:
                entry["formal_difference"] = {"error": str(e)}
        report.append(entry)
    return report


def _looks_like_address(target: str) -> bool:
    """``host:port``, read as ``grpc_transport.split_target`` reads it."""
    host, _, port = target.rpartition(":")
    return bool(host) and integer_text.is_integer_text(port)


def _fetch_announcement(target: str) -> Tuple[object, Optional[str]]:
    """``(peer, certificate_peer_id)`` for ``target``, a peer id or an ``ip:port``.

    An address goes through the same first-contact path ``nodo connect`` takes: the
    TLS certificate proves which identity holds it, and a client_id is minted there,
    since ``GetPeerInfo`` refuses a caller without one. A known peer id goes through
    ``manager.fetch_peer_info``, the same call a peer refresh makes.
    """
    from src.identity.grpc_transport import channel_and_peer_id, peer_channel
    from src.manager.manager import fetch_peer_info, mint_client_id_on_channel
    from src.utils.bee_client import BeeClient

    if _looks_like_address(target):
        channel, certificate_peer_id = channel_and_peer_id(target)
        try:
            client_id = mint_client_id_on_channel(channel) or ""
            return BeeClient.get_peer_info(channel, client_id=client_id), certificate_peer_id
        finally:
            channel.close()

    channel = peer_channel(peer_id=target)
    try:
        return fetch_peer_info(channel, target), target
    finally:
        channel.close()


def compare_with(signed, certificate_peer_id: Optional[str]) -> Dict:
    """How the Signed Peer ``signed`` compares with this node's announcement, address by address."""
    from protos import celaut_pb2
    from src.identity.signed import knows_scheme, signature_scheme
    from src.identity.transport_stack import (
        address_stack,
        compare_layer_stacks,
        known_transports,
        node_transport_stack,
        speaks_our_transport_stack,
        transport_tags,
    )
    from src.manager.manager import stored_peer, verified_peer_public_key
    from src.utils.peer_gossip import bibliography_of, signer_of

    peer = stored_peer(signed.SerializeToString()) if signed is not None else None
    peer = peer if peer is not None else celaut_pb2.Peer()
    try:
        scheme = celaut_pb2.Signed.Body.FromString(signed.body).scheme
    except Exception:
        scheme = celaut_pb2.Descriptor()
    signer = signer_of(signed) if signed is not None else ""
    bibliography = bibliography_of(signed) if signed is not None else []

    our_stack = node_transport_stack()[1:]
    our_transports = {"tcp", "tor-onion-v3"}

    uris: List[Dict] = []
    for uri in peer.uri:
        uris.append({
            "uri": f"{uri.ip}:{uri.port}",
            "transport": {
                "tags": transport_tags(uri, bibliography),
                "match": bool(our_transports & set(known_transports(uri, bibliography))),
            },
            "speaks": speaks_our_transport_stack(uri, bibliography),
            "layers": compare_layer_stacks(
                our_stack, address_stack(uri, bibliography), None, bibliography),
        })

    signature_verifies = signed is not None and verified_peer_public_key(signed) is not None
    # The identity that holds the address (its TLS certificate, or the peer id asked
    # for) has to be the signer of the announcement, or the announcement is somebody
    # else's -- `add_peer_instance` refuses that peer, so this does too.
    identity_matches = bool(signer) and certificate_peer_id == signer
    speaks_scheme = knows_scheme(scheme, bibliography)
    return {
        "peer_id": signer or None,
        "certificate_peer_id": certificate_peer_id,
        "identity_matches": identity_matches,
        "signature_verifies": signature_verifies,
        "signature_scheme": {
            "declares_scheme": bool(parts_of(scheme)),
            "speaks": speaks_scheme,
            "layers": compare_layer_stacks(
                [signature_scheme()], [scheme] if parts_of(scheme) else [], None, bibliography),
        },
        "uris": uris,
        "ledgers": _compare_ledgers(peer, bibliography if signed is not None else None),
        "compatible": signature_verifies and identity_matches and speaks_scheme and any(
            u["speaks"] and u["transport"]["match"] for u in uris
        ),
    }


def _print_component(title: str, component: Dict) -> None:
    print(f"  {title}: {' '.join(component['tags']) or '(no name)'}")
    for line in component["formal"].splitlines():
        print(f"      {line}")
    print()


def _print_declaration(declaration: Dict) -> None:
    print("Signature scheme (Signed.Body.scheme)")
    for component in declaration["signature_scheme"]:
        _print_component("component", component)
    print("Every address (Uri.protocol)")
    _print_component("transport", declaration["transport"])
    for number, component in enumerate(declaration["protocol_stack"], start=1):
        _print_component(f"layer {number}", component)
    print("Ledgers in payment_contracts (Contract.ledger)")
    for component in declaration["payment_ledgers"]:
        _print_component("ledger", component)
    print("Payment protocols in payment_contracts (Contract.protocol)")
    for component in declaration["payment_protocols"]:
        _print_component("protocol", component)
    print("Ledgers of reputation proofs (Contract.ledger)")
    for component in declaration["reputation_ledgers"]:
        _print_component("ledger", component)


def _print_layers(layers: List[Dict], indent: str = "    ") -> None:
    for layer in layers:
        print(f"{indent}{layer['status']:<10} {' '.join(layer['tags'])}")
        for key, values in layer.get("formal_difference", {}).items():
            print(f"{indent}             {key}: ours={values['ours']!r} theirs={values['theirs']!r}")


def _print_comparison(report: Dict) -> None:
    print(f"Peer:      {report['peer_id'] or '(announced no identity)'}")
    if not report["identity_matches"]:
        print(f"Warning:   the address is held by "
              f"{report['certificate_peer_id'] or 'an unknown identity'}, "
              "which is not the identity it announced.")
    print(f"Signature: {'verifies' if report['signature_verifies'] else 'DOES NOT VERIFY'}")

    scheme = report["signature_scheme"]
    print(f"Scheme:    {'same as ours' if scheme['speaks'] else 'DIFFERENT'}"
          + ("" if scheme["declares_scheme"] else " (none declared)"))
    _print_layers(scheme["layers"])

    for uri in report["uris"]:
        verdict = "speaks our protocol" if uri["speaks"] and uri["transport"]["match"] \
            else "does NOT speak our protocol"
        print(f"\n{uri['uri']}  {verdict}")
        print(f"    {'match' if uri['transport']['match'] else 'differs':<10} "
              f"transport {' '.join(uri['transport']['tags']) or '(none)'}")
        _print_layers(uri["layers"])

    if report["ledgers"]:
        print("\nLedgers")
        for ledger in report["ledgers"]:
            print(f"    {ledger['status']:<8} {' '.join(ledger['tags']) or '(no tags)'}"
                  f"  ({ledger['where']})")
            for key, values in ledger.get("formal_difference", {}).items():
                print(f"               {key}: ours={values['ours']!r} theirs={values['theirs']!r}")

    print(f"\nCompatible: {'yes' if report['compatible'] else 'no'}")


def protocol_command(argv=None) -> bool:
    """``nodo protocol [<peer_id | ip:port>] [--json]``."""
    argv = list(argv or [])
    as_json = "--json" in argv
    args = catalogue.positionals(argv, valued_flags=())

    if not args:
        declaration = own_declaration()
        if as_json:
            catalogue.emit_json({"protocol": declaration})
        else:
            _print_declaration(declaration)
        return True

    target = args[0]
    try:
        peer, certificate_peer_id = _fetch_announcement(target)
    except Exception as e:
        return catalogue.emit_error(as_json, f"Could not read the announcement of {target}: {e}")
    if peer is None:
        return catalogue.emit_error(as_json, f"{target} did not answer GetPeerInfo.")

    report = compare_with(peer, certificate_peer_id)
    if as_json:
        catalogue.emit_json({"comparison": report})
    else:
        _print_comparison(report)
    return report["compatible"]
