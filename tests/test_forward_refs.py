"""
Back-check: forward references and self-reference were the whole
justification for lazy schema building (vs. resolving eagerly in
__init_subclass__). That reasoning was never actually tested. It is now.
"""

from __future__ import annotations  # REQUIRED for the unquoted cases below

from protoform.schema import INT32, Field, Message


# Self-reference: Employee isn't fully defined until its own class body
# finishes, yet it references itself, unquoted, inside that same body.
class Employee(Message):
    id: int = Field(1, type=INT32)
    manager: Employee = Field(2)


# Reference to a class defined LATER in the same module -- the exact
# scenario lazy resolution exists for. B is referenced before it exists.
class A(Message):
    b: B = Field(1)


class B(Message):
    value: int = Field(1, type=INT32)


def test_self_referential_message_builds_and_roundtrips():
    boss = Employee(id=1)
    worker = Employee(id=2, manager=boss)

    data = worker.to_bytes()
    restored = Employee.from_bytes(data)

    assert restored.id == 2
    assert restored.manager.id == 1


def test_reference_to_later_defined_class_in_same_module():
    obj = A(b=B(value=42))
    data = obj.to_bytes()
    restored = A.from_bytes(data)
    assert restored.b.value == 42


def test_unresolved_forward_ref_without_future_annotations_fails_at_class_body():
    """
    Documents a real, but Python-version-dependent, limitation.

    On Python < 3.14: WITHOUT `from __future__ import annotations` (PEP
    563, opt-in) or an explicit quoted string annotation, an unquoted
    reference to a not-yet-defined class fails immediately at class-body
    execution time -- before our lazy machinery ever gets a chance to
    help, because annotations are evaluated eagerly by default.

    On Python >= 3.14: PEP 649 (deferred evaluation of annotations) made
    lazy annotation evaluation the DEFAULT everywhere, opt-in or not. The
    exact same unquoted, no-future-import forward reference that raised
    NameError on 3.12/3.13 now just works. Confirmed by this test
    actually failing on Python 3.14.7 (not a protoform bug -- the test
    was asserting a universal claim that stopped being universal). This
    means forward references in protoform message classes need no
    special handling at all on 3.14+.
    """
    import sys
    import textwrap

    src = textwrap.dedent("""
        from protoform.schema import Field, Message

        class Early(Message):
            later: Later = Field(1)   # Later doesn't exist yet, NOT quoted,
                                       # NO `from __future__ import annotations`

        class Later(Message):
            pass

        RESULT = "class bodies executed without error"
    """)
    namespace = {}
    # dont_inherit=True is essential here regardless of version: without
    # it, compile() silently inherits this FILE's own
    # `from __future__ import annotations` (needed above, for the
    # self-reference tests), which would make the exec'd source
    # postponed too -- defeating the whole point of this test.
    code = compile(src, "<test>", "exec", dont_inherit=True)

    if sys.version_info >= (3, 14):
        exec(code, namespace)
        assert namespace["RESULT"] == "class bodies executed without error"
    else:
        try:
            exec(code, namespace)
            assert False, "expected NameError at class body execution on Python < 3.14"
        except NameError as e:
            assert "Later" in str(e)
