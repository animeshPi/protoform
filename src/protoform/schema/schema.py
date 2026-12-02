"""
Schema resolution and the Message base class.

Schema building is LAZY: __init_subclass__ only captures the raw Field()
descriptors declared in the class body — it does NOT resolve annotations
yet. Resolution (typing.get_type_hints, which needs every referenced name
to actually exist) happens on first real use (first to_bytes/from_bytes,
or an explicit call), by which point every class in the module has been
defined. This is what makes forward references and self-references just
work, with no special syntax from the person writing the message class.
"""

from __future__ import annotations

import enum as _enum_module
import struct
import threading
import typing
from dataclasses import dataclass, field as dc_field

from ..encoding.nested import (
    encode_enum_field,
    encode_message_field,
    encode_repeated_message_field,
)
from ..encoding.repeated import (
    decode_packed_varints,
    encode_packed_varint_field,
    encode_repeated_string_field,
    encode_string_to_int32_map_field,
)
from ..encoding.scalars import (
    decode_double,
    decode_float,
    decode_length_delimited,
    encode_bool_field,
    encode_bytes_field,
    encode_double_field,
    encode_float_field,
    encode_string_field,
)
from ..encoding.varint import (
    WIRETYPE_LEN,
    WIRETYPE_VARINT,
    decode_tag,
    decode_varint,
    encode_tag,
    encode_varint,
    zigzag_decode,
    zigzag_encode,
)
from .field import Field
from .types import _FLOAT_HINTS, _ZIGZAG_INT_HINTS, WireHint

WIRETYPE_I32 = 5
WIRETYPE_I64 = 1


class FieldKind(_enum_module.Enum):
    STRING = "string"
    BYTES = "bytes"
    BOOL = "bool"
    INT = "int"
    FLOATING = "floating"
    ENUM = "enum"
    MESSAGE = "message"


@dataclass
class FieldSchema:
    name: str
    number: int
    kind: FieldKind
    repeated: bool = False
    is_map: bool = False
    wire_hint: WireHint | None = None
    message_type: type | None = None
    enum_type: type | None = None
    default_factory: typing.Callable = dc_field(default=lambda: None)


@dataclass
class Schema:
    fields: list[FieldSchema]
    by_number: dict[int, FieldSchema]


def _resolve_scalar_or_type(
    name: str, number: int, annotation, raw_field: Field
) -> FieldSchema:
    if annotation is str:
        return FieldSchema(name, number, FieldKind.STRING, default_factory=str)
    if annotation is bytes:
        return FieldSchema(name, number, FieldKind.BYTES, default_factory=bytes)
    if annotation is bool:
        return FieldSchema(name, number, FieldKind.BOOL, default_factory=bool)
    if annotation is int:
        if raw_field.wire_hint is None:
            raise TypeError(
                f"field {name!r}: 'int' is ambiguous in protobuf "
                f"(int32/int64/uint32/uint64/sint32/sint64) — pass an explicit "
                f"type=, e.g. Field({number}, type=INT32)."
            )
        return FieldSchema(
            name,
            number,
            FieldKind.INT,
            wire_hint=raw_field.wire_hint,
            default_factory=int,
        )
    if annotation is float:
        if raw_field.wire_hint not in _FLOAT_HINTS:
            raise TypeError(
                f"field {name!r}: 'float' is ambiguous (float vs double) — "
                f"pass type=FLOAT or type=DOUBLE, e.g. Field({number}, type=DOUBLE)."
            )
        return FieldSchema(
            name,
            number,
            FieldKind.FLOATING,
            wire_hint=raw_field.wire_hint,
            default_factory=float,
        )
    if isinstance(annotation, type) and issubclass(annotation, _enum_module.IntEnum):
        zero = annotation(0)
        return FieldSchema(
            name,
            number,
            FieldKind.ENUM,
            enum_type=annotation,
            default_factory=lambda: zero,
        )
    if isinstance(annotation, type) and issubclass(annotation, Message):
        return FieldSchema(
            name,
            number,
            FieldKind.MESSAGE,
            message_type=annotation,
            default_factory=lambda: None,
        )
    raise TypeError(f"field {name!r}: unsupported annotation {annotation!r}")


def _resolve_field(name: str, annotation, raw_field: Field) -> FieldSchema:
    origin = typing.get_origin(annotation)
    number = raw_field.number

    if origin is list:
        (elem_type,) = typing.get_args(annotation)
        fs = _resolve_scalar_or_type(name, number, elem_type, raw_field)
        fs.repeated = True
        fs.default_factory = list
        return fs

    if origin is dict:
        key_type, value_type = typing.get_args(annotation)
        if key_type is not str or value_type is not int:
            raise NotImplementedError(
                f"field {name!r}: only dict[str, int] maps are supported for now "
                f"(general map support is a later phase)"
            )
        if raw_field.wire_hint not in (None, WireHint.INT32):
            raise TypeError(
                f"field {name!r}: dict[str, int] maps are always int32 on the "
                f"wire; type={raw_field.wire_hint.name} would be ignored. "
                f"Drop type= (or use INT32)."
            )
        return FieldSchema(
            name,
            number,
            FieldKind.INT,
            is_map=True,
            wire_hint=WireHint.INT32,
            default_factory=dict,
        )

    return _resolve_scalar_or_type(name, number, annotation, raw_field)


def _build_schema(cls: type) -> Schema:
    hints = typing.get_type_hints(cls)
    fields = []
    for name, raw_field in cls.__raw_fields__.items():
        fields.append(_resolve_field(name, hints[name], raw_field))
    return Schema(fields=fields, by_number={fs.number: fs for fs in fields})


# ---- packed fixed-width (float/double) helpers — extends repeated.py's
#      packed-varint pattern to the fixed-width case, which phase 3 didn't
#      need since it only had scalar int/string types to deal with ----


def _pack_fmt(wire_hint: WireHint) -> tuple[str, int]:
    return ("<f", 4) if wire_hint is WireHint.FLOAT else ("<d", 8)


def _encode_packed_fixed(wire_hint: WireHint, values: list[float]) -> bytes:
    fmt, _ = _pack_fmt(wire_hint)
    return b"".join(struct.pack(fmt, v) for v in values)


def _decode_packed_fixed(wire_hint: WireHint, payload: bytes) -> list[float]:
    fmt, size = _pack_fmt(wire_hint)
    return [
        struct.unpack_from(fmt, payload, i)[0] for i in range(0, len(payload), size)
    ]


# ---- int wire hint <-> Python int, exploiting the "int32/int64/uint32/
#      uint64 are byte-identical on the wire" fact from phase 1 ----


def _to_wire_int(wire_hint: WireHint, value: int) -> int:
    if wire_hint in _ZIGZAG_INT_HINTS:
        return zigzag_encode(value)
    return value  # encode_varint already sign-extends negatives to 64 bits


def _from_wire_int(wire_hint: WireHint, raw: int) -> int:
    if wire_hint in _ZIGZAG_INT_HINTS:
        return zigzag_decode(raw)
    if wire_hint in (WireHint.UINT32, WireHint.UINT64):
        return raw
    if raw >= 1 << 63:  # reinterpret the 64-bit sign-extended pattern as signed
        raw -= 1 << 64
    return raw


# ---- encode/decode dispatch, one FieldSchema at a time ----


def _encode_field(fs: FieldSchema, value) -> bytes:
    if fs.is_map:
        return encode_string_to_int32_map_field(fs.number, value)

    if fs.repeated:
        if not value:
            return b""
        if fs.kind is FieldKind.STRING:
            return encode_repeated_string_field(fs.number, value)
        if fs.kind is FieldKind.MESSAGE:
            return encode_repeated_message_field(
                fs.number, [v.to_bytes() for v in value]
            )
        if fs.kind is FieldKind.BOOL:
            return encode_packed_varint_field(fs.number, [1 if v else 0 for v in value])
        if fs.kind is FieldKind.ENUM:
            return encode_packed_varint_field(fs.number, [int(v) for v in value])
        if fs.kind is FieldKind.INT:
            return encode_packed_varint_field(
                fs.number, [_to_wire_int(fs.wire_hint, v) for v in value]
            )
        if fs.kind is FieldKind.FLOATING:
            payload = _encode_packed_fixed(fs.wire_hint, value)
            return (
                encode_tag(fs.number, WIRETYPE_LEN)
                + encode_varint(len(payload))
                + payload
            )
        raise NotImplementedError(f"repeated {fs.kind} not yet supported")

    if fs.kind is FieldKind.STRING:
        return encode_string_field(fs.number, value)
    if fs.kind is FieldKind.BOOL:
        return encode_bool_field(fs.number, value)
    if fs.kind is FieldKind.ENUM:
        return encode_enum_field(fs.number, int(value))
    if fs.kind is FieldKind.MESSAGE:
        return encode_message_field(
            fs.number, None if value is None else value.to_bytes()
        )
    if fs.kind is FieldKind.FLOATING:
        encoder = (
            encode_float_field
            if fs.wire_hint is WireHint.FLOAT
            else encode_double_field
        )
        return encoder(fs.number, value)
    if fs.kind is FieldKind.INT:
        wire_value = _to_wire_int(fs.wire_hint, value)
        if wire_value == 0:
            return b""
        return encode_tag(fs.number, WIRETYPE_VARINT) + encode_varint(wire_value)
    raise NotImplementedError(f"singular {fs.kind} not yet supported")


def _decode_map_entry(entry_bytes: bytes) -> tuple[str, int]:
    key, value, offset = None, 0, 0
    while offset < len(entry_bytes):
        field_number, wire_type, offset = decode_tag(entry_bytes, offset)
        if field_number == 1:
            payload, offset = decode_length_delimited(entry_bytes, offset)
            key = payload.decode("utf-8")
        elif field_number == 2:
            raw, offset = decode_varint(entry_bytes, offset)
            value = _from_wire_int(WireHint.INT32, raw)
        else:
            offset = _skip_unknown(entry_bytes, offset, wire_type)
    return key, value


def _safe_enum(enum_type, value: int):
    """
    Real protobuf tolerates an enum value it doesn't recognize (forward
    compatibility -- a sender on a newer schema version may use an enum
    constant this reader's schema predates). Python's real enum.IntEnum
    is stricter than that and raises ValueError on an unknown value,
    which would crash the decoder outright. Confirmed this actually
    happens before fixing it (status=5 against a 0/1/2 enum raised
    ValueError, not a tolerant fallback). Fall back to the raw int,
    matching real protobuf's behavior rather than our enum type's.
    """
    try:
        return enum_type(value)
    except ValueError:
        return value


def _skip_unknown(data: bytes, offset: int, wire_type: int) -> int:
    if wire_type == WIRETYPE_VARINT:
        _, offset = decode_varint(data, offset)
    elif wire_type == WIRETYPE_LEN:
        _, offset = decode_length_delimited(data, offset)
    elif wire_type == 5:  # I32
        offset += 4
    elif wire_type == 1:  # I64
        offset += 8
    else:
        raise ValueError(f"unknown wire type {wire_type}")
    return offset


def _decode_into(
    instance, fs: FieldSchema, data: bytes, offset: int, wire_type: int
) -> int:
    if fs.is_map:
        entry_bytes, offset = decode_length_delimited(data, offset)
        key, value = _decode_map_entry(entry_bytes)
        getattr(instance, fs.name)[key] = value
        return offset

    if fs.repeated:
        if fs.kind in (FieldKind.STRING, FieldKind.MESSAGE):
            payload, offset = decode_length_delimited(data, offset)
            if fs.kind is FieldKind.STRING:
                getattr(instance, fs.name).append(payload.decode("utf-8"))
            else:
                getattr(instance, fs.name).append(fs.message_type.from_bytes(payload))
            return offset
        if fs.kind in (FieldKind.INT, FieldKind.ENUM, FieldKind.BOOL):
            # The protobuf spec requires decoders to accept BOTH the
            # packed (wire_type == LEN, what we always emit) and the
            # legacy/unpacked (wire_type == VARINT, one value per tag
            # occurrence) encodings for a repeated scalar field -- real
            # proto2 senders, and some proto3 implementations, may emit
            # unpacked. Confirmed this crashed before the fix: a genuine
            # 3-element unpacked repeated field raised "truncated
            # length-delimited field", because the code unconditionally
            # tried to read a LEN-style length prefix out of varint bytes.
            if wire_type == WIRETYPE_LEN:
                payload, offset = decode_length_delimited(data, offset)
                raw_values = decode_packed_varints(payload)
            else:
                v, offset = decode_varint(data, offset)
                raw_values = [v]
            target = getattr(instance, fs.name)
            if fs.kind is FieldKind.ENUM:
                target.extend(_safe_enum(fs.enum_type, v) for v in raw_values)
            elif fs.kind is FieldKind.BOOL:
                target.extend(bool(v) for v in raw_values)
            else:
                target.extend(_from_wire_int(fs.wire_hint, v) for v in raw_values)
            return offset
        if fs.kind is FieldKind.FLOATING:
            # Same packed-vs-unpacked tolerance, for the fixed-width case:
            # unpacked here means one I32/I64-wiretype element per tag
            # occurrence instead of one LEN blob. Confirmed this also
            # crashed before the fix ("truncated varint", since it tried
            # to varint-decode a length prefix from raw float bytes).
            if wire_type == WIRETYPE_LEN:
                payload, offset = decode_length_delimited(data, offset)
                getattr(instance, fs.name).extend(
                    _decode_packed_fixed(fs.wire_hint, payload)
                )
            else:
                decoder = (
                    decode_float if fs.wire_hint is WireHint.FLOAT else decode_double
                )
                v, offset = decoder(data, offset)
                getattr(instance, fs.name).append(v)
            return offset
        raise NotImplementedError(f"repeated {fs.kind} not yet supported")

    if fs.kind is FieldKind.STRING:
        payload, offset = decode_length_delimited(data, offset)
        setattr(instance, fs.name, payload.decode("utf-8"))
    elif fs.kind is FieldKind.BOOL:
        v, offset = decode_varint(data, offset)
        setattr(instance, fs.name, bool(v))
    elif fs.kind is FieldKind.ENUM:
        v, offset = decode_varint(data, offset)
        setattr(instance, fs.name, _safe_enum(fs.enum_type, v))
    elif fs.kind is FieldKind.MESSAGE:
        payload, offset = decode_length_delimited(data, offset)
        setattr(instance, fs.name, fs.message_type.from_bytes(payload))
    elif fs.kind is FieldKind.FLOATING:
        decoder = decode_float if fs.wire_hint is WireHint.FLOAT else decode_double
        v, offset = decoder(data, offset)
        setattr(instance, fs.name, v)
    elif fs.kind is FieldKind.INT:
        v, offset = decode_varint(data, offset)
        setattr(instance, fs.name, _from_wire_int(fs.wire_hint, v))
    else:
        raise NotImplementedError(f"singular {fs.kind} not yet supported")
    return offset


class Message:
    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        cls.__raw_fields__ = {
            name: value for name, value in vars(cls).items() if isinstance(value, Field)
        }
        cls.__schema__ = None  # built lazily — see module docstring
        cls.__schema_lock__ = threading.Lock()

    @classmethod
    def _ensure_schema(cls) -> Schema:
        # Double-checked locking: the plain "if None: build" version isn't
        # a correctness bug on its own (_build_schema is pure -- no shared
        # state gets mutated, so a losing thread's redundant build just
        # gets thrown away), but it's a real, if rare, wasted-work race
        # under concurrent first-use. Worth closing properly rather than
        # leaving as a known gap, given this is a server library.
        if cls.__schema__ is None:
            with cls.__schema_lock__:
                if cls.__schema__ is None:
                    cls.__schema__ = _build_schema(cls)
        return cls.__schema__

    def __init__(self, **kwargs):
        schema = type(self)._ensure_schema()
        for fs in schema.fields:
            setattr(
                self,
                fs.name,
                kwargs[fs.name] if fs.name in kwargs else fs.default_factory(),
            )

    def to_bytes(self) -> bytes:
        schema = type(self)._ensure_schema()
        out = bytearray()
        for fs in schema.fields:
            out += _encode_field(fs, getattr(self, fs.name))
        return bytes(out)

    @classmethod
    def from_bytes(cls, data: bytes) -> "Message":
        schema = cls._ensure_schema()
        instance = cls()
        offset = 0
        while offset < len(data):
            field_number, wire_type, offset = decode_tag(data, offset)
            fs = schema.by_number.get(field_number)
            if fs is None:
                offset = _skip_unknown(data, offset, wire_type)
                continue
            offset = _decode_into(instance, fs, data, offset, wire_type)
        return instance

    def __eq__(self, other):
        if type(self) is not type(other):
            return NotImplemented
        schema = type(self)._ensure_schema()
        return all(
            getattr(self, fs.name) == getattr(other, fs.name) for fs in schema.fields
        )

    def __repr__(self):
        schema = type(self)._ensure_schema()
        parts = ", ".join(
            f"{fs.name}={getattr(self, fs.name)!r}" for fs in schema.fields
        )
        return f"{type(self).__name__}({parts})"

    def __hash__(self):
        """
        Defining __eq__ without __hash__ makes Python set __hash__ to None
        (unhashable) -- that was a real gap, not a design choice. Built on
        field VALUES, not to_bytes() output: __eq__ compares map fields as
        plain dicts (order-independent), but to_bytes() for a multi-entry
        map can differ in byte order for two dicts that are == (see phase 3's
        map-ordering finding) -- hashing raw bytes would violate hash/eq
        consistency in exactly that case. frozenset(dict.items()) sidesteps
        it the same order-independent way __eq__ already does.
        """
        schema = type(self)._ensure_schema()
        parts = []
        for fs in schema.fields:
            value = getattr(self, fs.name)
            if fs.is_map:
                parts.append(frozenset(value.items()))
            elif fs.repeated:
                parts.append(tuple(value))
            else:
                parts.append(value)
        return hash((type(self), tuple(parts)))
