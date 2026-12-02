"""
Phase 5 checkpoint: a real Message subclass, exercising every field kind
built so far, round-tripped and byte-compared against the real protobuf
runtime for the equivalent .proto message.
"""

import sys
from pathlib import Path

from hypothesis import given, settings
from hypothesis import strategies as st

from protoform.schema import DOUBLE, Field, INT32, Message

sys.path.insert(0, str(Path(__file__).parent.parent / "scratch"))
import test_pb2  # noqa: E402


class Status(__import__("enum").IntEnum):
    UNKNOWN = 0
    ACTIVE = 1
    DISABLED = 2


class Address(Message):
    city: str = Field(1)
    zip: str = Field(2)


class FullMessage(Message):
    id: int = Field(1, type=INT32)
    name: str = Field(2)
    active: bool = Field(3)
    weight: float = Field(4, type=DOUBLE)
    status: Status = Field(5)
    address: Address = Field(6)
    numbers: list[int] = Field(7, type=INT32)
    tags: list[str] = Field(8)
    counts: dict[str, int] = Field(9)
    addresses: list[Address] = Field(10)


def _oracle(**kwargs) -> bytes:
    pb = test_pb2.TestFull()
    if "address" in kwargs:
        pb.address.CopyFrom(kwargs.pop("address"))
    if "addresses" in kwargs:
        for a in kwargs.pop("addresses"):
            pb.addresses.append(a)
    for k, v in kwargs.items():
        if k == "counts":
            pb.counts.update(v)
        elif k in ("numbers", "tags"):
            getattr(pb, k).extend(v)
        else:
            setattr(pb, k, v)
    return pb.SerializeToString()


def test_full_message_matches_oracle():
    ours = FullMessage(
        id=42,
        name="Newt",
        active=True,
        weight=72.5,
        status=Status.ACTIVE,
        address=Address(city="Delhi", zip="110001"),
        numbers=[1, 2, 300],
        tags=["a", "b"],
        counts={"x": 1},
        addresses=[Address(city="A"), Address(city="B")],
    ).to_bytes()

    oracle = _oracle(
        id=42,
        name="Newt",
        active=True,
        weight=72.5,
        status=test_pb2.ACTIVE,
        address=test_pb2.Address(city="Delhi", zip="110001"),
        numbers=[1, 2, 300],
        tags=["a", "b"],
        counts={"x": 1},
        addresses=[test_pb2.Address(city="A"), test_pb2.Address(city="B")],
    )
    assert ours == oracle


def test_defaults_produce_empty_message():
    assert FullMessage().to_bytes() == test_pb2.TestFull().SerializeToString() == b""


def test_negative_int_field_roundtrips():
    msg = FullMessage(id=-1)
    data = msg.to_bytes()
    assert data == _oracle(id=-1)
    back = FullMessage.from_bytes(data)
    assert back.id == -1


@given(
    id_=st.integers(min_value=-(2**31), max_value=2**31 - 1),
    name=st.text(max_size=20),
    active=st.booleans(),
    weight=st.floats(allow_nan=False, allow_infinity=False, allow_subnormal=False),
    status=st.sampled_from([0, 1, 2]),
)
@settings(max_examples=100)
def test_scalar_fields_roundtrip_through_our_own_decoder(id_, name, active, weight, status):
    original = FullMessage(id=id_, name=name, active=active, weight=weight, status=Status(status))
    data = original.to_bytes()
    assert data == _oracle(id=id_, name=name, active=active, weight=weight, status=status)

    restored = FullMessage.from_bytes(data)
    assert restored.id == id_
    assert restored.name == name
    assert restored.active == active
    assert restored.weight == weight
    assert restored.status == Status(status)


def test_nested_and_repeated_message_roundtrip_through_our_own_decoder():
    original = FullMessage(
        address=Address(city="Pune", zip="411001"),
        addresses=[Address(city="A", zip="1"), Address(city="B", zip="2")],
    )
    data = original.to_bytes()
    restored = FullMessage.from_bytes(data)
    assert restored.address == Address(city="Pune", zip="411001")
    assert restored.addresses == [Address(city="A", zip="1"), Address(city="B", zip="2")]


def test_map_roundtrips_through_real_protobuf_parser():
    """Map wire order is unspecified (see phase 3) — compare via the real
    parser's reconstructed dict, not raw bytes, once there's >1 entry."""
    original = FullMessage(counts={"a": 1, "bb": 2, "ccc": 3})
    data = original.to_bytes()
    parsed_by_oracle = test_pb2.TestFull.FromString(data)
    assert dict(parsed_by_oracle.counts) == {"a": 1, "bb": 2, "ccc": 3}

    restored = FullMessage.from_bytes(data)
    assert restored.counts == {"a": 1, "bb": 2, "ccc": 3}


def test_ambiguous_int_without_hint_raises_clear_error():
    class BadMessage(Message):
        value: int = Field(1)  # no type= -- should raise at schema-build time

    try:
        BadMessage()
        assert False, "expected TypeError for ambiguous int field"
    except TypeError as e:
        assert "ambiguous" in str(e)


def test_ambiguous_float_without_hint_raises_clear_error():
    class BadMessage2(Message):
        value: float = Field(1)

    try:
        BadMessage2()
        assert False, "expected TypeError for ambiguous float field"
    except TypeError as e:
        assert "ambiguous" in str(e)
