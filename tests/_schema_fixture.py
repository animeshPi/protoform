"""Fixture schema module for module-discovery and CLI tests.

Defines Order, Receipt and OrderService itself. It also IMPORTS Shared and
Unrelated from another module, which is the point:

  - Shared is referenced by Order, so it must appear in the descriptor via
    reachability even though it isn't defined here.
  - Unrelated is imported but never referenced, so it must NOT appear:
    discovery is about what the module defines, not what it can see.

OrderAlias is a second name for the same class, to check that aliases don't
turn into a duplicate-type error.
"""

from _schema_fixture_other import Shared, Unrelated  # noqa: F401  (imported on purpose)

from protoform.schema import INT32, Field, Message
from protoform.service import Service, rpc


class Order(Message):
    id: int = Field(1, type=INT32)
    shared: Shared = Field(2)


class Receipt(Message):
    text: str = Field(1)


OrderAlias = Order


class OrderService(Service, package="fixture_pkg"):
    @rpc
    async def place(self, request: Order) -> Receipt:
        return Receipt(text="ok")
