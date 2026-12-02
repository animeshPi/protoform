"""
A genuinely "cold" client: does NOT import protoform's User/GetUserRequest
classes at all. Discovers the entire schema at runtime purely via gRPC
reflection, builds dynamic message classes from what it discovers, and
makes a real call -- exactly what grpcurl does internally, proving the
same thing: protoform's generated descriptor bytes are not just
parseable but genuinely USABLE by an independent consumer with zero
compile-time schema knowledge.
"""
import asyncio

import grpc
from google.protobuf import descriptor_pb2, descriptor_pool, message_factory
from grpc_reflection.v1alpha import reflection_pb2, reflection_pb2_grpc


async def main():
    channel = grpc.aio.insecure_channel("127.0.0.1:50062")
    reflection_stub = reflection_pb2_grpc.ServerReflectionStub(channel)

    # Ask the server, at runtime, for the descriptor of testapp.UserService
    # -- this client has no prior knowledge of what fields/types exist.
    request = reflection_pb2.ServerReflectionRequest(
        file_containing_symbol="testapp.UserService"
    )

    async def request_iter():
        yield request

    pool = descriptor_pool.DescriptorPool()
    file_proto_bytes = None
    async for response in reflection_stub.ServerReflectionInfo(request_iter()):
        fd_response = response.file_descriptor_response
        for raw in fd_response.file_descriptor_proto:
            file_proto = descriptor_pb2.FileDescriptorProto()
            file_proto.ParseFromString(raw)
            pool.Add(file_proto)
            file_proto_bytes = raw

    assert file_proto_bytes is not None, "reflection returned nothing -- schema discovery failed"

    # Build REAL message classes dynamically from the discovered schema --
    # no import of protoform.schema.Message anywhere in this file.
    request_desc = pool.FindMessageTypeByName("testapp.GetUserRequest")
    response_desc = pool.FindMessageTypeByName("testapp.User")
    DynamicGetUserRequest = message_factory.GetMessageClass(request_desc)
    DynamicUser = message_factory.GetMessageClass(response_desc)

    print("Discovered GetUserRequest fields:", [f.name for f in request_desc.fields])
    print("Discovered User fields:", [f.name for f in response_desc.fields])

    # Make the actual call using only what reflection told us.
    call = channel.unary_unary(
        "/testapp.UserService/get_user",
        request_serializer=DynamicGetUserRequest.SerializeToString,
        response_deserializer=DynamicUser.FromString,
    )
    response = await call(DynamicGetUserRequest(id=42))

    assert response.id == 42
    assert response.name == "user-42"
    print("COLD CLIENT CALL RESULT:", response)
    print("ALL REFLECTION CHECKS PASSED -- schema discovered and used with zero prior knowledge")

    await channel.close()


if __name__ == "__main__":
    asyncio.run(main())
