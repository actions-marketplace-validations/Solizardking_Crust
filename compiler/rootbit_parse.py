"""Original Rootbit-subset parser and Crust JSON IR loader.

This module reads a documented subset of Rootbit's public source syntax
(program / input / account / require / let / var / if / store / accept)
and the Crust JSON IR that a Rootbit frontend can emit with
``--emit-crust-ir``. It does not import, vendor, or execute Rootbit's
compiler. See docs/rootbit-bridge.md for the contract and the public
Rootbit documents that describe the source language.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

IR_SCHEMA = "crust/rootbit-ir/v1"
KERNELS = (
    "token",
    "counter",
    "draft-amm",
    "finance",
    "finance-full",
    "wide-expr",
)

_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_INT = re.compile(r"0|[1-9][0-9]*")
_FIELD = re.compile(
    r"([A-Za-z_][A-Za-z0-9_]*)\s*:\s*(u8|u64|u128|pubkey)"
)
_UNSUPPORTED_HEAD = {
    "invoke", "pda", "callee", "close", "create", "init", "enum", "struct",
    "fn", "use", "error", "type", "match", "invariant", "ensures",
    "prove", "solana",
}


class RootbitParseError(ValueError):
    """The input is not a supported Rootbit source file or Crust JSON IR."""

    def __init__(self, message, line=None):
        super().__init__(message)
        self.message = message
        self.line = line

    def format(self, filename="<rootbit>"):
        if self.line is not None:
            return f"{filename}:{self.line}: error: {self.message}"
        return f"{filename}: error: {self.message}"


@dataclass
class Field:
    name: str
    type: str


@dataclass
class InputDecl:
    name: str
    type: str


@dataclass
class AccountDecl:
    name: str
    flags: tuple[str, ...]
    fields: list[Field]


@dataclass
class Stmt:
    kind: str
    line: int
    text: str
    target: str | None = None
    expr: str | None = None
    cond: str | None = None
    error: str | None = None
    name: str | None = None


@dataclass
class RootbitProgram:
    name: str
    inputs: list[InputDecl] = field(default_factory=list)
    accounts: list[AccountDecl] = field(default_factory=list)
    stmts: list[Stmt] = field(default_factory=list)
    kernel: str | None = None
    source_kind: str = "rootbit"
    raw: str = ""
    path: str | None = None

    def input_names(self) -> list[str]:
        return [item.name for item in self.inputs]

    def u64_inputs(self) -> list[str]:
        return [item.name for item in self.inputs if item.type == "u64"]

    def joined_source(self) -> str:
        return self.raw


def load_rootbit(path: Path) -> RootbitProgram:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise RootbitParseError(f"cannot read {path}: {exc}") from exc
    suffix = path.suffix.lower()
    if suffix == ".json" or text.lstrip().startswith("{"):
        program = parse_ir(text)
    else:
        program = parse_rootbit(text)
    program.path = str(path)
    return program


def parse_ir(text: str) -> RootbitProgram:
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        raise RootbitParseError(f"JSON IR is not valid JSON: {exc}") from exc
    if not isinstance(payload, dict):
        raise RootbitParseError("JSON IR must be an object")
    schema = payload.get("schema")
    if schema != IR_SCHEMA:
        raise RootbitParseError(
            f"JSON IR schema must be {IR_SCHEMA!r}, got {schema!r}"
        )
    kernel = payload.get("kernel")
    if kernel is not None and kernel not in KERNELS:
        raise RootbitParseError(
            f"unknown kernel {kernel!r}; expected one of {', '.join(KERNELS)}"
        )
    name = payload.get("program") or payload.get("name") or "program"
    if not isinstance(name, str) or not _IDENT.fullmatch(name):
        raise RootbitParseError("JSON IR program name must be an identifier")
    program = RootbitProgram(
        name=name,
        kernel=kernel,
        source_kind="ir",
        raw=text,
    )
    for item in payload.get("inputs") or []:
        if not isinstance(item, dict) or "name" not in item:
            raise RootbitParseError("each IR input needs a name")
        program.inputs.append(InputDecl(str(item["name"]), str(item.get("type", "u64"))))
    for item in payload.get("accounts") or []:
        if not isinstance(item, dict) or "name" not in item:
            raise RootbitParseError("each IR account needs a name")
        flags = tuple(item.get("flags") or ())
        fields = []
        for fld in item.get("fields") or []:
            if isinstance(fld, str):
                fields.append(Field(fld, "u64"))
            elif isinstance(fld, dict) and "name" in fld:
                fields.append(Field(str(fld["name"]), str(fld.get("type", "u64"))))
            else:
                raise RootbitParseError("IR account fields must be names or objects")
        program.accounts.append(AccountDecl(str(item["name"]), flags, fields))
    for i, item in enumerate(payload.get("body") or payload.get("ops") or [], start=1):
        if not isinstance(item, dict) or "op" not in item:
            raise RootbitParseError("each IR body item needs an op")
        op = str(item["op"])
        program.stmts.append(Stmt(
            kind=op,
            line=i,
            text=json.dumps(item, sort_keys=True),
            target=item.get("target"),
            expr=item.get("expr"),
            cond=item.get("cond") or item.get("expr") if op == "require" else item.get("cond"),
            error=None if item.get("error") is None else str(item.get("error")),
            name=item.get("name"),
        ))
    if payload.get("result"):
        program.stmts.append(Stmt(
            kind="result",
            line=0,
            text=str(payload["result"]),
            expr=str(payload["result"]),
        ))
    return program


def parse_rootbit(text: str) -> RootbitProgram:
    program = None
    pending_if = 0
    lines = text.splitlines()
    raw_stmts_started = False
    for lineno, raw in enumerate(lines, start=1):
        line = _strip_comment(raw).strip()
        if not line:
            continue
        head = line.split(None, 1)[0]
        if head in _UNSUPPORTED_HEAD:
            raise RootbitParseError(
                f"{head} is outside the Rootbit-to-Crust subset; "
                "emit JSON IR with kernel set, or audit the compiled ELF",
                lineno,
            )
        if head == "program":
            if program is not None:
                raise RootbitParseError("duplicate program declaration", lineno)
            rest = line[7:].strip()
            if not _IDENT.fullmatch(rest):
                raise RootbitParseError("program name must be an identifier", lineno)
            program = RootbitProgram(name=rest, raw=text)
            continue
        if program is None:
            raise RootbitParseError("source must start with `program <name>`", lineno)
        if head == "input":
            if raw_stmts_started:
                raise RootbitParseError("input declarations must precede statements", lineno)
            program.inputs.extend(_parse_fields(line[5:], lineno, InputDecl))
            continue
        if head == "account":
            if raw_stmts_started:
                raise RootbitParseError("account declarations must precede statements", lineno)
            program.accounts.append(_parse_account(line, lineno))
            continue
        raw_stmts_started = True
        if head == "require":
            program.stmts.append(_parse_require(line, lineno))
            continue
        if head in ("let", "var"):
            program.stmts.append(_parse_bind(head, line, lineno))
            continue
        if head == "for":
            rest = line[3:].strip()
            if " in " not in rest:
                raise RootbitParseError("for needs an index and a range", lineno)
            program.stmts.append(Stmt(kind="for", line=lineno, text=line, cond=rest))
            continue
        if head == "done":
            if line != "done":
                raise RootbitParseError("done must stand alone", lineno)
            program.stmts.append(Stmt(kind="done", line=lineno, text=line))
            continue
        if head == "if":
            pending_if += 1
            cond = line[2:].strip()
            if not cond:
                raise RootbitParseError("if requires a condition", lineno)
            _check_expr(cond, lineno)
            program.stmts.append(Stmt(kind="if", line=lineno, text=line, cond=cond))
            continue
        if head == "else":
            if pending_if <= 0:
                raise RootbitParseError("else without if", lineno)
            if line != "else":
                raise RootbitParseError("else must stand alone", lineno)
            program.stmts.append(Stmt(kind="else", line=lineno, text=line))
            continue
        if head == "end":
            if pending_if <= 0:
                raise RootbitParseError("end without if", lineno)
            pending_if -= 1
            program.stmts.append(Stmt(kind="end", line=lineno, text=line))
            continue
        if head == "accept":
            if line != "accept":
                raise RootbitParseError("accept must stand alone", lineno)
            program.stmts.append(Stmt(kind="accept", line=lineno, text=line))
            continue
        if "=" in line:
            target, expr = line.split("=", 1)
            target, expr = target.strip(), expr.strip()
            if not target or not expr:
                raise RootbitParseError("assignment needs a target and an expression", lineno)
            _check_expr(expr, lineno)
            program.stmts.append(Stmt(
                kind="store", line=lineno, text=line, target=target, expr=expr,
            ))
            continue
        raise RootbitParseError(f"unsupported statement: {line}", lineno)
    if program is None:
        raise RootbitParseError("source must start with `program <name>`")
    if pending_if:
        raise RootbitParseError("unclosed if block")
    if not any(stmt.kind == "accept" for stmt in program.stmts):
        raise RootbitParseError("program must finish with accept")
    return program


def _strip_comment(line: str) -> str:
    out = []
    i = 0
    while i < len(line):
        if line[i] == "#" or (line[i] == "/" and i + 1 < len(line) and line[i + 1] == "/"):
            break
        out.append(line[i])
        i += 1
    return "".join(out)


def _parse_fields(rest: str, lineno: int, ctor):
    rest = rest.strip()
    if not rest:
        raise RootbitParseError("declaration needs at least one field", lineno)
    items = []
    pos = 0
    while pos < len(rest):
        match = _FIELD.match(rest, pos)
        if not match:
            raise RootbitParseError(f"expected name:type in {rest!r}", lineno)
        items.append(ctor(match.group(1), match.group(2)))
        pos = match.end()
        while pos < len(rest) and rest[pos].isspace():
            pos += 1
    return items


def _parse_account(line: str, lineno: int) -> AccountDecl:
    parts = line.split()
    if len(parts) < 2 or parts[0] != "account":
        raise RootbitParseError("account declaration is malformed", lineno)
    name = parts[1]
    if not _IDENT.fullmatch(name):
        raise RootbitParseError("account name must be an identifier", lineno)
    flags = []
    idx = 2
    while idx < len(parts) and parts[idx] in ("signer", "mut", "owned", "token", "mint2022", "clockvar"):
        flags.append(parts[idx])
        idx += 1
    rest = " ".join(parts[idx:])
    fields = _parse_fields(rest, lineno, Field) if rest else []
    return AccountDecl(name, tuple(flags), fields)


def _parse_require(line: str, lineno: int) -> Stmt:
    rest = line[7:].strip()
    error = None
    if " else " in rest:
        rest, error = rest.rsplit(" else ", 1)
        rest, error = rest.strip(), error.strip()
    if not rest:
        raise RootbitParseError("require needs a condition", lineno)
    _check_expr(rest, lineno)
    return Stmt(kind="require", line=lineno, text=line, cond=rest, error=error)


def _parse_bind(kind: str, line: str, lineno: int) -> Stmt:
    rest = line[len(kind):].strip()
    if "=" not in rest:
        raise RootbitParseError(f"{kind} needs name = expression", lineno)
    name, expr = rest.split("=", 1)
    name, expr = name.strip(), expr.strip()
    if ":" in name:
        name = name.split(":", 1)[0].strip()
    if not _IDENT.fullmatch(name):
        raise RootbitParseError(f"{kind} name must be an identifier", lineno)
    _check_expr(expr, lineno)
    return Stmt(kind=kind, line=lineno, text=line, name=name, expr=expr)


_EXPR_OK = re.compile(
    r"^[A-Za-z0-9_.<>=!&|+\-*/%(), \t]+$"
)


def _check_expr(expr: str, lineno: int) -> None:
    if not expr or not _EXPR_OK.fullmatch(expr):
        raise RootbitParseError(f"unsupported expression: {expr}", lineno)
    if expr.count("(") != expr.count(")"):
        raise RootbitParseError("unbalanced parentheses", lineno)


def expr_to_crust(expr: str) -> str:
    """Rewrite a Rootbit scalar expression into Crust syntax."""
    text = expr.strip()
    text = text.replace("muldiv_up", "ceildiv")
    return text
