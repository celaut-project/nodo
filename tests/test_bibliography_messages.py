"""Each message with a bibliography: its writer, its reader and its RPC handler (#784).

The tests give a reader the same message with the bibliography in another order. A reader
that still uses the indexes of ``descriptor_file.files()`` gives another result.
"""
import unittest
from unittest.mock import patch

from tests.config_bootstrap import load_example_config

load_example_config()

import grpc  # noqa: E402

from protos import celaut_pb2 as celaut  # noqa: E402
from src.tunneling import rpc_tunnel  # noqa: E402
from src.utils import descriptor_file, policies, quantities  # noqa: E402
from tests.bibliography_helper import broken, reversed_bibliography, with_bibliography  # noqa: E402


def over_the_wire(message):
    return type(message).FromString(message.SerializeToString())


class Aborted(Exception):
    def __init__(self, code, details):
        super().__init__(details)
        self.code, self.details = code, details


class Context:
    def peer(self):
        return "ipv4:9.9.9.9:4442"

    def abort(self, code, details):
        raise Aborted(code, details)


class MessageCase(unittest.TestCase):

    def assert_written(self, message):
        """The message is self-contained and it has no index of the catalog."""
        self.assertTrue(len(message.bibliography))
        descriptor_file.validate(message)
        entries = [descriptor_file.local_hash(d, message.bibliography) for d in message.bibliography]
        self.assertEqual(len(entries), len(set(entries)))

    def assert_refused(self, call, message):
        """``call`` of each broken copy of ``message`` ends with INVALID_ARGUMENT."""
        for name, bad in broken(message):
            with self.subTest(name), self.assertRaises(Aborted) as caught:
                call(bad)
            self.assertEqual(caught.exception.code, grpc.StatusCode.INVALID_ARGUMENT)
            self.assertIn("bibliography", caught.exception.details)


class TunnelRequestTests(MessageCase):

    def request(self):
        return rpc_tunnel.tunnel_request("token", 80, receipts=True, remaining_hops=4)

    def test_the_round_trip_in_two_orders(self):
        request = over_the_wire(self.request())
        self.assert_written(request)
        for message in (request, reversed_bibliography(request)):
            handshake = rpc_tunnel._handshake(iter([message]))
            self.assertEqual((handshake.receipts, handshake.hops), (True, 4))

    def test_a_request_with_no_setting_has_no_bibliography(self):
        request = rpc_tunnel.tunnel_request("token", 80)
        self.assertFalse(len(request.bibliography))
        self.assertIsNone(rpc_tunnel._handshake(iter([request])).hops)

    def test_a_request_in_catalog_form_is_refused(self):
        request = self.request()
        del request.policies[:], request.bibliography[:]
        request.policies.append(policies.hops_policy(4))
        with self.assertRaises(rpc_tunnel.TunnelError):
            rpc_tunnel._handshake(iter([request]))

    def test_the_rpc_refuses_a_bibliography_that_is_not_valid(self):
        from src.gateway import gateway

        def call(message):
            with patch.object(gateway.BeeClient, "parse", return_value=iter([message])):
                list(gateway.Gateway().ServiceTunnel(iter(()), ActiveContext()))
        self.assert_refused(call, self.request())


class ActiveContext(Context):
    def is_active(self):
        return True


def iterable_for(messages, cls=None):
    """An input iterable (``StartService``) that reads ``messages``, with no node behind it."""
    from src.gateway.iterables.abstract_input_service_iterable import AbstractInputServiceIterable

    out = (cls or AbstractInputServiceIterable).__new__(cls or AbstractInputServiceIterable)
    out.parser_iterator, out.context = iter(messages), Context()
    out.configuration = out.client_id = out.metadata = out.service_hash = None
    out.recursion_guard_token = out.recursion_guard_hops = None
    out.service_saved = out.generated = out._caller_checked = False
    out.hashes = set()
    return out


def read_input(message):
    """The iterable after it read only ``message``. The request has no service."""
    iterable = iterable_for([message])
    try:
        list(iterable)
    except Aborted:
        raise
    except Exception as e:
        assert "service" in str(e), e
    return iterable


class RecursionGuardTests(MessageCase):

    def guard(self):
        from src.utils.tools import recursion_guard
        with recursion_guard.RecursionGuard("tok-784", True, remaining_hops=5):
            return recursion_guard.recursion_guard_message("tok-784")

    def test_the_round_trip_in_two_orders(self):
        guard = over_the_wire(self.guard())
        self.assert_written(guard)
        for message in (guard, reversed_bibliography(guard)):
            self.assertEqual(read_input(message).recursion_guard_hops, 4)

    def test_the_rpc_refuses_a_bibliography_that_is_not_valid(self):
        self.assert_refused(read_input, self.guard())


class BalanceStatementRequestTests(MessageCase):

    def request(self):
        """What ``BeeClient.get_balance_statement`` sends."""
        from src.utils.bee_client import BeeClient
        with patch.object(BeeClient, "call_one") as call, \
                patch("src.utils.bee_client.celaut_pb2_grpc.GatewayStub"):
            BeeClient.get_balance_statement(None, "client", token="child", remaining_hops=6)
        return call.call_args.kwargs["input"][0]

    def hops(self, message):
        """The hops that ``GetBalanceStatement`` reads from ``message``."""
        from src.gateway import gateway
        with patch.object(gateway, "parse_with_client", return_value=(message, "client")), \
                patch.object(gateway, "require_caller", return_value="client"), \
                patch.object(gateway.BeeClient, "respond", return_value=iter(())), \
                patch.object(gateway.balance_statement, "answer") as answer:
            list(gateway.Gateway().GetBalanceStatement(iter(()), Context()))
        return answer.call_args.kwargs["remaining_hops"]

    def test_the_round_trip_in_two_orders(self):
        request = over_the_wire(self.request())
        self.assert_written(request)
        for message in (request, reversed_bibliography(request)):
            self.assertEqual(self.hops(message), 6)

    def test_the_rpc_refuses_a_bibliography_that_is_not_valid(self):
        self.assert_refused(self.hops, self.request())

    def test_a_reader_of_the_hops_must_give_the_bibliography(self):
        with self.assertRaises(TypeError):
            policies.received_hops([], policies.PLACE_RECURSION_GUARD, "the guard")


class InstanceStateTests(MessageCase):

    def state(self):
        from src.manager import manager
        held = {"mem_limit": 1024, "disk_space": 2048, "cpu_period": 100_000, "cpu_quota": 50_000}
        with patch.object(manager, "sc") as sc:
            sc.get_sys_req.return_value = held
            sc.get_instance_balance.return_value = 7
            sc.is_local_instance_hibernated.return_value = False
            return manager.get_sysresources("instance")

    def test_the_round_trip_in_two_orders(self):
        state = over_the_wire(self.state())
        self.assert_written(state)
        for message in (state, reversed_bibliography(state)):
            held = quantities.read_resources(message.resources, bibliography=message.bibliography)
            self.assertEqual((held.mem_limit, held.disk_space, held.cpu_quota), (1024, 2048, 50_000))


class ModifyServiceSystemResourcesTests(MessageCase):
    """No code of the node writes this message: a client does."""

    def request(self):
        return with_bibliography(celaut.ModifyServiceSystemResourcesInput(
            resources=[quantities.resource("memory", 4096), quantities.resource("cpu", 250)]))

    def asked(self, message):
        """The resources that the handler reads from ``message``."""
        from src.gateway import gateway

        class Stop(Exception):
            pass
        with patch.object(gateway, "parse_with_client", return_value=(message, "")), \
                patch.object(gateway, "get_internal_service_id_by_uri", return_value="token"), \
                patch.object(gateway.activity_window, "is_open", return_value=True), \
                patch.object(gateway, "sc"), patch.object(gateway, "spend_mu", return_value=True), \
                patch.object(gateway.hibernation, "plan", side_effect=Stop) as plan:
            with self.assertRaises(Stop):
                list(gateway.Gateway().ModifyServiceSystemResources(iter(()), Context()))
        return plan.call_args.args[1]

    def test_the_handler_reads_the_two_orders(self):
        request = over_the_wire(self.request())
        for message in (request, reversed_bibliography(request)):
            asked = self.asked(message)
            self.assertEqual((asked.mem_limit, asked.cpu_quota), (4096, 25_000))

    def test_the_rpc_refuses_a_bibliography_that_is_not_valid(self):
        self.assert_refused(self.asked, self.request())


if __name__ == "__main__":
    unittest.main()
