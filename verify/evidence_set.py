"""Evidence about one program from more than one tool, in one file, without mixing it up.

    python3 -m verify.evidence_set make examples/evidence-set/agent_budget.json
    python3 -m verify.evidence_set check examples/evidence-set/agent_budget.json
    python3 -m verify.evidence_set make CERT.json --preset clean-room --elf PROG.so --abi counter
    python3 -m verify.evidence_set check CERT.json

A set holds rows. A `model` row is about a Lean model that a person wrote. An `executable` row is about compiled bytes.
Neither one says anything about the other, so a set has no overall verdict. `make` and `check` need Lean and Z3 on this
machine. They use no network, wallet or key. See docs/evidence-set.md.

The `clean-room` preset builds `crust/clean-room-certificate/draft-1` from a `crust/verify-artifact/v1` receipt and
Lean `#print axioms` or axiom-gate output, so a fellowship re-check is one `check` command.
"""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

SCHEMA = "crust/evidence-set/draft-1"
VERDICTS = ("proved", "refuted", "unresolved", "not_run")   # only the first is a pass
KINDS = {"model": "a Lean model written by a person. Says nothing about the compiled program",
         "executable": "these compiled bytes. Says nothing about a Lean model, or about what is deployed"}
ROW = {"kind", "scope", "tool", "source", "artifact", "obligations", "assumptions"}
ROOT = Path(__file__).resolve().parent.parent
_SHA = re.compile(r"[0-9a-f]{64}")
_PATH = re.compile(r"(?!.*(?:^|/)\.\.?(?:/|$))[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*")


def _text(value, most=400):
    return isinstance(value, str) and 0 < len(value) <= most and value.isprintable()


def _file(value):
    return (isinstance(value, dict) and set(value) == {"path", "sha256"} and _text(value["path"])
            and _PATH.fullmatch(value["path"]) and isinstance(value["sha256"], str) and _SHA.fullmatch(value["sha256"]))


def problems(data) -> list:
    """Every way `data` is not a well-formed set. Unknown fields and verdicts are refused, never skipped."""
    if not isinstance(data, dict) or set(data) != {"schema", "subject", "rows"}:
        return ["a set has exactly: schema, subject, rows"]
    out = [] if data["schema"] == SCHEMA else [f"schema: expected {SCHEMA}"]
    out += [] if _text(data["subject"]) else ["subject: expected a short text"]
    if not isinstance(data["rows"], list) or not data["rows"]:
        return out + ["rows: expected at least one"]
    for i, row in enumerate(data["rows"]):
        at = f"rows[{i}]"
        if not isinstance(row, dict) or set(row) != ROW:
            out.append(f"{at}: a row has exactly: {', '.join(sorted(ROW))}")
            continue
        kind, tool = row["kind"], row["tool"]
        if not isinstance(kind, str) or kind not in KINDS:
            out.append(f"{at}.kind: expected one of {', '.join(KINDS)}")
        elif row["scope"] != KINDS[kind]:
            out.append(f"{at}.scope: must be the fixed text for a {kind} row")
        if not isinstance(tool, dict) or not tool or not all(_text(k) and _text(v) for k, v in tool.items()):
            out.append(f"{at}.tool: expected names and versions")
        if not _file(row["source"]):
            out.append(f"{at}.source: expected a relative path and a sha256")
        artifact = row["artifact"]
        if kind == "model" and artifact is not None:
            out.append(f"{at}.artifact: a model has no compiled artifact, so this must be null")
        if kind == "executable" and not (isinstance(artifact, dict) and set(artifact) == {"bytes", "sha256"}
                                         and type(artifact["bytes"]) is int and artifact["bytes"] > 0
                                         and isinstance(artifact["sha256"], str) and _SHA.fullmatch(artifact["sha256"])):
            out.append(f"{at}.artifact: expected a size and a sha256")
        if not isinstance(row["assumptions"], list) or not row["assumptions"] or not all(_text(a) for a in row["assumptions"]):
            out.append(f"{at}.assumptions: expected at least one")
        ids = []
        for j, o in enumerate(row["obligations"] if isinstance(row["obligations"], list) else []):
            if not isinstance(o, dict) or set(o) != {"id", "verdict", "reason"} or not _text(o["id"]):
                out.append(f"{at}.obligations[{j}]: expected id, verdict and reason")
                continue
            ids.append(o["id"])
            if o["verdict"] not in VERDICTS:
                out.append(f"{at}.obligations[{j}].verdict: expected one of {', '.join(VERDICTS)}")
            elif (o["reason"] is None) != (o["verdict"] == "proved") or (o["reason"] is not None and not _text(o["reason"])):
                out.append(f"{at}.obligations[{j}].reason: null when proved, and a text otherwise")
        if not isinstance(row["obligations"], list) or not row["obligations"]:
            out.append(f"{at}.obligations: expected at least one")
        elif len(set(ids)) != len(ids):
            out.append(f"{at}.obligations: the same id is there twice")
    return out


def canonical(data) -> bytes:
    """The one way to write a set, so that equal sets have equal bytes. Raises ValueError if it is not well formed."""
    wrong = problems(data)
    if wrong:
        raise ValueError("; ".join(wrong))
    rows = [{**r, "obligations": sorted(r["obligations"], key=lambda o: o["id"])} for r in data["rows"]]
    rows.sort(key=lambda r: (r["kind"], r["source"]["path"], r["source"]["sha256"]))
    return (json.dumps({**data, "rows": rows}, sort_keys=True, ensure_ascii=True, indent=1) + "\n").encode()


def load(raw: bytes):
    """A set from its bytes. Refuses repeated keys and any spelling but the canonical one."""
    def once(pairs):
        if len({k for k, _ in pairs}) != len(pairs):
            raise ValueError("a key is there twice")
        return dict(pairs)
    try:
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=once)
    except (UnicodeDecodeError, RecursionError) as exc:
        raise ValueError(f"not readable: {type(exc).__name__}") from None
    if canonical(data) != raw:
        raise ValueError("not in canonical form")
    return data


def _source(path, root):
    raw = (root / path).read_bytes()
    return raw.decode("utf-8"), {"path": path, "sha256": hashlib.sha256(raw).hexdigest()}


def _short(text):
    return "".join(c if c.isprintable() else " " for c in str(text)).strip()[:400] or "no reason given"


def executable_row(path, root=ROOT):
    """Compile a Crust program and prove its rules, here and now."""
    from verify.program import prove_program
    text, source = _source(path, root)
    row = prove_program(text)
    word = {"proved": "proved", "broken": "refuted"}
    rules, seen = [], {}
    for r in [{"instruction": "every instruction", "rule": "the compiled bytes do what the source says", **row["bytes"]}, *row["rules"]]:
        name = f"{r['instruction']}: {r['rule']}"
        seen[name] = seen.get(name, 0) + 1
        verdict = word.get(r["status"], "unresolved")
        rules.append({"id": name if seen[name] == 1 else f"{name} (#{seen[name]})", "verdict": verdict,
                      "reason": None if verdict == "proved" else _short(r.get("reason"))})
    return {"kind": "executable", "scope": KINDS["executable"], "source": source, "obligations": rules,
            "tool": {k: str(v) for k, v in row["toolchain"].items()},
            "artifact": {"bytes": row["elf_bytes"], "sha256": row["elf_sha256"]}, "assumptions": row["limits"]}


def model_row(path, theorems, root=ROOT, lean=None):
    """Check the named theorems of a Lean file with the kernel, here and now."""
    from prover.engine import find_lean, lean_version
    from prover.lean_audit import STANDARD_AXIOMS, audit
    lean = lean or find_lean()
    if not lean:
        raise RuntimeError("Lean is not installed here")
    text, source = _source(path, root)
    done = audit(lean, text, theorems)
    rows = []
    for name in theorems:
        report = done.theorems.get(name) or {}
        good = (done.returncode == 0 and report.get("found") and report.get("own") and report.get("theorem")
                and set(report["axioms"]) <= STANDARD_AXIOMS)
        rows.append({"id": name, "verdict": "proved" if good else "unresolved", "reason": None if good else _short(done.reason)})
    return {"kind": "model", "scope": KINDS["model"], "tool": {"lean": str(lean_version(lean))}, "source": source, "artifact": None,
            "obligations": rows, "assumptions": ["Whether the model matches the program is for a person to judge.",
                                                 "Trusts the Lean kernel and its three standard axioms."]}


def again(data, root=ROOT, lean=None) -> list:
    """Do all the work of a set again and list what differs. Nothing in it is trusted. Tool versions may differ."""
    wrong = []
    for old in data["rows"]:
        path = old["source"]["path"]
        new = executable_row(path, root) if old["kind"] == "executable" else model_row(
            path, [o["id"] for o in old["obligations"]], root, lean)
        verdicts = lambda row: sorted((o["id"], o["verdict"]) for o in row["obligations"])
        wrong += [f"{old['kind']} {path}: {what} differs" for what, same in (
            ("source", old["source"] == new["source"]), ("artifact", old["artifact"] == new["artifact"]),
            ("assumptions", old["assumptions"] == new["assumptions"]), ("obligations", verdicts(old) == verdicts(new))) if not same]
    return wrong


def show(data) -> str:
    out = [data["subject"]]
    for row in data["rows"]:
        good = sum(o["verdict"] == "proved" for o in row["obligations"])
        out += [f"\n{row['kind'].upper()}: {good} of {len(row['obligations'])} proved, {row['source']['path']}", f"  About {row['scope']}."]
        out += [f"  {o['verdict']:<10} {o['id']}" + (f"  ({o['reason']})" if o["reason"] else "") for o in row["obligations"]]
    return "\n".join(out + ["\nThere is no overall verdict. This is not an audit."])


DEMO = ("A spending limit for an AI agent", "examples/evidence-set/AgentBudget.lean",
        ("spent_never_passes_the_limit", "a_refused_call_changes_nothing"), "examples/programs/agent_budget.crust")


def demo():
    subject, model, theorems, program = DEMO
    return {"schema": SCHEMA, "subject": subject, "rows": [executable_row(program), model_row(model, theorems)]}


CLEAN_ROOM_SCHEMA = "crust/clean-room-certificate/draft-1"
CLEAN_ROOM_PRESET = "clean-room"
CLEAN_ROOM_PIN = {
    "repository": "https://github.com/Solizardking/clawd-clean-room",
    "commit": "79debaaaef8d2e4feb952385dcc9650aa77c294b",
    "tree": "cee88676c765b79a7c9dacb893792bbdfd6802cf",
    "pull_request": "https://github.com/Solizardking/clawd-clean-room/pull/1",
}
CLEAN_ROOM_FIELDS = {"schema", "subject", "preset", "pin", "evidence", "artifact", "not_modelled", "cu_compare"}
ARTIFACT_FIELDS = {"elf", "abi", "abi_file", "receipt", "vectors", "replay", "symbolic", "spec", "spec_file", "opcode",
                   "timeout_ms", "reference_elf", "lean", "theorems", "axioms_text", "axioms_report"}
_AXIOM_DEPENDS = re.compile(
    r"^'?([A-Za-z_][\w.]*)'? depends on axioms: \[([^\]]*)\]\s*$")
_AXIOM_NONE = re.compile(
    r"^'?([A-Za-z_][\w.]*)'? does not depend on any axioms\s*$")
_COMMIT = re.compile(r"[0-9a-f]{40}")


def parse_print_axioms(text: str) -> dict:
    """Parse Lean `#print axioms` lines. Unknown lines are ignored; a repeated name is refused."""
    found = {}
    for raw in text.splitlines():
        line = raw.strip()
        match = _AXIOM_DEPENDS.fullmatch(line)
        if match:
            name, body = match.group(1), match.group(2).strip()
            axioms = [part.strip() for part in body.split(",") if part.strip()] if body else []
        else:
            match = _AXIOM_NONE.fullmatch(line)
            if not match:
                continue
            name, axioms = match.group(1), []
        if name in found:
            raise ValueError(f"axiom report names {name} twice")
        found[name] = axioms
    return found


def _rel(path, root):
    path = Path(path)
    root = Path(root).resolve()
    resolved = path if path.is_absolute() else (root / path)
    resolved = resolved.resolve()
    try:
        rel = resolved.relative_to(root).as_posix()
    except ValueError:
        raise ValueError(f"path is outside the certificate root: {path}") from None
    if not _PATH.fullmatch(rel):
        raise ValueError(f"path is not a relative pin: {rel}")
    return rel, resolved


def file_pin(path, root=ROOT):
    rel, resolved = _rel(path, root)
    raw = resolved.read_bytes()
    return {"path": rel, "sha256": hashlib.sha256(raw).hexdigest()}, raw


def _optional_pin(path, root):
    if path is None:
        return None
    pin, _ = file_pin(path, root)
    return pin


def _standard_axioms():
    from prover.lean_audit import STANDARD_AXIOMS
    return STANDARD_AXIOMS


def _obligation(oid, verdict, reason=None):
    return {"id": oid, "verdict": verdict, "reason": None if verdict == "proved" else _short(reason or verdict)}


def artifact_obligations(receipt) -> list:
    """Map a verify-artifact receipt onto evidence-set verdicts. Unknown is never a pass."""
    if not isinstance(receipt, dict) or receipt.get("schema") != "crust/verify-artifact/v1":
        raise ValueError("artifact receipt must be crust/verify-artifact/v1")
    replay = receipt.get("replay") or {}
    symbolic = receipt.get("symbolic") or {}
    replay_status = replay.get("status")
    symbolic_status = symbolic.get("status")
    rows = []
    if replay_status == "passed":
        rows.append(_obligation("artifact.replay", "proved"))
    elif replay_status == "failed":
        rows.append(_obligation("artifact.replay", "refuted", replay.get("reason") or "replay failed"))
    elif replay_status == "skipped":
        rows.append(_obligation("artifact.replay", "not_run", replay.get("reason") or "replay disabled"))
    else:
        rows.append(_obligation("artifact.replay", "unresolved",
                                replay.get("reason") or f"replay is {replay_status}"))
    if symbolic_status == "proved":
        rows.append(_obligation("artifact.symbolic", "proved"))
    elif symbolic_status == "counterexample":
        rows.append(_obligation("artifact.symbolic", "refuted",
                                symbolic.get("reason") or "counterexample"))
    elif symbolic_status == "unknown" and (symbolic.get("reason") or "").startswith("symbolic verification disabled"):
        rows.append(_obligation("artifact.symbolic", "not_run", symbolic.get("reason")))
    else:
        rows.append(_obligation("artifact.symbolic", "unresolved",
                                symbolic.get("reason") or f"symbolic verification is {symbolic_status}"))
    digest = receipt.get("elf_sha256")
    if isinstance(digest, str) and _SHA.fullmatch(digest):
        rows.append(_obligation("artifact.elf_sha256", "proved"))
    else:
        rows.append(_obligation("artifact.elf_sha256", "unresolved", "receipt has no elf sha256"))
    return rows


def _axioms_for(axioms, name):
    if name in axioms:
        return axioms[name]
    matches = [key for key in axioms if key.endswith("." + name)]
    if len(matches) == 1:
        return axioms[matches[0]]
    return None


def lean_obligations(axioms: dict, theorems) -> list:
    standard = _standard_axioms()
    rows = []
    for name in theorems:
        found = _axioms_for(axioms, name)
        if found is None:
            rows.append(_obligation(name, "unresolved", "no #print axioms report"))
            continue
        extra = sorted(set(found) - set(standard))
        if extra:
            verdict = "refuted" if "sorryAx" in extra else "unresolved"
            rows.append(_obligation(name, verdict, "rests on " + ", ".join(extra)))
        else:
            rows.append(_obligation(name, "proved"))
    return rows


def gate_obligation(report, lean_path) -> dict:
    files = report.get("files") if isinstance(report, dict) else None
    if not isinstance(files, list):
        return _obligation("axioms-gate", "unresolved", "axiom-gate report has no files")
    match = next((row for row in files if isinstance(row, dict) and row.get("file") == lean_path), None)
    if match is None and len(files) == 1 and isinstance(files[0], dict):
        match = files[0]
    if match is None:
        return _obligation("axioms-gate", "unresolved", "axiom-gate report does not name this Lean file")
    if match.get("sorryAx"):
        return _obligation("axioms-gate", "refuted", "sorryAx is present")
    if match.get("ok") is True:
        return _obligation("axioms-gate", "proved")
    return _obligation("axioms-gate", "unresolved", "axiom-gate did not pass")


def executable_artifact_row(elf_pin, receipt, extra_assumptions=()):
    from verify.artifact import SCOPE
    assumptions = [
        "About these compiled bytes and the declared ABI, from a crust/verify-artifact/v1 receipt.",
        *[f"Not modelled: {gap}." for gap in SCOPE["not_modelled"]],
        *extra_assumptions,
    ]
    return {
        "kind": "executable",
        "scope": KINDS["executable"],
        "tool": {"verify-artifact": receipt.get("schema", "crust/verify-artifact/v1")},
        "source": elf_pin,
        "artifact": {"bytes": receipt["elf_bytes"], "sha256": receipt["elf_sha256"]},
        "obligations": artifact_obligations(receipt),
        "assumptions": assumptions,
    }


def model_axioms_row(source_pin, obligations, tool):
    return {
        "kind": "model",
        "scope": KINDS["model"],
        "tool": tool,
        "source": source_pin,
        "artifact": None,
        "obligations": obligations,
        "assumptions": [
            "Whether the model matches the program is for a person to judge.",
            "Trusts the Lean kernel and its three standard axioms.",
            "A #print axioms log is evidence only after check re-reads the pinned Lean source or re-parses the pinned log.",
        ],
    }


def _load_json(raw, what):
    def once(pairs):
        if len({k for k, _ in pairs}) != len(pairs):
            raise ValueError(f"{what}: a key is there twice")
        return dict(pairs)
    try:
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=once)
    except (UnicodeDecodeError, RecursionError, json.JSONDecodeError) as exc:
        raise ValueError(f"{what}: not readable: {type(exc).__name__}") from None
    if not isinstance(data, dict):
        raise ValueError(f"{what}: expected an object")
    return data


def _pin_ok(value):
    return value is None or _file(value)


def clean_room_problems(data) -> list:
    if not isinstance(data, dict) or set(data) != CLEAN_ROOM_FIELDS:
        return ["a clean-room certificate has exactly: " + ", ".join(sorted(CLEAN_ROOM_FIELDS))]
    out = [] if data["schema"] == CLEAN_ROOM_SCHEMA else [f"schema: expected {CLEAN_ROOM_SCHEMA}"]
    out += [] if data["preset"] == CLEAN_ROOM_PRESET else ["preset: expected clean-room"]
    out += [] if _text(data["subject"]) else ["subject: expected a short text"]
    pin = data["pin"]
    if not (isinstance(pin, dict) and set(pin) == set(CLEAN_ROOM_PIN)
            and pin.get("repository") == CLEAN_ROOM_PIN["repository"]
            and isinstance(pin.get("commit"), str) and _COMMIT.fullmatch(pin["commit"])
            and isinstance(pin.get("tree"), str) and _COMMIT.fullmatch(pin["tree"])
            and pin.get("pull_request") == CLEAN_ROOM_PIN["pull_request"]):
        out.append("pin: expected the clawd-clean-room repository, a 40-hex commit and tree, and pull/1")
    elif pin["commit"] != CLEAN_ROOM_PIN["commit"] or pin["tree"] != CLEAN_ROOM_PIN["tree"]:
        out.append("pin: commit and tree must be the merged clawd-clean-room#1 revision")
    from verify.artifact import SCOPE
    if data["not_modelled"] != list(SCOPE["not_modelled"]):
        out.append("not_modelled: must match verify.artifact.SCOPE exactly")
    evidence = data["evidence"]
    out += [f"evidence: {item}" for item in problems(evidence)]
    artifact = data["artifact"]
    if not isinstance(artifact, dict) or set(artifact) != ARTIFACT_FIELDS:
        out.append("artifact: unexpected fields")
        return out
    if not _file(artifact["elf"]) or not _file(artifact["receipt"]):
        out.append("artifact: elf and receipt need a relative path and a sha256")
    if not _text(artifact["abi"]):
        out.append("artifact.abi: expected a profile name or layout path")
    for key in ("abi_file", "spec_file"):
        if not _pin_ok(artifact[key]):
            out.append(f"artifact.{key}: expected null or a file pin")
    for key in ("vectors", "reference_elf", "lean", "axioms_text", "axioms_report"):
        if not _pin_ok(artifact[key]):
            out.append(f"artifact.{key}: expected null or a file pin")
    if type(artifact["replay"]) is not bool or type(artifact["symbolic"]) is not bool:
        out.append("artifact.replay and artifact.symbolic must be booleans")
    if artifact["spec"] is not None and not _text(artifact["spec"]):
        out.append("artifact.spec: expected null or a short text")
    if artifact["opcode"] is not None and type(artifact["opcode"]) is not int:
        out.append("artifact.opcode: expected null or an integer")
    if type(artifact["timeout_ms"]) is not int or artifact["timeout_ms"] <= 0:
        out.append("artifact.timeout_ms: expected a positive integer")
    theorems = artifact["theorems"]
    if not isinstance(theorems, list) or not all(_text(name) for name in theorems):
        out.append("artifact.theorems: expected a list of names")
    if artifact["lean"] is None and (theorems or artifact["axioms_text"] or artifact["axioms_report"]):
        out.append("artifact.lean: required when theorems or axiom outputs are pinned")
    if artifact["lean"] is not None and not theorems:
        out.append("artifact.theorems: expected at least one name when a Lean file is pinned")
    compare = data["cu_compare"]
    if artifact["reference_elf"] is None:
        if compare is not None:
            out.append("cu_compare: must be null when no reference ELF is pinned")
    elif not _file(compare):
        out.append("cu_compare: a paired run needs a crust/cu-report-compare/v1 file pin")
    return out


def canonical_clean_room(data) -> bytes:
    wrong = clean_room_problems(data)
    if wrong:
        raise ValueError("; ".join(wrong))
    evidence = json.loads(canonical(data["evidence"]))
    return (json.dumps({**data, "evidence": evidence}, sort_keys=True, ensure_ascii=True, indent=1) + "\n").encode()


def load_clean_room(raw: bytes):
    data = _load_json(raw, "clean-room certificate")
    if canonical_clean_room(data) != raw:
        raise ValueError("not in canonical form")
    return data


def _read_receipt(path, root):
    pin, raw = file_pin(path, root)
    receipt = _load_json(raw, "artifact receipt")
    if receipt.get("schema") != "crust/verify-artifact/v1":
        raise ValueError("artifact receipt must be crust/verify-artifact/v1")
    return pin, receipt


def emit_cu_compare(left_elf, right_elf, out_path, root=ROOT):
    from verify.cu_report import analyze_elf, compare_reports, dumps
    left_pin, left_raw = file_pin(left_elf, root)
    right_pin, right_raw = file_pin(right_elf, root)
    report = compare_reports(
        analyze_elf(left_raw, path=left_pin["path"]),
        analyze_elf(right_raw, path=right_pin["path"]),
    )
    dest = Path(out_path) if Path(out_path).is_absolute() else Path(root, out_path)
    dest.write_text(dumps(report), encoding="utf-8")
    pin, _ = file_pin(dest, root)
    return pin, report


def check_cu_compare(compare_pin, left_elf, right_elf, root=ROOT) -> list:
    from verify.cu_report import analyze_elf, compare_reports, dumps
    wrong = []
    pin, raw = file_pin(compare_pin["path"], root)
    if pin != compare_pin:
        wrong.append("cu_compare hash differs")
    saved = _load_json(raw, "cu compare")
    if saved.get("schema") != "crust/cu-report-compare/v1":
        return wrong + ["cu_compare schema is not crust/cu-report-compare/v1"]
    left_pin, left_raw = file_pin(left_elf, root)
    right_pin, right_raw = file_pin(right_elf, root)
    # `cu-report --asm` adds a decoded disassembly to each side. Regenerate it
    # for a side that saved one, so an unchanged --asm receipt still re-checks
    # and an edited listing is still caught.
    def saved_asm(side):
        return isinstance(saved.get(side), dict) and "asm" in saved[side]
    fresh = compare_reports(
        analyze_elf(left_raw, path=saved.get("left", {}).get("path") or left_pin["path"],
                    include_asm=saved_asm("left")),
        analyze_elf(right_raw, path=saved.get("right", {}).get("path") or right_pin["path"],
                    include_asm=saved_asm("right")),
    )
    if saved.get("left", {}).get("sha256") != left_pin["sha256"] or saved.get("right", {}).get("sha256") != right_pin["sha256"]:
        wrong.append("cu_compare ELF hashes differ")
    # Compare the complete regenerated report. Only each side's recorded path
    # is presentation (it names where the ELF was read), so it is normalized
    # away; every per-side field, including the CU bounds, must match the fresh
    # report even when the saved delta is unchanged.
    def substantive(report):
        out = {}
        for key, value in report.items():
            if key in ("left", "right") and isinstance(value, dict):
                value = {k: v for k, v in value.items() if k != "path"}
            out[key] = value
        return out
    if substantive(saved) != substantive(fresh):
        wrong.append("cu_compare differs from a fresh crust/cu-report-compare/v1 receipt")
        for side in ("left", "right"):
            saved_side = saved.get(side) if isinstance(saved.get(side), dict) else {}
            fresh_side = fresh.get(side) if isinstance(fresh.get(side), dict) else {}
            for key in sorted((set(saved_side) | set(fresh_side)) - {"path"}):
                if saved_side.get(key) != fresh_side.get(key):
                    wrong.append(f"cu_compare {side}.{key} differs")
        if saved.get("delta") != fresh.get("delta"):
            wrong.append("cu_compare delta differs")
    return wrong


def _profile_input(value, root):
    """Resolve a file-backed ABI or specification against the certificate root.

    Built-in profile names stay names. A relative path is read under the root
    when the file is there, so generation and re-check agree even when the
    working directory is not the root. Anything else is passed through unchanged.
    """
    if not isinstance(value, str) or not value:
        return value
    from verify.abi import BUILTIN_LAYOUTS
    from verify.profiles import BUILTIN_SPECS
    if value in set(BUILTIN_LAYOUTS) | set(BUILTIN_SPECS) | {"finance", "finance-full"}:
        return value
    path = Path(value)
    if path.is_absolute():
        return value
    candidate = Path(root) / path
    if candidate.is_file():
        return str(candidate.resolve())
    return value


def _profile_file_pin(value, root):
    """Pin the bytes of a file-backed ABI or specification, or None for a built-in name.

    The artifact receipt records only the specification's name and results, so a
    custom specification (or one embedded in a custom ABI JSON file) can change
    while the receipt stays the same. The pin makes that drift visible.
    """
    if not isinstance(value, str) or not value:
        return None
    from verify.abi import BUILTIN_LAYOUTS
    from verify.profiles import BUILTIN_SPECS
    if value in set(BUILTIN_LAYOUTS) | set(BUILTIN_SPECS) | {"finance", "finance-full"}:
        return None
    path = Path(_profile_input(value, root))
    if not path.is_absolute():
        path = Path(root) / path
    if not path.is_file():
        return None
    pin, _ = file_pin(path, root)
    return pin


def export_clean_room(subject, elf, abi, root=ROOT, receipt=None, vectors=None, lean=None,
                      theorems=(), axioms_text=None, axioms_report=None, reference_elf=None,
                      cu_compare=None, replay=True, symbolic=True, spec=None, opcode=None,
                      timeout_ms=60_000, write_receipt=None, write_compare=None):
    """Build a Clean Room certificate from artifact and Lean inputs. Does not invent a proof."""
    from verify.artifact import SCOPE, receipt_bytes, verify_artifact

    elf_pin, elf_raw = file_pin(elf, root)
    vectors_pin = _optional_pin(vectors, root)
    if receipt is None:
        built = verify_artifact(
            Path(root, elf_pin["path"]), abi=_profile_input(abi, root), spec=_profile_input(spec, root), vectors=None if vectors is None else Path(root, vectors_pin["path"]),
            opcode=opcode, timeout_ms=timeout_ms, replay=replay, symbolic=symbolic)
        receipt_path = write_receipt or (Path(elf_pin["path"]).with_suffix(".receipt.json").as_posix())
        dest = Path(receipt_path) if Path(receipt_path).is_absolute() else Path(root, receipt_path)
        dest.write_bytes(receipt_bytes(built))
        receipt_pin, receipt_obj = _read_receipt(dest, root)
    else:
        receipt_pin, receipt_obj = _read_receipt(receipt, root)
        if receipt_obj.get("elf_sha256") != elf_pin["sha256"] or receipt_obj.get("elf_bytes") != len(elf_raw):
            raise ValueError("artifact receipt does not match the ELF")
        if receipt_obj.get("scope", {}).get("not_modelled") != list(SCOPE["not_modelled"]):
            raise ValueError("artifact receipt not_modelled list drifted from verify.artifact.SCOPE")
        receipt_replay = (receipt_obj.get("replay") or {}).get("status") != "skipped"
        symbolic_reason = ((receipt_obj.get("symbolic") or {}).get("reason") or "")
        receipt_symbolic = not (
            (receipt_obj.get("symbolic") or {}).get("status") == "unknown"
            and symbolic_reason.startswith("symbolic verification disabled"))
        if bool(replay) != receipt_replay or bool(symbolic) != receipt_symbolic:
            raise ValueError("artifact receipt flags do not match --no-replay/--no-symbolic")

    rows = [executable_artifact_row(elf_pin, receipt_obj)]
    lean_pin = axioms_text_pin = axioms_report_pin = None
    theorem_names = list(theorems)
    if lean is not None:
        lean_pin, _ = file_pin(lean, root)
        if axioms_text is not None:
            axioms_text_pin, text_raw = file_pin(axioms_text, root)
            parsed = parse_print_axioms(text_raw.decode("utf-8"))
            if not theorem_names:
                theorem_names = list(parsed)
            obligations = lean_obligations(parsed, theorem_names)
            tool = {"lean-axioms": "#print axioms"}
        elif axioms_report is not None:
            axioms_report_pin, report_raw = file_pin(axioms_report, root)
            report = _load_json(report_raw, "axiom-gate report")
            if not theorem_names:
                raise ValueError("axiom-gate export needs --theorems")
            from prover.engine import find_lean
            if find_lean():
                obligations = list(model_row(lean_pin["path"], theorem_names, root)["obligations"])
            else:
                obligations = [_obligation(name, "unresolved", "axiom-gate report is file-level; re-check with Lean or pin #print axioms")
                               for name in theorem_names]
            obligations.append(gate_obligation(report, lean_pin["path"]))
            tool = {"lean-axioms-gate": "tools/lean_axioms_gate.py"}
        else:
            if not theorem_names:
                raise ValueError("a Lean model row needs theorem names")
            row = model_row(lean_pin["path"], theorem_names, root)
            rows.append(row)
            lean_pin = row["source"]
            obligations = None
            tool = None
        if obligations is not None:
            rows.append(model_axioms_row(lean_pin, obligations, tool))
    elif theorem_names or axioms_text or axioms_report:
        raise ValueError("Lean outputs need --lean")

    reference_pin = _optional_pin(reference_elf, root)
    compare_pin = None
    if reference_elf is not None:
        compare_path = cu_compare or write_compare
        if compare_path is None:
            raise ValueError("a paired run needs --cu-compare or a path to write")
        if cu_compare is None or not (Path(root, compare_path) if not Path(compare_path).is_absolute() else Path(compare_path)).is_file():
            compare_pin, _ = emit_cu_compare(elf, reference_elf, compare_path, root)
        else:
            compare_pin, _ = file_pin(compare_path, root)
            drifted = check_cu_compare(compare_pin, elf, reference_elf, root)
            if drifted:
                raise ValueError("; ".join(drifted))
    elif cu_compare is not None:
        raise ValueError("cu-compare needs --reference-elf")

    evidence = {"schema": SCHEMA, "subject": subject, "rows": rows}
    certificate = {
        "schema": CLEAN_ROOM_SCHEMA,
        "subject": subject,
        "preset": CLEAN_ROOM_PRESET,
        "pin": dict(CLEAN_ROOM_PIN),
        "evidence": json.loads(canonical(evidence)),
        "artifact": {
            "elf": elf_pin,
            "abi": abi,
            "abi_file": _profile_file_pin(abi, root),
            "receipt": receipt_pin,
            "vectors": vectors_pin,
            "replay": bool(replay),
            "symbolic": bool(symbolic),
            "spec": spec,
            "spec_file": _profile_file_pin(spec, root),
            "opcode": opcode,
            "timeout_ms": timeout_ms,
            "reference_elf": reference_pin,
            "lean": lean_pin,
            "theorems": theorem_names,
            "axioms_text": axioms_text_pin,
            "axioms_report": axioms_report_pin,
        },
        "not_modelled": list(SCOPE["not_modelled"]),
        "cu_compare": compare_pin,
    }
    return json.loads(canonical_clean_room(certificate))


def again_clean_room(data, root=ROOT, lean=None) -> list:
    """Re-hash pins and rebuild the certificate contents. Nothing in the file is trusted."""
    from verify.artifact import SCOPE, receipt_bytes, verify_artifact

    wrong = []
    artifact = data["artifact"]
    for label, value in (("abi_file", artifact["abi"]), ("spec_file", artifact["spec"])):
        try:
            fresh = _profile_file_pin(value, root)
        except (OSError, ValueError) as exc:
            wrong.append(f"{label}: {exc}")
            continue
        if fresh != artifact[label]:
            wrong.append(f"{label} hash differs" if fresh is not None and artifact[label] is not None
                         else f"{label} differs")
    for label, pin in (("elf", artifact["elf"]), ("receipt", artifact["receipt"]),
                       ("vectors", artifact["vectors"]), ("reference_elf", artifact["reference_elf"]),
                       ("lean", artifact["lean"]), ("axioms_text", artifact["axioms_text"]),
                       ("axioms_report", artifact["axioms_report"]), ("cu_compare", data["cu_compare"])):
        if pin is None:
            continue
        try:
            fresh, _ = file_pin(pin["path"], root)
        except (OSError, ValueError) as exc:
            wrong.append(f"{label}: {exc}")
            continue
        if fresh != pin:
            wrong.append(f"{label} hash differs")
    if data["not_modelled"] != list(SCOPE["not_modelled"]):
        wrong.append("not_modelled differs from verify.artifact.SCOPE")

    elf_path = Path(root, artifact["elf"]["path"])
    vectors = None if artifact["vectors"] is None else Path(root, artifact["vectors"]["path"])
    try:
        fresh_receipt = verify_artifact(
            elf_path, abi=_profile_input(artifact["abi"], root), spec=_profile_input(artifact["spec"], root),
            vectors=vectors,
            opcode=artifact["opcode"], timeout_ms=artifact["timeout_ms"],
            replay=artifact["replay"], symbolic=artifact["symbolic"])
    except Exception as exc:
        return wrong + [f"artifact re-check failed: {exc}"]
    saved = _load_json(Path(root, artifact["receipt"]["path"]).read_bytes(), "artifact receipt")
    if receipt_bytes(fresh_receipt) != receipt_bytes(saved):
        for key in ("elf_sha256", "elf_bytes", "schema", "specification"):
            if fresh_receipt.get(key) != saved.get(key):
                wrong.append(f"artifact receipt {key} differs")
        if (fresh_receipt.get("replay") or {}).get("status") != (saved.get("replay") or {}).get("status"):
            wrong.append("artifact receipt replay differs")
        if (fresh_receipt.get("symbolic") or {}).get("status") != (saved.get("symbolic") or {}).get("status"):
            wrong.append("artifact receipt symbolic differs")
        if not any(item.startswith("artifact receipt") for item in wrong):
            wrong.append("artifact receipt differs")

    rebuilt_rows = [executable_artifact_row(artifact["elf"], fresh_receipt)]
    if artifact["lean"] is not None:
        if artifact["axioms_text"] is not None:
            parsed = parse_print_axioms(Path(root, artifact["axioms_text"]["path"]).read_text(encoding="utf-8"))
            rebuilt_rows.append(model_axioms_row(
                artifact["lean"], lean_obligations(parsed, artifact["theorems"]), {"lean-axioms": "#print axioms"}))
            from prover.engine import find_lean
            if lean is not False and (lean or find_lean()):
                parsed = parse_print_axioms(Path(root, artifact["axioms_text"]["path"]).read_text(encoding="utf-8"))
                audit_names = []
                for name in artifact["theorems"]:
                    if name in parsed:
                        audit_names.append(name)
                        continue
                    matches = [key for key in parsed if key.endswith("." + name)]
                    audit_names.append(matches[0] if len(matches) == 1 else name)
                audited = model_row(artifact["lean"]["path"], audit_names, root, lean)
                # Match each audited verdict to its own theorem. Sorting the
                # verdict strings alone would accept swapped per-theorem results.
                audited_by_id = {o["id"]: o["verdict"] for o in audited["obligations"]}
                logged_by_id = {o["id"]: o["verdict"] for o in rebuilt_rows[-1]["obligations"]}
                mismatched = [name for name, audit_name in zip(artifact["theorems"], audit_names)
                              if logged_by_id.get(name) != audited_by_id.get(audit_name)]
                if mismatched or len(audited["obligations"]) != len(audit_names):
                    wrong.append("Lean kernel audit differs from the pinned #print axioms log"
                                 + (" for " + ", ".join(mismatched) if mismatched else ""))
        elif artifact["axioms_report"] is not None:
            report = _load_json(Path(root, artifact["axioms_report"]["path"]).read_bytes(), "axiom-gate report")
            from prover.engine import find_lean
            if lean is not False and (lean or find_lean()):
                obligations = list(model_row(artifact["lean"]["path"], artifact["theorems"], root, lean)["obligations"])
            else:
                obligations = [_obligation(name, "unresolved", "axiom-gate report is file-level; re-check with Lean or pin #print axioms")
                               for name in artifact["theorems"]]
            obligations.append(gate_obligation(report, artifact["lean"]["path"]))
            rebuilt_rows.append(model_axioms_row(
                artifact["lean"], obligations, {"lean-axioms-gate": "tools/lean_axioms_gate.py"}))
        else:
            rebuilt_rows.append(model_row(artifact["lean"]["path"], artifact["theorems"], root, lean))

    if artifact["reference_elf"] is not None:
        wrong += check_cu_compare(data["cu_compare"], artifact["elf"]["path"], artifact["reference_elf"]["path"], root)

    old_rows = {(row["kind"], row["source"]["path"]): row for row in data["evidence"]["rows"]}
    new_rows = {(row["kind"], row["source"]["path"]): row for row in rebuilt_rows}
    if set(old_rows) != set(new_rows):
        wrong.append("evidence rows differ")
    for key, old in old_rows.items():
        new = new_rows.get(key)
        if new is None:
            continue
        verdicts = lambda row: sorted((o["id"], o["verdict"]) for o in row["obligations"])
        wrong += [f"{old['kind']} {old['source']['path']}: {what} differs" for what, same in (
            ("source", old["source"] == new["source"]), ("artifact", old["artifact"] == new["artifact"]),
            ("assumptions", old["assumptions"] == new["assumptions"]),
            ("obligations", verdicts(old) == verdicts(new))) if not same]
    return wrong


def show_clean_room(data) -> str:
    lines = [show(data["evidence"]), "",
             f"Clean Room pin {data['pin']['commit'][:12]} ({data['pin']['repository']})",
             "not_modelled:"]
    lines += [f"  - {gap}" for gap in data["not_modelled"]]
    if data["cu_compare"] is not None:
        lines.append(f"cu_compare {data['cu_compare']['path']} {data['cu_compare']['sha256']}")
    return "\n".join(lines)


def load_any(raw: bytes):
    data = _load_json(raw, "evidence")
    schema = data.get("schema")
    if schema == CLEAN_ROOM_SCHEMA:
        return load_clean_room(raw)
    if schema == SCHEMA:
        return load(raw)
    raise ValueError(f"schema: expected {SCHEMA} or {CLEAN_ROOM_SCHEMA}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="verify.evidence_set", description="Make, or check, a set of evidence about one toy program.")
    ap.add_argument("action", choices=("make", "check"))
    ap.add_argument("file", type=Path)
    ap.add_argument("--preset", choices=(CLEAN_ROOM_PRESET,))
    ap.add_argument("--subject")
    ap.add_argument("--elf", type=Path)
    ap.add_argument("--abi")
    ap.add_argument("--receipt", type=Path)
    ap.add_argument("--vectors", type=Path)
    ap.add_argument("--lean", type=Path)
    ap.add_argument("--theorems", default="")
    ap.add_argument("--axioms-text", type=Path)
    ap.add_argument("--axioms-report", type=Path)
    ap.add_argument("--reference-elf", type=Path)
    ap.add_argument("--cu-compare", type=Path)
    ap.add_argument("--spec")
    ap.add_argument("--opcode", type=int)
    ap.add_argument("--timeout-ms", type=int, default=60_000)
    ap.add_argument("--no-replay", action="store_true")
    ap.add_argument("--no-symbolic", action="store_true")
    ap.add_argument("--root", type=Path, default=ROOT)
    a = ap.parse_args(argv)
    try:
        if a.action == "make" and a.preset == CLEAN_ROOM_PRESET:
            if not a.elf or not a.abi:
                raise ValueError("clean-room make needs --elf and --abi")
            theorems = tuple(name for name in a.theorems.split(",") if name)
            data = export_clean_room(
                a.subject or a.file.stem, a.elf, a.abi, root=a.root, receipt=a.receipt, vectors=a.vectors,
                lean=a.lean, theorems=theorems, axioms_text=a.axioms_text, axioms_report=a.axioms_report,
                reference_elf=a.reference_elf, cu_compare=a.cu_compare, replay=not a.no_replay,
                symbolic=not a.no_symbolic, spec=a.spec, opcode=a.opcode, timeout_ms=a.timeout_ms,
                write_receipt=None if a.receipt else a.file.with_suffix(".receipt.json"),
                write_compare=None if a.cu_compare else (a.file.with_suffix(".cu-compare.json") if a.reference_elf else None))
            a.file.write_bytes(canonical_clean_room(data))
            print(show_clean_room(data))
            return 0
        if a.action == "make":
            data = demo()
            a.file.write_bytes(canonical(data))
        else:
            raw = a.file.read_bytes()
            data = load_any(raw)
            if data.get("schema") == CLEAN_ROOM_SCHEMA:
                print(show_clean_room(data))
                wrong = again_clean_room(data, root=a.root)
                print("\nDone again on this machine: " + ("the same" if not wrong else "DIFFERENT\n  " + "\n  ".join(wrong)))
                failed = wrong or any(o["verdict"] != "proved" for r in data["evidence"]["rows"] for o in r["obligations"])
                return 1 if failed else 0
        print(show(data))
        wrong = again(data) if a.action == "check" else []
    except (OSError, ValueError, RuntimeError, ImportError) as exc:
        print(f"no result: {exc}", file=sys.stderr)
        return 3
    if a.action == "check":
        print("\nDone again on this machine: " + ("the same" if not wrong else "DIFFERENT\n  " + "\n  ".join(wrong)))
    return 1 if wrong or any(o["verdict"] != "proved" for r in data["rows"] for o in r["obligations"]) else 0


if __name__ == "__main__":
    sys.exit(main())
