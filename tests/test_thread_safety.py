"""
Closes the "lazy schema cache thread-safety" gap from the earlier audit.
Real concurrent threads, not just reasoning about the code -- hammer a
brand-new class's first _ensure_schema()/_ensure_methods() call from many
threads at once and confirm no exceptions and a single consistent result.
"""

import threading

from protoform.schema import INT32, Field, Message
from protoform.service import Service, rpc


def test_concurrent_first_schema_build_is_safe():
    class Concurrent(Message):
        value: int = Field(1, type=INT32)

    results = []
    errors = []

    def worker():
        try:
            results.append(Concurrent._ensure_schema())
        except Exception as e:  # noqa: BLE001
            errors.append(e)

    threads = [threading.Thread(target=worker) for _ in range(50)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert not errors, f"concurrent schema build raised: {errors}"
    assert len(results) == 50
    assert all(r is results[0] for r in results)  # same object, not just equal


class _PingMessage(Message):
    value: int = Field(1, type=INT32)


def test_concurrent_first_method_resolution_is_safe():
    # _PingMessage must be module-level, not local to this function --
    # typing.get_type_hints() resolves forward refs against the function's
    # *module* globals, not local scope. (Caught exactly this way: a first
    # version with a function-local message class failed with NameError on
    # every thread -- a test-writing mistake, not a thread-safety bug.)
    class ConcurrentService(Service, package="testapp"):
        @rpc
        async def ping(self, request: _PingMessage) -> _PingMessage:
            return request

    results = []
    errors = []

    def worker():
        try:
            results.append(ConcurrentService._ensure_methods())
        except Exception as e:  # noqa: BLE001
            errors.append(e)

    threads = [threading.Thread(target=worker) for _ in range(50)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert not errors, f"concurrent method resolution raised: {errors}"
    assert len(results) == 50
    assert all(r is results[0] for r in results)
