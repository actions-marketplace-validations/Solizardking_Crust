#!/usr/bin/env python3
"""Negative-test harness for proved Crust programs: the good program
must prove, and every deliberately broken variant must be refused.

    python3 tools/negative_tests.py                 # run every case
    python3 tools/negative_tests.py --case rescue-refund
    python3 tools/negative_tests.py --manifest other-cases.json
    python3 tools/negative_tests.py --json-report   # report as JSON
    python3 tools/negative_tests.py --report-file negative-tests-report.json

A proved program on its own shows the prover accepts it. It does not
show the prover would catch the program being wrong. The negative-test
pattern closes that gap: alongside the good program, the author ships
variants that keep the same stated rules but break one mechanism each,
and this harness requires the prover to refuse every variant. A variant
that proves is a failure of the check, not a pass -- it means either
the variant is not actually broken or the rules do not pin the
mechanism the author thinks they pin.

The pattern was first written as a one-off checker for the MB-01
rescue-refund program (docs/rescue-refund-check.py, PR #446). This
harness is that checker generalised: the verdict rules are the same
(see classify()), but the programs under test are declared as data in
tools/negative-tests.json instead of being hard-coded, so the next
program's negative tests are a manifest entry, not another script.

Declaring a case (see docs/negative-tests.md for the full guide):

    {
      "name": "rescue-refund",
      "good": {"path": "examples/programs/rescue_refund.crust"},
      "variants": [
        {"path": "examples/rescue-refund/broken_early_refund.crust",
         "flaw": "refund does not wait for the deadline",
         "first_broken_contains": "clock.now >= old(position.deadline)"}
      ]
    }

The good program's expectation is always "proved" and each variant's
is always "refused"; those are the pattern, not per-case choices, so
the manifest does not carry an expect field -- a case that wants the
opposite is not a negative test. "flaw" is the one mechanism the
variant breaks, in the author's words. "first_broken_contains" is
optional but recommended: when present, the first BROKEN rule the
prover reports for that variant must contain the substring, so a
variant refused for the wrong reason (a typo elsewhere, a different
rule) fails the check instead of passing by accident.

Verdicts come from `crust program <file>`, exactly as the original
checker ran it: exit 0 with a ": PROVED." line and no BROKEN anywhere
is "proved"; a non-zero exit with at least one line starting with
"BROKEN" is "refused" (the broken rules are the prover's reasons);
anything else -- a crash, a compile error, a proved run that also
prints BROKEN -- is "unexpected" and fails the case.

Scope: this harness observes and compares the prover's verdicts. It
adds no evidence of its own and widens no claim: whatever a case's
verdicts mean is whatever `crust program` means for that program
(model/program-level evidence, as the case's own docs label it --
never a bytecode or on-chain claim made by this harness). Each proof
takes roughly 40 seconds, so a five-program case takes about three
minutes. Needs z3-solver (see docs/write-a-program.md):

    python3 -m pip install z3-solver==5.5.0

Exit codes: 0 every declared verdict matched, 1 a verdict mismatch or
a declared file missing, 2 usage or manifest errors. Standard library
only.
"""
import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MANIFEST = Path(__file__).resolve().parent / "negative-tests.json"
MANIFEST_SCHEMA = "crust/negative-tests/v1"
REPORT_SCHEMA = "crust/negative-tests-report/v1"


class ManifestError(Exception):
    """The manifest is not a valid negative-tests declaration."""


def prove(path, out_dir, root=ROOT):
    """Run `crust program` on one file, as docs/rescue-refund-check.py
    did: returns (exit code, stdout + stderr)."""
    run = subprocess.run(
        [sys.executable, str(root / "crust"), "program", str(path),
         "--out-dir", out_dir],
        capture_output=True, text=True, cwd=root)
    return run.returncode, run.stdout + run.stderr


def classify(code, out):
    """The verdict of one `crust program` run, in the original
    checker's terms. Returns (verdict, proved_lines, broken_rules)."""
    proved = [line for line in out.splitlines() if ": PROVED." in line]
    broken = [line.split("BROKEN", 1)[1].strip()
              for line in out.splitlines() if line.startswith("BROKEN")]
    if code == 0 and proved and "BROKEN" not in out:
        return "proved", proved, broken
    if code != 0 and broken:
        return "refused", proved, broken
    return "unexpected", proved, broken


def load_manifest(path):
    """Parse and structurally validate a manifest file. Raises
    ManifestError on anything that is not a well-formed declaration;
    file existence is a run-time check, not a load-time one."""
    try:
        data = json.loads(Path(path).read_text())
    except (OSError, json.JSONDecodeError) as err:
        raise ManifestError(f"cannot read manifest {path}: {err}")
    if not isinstance(data, dict) or data.get("schema") != MANIFEST_SCHEMA:
        raise ManifestError(
            f"{path}: schema must be {MANIFEST_SCHEMA!r}")
    cases = data.get("cases")
    if not isinstance(cases, list) or not cases:
        raise ManifestError(f"{path}: 'cases' must be a non-empty list")
    seen = set()
    for case in cases:
        if not isinstance(case, dict) or not case.get("name"):
            raise ManifestError(f"{path}: every case needs a 'name'")
        name = case["name"]
        if name in seen:
            raise ManifestError(f"{path}: duplicate case name {name!r}")
        seen.add(name)
        good = case.get("good")
        if not isinstance(good, dict) or not good.get("path"):
            raise ManifestError(f"{path}: case {name!r} needs good.path")
        variants = case.get("variants")
        if not isinstance(variants, list) or not variants:
            raise ManifestError(
                f"{path}: case {name!r} needs a non-empty 'variants' list; "
                "a case with no broken variants is not a negative test")
        for variant in variants:
            if not isinstance(variant, dict) or not variant.get("path"):
                raise ManifestError(
                    f"{path}: case {name!r}: every variant needs a 'path'")
            if not variant.get("flaw"):
                raise ManifestError(
                    f"{path}: case {name!r}: variant {variant['path']!r} "
                    "needs a 'flaw' naming the one mechanism it breaks")
    return data


def check_program(entry, role, expect, root, prove_fn, out_dir):
    """Run one declared program and compare its verdict with the
    expectation the pattern fixes for its role."""
    rel = entry["path"]
    path = root / rel
    result = {"role": role, "path": rel, "expect": expect, "ok": False}
    if role == "variant":
        result["flaw"] = entry["flaw"]
    if not path.is_file():
        result["verdict"] = "missing"
        result["detail"] = f"declared file not found: {rel}"
        return result
    code, out = prove_fn(path, out_dir)
    verdict, proved, broken = classify(code, out)
    result["verdict"] = verdict
    result["exit"] = code
    if proved:
        result["proved_line"] = proved[0].strip()
    if broken:
        result["broken_count"] = len(broken)
        result["first_broken"] = broken[0]
    if verdict != expect:
        result["detail"] = (
            f"expected {expect}, got {verdict} (exit {code})")
        result["output"] = out
        return result
    if role == "variant" and entry.get("first_broken_contains"):
        needle = entry["first_broken_contains"]
        if needle not in (broken[0] if broken else ""):
            result["detail"] = (
                f"refused, but the first broken rule does not contain "
                f"{needle!r}: {broken[0] if broken else ''!r}")
            result["output"] = out
            return result
    result["ok"] = True
    return result


def run_manifest(manifest, root=ROOT, prove_fn=None, only=None):
    """Run every case in a loaded manifest (or only the case named
    `only`) and return the report dict. prove_fn is injectable so the
    unit tests can exercise the harness without a prover."""
    if prove_fn is None:
        def prove_fn(path, out_dir):
            return prove(path, out_dir, root)
    cases = manifest["cases"]
    if only is not None:
        cases = [case for case in cases if case["name"] == only]
        if not cases:
            raise ManifestError(f"no case named {only!r} in the manifest")
    report = {"schema": REPORT_SCHEMA, "ok": True, "cases": []}
    with tempfile.TemporaryDirectory() as tmp:
        for case in cases:
            results = [check_program(case["good"], "good", "proved",
                                     root, prove_fn, tmp)]
            for variant in case["variants"]:
                results.append(check_program(variant, "variant", "refused",
                                             root, prove_fn, tmp))
            if not all(result["ok"] for result in results):
                report["ok"] = False
            report["cases"].append({"name": case["name"],
                                    "results": results})
    summary = {"programs": 0, "proved": 0, "refused": 0,
               "unexpected": 0, "missing": 0, "mismatches": 0}
    for case in report["cases"]:
        for result in case["results"]:
            summary["programs"] += 1
            if result["verdict"] in ("proved", "refused",
                                     "unexpected", "missing"):
                summary[result["verdict"]] += 1
            if not result["ok"]:
                summary["mismatches"] += 1
    report["summary"] = summary
    return report


def print_report(report):
    """Human-readable lines, in the original checker's voice."""
    for case in report["cases"]:
        for result in case["results"]:
            label = result["path"]
            if result["ok"] and result["role"] == "good":
                print(f"good {label}: {result.get('proved_line', 'PROVED')}")
            elif result["ok"]:
                print(f"broken {Path(label).name}: refused, "
                      f"{result.get('broken_count', 0)} rule(s) broken, "
                      f"first: {result.get('first_broken', '')}")
            else:
                print(f"FAIL {result['role']} {label}: "
                      f"{result.get('detail', result['verdict'])}")
                if result.get("output"):
                    print(result["output"])
    print("OK" if report["ok"] else "FAILED")


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Negative-test harness: good programs must prove, "
                    "broken variants must be refused.")
    parser.add_argument("--manifest", default=str(DEFAULT_MANIFEST),
                        help="case manifest (default: tools/negative-tests.json)")
    parser.add_argument("--case", default=None,
                        help="run only the named case")
    parser.add_argument("--json-report", action="store_true",
                        help="print the report as JSON instead of text")
    parser.add_argument("--report-file", default=None,
                        help="also write the JSON report to this path")
    args = parser.parse_args(argv)
    try:
        manifest = load_manifest(args.manifest)
        report = run_manifest(manifest, only=args.case)
    except ManifestError as err:
        print(f"error: {err}", file=sys.stderr)
        return 2
    if args.report_file:
        Path(args.report_file).write_text(json.dumps(report, indent=2) + "\n")
    if args.json_report:
        print(json.dumps(report, indent=2))
    else:
        print_report(report)
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
