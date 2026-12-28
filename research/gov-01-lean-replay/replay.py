#!/usr/bin/env python3
"""GOV-01 (#822) independent offline Lean replay.

Replays the fictional advisory governance model from percolator-crust PR #41,
pinned at b52ebca693586ebba8f1c7ddb6f96cde0b59176f, with Lean 4.36.0.

Usage:
    python3 replay.py --source-dir /path/to/percolator-crust-checkout

The checkout must be at the pinned commit (verified when .git is present).
Everything after that is offline: sources are copied to a temp dir, compiled
twice with Lean, kernel-checked with leanchecker, cross-checked against an
independent Python truth table, and subjected to two tamper negative controls.
Writes results.json and logs/ next to this script. Exit 0 iff all checks pass.
No network, keys, signing, transactions, or live accounts are involved.
"""
import argparse
import hashlib
import itertools
import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

PIN = "b52ebca693586ebba8f1c7ddb6f96cde0b59176f"
EXPECTED_SHA256 = {
    "Governance.lean": "35a0458538a1c00762b6b141ce6e737b3bf3de92da8f49ac9487da9ccd50c764",
    "Review.lean": "5d6650ee97a2a3e54375901dd6d15fe7fd4d38e0ffa8257715c2c10548628f6a",
}
EXPECTED_AXIOMS = {
    "yesCount_bounded": [],
    "ready_requires_endorsement": ["propext"],
    "ready_requires_review_window": ["propext"],
    "withdrawn_not_ready": ["propext"],
    "single_yes_not_endorsed": ["propext", "Quot.sound"],
    "ready_iff_display": ["propext", "Quot.sound"],
}
HERE = Path(__file__).resolve().parent


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def lean_cmd() -> list:
    """Prefer an explicit elan 4.36.0 toolchain; fall back to lean on PATH."""
    elan = shutil.which("elan") or str(Path.home() / ".elan" / "bin" / "elan")
    if Path(elan).exists():
        return [elan, "run", "leanprover/lean4:v4.36.0"]
    return []


def run(cmd, cwd, env=None):
    e = dict(os.environ)
    if env:
        e.update(env)
    p = subprocess.run(cmd, cwd=cwd, env=e, capture_output=True, text=True)
    return p.returncode, p.stdout + p.stderr


def python_oracle():
    votes = ["abstain", "yes", "no"]
    cases = []
    for a, b, c in itertools.product(votes, repeat=3):
        for w in (False, True):
            for now in (9, 10, 11):
                yes = sum(v == "yes" for v in (a, b, c))
                ready = yes >= 2 and 10 <= now and not w
                pairwise = ((a == "yes" and b == "yes") or (a == "yes" and c == "yes")
                            or (b == "yes" and c == "yes"))
                oracle = pairwise and not w and now >= 10
                status = ("withdrawn" if w else
                          "pendingEndorsement" if yes < 2 else
                          "pendingReviewWindow" if now < 10 else
                          "readyForHumanReview")
                cases.append((ready, oracle, status))
    return {
        "cases": len(cases),
        "ready": sum(1 for r, _, _ in cases if r),
        "all_agree": all(r == o and (s == "readyForHumanReview") == o
                         for r, o, s in cases),
        "status_counts": dict(sorted(Counter(s for _, _, s in cases).items())),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source-dir", required=True,
                    help="percolator-crust checkout at the pinned commit")
    args = ap.parse_args()
    src = Path(args.source_dir).resolve() / "research" / "governance-lean"
    logs = HERE / "logs"
    logs.mkdir(exist_ok=True)
    prefix = lean_cmd()
    results = {
        "slot": "GOV-01",
        "issue": "https://github.com/Solizardking/Crust/issues/822",
        "source_repo": "https://github.com/Solizardking/percolator-crust",
        "source_pr": 41,
        "pinned_commit": PIN,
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
    if (Path(args.source_dir) / ".git").exists():
        rc, out = run(["git", "rev-parse", "HEAD"], args.source_dir)
        head = out.strip()
    check("pinned_commit", head in (PIN, None), {"head": head, "expected": PIN})
    hashes = {n: sha256(src / n) for n in EXPECTED_SHA256}
    check("source_sha256", hashes == EXPECTED_SHA256,
          {"observed": hashes, "expected": EXPECTED_SHA256})
    results["source_sha256"] = hashes

    # Tool version
    rc, ver = run(prefix + ["lean", "--version"], HERE)
    (logs / "lean-version.log").write_text(ver)
    results["lean_version"] = ver.strip()
    check("lean_version_4_36_0", rc == 0 and "version 4.36.0" in ver,
          {"version": ver.strip()})

    # No sorry/admit/extra axioms/native_decide in pinned sources
    bad = []
    for n in EXPECTED_SHA256:
        text = (src / n).read_text()
        for token in ("sorry", "admit", "native_decide", "unsafe"):
            if token in text:
                bad.append(f"{n}:{token}")
    check("no_sorry_admit_native_decide_unsafe", not bad, {"found": bad})

    axioms = {}
    with tempfile.TemporaryDirectory() as td:
        for run_no in (1, 2):
            work = Path(td) / f"run{run_no}"
            work.mkdir()
            for n in EXPECTED_SHA256:
                shutil.copy(src / n, work / n)
            rc1, out1 = run(prefix + ["lean", "-o", "Governance.olean",
                                      "Governance.lean"], work)
            rc2, out2 = run(prefix + ["lean", "-o", "Review.olean", "Review.lean"],
                            work, env={"LEAN_PATH": "."})
            rc3, out3 = run(prefix + ["leanchecker", "Review"], work,
                            env={"LEAN_PATH": "."})
            (logs / f"governance-run{run_no}.log").write_text(out1)
            (logs / f"review-run{run_no}.log").write_text(out2)
            (logs / f"leanchecker-run{run_no}.log").write_text(out3)
            check(f"lean_governance_run{run_no}", rc1 == 0, {"exit": rc1})
            check(f"lean_review_run{run_no}", rc2 == 0, {"exit": rc2})
            check(f"leanchecker_run{run_no}", rc3 == 0,
                  {"exit": rc3, "output_bytes": len(out3)})
            if run_no == 1:
                for line in (out1 + out2).splitlines():
                    for thm in EXPECTED_AXIOMS:
                        if f"'CrustGovernance.{thm}'" in line:
                            axioms[thm] = ([] if "does not depend" in line else
                                           [a.strip() for a in
                                            line.split("[")[1].rstrip("]").split(",")])
                eval_lines = [l.strip() for l in out2.splitlines()
                              if l.strip() in ("162", "14", "true")]
                check("fixture_eval_162_14_true",
                      eval_lines == ["162", "14", "true"], {"eval": eval_lines})
            else:
                prev = {k: (logs / f"{k}-run1.log").read_text()
                        for k in ("governance", "review", "leanchecker")}
                same = (prev["governance"] == out1 and prev["review"] == out2
                        and prev["leanchecker"] == out3)
                check("two_runs_byte_identical_logs", same, {})

        # Negative controls: tampered sources must be rejected.
        neg_specs = [
            ("threshold_2_to_3",
             "def endorsed (b : Ballot) : Bool := 2 ≤ yesCount b",
             "def endorsed (b : Ballot) : Bool := 3 ≤ yesCount b"),
            ("example_flipped",
             "example : reviewReady sample 10 = true",
             "example : reviewReady sample 10 = false"),
        ]
        for name, old, new in neg_specs:
            work = Path(td) / f"neg-{name}"
            work.mkdir()
            text = (src / "Governance.lean").read_text()
            assert old in text, name
            (work / "Governance.lean").write_text(text.replace(old, new))
            rc, out = run(prefix + ["lean", "Governance.lean"], work)
            (logs / f"negative-{name}.log").write_text(out)
            check(f"negative_control_{name}", rc != 0, {"exit": rc})

    check("theorem_axioms", axioms == EXPECTED_AXIOMS,
          {"observed": axioms, "expected": EXPECTED_AXIOMS})
    results["theorems"] = {k: {"axioms": v} for k, v in axioms.items()}

    oracle = python_oracle()
    results["python_oracle"] = oracle
    check("python_oracle_162",
          oracle["cases"] == 162 and oracle["ready"] == 14 and oracle["all_agree"],
          oracle)

    results["verdict"] = "pass" if ok else "fail"
    (HERE / "results.json").write_text(json.dumps(results, indent=2) + "\n")
    print("VERDICT:", results["verdict"])
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
