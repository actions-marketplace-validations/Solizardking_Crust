"""Bounds for files, JSON and child processes that handle untrusted input.

``verify-c`` runs gcc, the witness binary and Lean on text taken from a receipt.
What keeps that text harmless is the C subset itself: the lexer refuses any
spelling that gcc could read differently, so gcc only sees arithmetic Crust has
already parsed.  The limits here are a second layer, not a security sandbox.
They do not cut off the network or the file system.  A service that accepts
receipts from strangers still needs a container around this process.
"""

import json
import os
import stat
import subprocess
import tempfile
from pathlib import Path

from .errors import CError

try:
    import resource
except ImportError:                                          # Windows
    resource = None

MAX_SOURCE_BYTES = 64 * 1024
MAX_SPEC_BYTES = 64 * 1024
MAX_RECEIPT_BYTES = 1024 * 1024
MAX_OUTPUT_BYTES = 1024 * 1024
MAX_FILE_BYTES = 64 * 1024 * 1024                            # any file a child writes
_KEEP = ("PATH", "HOME", "ELAN_HOME", "ELAN_TOOLCHAIN", "SYSTEMROOT", "TEMP", "TMP")


def read_bounded(path: Path, limit: int) -> bytes:
    """Read a regular file of at most ``limit`` bytes."""
    try:
        if not stat.S_ISREG(os.stat(path).st_mode):
            raise CError(f"cannot read {path}: not a regular file", 1, 1)
        with open(path, "rb") as handle:
            data = handle.read(limit + 1)
    except OSError as exc:
        raise CError(f"cannot read {path}: {exc}", 1, 1) from exc
    if len(data) > limit:
        raise CError(f"{path} is larger than {limit} bytes", 1, 1)
    return data


def _object(pairs):
    out = dict(pairs)
    if len(out) != len(pairs):
        raise ValueError("duplicate key")
    return out


def _integer(text):
    if len(text) > 80:
        raise ValueError("number is too long")
    return int(text)


def _refuse(text):
    raise ValueError(f"{text} is not an integer")


def strict_json(text: str):
    """JSON with integers only: no duplicate keys, floats, NaN or deep nesting."""
    try:
        return json.loads(text, object_pairs_hook=_object, parse_int=_integer,
                          parse_float=_refuse, parse_constant=_refuse)
    except RecursionError:
        raise ValueError("nesting is too deep") from None


def _limit_child(seconds):
    def apply():
        for name, value in (("RLIMIT_CPU", seconds), ("RLIMIT_FSIZE", MAX_FILE_BYTES), ("RLIMIT_CORE", 0)):
            kind = getattr(resource, name)
            hard = resource.getrlimit(kind)[1]
            value = value if hard == resource.RLIM_INFINITY else min(value, hard)
            resource.setrlimit(kind, (value, value))
    return apply


def run(command: list, timeout: int, cwd=None, extra=None) -> subprocess.CompletedProcess:
    """Run without a shell, with a small environment, capped output and limits.

    The caller's environment is not passed on, so credentials in it are not
    visible to the child.  On timeout the whole process group is killed.
    """
    env = {name: os.environ[name] for name in _KEEP if name in os.environ}
    env.update({"LC_ALL": "C"}, **(extra or {}))
    options = {}
    if resource is not None:
        options = dict(start_new_session=True, preexec_fn=_limit_child(timeout))
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        child = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=out, stderr=err,
                                 cwd=cwd, env=env, **options)
        try:
            child.wait(timeout)
        finally:
            if options:
                try:
                    os.killpg(child.pid, 9)
                except (ProcessLookupError, PermissionError):
                    pass
            elif child.returncode is None:
                child.kill()
            child.wait()
        texts = []
        for stream in (out, err):
            stream.seek(0)
            data = stream.read(MAX_OUTPUT_BYTES + 1)
            if len(data) > MAX_OUTPUT_BYTES:
                raise subprocess.SubprocessError(f"output is larger than {MAX_OUTPUT_BYTES} bytes")
            texts.append(data.decode("utf-8", "replace"))
    return subprocess.CompletedProcess(command, child.returncode, *texts)
