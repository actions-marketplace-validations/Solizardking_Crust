"""Discharge C11-subset obligations and write a verification receipt."""

import json
import re
import subprocess
import tempfile
from pathlib import Path

from . import ALLOWED_AXIOMS, FIDELITY, SCHEMA_OBLIGATIONS, SCHEMA_RECEIPT, SCOPE
from .canon import canonical_bytes, sha256_text
from .errors import CError
from .limits import run
from .frontend import lower_text, read_source, static_obligations
from . import profiles
from .lean_emit import model_sha256, model_text
from .replay import ReplayError, replay_witness
from .semantics import Undefined, evaluate
from .spec import SpecError, load_spec, preconditions_hold, spec_result

LEAN_TIMEOUT = 120


class LeanUnavailable(CError):
    """Lean is missing, the wrong version or did not finish: no result either way."""


def find_lean(environ=None):
    import os
    import shutil
    environ = os.environ if environ is None else environ
    configured = environ.get("CRUST_LEAN")
    if configured:
        return configured
    elan = Path.home() / ".elan" / "bin" / "lean"
    if elan.is_file():
        return str(elan)
    return shutil.which("lean")


def lean_version(lean: str) -> str | None:
    try:
        out = run([lean, "--version"], 30)
    except (OSError, subprocess.SubprocessError):
        return None
    match = re.search(r"version (\d+\.\d+\.\d+)", out.stdout or "")
    return match.group(1) if match else None


def run_lean(lean: str, source: str, timeout: int = LEAN_TIMEOUT):
    with tempfile.TemporaryDirectory(prefix="crust-c-lean-") as tmp:
        artifact = Path(tmp) / "artifact.lean"
        artifact.write_text(source, encoding="utf-8")
        try:
            done = run([lean, "-DwarningAsError=true", str(artifact)], timeout, cwd=tmp)
        except subprocess.TimeoutExpired:
            return 124, "", f"lean timed out after {timeout}s"
        except (OSError, subprocess.SubprocessError) as exc:
            return 127, "", f"cannot run lean: {exc}"
    return done.returncode, done.stdout, done.stderr


def lean_error(rc: int, out: str, err: str) -> str:
    """The first error line; axiom reports printed before it are not the reason."""
    lines = (err + "\n" + out).strip().splitlines()
    first = next((line for line in lines if "error:" in line), lines[0] if lines else "")
    return first or f"exit {rc}"


def parse_axioms(output: str, theorem: str):
    names = (f"Crust.CInt.{theorem}", theorem)
    for name in names:
        if f"'{name}' does not depend on any axioms" in output:
            return []
        match = re.search(
            rf"'{re.escape(name)}' depends on axioms:\s*\[([^\]]*)\]", output)
        if match:
            return [a.strip() for a in match.group(1).split(",") if a.strip()]
    return None


def axioms_ok(axioms) -> bool:
    if axioms is None:
        return False
    if any("sorry" in a.lower() for a in axioms):
        return False
    return set(axioms) <= set(ALLOWED_AXIOMS)


def _fn(ir, name):
    for fn in ir["functions"]:
        if fn["name"] == name:
            return fn
    raise CError(f"spec function {name} is not in the source", 1, 1)


def _witness_args(spec, witness, fn):
    args = {}
    for param in fn["params"]:
        if param["name"] not in witness:
            raise SpecError(f"witness missing {param['name']}", 1, 1)
        args[param["name"]] = int(witness[param["name"]])
    return args


def replay_all(source_path: Path, ir: dict, spec: dict) -> list:
    fn = _fn(ir, spec["function"])
    rows = []
    for witness in spec["witnesses"]:
        args = _witness_args(spec, witness, fn)
        try:
            model = evaluate(ir, fn["name"], args)
            model_ub = None
        except Undefined as exc:
            model = None
            model_ub = exc.kind
        gcc = replay_witness(source_path, fn, args)
        if model_ub is not None or gcc["c_output"] != model:
            raise ReplayError(
                f"interpreter and gcc disagree on witness {args}: "
                f"model={model!r} ub={model_ub!r} gcc={gcc['c_output']}")
        in_domain = preconditions_hold(spec, args)
        expected = spec_result(spec, args) if in_domain else None
        rows.append({
            "inputs": args,
            "in_domain": in_domain,
            "interpreter_output": model,
            "spec_output": expected,
            "c_output": gcc["c_output"],
            "c_exit_code": gcc["c_exit_code"],
            "ubsan_exit_code": gcc["ubsan_exit_code"],
            "ubsan_stderr": gcc["ubsan_stderr"],
            "ubsan_silent": gcc["ubsan_silent"],
            "gcc_version": gcc["gcc_version"],
            "matches_spec": in_domain and model == expected,
        })
    return rows


def _obligation_record(item, verdict, axioms, witness=None):
    statement = item["statement"]
    return {
        "name": item["name"],
        "kind": item["kind"],
        "statement": statement,
        "statement_sha256": sha256_text(statement.strip()),
        "claim": item["claim"],
        "claim_sha256": sha256_text(item["claim"].strip()),
        "theorem": item["theorem"],
        "verdict": verdict,
        "axioms": axioms,
        "sorry": False,
        "witness": witness,
    }


def build_manifest(source_sha, ir_sha, context, records, function):
    obligations = []
    for item in records:
        statement = item["statement"]
        obligations.append({
            "name": item["name"],
            "kind": item["kind"],
            "lean_context": context,
            "statement": statement,
            "statement_sha256": sha256_text(statement.strip()),
            "source_sha256": source_sha,
            "ir_sha256": ir_sha,
        })
    return {
        "schema": SCHEMA_OBLIGATIONS,
        "fidelity": FIDELITY,
        "function": function,
        "source_sha256": source_sha,
        "ir_sha256": ir_sha,
        "model_sha256": model_sha256(),
        "lean_context": context,
        "lean_context_sha256": sha256_text(context),
        "obligations": obligations,
    }


def prove_file(source_path: Path, spec_path: Path, environ=None) -> dict:
    return prove_text(read_source(source_path), load_spec(spec_path), str(source_path), environ)


def prove_text(text: str, spec: dict, source_path: str, environ=None, on_replay=None) -> dict:
    """Prove or refute ``text`` against a loaded spec and build the receipt.

    ``source_path`` is recorded, never opened. ``on_replay`` receives the
    witness rows once gcc has finished, before Lean starts.
    """
    ir = lower_text(text)
    profile = profiles.match(ir, spec)
    if profile is None:
        raise CError(
            "prove-c discharges the uint64 constant-product quote pattern, "
            "the uint64 capped debit and the saturating fee split only; this "
            "function or spec is outside all three",
            1, 1)
    with tempfile.TemporaryDirectory(prefix="crust-c-source-") as tmp:
        # gcc compiles the text that was lowered, not whatever the path holds now.
        copy = Path(tmp) / "source.c"
        copy.write_bytes(text.encode("utf-8"))
        witnesses = replay_all(copy, ir, spec)
    if on_replay is not None:
        on_replay(witnesses)
    profiles.check_witnesses(profile, [w["inputs"] for w in witnesses])
    disagree = [w for w in witnesses if w["in_domain"] and not w["matches_spec"]]
    if profile["refutes"]:
        if not disagree:
            raise CError(
                "this known-wrong form matched every in-domain witness; "
                "the universal spec claim is not proved by this checker",
                1, 1)
        chosen = disagree[0]
        counter = (chosen["inputs"], chosen["c_output"], chosen["spec_output"])
        artifact, records = profiles.build(profile, counter)
        verdict_for = {item["name"]: "refuted" for item in records}
    else:
        if disagree:
            raise ReplayError(
                "the function disagreed with the spec on an in-domain witness: "
                + json.dumps(disagree[0]["inputs"]))
        artifact, records = profiles.build(profile)
        verdict_for = {item["name"]: "proved" for item in records}

    if re.search(r"\bsorry\b", artifact):
        raise CError("generated Lean artifact contains sorry", 1, 1)
    lean = find_lean(environ)
    if lean is None:
        raise LeanUnavailable("lean toolchain not found (set CRUST_LEAN or install elan)", 1, 1)
    version = lean_version(lean)
    if version != "4.36.0":
        raise LeanUnavailable(f"expected Lean 4.36.0, found {version!r}", 1, 1)
    rc, out, err = run_lean(lean, artifact)
    if rc in (124, 127):
        raise LeanUnavailable(err, 1, 1)
    if rc != 0:
        raise CError(
            "lean rejected the obligation artifact: " + lean_error(rc, out, err), 1, 1)

    obligations = []
    for item in records:
        axioms = parse_axioms(out, item["theorem"])
        if not axioms_ok(axioms):
            raise CError(
                f"axiom audit failed for {item['theorem']}: {axioms}", 1, 1)
        witness = None
        if verdict_for[item["name"]] == "refuted":
            witness = disagree[0]
        obligations.append(_obligation_record(
            item, verdict_for[item["name"]], axioms, witness))

    proved = sum(1 for o in obligations if o["verdict"] == "proved")
    refuted = sum(1 for o in obligations if o["verdict"] == "refuted")
    verified = proved == len(obligations) and refuted == 0 and proved > 0
    context = artifact.split("theorem ", 1)[0]
    receipt = {
        "schema": SCHEMA_RECEIPT,
        "kind": "c11-subset",
        "fidelity": FIDELITY,
        "scope": SCOPE,
        "function": spec["function"],
        "source_path": source_path,
        "source_text": text,
        "source_sha256": ir["source_sha256"],
        "ir": ir,
        "ir_sha256": ir["ir_sha256"],
        "spec": {k: v for k, v in spec.items()
                 if k not in ("result_ast", "precondition_asts", "safe_region_asts",
                              "refusal_asts")},
        "model_text": model_text(),
        "model_sha256": model_sha256(),
        "lean_artifact": artifact,
        "lean_artifact_sha256": sha256_text(artifact),
        "checker": {
            "name": "lean",
            "version": version,
            "flags": ["-DwarningAsError=true"],
        },
        "axiom_policy": list(ALLOWED_AXIOMS),
        "static_ub_sites": static_obligations(ir),
        "witnesses": witnesses,
        "obligations": obligations,
        "summary": {
            "total": len(obligations),
            "proved": proved,
            "refuted": refuted,
            "verified": verified,
        },
        "verdict": "verified" if verified else "refuted",
        **profiles.receipt_fields(profile),
    }
    manifest = build_manifest(
        ir["source_sha256"], ir["ir_sha256"], context, records, spec["function"])
    return {"receipt": receipt, "manifest": manifest, "lean_output": out}


def receipt_bytes(receipt: dict) -> bytes:
    return canonical_bytes(receipt) + b"\n"
