#!/usr/bin/env python3
"""TEMPLATE — independent offline Lean replay harness (not yet instantiated).

This is the skeleton factored out of the GOV-01 replay in
research/gov-01-lean-replay/ (PR #852). It is NOT a completed replay and
records no results for any slot.

To instantiate for a new slot:
  1. Copy research/replay-template/ to research/<slot>-<topic>/.
  2. Fill in every value in the CONFIG block below (same values as PINS.md).
  3. Adapt BUILD_STEPS, the python_oracle() function (or set USE_ORACLE
     False), and NEGATIVE_CONTROLS to the pinned sources.
  4. Run offline:  python3 replay.py --source-dir /path/to/pinned-checkout
     Exit 0 iff all checks pass; writes results.json and logs/ next to
     this script.

Running this file with any placeholder left in CONFIG exits 2 without
touching the sources — a template must never produce a passing receipt.
Everything is offline and stdlib-only: no network, keys, signing,
transactions, or live accounts are involved.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

# --------------------------------------------------------------------------
# CONFIG — fill in every value; any "<...>" placeholder aborts the run.
# These must match PINS.md and AXIOMS.md in the instantiated directory.
# --------------------------------------------------------------------------
CONFIG = {
    "template": True,  # set False only after the configuration is complete
    "slot": "<SLOT-ID>",                                   # e.g. "GOV-01"
    "issue": "<https://github.com/Solizardking/Crust/issues/NNN>",
    "source_repo": "<https://github.com/owner/repo>",
    "source_pr": None,                                     # int or None
    "pinned_commit": "<FULL_40_CHAR_COMMIT_SHA>",
    "source_subdir": "<path/within/source/repo>",          # "" if repo root
    # Every file the build reads: name -> expected SHA-256 (full hex).
    "expected_sha256": {
        "<File1.lean>": "<SHA256>",
        "<File2.lean>": "<SHA256>",
    },
    # Substring that must appear in `lean --version` output.
    "lean_version_marker": "<version X.Y.Z and exact toolchain commit>",
    "lean_toolchain": "leanprover/lean4:<PINNED_TOOLCHAIN_TAG>",
    "lean_commit_marker": "<FULL_TOOLCHAIN_COMMIT_SHA>",
    # Tokens that must not appear in any pinned source.
    "forbidden_tokens": ["sorry", "admit", "native_decide", "unsafe"],
    # Named theorems and the axioms each is expected to depend on.
    # Allowed axioms are a subset of {"propext", "Quot.sound",
    # "Classical.choice"}; "sorryAx" anywhere is a failure. Namespace prefix
    # used when parsing `#print axioms` output lines, e.g. "CrustGovernance.".
    "axiom_namespace": "<Namespace.>",
    "expected_axioms": {
        "<theorem_name>": ["propext"],
    },
    # Build steps per run, executed in order in a fresh clean directory
    # containing only the pinned files. "log" names the file under logs/;
    # steps whose output carries `#print axioms` / `#eval` lines are parsed
    # from these logs in run 1 (see extract_axioms / extract_eval below).
    "build_steps": [
        {"name": "<module1>", "argv": ["lean", "-o", "<File1>.olean", "<File1.lean>"],
         "env": {}, "log": "<file1>"},
        {"name": "<module2>", "argv": ["lean", "-o", "<File2>.olean", "<File2.lean>"],
         "env": {"LEAN_PATH": "."}, "log": "<file2>"},
    ],
    # Kernel-check step (run after the build steps, both runs).
    "kernel_check": {"argv": ["leanchecker", "<ModuleName>"],
                     "env": {"LEAN_PATH": "."}, "log": "leanchecker"},
    # `#eval` output lines (stripped, in order) expected in run 1's logs,
    # or None if the model has no fixture evaluation.
    "expected_eval_lines": None,                           # e.g. ["162", "14", "true"]
    # Independent oracle cross-check of the fixture results (see
    # python_oracle below). Leave False if the model has no computable
    # fixture domain; the check is then omitted from the receipt entirely.
    "use_oracle": False,
    # Negative controls: deliberate mutations that MUST make the build fail.
    # Each entry rewrites `old` -> `new` in `file` and expects a nonzero
    # exit from `argv`. See TAMPER.md.
    "negative_controls": [
        {"name": "<control_name>", "class": "semantic", "file": "<File1.lean>",
         "old": "<exact source text>", "new": "<mutated source text>",
         "argv": ["lean", "<File1.lean>"], "env": {}},
    ],
}

HERE = Path(__file__).resolve().parent
ALLOWED_AXIOMS = {"propext", "Quot.sound", "Classical.choice"}


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def lean_prefix() -> list:
    """Prefer an explicit elan toolchain pin; fall back to lean on PATH.

    The toolchain name comes from CONFIG and PINS.md. Modeled on GOV-01,
    which preferred elan's leanprover/lean4:v4.36.0.
    """
    elan = shutil.which("elan") or str(Path.home() / ".elan" / "bin" / "elan")
    if Path(elan).exists():
        return [elan, "run", CONFIG["lean_toolchain"]]
    return []


def run(cmd, cwd, env=None):
    e = dict(os.environ)
    if env:
        e.update(env)
    p = subprocess.run(cmd, cwd=cwd, env=e, capture_output=True, text=True)
    return p.returncode, p.stdout + p.stderr


def python_oracle():
    """Independent re-implementation of the model's fixture domain.

    Replace with a from-scratch enumeration of the pinned model's inputs
    (GOV-01 used a Python truth table over all ballot combinations) and
    return a dict of observed facts. Only used when CONFIG["use_oracle"]
    is True. Must NOT import or shell out to the Lean sources.
    """
    raise NotImplementedError("instantiate python_oracle() or set use_oracle False")


def placeholders_left(cfg) -> list:
    """Collect any unfilled "<...>" placeholders in CONFIG."""
    found = []

    def walk(v, path):
        if isinstance(v, str) and re.search(r"<[^<>]+>", v):
            found.append(f"{path} = {v}")
        elif isinstance(v, dict):
            for k, x in v.items():
                walk(k, path + ".<key>")
                walk(x, f"{path}.{k}")
        elif isinstance(v, list):
            for i, x in enumerate(v):
                walk(x, f"{path}[{i}]")

    walk(cfg, "CONFIG")
    return found


def extract_axioms(output: str, cfg) -> dict:
    """Parse `#print axioms` lines, as GOV-01's harness did.

    Lines look like:
        'Namespace.theorem' depends on axioms: [propext, Quot.sound]
    or:
        'Namespace.theorem' does not depend on any axioms
    """
    axioms = {}
    prefix = cfg["axiom_namespace"]
    for line in output.splitlines():
        for thm in cfg["expected_axioms"]:
            if f"'{prefix}{thm}'" in line:
                axioms[thm] = ([] if "does not depend" in line else
                               [a.strip() for a in
                                line.split("[")[1].rstrip("]").split(",")])
    return axioms


def validate_config(cfg):
    errors = placeholders_left(cfg)
    if cfg.get("template") is not False:
        errors.append("CONFIG.template must be explicitly False")
    controls = cfg.get("negative_controls", [])
    if not any(c.get("class") == "semantic" for c in controls):
        errors.append("at least one semantic model control is required")
    if any(c.get("class") not in {"semantic", "expectation"} for c in controls):
        errors.append("source controls must be semantic or expectation")
    if any(not c.get("old") or c.get("old") == c.get("new") for c in controls):
        errors.append("source controls must change a nonempty anchor")
    return errors


def receipt_is_complete(receipt, cfg):
    """Only actual, nonempty all-pass receipts can be accepted."""
    checks = receipt.get("checks")
    required = {"pinned_commit", "source_sha256", "lean_version", "no_forbidden_tokens",
                "leanchecker_run1", "leanchecker_run2", "two_runs_byte_identical_logs",
                "theorem_axioms"}
    required.update(f"lean_{s['name']}_run{n}" for s in cfg["build_steps"] for n in (1, 2))
    required.update(f"negative_control_{c['name']}" for c in cfg["negative_controls"])
    if cfg["expected_eval_lines"] is not None:
        required.add("fixture_eval")
    if cfg["use_oracle"]:
        required.add("python_oracle")
    return (
        receipt.get("template") is False
        and not placeholders_left(receipt)
        and isinstance(checks, dict) and set(checks) == required
        and all(isinstance(c, dict) and c.get("pass") is True for c in checks.values())
        and any(name.startswith("negative_control_") and value.get("class") == "semantic"
                for name, value in checks.items())
        and all(checks[f"negative_control_{c['name']}"].get("class") == c["class"]
                and type(checks[f"negative_control_{c['name']}"].get("exit")) is int
                and checks[f"negative_control_{c['name']}"]["exit"] != 0
                for c in cfg["negative_controls"])
        and receipt.get("verdict") == "pass"
    )


def deterministic_evidence(receipt):
    """Separate explicitly allowlisted run metadata; never filter evidence."""
    return {k: v for k, v in receipt.items() if k not in {"run_utc", "run_metadata"}}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source-dir", required=True,
                    help="checkout of the pinned source repo at the pinned commit")
    args = ap.parse_args()

    cfg = CONFIG
    left = validate_config(cfg)
    if left:
        print("TEMPLATE NOT INSTANTIATED — placeholders remain in CONFIG:")
        for item in left:
            print("  " + item)
        print("Fill in CONFIG (see PINS.md) before running. No checks performed.")
        return 2

    prior_receipt = HERE / "results.json"
    if prior_receipt.exists():
        try:
            prior = json.loads(prior_receipt.read_text())
        except (OSError, ValueError):
            print("Existing results.json is unreadable; preserve it separately before replay.")
            return 2
        if not isinstance(prior, dict) or prior.get("template") is not False or placeholders_left(prior):
            print("Existing results.json is an incomplete or template receipt; preserve it separately.")
            return 2

    src_root = Path(args.source_dir).resolve()
    src = src_root / cfg["source_subdir"] if cfg["source_subdir"] else src_root
    logs = HERE / "logs"
    logs.mkdir(exist_ok=True)
    prefix = lean_prefix()
    results = {
        "template": False,
        "slot": cfg["slot"],
        "issue": cfg["issue"],
        "source_repo": cfg["source_repo"],
        "source_pr": cfg["source_pr"],
        "pinned_commit": cfg["pinned_commit"],
        "run_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "checks": {},
    }
    ok = True

    def check(name, passed, detail):
        nonlocal ok
        results["checks"][name] = {"pass": bool(passed), **detail}
        ok = ok and bool(passed)
        print(f"{'PASS' if passed else 'FAIL'}  {name}: {detail}")

    # Pin + hashes
    head = None
    if (src_root / ".git").exists():
        rc, out = run(["git", "rev-parse", "HEAD"], src_root)
        head = out.strip()
    check("pinned_commit", head in (cfg["pinned_commit"], None),
          {"head": head, "expected": cfg["pinned_commit"]})
    hashes = {n: sha256(src / n) for n in cfg["expected_sha256"]}
    check("source_sha256", hashes == cfg["expected_sha256"],
          {"observed": hashes, "expected": cfg["expected_sha256"]})
    results["source_sha256"] = hashes

    # Tool version
    rc, ver = run(prefix + ["lean", "--version"], HERE)
    (logs / "lean-version.log").write_text(ver)
    results["lean_version"] = ver.strip()
    check("lean_version", rc == 0 and cfg["lean_version_marker"] in ver and cfg["lean_commit_marker"] in ver,
          {"version": ver.strip()})

    # Forbidden tokens in pinned sources
    bad = []
    for n in cfg["expected_sha256"]:
        text = (src / n).read_text()
        for token in cfg["forbidden_tokens"]:
            if token in text:
                bad.append(f"{n}:{token}")
    check("no_forbidden_tokens", not bad, {"found": bad})

    if not ok:
        results["verdict"] = "fail"
        (HERE / "results.json").write_text(json.dumps(results, indent=2) + "\n")
        print("VERDICT: fail (preflight)")
        return 1

    axioms = {}
    with tempfile.TemporaryDirectory() as td:
        run_outputs = {}
        for run_no in (1, 2):
            work = Path(td) / f"run{run_no}"
            work.mkdir()
            for n in cfg["expected_sha256"]:
                shutil.copy(src / n, work / n)
            outputs = {}
            for step in cfg["build_steps"]:
                rc_s, out_s = run(prefix + step["argv"], work, env=step["env"])
                (logs / f"{step['log']}-run{run_no}.log").write_text(out_s)
                outputs[step["log"]] = out_s
                check(f"lean_{step['name']}_run{run_no}", rc_s == 0, {"exit": rc_s})
            kc = cfg["kernel_check"]
            rc_k, out_k = run(prefix + kc["argv"], work, env=kc["env"])
            (logs / f"{kc['log']}-run{run_no}.log").write_text(out_k)
            outputs[kc["log"]] = out_k
            check(f"leanchecker_run{run_no}", rc_k == 0,
                  {"exit": rc_k, "output_bytes": len(out_k)})
            run_outputs[run_no] = outputs
            if run_no == 1:
                combined = "".join(outputs[s["log"]] for s in cfg["build_steps"])
                axioms = extract_axioms(combined, cfg)
                if cfg["expected_eval_lines"] is not None:
                    eval_lines = [l.strip() for l in combined.splitlines()
                                  if l.strip() in cfg["expected_eval_lines"]]
                    check("fixture_eval", eval_lines == cfg["expected_eval_lines"],
                          {"eval": eval_lines})
            else:
                same = all(run_outputs[1][k] == run_outputs[2][k]
                           for k in run_outputs[1])
                check("two_runs_byte_identical_logs", same, {})

        # Negative controls: tampered sources must be rejected.
        for spec in cfg["negative_controls"]:
            work = Path(td) / f"neg-{spec['name']}"
            work.mkdir()
            for n in cfg["expected_sha256"]:
                shutil.copy(src / n, work / n)
            text = (work / spec["file"]).read_text()
            if spec["old"] not in text:
                check(f"negative_control_{spec['name']}", False, {"class": spec["class"], "detail": "anchor absent"})
                continue
            (work / spec["file"]).write_text(text.replace(spec["old"], spec["new"]))
            rc_n, out_n = run(prefix + spec["argv"], work, env=spec["env"])
            (logs / f"negative-{spec['name']}.log").write_text(out_n)
            check(f"negative_control_{spec['name']}", rc_n != 0, {"exit": rc_n, "class": spec["class"]})

    unexpected = {t: sorted(set(a) - ALLOWED_AXIOMS)
                  for t, a in axioms.items() if set(a) - ALLOWED_AXIOMS}
    check("theorem_axioms",
          axioms == cfg["expected_axioms"] and not unexpected,
          {"observed": axioms, "expected": cfg["expected_axioms"],
           "outside_allowed_set": unexpected})
    results["theorems"] = {k: {"axioms": v} for k, v in axioms.items()}

    if cfg["use_oracle"]:
        oracle = python_oracle()
        results["python_oracle"] = oracle
        # Adapt this predicate to the facts python_oracle() returns.
        check("python_oracle", bool(oracle.get("all_agree")), oracle)

    results["verdict"] = "pass" if ok else "fail"
    if results["verdict"] == "pass" and not receipt_is_complete(results, cfg):
        results["verdict"] = "fail"
        ok = False
    (HERE / "results.json").write_text(json.dumps(results, indent=2) + "\n")
    print("VERDICT:", results["verdict"])
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
