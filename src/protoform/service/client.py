"""
make_client — one bound callable per @rpc method, over a real
grpc.aio.Channel, no generated stub class.

Calling convention per cardinality (this is just grpc.aio's own
convention, passed through -- nothing custom built on top of it):
    unary_unary:   response = await client.get_user(request)
    unary_stream:  async for resp in client.list_users(request): ...
    stream_unary:  response = await client.upload(request_async_iterator)
    stream_stream: async for resp in client.chat(request_async_iterator): ...
"""

from __future__ import annotations

import grpc

from .service import Cardinality, Service

_CHANNEL_METHOD = {
    Cardinality.UNARY_UNARY: "unary_unary",
    Cardinality.UNARY_STREAM: "unary_stream",
    Cardinality.STREAM_UNARY: "stream_unary",
    Cardinality.STREAM_STREAM: "stream_stream",
}


class _GeneratedClient:
    pass


def make_client(service_cls: type[Service], channel: "grpc.aio.Channel"):
    methods = service_cls._ensure_methods()
    client = _GeneratedClient()

    for method in methods.values():
        path = f"/{service_cls.full_service_name()}/{method.wire_name}"
        channel_method = getattr(channel, _CHANNEL_METHOD[method.cardinality])
        call = channel_method(
            path,
            request_serializer=method.request_type.to_bytes,
            response_deserializer=method.response_type.from_bytes,
        )
        setattr(client, method.py_name, call)

    return client
