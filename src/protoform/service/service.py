"""
Service — collects @rpc-tagged methods into a routing table (name ->
request/response types, cardinality, bound behavior), lazily, same
pattern as Message._ensure_schema().

Phase 6 scope: unary-unary only. Streaming cardinalities ARE detected
from the signature (so you get a clear error now rather than a wrong
answer later) but raise NotImplementedError until phase 7.
"""

from __future__ import annotations

import inspect
import threading
import typing
from dataclasses import dataclass

from ..schema import Message


class Cardinality:
    UNARY_UNARY = "unary_unary"
    UNARY_STREAM = "unary_stream"
    STREAM_UNARY = "stream_unary"
    STREAM_STREAM = "stream_stream"


@dataclass
class RpcMethod:
    py_name: str
    wire_name: str
    request_type: type
    response_type: type
    cardinality: str
    takes_context: bool
    func: typing.Callable


def _resolve_rpc(py_name: str, func: typing.Callable) -> RpcMethod:
    hints = typing.get_type_hints(func)
    sig = inspect.signature(func)
    params = [p for p in sig.parameters.values() if p.name != "self"]

    if not params:
        raise TypeError(f"rpc {py_name!r}: must take a request parameter")
    request_param = params[0]
    takes_context = len(params) > 1

    request_annotation = hints[request_param.name]
    response_annotation = hints["return"]

    request_origin = typing.get_origin(request_annotation)
    response_origin = typing.get_origin(response_annotation)

    request_streaming = request_origin is not None and _is_streaming(request_annotation)
    response_streaming = response_origin is not None and _is_streaming(response_annotation)

    request_type = typing.get_args(request_annotation)[0] if request_streaming else request_annotation
    response_type = typing.get_args(response_annotation)[0] if response_streaming else response_annotation

    if not request_streaming and not response_streaming:
        cardinality = Cardinality.UNARY_UNARY
    elif not request_streaming and response_streaming:
        cardinality = Cardinality.UNARY_STREAM
    elif request_streaming and not response_streaming:
        cardinality = Cardinality.STREAM_UNARY
    else:
        cardinality = Cardinality.STREAM_STREAM

    for t, label in ((request_type, "request"), (response_type, "response")):
        if not (isinstance(t, type) and issubclass(t, Message)):
            raise TypeError(f"rpc {py_name!r}: {label} type {t!r} must be a Message subclass")

    wire_name = getattr(func, "__rpc_wire_name__", py_name)
    return RpcMethod(
        py_name=py_name,
        wire_name=wire_name,
        request_type=request_type,
        response_type=response_type,
        cardinality=cardinality,
        takes_context=takes_context,
        func=func,
    )


def _is_streaming(annotation) -> bool:
    import collections.abc

    origin = typing.get_origin(annotation)
    return origin is collections.abc.AsyncIterator or origin is typing.AsyncIterator


class Service:
    def __init_subclass__(cls, package: str | None = None, **kwargs):
        super().__init_subclass__(**kwargs)
        cls.__package__name__ = package
        cls.__raw_rpcs__ = {
            name: value
            for name, value in vars(cls).items()
            if callable(value) and getattr(value, "__is_rpc__", False)
        }
        cls.__methods__ = None  # built lazily
        cls.__methods_lock__ = threading.Lock()

    @classmethod
    def _ensure_methods(cls) -> dict[str, RpcMethod]:
        # Same double-checked locking as Message._ensure_schema, same
        # reasoning: this is specifically a server-side concern, where
        # concurrent first requests hitting an unregistered-yet service
        # is a real scenario, not a hypothetical one.
        if cls.__methods__ is None:
            with cls.__methods_lock__:
                if cls.__methods__ is None:
                    cls.__methods__ = {
                        name: _resolve_rpc(name, func) for name, func in cls.__raw_rpcs__.items()
                    }
        return cls.__methods__

    @classmethod
    def full_service_name(cls) -> str:
        package = getattr(cls, "__package__name__", None)
        return f"{package}.{cls.__name__}" if package else cls.__name__
