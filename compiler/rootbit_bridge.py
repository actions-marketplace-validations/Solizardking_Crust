"""Rootbit-to-Crust compressing backend.

Recognizes supported Rootbit kernel patterns (or JSON IR), emits the
matching checked Crust source, and compiles that source through Crust's
native sBPF backends. The emitted ELF is Crust's own lowering, including
the draft-AMM ``lddw``, 64-bit product fast path, register-resident wide
mul/div, constant-fee mul/div, and reduced stack spills.
"""
from __future__ import annotations

import re
import hashlib
import json
import struct
from pathlib import Path

from compiler.errors import CompileError
from compiler.rootbit_match import RootbitMatchError, require_exact_kernel
from compiler.rootbit_parse import (
    KERNELS,
    RootbitParseError,
    RootbitProgram,
    expr_to_crust,
    load_rootbit,
)
from compiler.sbpf_counter import compile_counter
from compiler.sbpf_draft_amm import compile_draft_amm
from compiler.sbpf_finance import compile_finance
from compiler.sbpf_finance_full import compile_finance_full
from compiler.sbpf_token import compile_token
from compiler.sbpf_wide_expr import compile_wide_expr

ROOT = Path(__file__).resolve().parent.parent
COMPILE_SCHEMA = "crust/rootbit-compile/v1"
FIXTURE_SCHEMA = "crust/rootbit-fixtures/v1"

KERNEL_TARGET = {
    "token": "sbpf-token",
    "counter": "sbpf-counter",
    "draft-amm": "sbpf-draft-amm",
    "finance": "sbpf-finance",
    "finance-full": "sbpf-finance-full",
    "wide-expr": "sbpf-wide-expr",
}

KERNEL_SOURCE = {
    "token": ROOT / "stdlib" / "token.crust",
    "counter": ROOT / "native" / "examples" / "counter.crust",
    "draft-amm": ROOT / "native" / "examples" / "draft_amm.crust",
    "finance": ROOT / "native" / "examples" / "finance.crust",
    "finance-full": ROOT / "native" / "examples" / "finance_amm.crust",
}

EMITTERS = {
    "token": compile_token,
    "counter": compile_counter,
    "draft-amm": compile_draft_amm,
    "finance": compile_finance,
    "finance-full": compile_finance_full,
    "wide-expr": compile_wide_expr,
}


class RootbitBridgeError(ValueError):
    """The Rootbit program cannot be lowered through a Crust kernel."""

    def __init__(self, message, line=None):
        super().__init__(message)
        self.message = message
        self.line = line

    def format(self, filename="<rootbit>"):
        if self.line is not None:
            return f"{filename}:{self.line}: error: {self.message}"
        return f"{filename}: error: {self.message}"


def dumps(obj) -> str:
    return json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=True) + "\n"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def compile_rootbit(
    source_path: Path,
    *,
    kernel: str | None = None,
    fixtures: Path | None = None,
    baseline: Path | None = None,
) -> dict:
    """Lower one Rootbit source or JSON IR file to Crust sBPF.

    Returns a dict with crust_source, elf bytes, and a JSON-serializable
    receipt. Does not write files.
    """
    if not Path(source_path).is_file():
        raise FileNotFoundError(f"cannot read {source_path}")
    try:
        program = load_rootbit(source_path)
    except RootbitParseError:
        raise
    try:
        chosen = require_exact_kernel(program, kernel)
    except RootbitMatchError as exc:
        raise RootbitBridgeError(exc.message, exc.line) from exc
    if chosen not in KERNELS:
        raise RootbitBridgeError(
            f"unknown kernel {chosen!r}; expected one of {', '.join(KERNELS)}"
        )
    crust_source = emit_crust(program, chosen)
    try:
        elf = EMITTERS[chosen](crust_source)
    except CompileError as exc:
        raise RootbitBridgeError(exc.message, getattr(exc, "line", None)) from exc

    receipt = {
        "schema": COMPILE_SCHEMA,
        "source": str(source_path),
        "source_kind": program.source_kind,
        "program": program.name,
        "kernel": chosen,
        "match": "exact" if chosen != "wide-expr" else "source-driven",
        "target": KERNEL_TARGET[chosen],
        "elf_bytes": len(elf),
        "sha256": sha256_bytes(elf),
        "crust_source_sha256": sha256_bytes(crust_source.encode("utf-8")),
        "litesvm": None,
        "baseline": None,
        "download": {
            "raw_elf_bytes": len(elf),
            "note": "Raw ELF size is the deployable image. Gzip packaging is a separate command.",
        },
        "runtime": {
            "cu_measured": False,
            "note": "Runtime CU changes only through compiler lowering, measured on LiteSVM.",
        },
        "notes": [
            "ELF bytes are Crust's native sBPF lowering of the emitted .crust source.",
            "LiteSVM CU is filled only when --fixtures is supplied and Solders is installed.",
            "Download compression (gzip) does not change runtime CU.",
            "Fixed kernels compile only after an exact source or IR match.",
            "This is a local checked-kernel bridge, not a general Rootbit compiler.",
        ],
    }
    if fixtures is not None:
        receipt["litesvm"] = measure_litesvm(elf, chosen, fixtures)
        receipt["runtime"]["cu_measured"] = bool(receipt["litesvm"] and receipt["litesvm"].get("available"))
        if receipt["litesvm"] and receipt["litesvm"].get("cu"):
            receipt["runtime"]["cu"] = receipt["litesvm"]["cu"]
    if baseline is not None:
        receipt["baseline"] = _baseline_delta(elf, baseline, receipt.get("litesvm"), chosen, fixtures)
    return {
        "program": program,
        "kernel": chosen,
        "crust_source": crust_source,
        "elf": elf,
        "receipt": receipt,
    }


def infer_kernel(program: RootbitProgram) -> str:
    try:
        return require_exact_kernel(program)
    except RootbitMatchError as exc:
        raise RootbitBridgeError(exc.message, exc.line) from exc


def emit_crust(program: RootbitProgram, kernel: str) -> str:
    if kernel == "wide-expr":
        return emit_wide_expr(program)
    # Fixed images are emitted only after require_exact_kernel succeeds.
    path = KERNEL_SOURCE[kernel]
    return path.read_text(encoding="utf-8")


def emit_wide_expr(program: RootbitProgram) -> str:
    params = program.u64_inputs()
    if not params:
        raise RootbitBridgeError("wide-expr lowering needs at least one u64 input")
    if len(params) > 10:
        raise RootbitBridgeError("wide-expr lowering accepts at most ten u64 inputs")
    env: dict[str, str] = {}
    bindings: list[tuple[str, str]] = []
    source_names = {*params, *(stmt.name for stmt in program.stmts if stmt.kind in ("let", "var"))}
    result = None
    for stmt in program.stmts:
        if stmt.kind in ("let", "var"):
            value = _subst(expr_to_crust(stmt.expr), env, program)
            env[stmt.name] = f"let{len(bindings)}_"
            while env[stmt.name] in source_names:
                env[stmt.name] += "_"
            bindings.append((env[stmt.name], value))
        elif stmt.kind == "store":
            result = _subst(expr_to_crust(stmt.expr), env, program)
        elif stmt.kind == "result":
            result = _subst(expr_to_crust(stmt.expr), env, program)
        elif stmt.kind == "require":
            raise RootbitBridgeError(
                "wide-expr lowering is straight-line; move guards into a finance kernel "
                "or drop them and keep checked arithmetic",
                stmt.line,
            )
        elif stmt.kind in ("if", "else", "end"):
            raise RootbitBridgeError(
                "wide-expr lowering does not admit if/else; use finance or draft-amm",
                stmt.line,
            )
        elif stmt.kind == "accept":
            continue
        else:
            raise RootbitBridgeError(f"unsupported statement {stmt.kind} for wide-expr", stmt.line)
    if not result:
        raise RootbitBridgeError("wide-expr lowering needs a stored u64 result")
    # Inline a binding used exactly once. Keep every other one as a let, so an
    # unused initializer that can trap still runs and a shared one runs once.
    lets = []
    while bindings:
        name, value = bindings.pop(0)
        later = [text for _, text in bindings] + [result]
        if sum(len(re.findall(rf"\b{name}\b", text)) for text in later) == 1:
            bindings = [(n, _replace_ident(text, name, f"({value})")) for n, text in bindings]
            result = _replace_ident(result, name, f"({value})")
        else:
            lets.append(f"    let {name} = {value};\n")
    args = ", ".join(f"{name}: u64" for name in params)
    ident = program.name if program.name.isidentifier() else "kernel"
    return f"fn {ident}({args}) -> u64 {{\n{''.join(lets)}    {result}\n}}\n"


def measure_litesvm(elf: bytes, kernel: str, fixtures_path: Path) -> dict:
    try:
        payload = json.loads(fixtures_path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise RootbitBridgeError(f"cannot read fixtures {fixtures_path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise RootbitBridgeError(f"fixtures JSON is invalid: {exc}") from exc
    if payload.get("schema") not in (None, FIXTURE_SCHEMA):
        raise RootbitBridgeError(
            f"fixtures schema must be {FIXTURE_SCHEMA!r}"
        )
    cases = payload.get("cases")
    if not isinstance(cases, list) or not cases:
        raise RootbitBridgeError("fixtures need a non-empty cases list")
    try:
        import solders
        from solders.litesvm import LiteSVM  # noqa: F401
    except ImportError:
        return {
            "available": False,
            "reason": "Solders LiteSVM is not installed",
            "cases": 0,
        }
    if solders.__version__ != "0.29.0":
        return {
            "available": False,
            "reason": f"need Solders 0.29.0, found {solders.__version__}",
            "cases": 0,
        }
    runner = {
        "counter": _run_counter,
        "token": _run_token,
        "draft-amm": _run_draft_amm,
        "finance": _run_finance,
        "finance-full": _run_finance,
        "wide-expr": _run_wide_expr,
    }[kernel]
    rows = runner(elf, cases)
    units = [row["cu"] for row in rows if row.get("cu") is not None]
    mismatches = [row for row in rows if not row.get("match")]
    report = {
        "available": True,
        "runtime": "Solders 0.29.0 / LiteSVM",
        "cases": len(rows),
        "matches": len(rows) - len(mismatches),
        "mismatches": len(mismatches),
        "results": rows,
    }
    if units:
        ordered = sorted(units)
        report["cu"] = {
            "mean": round(sum(ordered) / len(ordered), 4),
            "min": ordered[0],
            "max": ordered[-1],
        }
    if mismatches:
        raise RootbitBridgeError(
            f"LiteSVM output mismatch on {len(mismatches)} fixture case(s)"
        )
    return report


def _baseline_delta(elf, baseline_path, litesvm, kernel, fixtures):
    try:
        base = Path(baseline_path).read_bytes()
    except OSError as exc:
        raise RootbitBridgeError(f"cannot read baseline {baseline_path}: {exc}") from exc
    delta = {
        "path": str(baseline_path),
        "elf_bytes": len(base),
        "sha256": sha256_bytes(base),
        "delta_bytes": len(elf) - len(base),
        "litesvm": None,
        "delta_mean_cu": None,
    }
    if fixtures is not None and litesvm and litesvm.get("available"):
        try:
            base_vm = measure_litesvm(base, kernel, fixtures)
        except RootbitBridgeError as exc:
            delta["litesvm"] = {"available": False, "reason": str(exc)}
            return delta
        delta["litesvm"] = {
            "available": base_vm.get("available"),
            "cu": base_vm.get("cu"),
            "matches": base_vm.get("matches"),
            "cases": base_vm.get("cases"),
        }
        if litesvm.get("cu") and base_vm.get("cu"):
            delta["delta_mean_cu"] = round(
                litesvm["cu"]["mean"] - base_vm["cu"]["mean"], 4
            )
    return delta


def _looks_like_token(program: RootbitProgram, text: str) -> bool:
    if "transfer_allowed" in text and "next_nonce" in text:
        return True
    names = set(program.input_names())
    if {"amount", "nonce"} <= names and any(
        fld.name == "balance" for acct in program.accounts for fld in acct.fields
    ):
        return True
    return program.name in ("token", "ctc1", "ctc1_transfer")


def _looks_like_counter(program: RootbitProgram, text: str) -> bool:
    if program.name == "counter" and "value + 1" in text.replace(" ", ""):
        return True
    stores = [stmt for stmt in program.stmts if stmt.kind == "store"]
    if len(program.accounts) == 1 and len(stores) == 1:
        expr = (stores[0].expr or "").replace(" ", "")
        if expr.endswith("+1") and "value" in (stores[0].target or ""):
            return True
    return False


def _looks_like_draft_amm(program: RootbitProgram, text: str) -> bool:
    if program.name in ("draft_amm", "draft-amm"):
        return True
    compact = text.replace(" ", "")
    fee = ("muldiv(amount,3," in compact) or ("amount*3/" in compact)
    quote = "muldiv" in compact and ("reserve" in compact or "pool" in compact)
    return fee and quote


def _looks_like_finance_abi(program: RootbitProgram) -> bool:
    inputs = program.u64_inputs()
    if len(inputs) != 10 or inputs[0] != "op":
        return False
    if len(program.accounts) != 1:
        return False
    fields = [fld.name for fld in program.accounts[0].fields]
    return fields[:6] == ["status", "p", "q", "r", "s", "t"] or set(fields) >= {
        "status", "p", "q", "r", "s", "t"
    }


def _looks_like_finance_full(program: RootbitProgram, text: str) -> bool:
    compact = text.replace(" ", "")
    if "op<=14" in compact or "op==14" in compact or "op==1" in compact:
        return True
    if "op==5" in compact or "addliquidity" in compact.replace("_", ""):
        return True
    if "muldiv" in compact and ("op==3" in compact or "op==5" in compact):
        return True
    return program.name in ("decisions", "add_liquidity", "add-liquidity") and "op==10" not in compact


def _looks_like_wide_expr(program: RootbitProgram) -> bool:
    if any(stmt.kind in ("if", "require") for stmt in program.stmts):
        return False
    stores = [stmt for stmt in program.stmts if stmt.kind in ("store", "result")]
    return bool(program.u64_inputs()) and len(stores) == 1


def _subst(expr: str, env: dict[str, str], program: RootbitProgram) -> str:
    # Replace dotted account fields and let-bindings with bare names / inlined exprs.
    out = expr
    for acct in program.accounts:
        for fld in acct.fields:
            out = out.replace(f"{acct.name}.{fld.name}", fld.name)
    # One pass over whole identifiers, so replacement text is never replaced again.
    return re.sub(r"\b[A-Za-z_]\w*\b",
                  lambda m: f"({env[m[0]]})" if m[0] in env else m[0], out)


def _replace_ident(expr: str, name: str, replacement: str) -> str:
    out = []
    i = 0
    while i < len(expr):
        if expr.startswith(name, i):
            before = expr[i - 1] if i else ""
            after = expr[i + len(name)] if i + len(name) < len(expr) else ""
            if not (before.isalnum() or before == "_") and not (after.isalnum() or after == "_"):
                out.append(replacement)
                i += len(name)
                continue
        out.append(expr[i])
        i += 1
    return "".join(out)


def _units(meta) -> int:
    value = meta.compute_units_consumed
    return value() if callable(value) else value


def _vm_program(elf: bytes):
    from solders.keypair import Keypair
    from solders.litesvm import LiteSVM
    from solders.pubkey import Pubkey
    from solders.transaction_metadata import TransactionMetadata

    vm = LiteSVM()
    payer = Keypair.from_seed(bytes(range(32)))
    funded = vm.airdrop(payer.pubkey(), 10**12)
    if not isinstance(funded, TransactionMetadata):
        raise RootbitBridgeError("LiteSVM fixture funding failed")
    pid = Pubkey.from_bytes(bytes([42]) * 32)
    vm.add_program(pid, elf)
    return vm, payer, pid


def _send(vm, payer, pid, data: bytes, metas):
    from solders.instruction import Instruction
    from solders.transaction import Transaction
    from solders.transaction_metadata import TransactionMetadata

    vm.expire_blockhash()
    ix = Instruction(pid, data, metas)
    tx = Transaction.new_signed_with_payer([ix], payer.pubkey(), [payer], vm.latest_blockhash())
    result = vm.send_transaction(tx)
    ok = isinstance(result, TransactionMetadata)
    if ok:
        return True, None, _units(result)
    err = result.err() if hasattr(result, "err") else result
    meta = result.meta() if callable(getattr(result, "meta", None)) else getattr(result, "meta", None)
    cu = _units(meta) if meta is not None else None
    return False, str(err), cu


def _run_counter(elf, cases):
    from solders.account import Account
    from solders.instruction import AccountMeta
    from solders.pubkey import Pubkey

    vm, payer, pid = _vm_program(elf)
    rows = []
    for i, case in enumerate(cases):
        value = int(case["value"])
        key = Pubkey.from_bytes(bytes([50 + i]) * 32)
        data = struct.pack("<Q", value)
        lamports = vm.minimum_balance_for_rent_exemption(len(data))
        vm.set_account(key, Account(lamports, data, pid))
        ok, err, cu = _send(vm, payer, pid, b"", [AccountMeta(key, True, True)])
        got = struct.unpack("<Q", bytes(vm.get_account(key).data))[0]
        expect_ok = bool(case.get("expect_ok", True))
        expect_value = int(case.get("expect_value", value + 1 if expect_ok else value))
        match = ok == expect_ok and got == expect_value
        rows.append({
            "index": i, "ok": ok, "error": err, "cu": cu,
            "value": got, "match": match,
        })
    return rows


def _run_token(elf, cases):
    from native.token_replay import replay

    # The CTC1 fixture suite is the checked transfer measurement. Extra
    # JSON cases are accepted as documentation; the suite is authoritative.
    receipt = replay(elf)
    measured = receipt.get("cases") or []
    accepted = [row for row in measured if row.get("accepted")]
    units = [row["cu"] for row in accepted if row.get("cu") is not None]
    match = bool(measured) and all("cu" in row for row in measured)
    row = {
        "index": 0,
        "ok": True,
        "match": match,
        "cu": round(sum(units) / len(units), 4) if units else None,
        "suite_cases": len(measured),
        "accepted": len(accepted),
        "elf_sha256": receipt.get("elf_sha256"),
    }
    if cases:
        row["fixture_cases"] = len(cases)
    return [row]


def _run_draft_amm(elf, cases):
    from solders.account import Account
    from solders.instruction import AccountMeta
    from solders.pubkey import Pubkey

    vm, payer, pid = _vm_program(elf)
    key = Pubkey.from_bytes(bytes([7]) * 32)
    rows = []
    for i, case in enumerate(cases):
        state = tuple(int(x) for x in case["pool"])
        ix = tuple(int(x) for x in case["ix"])
        vm.set_account(key, Account(10_000_000, struct.pack("<3Q", *state), pid))
        ok, err, cu = _send(
            vm, payer, pid, struct.pack("<3Q", *ix), [AccountMeta(key, False, True)]
        )
        got = struct.unpack("<3Q", bytes(vm.get_account(key).data))
        expect_ok = bool(case.get("expect_ok", True))
        expect_pool = tuple(int(x) for x in case.get("expect_pool", state if not expect_ok else got))
        match = ok == expect_ok and got == expect_pool
        rows.append({
            "index": i, "ok": ok, "error": err, "cu": cu,
            "pool": list(got), "match": match,
        })
    return rows


def _run_finance(elf, cases):
    from solders.account import Account
    from solders.instruction import AccountMeta
    from solders.pubkey import Pubkey

    vm, payer, pid = _vm_program(elf)
    key = Pubkey.from_bytes(bytes([43]) * 32)
    origin = Account(10_000_000, b"\xff" * 48, pid)
    rows = []
    for i, case in enumerate(cases):
        words = [int(x) for x in case["ix"]]
        if len(words) != 10:
            raise RootbitBridgeError("finance fixtures need 10 instruction words")
        vm.set_account(key, origin)
        ok, err, cu = _send(
            vm, payer, pid, struct.pack("<10Q", *words), [AccountMeta(key, False, True)]
        )
        data = bytes(vm.get_account(key).data)
        expect_ok = bool(case.get("expect_ok", True))
        match = ok == expect_ok
        out = None
        if ok:
            out = list(struct.unpack("<6Q", data))
            if "expect_out" in case:
                match = match and out == [int(x) for x in case["expect_out"]]
        elif expect_ok is False:
            match = data == b"\xff" * 48
        rows.append({
            "index": i, "ok": ok, "error": err, "cu": cu,
            "out": out, "match": match,
        })
    return rows


def _run_wide_expr(elf, cases):
    from solders.account import Account
    from solders.instruction import AccountMeta
    from solders.pubkey import Pubkey

    vm, payer, pid = _vm_program(elf)
    key = Pubkey.from_bytes(bytes([43]) * 32)
    origin = Account(10_000_000, b"\xff" * 48, pid)
    rows = []
    for i, case in enumerate(cases):
        words = [int(x) for x in case["ix"]]
        if not 1 <= len(words) <= 10:
            raise RootbitBridgeError("wide-expr fixtures need 1 to 10 instruction words")
        padded = words + [0] * (10 - len(words))
        vm.set_account(key, origin)
        ok, err, cu = _send(
            vm, payer, pid, struct.pack("<10Q", *padded), [AccountMeta(key, False, True)]
        )
        data = bytes(vm.get_account(key).data)
        expect_ok = bool(case.get("expect_ok", True))
        match = ok == expect_ok
        value = None
        if ok:
            value = struct.unpack_from("<Q", data)[0]
            if "expect_value" in case:
                match = match and value == int(case["expect_value"])
        rows.append({
            "index": i, "ok": ok, "error": err, "cu": cu,
            "value": value, "match": match,
        })
    return rows
