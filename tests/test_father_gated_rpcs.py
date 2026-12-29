"""StopService and ModifyDeposit need the client that is the father of the instance (#597).

While the father of an instance is a client, the token alone does not end the instance or
move its money: the request carries that client too, and a client that is not the father
is refused whatever token it holds. A father that is not a client leaves the token as the
only credential. GetMetrics answers for an instance token only, and the balance of a
client has an RPC of its own.
"""
import unittest
from unittest.mock import patch

IMPORT_ERROR = None
try:
    from tests.config_bootstrap import load_example_config
    load_example_config()

    from bee_rpc import client as bee
    from protos import celaut_pb2
    from protos.gateway_bee import rpc_input
    from protos.gateway_bee import GATEWAY_RPCS
    from src.gateway import client_gate
    from src.gateway import gateway as gateway_module
    from src.manager import metrics as metrics_mod
except Exception as import_exc:  # pragma: no cover - environment-dependent
    IMPORT_ERROR = import_exc

TOKEN = "instance-token"
FATHER = "client-father"
OTHER = "client-other"


class _Context:
    def peer(self):
        return "ipv4:9.9.9.9:4442"

    def abort(self, code, details):  # pragma: no cover - nothing here aborts
        raise AssertionError(f"{code}: {details}")


def _request(rpc, client_id, payload):
    """The request of ``rpc``: the Client first, when there is a ``client_id``."""
    messages = [celaut_pb2.Client(client_id=client_id)] if client_id else []
    return bee.serialize_to_buffer(message_iterator=messages + [payload], indices=rpc_input(rpc))


def _caller_is(identity):
    """``require_caller`` for a request whose client_id is ``identity``."""
    def require_caller(context, client_id=""):
        if client_id != identity:
            raise client_gate.ClientRequired(f"no such client {client_id!r}")
        return identity
    return require_caller


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class RequireFatherTests(unittest.TestCase):

    def check(self, *, father, father_is_client, caller_id, refusal=None):
        caller = client_gate.Caller(caller_id, caller_id, refusal)
        with patch.object(client_gate.sc, "father_of", return_value=father), \
                patch.object(client_gate, "verify_client_id", return_value=True), \
                patch.object(client_gate.sc, "client_exists",
                             side_effect=lambda client_id: father_is_client and client_id == father):
            client_gate.require_father(caller, TOKEN)

    def test_the_father_that_is_a_client_may_call(self):
        self.check(father=FATHER, father_is_client=True, caller_id=FATHER)

    def test_another_client_is_refused_even_though_it_is_a_valid_client(self):
        with self.assertRaises(client_gate.ClientRequired):
            self.check(father=FATHER, father_is_client=True, caller_id=OTHER)

    def test_a_caller_that_is_not_identified_is_refused_with_its_reason(self):
        with self.assertRaisesRegex(client_gate.ClientRequired, "missing"):
            self.check(father=FATHER, father_is_client=True, caller_id="",
                       refusal=client_gate.ClientRequired("missing"))

    def test_a_local_instance_is_not_the_client_that_is_the_father(self):
        with self.assertRaises(client_gate.ClientRequired):
            self.check(father=FATHER, father_is_client=True, caller_id="some-instance")

    def test_a_father_that_is_not_a_client_leaves_the_token_as_the_credential(self):
        self.check(father="father-instance", father_is_client=False, caller_id="")

    def test_a_token_that_this_node_does_not_know_passes_to_the_call(self):
        self.check(father=None, father_is_client=False, caller_id="")


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class FatherGatedGatewayTests(unittest.TestCase):

    def setUp(self):
        self.gateway = gateway_module.Gateway()
        # The names here are not ids that this node minted.
        patcher = patch.object(client_gate, "verify_client_id", return_value=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        # The father of TOKEN is the client FATHER.
        for target, kwargs in (
            (client_gate.sc, {"father_of": {"return_value": FATHER}}),
            (client_gate.sc, {"client_exists": {"side_effect": lambda client_id: client_id in (FATHER, OTHER)}}),
        ):
            for name, options in kwargs.items():
                patcher = patch.object(target, name, **options)
                patcher.start()
                self.addCleanup(patcher.stop)

    def stop(self, client_id):
        request = _request("StopService", client_id, celaut_pb2.TokenMessage(token=TOKEN))
        with patch.object(client_gate, "require_caller", side_effect=_caller_is(client_id)), \
                patch.object(gateway_module.stopping, "request_stop", return_value=7) as stop_instance, \
                patch.object(gateway_module.BeeClient, "respond",
                             side_effect=lambda message_iterator: iter([message_iterator])):
            try:
                return list(self.gateway.StopService(request, _Context())), stop_instance
            except client_gate.ClientRequired as e:
                return e, stop_instance

    def modify(self, client_id, difference):
        amount = celaut_pb2.Amount(n=str(difference))
        request = _request("ModifyDeposit", client_id,
                           celaut_pb2.ModifyDepositInput(difference=amount, service_token=TOKEN))
        with patch.object(client_gate, "require_caller", side_effect=_caller_is(client_id)), \
                patch.object(gateway_module, "modify_deposit", return_value=(True, "ok")) as modify, \
                patch.object(gateway_module.BeeClient, "respond",
                             side_effect=lambda message_iterator: iter([message_iterator])):
            try:
                return list(self.gateway.ModifyDeposit(request, _Context())), modify
            except client_gate.ClientRequired as e:
                return e, modify

    def test_the_father_stops_its_instance(self):
        result, stop_instance = self.stop(FATHER)

        stop_instance.assert_called_once_with(token=TOKEN, reason="father_stop")
        self.assertEqual(len(result), 1)

    def test_another_client_does_not_stop_it_with_the_token(self):
        error, stop_instance = self.stop(OTHER)

        self.assertIsInstance(error, client_gate.ClientRequired)
        stop_instance.assert_not_called()

    def test_no_client_does_not_stop_it_with_the_token(self):
        error, stop_instance = self.stop("")

        self.assertIsInstance(error, client_gate.ClientRequired)
        stop_instance.assert_not_called()

    def test_the_father_tops_up_and_withdraws(self):
        for difference in (500, -500):
            with self.subTest(difference=difference):
                result, modify = self.modify(FATHER, difference)
                modify.assert_called_once_with(amount_mu=difference, service_token=TOKEN)
                self.assertEqual(len(result), 1)

    def test_another_client_moves_no_money_with_the_token_in_either_direction(self):
        for difference in (500, -500):
            with self.subTest(difference=difference):
                error, modify = self.modify(OTHER, difference)
                self.assertIsInstance(error, client_gate.ClientRequired)
                modify.assert_not_called()


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class MetricsSplitTests(unittest.TestCase):

    def test_get_metrics_does_not_answer_for_a_client_id(self):
        with patch.object(metrics_mod.sc, "internal_instance_exists", return_value=False), \
                patch.object(metrics_mod.sc, "get_delegated_token_by_id", return_value=None), \
                patch.object(metrics_mod.sc, "client_exists", return_value=True), \
                patch.object(metrics_mod.sc, "get_client_balance", return_value=(5, 0, 0)) as balance:
            with self.assertRaises(Exception):
                metrics_mod.get_metrics(token=FATHER)
        balance.assert_not_called()

    def test_get_client_metrics_answers_with_the_balance_of_the_client(self):
        with patch.object(metrics_mod.sc, "get_client_balance", return_value=(5, 0, 0)):
            # GetClientMetrics answers an Amount: the balance itself.
            self.assertEqual(metrics_mod.get_client_metrics(FATHER).n, "5")


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class GetClientMetricsGatewayTests(unittest.TestCase):

    def read(self, sent_client_id, identified_as):
        with patch.object(gateway_module, "read_caller", return_value=(
                    client_gate.Caller(identified_as, sent_client_id), iter(()))), \
                patch.object(gateway_module, "get_client_metrics",
                             return_value=celaut_pb2.InstanceState()) as read, \
                patch.object(gateway_module.BeeClient, "respond",
                             side_effect=lambda message_iterator, indices=None: iter([message_iterator])):
            try:
                return list(gateway_module.Gateway().GetClientMetrics(iter(()), _Context())), read
            except client_gate.ClientRequired as e:
                return e, read

    def test_a_client_reads_its_own_balance(self):
        result, read = self.read(FATHER, FATHER)

        read.assert_called_once_with(client_id=FATHER)
        self.assertEqual(len(result), 1)

    def test_a_local_instance_has_no_client_balance_to_read(self):
        error, read = self.read(FATHER, "some-instance")

        self.assertIsInstance(error, client_gate.ClientRequired)
        read.assert_not_called()


@unittest.skipIf(IMPORT_ERROR is not None, f"Missing runtime dependencies: {IMPORT_ERROR}")
class RpcTableTests(unittest.TestCase):

    def test_the_token_and_client_rpcs_take_the_client_at_two(self):
        for name in ("StopService", "ModifyDeposit"):
            with self.subTest(rpc=name):
                rpc = GATEWAY_RPCS[name]
                self.assertEqual(rpc.auth, "token+client")
                self.assertIs(rpc.input[2], celaut_pb2.Client)

    def test_get_metrics_takes_only_a_token_and_client_metrics_only_a_client(self):
        self.assertEqual(GATEWAY_RPCS["GetMetrics"].input, {1: celaut_pb2.TokenMessage})
        self.assertEqual(GATEWAY_RPCS["GetClientMetrics"].input, {1: celaut_pb2.Client})
        self.assertEqual(GATEWAY_RPCS["GetClientMetrics"].auth, "client")


if __name__ == "__main__":
    unittest.main()
