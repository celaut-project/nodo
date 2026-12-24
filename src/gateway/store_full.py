"""The status of a request that the node cannot do, because it cannot store a descriptor."""
import grpc

from src.utils.descriptor_store import full_in


def _refusing(behavior):
    def refusing(request_iterator, context):
        try:
            yield from behavior(request_iterator, context)
        except Exception as e:
            full = full_in(e)
            if full is None:
                raise
            context.abort(grpc.StatusCode.RESOURCE_EXHAUSTED, str(full))
    return refusing


class DescriptorStoreFullInterceptor(grpc.ServerInterceptor):
    """``RESOURCE_EXHAUSTED`` for a call that fails with ``DescriptorStoreFull`` (#819). The
    calls of this node are all streams in both directions, as bee-rpc makes them."""

    def intercept_service(self, continuation, handler_call_details):
        handler = continuation(handler_call_details)
        if handler is None or not (handler.request_streaming and handler.response_streaming):
            return handler
        return grpc.stream_stream_rpc_method_handler(
            _refusing(handler.stream_stream),
            request_deserializer=handler.request_deserializer,
            response_serializer=handler.response_serializer,
        )
