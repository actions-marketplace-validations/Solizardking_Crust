"""The Crust prover engine: compile -> discharge -> receipt.

Discharge order per obligation (first success wins; every attempt is
recorded in the receipt):

1. Local Lean kernel check of the generated model module plus the
   obligation's theorem: the spec's provided proof script first, then
   the automation ladder (decide / simp over the model definitions /
   omega). The verdict comes from prover/lean_audit.py: Lean must accept
   the artifact, `leanchecker` must replay it through the kernel, and the
   theorem's axioms, read from the compiled file by a separate process,
   must be within the standard three. An exit code alone is not a proof:
   `sorry` is only a warning.
2. A prover v2 endpoint, when CRUST_PROVER_URL is configured. Without
   CRUST_PROVER_API_KEY the fallback fails closed (recorded, nothing
   submitted). A response counts only with an explicit kernel
   verdict (see v2client.kernel_verdict).
3. Aristotle intake, behind CRUST_ARISTOTLE_LIVE=1, through the
   existing conformance adapter and its verdict law. Without the
   flag the fallback is recorded as not attempted; nothing is
   submitted.

Receipts are `crust/verification-receipt/v1` documents of kind
"toolchain" (the fixture verifier's fixed shape covers fixture
transition receipts; toolchain receipts are verified by
`verify_receipt` below). A receipt is summarizable as verified only
when every obligation is proved; `verify_receipt` rejects receipts
whose summary overclaims.
"""
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from chains import get_chain
from compiler.codegen_lean import (canonical_json, generate_module,
                                   obligations_manifest, statement_sha256)
from compiler.errors import CompileError
from compiler.spec import check_spec, parse_spec_source
from conformance.proof_request import record_kernel_check
from prover.lean_audit import audit as audit_lean_proof

RECEIPT_SCHEMA = "crust/verification-receipt/v1"
RECEIPT_KIND = "toolchain"
FIDELITY = "model-level"
LEAN_TIMEOUT = 180

_RECEIPT_KEYS = {"schema", "kind", "chain", "spec", "fidelity", "source",
                 "source_sha256", "model_module", "model_sha256", "checker",
                 "obligations", "kernel_evidence", "chain_anchor",
                 "summary", "verdict"}
_OBLIGATION_KEYS = {"name", "statement", "statement_sha256", "fidelity",
                    "status", "backend", "attempts", "proof_script",
                    "proof_sha256", "axioms", "axioms_source",
                    "kernel_evidence", "endpoint_result", "caveats",
                    "reason"}


class ProverError(Exception):
    """The spec could not be compiled (a usage/invalid error)."""


# ---------------------------------------------------------------- Lean runs

def find_lean(environ=None):
    environ = os.environ if environ is None else environ
    configured = environ.get("CRUST_LEAN")
    if configured:
        return configured
    elan = Path.home() / ".elan" / "bin" / ("lean.exe" if os.name == "nt" else "lean")
    if elan.is_file():
        return str(elan)
    return shutil.which("lean")


def lean_version(lean):
    try:
        out = subprocess.run([lean, "--version"], capture_output=True,
                             text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    match = re.search(r"version (\d+\.\d+\.\d+)", out.stdout)
    return match.group(1) if match else None


def run_lean(lean, source_text, timeout=LEAN_TIMEOUT):
    """Run the Lean kernel over one artifact; return (rc, stdout, stderr)."""
    with tempfile.TemporaryDirectory(prefix="crust-prove-") as tmp:
        artifact = Path(tmp) / "artifact.lean"
        artifact.write_text(source_text, encoding="utf-8")
        try:
            done = subprocess.run([lean, str(artifact)], capture_output=True,
                                  text=True, encoding="utf-8", errors="replace", timeout=timeout)
        except subprocess.TimeoutExpired:
            return 124, "", f"lean timed out after {timeout}s"
        except OSError as exc:
            return 127, "", f"cannot run lean: {exc}"
    return done.returncode, done.stdout, done.stderr


# ------------------------------------------------------------------ artifacts

def obligation_artifact(module_text, chain_module, obligation, proof_script):
    """The canonical per-obligation kernel artifact."""
    return (module_text
            + f"\nopen {chain_module.NAMESPACE}\n\n"
            + f"theorem {obligation.name} : {obligation.statement} := "
            + f"{proof_script}\n\n#print axioms {obligation.name}\n")


def automation_ladder(chain_module):
    simp_set = ", ".join(chain_module.SIMP_DEFS)
    return ["by decide", f"by simp [{simp_set}]", "by omega"]


def _sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _first_error(log, limit=300):
    for line in log.splitlines():
        if "error" in line:
            return line.strip()[:limit]
    return log.strip().splitlines()[0][:limit] if log.strip() else "no checker output"


def _refusal(check):
    return _first_error(check.log) if "error" in check.log else check.reason


# -------------------------------------------------------------------- proving

def _try_local(lean, version, spec, source_text, module_text, chain_module,
               obligation, record):
    """Attempt the local kernel path; fill `record` in place."""
    candidates = []
    if obligation.proof:
        candidates.append(("provided proof", obligation.proof))
    candidates += [("automation", t) for t in automation_ladder(chain_module)]
    last = provided = None
    for label, script in candidates:
        artifact = obligation_artifact(module_text, chain_module,
                                       obligation, script)
        check = audit_lean_proof(lean, artifact, [obligation.name], LEAN_TIMEOUT)
        detail = f"{label}: lean exit {check.returncode}"
        if check.returncode == 0 and check.reason:
            detail = f"{label}: {check.reason}"
        record["attempts"].append({
            "backend": "lean-local",
            "outcome": "accepted" if check.accepted else "refused",
            "detail": detail,
        })
        record["proof_script"] = script
        record["proof_sha256"] = _sha(artifact)
        last = (check, artifact)
        if label == "provided proof":
            provided = check
        if check.accepted:
            record["status"] = "proved"
            record["backend"] = "lean-local"
            record["axioms"] = check.theorems[obligation.name]["axioms"]
            record["axioms_source"] = "kernel replay + compiled-module axiom audit"
            from conformance.aristotle import build_proof_request
            request = build_proof_request(
                request_id=f"{spec.name}-{obligation.name}",
                theorem=obligation.name,
                model_module=f"{spec.name}.lean",
                source_bytes=source_text.encode("utf-8"),
                artifact_bytes=artifact.encode("utf-8"))
            record["kernel_evidence"] = record_kernel_check(
                request, checker_exit_code=0, axioms=record["axioms"],
                log_bytes=check.log.encode("utf-8"))
            record["reason"] = None
            return True
    check, artifact = last
    from conformance.aristotle import build_proof_request
    request = build_proof_request(
        request_id=f"{spec.name}-{obligation.name}",
        theorem=obligation.name,
        model_module=f"{spec.name}.lean",
        source_bytes=source_text.encode("utf-8"),
        artifact_bytes=artifact.encode("utf-8"))
    record["kernel_evidence"] = record_kernel_check(
        request, checker_exit_code=check.returncode or 1, axioms=[],
        log_bytes=check.log.encode("utf-8"))
    record["reason"] = (f"local kernel refused every attempt; provided proof: {_refusal(provided)}"
                        if provided else
                        f"local kernel refused every attempt; last: {_refusal(check)}")
    return False


def _try_v2(environ, module_text, chain_module, obligation, record):
    from . import v2client
    url = environ.get("CRUST_PROVER_URL")
    if not url:
        return False
    if not environ.get("CRUST_PROVER_API_KEY"):
        record["attempts"].append({
            "backend": "prover-v2",
            "outcome": "not_attempted",
            "detail": "CRUST_PROVER_URL is set but CRUST_PROVER_API_KEY "
                      "is not; failing closed, nothing submitted",
        })
        return False
    source = obligation_artifact(module_text, chain_module, obligation,
                                 "by sorry")
    try:
        response = v2client.submit_obligation(
            url, environ["CRUST_PROVER_API_KEY"], source)
    except v2client.V2Error as exc:
        record["attempts"].append({
            "backend": "prover-v2", "outcome": "not_attempted",
            "detail": str(exc)})
        return False
    proved, fields = v2client.kernel_verdict(response)
    record["attempts"].append({
        "backend": "prover-v2",
        "outcome": "accepted" if proved else "no_kernel_verdict",
        "detail": f"endpoint status {fields['status']!r}, "
                  f"kernel_checked={fields['kernel_checked']}",
    })
    if not proved:
        return False
    record["status"] = "proved"
    record["backend"] = fields["backend"]
    record["axioms"] = fields["axioms"]
    record["axioms_source"] = ("prover-v2 endpoint report "
                               "(not locally audited)")
    record["endpoint_result"] = fields
    record["caveats"] = [
        "verdict reported by the prover v2 endpoint; the local kernel "
        "did not check this obligation and the endpoint's kernel "
        "evidence is not independently replayable from this receipt"]
    record["reason"] = None
    return True


def _try_aristotle(environ, spec, source_text, module_text, chain_module,
                   obligation, record, aristotle_backend):
    from conformance import aristotle
    if environ.get("CRUST_ARISTOTLE_LIVE") != "1":
        record["attempts"].append({
            "backend": "aristotle",
            "outcome": "not_attempted",
            "detail": "live Aristotle submission not enabled "
                      "(CRUST_ARISTOTLE_LIVE != 1); nothing submitted",
        })
        return False
    artifact = obligation_artifact(
        module_text, chain_module, obligation,
        record["proof_script"] or "by sorry")
    request = aristotle.build_proof_request(
        request_id=f"{spec.name}-{obligation.name}",
        theorem=obligation.name,
        model_module=f"{spec.name}.lean",
        source_bytes=source_text.encode("utf-8"),
        artifact_bytes=artifact.encode("utf-8"))
    backend = aristotle_backend or aristotle.CliAristotleBackend(
        environ=environ)
    try:
        with tempfile.TemporaryDirectory(prefix="crust-aristotle-") as tmp:
            _, intake = aristotle.run_intake(request, module_text, backend,
                                             Path(tmp) / "bundle")
    except aristotle.NoVerdictError as exc:
        record["attempts"].append({
            "backend": "aristotle", "outcome": "no_verdict",
            "detail": str(exc)})
        return False
    except Exception as exc:  # gated CLI missing, submission refused, ...
        record["attempts"].append({
            "backend": "aristotle", "outcome": "not_attempted",
            "detail": f"aristotle intake unavailable: {exc}"})
        return False
    evidence = intake["kernel_check_evidence"]
    if evidence["outcome"] != "kernel_checked":
        record["attempts"].append({
            "backend": "aristotle", "outcome": "refused",
            "detail": "aristotle verdict refuted the obligation"})
        return False
    record["attempts"].append({
        "backend": "aristotle", "outcome": "accepted",
        "detail": "PROVED property on a COMPLETE task (adapter verdict law)"})
    record["status"] = "proved"
    record["backend"] = "aristotle"
    record["kernel_evidence"] = evidence
    record["axioms"] = []
    record["axioms_source"] = ("aristotle backend carries no Crust-side "
                               "axiom audit (see caveats)")
    record["caveats"] = list(intake["caveats"])
    record["reason"] = None
    return True


def prove_spec(spec_path, *, environ=None, aristotle_backend=None):
    """Compile and prove one spec file; return the receipt dict.

    Raises ProverError when the spec does not compile (invalid input).
    Never raises for open obligations — they are reported in the
    receipt with their refusals attached.
    """
    environ = os.environ if environ is None else environ
    spec_path = Path(spec_path)
    try:
        source_text = spec_path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise ProverError(f"cannot read spec: {exc}") from exc
    try:
        spec = check_spec(parse_spec_source(source_text))
    except CompileError as exc:
        raise ProverError(exc.format(str(spec_path))) from exc
    chain_module = get_chain(spec.chain)
    module_text = generate_module(spec, chain_module)

    lean = find_lean(environ)
    version = lean_version(lean) if lean else None
    records = []
    evidence_records = []
    for obligation in spec.obligations:
        record = {
            "name": obligation.name,
            "statement": obligation.statement,
            "statement_sha256": statement_sha256(obligation.statement),
            "fidelity": obligation.fidelity,
            "status": "not_attempted",
            "backend": None,
            "attempts": [],
            "proof_script": None,
            "proof_sha256": None,
            "axioms": None,
            "axioms_source": None,
            "kernel_evidence": None,
            "endpoint_result": None,
            "caveats": [],
            "reason": None,
        }
        proved = False
        if lean is None:
            record["reason"] = ("lean toolchain not found (set CRUST_LEAN "
                                "or install the pinned elan toolchain); "
                                "obligation not attempted")
            artifact = obligation_artifact(
                module_text, chain_module, obligation,
                obligation.proof or automation_ladder(chain_module)[0])
            record["proof_sha256"] = _sha(artifact)
        else:
            proved = _try_local(lean, version, spec, source_text,
                                module_text, chain_module, obligation,
                                record)
            if not proved:
                proved = _try_v2(environ, module_text, chain_module,
                                 obligation, record)
            if not proved:
                proved = _try_aristotle(environ, spec, source_text,
                                        module_text, chain_module,
                                        obligation, record,
                                        aristotle_backend)
            if not proved and record["status"] == "not_attempted":
                record["status"] = "failed"
        if record["kernel_evidence"] is not None:
            evidence_records.append(record["kernel_evidence"])
        records.append(record)

    proved_n = sum(1 for r in records if r["status"] == "proved")
    failed_n = sum(1 for r in records if r["status"] == "failed")
    open_n = sum(1 for r in records if r["status"] == "not_attempted")
    all_proved = proved_n == len(records) and records
    return {
        "schema": RECEIPT_SCHEMA,
        "kind": RECEIPT_KIND,
        "chain": spec.chain,
        "spec": spec.name,
        "fidelity": FIDELITY,
        "source": source_text,
        "source_sha256": _sha(source_text),
        "model_module": module_text,
        "model_sha256": _sha(module_text),
        "checker": {"name": "lean", "version": version},
        "obligations": records,
        "kernel_evidence": evidence_records,
        "chain_anchor": None,
        "summary": {
            "total": len(records),
            "proved": proved_n,
            "failed": failed_n,
            "not_attempted": open_n,
            "verified": bool(all_proved),
        },
        "verdict": "proved" if all_proved else "open",
    }


# ------------------------------------------------------------------ verifying

def verify_receipt(receipt, *, environ=None):
    """Re-check a toolchain receipt. Returns (exit_code, messages):
    0 = verified, 2 = rejection/mismatch/overclaim, 3 = malformed."""
    environ = os.environ if environ is None else environ
    if type(receipt) is not dict:
        return 3, ["receipt: expected a JSON object"]
    unknown = sorted(set(receipt) - _RECEIPT_KEYS)
    missing = sorted(_RECEIPT_KEYS - set(receipt))
    if unknown or missing:
        problems = []
        if unknown:
            problems.append(
                f"receipt: unknown field(s): {', '.join(unknown)}")
        if missing:
            problems.append(
                f"receipt: missing field(s): {', '.join(missing)}")
        return 3, problems
    if receipt["schema"] != RECEIPT_SCHEMA or receipt["kind"] != RECEIPT_KIND:
        return 2, [f"receipt: expected schema {RECEIPT_SCHEMA!r} kind "
                   f"{RECEIPT_KIND!r}"]
    source_text = receipt["source"]
    if receipt["source_sha256"] != _sha(source_text):
        return 2, ["receipt.source_sha256 does not match receipt.source"]
    try:
        spec = check_spec(parse_spec_source(source_text))
    except CompileError as exc:
        return 2, [f"receipt.source does not compile: {exc}"]
    if spec.chain != receipt["chain"] or spec.name != receipt["spec"]:
        return 2, ["receipt chain/spec do not match the embedded source"]
    chain_module = get_chain(spec.chain)
    module_text = generate_module(spec, chain_module)
    if receipt["model_sha256"] != _sha(module_text) \
            or receipt["model_module"] != module_text:
        return 2, ["receipt.model_module does not match a fresh compile "
                   "of the embedded source (model drift)"]
    manifest = obligations_manifest(spec, source_text)
    expected = {o["name"]: o for o in manifest["obligations"]}
    records = receipt["obligations"]
    if [r["name"] for r in records] != [o["name"] for o in manifest["obligations"]]:
        return 2, ["receipt obligations do not match the spec's obligations"]
    for record in records:
        if set(record) != _OBLIGATION_KEYS:
            return 3, [f"obligation {record.get('name')!r}: malformed record"]
        want = expected[record["name"]]
        if record["statement"] != want["statement"] \
                or record["statement_sha256"] != want["statement_sha256"]:
            return 2, [f"obligation {record['name']!r}: statement does not "
                       "match the spec (statement substitution refused)"]
    summary = receipt["summary"]
    counts = {
        "total": len(records),
        "proved": sum(1 for r in records if r["status"] == "proved"),
        "failed": sum(1 for r in records if r["status"] == "failed"),
        "not_attempted": sum(1 for r in records if r["status"] == "not_attempted"),
    }
    for key, value in counts.items():
        if summary.get(key) != value:
            return 2, [f"receipt.summary.{key}: expected {value}, "
                       f"got {summary.get(key)}"]
    all_proved = counts["proved"] == counts["total"] and counts["total"] > 0
    if summary.get("verified") != all_proved:
        return 2, ["receipt.summary.verified overclaims or underclaims "
                   "the per-obligation statuses; rejected"]
    if (receipt["verdict"] == "proved") != all_proved:
        return 2, ["receipt.verdict inconsistent with obligation statuses"]
    if receipt["chain_anchor"] is not None:
        return 2, ["receipt.chain_anchor: toolchain receipts mint no "
                   "chain anchors in this lane"]

    lean = find_lean(environ)
    messages = []
    for record in records:
        if record["status"] != "proved":
            messages.append(f"obligation {record['name']}: "
                            f"{record['status']} (not re-checked)")
            continue
        if record["backend"] == "lean-local":
            if lean is None:
                return 3, ["lean toolchain not found; cannot re-check "
                           "kernel evidence"]
            artifact = obligation_artifact(
                module_text, chain_module,
                _obligation_for(spec, record["name"]),
                record["proof_script"])
            if record["proof_sha256"] != _sha(artifact):
                return 2, [f"obligation {record['name']}: proof_sha256 "
                           "does not match the reconstructed artifact"]
            check = audit_lean_proof(lean, artifact, [record["name"]], LEAN_TIMEOUT)
            if not check.accepted:
                return 2, [f"obligation {record['name']}: kernel re-check "
                           f"refused the artifact: {_refusal(check)}"]
            axioms = check.theorems[record["name"]]["axioms"]
            if set(record["axioms"] or []) != set(axioms):
                return 2, [f"obligation {record['name']}: axiom list "
                           "differs on re-check"]
            evidence = record["kernel_evidence"]
            if evidence is None or evidence.get("outcome") != "kernel_checked":
                return 2, [f"obligation {record['name']}: proved via "
                           "lean-local but carries no kernel_checked "
                           "evidence record"]
            from conformance.aristotle import build_proof_request
            from conformance.proof_request import (
                proof_request_digest, validate_kernel_check_evidence)
            try:
                validate_kernel_check_evidence(evidence)
                request = build_proof_request(
                    request_id=f"{spec.name}-{record['name']}",
                    theorem=record["name"],
                    model_module=f"{spec.name}.lean",
                    source_bytes=source_text.encode("utf-8"),
                    artifact_bytes=artifact.encode("utf-8"))
            except Exception as exc:
                return 2, [f"obligation {record['name']}: kernel evidence "
                           f"does not validate: {exc}"]
            if evidence["proof_request_sha256"] != proof_request_digest(request):
                return 2, [f"obligation {record['name']}: kernel evidence "
                           "is not bound to this source and artifact"]
            messages.append(f"obligation {record['name']}: kernel "
                            "re-check accepted, axioms match")
        else:
            messages.append(
                f"obligation {record['name']}: proved via "
                f"{record['backend']}; endpoint/host evidence is recorded "
                "as reported and is NOT locally replayable")
    if all_proved:
        messages.append("receipt verified: every obligation proved "
                        "(model-level; local kernel evidence re-checked, "
                        "non-local evidence labeled)")
        return 0, messages
    messages.append("receipt is consistent but NOT verified: "
                    "obligations remain open")
    return 2, messages


def _obligation_for(spec, name):
    for obligation in spec.obligations:
        if obligation.name == name:
            return obligation
    raise KeyError(name)


def receipt_bytes(receipt) -> bytes:
    return canonical_json(receipt) + b"\n"
