# protoform

Code-first gRPC for Python — Python classes are the schema, no `.proto`
files, wire-compatible with real protobuf/gRPC.

```python
from protoform.schema import INT32, Field, Message
from protoform.service import Service, rpc

class GetUserRequest(Message):
    id: int = Field(1, type=INT32)

class User(Message):
    id: int = Field(1, type=INT32)
    name: str = Field(2)

class UserService(Service, package="myapp"):
    @rpc
    async def get_user(self, request: GetUserRequest) -> User:
        return User(id=request.id, name=f"user-{request.id}")
```

No `.proto`, no `protoc`, no generated `_pb2.py` files. The bytes on the
wire are standard protobuf — any real gRPC client in any language can
call this server, and this library can call any real gRPC server, given
a matching schema.

## Scope — read this before deciding if it fits your project

**protoform is built for Python-heavy teams doing mostly Python-to-Python
gRPC, with occasional cross-language needs** — not as a replacement for
`.proto`-first workflows in already-polyglot organizations. If protobuf
schemas are a neutral contract reviewed across multiple language teams,
`.proto` files plus standard `protoc`/`buf` tooling remain the better
fit. protoform's advantage is sharpest when gRPC is primarily an
internal, Python-to-Python concern: one source of truth (the Python
class), no generated-file drift, real type hints and IDE support, no
codegen step in your development loop.

Cross-language use works two ways: generate a standard `FileDescriptorSet`
(`.protoset`) from your Python classes and feed it to `protoc` (see
"Generating code for other languages" below), or hand-write a `.proto`
that mirrors your schema (see `interop/` for a worked example with a
Rust `tonic` client). The first means no `.proto` file ever exists.

## Status

All phases through streaming RPC are complete and tested, including:

- Varint, scalar, repeated/packed, map, enum, and nested-message wire
  encoding — all verified byte-for-byte against the real
  `google.protobuf` Python runtime, not just internally consistent.
- The `Message`/`Field` schema API, with lazy schema resolution so
  forward references and self-referential messages just work.
- `Service`/`@rpc`, wired into `grpcio`'s own transport (`grpc.aio`) —
  all four RPC cardinalities (unary-unary, server-streaming,
  client-streaming, bidirectional) working over real HTTP/2 gRPC traffic.
- A real, independent cross-language check: a Rust `tonic` client
  (not generated from this library, not sharing any code with it) calling
  a live `protoform` server and parsing the response correctly. See
  `interop/`.
- A back-check pass that found and fixed three real decoder bugs
  (unrecognized enum values, and legacy/unpacked repeated-scalar and
  repeated-float encodings both crashing the decoder instead of being
  tolerated) — all three now covered by permanent regression tests in
  `tests/test_decode_robustness.py`.

## Known limitations

- **Maps are `dict[K, V]` with protobuf's own restrictions.** Keys are `str`,
  `bool`, or an integer type (`Field(N, key_type=INT64)`; a bare `int` key is
  ambiguous and refused). Values are any scalar, enum or message
  (`Field(N, type=...)` names the value's type, exactly as it names a list's
  element type). Float, bytes, enum and message keys, and container values
  (`dict[str, list[int]]`, `dict[str, dict[...]]`), are refused with a
  `TypeError`, as protobuf itself disallows them. For backward compatibility
  an untyped `dict[str, int]` is still int32.
- **Descriptor generation is single-file and single-package.** One call
  produces one `.proto` file. Messages that must come from different
  packages, or be split across several files with imports, aren't
  supported yet. The CLI has one command, `protoform descriptor`; there
  is no `protoform generate <language>` yet, so you run `protoc` yourself.
- **Ambiguous `int`/`float` fields require an explicit `type=`** (`INT32`,
  `SINT64`, `DOUBLE`, etc.) — this is a deliberate design choice, not a
  missing feature; see the field-typing design notes if you're curious why.
- **Forward references** need `from __future__ import annotations` at
  the top of any file with a self-referential or later-defined message
  class, on Python < 3.14. On Python 3.14+, this is no longer needed —
  PEP 649 made deferred annotation evaluation the default everywhere.
- **No range validation beyond int width.** A `float` field accepts
  `NaN`/`Infinity` without complaint (matches real protobuf); there's no
  validation of, e.g., string length or custom constraints.
- Thread-safety has been verified for the lazy schema/method caches
  specifically (concurrent first-use is safe), not audited beyond that.

## Project layout

```
src/protoform/
    encoding/   wire-format primitives: varint, scalars, repeated/map, nested/enum
    schema/     Message, Field, wire-type markers, schema resolution
    service/    Service, @rpc, Server, client — grpcio transport wiring
    reflection/ FileDescriptorSet generation (for protoc, grpcurl, reflection)
    cli.py      the `protoform` command (currently: `descriptor`)
tests/          oracle-tested against google.protobuf; see test file docstrings
                for what each phase/back-check pass actually verified
scratch/        .proto files + protoc-generated code used ONLY as test oracles,
                never shipped as part of the library
interop/        the real cross-language check — hand-written .proto + Rust
                tonic client calling a live protoform server
```

## Development

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
python -m pytest -v
```

Requires Python 3.10+. Tested on 3.12 and 3.14.

## Reflection / grpcurl support

`protoform.reflection.build_file_descriptor_set()` generates real,
standard `FileDescriptorSet` bytes from your `Message`/`Service`
classes — using protoform's own encoder, not a `protobuf` runtime
dependency (that package is only used as a dev-time oracle to verify the
generated bytes). Hand those bytes to the official `grpcio-reflection`
package (`pip install protoform[reflection]`) to enable standard gRPC
reflection on a server — see `interop/run_server_with_reflection.py` for
a complete example, verified against both a hand-rolled "cold" reflection
client (`interop/cold_client.py`) and real `grpcurl`:

```
$ grpcurl -plaintext 127.0.0.1:50062 list
testapp.UserService

$ grpcurl -plaintext -d '{"id": 42}' 127.0.0.1:50062 testapp.UserService/get_user
{
  "id": 42,
  "name": "user-42"
}
```

Current scope: every field kind, including maps. A `dict[str, int]` field
is described the way `protoc` describes `map<string, int32>`: a repeated
field of a synthesized nested `XxxEntry` message with `map_entry = true`, so
generated code in other languages gets a native map type. This is checked
against the descriptor `protoc` itself produces for the equivalent `.proto`.
Any key and value type protobuf allows works: the synthesized entry type
carries the real key and value types, so a `dict[int, Order]` becomes a
`map<int64, Order>` (or whichever integer type you gave) in generated code.

Inputs that would produce a _plausible but wrong_ descriptor raise
`ValueError` instead: two different classes with the same name, a message
and an enum sharing a name, or a `Service` whose own `package=` differs
from the package the descriptor is built for (the server answers on
`/<service package>.<Service>/...`, so a mismatched descriptor would point
clients at a path that doesn't exist).

### Generating code for other languages

From the command line, point it at the module that holds your schema:

```bash
protoform descriptor myapp.schema --package example -o user.protoset
```

It describes every `Message` and `Service` class **defined in** that module.
Classes the module merely imports are left out, unless something defined
there references them, in which case they're pulled in so the descriptor is
self-consistent. `--package` must match the `package=` of any `Service` in
the module. Run it from your project root; the current directory is on the
import path.

The same thing from Python, either by module or by explicit class lists
(pick one, mixing them is an error):

```python
from protoform.reflection import build_file_descriptor_set

data = build_file_descriptor_set("example", module=myapp.schema)
data = build_file_descriptor_set("example", [User], [UserService])
open("user.protoset", "wb").write(data)
```

```bash
# the descriptor's file is named after the package: example.proto
protoc --descriptor_set_in=user.protoset --python_out=. example.proto
protoc --descriptor_set_in=user.protoset --java_out=.   example.proto
protoc --descriptor_set_in=user.protoset --cpp_out=.    example.proto
```

`interop/descriptor_proof.py` runs this end to end and checks that a class
generated by `protoc` _from the descriptor_ serializes to exactly the same
bytes as protoform's own `to_bytes()` — so the descriptor describes the wire
layout protoform actually emits.

Go uses the same mechanism with the Go plugin. The descriptor deliberately
carries no `go_package` (that's a Go build concern, not part of the
schema), so give the import path on the command line:

```bash
protoc --descriptor_set_in=user.protoset \
       --go_out=. --go_opt=Mexample.proto=example.com/yourmod/example \
       example.proto
```

Verified: `protoc-gen-go` generates Go code from a protoform-produced
`.protoset` with the command above (run on the author's own machine, no
errors). Python, Java and C++ generation are verified too, by
`interop/descriptor_proof.py`.

## Roadmap

Not required for v1, listed in rough priority order:

1. ~~Automatic `FileDescriptorSet` generation from Python classes (also
   unlocks gRPC reflection / `grpcurl` support)~~ — done, see above
2. ~~Feeding that descriptor to `protoc` so other languages get generated
   code with no `.proto` file~~ — done for Python/Java/C++ via
   `--descriptor_set_in` (Python, Java, C++ and Go all verified).
   `protoform descriptor` exists; still open: `protoform generate <language>`, and
   building a `CodeGeneratorRequest` directly to skip `protoc` entirely
3. ~~Map field support in descriptor generation (synthesized map-entry
   nested type)~~ — done
4. ~~General `dict[K, V]` map support in the core schema/encoding layer~~ —
   done
5. `oneof`, `Any`, and other well-known types
6. A from-scratch HTTP/2 transport (currently rides on `grpcio`'s), as a
   depth exercise rather than a functional requirement
