"""Offline gate with separately scoped compiler, SVM, proof and PQ evidence."""
import argparse
import hashlib
import importlib.metadata
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = "crust/solana-readiness/v1"
WIDE = ("native/examples/wide_expr.crust", "sbpf-wide-expr")
FINANCE = ("native/examples/finance_amm.crust", "sbpf-finance-full")


def artifact(path):
    raw = path.read_bytes()
    return {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


def exec_step(out, name, cmd):
    log = out / f"{name}.log"
    with log.open("xb") as f:
        rc = subprocess.run(cmd, cwd=ROOT, stdout=f, stderr=subprocess.STDOUT,
                            timeout=120, check=False).returncode
    if rc:
        raise RuntimeError(f"{name} failed, see {log}")
    return {"log_sha256": artifact(log)["sha256"]}


def compile_twice(out, name, profile):
    src, target = profile
    files = (out / f"{name}.so", out / f"{name}.repeat.so")
    for i, elf in enumerate(files):
        exec_step(out, f"{name}-build-{i}", [sys.executable, "-m", "crustcli", "compile",
                                           src, "--target", target, "--out", str(elf)])
    if files[0].read_bytes() != files[1].read_bytes():
        raise RuntimeError(f"{name}: nondeterministic artifact")
    return files[0], {"source": src, "source_sha256": artifact(ROOT / src)["sha256"],
                      "target": target, "deterministic": True, **artifact(files[0])}


def build(out):
    # Check up front; tests must not silently skip their runtime/provider.
    from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA44PrivateKey
    from solders.litesvm import LiteSVM
    if importlib.metadata.version("solders") != "0.29.0":
        raise RuntimeError("expected Solders 0.29.0")
    if importlib.metadata.version("cryptography") != "50.0.0":
        raise RuntimeError("expected cryptography 50.0.0")
    out = out.resolve()
    out.mkdir(exist_ok=False)
    _, wide = compile_twice(out, "wide", WIDE)
    finance_elf, finance = compile_twice(out, "finance", FINANCE)
    evidence = {
        "source_driven_wide": wide,
        "fixed_finance_profile": finance,
        "local_svm": {"scope": "wide-expression fixtures and token lifecycle local replay",
                      **exec_step(out, "litesvm", [sys.executable, "-m", "unittest", "-v",
                                                "tests.test_native_finance_builtins", "tests.test_native_dot",
                                                "tests.test_ctc1_lifecycle_walk"])},
        "lean_wallet_cap": {"scope": "fixed finance ELF, Wallet cap PCs 748–754 only",
                            "elf_sha256": finance["sha256"],
                            **exec_step(out, "lean-wallet-cap", ["bash",
                                       "native/check_wallet_artifact.sh", str(finance_elf)])},
        "detached_pq": {"scope": "offline artifact, intent and PQ registry-intent vector verification; no TxV2",
                        **exec_step(out, "pq", [sys.executable, "-m", "unittest", "-v",
                                              "tests.test_pq_attestation", "tests.test_pq_shield",
                                              "tests.test_pq_registry_verifier"])},
    }
    result = {"schema": SCHEMA, "scope": "offline development conformance, not deployment",
              "solana_endorsed": False, "broadcast": False, "edgenet_txv2_verified": False,
              "on_chain_pq_verified": False, "mainnet_ready": False, "evidence": evidence}
    (out / "receipt.json").write_text(json.dumps(result, indent=2) + "\n")
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    try:
        result = build(a.out)
    except (ImportError, OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
        p.exit(2, f"Solana readiness gate: {exc}\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
