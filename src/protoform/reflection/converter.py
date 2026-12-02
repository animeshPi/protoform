"""
Converts protoform Message/Service classes into real FileDescriptorSet
bytes, using protoform's own encoder (see descriptor_schema.py for why:
no new runtime dependency on the `protobuf` package).

Map fields (dict[K, V]) become `repeated Owner.XxxEntry`, with a
synthesized nested XxxEntry type {K key = 1; V value = 2;} carrying
options.map_entry = true -- exactly what protoc derives from `map<K, V>`,
so other languages generate a native map type.
"""

from __future__ import annotations

from ..encoding.nested import encode_repeated_message_field
from ..encoding.scalars import encode_bool_field, encode_string_field
from ..encoding.varint import WIRETYPE_LEN, WIRETYPE_VARINT, encode_tag, encode_varint
from ..schema.schema import FieldKind, Message
from ..schema.types import WireHint
from ..service.service import Cardinality, Service
from . import descriptor_schema as ds


def _encode_varint_field(field_number: int, value: int) -> bytes:
    """Unconditional varint field encoding (no default-omission) -- used
    for enum-typed fields like FieldDescriptorProto.type/.label, which
    must always be written even when their value happens to be 0, since
    these aren't protoform Message fields subject to our own omission
    rules -- they're us hand-encoding someone else's wire format."""
    return encode_tag(field_number, WIRETYPE_VARINT) + encode_varint(value)


_WIRE_HINT_TO_TYPE = {
    WireHint.INT32: ds.TYPE_INT32,
    WireHint.INT64: ds.TYPE_INT64,
    WireHint.UINT32: ds.TYPE_UINT32,
    WireHint.UINT64: ds.TYPE_UINT64,
    WireHint.SINT32: ds.TYPE_SINT32,
    WireHint.SINT64: ds.TYPE_SINT64,
    WireHint.FLOAT: ds.TYPE_FLOAT,
    WireHint.DOUBLE: ds.TYPE_DOUBLE,
}


def _qualify(package: str, name: str) -> str:
    return f".{package}.{name}" if package else f".{name}"


def _map_entry_name(field_name: str) -> str:
    """protoc's rule for the synthesized nested type behind a map field:
    upper-camel-case the field name, then append "Entry" (tag_counts ->
    TagCountsEntry). Generated code in other languages exposes this name
    (e.g. Java's TagCountsEntry), so it has to match what protoc would
    have derived from an equivalent hand-written `map<...>` field."""
    out: list[str] = []
    capitalize_next = True
    for ch in field_name:
        if ch == "_":
            capitalize_next = True
        elif capitalize_next:
            out.append(ch.upper())
            capitalize_next = False
        else:
            out.append(ch)
    return "".join(out) + "Entry"


def _encode_map_entry_descriptor(entry_name: str, fs, package: str) -> bytes:
    """DescriptorProto for the nested map-entry type behind a map field:
    `{ K key = 1; V value = 2; }` with options.map_entry set, K and V being
    the field's real key and value types."""
    key_type, _ = _scalar_type_and_name(fs.key_kind, fs.key_hint, None, None, package)
    value_type, value_type_name = _scalar_type_and_name(
        fs.kind, fs.wire_hint, fs.enum_type, fs.message_type, package
    )

    key = bytearray()
    key += encode_string_field(ds.FIELD_DESCRIPTOR_PROTO["name"], "key")
    key += _encode_varint_field(ds.FIELD_DESCRIPTOR_PROTO["number"], 1)
    key += _encode_varint_field(ds.FIELD_DESCRIPTOR_PROTO["label"], ds.LABEL_OPTIONAL)
    key += _encode_varint_field(ds.FIELD_DESCRIPTOR_PROTO["type"], key_type)

    value = bytearray()
    value += encode_string_field(ds.FIELD_DESCRIPTOR_PROTO["name"], "value")
    value += _encode_varint_field(ds.FIELD_DESCRIPTOR_PROTO["number"], 2)
    value += _encode_varint_field(ds.FIELD_DESCRIPTOR_PROTO["label"], ds.LABEL_OPTIONAL)
    value += _encode_varint_field(ds.FIELD_DESCRIPTOR_PROTO["type"], value_type)
    if value_type_name is not None:
        value += encode_string_field(
            ds.FIELD_DESCRIPTOR_PROTO["type_name"], value_type_name
        )

    # MessageOptions { bool map_entry = 7; } -- written unconditionally;
    # encode_bool_field would omit a false, but here it is always true.
    options = _encode_varint_field(ds.MESSAGE_OPTIONS["map_entry"], 1)

    out = bytearray()
    out += encode_string_field(ds.DESCRIPTOR_PROTO["name"], entry_name)
    out += encode_repeated_message_field(
        ds.DESCRIPTOR_PROTO["field"], [bytes(key), bytes(value)]
    )
    out += (
        encode_tag(ds.DESCRIPTOR_PROTO["options"], WIRETYPE_LEN)
        + encode_varint(len(options))
        + options
    )
    return bytes(out)


def _scalar_type_and_name(
    kind, wire_hint, enum_type, message_type, package: str
) -> tuple[int, str | None]:
    if kind is FieldKind.STRING:
        return ds.TYPE_STRING, None
    if kind is FieldKind.BYTES:
        return ds.TYPE_BYTES, None
    if kind is FieldKind.BOOL:
        return ds.TYPE_BOOL, None
    if kind in (FieldKind.INT, FieldKind.FLOATING):
        return _WIRE_HINT_TO_TYPE[wire_hint], None
    if kind is FieldKind.ENUM:
        return ds.TYPE_ENUM, _qualify(package, enum_type.__name__)
    if kind is FieldKind.MESSAGE:
        return ds.TYPE_MESSAGE, _qualify(package, message_type.__name__)
    raise NotImplementedError(
        f"unsupported field kind for descriptor generation: {kind}"
    )


def _field_type_and_type_name(fs, package: str) -> tuple[int, str | None]:
    if fs.is_map:
        raise AssertionError(
            "map fields are encoded by _encode_descriptor_proto, not here"
        )
    return _scalar_type_and_name(
        fs.kind, fs.wire_hint, fs.enum_type, fs.message_type, package
    )


def _encode_field_descriptor_proto(fs, package: str, owner_name: str) -> bytes:
    # package is threaded through explicitly as a parameter, not module-
    # level state -- a mutable global here would be a real concurrency
    # bug (two threads building descriptors for different packages at
    # once could corrupt each other's output), the same class of issue
    # the earlier thread-safety audit closed elsewhere in this project.
    if fs.is_map:
        # A map field is `repeated <Owner>.<Name>Entry`.
        type_num = ds.TYPE_MESSAGE
        type_name = _qualify(package, f"{owner_name}.{_map_entry_name(fs.name)}")
        label = ds.LABEL_REPEATED
    else:
        type_num, type_name = _field_type_and_type_name(fs, package)
        label = ds.LABEL_REPEATED if fs.repeated else ds.LABEL_OPTIONAL

    out = bytearray()
    out += encode_string_field(ds.FIELD_DESCRIPTOR_PROTO["name"], fs.name)
    out += _encode_varint_field(ds.FIELD_DESCRIPTOR_PROTO["number"], fs.number)
    out += _encode_varint_field(ds.FIELD_DESCRIPTOR_PROTO["label"], label)
    out += _encode_varint_field(ds.FIELD_DESCRIPTOR_PROTO["type"], type_num)
    if type_name is not None:
        out += encode_string_field(ds.FIELD_DESCRIPTOR_PROTO["type_name"], type_name)
    return bytes(out)


def _encode_descriptor_proto(message_cls, package: str) -> bytes:
    schema = message_cls._ensure_schema()
    owner = message_cls.__name__
    field_bytes_list = [
        _encode_field_descriptor_proto(fs, package, owner) for fs in schema.fields
    ]

    entries: dict[str, object] = {}  # entry type name -> the field that produced it
    for fs in schema.fields:
        if not fs.is_map:
            continue
        entry_name = _map_entry_name(fs.name)
        if entry_name in entries:
            raise ValueError(
                f"{owner}: map fields {entries[entry_name].name!r} and {fs.name!r} "
                f"would both generate a nested type named {entry_name!r}; "
                f"rename one of them."
            )
        entries[entry_name] = fs

    out = bytearray()
    out += encode_string_field(ds.DESCRIPTOR_PROTO["name"], owner)
    out += encode_repeated_message_field(ds.DESCRIPTOR_PROTO["field"], field_bytes_list)
    out += encode_repeated_message_field(
        ds.DESCRIPTOR_PROTO["nested_type"],
        [
            _encode_map_entry_descriptor(name, fs, package)
            for name, fs in entries.items()
        ],
    )
    return bytes(out)


def _encode_enum_value_descriptor_proto(name: str, number: int) -> bytes:
    out = bytearray()
    out += encode_string_field(ds.ENUM_VALUE_DESCRIPTOR_PROTO["name"], name)
    out += _encode_varint_field(ds.ENUM_VALUE_DESCRIPTOR_PROTO["number"], number)
    return bytes(out)


def _encode_enum_descriptor_proto(enum_cls) -> bytes:
    value_bytes_list = [
        _encode_enum_value_descriptor_proto(member.name, member.value)
        for member in enum_cls
    ]
    out = bytearray()
    out += encode_string_field(ds.ENUM_DESCRIPTOR_PROTO["name"], enum_cls.__name__)
    out += encode_repeated_message_field(
        ds.ENUM_DESCRIPTOR_PROTO["value"], value_bytes_list
    )
    return bytes(out)


def _encode_method_descriptor_proto(method, package: str) -> bytes:
    out = bytearray()
    out += encode_string_field(ds.METHOD_DESCRIPTOR_PROTO["name"], method.wire_name)
    out += encode_string_field(
        ds.METHOD_DESCRIPTOR_PROTO["input_type"],
        _qualify(package, method.request_type.__name__),
    )
    out += encode_string_field(
        ds.METHOD_DESCRIPTOR_PROTO["output_type"],
        _qualify(package, method.response_type.__name__),
    )
    client_streaming = method.cardinality in (
        Cardinality.STREAM_UNARY,
        Cardinality.STREAM_STREAM,
    )
    server_streaming = method.cardinality in (
        Cardinality.UNARY_STREAM,
        Cardinality.STREAM_STREAM,
    )
    out += encode_bool_field(
        ds.METHOD_DESCRIPTOR_PROTO["client_streaming"], client_streaming
    )
    out += encode_bool_field(
        ds.METHOD_DESCRIPTOR_PROTO["server_streaming"], server_streaming
    )
    return bytes(out)


def _encode_service_descriptor_proto(service_cls, package: str) -> bytes:
    methods = service_cls._ensure_methods()
    method_bytes_list = [
        _encode_method_descriptor_proto(m, package) for m in methods.values()
    ]
    out = bytearray()
    out += encode_string_field(
        ds.SERVICE_DESCRIPTOR_PROTO["name"], service_cls.__name__
    )
    out += encode_repeated_message_field(
        ds.SERVICE_DESCRIPTOR_PROTO["method"], method_bytes_list
    )
    return bytes(out)


def _collect_types(messages, services):
    """BFS over message/enum fields (and RPC request/response types) to
    find every type reachable from the given roots -- all emitted as
    sibling top-level types in one file rather than nested, which is
    semantically equivalent in protobuf (nesting is a namespacing
    convenience, not a requirement) and considerably simpler to get right."""
    # Types are keyed by bare class name because that is what ends up in the
    # descriptor (.package.Name). Two DIFFERENT classes sharing a name would
    # therefore collapse into one entry and the descriptor would silently
    # describe only whichever was seen first -- confirmed by probing the
    # earlier version of this function, which dropped one with no error. So
    # a name collision between distinct classes is a hard error here, not a
    # dedup. Dedup is by class identity: listing the same class twice, or
    # reaching it by two paths, is fine.
    seen_messages: dict[str, type] = {}
    seen_enums: dict[str, type] = {}
    queue = list(messages)

    for service_cls in services:
        for method in service_cls._ensure_methods().values():
            queue.append(method.request_type)
            queue.append(method.response_type)

    def _collision(kind: str, existing: type, new: type) -> ValueError:
        return ValueError(
            f"two different {kind} classes are both named {new.__name__!r} "
            f"({existing.__module__}.{existing.__qualname__} and "
            f"{new.__module__}.{new.__qualname__}); a descriptor identifies "
            f"types by name within a package, so one would silently replace "
            f"the other. Rename one of them."
        )

    while queue:
        msg_cls = queue.pop()
        existing = seen_messages.get(msg_cls.__name__)
        if existing is msg_cls:
            continue
        if existing is not None:
            raise _collision("message", existing, msg_cls)
        seen_messages[msg_cls.__name__] = msg_cls
        for fs in msg_cls._ensure_schema().fields:
            if fs.kind is FieldKind.MESSAGE:
                queue.append(fs.message_type)
            elif fs.kind is FieldKind.ENUM:
                existing_enum = seen_enums.get(fs.enum_type.__name__)
                if existing_enum is None:
                    seen_enums[fs.enum_type.__name__] = fs.enum_type
                elif existing_enum is not fs.enum_type:
                    raise _collision("enum", existing_enum, fs.enum_type)

    # Messages and enums share one namespace in protobuf too.
    clash = seen_messages.keys() & seen_enums.keys()
    if clash:
        raise ValueError(
            f"a message and an enum are both named {sorted(clash)[0]!r}; "
            f"messages and enums share one namespace within a package."
        )

    return list(seen_messages.values()), list(seen_enums.values())


def _discover(module) -> tuple[list[type], list[type]]:
    """Message and Service subclasses DEFINED in `module`, in definition order.

    Defined, not merely present: a schema module routinely imports classes
    from elsewhere (a shared Address, say), and re-exporting those into this
    module's descriptor would be wrong -- they belong to their own module's
    schema. cls.__module__ is the reliable test, since it records where the
    class statement actually ran, regardless of how the name got here.
    Aliases (X = Y) resolve to one class and are de-duplicated downstream by
    identity.
    """
    messages: list[type] = []
    services: list[type] = []
    for obj in vars(module).values():
        if not isinstance(obj, type) or obj.__module__ != module.__name__:
            continue
        if issubclass(obj, Message) and obj is not Message:
            messages.append(obj)
        elif issubclass(obj, Service) and obj is not Service:
            services.append(obj)
    return messages, services


def build_file_descriptor_set(
    package: str, messages=(), services=(), *, module=None
) -> bytes:
    """
    Real FileDescriptorSet bytes for Message/Service classes, as a single
    proto3 file. Everything transitively reachable from the given classes
    (message and enum fields, RPC request/response types) is included.

    Say what to describe in exactly one of two ways:

        build_file_descriptor_set("myapp", module=myapp.schema)
            every Message/Service subclass defined in that module

        build_file_descriptor_set("myapp", [User], [UserService])
            exactly these classes

    Mixing them is an error rather than a union, since "also include these"
    versus "only these" is precisely the ambiguity worth refusing.
    """
    messages = list(messages)
    services = list(services)

    if module is not None:
        if messages or services:
            raise ValueError(
                "pass either module= or explicit messages=/services=, not both"
            )
        messages, services = _discover(module)
        if not messages and not services:
            raise ValueError(
                f"no Message or Service classes are defined in module "
                f"{module.__name__!r} (classes that are only imported into it "
                f"don't count)"
            )
    elif not messages and not services:
        raise ValueError("nothing to describe: pass module=, messages=, or services=")

    # A Service's own package= is what the RUNNING server answers on
    # (/<package>.<Service>/<method>). If the descriptor claimed a different
    # package, a reflection-driven client would build calls to a path the
    # server doesn't serve -- and nothing would flag it. Confirmed by
    # probing: the earlier version used the build argument and ignored the
    # service's own package without complaint.
    for service_cls in services:
        service_package = getattr(service_cls, "__package__name__", None) or ""
        if service_package != (package or ""):
            raise ValueError(
                f"{service_cls.__name__} is declared with package="
                f"{service_package!r} but the descriptor is being built for "
                f"package {package or ''!r}; the server would serve "
                f"/{service_cls.full_service_name()}/... which the descriptor "
                f"would not describe. Make the two packages match."
            )

    all_messages, all_enums = _collect_types(messages, services)

    file_bytes = bytearray()
    file_bytes += encode_string_field(
        ds.FILE_DESCRIPTOR_PROTO["name"], f"{package or 'protoform'}.proto"
    )
    if package:
        file_bytes += encode_string_field(ds.FILE_DESCRIPTOR_PROTO["package"], package)
    file_bytes += encode_repeated_message_field(
        ds.FILE_DESCRIPTOR_PROTO["message_type"],
        [_encode_descriptor_proto(m, package) for m in all_messages],
    )
    file_bytes += encode_repeated_message_field(
        ds.FILE_DESCRIPTOR_PROTO["enum_type"],
        [_encode_enum_descriptor_proto(e) for e in all_enums],
    )
    file_bytes += encode_repeated_message_field(
        ds.FILE_DESCRIPTOR_PROTO["service"],
        [_encode_service_descriptor_proto(s, package) for s in services],
    )
    file_bytes += encode_string_field(ds.FILE_DESCRIPTOR_PROTO["syntax"], "proto3")

    return encode_repeated_message_field(
        ds.FILE_DESCRIPTOR_SET["file"], [bytes(file_bytes)]
    )
