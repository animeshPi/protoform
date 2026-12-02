"""
Field() — a data descriptor, placed in a Message subclass's class body.

Only carries the number and (for ambiguous types) an explicit wire hint.
Everything else about the field — its name, whether it's repeated/map,
what message/enum type it points to — is derived later from the class's
real type annotation, lazily, in schema.py.
"""

from __future__ import annotations

from .types import _INT_RANGES, WireHint, check_int_range


class Field:
    def __init__(self, number: int, *, type: WireHint | None = None):
        self.number = number
        self.wire_hint = type
        self.name: str | None = None  # filled in by __set_name__

    def __set_name__(self, owner, name):
        self.name = name

    def __get__(self, instance, owner=None):
        if instance is None:
            return self
        return instance.__dict__.get(f"_{self.name}")

    def __set__(self, instance, value):
        # Validated here, at assignment, rather than deferred to
        # to_bytes() -- matches the real protobuf runtime's own timing
        # (confirmed: TestInt(value=2**31) raises immediately, not on
        # serialize). Doesn't need the full resolved schema -- wire_hint
        # is already known directly from this Field() declaration.
        if isinstance(value, dict):
            # Map support is scoped to dict[str, int] with an implicit
            # int32 value type (see schema.py's map resolution) -- a map
            # Field() isn't required to pass type=, so self.wire_hint is
            # often None here. Checked unconditionally against INT32
            # rather than nested under the wire_hint guard below, which
            # would silently skip validation for exactly the common case.
            for v in value.values():
                check_int_range(v, WireHint.INT32, self.name)
        elif self.wire_hint in _INT_RANGES:
            if isinstance(value, list):
                for v in value:
                    check_int_range(v, self.wire_hint, self.name)
            elif not isinstance(value, bool):  # bool is an int subclass; not our concern here
                check_int_range(value, self.wire_hint, self.name)
        instance.__dict__[f"_{self.name}"] = value
