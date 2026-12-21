"""The services of the extensions ``celaut.chat``, ``celaut.observe`` and ``celaut.succession``.

``Chat`` (``Send``, ``GetThread``) and ``Observe`` (``Watch``) are not RPCs of the
``Gateway``: each one is a gRPC service of its extension, with typed messages and no
bee-rpc (``contract/extensions/chat.proto``, ``contract/extensions/observe.proto``). The
node serves them on the same servers as the ``Gateway``.
"""
import grpc

from protos import chat_pb2, chat_pb2_grpc, observe_pb2_grpc, succession_pb2_grpc
from src.utils import logger as log


class ChatService(chat_pb2_grpc.ChatServicer):

    def Send(self, request, context):
        """Store a ``ChatMessage`` and answer a ``ChatAck`` with the Signed entry.

        A message that the node refuses (an unknown client_id or conversation, an empty
        or long body) is answered with ``stored`` false and the reason: the sender learns
        why at once."""
        from src.manager.chat import ChatError, receive_chat_message
        try:
            entry = receive_chat_message(request)
        except ChatError as e:
            log.LOGGER(f"Chat message from {context.peer()} refused: {e}")
            return chat_pb2.ChatAck(stored=False, reason=str(e))
        return chat_pb2.ChatAck(stored=True, entry=entry)

    def GetThread(self, request, context):
        """The messages of the client of the request, in all its conversations.

        Free, and gated like ``GetClientMetrics``: the client_id must exist and is
        rate-limited. It returns only the thread of that client."""
        from src.gateway.client_gate import ClientRequired, require_caller
        from src.manager.chat import get_client_thread
        client_id = request.client.client_id
        try:
            # A local instance passes ``require_caller`` without a client_id, and is not
            # a client: it has no thread.
            if require_caller(context, client_id) != client_id:
                raise ClientRequired("GetThread reads the thread of a client.")
        except ClientRequired as e:
            context.abort(grpc.StatusCode.PERMISSION_DENIED, str(e))
            return chat_pb2.ChatThread()
        return get_client_thread(client_id=client_id, after_sequence=request.after_sequence)


class ObserveService(observe_pb2_grpc.ObserveServicer):

    def Watch(self, request, context):
        """A stream of ``ObserveEvent`` for one ``ObserveRequest``."""
        from src.gateway.iterables.observe_iterable import ObserveIterable
        yield from ObserveIterable.events_of(request, context)


class SuccessionsService(succession_pb2_grpc.SuccessionsServicer):
    """``celaut.succession.Successions`` (#730). Unlike Chat and Observe it is carried by
    bee-rpc: a succession holds two ``Signed`` with their bibliographies, and the contract
    gives that no bound (REASON 2.9)."""

    def Get(self, request_iterator, context, **kwargs):
        from src.gateway.iterables.succession_iterables import GetSuccessionsIterable
        yield from GetSuccessionsIterable(request_iterator, context)

    def Push(self, request_iterator, context, **kwargs):
        from src.gateway.iterables.succession_iterables import PushSuccessionIterable
        yield from PushSuccessionIterable(request_iterator, context)


def add_to_server(server) -> None:
    """Serve ``celaut.chat.Chat``, ``celaut.observe.Observe`` and
    ``celaut.succession.Successions`` on ``server``."""
    chat_pb2_grpc.add_ChatServicer_to_server(ChatService(), server)
    observe_pb2_grpc.add_ObserveServicer_to_server(ObserveService(), server)
    succession_pb2_grpc.add_SuccessionsServicer_to_server(SuccessionsService(), server)


def service_names() -> tuple:
    """The full names of the services, for the reflection of the server."""
    from protos import observe_pb2, succession_pb2
    return (chat_pb2.DESCRIPTOR.services_by_name["Chat"].full_name,
            observe_pb2.DESCRIPTOR.services_by_name["Observe"].full_name,
            succession_pb2.DESCRIPTOR.services_by_name["Successions"].full_name)
