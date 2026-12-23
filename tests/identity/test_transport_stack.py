"""What an address says it speaks, and what a peer can check about it (issue #257, #699).

An address gives a tree of layers (``Uri.protocol``, REASON 2.7). Each layer is a
descriptor of ``contract/descriptors/protocols/address/``, and the code holds no copy of
its bytes. A node compares two layers by the structure of their formals (REASON 2.5): other
parts are another protocol. The prose is for a reader and never decides.

A layer that this node builds is in catalog form (a reference indexes the files of the
contract), so these tests give the bibliography ``None`` to the functions that read an
address. A test of a layer that a peer sent signs a ``Peer`` and gives the bibliography of
its body.
"""
import os
import unittest

IMPORT_ERROR = None
try:
    from tests.config_bootstrap import load_example_config
    load_example_config()
    from protos import celaut_pb2
    from src.identity import signed, transport_stack
    from src.identity.node_identity import parse_component_formal
    from src.utils import descriptor_file
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc

LAYERS = ["tcp", "tls", "http2", "grpc", "bee-rpc", "celaut-gateway"]
# The layers of the extensions of grpc, after bee-rpc (answer 4 of #736), and the layer of
# the extension that bee-rpc carries next to celaut-gateway (#730).
EXTENSIONS = ["celaut-chat", "celaut-observe"]
BEE_EXTENSIONS = ["celaut-succession"]
GRPC = LAYERS.index("grpc")
BEE = LAYERS.index("bee-rpc")


def _uri(prose=True, tag="tcp"):
    uri = celaut_pb2.Uri(ip="1.2.3.4", port=8080)
    transport_stack.declare_transport_stack(uri, prose=prose, tag=tag)
    return uri


def _path(uri):
    """The path to celaut-gateway: the first of the paths of the tree."""
    paths = transport_stack.layer_paths(uri.protocol)
    assert len(paths) == 1 + len(BEE_EXTENSIONS) + len(EXTENSIONS)
    return paths[0]


def _file(tag):
    return descriptor_file.read(
        os.path.join(descriptor_file.ROOT, f"protocols/address/{tag}.descriptor")
    )


def _text(descriptor, bibliography=None):
    """The formal of a descriptor as text, with an id in the place of each reference."""
    return transport_stack.formal_text(descriptor, bibliography)


def _set_text(descriptor, text):
    """Give ``descriptor`` the formal ``text``. An id of a file of the contract in it is a
    reference, as in a file."""
    parts = descriptor_file.as_message(descriptor_file.DescriptorFile([], "", bytes(text))).formal
    del descriptor.formal[:]
    descriptor.formal.extend(parts)


def _speaks(uri):
    return transport_stack.speaks_our_transport_stack(uri, None)


def _wire(peer):
    """``peer`` as a reader gets it: the content of a signed body, and its bibliography."""
    body = signed.body_for(peer, bytes(32))
    return celaut_pb2.Peer.FromString(body.content), body.bibliography


def _descriptor(text, tags=()):
    """A descriptor with the formal ``text`` and no reference."""
    descriptor = celaut_pb2.Descriptor(tags=list(tags))
    descriptor.formal.add().text = text
    return descriptor


def _layer_at(uri, position):
    layer = uri.protocol[0]
    for _ in range(position):
        layer = layer.above[0]
    return layer


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class DeclarationTests(unittest.TestCase):
    def test_one_path_from_the_transport_to_the_gateway(self):
        uri = _uri()
        self.assertEqual(len(uri.protocol), 1)
        self.assertEqual([list(d.tags) for d in _path(uri)], [[t] for t in LAYERS])

    def test_grpc_carries_the_gateway_and_each_extension(self):
        # The services celaut.chat.Chat and celaut.observe.Observe each have a layer of
        # their own, above grpc, with no bee-rpc. The service celaut.succession.Successions
        # has one above bee-rpc, after celaut-gateway.
        paths = transport_stack.layer_paths(_uri().protocol)
        self.assertEqual(
            [[d.tags[0] for d in path] for path in paths[1:]],
            [LAYERS[:BEE + 1] + [tag] for tag in BEE_EXTENSIONS]
            + [LAYERS[:GRPC + 1] + [tag] for tag in EXTENSIONS],
        )
        for path, tag in zip(paths[1:], BEE_EXTENSIONS + EXTENSIONS):
            with self.subTest(tag):
                self.assertEqual(_text(path[-1]), bytes(_file(tag).formal))
                self.assertEqual(path[-1].prose, _file(tag).prose)
                pairs = parse_component_formal(_text(path[-1]))
                service = pairs["service"]
                self.assertIn(f"/{service}/".encode().hex(), pairs["selected_by"])
                self.assertTrue(any(k.startswith("rpc.") for k in pairs))
        self.assertEqual([d.tags[0] for d in transport_stack.node_transport_stack()], LAYERS)

    def test_an_onion_address_has_the_onion_root(self):
        path = _path(_uri(tag=transport_stack.ONION_V3_TAG))
        self.assertEqual(list(path[0].tags), [transport_stack.ONION_V3_TAG])
        self.assertEqual([list(d.tags) for d in path[1:]], [[t] for t in LAYERS[1:]])

    def test_an_unknown_transport_is_an_error(self):
        with self.assertRaises(ValueError):
            transport_stack.transport_component("quic")

    def test_each_layer_is_the_file_of_the_contract(self):
        # The code holds no copy: what it announces is the file. Its text is the formal of
        # the file, with each reference as the id that the file has.
        for declared in transport_stack.layer_protocols(_uri().protocol):
            tag = declared.tags[0]
            expected = _file(tag)
            self.assertEqual(_text(declared), bytes(expected.formal), tag)
            self.assertEqual(list(declared.tags), list(expected.tags), tag)
            self.assertEqual(declared.prose, expected.prose, tag)

    def test_dropping_prose_keeps_what_is_compared(self):
        with_prose, without = _path(_uri()), _path(_uri(prose=False))
        self.assertTrue(all(d.prose for d in with_prose))
        self.assertFalse(any(d.prose for d in without))
        self.assertEqual(
            [list(d.formal) for d in with_prose], [list(d.formal) for d in without]
        )

    def test_each_layer_names_its_class_and_name(self):
        for declared in _path(_uri()):
            pairs = parse_component_formal(_text(declared))
            # The line class is the id of the class descriptor of the class layer.
            self.assertEqual(pairs.get("class"), descriptor_file.class_id("layer"), declared.tags[0])
            self.assertEqual(pairs.get("name"), declared.tags[0])

    def test_only_the_layers_of_a_service_hold_schema_lines(self):
        # A schema names the .proto files as documents (REASON 1.8). Of the layers, only
        # celaut-gateway, celaut-succession, celaut-chat and celaut-observe hold schema.* lines:
        # contract/scripts/gateway.py writes them from the .proto of each service. The
        # other layers do not copy the structure of messages.
        for declared in transport_stack.layer_protocols(_uri().protocol):
            keys = parse_component_formal(_text(declared))
            schema = [k for k in keys if k.startswith("schema.")]
            if declared.tags[0] in ["celaut-gateway", *BEE_EXTENSIONS, *EXTENSIONS]:
                self.assertTrue(schema)
            else:
                self.assertFalse(schema, declared.tags[0])

    def test_the_gateway_file_lists_every_rpc_as_the_code_serves_it(self):
        # GATEWAY_RPCS is what the server and the client read. The file is the contract.
        # They must agree, line for line, so the code cannot drift from the contract.
        formal = parse_component_formal(_file("celaut-gateway").formal)
        # An rpc.<Method>.doc key is the comment of the RPC, not its indices.
        declared = {k: v for k, v in formal.items()
                    if k.startswith("rpc.") and not k.endswith(".doc")}
        self.assertEqual(declared, transport_stack.gateway_rpc_pairs())

    def test_the_gateway_stack_of_a_service_has_no_tls(self):
        stack = transport_stack.gateway_protocol_stack()
        self.assertEqual([list(d.tags) for d in stack], [[t] for t in LAYERS[2:]])
        self.assertTrue(transport_stack.declares_gateway_layer(stack))
        self.assertFalse(any(d.prose for d in stack))


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class ComparisonTests(unittest.TestCase):
    def test_our_own_declaration_matches(self):
        self.assertTrue(_speaks(_uri()))
        self.assertTrue(_speaks(_uri(prose=False)))
        self.assertTrue(_speaks(_uri(tag=transport_stack.ONION_V3_TAG)))

    def test_the_declaration_of_a_peer_matches_by_its_bibliography(self):
        peer = celaut_pb2.Peer()
        transport_stack.declare_transport_stack(peer.uri.add(ip="1.2.3.4", port=8080), prose=False)
        read, bibliography = _wire(peer)
        self.assertTrue(len(bibliography))
        self.assertTrue(transport_stack.speaks_our_transport_stack(read.uri[0], bibliography))
        # Without its bibliography a reference names no entry: the address says nothing.
        self.assertFalse(transport_stack.speaks_our_transport_stack(read.uri[0]))
        self.assertFalse(transport_stack.speaks_our_transport_stack(read.uri[0], []))

    def test_the_order_of_the_bibliography_is_not_a_meaning(self):
        peer = celaut_pb2.Peer()
        transport_stack.declare_transport_stack(peer.uri.add(ip="1.2.3.4", port=8080), prose=False)
        read, bibliography = _wire(peer)
        size = len(bibliography)
        shuffled = list(reversed(list(bibliography)))
        where = {old: size - 1 - old for old in range(size)}
        for entry in shuffled:
            for part in entry.formal:
                if part.WhichOneof("part") == "ref":
                    part.ref = where[part.ref]
        # Each layer once: the paths of the tree share the layers below grpc.
        seen = set()
        for path in transport_stack.layer_paths(read.uri[0].protocol):
            for protocol in path:
                if id(protocol) in seen:
                    continue
                seen.add(id(protocol))
                for part in protocol.formal:
                    if part.WhichOneof("part") == "ref":
                        part.ref = where[part.ref]
        self.assertTrue(transport_stack.speaks_our_transport_stack(read.uri[0], shuffled))

    def test_rewording_the_prose_is_not_a_different_protocol(self):
        uri = _uri()
        for position in range(len(LAYERS)):
            _layer_at(uri, position).protocol.prose = "other words"
        self.assertTrue(_speaks(uri))

    def test_a_changed_byte_of_a_formal_is_a_different_protocol(self):
        # REASON 2.5: other parts. A line more, a line less, or one other value.
        changes = (
            lambda f: f + b"\nextra=1",
            lambda f: b"\n".join(f.split(b"\n")[:-1]),
            lambda f: f.replace(b"=", b"=x", 1),
        )
        for position in range(1, len(LAYERS)):
            for change in changes:
                uri = _uri()
                layer = _layer_at(uri, position)
                _set_text(layer.protocol, change(_text(layer.protocol)))
                self.assertFalse(_speaks(uri), LAYERS[position])

    def test_a_layer_naming_nothing_is_refused(self):
        a = celaut_pb2.Descriptor(tags=["tls"])
        self.assertFalse(transport_stack.compatible_layers(a, a))

    def test_a_partial_stack_is_refused(self):
        uri = _uri()
        _layer_at(uri, 2).ClearField("above")
        self.assertFalse(_speaks(uri))

    def test_the_layers_out_of_order_are_a_different_protocol(self):
        ours = transport_stack.node_transport_stack(prose=False)
        swapped = list(ours)
        swapped[1], swapped[2] = swapped[2], swapped[1]
        self.assertFalse(transport_stack.compatible_layer_stacks(ours, swapped))
        self.assertTrue(transport_stack.compatible_layer_stacks(ours, list(ours)))

    def test_an_unknown_root_is_refused(self):
        uri = _uri()
        _set_text(uri.protocol[0].protocol, b"class=layer\nname=quic")
        self.assertFalse(_speaks(uri))

    def test_an_address_with_no_layers_is_refused(self):
        self.assertFalse(_speaks(celaut_pb2.Uri()))

    def test_one_matching_branch_is_enough(self):
        # A tree can announce more than one protocol at the same address (REASON 2.7).
        uri = _uri()
        other = celaut_pb2.Layer()
        other.CopyFrom(uri.protocol[0])
        _set_text(other.above[0].protocol, b"class=layer\nname=tls\nversion=other")
        uri.protocol.insert(0, other)
        self.assertTrue(_speaks(uri))
        self.assertEqual(len(transport_stack.layer_paths(uri.protocol)),
                         2 * (1 + len(BEE_EXTENSIONS) + len(EXTENSIONS)))

    def test_the_walk_of_a_tree_has_a_limit(self):
        deep = celaut_pb2.Layer(protocol=_descriptor(b"x"))
        top = deep
        for _ in range(transport_stack.MAX_PATH_LAYERS + 10):
            top = top.above.add(protocol=_descriptor(b"x"))
        paths = transport_stack.layer_paths([deep])
        self.assertEqual(len(paths), 1)
        self.assertEqual(len(paths[0]), transport_stack.MAX_PATH_LAYERS)

        wide = celaut_pb2.Layer(protocol=_descriptor(b"x"))
        for _ in range(transport_stack.MAX_PATHS + 10):
            wide.above.add(protocol=_descriptor(b"y"))
        self.assertEqual(len(transport_stack.layer_paths([wide])), transport_stack.MAX_PATHS)


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class LayerReportTests(unittest.TestCase):
    """``nodo protocol`` explains a verdict layer by layer. It never decides."""

    def _report(self, uri):
        return transport_stack.compare_layer_stacks(
            transport_stack.node_transport_stack(prose=False)[1:],
            transport_stack.address_stack(uri, None),
            None, None,
        )

    def test_our_own_stack_matches_on_every_layer(self):
        self.assertEqual(
            [l["status"] for l in self._report(_uri())], ["match"] * (len(LAYERS) - 1)
        )

    def test_a_changed_parameter_is_named_with_both_values(self):
        uri = _uri()
        tls = _layer_at(uri, 1).protocol
        old = parse_component_formal(_text(tls))["alpn"]
        _set_text(tls, _text(tls).replace(b"alpn=" + old.encode(), b"alpn=h3"))
        layer = self._report(uri)[0]
        self.assertEqual(layer["status"], "differs")
        self.assertEqual(layer["formal_difference"], {"alpn": {"ours": old, "theirs": "h3"}})

    def test_missing_and_extra_layers_are_told_apart(self):
        short = _uri()
        _layer_at(short, 3).ClearField("above")
        self.assertEqual(
            [l["status"] for l in self._report(short)],
            ["match", "match", "match", "missing", "missing"],
        )
        long = _uri()
        _layer_at(long, len(LAYERS) - 1).above.add(
            protocol=_descriptor(b"version=1", tags=["quic"])
        )
        # The contract has no file for this formal: the name shown is its hash, not its tag.
        extra = self._report(long)[-1]
        self.assertEqual(extra["status"], "extra")
        self.assertRegex(extra["tags"][0], r"^unknown [0-9a-f]{12}$")

    def test_an_unparseable_formal_is_still_reported(self):
        uri = _uri()
        _set_text(_layer_at(uri, 3).protocol, b"not key value")
        layer = self._report(uri)[2]
        self.assertEqual(layer["status"], "differs")
        self.assertIn("<formal>", layer["formal_difference"])


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class ProsePolicyTests(unittest.TestCase):
    def _peer(self, prose=True):
        peer = celaut_pb2.Peer()
        uri = peer.uri.add(ip="1.2.3.4", port=8080)
        transport_stack.declare_transport_stack(uri, prose=prose)
        return peer

    def test_neither_destination_carries_prose_by_default(self):
        self.assertFalse(transport_stack.share_prose_on_get_peer_info())
        self.assertFalse(transport_stack.share_prose_on_ledger())

    def test_prose_is_seen_at_any_depth(self):
        peer = self._peer()
        self.assertTrue(transport_stack.carries_prose(peer))
        for position in range(len(LAYERS) - 1):
            _layer_at(peer.uri[0], position).protocol.ClearField("prose")
        for extension in _layer_at(peer.uri[0], BEE).above[1:]:
            extension.protocol.ClearField("prose")
        for extension in _layer_at(peer.uri[0], GRPC).above[1:]:
            extension.protocol.ClearField("prose")
        self.assertTrue(transport_stack.carries_prose(peer), "the top still has prose")
        _layer_at(peer.uri[0], len(LAYERS) - 1).protocol.ClearField("prose")
        self.assertFalse(transport_stack.carries_prose(peer))

    def test_a_bare_announcement_carries_none(self):
        self.assertFalse(transport_stack.carries_prose(self._peer(prose=False)))

    def test_a_bare_announcement_still_declares_what_is_compared(self):
        peer = self._peer(prose=False)
        self.assertTrue(all(d.formal for d in _path(peer.uri[0])))
        self.assertTrue(_speaks(peer.uri[0]))


if __name__ == "__main__":
    unittest.main()
