"""Compile Crust source to typed IR with the repository compiler.

The standalone Crust Sandbox prototype shells out to a toolchain checkout
named by CRUST_HOME; this SDK lives inside the toolchain repository, so
compilation is the same in-process pipeline the fixed-corpus baseline
(sandbox-baseline.py) already uses:

    parse_source -> check_module -> lower_module -> dumps

`dumps` is the canonical IR serialization, so the IR digest of a compiled
source here is defined exactly as in the baseline receipt: sha256 over the
dumps() bytes.

Compiler rejections (parse or type errors) become SandboxError with kind
CompileError carrying the compiler's first diagnostic line. No Python
traceback and no other host exception crosses this boundary.
"""
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[3]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from compiler.ir import dumps, lower_module
from compiler.parser import parse_source
from compiler.typecheck import check_module

from .errors import SandboxError
from .irload import validate_module

__all__ = ["compile_source", "ir_digest"]


def compile_source(source_text):
    """Compile Crust source text. Returns (ir_dict, ir_text).

    Raises SandboxError (kind CompileError) on any rejection.
    """
    if not isinstance(source_text, str):
        raise SandboxError(
            "CompileError",
            f"source must be text, found {type(source_text).__name__}")
    try:
        module = parse_source(source_text)
        protections = check_module(module)
        ir = lower_module(module, protections)
    except Exception as exc:  # compiler boundary: never leak host exceptions
        lines = str(exc).strip().splitlines()
        detail = lines[0] if lines else type(exc).__name__
        raise SandboxError(
            "CompileError",
            f"compiler rejected the source: {detail}") from None
    return validate_module(ir), dumps(ir)


def ir_digest(ir_text):
    """sha256 over the canonical IR text (the baseline's definition)."""
    import hashlib
    return hashlib.sha256(ir_text.encode("utf-8")).hexdigest()
