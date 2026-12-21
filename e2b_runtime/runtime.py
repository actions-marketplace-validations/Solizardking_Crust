"""Allowlisted Crust jobs and sandboxed multi-chain compiler entrypoint for E2B VMs."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

REV = "4fe90d016d94918180dcb27d664a9b391f91fbe8"
LEAN_COMMIT = "611c117bfaf7b7ae1cfcf246ce6fba31e8f509e9"
TRANSFER_SHA = "3dcd429c04de41885be6747ee3b79aa0c55a5a2dd14e0aae2d3753dea1f20793"
OPS = ("compile", "transfer", "lifecycle", "lean-model", "compile-source")
OUTPUTS = {
    "compile": ("transfer.so",),
    "transfer": ("transfer.so", "receipt.json"),
    "lifecycle": ("receipt.json",),
    "lean-model": ("lean.log",),
}
ALLOWED_SBPF_TARGETS = (
    "sbpf-token",
    "sbpf-token-supply",
    "sbpf-lifecycle",
    "sbpf-hello",
    "sbpf-counter",
    "sbpf-finance",
    "sbpf-payment",
    "sbpf-ctc1-vault",
    "sbpf-pda-cpi",
    "sbpf-canary",
    "sbpf-anton",
)
ALLOWED_CHAINS = ("solana", "bitcoin", "ethereum", "zcash", "cardano")


def run(argv, cwd):
    env = {k: v for k, v in os.environ.items() if k in ("PATH", "HOME", "LANG", "LC_ALL", "TMPDIR", "SYSTEMROOT")}
    p = subprocess.run(argv, cwd=cwd, env=env, capture_output=True, text=True, timeout=90)
    if p.returncode:
        raise RuntimeError((p.stderr or p.stdout)[-3000:])
    return p.stdout


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def perform(op: str, repo: Path, out: Path, lean: str = "lean",
            source_path: Path | None = None, target: str | None = None) -> dict:
    out.mkdir(mode=0o700, parents=False, exist_ok=False)
    pin_file = repo / ".crust-e2b-revision"
    actual_rev = pin_file.read_text().strip() if pin_file.is_file() else REV
    if op != "compile-source" and actual_rev != REV:
        raise ValueError("unexpected Crust checkout pin")
    py = sys.executable

    if op == "compile":
        run([py, "-m", "crustcli", "compile", "stdlib/token.crust", "--target", "sbpf-token",
             "--out", str(out / "transfer.so")], repo)
    elif op == "transfer":
        raw = out / "fixture"
        run([py, "-m", "native.token_quickstart", "--out-dir", str(raw)], repo)
        for name in OUTPUTS[op]:
            (raw / name).rename(out / name)
        raw.rmdir()
        obj = json.loads((out / "receipt.json").read_text())
        if (obj["transfer"]["after"] != {"source_balance": 70, "destination_balance": 80, "source_nonce": 1}
                or not obj["stale_nonce"]["accounts_unchanged"]
                or obj["stale_nonce"]["accepted"] is not False
                or obj["deployed"] is not False):
            raise ValueError("transfer fixture did not match")
    elif op == "lifecycle":
        result = run([py, "-O", "-m", "native.token_lifecycle"], repo)
        obj = json.loads(result)
        if (obj["final"]["supply"] != 65 or obj["final"]["balances"] != [45, 20]
                or obj["local_only"] is not True or obj["token_accounts_injected"] is not False
                or obj["network_writes"] is not False):
            raise ValueError("lifecycle fixture did not match")
        (out / "receipt.json").write_text(result)
    elif op == "lean-model":
        version = run([lean, "--version"], repo).strip()
        if "version 4.36.0," not in version or LEAN_COMMIT not in version:
            raise ValueError("wrong Lean checker")
        log = run([lean, "-DwarningAsError=true", "native/TokenLifecycle.lean"], repo)
        expected = {"fresh_valid", "mint_valid", "transfer_valid", "burn_valid"}
        seen = set()
        for entry in log.splitlines():
            m = re.fullmatch(
                r"'Crust\.TokenLifecycle\.(\w+)' (?:does not depend on any axioms|depends on axioms: \[([^\]]*)\])",
                entry,
            )
            if m:
                seen.add(m[1])
                if set((m[2] or "").split(", ")) - {"", "propext", "Quot.sound"}:
                    raise ValueError("unexpected axiom")
        if seen != expected or re.search(r"sorryAx|native_decide|ofReduceBool", log):
            raise ValueError("Lean audit incomplete or disallowed axiom")
        (out / "lean.log").write_text(version + "\n" + log)
    elif op == "compile-source":
        if not source_path or not source_path.is_file():
            raise ValueError("compile-source requires --source file")
        if not target:
            raise ValueError("compile-source requires --target")
        artifacts_map = {}
        if target == "sbpf-lifecycle":
            # Compose transfer + supply into native lifecycle ELF directly
            sys.path.insert(0, str(repo))
            from compiler.sbpf_lifecycle import compile_lifecycle
            supply_src = (repo / "stdlib/token_supply.crust").read_text(encoding="utf-8")
            elf = compile_lifecycle(source_path.read_text(encoding="utf-8"), supply_src)
            (out / "program.so").write_bytes(elf)
            artifacts_map["program.so"] = sha(out / "program.so")
        elif target in ALLOWED_SBPF_TARGETS:
            run([py, "-m", "crustcli", "compile", str(source_path), "--target", target,
                 "--out", str(out / "program.so")], repo)
            artifacts_map["program.so"] = sha(out / "program.so")
        elif target in ("ir-json", "python"):
            ext = "ir.json" if target == "ir-json" else "py"
            name = f"program.{ext}"
            run([py, "-m", "crustcli", "compile", str(source_path), "--target", target,
                 "--out", str(out / name)], repo)
            artifacts_map[name] = sha(out / name)
        elif target.startswith("chain:") and target.split(":", 1)[1] in ALLOWED_CHAINS:
            chain = target.split(":", 1)[1]
            pkg = out / "package"
            run([py, "-m", "crustcli", "compile", str(source_path), "--chain", chain,
                 "--out-dir", str(pkg), "--with-compact"], repo)
            for f in sorted(pkg.iterdir()):
                if f.is_file():
                    dest = out / f.name
                    f.rename(dest)
                    artifacts_map[f.name] = sha(dest)
            pkg.rmdir()
        elif target == "omni":
            pkg = out / "omni"
            run([py, "-m", "crustcli", "omni", str(source_path), "--out-dir", str(pkg)], repo)
            for f in sorted(pkg.rglob("*")):
                if f.is_file():
                    flat = f.relative_to(pkg).as_posix().replace("/", "_")
                    dest = out / flat
                    f.rename(dest)
                    artifacts_map[flat] = sha(dest)
        else:
            raise ValueError(f"unsupported target: {target}")
        receipt = dict(
            schema="crust/e2b-runtime/v1",
            operation="compile-source",
            target=target,
            crust_revision=actual_rev,
            model_kernel_checked=False,
            executable_refinement_proved=False,
            deployed=False,
            artifacts=artifacts_map,
        )
        (out / "runtime-receipt.json").write_text(json.dumps(receipt, indent=2) + "\n")
        return receipt
    else:
        raise ValueError("unknown operation")

    if op in ("compile", "transfer"):
        image = out / "transfer.so"
        if image.stat().st_size != 880 or sha(image) != TRANSFER_SHA:
            raise ValueError("transfer artifact mismatch")

    receipt = dict(
        schema="crust/e2b-runtime/v1",
        operation=op,
        crust_revision=actual_rev,
        model_kernel_checked=op == "lean-model",
        executable_refinement_proved=False,
        deployed=False,
        artifacts={name: sha(out / name) for name in OUTPUTS[op]},
    )
    (out / "runtime-receipt.json").write_text(json.dumps(receipt, indent=2) + "\n")
    return receipt


def main():
    p = argparse.ArgumentParser()
    p.add_argument("operation", choices=OPS)
    p.add_argument("--repo", type=Path, default=Path("/opt/crust"))
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--lean", default="lean")
    p.add_argument("--source", type=Path, default=None)
    p.add_argument("--target", default=None)
    a = p.parse_args()
    print(json.dumps(perform(
        a.operation,
        a.repo.resolve(),
        a.out.resolve(),
        a.lean,
        a.source.resolve() if a.source else None,
        a.target,
    )))


if __name__ == "__main__":
    main()
