"""Build CTC1, run the Rust transfer fixtures, and write a scoped JSON receipt.

LiteSVM is the default runner and needs no wallet, RPC, or Agave install.
Pass --agave to replay the same fixtures on a local solana-test-validator.
A runtime pass is not a Lean bytecode proof.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
SDK = ROOT / "sdk" / "ctc1-rs"
SOURCE = ROOT / "stdlib" / "token.crust"
SCHEMA = "crust/ctc1-developer-preview/v1"
PINNED_ELF_SHA256 = "3dcd429c04de41885be6747ee3b79aa0c55a5a2dd14e0aae2d3753dea1f20793"
PINNED_ELF_BYTES = 880
RUST_TOOLCHAIN = "1.97.1"


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git_revision() -> dict:
    def run(args):
        return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()

    try:
        sha = run(["rev-parse", "HEAD"])
        dirty = bool(run(["status", "--porcelain"]))
    except (OSError, subprocess.CalledProcessError) as exc:
        raise RuntimeError(f"git revision unavailable: {exc}") from exc
    return {
        "git_sha": sha,
        "dirty": dirty,
        "status": "dirty" if dirty else "clean",
    }


def lean_status(elf_sha256: str, run_lean: bool) -> dict:
    lean_bin = os.environ.get("CRUST_LEAN") or shutil.which("lean")
    matches = elf_sha256 == PINNED_ELF_SHA256
    record = {
        "certificate_script": "native/check_ctc1_certificate.sh",
        "certificate_elf_sha256": PINNED_ELF_SHA256,
        "binary_matches_certificate_hash": matches,
        "lean_installed": bool(lean_bin),
        "kernel_checked": False,
        "status": "not_run",
        "scope": (
            "Exact-ELF refinement is a separate Lean kernel check of the pinned "
            "880-byte CTC1 transfer image. A matching SHA-256 is not a proof. "
            "LiteSVM or Agave fixture results are runtime coverage only."
        ),
    }
    if not matches:
        record["status"] = "hash_mismatch"
        record["note"] = "Built binary SHA-256 does not match the Lean certificate image."
        return record
    if not lean_bin:
        record["status"] = "unverified"
        record["note"] = "Lean is not installed in this environment; certificate not run."
        return record
    if not run_lean:
        record["status"] = "not_run"
        record["note"] = (
            "Lean is installed, but this command did not run the kernel checker. "
            "Replay native/check_ctc1_certificate.sh for the exact-ELF certificate."
        )
        return record
    return record


def run_lean_certificate(elf: Path, out_dir: Path) -> dict:
    evidence_dir = out_dir / "lean-certificate"
    if evidence_dir.exists():
        raise RuntimeError(f"refusing to overwrite {evidence_dir}")
    proc = subprocess.run(
        ["bash", str(ROOT / "native" / "check_ctc1_certificate.sh"),
         str(SOURCE), str(elf), str(evidence_dir)],
        cwd=ROOT, text=True, capture_output=True,
    )
    evidence = evidence_dir / "kernel-evidence.json"
    checked = proc.returncode == 0 and evidence.is_file()
    record = lean_status(sha256_file(elf), run_lean=True)
    record["kernel_checked"] = checked
    record["status"] = "kernel_checked" if checked else "failed"
    record["exit_code"] = proc.returncode
    if evidence.is_file():
        record["evidence"] = json.loads(evidence.read_text(encoding="utf-8"))
    if proc.returncode != 0:
        record["stderr"] = (proc.stderr or proc.stdout)[-4096:]
    return record


def cargo_bin() -> str:
    cargo = shutil.which("cargo")
    if not cargo:
        raise RuntimeError("cargo is required; install Rust 1.97.1")
    return cargo


def rust_env() -> dict:
    env = os.environ.copy()
    env["RUSTUP_TOOLCHAIN"] = RUST_TOOLCHAIN
    return env


def run_logged(cmd, log_path: Path, cwd: Path) -> subprocess.CompletedProcess:
    with log_path.open("w", encoding="utf-8") as log:
        return subprocess.run(
            cmd, cwd=cwd, stdout=log, stderr=subprocess.STDOUT, text=True, env=rust_env()
        )


def build_elf(out_so: Path) -> None:
    proc = subprocess.run(
        [sys.executable, "-m", "crustcli", "compile", str(SOURCE),
         "--target", "sbpf-token", "--out", str(out_so)],
        cwd=ROOT, text=True, capture_output=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr or proc.stdout or "CTC1 build failed")
    image = out_so.read_bytes()
    if len(image) != PINNED_ELF_BYTES:
        raise RuntimeError(f"expected {PINNED_ELF_BYTES}-byte CTC1 ELF, got {len(image)}")


def run_rust_client_tests(log_path: Path) -> None:
    cargo = cargo_bin()
    proc = run_logged(
        [cargo, "test", "--locked", "--manifest-path", str(SDK / "Cargo.toml"),
         "-p", "ctc1-client"],
        log_path, ROOT,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"ctc1-client tests failed; see {log_path}")


def run_fixtures(elf: Path, runner: str, validator: str | None, log_path: Path) -> dict:
    cargo = cargo_bin()
    cmd = [
        cargo, "run", "--locked", "--quiet", "--manifest-path", str(SDK / "Cargo.toml"),
        "-p", "ctc1-fixtures", "--",
        "--elf", str(elf), "--runner", runner, "--json",
    ]
    if runner == "agave":
        if not validator:
            raise RuntimeError("Agave mode requires --validator or solana-test-validator on PATH")
        cmd.extend(["--validator", validator])
    proc = subprocess.run(cmd, cwd=ROOT, text=True, capture_output=True, env=rust_env())
    log_path.write_text((proc.stdout or "") + (proc.stderr or ""), encoding="utf-8")
    if proc.returncode != 0:
        raise RuntimeError(f"{runner} fixtures failed; see {log_path}\n{proc.stderr}")
    try:
        report = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"{runner} fixtures did not emit JSON: {exc}") from exc
    if not report.get("passed"):
        raise RuntimeError(f"{runner} fixtures reported failure")
    for case in report.get("cases", []):
        if case.get("kind") == "rejection" and not case.get("balances_unchanged"):
            raise RuntimeError(f"{case.get('name')}: rejection changed balances")
        if not case.get("passed"):
            raise RuntimeError(f"{case.get('name')}: case failed")
    return report


def find_validator(explicit: str | None) -> str | None:
    if explicit:
        return explicit
    return shutil.which("solana-test-validator")


def preview(out_dir: Path, *, agave: bool, validator: str | None, lean: bool) -> dict:
    if out_dir.exists():
        raise RuntimeError(f"refusing to overwrite existing directory {out_dir}")
    out_dir.mkdir(parents=True)
    elf = out_dir / "ctc1-transfer.so"
    build_elf(elf)
    run_rust_client_tests(out_dir / "ctc1-client-tests.log")
    litesvm = run_fixtures(elf, "litesvm", None, out_dir / "litesvm-fixtures.log")
    runtime = {
        "runner": "litesvm",
        "passed": True,
        "cases": litesvm["cases"],
    }
    agave_report = {
        "requested": agave,
        "available": bool(find_validator(validator)),
        "ran": False,
        "passed": None,
        "cases": [],
        "note": "Agave localnet replay is optional and separate from LiteSVM.",
    }
    if agave:
        validator_path = find_validator(validator)
        if not validator_path:
            raise RuntimeError("Agave requested but solana-test-validator was not found")
        agave_result = run_fixtures(elf, "agave", validator_path, out_dir / "agave-fixtures.log")
        agave_report.update({
            "ran": True,
            "passed": True,
            "cases": agave_result["cases"],
            "validator": validator_path,
        })
        runtime = {
            "runner": "litesvm+agave",
            "passed": True,
            "cases": litesvm["cases"],
            "agave_cases": agave_result["cases"],
        }

    elf_sha = sha256_file(elf)
    lean_proof = run_lean_certificate(elf, out_dir) if lean else lean_status(elf_sha, run_lean=False)
    receipt = {
        "schema": SCHEMA,
        "source_revision": git_revision(),
        "binary": {
            "path": str(elf),
            "size_bytes": elf.stat().st_size,
            "sha256": elf_sha,
        },
        "runtime_tests": runtime,
        "agave": agave_report,
        "lean_proof": lean_proof,
        "runtime_coverage": {
            "verified": [
                "CTC1 sBPF binary built from stdlib/token.crust",
                "Typed Rust client encoding matches the CTC1 ABI",
                "LiteSVM success transfers update balances and advance the source nonce",
                "LiteSVM rejections decode as CTC1 Custom(1) / Rejected",
                "Every rejection leaves source and destination balances unchanged",
            ],
            "not_verified": [
                "Lean exact-ELF refinement unless lean_proof.kernel_checked is true",
                "Agave localnet unless agave.ran is true",
                "Public cluster deployment, fees, SPL compatibility, mint, or burn",
            ],
        },
        "deployed": False,
    }
    if lean and not lean_proof.get("kernel_checked"):
        receipt_path = out_dir / "receipt.json"
        receipt_path.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
        raise RuntimeError("Lean certificate was requested and did not kernel-check")
    (out_dir / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    return receipt


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", required=True, type=Path,
                        help="new directory for the ELF, logs, and receipt")
    parser.add_argument("--agave", action="store_true",
                        help="also replay the same fixtures on solana-test-validator")
    parser.add_argument("--validator", default=None,
                        help="path to solana-test-validator for --agave")
    parser.add_argument("--lean", action="store_true",
                        help="run native/check_ctc1_certificate.sh (about 10 minutes)")
    args = parser.parse_args(argv)
    try:
        receipt = preview(args.out_dir, agave=args.agave, validator=args.validator, lean=args.lean)
    except Exception as exc:
        print(f"ctc1-preview: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(receipt, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
