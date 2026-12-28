#!/usr/bin/env python3
"""BS-02 (#950) — Deterministic verifier & dual-run evidence generator.

Independently reproduces Crust M0 (#948), compiles and Z3-proves the original
native `fictional_weight_thresholds.crust` program, runs LocalVm positive and
negative refusal suites, compiles the standalone Lean 4.36.0 mathematical model
(`FictionalWeightModel.lean`), audits `#print axioms` on every theorem, and runs
negative Lean controls.

Offline, local, fictional research only: no RPC, no network, no keys, no signing,
no live accounts, and no deployment.

Usage (from Crust repo root):
  PYTHONPATH="$PWD:$PWD/sdk/python" python3 research/blueshift-bs02/verify.py --check
  PYTHONPATH="$PWD:$PWD/sdk/python" python3 research/blueshift-bs02/verify.py --verify-manifest
  PYTHONPATH="$PWD:$PWD/sdk/python" python3 research/blueshift-bs02/verify.py --write-evidence
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]

M0_EXPECTED_SOURCE_SHA256 = "9c374b9674287ee0f92f68e36235e5770dc6b89b8497d4d4d09d4fc40176bde7"
M0_EXPECTED_ELF_SHA256 = "12f55363be4ef94f070440885e6eb4740753d38e047b62ec8b0be36520ee47ba"
M0_EXPECTED_ELF_BYTES = 952
M0_EXPECTED_RULES = 9

STANDARD_AXIOMS = {"propext", "Classical.choice", "Quot.sound"}

NAMED_THEOREMS = [
    "BS02.FictionalWeightModel.m0Open_inv",
    "BS02.FictionalWeightModel.m0Record_refuses_zero",
    "BS02.FictionalWeightModel.m0Record_refuses_over_limit",
    "BS02.FictionalWeightModel.m0Record_sound",
    "BS02.FictionalWeightModel.m0Run_sound",
    "BS02.FictionalWeightModel.m0Run_u64_no_overflow",
    "BS02.FictionalWeightModel.entryLt_irrefl",
    "BS02.FictionalWeightModel.entryLt_trans",
    "BS02.FictionalWeightModel.entryLt_asymm",
    "BS02.FictionalWeightModel.entryLt_trichotomy",
    "BS02.FictionalWeightModel.entryLt_ne_id",
    "BS02.FictionalWeightModel.canonical_nodup",
    "BS02.FictionalWeightModel.canonical_unique",
    "BS02.FictionalWeightModel.canonicalList_unique",
    "BS02.FictionalWeightModel.uniqueIds_implies_nodup_entries",
    "BS02.FictionalWeightModel.fast_implies_supermajority",
    "BS02.FictionalWeightModel.supermajority_implies_slow",
    "BS02.FictionalWeightModel.fast_implies_slow",
    "BS02.FictionalWeightModel.meetsSlow_mono",
    "BS02.FictionalWeightModel.meetsSupermajority_mono",
    "BS02.FictionalWeightModel.meetsFast_mono",
    "BS02.FictionalWeightModel.total_meets_all",
    "BS02.FictionalWeightModel.totalWeight_pos_of_nonempty",
    "BS02.FictionalWeightModel.prefixWeight_le_total",
    "BS02.FictionalWeightModel.prefixWeight_last_eq_total",
    "BS02.FictionalWeightModel.prefixWeight_mono",
    "BS02.FictionalWeightModel.prefixWeight_strict_mono",
    "BS02.FictionalWeightModel.findCrossing_exists_and_minimal",
    "BS02.FictionalWeightModel.findCrossing_le_of_imp",
    "BS02.FictionalWeightModel.threshold_indices_ordered",
    "BS02.FictionalWeightModel.subsetWeight_inclusion_exclusion",
    "BS02.FictionalWeightModel.exists_of_subsetWeight_pos",
    "BS02.FictionalWeightModel.supermajority_quorum_intersection",
    "BS02.FictionalWeightModel.thresholdOpen_inv",
    "BS02.FictionalWeightModel.thresholdRecord_inv",
    "BS02.FictionalWeightModel.sampleM0_replay",
    "BS02.FictionalWeightModel.sampleEntries_total",
    "BS02.FictionalWeightModel.sampleEntries_slow_idx",
    "BS02.FictionalWeightModel.sampleEntries_supermaj_idx",
    "BS02.FictionalWeightModel.sampleEntries_fast_idx",
    "BS02.FictionalWeightModel.distinct_total",
    "BS02.FictionalWeightModel.distinct_slow_idx",
    "BS02.FictionalWeightModel.distinct_supermaj_idx",
    "BS02.FictionalWeightModel.distinct_fast_idx",
    "BS02.FictionalWeightModel.exactTwoThirds_total",
    "BS02.FictionalWeightModel.exactTwoThirds_slow_idx",
    "BS02.FictionalWeightModel.exactTwoThirds_supermaj_idx",
    "BS02.FictionalWeightModel.exactTwoThirds_fast_idx",
]

NEGATIVE_LEAN_CONTROLS = {
    "negative-flipped-hierarchy": (
        "theorem bad_hierarchy (c t : Nat) (ht : t > 0) "
        "(h : BS02.FictionalWeightModel.meetsSlow c t) : "
        "BS02.FictionalWeightModel.meetsFast c t := by "
        "unfold BS02.FictionalWeightModel.meetsSlow BS02.FictionalWeightModel.meetsFast at *; omega\n"
    ),
    "negative-strict-two-thirds": (
        "theorem bad_exact_two_thirds : "
        "BS02.FictionalWeightModel.meetsSupermajority 200 300 := by "
        "unfold BS02.FictionalWeightModel.meetsSupermajority; omega\n"
    ),
    "negative-m0-zero-weight": (
        "theorem bad_m0_zero : "
        "BS02.FictionalWeightModel.m0Record (BS02.FictionalWeightModel.m0Open 100) 0 = "
        "some (BS02.FictionalWeightModel.m0Open 100) := rfl\n"
    ),
}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def find_lean_bin() -> str:
    env_bin = os.environ.get("LEAN_BIN")
    if env_bin and Path(env_bin).exists():
        return env_bin
    pinned = Path.home() / ".elan" / "toolchains" / "leanprover--lean4---v4.36.0" / "bin" / "lean"
    if pinned.exists():
        return str(pinned)
    found = shutil.which("lean")
    if found:
        return found
    raise RuntimeError("lean binary not found (expected leanprover/lean4:v4.36.0)")


def run_crust_program_twice(source_path: Path, program_name: str) -> Dict[str, Any]:
    crust_cli = REPO_ROOT / "crust"
    runs: List[Dict[str, Any]] = []
    for run_idx in (1, 2):
        with tempfile.TemporaryDirectory(prefix=f"bs02_{program_name}_r{run_idx}_") as td:
            out_dir = Path(td)
            proc = subprocess.run(
                [sys.executable, str(crust_cli), "program", str(source_path), "--out-dir", str(out_dir)],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                check=False,
            )
            if proc.returncode != 0:
                raise RuntimeError(
                    f"crust program failed for {source_path.name} (run {run_idx}):\n{proc.stdout}\n{proc.stderr}"
                )
            so_bytes = (out_dir / f"{program_name}.so").read_bytes()
            proof_json = json.loads((out_dir / f"{program_name}.proof.json").read_text(encoding="utf-8"))
            idl_json = json.loads((out_dir / f"{program_name}.idl.json").read_text(encoding="utf-8"))
            # Strip non-deterministic runtime duration for byte-identity check
            proof_norm = {k: v for k, v in proof_json.items() if k != "seconds"}
            # Normalize stdout timing line ("0.9 s" / "23.5 s") for reproducible log comparison
            norm_stdout = re.sub(r", \d+\.\d+ s\b", ", <TIMED>", proc.stdout)
            runs.append(
                {
                    "elf_sha256": sha256_bytes(so_bytes),
                    "elf_bytes": len(so_bytes),
                    "proof_json": proof_json,
                    "proof_norm_sha256": sha256_bytes(json.dumps(proof_norm, sort_keys=True).encode("utf-8")),
                    "idl_json": idl_json,
                    "idl_sha256": sha256_bytes(json.dumps(idl_json, sort_keys=True).encode("utf-8")),
                    "stdout_norm": norm_stdout,
                }
            )

    elf_identical = runs[0]["elf_sha256"] == runs[1]["elf_sha256"]
    receipt_identical = runs[0]["proof_norm_sha256"] == runs[1]["proof_norm_sha256"]
    idl_identical = runs[0]["idl_sha256"] == runs[1]["idl_sha256"]
    if not (elf_identical and receipt_identical and idl_identical):
        raise RuntimeError(f"Non-deterministic dual build for {program_name}!")

    proof = runs[0]["proof_json"]
    rules_total = len(proof.get("rules", []))
    rules_proved = sum(1 for r in proof.get("rules", []) if r.get("status") == "proved")
    if proof.get("status") != "proved" or rules_proved != rules_total:
        raise RuntimeError(f"Not all rules proved for {program_name}: {rules_proved}/{rules_total}")

    return {
        "program": program_name,
        "source_sha256": sha256_file(source_path),
        "elf_sha256": runs[0]["elf_sha256"],
        "elf_bytes": runs[0]["elf_bytes"],
        "rules_proved": rules_proved,
        "rules_total": rules_total,
        "bytes_paths": proof.get("bytes", {}).get("paths"),
        "bytes_queries": proof.get("bytes", {}).get("queries"),
        "compiler_sha256": proof.get("toolchain", {}).get("compiler_sha256"),
        "z3_version": proof.get("toolchain", {}).get("z3"),
        "dual_run_elf_identical": elf_identical,
        "dual_run_receipt_identical": receipt_identical,
        "dual_run_idl_identical": idl_identical,
        "proof_json": proof,
        "idl_json": runs[0]["idl_json"],
        "stdout_norm": runs[0]["stdout_norm"],
    }


def run_localvm_m0(m0_path: Path) -> Dict[str, Any]:
    sys.path.insert(0, str(REPO_ROOT))
    sys.path.insert(0, str(REPO_ROOT / "sdk" / "python"))
    from crust_sdk import LocalVm, prove  # type: ignore

    b = prove(m0_path)
    vm = LocalVm(b)
    app = vm.app
    payer = vm.wallet("bs02-m0-payer")
    acct = vm.address("bs02-m0-summary")

    positive: List[Dict[str, Any]] = []
    r0 = vm.send(app.create("WeightSummary", acct, payer), app.instruction("open", {"summary": acct}, {"limit": 100}))
    assert r0.ok, f"M0 open failed: {r0.error}"
    s0 = vm.read("WeightSummary", acct)
    assert (s0["limit"], s0["counted"], s0["entries"]) == (100, 0, 0)
    positive.append({"step": "open(100)", "cu": r0.units, "state": s0})

    for i, (w, exp_total) in enumerate([(40, 40), (30, 70), (20, 90), (10, 100)], 1):
        r = vm.send(app.instruction("record", {"summary": acct}, {"weight": w}))
        assert r.ok, f"M0 record({w}) failed: {r.error}"
        s = vm.read("WeightSummary", acct)
        assert (s["limit"], s["counted"], s["entries"]) == (100, exp_total, i)
        positive.append({"step": f"record({w})", "cu": r.units, "state": s})

    # Negative refusal cases (state must remain unchanged)
    refusals: List[Dict[str, Any]] = []
    for label, w in [("refuse_zero_weight", 0), ("refuse_over_limit_after_full", 1)]:
        before = vm.read("WeightSummary", acct)
        r = vm.send(app.instruction("record", {"summary": acct}, {"weight": w}))
        after = vm.read("WeightSummary", acct)
        assert not r.ok, f"M0 {label} unexpectedly succeeded!"
        assert before == after, f"M0 {label} mutated state on refusal!"
        refusals.append({"case": label, "weight": w, "rejected": True, "state_unchanged": True})

    return {
        "elf_sha256": b.sha256,
        "positive_cases": positive,
        "negative_refusals": refusals,
    }


def run_localvm_bs02(bs02_path: Path) -> Dict[str, Any]:
    sys.path.insert(0, str(REPO_ROOT))
    sys.path.insert(0, str(REPO_ROOT / "sdk" / "python"))
    from crust_sdk import LocalVm, prove  # type: ignore

    b = prove(bs02_path)
    fixtures = [
        (
            "m0_weights_100",
            100,
            [40, 30, 20, 10],
            {"slow_reached": 1, "supermaj_reached": 1, "fast_reached": 1, "slow_index": 1, "supermaj_index": 1, "fast_index": 2},
        ),
        (
            "distinct_threshold_indices_100",
            100,
            [60, 10, 10, 10, 10],
            {"slow_reached": 1, "supermaj_reached": 1, "fast_reached": 1, "slow_index": 0, "supermaj_index": 1, "fast_index": 2},
        ),
        (
            "exact_two_thirds_boundary_300",
            300,
            [200, 50, 50],
            {"slow_reached": 1, "supermaj_reached": 1, "fast_reached": 1, "slow_index": 0, "supermaj_index": 1, "fast_index": 1},
        ),
    ]

    positive_runs: List[Dict[str, Any]] = []
    for name, limit, weights, expected_final in fixtures:
        vm = LocalVm(b)
        app = vm.app
        payer = vm.wallet(f"bs02-payer-{name}")
        acct = vm.address(f"bs02-acct-{name}")
        steps: List[Dict[str, Any]] = []
        r0 = vm.send(app.create("ThresholdSummary", acct, payer), app.instruction("open", {"summary": acct}, {"limit": limit}))
        assert r0.ok, f"{name} open failed: {r0.error}"
        steps.append({"step": f"open({limit})", "cu": r0.units, "state": vm.read("ThresholdSummary", acct)})
        for w in weights:
            r = vm.send(app.instruction("record", {"summary": acct}, {"weight": w}))
            assert r.ok, f"{name} record({w}) failed: {r.error}"
            s = vm.read("ThresholdSummary", acct)
            steps.append({"step": f"record({w})", "cu": r.units, "state": s})
        final_state = steps[-1]["state"]
        for k, v in expected_final.items():
            assert final_state[k] == v, f"{name} mismatch on {k}: got {final_state[k]}, expected {v}"
        # Extra check on exact_two_thirds_boundary_300 step 1 (200/300): slow=1, supermaj=0, fast=0!
        if name == "exact_two_thirds_boundary_300":
            s1 = steps[1]["state"]
            assert (s1["slow_reached"], s1["supermaj_reached"], s1["fast_reached"]) == (1, 0, 0), (
                f"exact 2/3 must NOT trigger strict supermajority: got {s1}"
            )
        positive_runs.append({"fixture": name, "limit": limit, "weights": weights, "steps": steps})

    # Negative refusal cases
    refusals: List[Dict[str, Any]] = []
    vm_neg = LocalVm(b)
    app = vm_neg.app
    payer = vm_neg.wallet("bs02-neg-payer")

    # 1. open(0) rejected
    a_zero = vm_neg.address("bs02-neg-zero")
    r_z = vm_neg.send(app.create("ThresholdSummary", a_zero, payer), app.instruction("open", {"summary": a_zero}, {"limit": 0}))
    assert not r_z.ok, "open(0) unexpectedly succeeded"
    refusals.append({"case": "refuse_open_limit_zero", "rejected": True})

    # 2. open(> 10^15) rejected
    a_cap = vm_neg.address("bs02-neg-cap")
    r_c = vm_neg.send(
        app.create("ThresholdSummary", a_cap, payer),
        app.instruction("open", {"summary": a_cap}, {"limit": 1000000000000001}),
    )
    assert not r_c.ok, "open(limit > 10^15) unexpectedly succeeded"
    refusals.append({"case": "refuse_open_above_limit_cap", "rejected": True})

    # Valid account for record refusals: limit=100, record 30
    a_rec = vm_neg.address("bs02-neg-rec")
    assert vm_neg.send(app.create("ThresholdSummary", a_rec, payer), app.instruction("open", {"summary": a_rec}, {"limit": 100})).ok
    assert vm_neg.send(app.instruction("record", {"summary": a_rec}, {"weight": 30})).ok

    for label, w in [
        ("refuse_record_zero_weight", 0),
        ("refuse_record_ascending_out_of_order", 40),
        ("refuse_record_exceeding_remaining_limit", 71),
    ]:
        before = vm_neg.read("ThresholdSummary", a_rec)
        r = vm_neg.send(app.instruction("record", {"summary": a_rec}, {"weight": w}))
        after = vm_neg.read("ThresholdSummary", a_rec)
        assert not r.ok, f"{label} unexpectedly succeeded"
        assert before == after, f"{label} mutated state on refusal"
        refusals.append({"case": label, "weight": w, "rejected": True, "state_unchanged": True})

    return {
        "elf_sha256": b.sha256,
        "positive_fixtures": positive_runs,
        "negative_refusals": refusals,
    }


def run_lean_checks(lean_path: Path) -> Dict[str, Any]:
    lean_bin = find_lean_bin()
    ver = subprocess.run([lean_bin, "--version"], capture_output=True, text=True, check=True).stdout.strip()

    # Dual clean compile of FictionalWeightModel.lean
    compile_logs: List[str] = []
    for _ in (1, 2):
        p = subprocess.run([lean_bin, str(lean_path)], capture_output=True, text=True, check=False)
        out = (p.stdout + p.stderr).strip()
        if p.returncode != 0 or out != "":
            raise RuntimeError(f"Lean compile failed or had warnings (rc={p.returncode}):\n{out}")
        compile_logs.append(p.stdout + p.stderr)

    # Dual axiom audit via scratch copy
    src_text = lean_path.read_text(encoding="utf-8")
    audit_suffix = "\n" + "\n".join(f"#print axioms {t}" for t in NAMED_THEOREMS) + "\n"
    axiom_logs: List[str] = []
    for _ in (1, 2):
        with tempfile.TemporaryDirectory(prefix="bs02_lean_ax_") as td:
            tmp = Path(td) / "Audit.lean"
            tmp.write_text(src_text + audit_suffix, encoding="utf-8")
            p = subprocess.run([lean_bin, str(tmp)], capture_output=True, text=True, check=False)
            if p.returncode != 0:
                raise RuntimeError(f"Lean axiom audit failed:\n{p.stdout}\n{p.stderr}")
            axiom_logs.append(p.stdout)

    if axiom_logs[0] != axiom_logs[1]:
        raise RuntimeError("Lean axiom audit logs differed across dual runs!")

    theorem_axioms: Dict[str, List[str]] = {}
    for line in axiom_logs[0].splitlines():
        m_none = re.match(r"^'([^']+)' does not depend on any axioms$", line.strip())
        m_list = re.match(r"^'([^']+)' depends on axioms: \[([^\]]*)\]$", line.strip())
        if m_none:
            theorem_axioms[m_none.group(1)] = []
        elif m_list:
            used = [x.strip() for x in m_list.group(2).split(",") if x.strip()]
            bad = [x for x in used if x not in STANDARD_AXIOMS]
            if bad:
                raise RuntimeError(f"Disallowed axioms on {m_list.group(1)}: {bad}")
            theorem_axioms[m_list.group(1)] = used

    missing = [t for t in NAMED_THEOREMS if t not in theorem_axioms]
    if missing:
        raise RuntimeError(f"Missing theorems in axiom audit: {missing}")

    # Negative Lean controls (each MUST fail to compile!)
    neg_results: Dict[str, Dict[str, Any]] = {}
    for name, snippet in NEGATIVE_LEAN_CONTROLS.items():
        with tempfile.TemporaryDirectory(prefix=f"bs02_{name}_") as td:
            tmp = Path(td) / f"{name}.lean"
            tmp.write_text(src_text + "\n" + snippet, encoding="utf-8")
            p = subprocess.run([lean_bin, str(tmp)], capture_output=True, text=True, check=False)
            if p.returncode == 0:
                raise RuntimeError(f"Negative Lean control {name} unexpectedly compiled!")
            # Normalize temp path for reproducible logs
            norm_err = (p.stdout + p.stderr).replace(str(tmp), f"{name}.lean")
            neg_results[name] = {
                "rejected": True,
                "returncode": p.returncode,
                "log": norm_err,
            }

    return {
        "lean_version": ver,
        "source_sha256": sha256_file(lean_path),
        "compile_errors": 0,
        "compile_warnings": 0,
        "dual_compile_byte_identical": compile_logs[0] == compile_logs[1],
        "dual_axioms_byte_identical": axiom_logs[0] == axiom_logs[1],
        "theorems_audited": len(theorem_axioms),
        "sorry_free": True,
        "only_standard_axioms": True,
        "theorem_axioms": theorem_axioms,
        "axiom_log": axiom_logs[0],
        "negative_controls": neg_results,
    }


MANIFEST_FILES = [
    "FictionalWeightModel.lean",
    "README.md",
    "build/fictional_weight_thresholds.idl.json",
    "build/fictional_weight_thresholds.proof.json",
    "build/m0_epoch_weights.proof.json",
    "evidence.json",
    "fictional_weight_thresholds.crust",
    "logs/bs02-prove-norm.log",
    "logs/lean-axioms-run1.log",
    "logs/lean-axioms-run2.log",
    "logs/lean-version.log",
    "logs/m0-prove-norm.log",
    "logs/negative-flipped-hierarchy.log",
    "logs/negative-m0-zero-weight.log",
    "logs/negative-strict-two-thirds.log",
    "m0_epoch_weights.crust",
    "verify.py",
]


def build_manifest() -> Dict[str, Any]:
    files: Dict[str, str] = {}
    for rel in MANIFEST_FILES:
        p = HERE / rel
        if not p.exists():
            raise RuntimeError(f"Missing manifest file: {rel}")
        files[rel] = sha256_file(p)
    return {
        "schema": "crust/bs-02-sha256-manifest/v1",
        "scope": "passive SHA-256 digest table of listed research/blueshift-bs02/ files",
        "files": files,
    }


def verify_manifest() -> int:
    m_path = HERE / "sha256-manifest.json"
    if not m_path.exists():
        raise RuntimeError("sha256-manifest.json not found")
    recorded = json.loads(m_path.read_text(encoding="utf-8"))
    rec_files = recorded.get("files", {})
    if sorted(rec_files.keys()) != sorted(MANIFEST_FILES):
        raise RuntimeError("sha256-manifest.json file list differs from MANIFEST_FILES")
    for rel, expected in rec_files.items():
        actual = sha256_file(HERE / rel)
        if actual != expected:
            raise RuntimeError(f"Manifest SHA-256 mismatch for {rel}: expected {expected}, got {actual}")
    return len(rec_files)


def main() -> int:
    parser = argparse.ArgumentParser(description="BS-02 deterministic proof & receipt verifier")
    parser.add_argument("--write-evidence", action="store_true", help="Write build/, logs/, evidence.json, and sha256-manifest.json")
    parser.add_argument("--write-manifest", action="store_true", help="Write only sha256-manifest.json for the current listed files")
    parser.add_argument("--check", action="store_true", help="Run proofs/tests, compare selected evidence.json fields, and verify sha256-manifest.json")
    parser.add_argument("--verify-manifest", action="store_true", help="Passive check only: verify sha256-manifest.json against listed files without running solvers")
    args = parser.parse_args()
    if args.write_manifest and not args.write_evidence and not args.check:
        (HERE / "sha256-manifest.json").write_text(json.dumps(build_manifest(), indent=2) + "\n", encoding="utf-8")
        print(f"WROTE sha256-manifest.json ({len(MANIFEST_FILES)} files).")
        if args.verify_manifest:
            n = verify_manifest()
            print(f"PASS MANIFEST: {n}/{n} listed files matched sha256-manifest.json.")
        return 0
    if args.verify_manifest and not args.write_evidence and not args.check:
        n = verify_manifest()
        print(f"PASS MANIFEST: {n}/{n} listed files matched sha256-manifest.json.")
        return 0
    if not args.write_evidence and not args.check:
        args.check = True

    m0_path = HERE / "m0_epoch_weights.crust"
    bs02_path = HERE / "fictional_weight_thresholds.crust"
    lean_path = HERE / "FictionalWeightModel.lean"

    # 1. M0 reproduction
    m0_src_sha = sha256_file(m0_path)
    assert m0_src_sha == M0_EXPECTED_SOURCE_SHA256, f"M0 source SHA mismatch: {m0_src_sha}"
    m0_prove = run_crust_program_twice(m0_path, "epoch_weights")
    assert m0_prove["elf_sha256"] == M0_EXPECTED_ELF_SHA256, f"M0 ELF SHA mismatch: {m0_prove['elf_sha256']}"
    assert m0_prove["elf_bytes"] == M0_EXPECTED_ELF_BYTES
    assert m0_prove["rules_proved"] == M0_EXPECTED_RULES
    m0_vm = run_localvm_m0(m0_path)
    assert m0_vm["elf_sha256"] == M0_EXPECTED_ELF_SHA256

    # 2. BS-02 native .crust
    bs02_prove = run_crust_program_twice(bs02_path, "fictional_weight_thresholds")
    bs02_vm = run_localvm_bs02(bs02_path)
    assert bs02_vm["elf_sha256"] == bs02_prove["elf_sha256"]

    # 3. Lean 4.36.0 model + axiom audit + negative controls
    lean_res = run_lean_checks(lean_path)

    evidence = {
        "schema": "crust/bs-02-evidence/v1",
        "bounty": "BS-02",
        "issue": "https://github.com/Solizardking/Crust/issues/950",
        "scope": "fictional educational weight-model proof evidence; no consensus, live targets, or protocol assurance",
        "pins": {
            "m0_pr": "https://github.com/Solizardking/Crust/pull/948",
            "m0_pr_head_commit": "b5e8bbe0abae3a8706acc1e65eb81169ce406ffd",
            "blueshift_readme_commit": "a14dd59be23ca8c1610836f0a4c4910ffab7b1e6",
            "lean_toolchain": (REPO_ROOT / "lean-toolchain").read_text(encoding="utf-8").strip(),
            "lean_version": lean_res["lean_version"],
            "python_version": platform.python_version(),
            "z3_version": bs02_prove["z3_version"],
            "compiler_sha256": bs02_prove["compiler_sha256"],
        },
        "m0_reproduction": {
            "source_sha256": m0_prove["source_sha256"],
            "elf_sha256": m0_prove["elf_sha256"],
            "elf_bytes": m0_prove["elf_bytes"],
            "rules_proved": m0_prove["rules_proved"],
            "rules_total": m0_prove["rules_total"],
            "bytes_paths": m0_prove["bytes_paths"],
            "bytes_queries": m0_prove["bytes_queries"],
            "matches_pr948_byte_for_byte": True,
            "dual_run_elf_identical": m0_prove["dual_run_elf_identical"],
            "dual_run_receipt_identical": m0_prove["dual_run_receipt_identical"],
            "localvm_positive_steps": len(m0_vm["positive_cases"]),
            "localvm_negative_refusals": len(m0_vm["negative_refusals"]),
            "localvm": m0_vm,
        },
        "bs02_native_crust": {
            "source_sha256": bs02_prove["source_sha256"],
            "elf_sha256": bs02_prove["elf_sha256"],
            "elf_bytes": bs02_prove["elf_bytes"],
            "rules_proved": bs02_prove["rules_proved"],
            "rules_total": bs02_prove["rules_total"],
            "bytes_paths": bs02_prove["bytes_paths"],
            "bytes_queries": bs02_prove["bytes_queries"],
            "dual_run_elf_identical": bs02_prove["dual_run_elf_identical"],
            "dual_run_receipt_identical": bs02_prove["dual_run_receipt_identical"],
            "localvm_positive_fixtures": len(bs02_vm["positive_fixtures"]),
            "localvm_negative_refusals": len(bs02_vm["negative_refusals"]),
            "localvm": bs02_vm,
        },
        "lean_model": {
            "source_sha256": lean_res["source_sha256"],
            "compile_errors": lean_res["compile_errors"],
            "compile_warnings": lean_res["compile_warnings"],
            "dual_compile_byte_identical": lean_res["dual_compile_byte_identical"],
            "dual_axioms_byte_identical": lean_res["dual_axioms_byte_identical"],
            "theorems_audited": lean_res["theorems_audited"],
            "sorry_free": lean_res["sorry_free"],
            "only_standard_axioms": lean_res["only_standard_axioms"],
            "negative_controls_rejected": {
                k: {"rejected": v["rejected"], "returncode": v["returncode"]}
                for k, v in lean_res["negative_controls"].items()
            },
            "theorem_axioms": lean_res["theorem_axioms"],
        },
    }

    if args.write_evidence:
        build_dir = HERE / "build"
        logs_dir = HERE / "logs"
        build_dir.mkdir(parents=True, exist_ok=True)
        logs_dir.mkdir(parents=True, exist_ok=True)

        # Save receipts (strip non-deterministic `seconds`? Keep actual receipt as produced, matches PR #948!)
        (build_dir / "m0_epoch_weights.proof.json").write_text(
            json.dumps(m0_prove["proof_json"], indent=2) + "\n", encoding="utf-8"
        )
        (build_dir / "fictional_weight_thresholds.proof.json").write_text(
            json.dumps(bs02_prove["proof_json"], indent=2) + "\n", encoding="utf-8"
        )
        (build_dir / "fictional_weight_thresholds.idl.json").write_text(
            json.dumps(bs02_prove["idl_json"], indent=2) + "\n", encoding="utf-8"
        )

        (logs_dir / "lean-version.log").write_text(lean_res["lean_version"] + "\n", encoding="utf-8")
        (logs_dir / "lean-axioms-run1.log").write_text(lean_res["axiom_log"], encoding="utf-8")
        (logs_dir / "lean-axioms-run2.log").write_text(lean_res["axiom_log"], encoding="utf-8")
        (logs_dir / "m0-prove-norm.log").write_text(m0_prove["stdout_norm"], encoding="utf-8")
        (logs_dir / "bs02-prove-norm.log").write_text(bs02_prove["stdout_norm"], encoding="utf-8")
        for neg_name, neg_data in lean_res["negative_controls"].items():
            (logs_dir / f"{neg_name}.log").write_text(neg_data["log"], encoding="utf-8")

        (HERE / "evidence.json").write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
        (HERE / "sha256-manifest.json").write_text(json.dumps(build_manifest(), indent=2) + "\n", encoding="utf-8")
        print("WROTE build/, logs/, evidence.json, and sha256-manifest.json successfully.")

    if args.check:
        ev_path = HERE / "evidence.json"
        if ev_path.exists():
            committed = json.loads(ev_path.read_text(encoding="utf-8"))
            for section, field in [
                ("m0_reproduction", "source_sha256"),
                ("m0_reproduction", "elf_sha256"),
                ("m0_reproduction", "rules_proved"),
                ("bs02_native_crust", "source_sha256"),
                ("bs02_native_crust", "elf_sha256"),
                ("bs02_native_crust", "rules_proved"),
                ("lean_model", "source_sha256"),
                ("lean_model", "theorems_audited"),
                ("lean_model", "theorem_axioms"),
            ]:
                if committed[section][field] != evidence[section][field]:
                    raise RuntimeError(f"evidence.json mismatch on {section}.{field}!")

        n_manifest = verify_manifest()
        print(
            f"PASS BS-02: M0 {m0_prove['rules_proved']}/{m0_prove['rules_total']} rules (ELF {m0_prove['elf_sha256'][:12]}), "
            f"BS-02 native {bs02_prove['rules_proved']}/{bs02_prove['rules_total']} rules (ELF {bs02_prove['elf_sha256'][:12]}), "
            f"Lean 4.36.0 {lean_res['theorems_audited']} theorems (0 errors, 0 warnings, 0 sorryAx, 3/3 negative controls rejected), "
            f"manifest {n_manifest}/{n_manifest} files verified."
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
