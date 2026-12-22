#!/usr/bin/env python3
"""Build, prove and replay the checked Token-2022 payout splitter.

usage: python3 -m native.token2022_payout --out-dir DIR [--validator PATH] [--no-agave]

1. Lean proves that the Crust check accepts exactly the right split and that no unit is lost.
2. Z3 proves the compiled check against its Crust source.
3. The Rust math generated from Crust is compared with the Crust interpreter.
4. The Rust app sends real payouts through the Token-2022 program, in LiteSVM and, when
   solana-test-validator is available, on a local Agave validator.

No wallet or public RPC is used. All keys are fixed test keys inside the local runtimes.
"""
import argparse
import hashlib
import json
from pathlib import Path
import random
import shutil
import subprocess
import sys

from compiler import interp
from compiler.codegen_rust import generate_rust
from compiler.sbpf_wide_expr import compile_wide_expr
from native.raydium_quote_lean import translate

ROOT = Path(__file__).resolve().parents[1]
CHECK = ROOT / "native/examples/payout_check.crust"
RULES = ROOT / "native/examples/payout_rules.crust"
LEAN = ROOT / "native/PayoutSplit.lean"
CRATE = ROOT / "sdk/token-2022-payout"
RECEIPT = ROOT / "native/receipts/token-2022-payout.json"
U = (1 << 64) - 1


class PayoutError(Exception):
    pass


def check(condition, message):
    if not condition:
        raise PayoutError(message)


def generated_lean():
    return LEAN.read_text(encoding="utf-8").split("-- BEGIN GENERATED\n")[1].split("-- END GENERATED")[0]


def check_drift():
    check(generated_lean() == translate(CHECK.read_text(encoding="utf-8"), {10000: "d"}),
          "native/PayoutSplit.lean no longer matches payout_check.crust")
    check((CRATE / "src/math.rs").read_text(encoding="utf-8") == generate_rust(RULES.read_text(encoding="utf-8")),
          "sdk/token-2022-payout/src/math.rs no longer matches payout_rules.crust")


def math_calls(count, seed=22):
    """Calls to every rule, around the limits and at random."""
    rng, edge = random.Random(seed), [0, 1, 2, 99, 100, 101, 9999, 10000, 10001, U // 10000, U // 10000 + 1, U - 1, U]
    value = lambda: rng.choice(edge) if rng.random() < 0.5 else rng.getrandbits(rng.randint(1, 64))
    rate = lambda: rng.choice((0, 1, 100, 3333, 9999, 10000, 10001, U)) if rng.random() < 0.5 else rng.randint(0, 10000)
    for i in range(count):
        total = value()
        yield [("rates_ok", rate(), rate(), rate()), ("share", total, rate()),
               ("last_share", total, rng.randint(0, total), value() if i % 3 else 0),
               ("transfer_fee", total, rate(), value()), ("received", total, value())][i % 5]


def compare_math(binary, count=50_000):
    calls = [*math_calls(count), ("rates_ok", 3333, 3333, 3334), ("rates_ok", 0, 0, 10000)]
    text = "".join(" ".join(map(str, c)) + "\n" for c in calls)
    lines = subprocess.run([str(binary), "--math"], input=text, capture_output=True, text=True,
                           check=True).stdout.split()
    check(len(lines) == len(calls), "the Rust math skipped a call")
    module, traps = interp.load_module(RULES.read_text(encoding="utf-8")), 0
    for call, line in zip(calls, lines):
        try:
            want = str(int(interp.call(module, *call)))
        except interp.CrustTrap:
            want, traps = "trap", traps + 1
        check(line == want, f"{call}: Crust {want}, Rust {line}")
    return {"calls": len(calls), "traps": traps, "mismatches": 0}


def replay(binary, elf, validator=None):
    command = [str(binary), "--elf", str(elf)] + (["--validator", str(validator)] if validator else [])
    done = subprocess.run(command, capture_output=True, text=True, timeout=600)
    check(done.stdout, "replay failed: " + done.stderr.strip())
    report = json.loads(done.stdout)
    failed = [r for r in report["cases"] + report["app_refusals"] if not r["passed"]]
    check(done.returncode == 0 and report["passed"] and not failed, f"replay failed: {failed}")
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--out-dir", type=Path, required=True)
    p.add_argument("--validator", help="path to solana-test-validator; found on PATH by default")
    p.add_argument("--no-agave", action="store_true", help="LiteSVM only")
    a = p.parse_args()
    missing = [t for t in ("cargo", "lean") if not shutil.which(t)]
    try:
        from verify.wide_expr import prove
    except ImportError as e:
        missing.append(str(e.name))
    if missing:
        sys.exit("missing: " + ", ".join(missing) + " (see docs/token-2022-payout.md)")
    validator = None if a.no_agave else a.validator or shutil.which("solana-test-validator")
    out = a.out_dir.resolve()
    out.mkdir(parents=True, exist_ok=True)
    check_drift()
    subprocess.run(["lean", "-DwarningAsError=true", str(LEAN)], check=True, cwd=ROOT)
    print("rules     the check accepts exactly the right split, and every unit is accounted for")
    source = CHECK.read_text(encoding="utf-8")
    image = compile_wide_expr(source)
    proof = prove(source, image)
    elf = out / "payout_check.so"
    elf.write_bytes(image)
    print(f"binary    {len(image)} bytes proved against the source on all {proof['result']['paths']} paths")
    subprocess.run(["cargo", "build", "--release", "--locked", "--quiet"], cwd=CRATE, check=True)
    binary = CRATE / "target/release/token-2022-payout"
    math = compare_math(binary)
    print(f"math      {math['calls']} Rust calls match the Crust interpreter")
    runs = [replay(binary, elf)] + ([replay(binary, elf, validator)] if validator else [])
    for run in runs:
        print(f"replay    {len(run['cases'])} payouts pass on {run['runtime']}")
    if not validator:
        print("replay    Agave not run: solana-test-validator was not found or --no-agave was given")
    digest = lambda path: hashlib.sha256(path.read_bytes()).hexdigest()
    receipt = {
        "schema": "crust/protocol-replay/v1",
        "protocol": "Token-2022 checked payout splitter",
        "instructions": {"payout": "one transaction: the Crust check, then three TransferCheckedWithFee"},
        "mint_setup": {"program": "Token-2022", "extensions": ["TransferFeeConfig"], "decimals": 6,
                       "fee_basis_points": 100, "maximum_fee": 5_000_000},
        "crust": {"sources": {q.name: digest(q) for q in (CHECK, RULES)}},
        "binary": [{"file": elf.name, "bytes": len(image), "sha256": hashlib.sha256(image).hexdigest()}],
        "rules_proof": {"checker": "Lean 4.36.0", "status": "proved", "theorem": "Crust.PayoutSplit.check_accepts_iff",
                        "also": ["units_kept", "share_is_close", "last_is_close", "payout_accounts_for_every_unit"]},
        "binary_proof": {k: v for k, v in proof.items() if k != "result"} | {
            "result": {k: v for k, v in proof["result"].items() if k != "seconds"}},
        "generated_rust": {"file": "sdk/token-2022-payout/src/math.rs", **math},
        "runtimes": runs,
        "execution": {
            "real": ["the Token-2022 program bundled with each runtime", "the exact Crust check above",
                     "mint and account creation, minting, freezing and fee collection", "transaction rollback"],
            "seeded": ["lamports for the fee payer", "the check program is loaded at a fixed address"],
            "mocked": []},
        "not_covered": ["mints with any other extension: the app refuses them", "more or fewer than three recipients",
                        "paying the same payout twice: nothing here remembers an earlier payout"],
        "not_claimed": ["an on-chain program that holds or moves funds: the payer signs the transfers",
                        "on-chain proof that the transfers match the check: the app's audit compares them before signing",
                        "a proof of the Rust app or of Token-2022", "a deployment", "a security audit"],
    }
    (out / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(f"receipt   {out / 'receipt.json'}")


if __name__ == "__main__":
    main()
