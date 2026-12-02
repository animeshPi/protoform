"""
Back-check: takes_context detection was implemented in phase 6 but never
actually exercised by a test -- neither phase 6 nor phase 7's tests used
a handler with a context parameter. Closing that gap for both unary and
streaming cardinalities.
"""

from typing import AsyncIterator

import pytest

from protoform.schema import INT32, Field, Message
from protoform.service import Server, Service, make_client, rpc


class Ping(Message):
    value: int = Field(1, type=INT32)


class ContextService(Service, package="testapp"):
    @rpc
    async def with_context(self, request: Ping, context) -> Ping:
        peer = context.peer()
        assert peer is not None and len(peer) > 0
        return Ping(value=request.value + 1)

    @rpc
    async def stream_with_context(self, request: Ping, context) -> AsyncIterator[Ping]:
        assert context.peer() is not None
        for i in range(request.value):
            yield Ping(value=i)


async def _start():
    server = Server()
    port = server.add_insecure_port("127.0.0.1:0")
    server.register(ContextService())
    await server.start()
    return server, port


@pytest.mark.asyncio
async def test_unary_handler_receives_real_context():
    server, port = await _start()
    try:
        import grpc

        channel = grpc.aio.insecure_channel(f"127.0.0.1:{port}")
        client = make_client(ContextService, channel)

        response = await client.with_context(Ping(value=1))
        assert response.value == 2  # proves the handler actually ran,
                                     # including its context.peer() assertion

        await channel.close()
    finally:
        await server.stop(None)


@pytest.mark.asyncio
async def test_streaming_handler_receives_real_context():
    server, port = await _start()
    try:
        import grpc

        channel = grpc.aio.insecure_channel(f"127.0.0.1:{port}")
        client = make_client(ContextService, channel)

        results = [p.value async for p in client.stream_with_context(Ping(value=3))]
        assert results == [0, 1, 2]

        await channel.close()
    finally:
        await server.stop(None)
