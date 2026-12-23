"""Bounded local Studio operations; no uploaded Python or Lean is executed."""
from dataclasses import replace
import hashlib
import json
from pathlib import Path

from compiler.errors import CompileError
from compiler.ir import dumps, lower_module
from compiler.parser import parse_source
from compiler.typecheck import check_module
from conformance.inputs import inputs_to_json
from conformance.verify_receipt import verify
from core import Amount, Evidence, PROFILES, Quote, State, Target, evaluate, lower
from crust import emit
from shield_edgenet import check_edgenet, run_demo
from studio.programs import programs

ROOT = Path(__file__).resolve().parents[1]
MAX_SOURCE = 4096
SCENARIOS = ("exact", "wrong_amount", "wrong_recipient", "wrong_finality", "replay")
FUNCTION_EXAMPLE = """fn payment_within(amount: u64, cap: u64) -> bool {
  amount > 0 && amount <= cap
}
"""


def json_text(data):
    return json.dumps(data, indent=2, sort_keys=True, ensure_ascii=True) + "\n"


def source_text(data):
    if type(data) is not str or not 1 <= len(data) <= MAX_SOURCE:
        raise ValueError("Source must contain 1–4096 characters.")
    return data


def exact_fields(body, fields):
    if type(body) is not dict or set(body) != set(fields):
        raise ValueError("Unexpected or missing request fields.")


def examples():
    return {
        "programs": programs(),
        "policy": (ROOT / "unlock.crust").read_text(encoding="utf-8"),
        "function": FUNCTION_EXAMPLE,
        "targets": [
            {"id": target.value, "asset": profile.asset,
             "evidence": profile.evidence, "executes": profile.executes}
            for target, profile in PROFILES.items()
        ],
        "scenarios": list(SCENARIOS),
    }


def compile_source(source):
    source = source_text(source)
    module = parse_source(source)
    protections = check_module(module)
    ir = lower_module(module, protections)
    return {
        "status": "type_checked",
        "source_sha256": hashlib.sha256(source.encode("utf-8")).hexdigest(),
        "policy_count": len(ir["policies"]),
        "function_count": len(ir["functions"]),
        # Render exact integers as JSON text, not JavaScript Number values.
        "ir_text": dumps(ir),
        "kernel_proof": "not_attached",
    }


def policy_fixture(source, target_name, scenario):
    source = source_text(source)
    if type(target_name) is not str or type(scenario) is not str or scenario not in SCENARIOS:
        raise ValueError("Unknown target or scenario.")
    target = Target(target_name)
    policy, _ = lower(source)
    profile = PROFILES[target]
    quote = Quote("studio:request:1", "studio:recipient:1")
    evidence = Evidence(target, "studio:receipt:1", quote.request, quote.recipient,
                        profile.asset, policy.amount, profile.evidence)
    state = State()
    if scenario == "wrong_amount":
        amount = policy.amount.atoms
        evidence = replace(evidence, amount=Amount(amount - 1 if amount > 1 else 2))
    elif scenario == "wrong_recipient":
        evidence = replace(evidence, recipient="studio:recipient:other")
    elif scenario == "wrong_finality":
        evidence = replace(evidence, evidence_kind="pending")
    steps = []
    repeats = 2 if scenario == "replay" else 1
    for index in range(repeats):
        inputs = inputs_to_json(policy, target, quote, evidence, state)
        next_state, receipt = evaluate(policy, target, quote, evidence, state)
        verify_code, _ = verify(inputs, receipt)
        if verify_code != 0:
            raise RuntimeError("Fixture receipt failed local reconstruction.")
        steps.append({"step": index + 1, "inputs": inputs, "receipt": receipt,
                      "state_changed": next_state != state,
                      "receipt_reconstructed": True})
        state = next_state
    bundle = {"schema": "crust/studio-fixture/v1", "scenario": scenario,
              "target": target.value, "steps": steps,
              "source_sha256": hashlib.sha256(source.encode("utf-8")).hexdigest()}
    return {
        "target": target.value, "scenario": scenario, "amount_atoms": str(policy.amount.atoms),
        "asset": profile.asset, "evidence_kind": profile.evidence,
        "verdict": steps[-1]["receipt"]["verdict"], "executes": profile.executes,
        "steps": [{"step": s["step"], "verdict": s["receipt"]["verdict"],
                   "state_changed": s["state_changed"]} for s in steps],
        "receipt_text": json_text(bundle),
        "kernel_proof": "not_attached", "chain_anchor": "none",
    }


def proof_artifact(source):
    source = source_text(source)
    generated = emit(source)
    return {"status": "generated_not_checked", "kernel_proof": "not_attached",
            "source_sha256": hashlib.sha256(source.encode("utf-8")).hexdigest(),
            "artifact_sha256": hashlib.sha256(generated.encode("utf-8")).hexdigest(),
            "lean_source": generated,
            "checker": (ROOT / "lean-toolchain").read_text().strip()}


def dispatch(path, body):
    if path == "/api/payment":
        exact_fields(body, ())
        from native.payment_replay import demo
        try:
            return demo()
        except (ImportError, OSError, RuntimeError) as exc:
            raise ValueError("Payment replay unavailable. Check Node 24 and solders 0.29.0.") from exc
    if path == "/api/check":
        exact_fields(body, ("source",))
        from studio import sandbox
        return sandbox.run("check", source_text(body["source"]))
    if path == "/api/run":
        exact_fields(body, ("source", "target", "scenario"))
        return policy_fixture(body["source"], body["target"], body["scenario"])
    if path == "/api/prover":
        exact_fields(body, ("source",))
        return proof_artifact(body["source"])
    if path == "/api/shield":
        exact_fields(body, ())
        # Fixed, ephemeral demonstration only. Never sign supplied payloads.
        return run_demo()
    if path == "/api/edgenet":
        exact_fields(body, ())
        # Fixed official endpoint and read-only getGenesisHash, no user URLs.
        try:
            return check_edgenet()
        except (OSError, RuntimeError, ValueError) as exc:
            return {"mode": "read_only_rpc", "genesis_matches": False, "transaction_verified": False, "reason": str(exc)}
    from studio.playground import dispatch_extended
    extended = dispatch_extended(path, body)
    if extended is not None:
        return extended
    raise ValueError("Unknown operation.")
