"""
protoform command line.

    protoform descriptor myapp.schema --package myapp -o myapp.protoset

Imports the named module, describes every Message/Service class defined in
it, and writes the result as a serialized FileDescriptorSet (a .protoset).
That file is what `protoc --descriptor_set_in=...` consumes, so other
languages can generate code from it without a .proto file ever existing.

This is deliberately the whole CLI for now. Language-specific generation
(`protoform generate go ...`) is a separate layer on top of this one and
isn't built yet.
"""

from __future__ import annotations

import argparse
import importlib
import os
import sys
from pathlib import Path

from .reflection.converter import _discover, build_file_descriptor_set


def _cmd_descriptor(args: argparse.Namespace) -> int:
    # A console script puts its own bin/ directory on sys.path[0], not the
    # directory you ran it from -- unlike `python -m`. Users will naturally
    # run `protoform descriptor schema ...` from their project root, so
    # make that work the same way `python -m` would.
    cwd = os.getcwd()
    if cwd not in sys.path:
        sys.path.insert(0, cwd)

    module = importlib.import_module(args.module)
    messages, services = _discover(module)
    data = build_file_descriptor_set(args.package, module=module)

    out = Path(args.output if args.output else f"{args.package}.protoset")
    out.write_bytes(data)

    print(f"wrote {out} ({len(data)} bytes)")
    print(f"  package:  {args.package}")
    print(f"  messages defined in {args.module}: "
          f"{', '.join(m.__name__ for m in messages) or '(none)'}")
    print(f"  services defined in {args.module}: "
          f"{', '.join(s.__name__ for s in services) or '(none)'}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="protoform",
        description="Tooling for protoform schemas.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    d = sub.add_parser(
        "descriptor",
        help="write a .protoset (serialized FileDescriptorSet) from a schema module",
    )
    d.add_argument("module", help="dotted module name, e.g. myapp.schema")
    d.add_argument("-p", "--package", required=True,
                   help="protobuf package for the generated file; must match "
                        "the package= of any Service in the module")
    d.add_argument("-o", "--output",
                   help="output path (default: <package>.protoset)")
    d.set_defaults(func=_cmd_descriptor)

    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (ImportError, ValueError, NotImplementedError, OSError) as e:
        # These are expected, user-actionable failures: a module that can't be
        # found, a schema the descriptor builder rejects, an unwritable path.
        # Anything else is a bug in the user's schema module (or in protoform)
        # and deserves its full traceback, so it is deliberately not caught.
        print(f"protoform: error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
