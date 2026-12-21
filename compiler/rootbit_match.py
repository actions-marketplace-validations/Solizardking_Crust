"""Exact fail-closed matching for Rootbit fixed-kernel compilation.

Fixed kernels emit a bundled Crust image. That is sound only when the
supplied Rootbit source or JSON IR is the exact admitted specification
for that kernel. Loose pattern matching is not used. ``wide-expr`` is
source-driven translation, not a fixed image, and is checked separately.
"""
from __future__ import annotations

import re
from pathlib import Path

from compiler.rootbit_parse import RootbitProgram, parse_ir, parse_rootbit

ROOT = Path(__file__).resolve().parent.parent
SPEC_DIR = ROOT / "examples" / "rootbit-bridge"

FIXED_KERNELS = ("token", "counter", "draft-amm", "finance", "finance-full")
SPEC_FILES = {
    "token": SPEC_DIR / "token.root",
    "counter": SPEC_DIR / "counter.root",
    "draft-amm": SPEC_DIR / "draft_amm.root",
    "finance": SPEC_DIR / "finance.root",
    "finance-full": SPEC_DIR / "finance_full.root",
}

_SPACE = re.compile(r"\s+")


class RootbitMatchError(ValueError):
    """The supplied program is not the exact admitted kernel specification."""

    def __init__(self, message, line=None):
        super().__init__(message)
        self.message = message
        self.line = line

    def format(self, filename="<rootbit>"):
        if self.line is not None:
            return f"{filename}:{self.line}: error: {self.message}"
        return f"{filename}: error: {self.message}"


def canonical_form(program: RootbitProgram) -> dict:
    return {
        "inputs": [(item.name, item.type) for item in program.inputs],
        "accounts": [
            {
                "name": account.name,
                "flags": list(account.flags),
                "fields": [(field.name, field.type) for field in account.fields],
            }
            for account in program.accounts
        ],
        "stmts": [_canonical_stmt(stmt) for stmt in program.stmts],
    }


def load_spec(kernel: str) -> RootbitProgram:
    path = SPEC_FILES[kernel]
    return parse_rootbit(path.read_text(encoding="utf-8"))


def match_fixed_kernel(program: RootbitProgram) -> str | None:
    got = canonical_form(program)
    for kernel in FIXED_KERNELS:
        if got == canonical_form(load_spec(kernel)):
            return kernel
    return None


def require_exact_kernel(program: RootbitProgram, requested: str | None = None) -> str:
    """Return the exact kernel, or raise if the input is not an admitted spec.

    ``requested`` may confirm the matched kernel. It cannot select a bundled
    image for a program that does not match that kernel exactly.
    """
    fixed = match_fixed_kernel(program)
    wide = _is_wide_expr(program)
    declared = requested or program.kernel

    if declared in FIXED_KERNELS:
        if fixed != declared:
            raise RootbitMatchError(
                f"input does not exactly match the supported {declared} kernel "
                "specification; rootbit-compile refuses altered or partial programs"
            )
        return declared
    if declared == "wide-expr":
        if not wide:
            raise RootbitMatchError(
                "input does not exactly match the supported wide-expr shape"
            )
        return "wide-expr"
    if declared is not None:
        raise RootbitMatchError(f"unknown kernel {declared!r}")

    if fixed is not None:
        return fixed
    if wide:
        return "wide-expr"
    raise RootbitMatchError(
        "input does not exactly match any supported kernel specification "
        "(token, counter, draft-amm, finance, finance-full, wide-expr)"
    )


def _is_wide_expr(program: RootbitProgram) -> bool:
    if any(item.type != "u64" for item in program.inputs):
        return False
    if not program.u64_inputs() or len(program.u64_inputs()) > 10:
        return False
    if len(program.accounts) != 1:
        return False
    account = program.accounts[0]
    if "mut" not in account.flags or "owned" not in account.flags:
        return False
    if "signer" in account.flags:
        return False
    stores = [stmt for stmt in program.stmts if stmt.kind in ("store", "result")]
    if len(stores) != 1:
        return False
    if any(stmt.kind in ("require", "if", "else", "end", "var") for stmt in program.stmts):
        return False
    if any(stmt.kind not in ("let", "store", "result", "accept") for stmt in program.stmts):
        return False
    if not any(stmt.kind == "accept" for stmt in program.stmts):
        return False
    target = stores[0].target
    if stores[0].kind == "store":
        fields = [field.name for field in account.fields]
        if target not in (fields[0], f"{account.name}.{fields[0]}"):
            return False
    return True


def _canonical_stmt(stmt) -> tuple:
    return (
        stmt.kind,
        _norm(stmt.target),
        _norm(stmt.expr),
        _norm(stmt.cond),
        _norm(stmt.error),
        _norm(stmt.name),
    )


def _norm(value) -> str | None:
    if value is None:
        return None
    return _SPACE.sub("", str(value))


def program_from_ir_text(text: str) -> RootbitProgram:
    return parse_ir(text)
