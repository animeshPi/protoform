"""Second fixture module: owns classes that _schema_fixture merely imports.

Underscore-prefixed so pytest doesn't try to collect it as a test module.
"""

from protoform.schema import INT32, Field, Message


class Shared(Message):
    code: int = Field(1, type=INT32)


class Unrelated(Message):
    note: str = Field(1)
