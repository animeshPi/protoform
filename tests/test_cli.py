"""
`protoform descriptor` command.

Runs the CLI as a real subprocess. Outputs are checked with the real
google.protobuf runtime and, where available, real protoc.
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from google.protobuf import descriptor_pb2

TESTS_DIR = Path(__file__).parent


def _run(args, cwd, env_extra=None, via_script=False):
    env = dict(os.environ)
    if env_extra:
        env.update(env_extra)
    cmd = (["protoform"] if via_script else [sys.executable, "-m", "protoform.cli"]) + args
    return subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True)


def _parse(path: Path) -> descriptor_pb2.FileDescriptorProto:
    fds = descriptor_pb2.FileDescriptorSet()
    fds.ParseFromString(path.read_bytes())
    return fds.file[0]


def test_writes_a_protoset_the_real_runtime_parses(tmp_path):
    out = tmp_path / "out.protoset"
    r = _run(["descriptor", "_schema_fixture", "--package", "fixture_pkg", "-o", str(out)], TESTS_DIR)
    assert r.returncode == 0, r.stderr
    file = _parse(out)
    assert file.package == "fixture_pkg"
    assert {m.name for m in file.message_type} >= {"Order", "Receipt", "Shared"}
    assert [s.name for s in file.service] == ["OrderService"]


def test_default_output_name_is_the_package(tmp_path):
    r = _run(
        ["descriptor", "_schema_fixture", "--package", "fixture_pkg"],
        cwd=tmp_path,
        env_extra={"PYTHONPATH": str(TESTS_DIR)},
    )
    assert r.returncode == 0, r.stderr
    assert (tmp_path / "fixture_pkg.protoset").exists()


@pytest.mark.skipif(shutil.which("protoform") is None, reason="protoform console script not installed")
def test_console_script_finds_modules_in_the_current_directory(tmp_path):
    """A console script's sys.path[0] is its own bin/ directory, NOT the
    directory it was run from (unlike `python -m`). With no PYTHONPATH and
    cwd set to the schema's directory, this only works because the CLI adds
    cwd itself."""
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    out = tmp_path / "out.protoset"
    r = subprocess.run(
        ["protoform", "descriptor", "_schema_fixture", "--package", "fixture_pkg", "-o", str(out)],
        cwd=TESTS_DIR, env=env, capture_output=True, text=True,
    )
    assert r.returncode == 0, r.stderr
    assert out.exists()


@pytest.mark.skipif(shutil.which("protoc") is None, reason="protoc not installed")
def test_protoc_accepts_the_cli_output_as_a_schema(tmp_path):
    out = tmp_path / "out.protoset"
    r = _run(["descriptor", "_schema_fixture", "--package", "fixture_pkg", "-o", str(out)], TESTS_DIR)
    assert r.returncode == 0, r.stderr

    gen = tmp_path / "gen"
    gen.mkdir()
    p = subprocess.run(
        ["protoc", f"--descriptor_set_in={out}", f"--python_out={gen}", "fixture_pkg.proto"],
        capture_output=True, text=True,
    )
    assert p.returncode == 0, p.stderr
    assert (gen / "fixture_pkg_pb2.py").exists()


# ---- failures are one-line errors, not tracebacks ----


def _assert_clean_error(r):
    assert r.returncode == 1
    assert r.stderr.startswith("protoform: error:")
    assert "Traceback" not in r.stderr


def test_unknown_module_is_a_clean_error(tmp_path):
    _assert_clean_error(_run(["descriptor", "no_such_module_xyz", "--package", "p"], tmp_path))


def test_package_mismatch_is_a_clean_error(tmp_path):
    r = _run(["descriptor", "_schema_fixture", "--package", "wrong_pkg", "-o", str(tmp_path / "o")], TESTS_DIR)
    _assert_clean_error(r)
    assert "package" in r.stderr


def test_unwritable_output_path_is_a_clean_error(tmp_path):
    missing_dir = tmp_path / "does" / "not" / "exist" / "out.protoset"
    r = _run(["descriptor", "_schema_fixture", "--package", "fixture_pkg", "-o", str(missing_dir)], TESTS_DIR)
    _assert_clean_error(r)


def test_missing_package_flag_is_an_argparse_usage_error(tmp_path):
    r = _run(["descriptor", "_schema_fixture"], TESTS_DIR)
    assert r.returncode == 2
    assert "--package" in r.stderr
