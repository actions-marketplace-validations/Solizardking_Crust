"""Evidence about one program from more than one tool, in one file, without mixing it up.

    python3 -m verify.evidence_set make examples/evidence-set/agent_budget.json
    python3 -m verify.evidence_set check examples/evidence-set/agent_budget.json

A set holds rows. A `model` row is about a Lean model that a person wrote. An `executable` row is about compiled bytes.
Neither one says anything about the other, so a set has no overall verdict. `make` and `check` need Lean and Z3 on this
machine. They use no network, wallet or key. See docs/evidence-set.md.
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


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="verify.evidence_set", description="Make, or check, a set of evidence about one toy program.")
    ap.add_argument("action", choices=("make", "check"))
    ap.add_argument("file", type=Path)
    a = ap.parse_args(argv)
    try:
        if a.action == "make":
            data = demo()
            a.file.write_bytes(canonical(data))
        else:
            data = load(a.file.read_bytes())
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
