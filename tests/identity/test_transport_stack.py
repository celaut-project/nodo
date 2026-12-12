"""What an address says it speaks, and what a peer can check about it (issue #257, #699).

An address gives a tree of layers (``Uri.protocol``, REASON 2.7). Each layer is a
descriptor of ``contract/descriptors/protocols/address/``, and the code holds no copy of
its bytes. A node compares two layers by the exact bytes of their formals (REASON 2.5):
other bytes are another protocol. The prose is for a reader and never decides.
"""
import os
import unittest

IMPORT_ERROR = None
try:
    from tests.config_bootstrap import load_example_config
    load_example_config()
    from protos import celaut_pb2
    from src.identity import transport_stack
    from src.identity.node_identity import parse_component_formal
    from src.utils import descriptor_file
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc

LAYERS = ["tcp", "tls", "http2", "grpc", "bee-rpc", "celaut-gateway"]


def _uri(prose=True, tag="tcp"):
    uri = celaut_pb2.Uri(ip="1.2.3.4", port=8080)
    transport_stack.declare_transport_stack(uri, prose=prose, tag=tag)
    return uri


def _path(uri):
    paths = transport_stack.layer_paths(uri.protocol)
    assert len(paths) == 1
    return paths[0]


def _file(tag):
    return descriptor_file.read(
        os.path.join(descriptor_file.ROOT, f"protocols/address/{tag}.descriptor")
    )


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

    def test_an_onion_address_has_the_onion_root(self):
        path = _path(_uri(tag=transport_stack.ONION_V3_TAG))
        self.assertEqual(list(path[0].tags), [transport_stack.ONION_V3_TAG])
        self.assertEqual([list(d.tags) for d in path[1:]], [[t] for t in LAYERS[1:]])

    def test_an_unknown_transport_is_an_error(self):
        with self.assertRaises(ValueError):
            transport_stack.transport_component("quic")

    def test_each_layer_is_the_file_of_the_contract(self):
        # The code holds no copy: what it announces is the file, byte for byte.
        for declared in _path(_uri()):
            tag = declared.tags[0]
            expected = _file(tag)
            self.assertEqual(bytes(declared.formal), bytes(expected.formal), tag)
            self.assertEqual(list(declared.tags), list(expected.tags), tag)
            self.assertEqual(declared.prose, expected.prose, tag)

    def test_dropping_prose_keeps_what_is_compared(self):
        with_prose, without = _path(_uri()), _path(_uri(prose=False))
        self.assertTrue(all(d.prose for d in with_prose))
        self.assertFalse(any(d.prose for d in without))
        self.assertEqual(
            [bytes(d.formal) for d in with_prose], [bytes(d.formal) for d in without]
        )

    def test_each_layer_names_its_class_and_name(self):
        for declared in _path(_uri()):
            pairs = parse_component_formal(declared.formal)
            # The line class is the id of the class descriptor of the class layer.
            self.assertEqual(pairs.get("class"), descriptor_file.class_id("layer"), declared.tags[0])
            self.assertEqual(pairs.get("name"), declared.tags[0])

    def test_only_the_gateway_layer_holds_schema_lines(self):
        # A schema names the .proto files as documents (REASON 1.8). Of the layers, only
        # celaut-gateway holds schema.* lines: contract/scripts/gateway.py writes them
        # from celaut.proto. The other layers do not copy the structure of messages.
        for declared in _path(_uri()):
            keys = parse_component_formal(declared.formal)
            schema = [k for k in keys if k.startswith("schema.")]
            if declared.tags[0] == "celaut-gateway":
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
        self.assertTrue(transport_stack.speaks_our_transport_stack(_uri()))
        self.assertTrue(transport_stack.speaks_our_transport_stack(_uri(prose=False)))
        self.assertTrue(
            transport_stack.speaks_our_transport_stack(_uri(tag=transport_stack.ONION_V3_TAG))
        )

    def test_rewording_the_prose_is_not_a_different_protocol(self):
        uri = _uri()
        for position in range(len(LAYERS)):
            _layer_at(uri, position).protocol.prose = "other words"
        self.assertTrue(transport_stack.speaks_our_transport_stack(uri))

    def test_a_changed_byte_of_a_formal_is_a_different_protocol(self):
        # REASON 2.5: exact bytes. A line more, a line less, or one other value.
        changes = (
            lambda f: f + b"\nextra=1",
            lambda f: b"\n".join(f.split(b"\n")[:-1]),
            lambda f: f.replace(b"=", b"=x", 1),
        )
        for position in range(1, len(LAYERS)):
            for change in changes:
                uri = _uri()
                layer = _layer_at(uri, position)
                layer.protocol.formal = change(bytes(layer.protocol.formal))
                self.assertFalse(
                    transport_stack.speaks_our_transport_stack(uri), LAYERS[position]
                )

    def test_a_layer_naming_nothing_is_refused(self):
        a = celaut_pb2.Descriptor(tags=["tls"])
        self.assertFalse(transport_stack.compatible_layers(a, a))

    def test_a_partial_stack_is_refused(self):
        uri = _uri()
        _layer_at(uri, 2).ClearField("above")
        self.assertFalse(transport_stack.speaks_our_transport_stack(uri))

    def test_the_layers_out_of_order_are_a_different_protocol(self):
        ours = transport_stack.node_transport_stack(prose=False)
        swapped = list(ours)
        swapped[1], swapped[2] = swapped[2], swapped[1]
        self.assertFalse(transport_stack.compatible_layer_stacks(ours, swapped))
        self.assertTrue(transport_stack.compatible_layer_stacks(ours, list(ours)))

    def test_an_unknown_root_is_refused(self):
        uri = _uri()
        uri.protocol[0].protocol.formal = b"class=layer\nname=quic"
        self.assertFalse(transport_stack.speaks_our_transport_stack(uri))

    def test_an_address_with_no_layers_is_refused(self):
        self.assertFalse(transport_stack.speaks_our_transport_stack(celaut_pb2.Uri()))

    def test_one_matching_branch_is_enough(self):
        # A tree can announce more than one protocol at the same address (REASON 2.7).
        uri = _uri()
        other = celaut_pb2.Layer()
        other.CopyFrom(uri.protocol[0])
        other.above[0].protocol.formal = b"class=layer\nname=tls\nversion=other"
        uri.protocol.insert(0, other)
        self.assertTrue(transport_stack.speaks_our_transport_stack(uri))
        self.assertEqual(len(transport_stack.layer_paths(uri.protocol)), 2)

    def test_the_walk_of_a_tree_has_a_limit(self):
        deep = celaut_pb2.Layer(protocol=celaut_pb2.Descriptor(formal=b"x"))
        top = deep
        for _ in range(transport_stack.MAX_PATH_LAYERS + 10):
            top = top.above.add(protocol=celaut_pb2.Descriptor(formal=b"x"))
        paths = transport_stack.layer_paths([deep])
        self.assertEqual(len(paths), 1)
        self.assertEqual(len(paths[0]), transport_stack.MAX_PATH_LAYERS)

        wide = celaut_pb2.Layer(protocol=celaut_pb2.Descriptor(formal=b"x"))
        for _ in range(transport_stack.MAX_PATHS + 10):
            wide.above.add(protocol=celaut_pb2.Descriptor(formal=b"y"))
        self.assertEqual(len(transport_stack.layer_paths([wide])), transport_stack.MAX_PATHS)


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class LayerReportTests(unittest.TestCase):
    """``nodo protocol`` explains a verdict layer by layer. It never decides."""

    def _report(self, uri):
        return transport_stack.compare_layer_stacks(
            transport_stack.node_transport_stack(prose=False)[1:],
            transport_stack.address_stack(uri),
        )

    def test_our_own_stack_matches_on_every_layer(self):
        self.assertEqual(
            [l["status"] for l in self._report(_uri())], ["match"] * (len(LAYERS) - 1)
        )

    def test_a_changed_parameter_is_named_with_both_values(self):
        uri = _uri()
        tls = _layer_at(uri, 1).protocol
        old = parse_component_formal(tls.formal)["alpn"]
        tls.formal = bytes(tls.formal).replace(b"alpn=" + old.encode(), b"alpn=h3")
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
            protocol=celaut_pb2.Descriptor(tags=["quic"], formal=b"version=1")
        )
        self.assertEqual(self._report(long)[-1], {"tags": ["quic"], "status": "extra"})

    def test_an_unparseable_formal_is_still_reported(self):
        uri = _uri()
        _layer_at(uri, 3).protocol.formal = b"not key value"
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
        self.assertTrue(transport_stack.carries_prose(peer), "the top still has prose")
        _layer_at(peer.uri[0], len(LAYERS) - 1).protocol.ClearField("prose")
        self.assertFalse(transport_stack.carries_prose(peer))

    def test_a_bare_announcement_carries_none(self):
        self.assertFalse(transport_stack.carries_prose(self._peer(prose=False)))

    def test_a_bare_announcement_still_declares_what_is_compared(self):
        peer = self._peer(prose=False)
        self.assertTrue(all(d.formal for d in _path(peer.uri[0])))
        self.assertTrue(transport_stack.speaks_our_transport_stack(peer.uri[0]))


if __name__ == "__main__":
    unittest.main()
