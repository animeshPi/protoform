"""
Real protoform server for the cross-language interop check -- same
UserService logic as tests/test_service.py, run standalone so an
independent Rust tonic client can call it.
"""
import asyncio
import sys

sys.path.insert(0, "../src")

from protoform.schema import INT32, Field, Message
from protoform.service import Server, Service, rpc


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


async def main():
    server = Server()
    server.add_insecure_port("127.0.0.1:50061")
    server.register(UserService())
    await server.start()
    print("protoform server listening on 127.0.0.1:50061", flush=True)
    await server.wait_for_termination()


if __name__ == "__main__":
    asyncio.run(main())
