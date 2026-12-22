"""Which messages of ``celaut.proto`` need the field ``bibliography`` (#784).

The rules are in the comment of ``Descriptor``. A reference is an index into the
bibliography of the nearest message that has one. So a message that travels, is stored or is
hashed on its own must not reach a ``Descriptor`` on a path with no bibliography.

The roots come from ``GATEWAY_RPCS``, so a new RPC is a root with no change to this file.
"""
import unittest

from protos import celaut_pb2 as celaut
from protos.gateway_bee import GATEWAY_RPCS

DESCRIPTOR = celaut.Descriptor.DESCRIPTOR.full_name

# The messages that are stored or hashed on their own, and that no RPC has as an object.
OTHER_ROOTS = (celaut.Service, celaut.Signed.Body, celaut.ConfigurationFile)

# The RPC types that hold a descriptor and that still travel with no bibliography.
# NetworkResolutionRequest, ResourceAvailabilityRequest and TunnelAddress replace them. The
# change of ``protos/gateway_bee.py`` that uses these messages makes this list empty. Do not
# add a type here: give the message a bibliography.
PENDING_ROOTS = (celaut.Service.Network, celaut.Service.Container, celaut.Uri)

# The messages whose bibliography does not have the highest field number yet. #784 does not
# give new numbers to PoWRequired: expires_at (5) and issued_at (6) came after its bibliography.
PENDING_ORDER = (celaut.PoWRequired,)


def _names(classes):
    return {cls.DESCRIPTOR.full_name for cls in classes}


def _short(name):
    return name[len("celaut."):]


def rpc_roots(rpcs=GATEWAY_RPCS):
    """The descriptor of each ``celaut`` message that an RPC sends or receives, by its name."""
    return {
        cls.DESCRIPTOR.full_name: cls.DESCRIPTOR
        for rpc in rpcs.values()
        for table in (rpc.input, rpc.output)
        for cls in table.values()
        if cls is not bytes and cls.DESCRIPTOR.file.name == "celaut.proto"
    }


def uncovered(message, path=()):
    """Each path from ``message`` to a ``Descriptor`` with no bibliography on it, as text."""
    if message.full_name in path:
        return []
    path = (*path, message.full_name)
    if message.full_name == DESCRIPTOR:
        return [" > ".join(_short(name) for name in path)]
    if "bibliography" in message.fields_by_name:
        return []
    children = {f.message_type.full_name: f.message_type
                for f in message.fields if f.message_type is not None}
    return [found for name in sorted(children) for found in uncovered(children[name], path)]


def _all_messages(messages):
    for message in messages:
        yield message
        yield from _all_messages(message.nested_types)


def _with_bibliography():
    return [m for m in _all_messages(celaut.DESCRIPTOR.message_types_by_name.values())
            if "bibliography" in m.fields_by_name]


class BibliographyScopeTests(unittest.TestCase):

    def test_each_root_reaches_a_descriptor_only_through_a_bibliography(self):
        roots = {**rpc_roots(), **{cls.DESCRIPTOR.full_name: cls.DESCRIPTOR for cls in OTHER_ROOTS}}
        pending = _names(PENDING_ROOTS)
        bad = [path for name, root in sorted(roots.items()) if name not in pending
               for path in uncovered(root)]
        self.assertEqual(bad, [], "no bibliography on these paths:\n" + "\n".join(bad))

    def test_each_pending_root_is_still_necessary(self):
        roots = rpc_roots()
        for cls in PENDING_ROOTS:
            name = cls.DESCRIPTOR.full_name
            with self.subTest(name):
                self.assertIn(name, roots, "no RPC has this type: remove it from PENDING_ROOTS")
                self.assertTrue(uncovered(roots[name]),
                                "each path has a bibliography: remove it from PENDING_ROOTS")

    def test_the_bibliography_is_a_list_of_descriptors_with_the_highest_number(self):
        messages = _with_bibliography()
        self.assertTrue(messages)
        for message in messages:
            field = message.fields_by_name["bibliography"]
            with self.subTest(message.full_name):
                self.assertEqual(field.label, field.LABEL_REPEATED)
                self.assertEqual(field.message_type.full_name, DESCRIPTOR)
        wrong = {m.full_name for m in messages
                 if m.fields_by_name["bibliography"].number != max(f.number for f in m.fields)}
        # Equal, not a subset: a message that follows the rule must leave PENDING_ORDER.
        self.assertEqual(wrong, _names(PENDING_ORDER))

    def test_the_walk_finds_a_root_with_no_bibliography_and_prints_the_path(self):
        self.assertIn("Service.Network > Policy > Descriptor",
                      uncovered(celaut.Service.Network.DESCRIPTOR))
        self.assertIn("Uri > Layer > Descriptor", uncovered(celaut.Uri.DESCRIPTOR))
        self.assertEqual(uncovered(celaut.TunnelRequest.DESCRIPTOR), [])
        self.assertEqual(uncovered(celaut.TunnelAddress.DESCRIPTOR), [])


if __name__ == "__main__":
    unittest.main()
