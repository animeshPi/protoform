"""
Server — thin wrapper over grpc.aio.server(). All real transport work
(HTTP/2, TLS, flow control) stays grpcio's.

Phase 7 note: grpc.aio's calling convention differs by cardinality in a
way that matters for how `behavior` gets built:

- unary_unary / stream_unary: behavior is a plain coroutine function --
  `await func(...)` -> one response.
- unary_stream / stream_stream: behavior must itself BE an async
  generator -- calling func(...) (no await) returns the generator grpc
  then iterates. Since @rpc methods with `-> AsyncIterator[X]` are
  written with `yield`, func(...) already IS that generator; the only
  thing this wrapper does is bind `self` and optionally drop `context`.
  Awaiting it here instead would be a real, silent-ish bug (TypeError
  at call time, not at decoration time) -- exactly why phase 6 scoped
  this out until it could be done and tested properly.
"""

from __future__ import annotations

import grpc

from .service import Cardinality, RpcMethod, Service


def _make_behavior(service_instance, method: RpcMethod):
    func = method.func
    streaming_response = method.cardinality in (
        Cardinality.UNARY_STREAM,
        Cardinality.STREAM_STREAM,
    )

    if streaming_response:
        # grpc.aio dispatches on inspect.isasyncgenfunction(behavior) -- it
        # must itself be declared `async def` with `yield`, not a plain
        # function that merely returns an async generator object. (Confirmed
        # the hard way: the latter fails at call time with "'async_generator'
        # object is not iterable", because grpc then treats it as a sync
        # generator meant for thread-pool offload instead.)
        if method.takes_context:
            async def behavior(request_or_iterator, context):
                async for item in func(service_instance, request_or_iterator, context):
                    yield item
        else:
            async def behavior(request_or_iterator, context):
                async for item in func(service_instance, request_or_iterator):
                    yield item
    else:
        if method.takes_context:
            async def behavior(request_or_iterator, context):
                return await func(service_instance, request_or_iterator, context)
        else:
            async def behavior(request_or_iterator, context):
                return await func(service_instance, request_or_iterator)

    return behavior


_HANDLER_FACTORY = {
    Cardinality.UNARY_UNARY: grpc.unary_unary_rpc_method_handler,
    Cardinality.UNARY_STREAM: grpc.unary_stream_rpc_method_handler,
    Cardinality.STREAM_UNARY: grpc.stream_unary_rpc_method_handler,
    Cardinality.STREAM_STREAM: grpc.stream_stream_rpc_method_handler,
}


class Server:
    def __init__(self, *args, **kwargs):
        self._grpc_server = grpc.aio.server(*args, **kwargs)

    def register(self, service_instance: Service) -> None:
        cls = type(service_instance)
        methods = cls._ensure_methods()

        handlers = {}
        for method in methods.values():
            behavior = _make_behavior(service_instance, method)
            factory = _HANDLER_FACTORY[method.cardinality]
            handlers[method.wire_name] = factory(
                behavior,
                request_deserializer=method.request_type.from_bytes,
                response_serializer=method.response_type.to_bytes,
            )

        generic_handler = grpc.method_handlers_generic_handler(
            cls.full_service_name(), handlers
        )
        self._grpc_server.add_generic_rpc_handlers((generic_handler,))

    def add_insecure_port(self, address: str) -> int:
        return self._grpc_server.add_insecure_port(address)

    async def start(self) -> None:
        await self._grpc_server.start()

    async def wait_for_termination(self) -> None:
        await self._grpc_server.wait_for_termination()

    async def stop(self, grace: float | None = None) -> None:
        await self._grpc_server.stop(grace)
