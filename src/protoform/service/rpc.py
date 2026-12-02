"""
@rpc — marks a Service method as network-reachable.

Deliberately just a tag, nothing more: `func.__is_rpc__ = True` plus an
optional wire name override. All the real work (resolving request/response
types, determining cardinality) happens lazily in Service._ensure_methods(),
for the same forward-reference reason Message._ensure_schema() is lazy —
don't force every referenced Message class to already exist at the moment
the decorator runs.

Usable bare or parameterized:
    @rpc
    async def get_user(self, request: GetUserRequest) -> User: ...

    @rpc(name="ListUsers")
    async def list_users(self, request: ListUsersRequest) -> AsyncIterator[User]: ...
"""

from __future__ import annotations


def rpc(func=None, *, name: str | None = None):
    def decorator(f):
        f.__is_rpc__ = True
        f.__rpc_wire_name__ = name or f.__name__
        return f

    if func is not None:
        return decorator(func)  # bare @rpc
    return decorator  # @rpc(name=...)
