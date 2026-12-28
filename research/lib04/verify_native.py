"""LIB-04 native receipt: compile quote_display.crust with the pinned Crust
toolchain and compare the Crust interpreter and the generated Python backend
against an independent exact-arithmetic reference (and quote_display.py for
the ExactIn threshold), on ordinary synthetic inputs.

Run from a Crust checkout (this package at research/lib04/):
    python3 research/lib04/verify_native.py
    ./crust check research/lib04/quote_display.crust
    ./crust compile --target python --out /tmp/quote_display_gen.py \
        research/lib04/quote_display.crust

Writes crust_receipt.json next to this file, pinning the Crust main commit
the compiler came from. Offline display metadata only: no network, no route
selection, no transactions, no signing.

AI-assisted (Muse), disclosed in the PR; results reproduced locally.
"""

import argparse
import hashlib
import json
import pathlib
import subprocess
import sys
import tempfile
from fractions import Fraction

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import quote_display as ref  # noqa: E402

U64_BOUND = 1_844_674_407_370_955  # assert bound in quote_display.crust


def reference_exact_in(out_atomic: int, bps: int) -> int:
    exact = Fraction(out_atomic * (10_000 - bps), 10_000)
    return exact.numerator // exact.denominator


def build_cases():
    cases = []  # (fn, args, independent-reference expected)
    amounts = (0, 1, 2, 41, 99, 100, 101, 999, 1_000, 6_666_666,
               10_000_000, 74_900_000, 225_100_000, 298_500_000,
               300_000_000, 1_000_000_000, 2_000_000_000, 123_456_789_012,
               999_999_999_999, 10**15, U64_BOUND - 1, U64_BOUND)
    bps_values = (0, 1, 5, 25, 50, 100, 200, 250, 500, 1_000, 2_500,
                  5_000, 7_500, 9_999, 10_000)
    for amount in amounts:
        for bps in bps_values:
            cases.append(("exact_in_threshold", (amount, bps),
                          reference_exact_in(amount, bps)))
    for bps in range(0, 10_001, 25):
        cases.append(("bps_percent_floor", (bps,), bps // 100))
    cases.append(("percent_total_ok", (100,), 1))
    cases.append(("bps_total_ok", (10_000,), 1))
    return cases


TRAPS = [  # (fn, args) that must trap/assert in both backends
    ("exact_in_threshold", (300_000_000, 10_001)),   # bps out of range
    ("exact_in_threshold", (U64_BOUND + 1, 50)),     # overflow bound
    ("bps_percent_floor", (10_001,)),
    ("percent_total_ok", (99,)),
    ("percent_total_ok", (101,)),
    ("bps_total_ok", (9_900,)),
    ("bps_total_ok", (10_001,)),
]


def git_head(root: pathlib.Path):
    try:
        out = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"],
                             capture_output=True, text=True, timeout=30)
        return out.stdout.strip() if out.returncode == 0 else None
    except Exception:
        return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo-root", default=str(HERE.parents[1]))
    ap.add_argument("--source", default=str(HERE / "quote_display.crust"))
    ap.add_argument("--no-write", action="store_true",
                    help="do not rewrite crust_receipt.json")
    args = ap.parse_args()
    root = pathlib.Path(args.repo_root).resolve()
    source_path = pathlib.Path(args.source).resolve()
    sys.path.insert(0, str(root))
    from compiler.codegen_py import generate_python
    from compiler.interp import CrustTrap, call, load_module
    from compiler.version import toolchain

    source = source_path.read_text()
    module = load_module(source)  # parse + type-check; raises on error
    print(f"type-check: ok ({source_path.name}, {len(source)} bytes)")
    gen = {}
    exec(generate_python(module, {}), gen)  # generated Python backend
    print("generated python backend: ok")

    cases = build_cases()
    per_fn = {}
    for name, fn_args, expected in cases:
        interp = call(module, name, *fn_args)
        backend = gen[name](*fn_args)
        assert interp == expected == backend, (name, fn_args, interp, backend, expected)
        if name == "exact_in_threshold":
            # Cross-check the host reference implementation too.
            assert ref.slippage_threshold_atomic(fn_args[0], fn_args[1],
                                                 "ExactIn") == expected
        per_fn[name] = per_fn.get(name, 0) + 1
    print(f"comparisons per backend: {len(cases)} {per_fn} "
          "(interp == generated == independent reference)")

    trap_checks = 0
    for name, fn_args in TRAPS:
        for label, run in (("interp", lambda n=name, a=fn_args: call(module, n, *a)),
                           ("generated", lambda n=name, a=fn_args: gen[n](*a))):
            try:
                run()
            except (CrustTrap, gen["CrustTrap"]):
                trap_checks += 1
            else:
                raise AssertionError(f"expected trap in {label}: {name}{fn_args}")
    print(f"trap checks: {trap_checks} passed ({len(TRAPS)} cases x 2 backends)")

    # Pinned CLI legs, exactly as a reviewer would run them.
    cli = {}
    crust = root / "crust"
    if crust.exists():
        with tempfile.TemporaryDirectory() as tmp:
            gen_path = pathlib.Path(tmp) / "quote_display_gen.py"
            for label, cmd in (
                ("check", [str(crust), "check", str(source_path)]),
                ("compile_python", [str(crust), "compile", "--target", "python",
                                    "--out", str(gen_path), str(source_path)]),
                ("eval_exact_in_threshold",
                 [str(crust), "eval", "--value-only", str(source_path),
                  "exact_in_threshold", "[300000000, 50]"]),
                ("eval_bps_percent_floor",
                 [str(crust), "eval", "--value-only", str(source_path),
                  "bps_percent_floor", "[250]"]),
                ("eval_percent_total_ok",
                 [str(crust), "eval", "--value-only", str(source_path),
                  "percent_total_ok", "[100]"]),
                ("eval_bps_total_ok",
                 [str(crust), "eval", "--value-only", str(source_path),
                  "bps_total_ok", "[10000]"]),
            ):
                proc = subprocess.run(cmd, cwd=root, capture_output=True,
                                      text=True, timeout=120)
                cli[label] = {"command": " ".join(cmd)
                              .replace(str(source_path), "research/lib04/quote_display.crust")
                              .replace(str(gen_path), "<tmp>/quote_display_gen.py")
                              .replace(str(root), "<repo>"),
                              "exit_code": proc.returncode,
                              "stdout": proc.stdout.strip().replace(str(source_path), "research/lib04/quote_display.crust").replace(str(gen_path), "<tmp>/quote_display_gen.py")}
                assert proc.returncode == 0, (label, proc.stdout, proc.stderr)
            cli["generated_python_sha256"] = hashlib.sha256(
                gen_path.read_bytes()).hexdigest()
        print(f"crust CLI legs: {sorted(k for k in cli if k != 'generated_python_sha256')} ok")

    receipt = {
        "slot": "LIB-04",
        "issue": "https://github.com/Solizardking/Crust/issues/1007",
        "scope": "offline display metadata only; not a live routing client",
        "crust_main_sha": git_head(root),
        "toolchain": toolchain(),
        "python": sys.version.split()[0],
        "source": "research/lib04/quote_display.crust",
        "source_sha256": hashlib.sha256(source.encode()).hexdigest(),
        "comparisons_per_backend": len(cases),
        "comparisons_by_function": per_fn,
        "backends": ["compiler.interp (load_module/call)",
                     "compiler.codegen_py generate_python"],
        "reference": "independent Fraction/int arithmetic in verify_native.py; "
                     "quote_display.slippage_threshold_atomic cross-checked "
                     "for exact_in_threshold",
        "trap_checks": trap_checks,
        "trap_cases": [[n, list(a)] for n, a in TRAPS],
        "cli": cli,
        "not_run": ["sBPF/program build (scalar fn module, not a program)",
                    "live Jupiter API call (offline scope by design)",
                    "full repo suite (additive research package)"],
        "result": "pass",
    }
    if not args.no_write:
        (HERE / "crust_receipt.json").write_text(
            json.dumps(receipt, indent=2) + "\n")
        print("crust_receipt.json written")
    print(f"ALL {len(cases)} comparisons per backend + {trap_checks} trap "
          "checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
