#!/usr/bin/env python3
"""Cross-platform deterministic verification harness for BUILD-10.

Runs with Python 3.10+ standard library only on Linux, macOS, and Windows:
  python3 -B examples/build10-reusable-starter/verify_starter.py
  python3 -B examples/build10-reusable-starter/verify_starter.py --write

When `z3-solver==5.5.0` is installed in the active Python environment, also runs
formal Z3 proofs on `quota_starter.crust`, re-checks its committed proof receipt,
and verifies both intentionally broken negative programs are rejected with
counterexamples. When `z3-solver` is absent, reports Z3 proofs honestly as
`not_run` while still checking every stdlib, differential, mutation,
unsupported-feature, and `--no-proof` determinism gate.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import subprocess
import sys
import tempfile
import types
from pathlib import Path

EXAMPLE_DIR = Path(__file__).resolve().parent
ROOT = EXAMPLE_DIR.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(EXAMPLE_DIR))

from compiler import interp  # noqa: E402
from compiler.codegen_py import generate_python  # noqa: E402
from compiler.errors import CompileError  # noqa: E402
from compiler import ir as ir_mod  # noqa: E402
from compiler.parser import parse_source  # noqa: E402
from compiler.typecheck import check_module  # noqa: E402
from compiler.version import __version__ as CRUST_VERSION, compiler_sha256, z3_version  # noqa: E402
import reference as ref  # noqa: E402

U64_MAX = (1 << 64) - 1
STDLIB_PATH = ROOT / "stdlib" / "bounded_state.crust"
PROGRAM_PATH = EXAMPLE_DIR / "quota_starter.crust"
EXPECTED_DIR = EXAMPLE_DIR / "expected"
EXPECTED_RESULTS_PATH = EXPECTED_DIR / "expected_results.json"
EXPECTED_PROOF_PATH = EXPECTED_DIR / "quota_starter.proof.json"
EXPECTED_IDL_PATH = EXPECTED_DIR / "quota_starter.idl.json"

UNSUPPORTED_PROBES = [
    ("01_cross_file_import.crust", "cross-file imports (`use`)", "expected 'policy' or 'fn' declaration"),
    ("02_for_while_loop.crust", "imperative loops (`while`/`for`)", "expected '}', found 'acc'"),
    ("03_struct_aggregate.crust", "aggregate `struct` declarations in fn modules", "expected 'policy' or 'fn' declaration"),
    ("04_non_exhaustive_match.crust", "non-exhaustive `match` without `_` or binding", "non-exhaustive match"),
    ("05_variable_shadowing.crust", "variable shadowing in the same scope", "duplicate binding 'y'"),
    ("06_u64_literal_overflow.crust", "integer literal exceeding `U64_MAX`", "does not fit u64"),
    ("07_missing_else_value.crust", "value-producing `if` without `else`", "if expression requires an else branch"),
    ("08_unsupported_float_type.crust", "floating-point types (`f64`)", "unknown type 'f64'"),
]

NEGATIVE_PROGRAMS = [
    ("broken_cap_overflow.crust", "always used <= cap"),
    ("broken_replay_epoch.crust", "once ticket per ledger"),
]


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def load_compiled_py(py_source: str) -> types.ModuleType:
    mod = types.ModuleType("bounded_state_compiled")
    exec(compile(py_source, "bounded_state_compiled.py", "exec"), mod.__dict__)
    return mod


def eval_crust_interp(module, fn: str, args: tuple) -> tuple[str, object]:
    try:
        return ("ok", interp.call(module, fn, *args))
    except interp.CrustTrap as exc:
        return ("trap", str(exc))


def eval_crust_compiled(gen, fn: str, args: tuple) -> tuple[str, object]:
    try:
        return ("ok", getattr(gen, fn)(*args))
    except gen.CrustTrap as exc:
        return ("trap", str(exc))


def eval_reference(fn: str, args: tuple) -> tuple[str, object]:
    try:
        return ("ok", getattr(ref, fn)(*args))
    except ref.RefTrap as exc:
        return ("trap", str(exc))


def build_test_cases() -> list[tuple[str, tuple]]:
    cases: list[tuple[str, tuple]] = []

    edge_u64 = [0, 1, 2, 3, 7, 10, 9999, 10_000, 10_001, (1 << 32) - 1, 1 << 32, (1 << 63) - 1, 1 << 63, U64_MAX - 2, U64_MAX - 1, U64_MAX]

    # 1. mul_within, abs_diff, midpoint_u64, checked_div, div_ceil
    for a in edge_u64:
        for b in edge_u64:
            cases.append(("mul_within", (a, b)))
            cases.append(("abs_diff", (a, b)))
            cases.append(("midpoint_u64", (a, b)))
            cases.append(("checked_div", (a, b)))
            cases.append(("div_ceil", (a, b)))

    # Specific tricky sqrt(U64_MAX) boundary for mul_within
    for a, b in [
        (4294967295, 4294967295),
        (4294967296, 4294967295),
        (4294967296, 4294967296),
        (U64_MAX // 3, 3),
        (U64_MAX // 3 + 1, 3),
    ]:
        cases.append(("mul_within", (a, b)))

    # 2. clamp_u64 (valid + inverted bounds traps)
    clamp_vals = [0, 1, 5, 10, 100, U64_MAX - 1, U64_MAX]
    for x in clamp_vals:
        for lo in (0, 5, 10, U64_MAX):
            for hi in (0, 5, 10, U64_MAX):
                cases.append(("clamp_u64", (x, lo, hi)))

    # 3. Basis-points helpers (valid + out-of-range > 10000 traps)
    bps_vals = [0, 1, 25, 33, 100, 500, 2500, 5000, 9999, 10_000, 10_001, 20_000, U64_MAX]
    for b in bps_vals:
        cases.append(("bps_valid", (b,)))
    for amt in edge_u64:
        for b in bps_vals:
            cases.append(("bps_floor", (amt, b)))
            cases.append(("bps_ceil", (amt, b)))
            cases.append(("net_after_bps_ceil", (amt, b)))

    # 4. State-transition helpers (valid, boundary, corrupted-state, zero-delta, overflow/underflow)
    for used, cap, delta in [
        (0, 0, 0), (0, 0, 1), (0, 10, 0), (0, 10, 1), (0, 10, 10), (0, 10, 11),
        (5, 10, 5), (5, 10, 6), (10, 10, 1), (11, 10, 1),
        (0, U64_MAX, U64_MAX), (1, U64_MAX, U64_MAX), (U64_MAX - 1, U64_MAX, 1), (U64_MAX - 1, U64_MAX, 2),
        (U64_MAX, U64_MAX, 1), (U64_MAX, U64_MAX - 1, 1),
    ]:
        cases.append(("can_allocate", (used, cap, delta)))
        cases.append(("allocate", (used, cap, delta)))
        cases.append(("can_release", (used, cap, delta)))
        cases.append(("release", (used, cap, delta)))

    for cur, nxt, mx in [
        (0, 0, 0), (0, 1, 0), (0, 1, 1), (0, 1, 10), (0, 10, 10), (0, 11, 10),
        (5, 4, 10), (5, 5, 10), (5, 6, 10), (11, 12, 10),
        (U64_MAX - 1, U64_MAX, U64_MAX), (U64_MAX, U64_MAX, U64_MAX),
    ]:
        cases.append(("state_valid", (0, 10, cur, mx)))
        cases.append(("advance_epoch", (cur, nxt, mx)))

    for action in ("allocate", "release", "advance_epoch", "close", "", "LIVE"):
        cases.append(("transition_verdict", (action, 4, 10, 3, 2, 3, 5)))
        cases.append(("transition_verdict", (action, 11, 10, 1, 2, 3, 5)))
        cases.append(("transition_verdict", (action, 4, 10, 0, 2, 2, 5)))
        cases.append(("transition_verdict", (action, 4, 10, 9, 2, 6, 5)))

    for mode in ("fixture", "live", "mainnet", "devnet", ""):
        cases.append(("permits_live_execution", (mode,)))

    return cases


def run_differential_suite(module, gen) -> dict:
    cases = build_test_cases()
    ok_count = 0
    trap_count = 0
    mismatches = 0

    for fn, args in cases:
        r_interp = eval_crust_interp(module, fn, args)
        r_comp = eval_crust_compiled(gen, fn, args)
        r_ref = eval_reference(fn, args)

        if r_interp != r_comp:
            mismatches += 1
            raise AssertionError(f"interp != compiled on {fn}{args}: {r_interp} vs {r_comp}")
        if r_interp[0] != r_ref[0]:
            mismatches += 1
            raise AssertionError(f"status mismatch on {fn}{args}: crust={r_interp} vs ref={r_ref}")
        if r_interp[0] == "ok" and r_interp[1] != r_ref[1]:
            mismatches += 1
            raise AssertionError(f"value mismatch on {fn}{args}: crust={r_interp[1]} vs ref={r_ref[1]}")

        if r_interp[0] == "ok":
            ok_count += 1
        else:
            trap_count += 1

    # Algebraic conservation invariants across all valid BPS pairs
    conservation_checks = 0
    for gross in (0, 1, 2, 9999, 10_000, 10_001, 1_000_000_007, 1 << 63, U64_MAX - 1, U64_MAX):
        for bps in (0, 1, 33, 250, 5000, 9999, 10_000):
            fl = interp.call(module, "bps_floor", gross, bps)
            ce = interp.call(module, "bps_ceil", gross, bps)
            nt = interp.call(module, "net_after_bps_ceil", gross, bps)
            assert fl <= ce <= fl + 1, f"floor/ceil bracket violated for ({gross}, {bps})"
            assert ce + nt == gross, f"fee conservation violated for ({gross}, {bps})"
            conservation_checks += 1

    # Seeded deterministic multi-step trajectories
    rng = random.Random(20261228)
    trajectories = 150
    trajectory_steps = 0
    accepted_steps = 0
    rejected_steps = 0

    for _ in range(trajectories):
        cap = rng.choice([0, 1, 10, 100, 10_000, U64_MAX])
        max_epoch = rng.choice([0, 3, 12, U64_MAX])
        used = 0
        epoch = 0
        for _ in range(20):
            action = rng.choice(["allocate", "release", "advance_epoch", "unknown_op"])
            delta = rng.choice([0, 1, 2, 7, 50, cap, U64_MAX])
            next_epoch = rng.choice([0, epoch, min(epoch + 1, U64_MAX), min(epoch + 2, U64_MAX), max_epoch, U64_MAX])
            args = (action, used, cap, delta, epoch, next_epoch, max_epoch)

            vi = eval_crust_interp(module, "transition_verdict", args)
            vc = eval_crust_compiled(gen, "transition_verdict", args)
            vr = eval_reference("transition_verdict", args)
            assert vi == vc == vr and vi[0] == "ok", f"verdict mismatch: {vi} {vc} {vr}"
            verdict = vi[1]
            trajectory_steps += 1

            if verdict == "ok":
                accepted_steps += 1
                if action == "allocate":
                    a_i = eval_crust_interp(module, "allocate", (used, cap, delta))
                    a_c = eval_crust_compiled(gen, "allocate", (used, cap, delta))
                    a_r = eval_reference("allocate", (used, cap, delta))
                    assert a_i == a_c == a_r and a_i[0] == "ok"
                    used = a_i[1]
                elif action == "release":
                    r_i = eval_crust_interp(module, "release", (used, cap, delta))
                    r_c = eval_crust_compiled(gen, "release", (used, cap, delta))
                    r_r = eval_reference("release", (used, cap, delta))
                    assert r_i == r_c == r_r and r_i[0] == "ok"
                    used = r_i[1]
                elif action == "advance_epoch":
                    e_i = eval_crust_interp(module, "advance_epoch", (epoch, next_epoch, max_epoch))
                    e_c = eval_crust_compiled(gen, "advance_epoch", (epoch, next_epoch, max_epoch))
                    e_r = eval_reference("advance_epoch", (epoch, next_epoch, max_epoch))
                    assert e_i == e_c == e_r and e_i[0] == "ok"
                    epoch = e_i[1]
                assert 0 <= used <= cap and 0 <= epoch <= max_epoch
            else:
                rejected_steps += 1
                if action == "allocate":
                    assert eval_crust_interp(module, "allocate", (used, cap, delta))[0] == "trap"
                    assert eval_crust_compiled(gen, "allocate", (used, cap, delta))[0] == "trap"
                elif action == "release":
                    assert eval_crust_interp(module, "release", (used, cap, delta))[0] == "trap"
                    assert eval_crust_compiled(gen, "release", (used, cap, delta))[0] == "trap"
                elif action == "advance_epoch":
                    assert eval_crust_interp(module, "advance_epoch", (epoch, next_epoch, max_epoch))[0] == "trap"
                    assert eval_crust_compiled(gen, "advance_epoch", (epoch, next_epoch, max_epoch))[0] == "trap"

    return {
        "direct_cases_total": len(cases),
        "direct_cases_ok": ok_count,
        "direct_cases_trap": trap_count,
        "bps_conservation_checks": conservation_checks,
        "trajectories": trajectories,
        "trajectory_steps": trajectory_steps,
        "trajectory_accepted_steps": accepted_steps,
        "trajectory_rejected_steps": rejected_steps,
        "mismatches": mismatches,
    }


def run_mutation_controls(module) -> dict:
    mutants = [
        ("wrapping_allocate", "allocate", ref.mutant_wrapping_allocate, (U64_MAX - 1, U64_MAX, 5)),
        ("silent_swap_clamp", "clamp_u64", ref.mutant_silent_swap_clamp, (5, 10, 2)),
        ("unguarded_bps_floor", "bps_floor", ref.mutant_unguarded_bps_floor, (1000, 10_001)),
        ("naive_div_ceil_overflow", "div_ceil", ref.mutant_naive_div_ceil, (U64_MAX, 2)),
        ("non_monotonic_epoch", "advance_epoch", ref.mutant_non_monotonic_epoch, (3, 3, 10)),
        ("allows_live_mode", "permits_live_execution", ref.mutant_allows_live_mode, ("live",)),
    ]
    caught = []
    for name, fn, mutant_fn, args in mutants:
        crust_res = eval_crust_interp(module, fn, args)
        try:
            mut_res = ("ok", mutant_fn(*args))
        except ref.RefTrap as exc:
            mut_res = ("trap", str(exc))
        assert crust_res[0] != mut_res[0] or crust_res[1] != mut_res[1], (
            f"Mutation {name} escaped detection: crust={crust_res}, mutant={mut_res}"
        )
        caught.append({
            "mutant": name,
            "function": fn,
            "crust_outcome": crust_res[0],
            "mutant_outcome": mut_res[0],
            "caught": True,
        })
    return {"total": len(mutants), "caught": len(caught), "cases": caught}


def run_unsupported_probes() -> dict:
    results = []
    for filename, feature, expected_fragment in UNSUPPORTED_PROBES:
        path = EXAMPLE_DIR / "unsupported" / filename
        source = path.read_text(encoding="utf-8")
        try:
            mod = parse_source(source)
            check_module(mod)
            raise AssertionError(f"Unsupported probe {filename} unexpectedly compiled!")
        except CompileError as exc:
            msg = str(exc)
            assert expected_fragment in msg, (
                f"Probe {filename}: expected {expected_fragment!r} in {msg!r}"
            )
            results.append({
                "file": f"examples/build10-reusable-starter/unsupported/{filename}",
                "source_sha256": sha256_file(path),
                "feature": feature,
                "rejected": True,
                "expected_diagnostic_fragment": expected_fragment,
                "diagnostic": msg,
            })
    return {"total": len(results), "rejected": len(results), "probes": results}


def run_program_noproof_check() -> dict:
    """Compile quota_starter.crust twice with --no-proof (requires zero external deps)."""
    with tempfile.TemporaryDirectory(prefix="build10_noproof_") as tmp:
        d1 = Path(tmp) / "run1"
        d2 = Path(tmp) / "run2"
        cmd1 = [sys.executable, "-m", "crustcli", "program", str(PROGRAM_PATH), "--no-proof", "--out-dir", str(d1)]
        cmd2 = [sys.executable, "-m", "crustcli", "program", str(PROGRAM_PATH), "--no-proof", "--out-dir", str(d2)]
        p1 = subprocess.run(cmd1, cwd=str(ROOT), capture_output=True, text=True, check=True)
        p2 = subprocess.run(cmd2, cwd=str(ROOT), capture_output=True, text=True, check=True)
        so1, so2 = (d1 / "quota_starter.so").read_bytes(), (d2 / "quota_starter.so").read_bytes()
        idl1, idl2 = (d1 / "quota_starter.idl.json").read_bytes(), (d2 / "quota_starter.idl.json").read_bytes()
        assert so1 == so2, "Non-deterministic .so output across two --no-proof builds"
        assert idl1 == idl2, "Non-deterministic .idl.json output across two --no-proof builds"
        combined_out = p1.stdout + "\n" + p1.stderr
        summary_lines = [ln.strip() for ln in combined_out.splitlines() if ln.strip().startswith("quota_starter:")]
        assert summary_lines, f"Missing summary line in crustcli output: {combined_out!r}"
        return {
            "program_source": "examples/build10-reusable-starter/quota_starter.crust",
            "program_source_sha256": sha256_file(PROGRAM_PATH),
            "elf_bytes": len(so1),
            "elf_sha256": sha256_bytes(so1),
            "idl_sha256": sha256_bytes(idl1),
            "two_run_byte_identical": True,
            "compiler_summary": summary_lines[0],
            "idl_bytes": idl1,
        }


def run_optional_z3_proofs(write_mode: bool) -> dict:
    zv = z3_version()
    if zv is None:
        return {
            "status": "not_run",
            "reason": "z3-solver is not installed in the active Python environment (install pinned z3-solver==5.5.0 to replay formal proofs)",
        }

    with tempfile.TemporaryDirectory(prefix="build10_z3_") as tmp:
        out_dir = Path(tmp) / "proved"
        proc = subprocess.run(
            [sys.executable, "-m", "crustcli", "program", str(PROGRAM_PATH), "--out-dir", str(out_dir)],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=True,
        )
        proof_path = out_dir / "quota_starter.proof.json"
        proof_data = json.loads(proof_path.read_text(encoding="utf-8"))
        assert proof_data["status"] == "proved", f"Expected proved status, got {proof_data['status']}"
        assert all(r["status"] == "proved" for r in proof_data["rules"])

        if write_mode:
            EXPECTED_DIR.mkdir(parents=True, exist_ok=True)
            # Save the exact proof receipt emitted by crustcli
            EXPECTED_PROOF_PATH.write_text(proof_path.read_text(encoding="utf-8"), encoding="utf-8")

        receipt_verified = False
        if EXPECTED_PROOF_PATH.exists():
            rec_proc = subprocess.run(
                [sys.executable, "-m", "crustcli", "program", str(PROGRAM_PATH), "--receipt", str(EXPECTED_PROOF_PATH)],
                cwd=str(ROOT),
                capture_output=True,
                text=True,
                check=True,
            )
            assert "MATCHES:" in rec_proc.stdout, f"Receipt check failed: {rec_proc.stdout}"
            receipt_verified = True

        neg_results = []
        for neg_file, expected_broken_rule in NEGATIVE_PROGRAMS:
            neg_path = EXAMPLE_DIR / "negative_programs" / neg_file
            neg_out = Path(tmp) / neg_file.replace(".crust", "")
            neg_proc = subprocess.run(
                [sys.executable, "-m", "crustcli", "program", str(neg_path), "--out-dir", str(neg_out)],
                cwd=str(ROOT),
                capture_output=True,
                text=True,
            )
            assert neg_proc.returncode != 0, f"Negative program {neg_file} unexpectedly proved!"
            combined = neg_proc.stdout + "\n" + neg_proc.stderr
            assert "BROKEN" in combined and expected_broken_rule in combined, (
                f"Negative program {neg_file} missing expected counterexample {expected_broken_rule!r}: {combined}"
            )
            assert not (neg_out / f"{neg_path.stem}.so").exists(), (
                f"Broken program {neg_file} must not emit an .so binary"
            )
            neg_results.append({
                "file": f"examples/build10-reusable-starter/negative_programs/{neg_file}",
                "source_sha256": sha256_file(neg_path),
                "expected_broken_rule": expected_broken_rule,
                "rejected_with_counterexample": True,
                "returncode": neg_proc.returncode,
            })

        return {
            "status": "proved",
            "z3_version": zv,
            "elf_sha256": proof_data["elf_sha256"],
            "elf_bytes": proof_data["elf_bytes"],
            "rules_total": len(proof_data["rules"]),
            "rules_proved": sum(1 for r in proof_data["rules"] if r["status"] == "proved"),
            "symbolic_paths": proof_data["bytes"]["paths"],
            "smt_queries": proof_data["bytes"]["queries"],
            "receipt_rechecked": receipt_verified,
            "negative_programs": neg_results,
        }


def main() -> int:
    parser = argparse.ArgumentParser(description="Deterministic verifier for BUILD-10 reusable stdlib & starter.")
    parser.add_argument("--write", action="store_true", help="Write/refresh expected JSON artifacts.")
    args = parser.parse_args()

    # 1. Compile stdlib/bounded_state.crust twice to both backends and assert byte determinism
    stdlib_src = STDLIB_PATH.read_text(encoding="utf-8")
    mod1 = parse_source(stdlib_src)
    prot1 = check_module(mod1)
    mod2 = parse_source(stdlib_src)
    prot2 = check_module(mod2)

    ir1 = ir_mod.dumps(ir_mod.lower_module(mod1, prot1))
    ir2 = ir_mod.dumps(ir_mod.lower_module(mod2, prot2))
    assert ir1 == ir2, "Non-deterministic ir-json output"

    py1 = generate_python(mod1, prot1)
    py2 = generate_python(mod2, prot2)
    assert py1 == py2, "Non-deterministic python backend output"

    # Also check CLI exit 0 on `crustcli check` (using POSIX relative path for cross-platform parity)
    cli_check = subprocess.run(
        [sys.executable, "-m", "crustcli", "check", "stdlib/bounded_state.crust"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=True,
    )

    # 2. 3-way differential testing
    gen = load_compiled_py(py1)
    diff_summary = run_differential_suite(mod1, gen)

    # 3. Mutation controls
    mut_summary = run_mutation_controls(mod1)

    # 4. Unsupported feature probes
    unsupported_summary = run_unsupported_probes()

    # 5. Companion program --no-proof build determinism
    noproof = run_program_noproof_check()
    idl_bytes = noproof.pop("idl_bytes")

    # 6. Optional Z3 formal proof & negative-program counterexamples
    z3_summary = run_optional_z3_proofs(write_mode=args.write)

    deterministic_core = {
        "schema": "crust/build10-reusable-starter-results/v1",
        "bounty": "BUILD-10 (#734)",
        "toolchain_pinned": {
            "crust": CRUST_VERSION,
            "compiler_sha256": compiler_sha256(),
            "z3_pinned_version": "5.5.0",
        },
        "stdlib_module": {
            "path": "stdlib/bounded_state.crust",
            "source_sha256": sha256_file(STDLIB_PATH),
            "cli_check_stdout": cli_check.stdout.strip().replace("\\", "/"),
            "ir_json_sha256": sha256_bytes(ir1.encode("utf-8")),
            "compiled_python_sha256": sha256_bytes(py1.encode("utf-8")),
            "two_run_byte_identical": True,
        },
        "differential_testing": diff_summary,
        "mutation_controls": mut_summary,
        "unsupported_feature_probes": unsupported_summary,
        "companion_program_noproof": noproof,
        "not_run_or_unproved_scope": [
            "No LiteSVM / Agave / Solana validator runtime execution",
            "No Lean 4 theorem replay on local machine",
            "No mainnet/devnet deployment, live RPC, wallets, signing, or real funds",
            "No formal proof connecting compiler.interp / Python backend to a Lean model (agreement is via differential testing)",
            "Automated Z3 checks cover only the rules explicitly written in quota_starter.crust under the receipt's assumptions and are not an audit",
        ],
    }

    payload = {
        "core": deterministic_core,
        "z3_formal_proof": z3_summary,
    }

    EXPECTED_DIR.mkdir(parents=True, exist_ok=True)
    if args.write:
        EXPECTED_IDL_PATH.write_bytes(idl_bytes)
        if z3_summary["status"] != "proved":
            raise RuntimeError("--write requires z3-solver==5.5.0 so expected_results.json records verified Z3 proofs")
        EXPECTED_RESULTS_PATH.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(f"WROTE {EXPECTED_RESULTS_PATH.relative_to(ROOT)} (sha256={sha256_file(EXPECTED_RESULTS_PATH)})")
        print(f"WROTE {EXPECTED_IDL_PATH.relative_to(ROOT)} (sha256={sha256_file(EXPECTED_IDL_PATH)})")
        print(f"WROTE {EXPECTED_PROOF_PATH.relative_to(ROOT)} (sha256={sha256_file(EXPECTED_PROOF_PATH)})")
    else:
        assert EXPECTED_IDL_PATH.exists(), f"Missing {EXPECTED_IDL_PATH}"
        assert EXPECTED_IDL_PATH.read_bytes() == idl_bytes, "Generated IDL bytes differ from expected/quota_starter.idl.json"
        assert EXPECTED_RESULTS_PATH.exists(), f"Missing {EXPECTED_RESULTS_PATH}"
        expected = json.loads(EXPECTED_RESULTS_PATH.read_text(encoding="utf-8"))
        assert expected["core"] == deterministic_core, "Core verification results diverged from expected_results.json!"
        if z3_summary["status"] == "proved":
            assert expected["z3_formal_proof"] == z3_summary, "Z3 formal proof results diverged from expected_results.json!"
            z3_line = f"PROVED ({z3_summary['rules_proved']}/{z3_summary['rules_total']} rules, 2/2 broken controls caught, receipt re-verified)"
        else:
            z3_line = "NOT RUN (z3-solver not installed; install pinned z3-solver==5.5.0 to replay formal proofs)"

        print("BUILD-10 VERIFICATION: PASS")
        print(f"  stdlib/bounded_state.crust : OK (sha256={deterministic_core['stdlib_module']['source_sha256'][:16]}...)")
        print(f"  differential checks        : {diff_summary['direct_cases_total']} direct + {diff_summary['bps_conservation_checks']} conservation + {diff_summary['trajectory_steps']} trajectory steps (0 mismatches)")
        print(f"  mutation controls          : {mut_summary['caught']}/{mut_summary['total']} caught")
        print(f"  unsupported feature probes : {unsupported_summary['rejected']}/{unsupported_summary['total']} rejected fail-closed")
        print(f"  quota_starter (--no-proof) : {noproof['elf_bytes']} bytes, deterministic, IDL matched")
        print(f"  quota_starter (Z3 5.5.0)   : {z3_line}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
