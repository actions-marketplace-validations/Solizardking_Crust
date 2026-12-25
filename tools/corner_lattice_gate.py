#!/usr/bin/env python3
"""CI pinned-receipt gate for the Crust-C corner-lattice differential.

    python3 tools/corner_lattice_gate.py                 # check against the pin
    python3 tools/corner_lattice_gate.py --write         # regenerate the pin
    python3 tools/corner_lattice_gate.py --json-report   # check, report as JSON
    python3 tools/corner_lattice_gate.py --report-file corner-lattice-report.json

The corner-lattice runner (crust_c.corner_lattice, PR #410) widens the
Crust-C backend differential for the two proof profiles -- capped debit
and the constant-product quote -- to the full corner lattice, and counts
the quote cases it excludes from comparison by reason (the fee product
wraps uint64; the denominator is zero). Those counts otherwise live
only in PR bodies and run logs. This gate pins them in
tools/corner-lattice-baseline.json, in the same spirit and format as
the size gate's tools/size-baseline.json: it re-runs the corpus and
fails (exit 1) when any pinned count drifts -- per profile: total
cases, in-domain cases, disagreements per lane, the excluded-wrap
count, the excluded-zero-denominator count, the wrap-crossing tallies,
the negative-control counts, and the corpus/fixture hashes that tie
the pin to the exact corpus definition and fixture sources.

Updating the pin is an explicit act, never a side effect:

    python3 tools/corner_lattice_gate.py --write
    git add tools/corner-lattice-baseline.json && git commit

Scope: the pinned counts are C-model differential testing evidence on
a defined corpus -- testing, not a proof, exactly as the runner's own
receipt states. This gate observes counts only; it says nothing about
inputs outside the lattice. Exit codes: 0 pass, 1 count drift or a
failed corpus run, 2 usage/pin errors. Standard library only; the
corpus runner is imported from the repository root and needs gcc.
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

PIN_SCHEMA = "crust/corner-lattice-baseline/v1"
RUNNER_SCHEMA = "crust/c-corner-lattice/v1"
DEFAULT_PIN = Path(__file__).resolve().parent / "corner-lattice-baseline.json"

UPDATE_HINT = ("If this change is intentional, regenerate the pin with:\n"
               "    python3 tools/corner_lattice_gate.py --write\n"
               "and commit tools/corner-lattice-baseline.json with your change.")


def extract_counts(receipt: dict) -> dict:
    """The deterministic counts of a corner-lattice receipt.

    Environment fields (gcc/python versions, target) and the run's git
    revision are deliberately excluded: they describe where the corpus
    ran, not what it counted."""
    result = receipt["result"]
    debit = result["capped_debit"]
    quote = result["constant_product_quote"]
    return {
        "corpus_sha256": result["corpus"]["sha256"],
        "fixtures_sha256": result["fixtures_sha256"],
        "small_domain_sweep": result["small_domain_sweep"],
        "capped_debit": {
            "boundary_values_per_input": debit["boundary_values_per_input"],
            "cases": debit["cases"],
            "exact_balance_cases": debit["exact_balance_cases"],
            "refusal_cases": debit["refusal_cases"],
            "disagreements": debit["disagreements"],
        },
        "constant_product_quote": {
            "boundary_values_per_input": quote["boundary_values_per_input"],
            "cases": quote["cases"],
            "in_domain_cases": quote["in_domain_cases"],
            "excluded": quote["excluded"],
            "product_at_or_past_2_64": quote["product_at_or_past_2_64"],
            "sum_at_or_past_2_64": quote["sum_at_or_past_2_64"],
            "disagreements": quote["disagreements"],
        },
        "controls_caught": result["controls_caught"],
    }


def _head_sha() -> str | None:
    done = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"],
                          capture_output=True, text=True, timeout=30)
    return done.stdout.strip() if done.returncode == 0 else None


def build_pin(receipt: dict) -> dict:
    return {
        "schema": PIN_SCHEMA,
        "note": ("Pinned receipt for the Crust-C corner-lattice differential "
                 "corpus (crust_c.corner_lattice): per-profile case, "
                 "exclusion and disagreement counts, measured by running "
                 "the corpus. The gate re-runs the corpus and fails on any "
                 "drift, so the excluded wrap / zero-denominator counts are "
                 "tracked over time instead of living only in PR bodies. "
                 "Regenerate with: python3 tools/corner_lattice_gate.py "
                 "--write. Scope: C-model differential testing evidence on "
                 "a defined corpus -- testing, not a proof."),
        "source": {
            "runner": "python3 -m crust_c.corner_lattice",
            "runner_schema": receipt["schema"],
            "head_sha": _head_sha(),
        },
        "counts": extract_counts(receipt),
    }


def canonical_json(obj) -> bytes:
    return (json.dumps(obj, indent=2, sort_keys=True) + "\n").encode("utf-8")


def diff_counts(pinned, measured, path="counts") -> list:
    """Human-readable lines for every leaf where pin and run disagree."""
    lines = []
    if isinstance(pinned, dict) and isinstance(measured, dict):
        for key in sorted(set(pinned) | set(measured)):
            sub = f"{path}.{key}"
            if key not in pinned:
                lines.append(f"{sub}: not pinned, measured {measured[key]!r}")
            elif key not in measured:
                lines.append(f"{sub}: pinned {pinned[key]!r}, not measured")
            else:
                lines += diff_counts(pinned[key], measured[key], sub)
    elif pinned != measured:
        lines.append(f"{path}: pinned {pinned!r} != measured {measured!r}")
    return lines


def run_corpus() -> dict:
    try:
        from crust_c.corner_lattice import run
    except ImportError:
        raise RuntimeError(
            "the corner-lattice corpus (crust_c/corner_lattice.py) is not "
            "in this tree -- it lands with PR #410; this gate can only "
            "check trees that contain it")
    return run()


def _print_human(report: dict, measured: dict) -> None:
    debit = measured["capped_debit"]
    quote = measured["constant_product_quote"]
    excluded = quote["excluded"]
    print(f"capped_debit:          {debit['cases']} cases, "
          f"disagreements {debit['disagreements']}")
    print(f"constant_product_quote: {quote['cases']} cases, "
          f"{quote['in_domain_cases']} in-domain, excluded "
          f"fee_product_wraps={excluded.get('fee_product_wraps', 0)}, "
          f"zero_denominator={excluded.get('zero_denominator', 0)}, "
          f"disagreements {quote['disagreements']}")
    print(f"small_domain_sweep:    {measured['small_domain_sweep']}")
    print(f"controls_caught:       {measured['controls_caught']}")
    if report["ok"]:
        print("corner lattice gate: PASS (every pinned count matches)")
    else:
        for line in report["failures"]:
            print(f"FAIL: {line}")
        print("corner lattice gate: FAIL")
        print(UPDATE_HINT)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="corner_lattice_gate", description=__doc__.splitlines()[0])
    parser.add_argument("--write", action="store_true",
                        help="regenerate the pin from a fresh corpus run")
    parser.add_argument("--json-report", action="store_true",
                        help="print the comparison report as JSON")
    parser.add_argument("--report-file", type=Path,
                        help="also write the JSON report to this path")
    parser.add_argument("--baseline", type=Path, default=DEFAULT_PIN,
                        help="pin file (default: tools/corner-lattice-baseline.json)")
    args = parser.parse_args(argv)

    try:
        receipt = run_corpus()
    except Exception as exc:  # corpus missing, gcc missing, runner error, ...
        print(f"corner lattice gate: the corpus run failed: {exc}",
              file=sys.stderr)
        return 1
    if receipt.get("schema") != RUNNER_SCHEMA:
        print(f"corner lattice gate: runner schema {receipt.get('schema')!r} "
              f"!= {RUNNER_SCHEMA!r}", file=sys.stderr)
        return 1

    if args.write:
        args.baseline.write_bytes(canonical_json(build_pin(receipt)))
        print(f"wrote {args.baseline} (counts from a fresh corpus run)")
        return 0

    if not args.baseline.exists():
        print(f"corner lattice gate: pin {args.baseline} not found.\n{UPDATE_HINT}",
              file=sys.stderr)
        return 2
    try:
        pin = json.loads(args.baseline.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"corner lattice gate: cannot read pin: {exc}", file=sys.stderr)
        return 2
    if pin.get("schema") != PIN_SCHEMA:
        print(f"corner lattice gate: pin schema {pin.get('schema')!r} "
              f"!= {PIN_SCHEMA!r}.\n{UPDATE_HINT}", file=sys.stderr)
        return 2

    measured = extract_counts(receipt)
    failures = diff_counts(pin.get("counts"), measured)
    result = receipt["result"]
    if not result["passed"] or result["failure_count"]:
        failures.append(
            f"the corpus run itself reports passed={result['passed']} with "
            f"{result['failure_count']} failure(s), independent of the pin")
    report = {"ok": not failures, "failures": failures, "counts": measured}
    if args.report_file:
        args.report_file.write_bytes(canonical_json(report))
    if args.json_report:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        _print_human(report, measured)
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
