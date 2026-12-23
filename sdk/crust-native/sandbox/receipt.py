"""Reproducible per-run receipts for the Crust SDK sandbox.

Generalizes the fixed-corpus baseline receipt
(schema crust/sdk-arithmetic-replay/v1, which binds one committed source,
its IR and its corpus) to arbitrary runs: every run -- success or
failure -- produces a receipt binding the source digest, the IR digest,
the function, the typed inputs and their digest, the limits applied, the
resources actually consumed, and the outcome (a typed value, or an error
kind + stable code from sandbox.errors).

The receipt body contains no timestamps, no durations, no randomness and
no host-specific data, so the same source + function + inputs + limits
produce a byte-identical receipt on every run and on every host.
(Wall-clock timing belongs to benchmarks, never to run receipts.)

Ported from the standalone Crust Sandbox prototype (sandbox/receipt.py,
schema crust-sandbox/receipt/v1) with the schema namespaced to this SDK;
the field set is unchanged.
"""
import hashlib
import json

from .errors import SandboxError

RECEIPT_SCHEMA = "crust/sdk-sandbox-receipt/v1"
EVALUATOR_NAME = "crust-sdk-sandbox"
EVALUATOR_VERSION = "0.1.0"


def canonical_json(obj):
    """The one serialization used for receipts and hashes."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True)


def sha256_hex(data):
    if isinstance(data, str):
        data = data.encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def typed_value(value):
    """A Crust value in typed JSON form (bool is not confused with u64)."""
    if type(value) is bool:
        return {"type": "bool", "value": value}
    if type(value) is int:
        return {"type": "u64", "value": value}
    if type(value) is str:
        return {"type": "str", "value": value}
    raise SandboxError("TypeMismatch", f"not a Crust value: {value!r}")


def build_receipt(*, source_sha256, ir_sha256, function, inputs, limits,
                  fuel_used, memory_peak, depth_peak, outcome):
    """Assemble a receipt dict. `outcome` is either
    {"status": "ok", "value": typed_value} or an error outcome from
    SandboxError.to_outcome()."""
    inputs_typed = [typed_value(v) for v in inputs]
    return {
        "schema": RECEIPT_SCHEMA,
        "evaluator": {"name": EVALUATOR_NAME, "version": EVALUATOR_VERSION},
        "source_sha256": source_sha256,
        "ir_sha256": ir_sha256,
        "function": function,
        "inputs": inputs_typed,
        "inputs_sha256": sha256_hex(canonical_json(inputs_typed)),
        "limits": {"fuel": limits["fuel"], "memory": limits["memory"],
                   "max_depth": limits["max_depth"]},
        "fuel_consumed": fuel_used,
        "memory_peak": memory_peak,
        "depth_peak": depth_peak,
        "outcome": outcome,
    }


def receipt_bytes(receipt):
    return canonical_json(receipt).encode("utf-8")


def receipt_digest(receipt):
    """sha256 over the receipt's canonical bytes. The digest is carried
    alongside the receipt, never inside it (a hash cannot contain itself)."""
    return sha256_hex(receipt_bytes(receipt))
