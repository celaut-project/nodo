"""A layer whose protocol has no formal (Josemi, 2026-12-09).

A reader compares layers by the structure of their formals. A layer with no formal
names no protocol that it can compare, so the reader ignores it, with the layers above
it: it is not matched, and the reader does not refuse the whole tree for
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


def _descriptor(formal=b""):
    """A descriptor whose formal is one text part (no part if ``formal`` is empty)."""
    descriptor = celaut.Descriptor()
    if formal:
        descriptor.parts.add().text = formal
    return descriptor


def _layer(formal=b"", above=()):
    layer = celaut.Layer(protocol=_descriptor(formal))
    layer.above.extend(above)
    return layer


@unittest.skipIf(IMPORT_ERROR, f"Missing runtime dependencies: {IMPORT_ERROR}")
class SameLayerProtocolTests(unittest.TestCase):
    def test_equal_formals_are_the_same_protocol(self):
        a = _descriptor(b"name=x")
        b = _descriptor(b"name=x")
        self.assertTrue(ts.same_layer_protocol(a, b))

    def test_equal_behind_the_references_of_two_bibliographies(self):
        # The same protocol, each with its own bibliography: the order of the entries and
        # the indexes do not matter.
        stone = _descriptor(b"name=class")
        extra = _descriptor(b"name=other")
        a, b = _descriptor(b"class="), _descriptor(b"class=")
        a.parts.add().ref = 0
        b.parts.add().ref = 1
        self.assertTrue(ts.same_layer_protocol(a, b, [stone], [extra, stone]))
        self.assertFalse(ts.same_layer_protocol(a, b, [stone], [stone, extra]))
        # A reference with no entry: not the same protocol, and no error.
        self.assertFalse(ts.same_layer_protocol(a, b, [stone], []))

    def test_two_descriptors_with_no_formal_are_not_the_same_protocol(self):
        a = celaut.Descriptor()
        b = celaut.Descriptor()
        self.assertFalse(ts.same_layer_protocol(a, b))

    def test_a_formal_is_not_the_same_as_no_formal(self):
        a = _descriptor(b"name=grpc")
        b = _descriptor()
        self.assertFalse(ts.same_layer_protocol(a, b))
        self.assertFalse(ts.same_layer_protocol(b, a))


@unittest.skipIf(IMPORT_ERROR, f"Missing runtime dependencies: {IMPORT_ERROR}")
class LayerSubsetTests(unittest.TestCase):
    TCP = b"name=tcp"
    GRPC = b"name=grpc"

    def test_a_root_with_no_formal_in_the_request_is_ignored(self):
        wanted = [_layer(self.TCP, [_layer(self.GRPC)]),
                  _layer()]
        offered = [_layer(self.TCP, [_layer(self.GRPC)])]
        self.assertTrue(ts.layer_subset(wanted, offered))

    def test_a_request_of_roots_with_no_formal_asks_for_nothing(self):
        self.assertTrue(ts.layer_subset([_layer(above=[_layer()])],
                                        [_layer(self.TCP)]))
        self.assertTrue(ts.layer_subset([_layer()], []))

    def test_a_layer_with_no_formal_above_a_known_one_is_ignored_with_its_layers(self):
        wanted = [_layer(self.TCP,
                         [_layer(above=[_layer(b"name=x")])])]
        offered = [_layer(self.TCP)]
        self.assertTrue(ts.layer_subset(wanted, offered))

    def test_an_offered_layer_with_no_formal_matches_nothing(self):
        wanted = [_layer(self.TCP, [_layer(self.GRPC)])]
        offered = [_layer(self.TCP, [_layer()])]
        self.assertFalse(ts.layer_subset(wanted, offered))

    def test_an_offered_root_with_no_formal_is_skipped_not_refused(self):
        wanted = [_layer(self.TCP, [_layer(self.GRPC)])]
        offered = [_layer(),
                   _layer(self.TCP, [_layer(self.GRPC)])]
        self.assertTrue(ts.layer_subset(wanted, offered))

    def test_layers_with_no_formal_never_match(self):
        wanted = [_layer(above=[_layer()])]
        offered = [_layer(above=[_layer()])]
        # Nothing comparable is asked, so nothing is required: the request is empty.
        self.assertTrue(ts.layer_subset(wanted, offered))
        # And a known protocol is never met by a layer with no part.
        self.assertFalse(ts.layer_subset([_layer(self.TCP)],
                                         [_layer()]))


if __name__ == "__main__":
    unittest.main()
