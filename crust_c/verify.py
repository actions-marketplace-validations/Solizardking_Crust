"""Re-check a crust/c-verification-receipt/v1 document.

The checker recomputes hashes, rebuilds the Lean artifact from the
embedded source and spec, replays each witness with gcc, and runs Lean
4 with an axiom audit. ``sorry`` and any axiom outside
``propext``, ``Classical.choice``, and ``Quot.sound`` are rejected.
"""

import json
import re
from pathlib import Path

from . import ALLOWED_AXIOMS, SCHEMA_RECEIPT
from .canon import canonical_bytes, sha256_text
from .errors import CError
from .frontend import lower_text
from .lean_emit import build_artifact, match_quote, model_sha256, model_text, spec_matches_pattern
from .prove import (
    axioms_ok, find_lean, lean_version, parse_axioms, replay_all, run_lean,
)
from .spec import SpecError, load_spec


def _fail(message):
    return 2, [message]


def verify_receipt(receipt: dict, environ=None):
    if not isinstance(receipt, dict):
        return 2, ["receipt is not a JSON object"]
    if receipt.get("schema") != SCHEMA_RECEIPT:
        return _fail(f"expected schema {SCHEMA_RECEIPT}")
    required = (
        "source_text", "source_sha256", "ir", "ir_sha256", "spec",
        "model_text", "model_sha256", "lean_artifact", "lean_artifact_sha256",
        "obligations", "summary", "verdict", "witnesses", "function",
    )
    missing = [k for k in required if k not in receipt]
    if missing:
        return _fail("receipt missing " + ", ".join(missing))

    source = receipt["source_text"]
    if receipt["source_sha256"] != sha256_text(source):
        return _fail("source_sha256 does not match source_text")
    try:
        ir = lower_text(source)
    except CError as exc:
        return _fail(f"embedded source does not lower: {exc}")
    if ir != receipt["ir"] or ir["ir_sha256"] != receipt["ir_sha256"]:
        return _fail("ir does not match a fresh lowering of source_text")
    if receipt["model_text"] != model_text() or receipt["model_sha256"] != model_sha256():
        return _fail("model_text does not match native/CIntModel.lean")
    if receipt["lean_artifact_sha256"] != sha256_text(receipt["lean_artifact"]):
        return _fail("lean_artifact_sha256 does not match lean_artifact")
    if re.search(r"\bsorry\b", receipt["lean_artifact"]):
        return _fail("lean artifact contains sorry")

    spec_obj = receipt["spec"]
    if not isinstance(spec_obj, dict):
        return _fail("spec is not an object")
    # Re-parse through the spec loader by writing nothing: rebuild ASTs.
    try:
        spec = _spec_from_obj(spec_obj)
    except SpecError as exc:
        return _fail(f"embedded spec is invalid: {exc}")
    pattern = match_quote(ir, spec["function"])
    if pattern is None or not spec_matches_pattern(spec, pattern):
        return _fail("embedded source and spec are not the quote pattern")

    # Witness replay needs a real file because gcc includes the source path.
    import tempfile
    with tempfile.TemporaryDirectory(prefix="crust-c-verify-") as tmp:
        source_path = Path(tmp) / "source.c"
        source_path.write_text(source, encoding="utf-8")
        try:
            fresh = replay_all(source_path, ir, spec)
        except Exception as exc:
            return 3, [f"witness replay failed: {exc}"]
    if _canon_witnesses(fresh) != _canon_witnesses(receipt["witnesses"]):
        return _fail("witness replay does not match the receipt")

    disagree = [w for w in fresh if w["in_domain"] and not w["matches_spec"]]
    if pattern["form"] == "narrow":
        if not disagree:
            return _fail("narrow receipt has no disagreeing in-domain witness")
        chosen = disagree[0]
        artifact, records = build_artifact(
            pattern, "narrow",
            (chosen["inputs"], chosen["c_output"], chosen["spec_output"]))
        expected_verdict = "refuted"
    else:
        if disagree:
            return _fail("widened quote disagrees with the spec on a witness")
        artifact, records = build_artifact(pattern, "wide")
        expected_verdict = "proved"
    if artifact != receipt["lean_artifact"]:
        return _fail("lean artifact does not match a fresh emission")

    obligations = receipt["obligations"]
    if [o.get("name") for o in obligations] != [r["name"] for r in records]:
        return _fail("obligation names do not match the spec")
    for record, stored in zip(records, obligations):
        if stored.get("statement") != record["statement"]:
            return _fail(f"obligation {record['name']}: statement substitution refused")
        if stored.get("statement_sha256") != sha256_text(record["statement"].strip()):
            return _fail(f"obligation {record['name']}: statement_sha256 mismatch")
        if stored.get("claim") != record["claim"]:
            return _fail(f"obligation {record['name']}: claim substitution refused")
        if stored.get("theorem") != record["theorem"]:
            return _fail(f"obligation {record['name']}: theorem name mismatch")
        if stored.get("verdict") != expected_verdict:
            return _fail(f"obligation {record['name']}: verdict does not match the replay")
        if stored.get("sorry") is not False:
            return _fail(f"obligation {record['name']}: sorry flag is not false")

    summary = receipt["summary"]
    proved = sum(1 for o in obligations if o.get("verdict") == "proved")
    refuted = sum(1 for o in obligations if o.get("verdict") == "refuted")
    verified = proved == len(obligations) and refuted == 0 and proved > 0
    if summary.get("total") != len(obligations) or summary.get("proved") != proved \
            or summary.get("refuted") != refuted or summary.get("verified") != verified:
        return _fail("summary does not match the obligation verdicts")
    if receipt["verdict"] != ("verified" if verified else "refuted"):
        return _fail("verdict does not match the obligation verdicts")

    lean = find_lean(environ)
    if lean is None:
        return 3, ["lean toolchain not found; cannot re-check the artifact"]
    version = lean_version(lean)
    if version != "4.36.0":
        return 3, [f"expected Lean 4.36.0, found {version!r}"]
    rc, out, err = run_lean(lean, receipt["lean_artifact"])
    if rc != 0:
        detail = (err or out).strip().splitlines()
        return _fail("lean re-check refused the artifact: " + (detail[0] if detail else f"exit {rc}"))
    messages = []
    for stored in obligations:
        axioms = parse_axioms(out, stored["theorem"])
        if not axioms_ok(axioms):
            return _fail(
                f"axiom audit failed for {stored['theorem']}: {axioms}")
        if stored.get("axioms") != axioms:
            return _fail(f"obligation {stored['name']}: axiom list changed on re-check")
        messages.append(
            f"obligation {stored['name']}: {stored['verdict']}, "
            f"axioms {axioms}")
    if verified:
        messages.append("receipt verified: every obligation proved "
                        "(c11 subset model; not machine code)")
        return 0, messages
    messages.append("receipt is consistent and the counterexample is proved, "
                    "but the spec claim is refuted")
    return 2, messages


def _spec_from_obj(obj: dict) -> dict:
    import tempfile
    with tempfile.TemporaryDirectory(prefix="crust-c-spec-") as tmp:
        path = Path(tmp) / "spec.json"
        path.write_text(json.dumps(obj), encoding="utf-8")
        return load_spec(path)


def _canon_witnesses(rows):
    keep = (
        "inputs", "in_domain", "interpreter_output", "spec_output", "c_output",
        "c_exit_code", "ubsan_exit_code", "ubsan_silent", "matches_spec",
    )
    return [{k: row.get(k) for k in keep} for row in rows]


def load_receipt(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CError(f"cannot read receipt {path}: {exc}", 1, 1) from exc
