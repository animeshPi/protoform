"""
Phase 7 checkpoint: real grpc.aio server + client for all three streaming
cardinalities -- server-streaming, client-streaming, bidi -- same
real-wire-traffic standard as phase 6's unary test.
"""

from typing import AsyncIterator

import pytest

from protoform.schema import INT32, Field, Message
from protoform.service import Server, Service, make_client, rpc


class Num(Message):
    value: int = Field(1, type=INT32)


class Sum(Message):
    total: int = Field(1, type=INT32)


class MathService(Service, package="testapp"):
    @rpc
    async def count_up(self, request: Num) -> AsyncIterator[Num]:
        """unary_stream: server streams N responses back from one request."""
        for i in range(1, request.value + 1):
            yield Num(value=i)

    @rpc
    async def total(self, requests: AsyncIterator[Num]) -> Sum:
        """stream_unary: client streams requests, server returns one response."""
        total = 0
        async for n in requests:
            total += n.value
        return Sum(total=total)

    @rpc
    async def double_each(self, requests: AsyncIterator[Num]) -> AsyncIterator[Num]:
        """stream_stream: server streams back a transformed response per request."""
        async for n in requests:
            yield Num(value=n.value * 2)


async def _start_server():
    server = Server()
    port = server.add_insecure_port("127.0.0.1:0")
    server.register(MathService())
    await server.start()
    return server, port


@pytest.mark.asyncio
async def test_server_streaming_unary_stream():
    server, port = await _start_server()
    try:
        import grpc

        channel = grpc.aio.insecure_channel(f"127.0.0.1:{port}")
        client = make_client(MathService, channel)

        results = [n.value async for n in client.count_up(Num(value=5))]
        assert results == [1, 2, 3, 4, 5]

        await channel.close()
    finally:
        await server.stop(None)


@pytest.mark.asyncio
async def test_client_streaming_stream_unary():
    server, port = await _start_server()
    try:
        import grpc

        channel = grpc.aio.insecure_channel(f"127.0.0.1:{port}")
        client = make_client(MathService, channel)

        async def requests():
            for v in [1, 2, 3, 4]:
                yield Num(value=v)

        response = await client.total(requests())
        assert response.total == 10

        await channel.close()
    finally:
        await server.stop(None)


@pytest.mark.asyncio
async def test_bidi_streaming_stream_stream():
    server, port = await _start_server()
    try:
        import grpc

        channel = grpc.aio.insecure_channel(f"127.0.0.1:{port}")
        client = make_client(MathService, channel)

        async def requests():
            for v in [1, 2, 3]:
                yield Num(value=v)

        results = [n.value async for n in client.double_each(requests())]
        assert results == [2, 4, 6]

        await channel.close()
    finally:
        await server.stop(None)
