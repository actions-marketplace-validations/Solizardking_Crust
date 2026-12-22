"""Bounded named jobs. No upload, RPC, deployment, or arbitrary shell entry."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
OPS = ("self-test", "compile-wide", "solana-readiness", "alpha-replay")


def run(argv, *, capture=True):
    env = {k: v for k, v in os.environ.items() if k in {"HOME", "PATH", "TMPDIR", "LANG", "CRUST_LEAN"}}
    p = subprocess.run(argv, cwd=ROOT, env=env, capture_output=capture,
                       timeout=120, check=True, text=True)
    return p.stdout


def artifact(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("operation", choices=OPS)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--crust", default="/usr/local/bin/crust")
    a = p.parse_args()
    out = a.out.resolve()
    out.mkdir(mode=0o700, exist_ok=False)
    py = sys.executable
    revision = ROOT / ".crust-e2b-revision"
    if a.operation in {"compile-wide", "self-test"}:
        src = ROOT / "native/examples/wide_expr.crust"
        for name in ("wide.so", "wide-repeat.so"):
            run([a.crust, "compile", str(src), "--target", "sbpf-wide-expr", "--out", str(out / name)])
        if (out / "wide.so").read_bytes() != (out / "wide-repeat.so").read_bytes():
            raise RuntimeError("nondeterministic standalone output")
        (out / "wide-repeat.so").unlink()
    if a.operation in {"solana-readiness", "self-test"}:
        raw = out / "conformance"
        run([py, "-m", "native.solana_readiness", "--out", str(raw)])
        shutil.copyfile(raw / "receipt.json", out / "solana-receipt.json")
    if a.operation in {"alpha-replay", "self-test"}:
        fixture = ROOT / "alpha/example.json"
        cmd = [py, "-m", "alpha", str(fixture)]
        for name, steps, seg in (("a", "30", []),
                                 ("b", "50", ["--segment", str(out/"a/checkpoint.bin"), str(out/"a/receipt.json")]),
                                 ("full", "80", [])):
            run(cmd + seg + ["train", "--steps", steps, "--out-dir", str(out/name)])
        check = json.loads(run(cmd + ["--segment", str(out/"a/checkpoint.bin"), str(out/"a/receipt.json"),
                                     "--segment", str(out/"b/checkpoint.bin"), str(out/"b/receipt.json"), "verify"]))
        if (check["verified"] is not True
                or (out/"b/checkpoint.bin").read_bytes() != (out/"full/checkpoint.bin").read_bytes()
                or check["checkpoint_sha256"] != "7e5d6bd44f72cd0237272b09e4b594cc96cfc52c07157d65489b5a5d697033e0"):
            raise RuntimeError("Alpha resume identity mismatch")
        shutil.copyfile(out/"b/checkpoint.bin", out/"alpha.bin")
        (out/"alpha-replay.json").write_text(json.dumps(check, indent=2) + "\n")
    result = {"schema": "crust/e2b-workbench/v1", "operation": a.operation, "deployed": False,
              "network_verification": False,
              "revision": revision.read_text().strip() if revision.is_file() else None,
              "artifacts": {f.name: artifact(f) for f in sorted(out.iterdir()) if f.is_file()}}
    (out / "runtime-receipt.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
