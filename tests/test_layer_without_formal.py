"""A layer whose protocol has no formal (Josemi, 2026-12-09).

A reader compares layers by the structure of their formals. A layer with no formal
names no protocol that it can compare, so the reader ignores it, with the layers above
it: it is not matched by its tags, and the reader does not refuse the whole tree for
it. That is what ``transport_descriptor`` already says of a transport that the node
does not know.
"""
import unittest

IMPORT_ERROR = None
try:
    from tests.config_bootstrap import load_example_config

    load_example_config()

    from protos import celaut_pb2 as celaut
    from src.identity import transport_stack as ts
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc


def _descriptor(tags=(), formal=b""):
    """A descriptor whose formal is one text part (no part if ``formal`` is empty)."""
    descriptor = celaut.Descriptor(tags=list(tags))
    if formal:
        descriptor.formal.add().text = formal
    return descriptor


def _layer(tags=(), formal=b"", above=()):
    layer = celaut.Layer(protocol=_descriptor(tags, formal))
    layer.above.extend(above)
    return layer


@unittest.skipIf(IMPORT_ERROR, f"Missing runtime dependencies: {IMPORT_ERROR}")
class SameLayerProtocolTests(unittest.TestCase):
    def test_equal_formals_are_the_same_protocol(self):
        a = _descriptor(["x"], b"name=x")
        b = _descriptor(["y"], b"name=x")
        self.assertTrue(ts.same_layer_protocol(a, b))

    def test_equal_behind_the_references_of_two_bibliographies(self):
        # The same protocol, each with its own bibliography: the order of the entries and
        # the indexes do not matter.
        stone = _descriptor(["class"], b"name=class")
        extra = _descriptor(["other"], b"name=other")
        a, b = _descriptor(["x"], b"class="), _descriptor(["x"], b"class=")
        a.formal.add().ref = 0
        b.formal.add().ref = 1
        self.assertTrue(ts.same_layer_protocol(a, b, [stone], [extra, stone]))
        self.assertFalse(ts.same_layer_protocol(a, b, [stone], [stone, extra]))
        # A reference with no entry: not the same protocol, and no error.
        self.assertFalse(ts.same_layer_protocol(a, b, [stone], []))

    def test_equal_tags_with_no_formal_are_not_the_same_protocol(self):
        a = celaut.Descriptor(tags=["grpc"])
        b = celaut.Descriptor(tags=["grpc"])
        self.assertFalse(ts.same_layer_protocol(a, b))

    def test_a_formal_is_not_the_same_as_no_formal(self):
        a = _descriptor(["grpc"], b"name=grpc")
        b = _descriptor(["grpc"])
        self.assertFalse(ts.same_layer_protocol(a, b))
        self.assertFalse(ts.same_layer_protocol(b, a))


@unittest.skipIf(IMPORT_ERROR, f"Missing runtime dependencies: {IMPORT_ERROR}")
class LayerSubsetTests(unittest.TestCase):
    TCP = b"name=tcp"
    GRPC = b"name=grpc"

    def test_a_root_with_no_formal_in_the_request_is_ignored(self):
        wanted = [_layer(["tcp"], self.TCP, [_layer(["grpc"], self.GRPC)]),
                  _layer(["quic"])]
        offered = [_layer(["tcp"], self.TCP, [_layer(["grpc"], self.GRPC)])]
        self.assertTrue(ts.layer_subset(wanted, offered))

    def test_a_request_of_roots_with_no_formal_asks_for_nothing(self):
        self.assertTrue(ts.layer_subset([_layer(["quic"], above=[_layer(["h3"])])],
                                        [_layer(["tcp"], self.TCP)]))
        self.assertTrue(ts.layer_subset([_layer(["quic"])], []))

    def test_a_layer_with_no_formal_above_a_known_one_is_ignored_with_its_layers(self):
        wanted = [_layer(["tcp"], self.TCP,
                         [_layer(["grpc"], above=[_layer(["x"], b"name=x")])])]
        offered = [_layer(["tcp"], self.TCP)]
        self.assertTrue(ts.layer_subset(wanted, offered))

    def test_an_offered_layer_with_no_formal_matches_nothing(self):
        wanted = [_layer(["tcp"], self.TCP, [_layer(["grpc"], self.GRPC)])]
        offered = [_layer(["tcp"], self.TCP, [_layer(["grpc"])])]
        self.assertFalse(ts.layer_subset(wanted, offered))

    def test_an_offered_root_with_no_formal_is_skipped_not_refused(self):
        wanted = [_layer(["tcp"], self.TCP, [_layer(["grpc"], self.GRPC)])]
        offered = [_layer(["quic"]),
                   _layer(["tcp"], self.TCP, [_layer(["grpc"], self.GRPC)])]
        self.assertTrue(ts.layer_subset(wanted, offered))

    def test_tags_alone_never_match(self):
        wanted = [_layer(["tcp"], above=[_layer(["grpc"])])]
        offered = [_layer(["tcp"], above=[_layer(["grpc"])])]
        # Nothing comparable is asked, so nothing is required: the request is empty.
        self.assertTrue(ts.layer_subset(wanted, offered))
        # And a known protocol is never met by tags.
        self.assertFalse(ts.layer_subset([_layer(["tcp"], self.TCP)],
                                         [_layer(["tcp"])]))


if __name__ == "__main__":
    unittest.main()
