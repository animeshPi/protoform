"""
Phase 6 checkpoint: NOT a mock. An actual grpc.aio server listening on a
real localhost port, called by an actual grpc.aio client, exchanging real
HTTP/2 gRPC wire traffic -- with no .proto file and no protoc anywhere in
this path. This is the actual interop proof for v1, per the blueprint.
"""

import asyncio

import pytest

from protoform.schema import INT32, Field, Message
from protoform.service import Server, Service, make_client, rpc


class GetUserRequest(Message):
    id: int = Field(1, type=INT32)


class User(Message):
    id: int = Field(1, type=INT32)
    name: str = Field(2)


class UserService(Service, package="testapp"):
    @rpc
    async def get_user(self, request: GetUserRequest) -> User:
        return User(id=request.id, name=f"user-{request.id}")

    @rpc(name="Echo")
    async def echo(self, request: User) -> User:
        return request


@pytest.mark.asyncio
async def test_real_unary_call_over_real_grpc():
    server = Server()
    port = server.add_insecure_port("127.0.0.1:0")
    server.register(UserService())
    await server.start()

    try:
        import grpc

        channel = grpc.aio.insecure_channel(f"127.0.0.1:{port}")
        client = make_client(UserService, channel)

        response = await client.get_user(GetUserRequest(id=42))

        assert isinstance(response, User)
        assert response.id == 42
        assert response.name == "user-42"

        await channel.close()
    finally:
        await server.stop(None)


@pytest.mark.asyncio
async def test_wire_name_override_is_used_on_the_wire():
    server = Server()
    port = server.add_insecure_port("127.0.0.1:0")
    server.register(UserService())
    await server.start()

    try:
        import grpc

        channel = grpc.aio.insecure_channel(f"127.0.0.1:{port}")

        # bypass make_client entirely -- hit the raw grpc path to prove
        # the wire name really is "Echo", not the python method name "echo"
        call = channel.unary_unary(
            "/testapp.UserService/Echo",
            request_serializer=User.to_bytes,
            response_deserializer=User.from_bytes,
        )
        response = await call(User(id=7, name="raw-path-check"))
        assert response == User(id=7, name="raw-path-check")

        await channel.close()
    finally:
        await server.stop(None)

# Streaming cardinalities were a NotImplementedError placeholder here through
# phase 6; real coverage now lives in tests/test_streaming.py (phase 7).
