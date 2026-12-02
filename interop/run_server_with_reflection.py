"""
Same UserService as run_server.py, but with gRPC reflection enabled --
served using protoform's own generated FileDescriptorSet (via
protoform.reflection) fed into the official grpcio-reflection package.
Proves the descriptor converter produces bytes that a real, independent
reflection client can actually use, not just bytes the official
protobuf runtime can merely parse without crashing.
"""
import asyncio
import sys

sys.path.insert(0, "../src")

from grpc_reflection.v1alpha import reflection

from protoform.reflection import build_file_descriptor_set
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


async def main():
    server = Server()
    server.add_insecure_port("127.0.0.1:50062")
    server.register(UserService())

    # Build the real FileDescriptorSet with protoform's own converter,
    # then hand it to the official grpcio-reflection package -- we only
    # generate the schema description, grpcio-reflection serves it.
    fds_bytes = build_file_descriptor_set(
        "testapp", [GetUserRequest, User], [UserService]
    )
    from google.protobuf import descriptor_pb2
    fds = descriptor_pb2.FileDescriptorSet()
    fds.ParseFromString(fds_bytes)

    from google.protobuf import descriptor_pool
    pool = descriptor_pool.Default()
    for file_proto in fds.file:
        pool.Add(file_proto)

    reflection.enable_server_reflection(
        ["testapp.UserService", reflection.SERVICE_NAME], server._grpc_server, pool
    )

    await server.start()
    print("protoform server with REFLECTION listening on 127.0.0.1:50062", flush=True)
    await server.wait_for_termination()


if __name__ == "__main__":
    asyncio.run(main())
