"""Python SDK surface for the Crust SDK sandbox (research preview).

    from sandbox import run

    result = run(source_text, "fee_floor", [10_000, 250], fuel=10_000)
    if result.ok:
        print(result.value, result.receipt["fuel_consumed"])
    else:
        print(result.error.kind, result.error.code)

`run` accepts, as its `source` argument:
  * Crust source text (a string not starting with '{'), compiled in-process
    with the repository compiler (see sandbox.compile),
  * IR JSON text (a string whose first non-space character is '{'), or
  * an IR dict (already parsed JSON, schema crust/ir/v1).

Every run -- success or failure -- produces a receipt (result.receipt)
unless the input could not even be identified as IR or source, and the
receipt is byte-identical for identical source + function + inputs +
limits. `run` never raises for program or input failures; those are
reported as Result.error with a receipt attached. Caller programming
errors (negative limits, max_depth < 1) raise ValueError.

Modeled on the standalone Crust Sandbox prototype's SDK (sdk/__init__.py),
with the subprocess compiler adapter replaced by this repository's
in-process compiler pipeline.
"""
import json
from dataclasses import dataclass, field

from .compile import compile_source, ir_digest
from .errors import SandboxError
from .evaluator import run_module
from .irload import load_ir_text, validate_module
from .receipt import (build_receipt, canonical_json, receipt_digest,
                      sha256_hex, typed_value)

DEFAULT_FUEL = 100_000
DEFAULT_MEMORY = 10_000
DEFAULT_MAX_DEPTH = 100


@dataclass
class Result:
    ok: bool
    value: object = None            # the Crust value when ok, else None
    error: SandboxError = None      # the failure when not ok, else None
    receipt: dict = None            # the run receipt (see sandbox.receipt)
    receipt_digest: str = None      # sha256 over the receipt's canonical bytes
    stats: dict = field(default_factory=dict)  # fuel/memory/depth actually used


def _prepare(source):
    """Return (module, source_sha256, ir_sha256) for any accepted input."""
    if isinstance(source, dict):
        module = validate_module(source)
        from compiler.ir import dumps
        return module, sha256_hex(canonical_json(module)), \
            ir_digest(dumps(module))
    if isinstance(source, str):
        if source.lstrip().startswith("{"):
            module = load_ir_text(source)
            from compiler.ir import dumps
            return module, sha256_hex(source), ir_digest(dumps(module))
        module, ir_text = compile_source(source)
        return module, sha256_hex(source), ir_digest(ir_text)
    raise SandboxError(
        "MalformedIR",
        f"source must be Crust source text, IR JSON text, or an IR dict; "
        f"found {type(source).__name__}")


def _order_args(fn, args):
    """Accept args as a positional list/tuple or as a {param_name: value}
    dict; return the positional list."""
    if isinstance(args, dict):
        names = [p["name"] for p in fn["params"]]
        unknown = sorted(set(args) - set(names))
        if unknown:
            raise SandboxError(
                "TypeMismatch", f"unknown argument name(s): {unknown}")
        missing = [n for n in names if n not in args]
        if missing:
            raise SandboxError(
                "TypeMismatch", f"missing argument(s): {missing}")
        return [args[n] for n in names]
    return list(args)


def run(source, function, args, *, fuel=DEFAULT_FUEL, memory=DEFAULT_MEMORY,
        max_depth=DEFAULT_MAX_DEPTH):
    """Run `function` from `source` on `args` under the given limits.

    Returns a Result. Never raises for program/input failures -- those are
    reported as Result.error with a receipt attached. (Programming errors
    in the caller, such as a negative fuel limit, raise ValueError.)
    """
    if fuel < 0 or memory < 0 or max_depth < 1:
        raise ValueError("limits must be non-negative (max_depth >= 1)")
    limits = {"fuel": fuel, "memory": memory, "max_depth": max_depth}
    source_sha256 = None
    ir_sha256 = None
    inputs = []
    stats = {"fuel_used": 0, "memory_peak": 0, "depth_peak": 0}
    try:
        if isinstance(source, str) and not source.lstrip().startswith("{"):
            source_sha256 = sha256_hex(source)
        elif isinstance(source, (str, dict)):
            source_sha256 = sha256_hex(
                source if isinstance(source, str) else canonical_json(source))
        module, source_sha256, ir_sha256 = _prepare(source)
        fn = next((f for f in module["functions"]
                   if f["name"] == function), None)
        if fn is None:
            raise SandboxError(
                "UnboundName",
                f"no function named {function!r} in this module")
        inputs = _order_args(fn, args)
        value, stats = run_module(module, function, inputs, fuel=fuel,
                                  memory=memory, max_depth=max_depth)
        outcome = {"status": "ok", "value": typed_value(value)}
        receipt = build_receipt(
            source_sha256=source_sha256, ir_sha256=ir_sha256,
            function=function, inputs=inputs, limits=limits,
            fuel_used=stats["fuel_used"], memory_peak=stats["memory_peak"],
            depth_peak=stats["depth_peak"], outcome=outcome)
        return Result(ok=True, value=value, receipt=receipt,
                      receipt_digest=receipt_digest(receipt), stats=stats)
    except SandboxError as err:
        stats = getattr(err, "stats", stats)
        receipt = build_receipt(
            source_sha256=source_sha256, ir_sha256=ir_sha256,
            function=function, inputs=inputs, limits=limits,
            fuel_used=stats["fuel_used"], memory_peak=stats["memory_peak"],
            depth_peak=stats["depth_peak"], outcome=err.to_outcome())
        return Result(ok=False, error=err, receipt=receipt,
                      receipt_digest=receipt_digest(receipt), stats=stats)
    except Exception as exc:  # never leak host exceptions across the API
        err = SandboxError("MalformedIR", f"unusable input: {exc}")
        receipt = build_receipt(
            source_sha256=source_sha256, ir_sha256=ir_sha256,
            function=function, inputs=inputs, limits=limits,
            fuel_used=0, memory_peak=0, depth_peak=0,
            outcome=err.to_outcome())
        return Result(ok=False, error=err, receipt=receipt,
                      receipt_digest=receipt_digest(receipt), stats=stats)


__all__ = ["Result", "run", "DEFAULT_FUEL", "DEFAULT_MEMORY",
           "DEFAULT_MAX_DEPTH"]
