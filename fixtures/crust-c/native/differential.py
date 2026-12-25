#!/usr/bin/env python3
"""Differential runner for the native Crust ports in this directory.

Compares three evaluations of each fixture on the same inputs:

- the native Crust port, evaluated through the Lean model module the
  compiler generates for its spec (the model's own semantics);
- the C reference (capped_debit.c, swap_quote_fixed.c), compiled with
  gcc and run on the inputs;
- the mathematical spec from the fixture's spec.json, computed here
  with unbounded integers.

The port and the fixed C must agree with the spec on every input in
the spec's domain. The wrapping C kernel (swap_quote_buggy.c) is run
as a control: it must disagree with the spec, at the refutation
witness in particular, or the comparison is not exercising anything.

This is testing on generated inputs, not a proof. The proofs are the
obligations in the receipts; this runner only checks that the port,
the C reference and the spec describe the same function on the
inputs tried.

Usage: python3 fixtures/crust-c/native/differential.py [--out PATH]
Needs gcc and the Lean named by CRUST_LEAN (default ~/.elan/bin/lean).
"""
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
FIXTURES = ROOT / "fixtures" / "crust-c"
sys.path.insert(0, str(ROOT))

from chains import get_chain  # noqa: E402
from compiler.codegen_lean import generate_module  # noqa: E402
from compiler.spec import check_spec, parse_spec_source  # noqa: E402
from crust_c.spec import load_spec  # noqa: E402

U64 = 1 << 64
SEED = 20261224

DEBIT_DRIVER = r"""
#include <stdint.h>
#include <stdio.h>
uint64_t capped_debit(uint64_t balance, uint64_t amount);
int main(void) {
    unsigned long long b, a;
    while (scanf("%llu %llu", &b, &a) == 2)
        printf("%llu\n", (unsigned long long)capped_debit(b, a));
    return 0;
}
"""

QUOTE_DRIVER = r"""
#include <stdint.h>
#include <stdio.h>
uint64_t swap_quote(uint64_t amount_in, uint64_t reserve_in, uint64_t reserve_out);
int main(void) {
    unsigned long long a, ri, ro;
    while (scanf("%llu %llu %llu", &a, &ri, &ro) == 3)
        printf("%llu\n", (unsigned long long)swap_quote(a, ri, ro));
    return 0;
}
"""


def find_lean():
    configured = os.environ.get("CRUST_LEAN")
    if configured:
        return configured
    elan = Path.home() / ".elan" / "bin" / "lean"
    if elan.is_file():
        return str(elan)
    return shutil.which("lean")


def lean_eval(spec_path, fn, cases):
    """Evaluate `fn` from the spec's generated Lean module on each case."""
    spec = check_spec(parse_spec_source(spec_path.read_text(encoding="utf-8")))
    module = generate_module(spec, get_chain(spec.chain))
    lines = [module, ""]
    for case in cases:
        lines.append(f"#eval ({fn} {' '.join(str(v) for v in case)})")
    with tempfile.TemporaryDirectory(prefix="crust-native-diff-") as tmp:
        path = Path(tmp) / "harness.lean"
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        done = subprocess.run([find_lean(), str(path)], capture_output=True,
                              text=True, timeout=900)
    if done.returncode != 0:
        raise SystemExit(f"lean evaluation of {spec_path.name} failed:\n{done.stderr}")
    values = [int(line) for line in done.stdout.splitlines() if line.strip()]
    if len(values) != len(cases):
        raise SystemExit(f"lean returned {len(values)} values for {len(cases)} cases")
    return values


def c_eval(tmp, name, source, driver, cases):
    """Compile a C fixture with a stdin driver and evaluate it on cases."""
    src = Path(tmp) / f"{name}.c"
    drv = Path(tmp) / f"{name}_driver.c"
    exe = Path(tmp) / name
    src.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    drv.write_text(driver, encoding="utf-8")
    subprocess.run(["gcc", "-O2", "-std=c11", "-o", str(exe), str(drv), str(src)],
                   check=True, capture_output=True, text=True)
    feed = "".join(" ".join(str(v) for v in case) + "\n" for case in cases)
    done = subprocess.run([str(exe)], input=feed, capture_output=True, text=True)
    if done.returncode != 0:
        raise SystemExit(f"C reference {name} exited {done.returncode}: {done.stderr}")
    values = [int(line) for line in done.stdout.splitlines() if line.strip()]
    if len(values) != len(cases):
        raise SystemExit(f"C reference {name} returned {len(values)} values for {len(cases)} cases")
    return values


def debit_spec(balance, amount):
    return balance if amount > balance else balance - amount


def quote_spec(amount_in, reserve_in, reserve_out):
    """The spec.json rule, or None outside the spec's domain."""
    if amount_in * 3 >= U64:
        return None
    net = amount_in - amount_in * 3 // 1000
    if reserve_in + net == 0:
        return None
    return net * reserve_out // (reserve_in + net)


def debit_cases():
    witnesses = [(w["balance"], w["amount"]) for w in
                 load_spec(FIXTURES / "capped_debit" / "spec.json")["witnesses"]]
    edge = [0, 1, 2, 250, 999, 1000, 1001, (1 << 32) - 1, 1 << 32,
            (1 << 63) - 1, 1 << 63, U64 - 2, U64 - 1]
    grid = [(b, a) for b in edge for a in edge]
    rng = random.Random(SEED)
    randoms = [(rng.randrange(U64), rng.randrange(U64)) for _ in range(300)]
    seen, cases = set(), []
    for case in witnesses + grid + randoms:
        if case not in seen:
            seen.add(case)
            cases.append(case)
    return cases


def quote_cases():
    witnesses = [(w["amount_in"], w["reserve_in"], w["reserve_out"]) for w in
                 load_spec(FIXTURES / "swap_quote" / "spec.json")["witnesses"]]
    witnesses.append((1_000_000_000, 10_000_000_000, 10_000_000_000))  # the nearby non-wrapping input
    amounts = [0, 1, 3, 999, 1000, 1001, 10 ** 6, 10 ** 9, 10 ** 10,
               1 << 32, 1 << 40, 1 << 53, (U64 - 1) // 3]
    reserves = [0, 1, 1000, 10 ** 9, 10 ** 10, 1 << 32, 1 << 63, U64 - 1]
    grid = [(a, ri, ro) for a in amounts for ri in reserves for ro in reserves]
    rng = random.Random(SEED + 1)
    randoms = []
    for i in range(400):
        if i % 2:
            # Engineered so net * reserve_out often exceeds 2^64: the widened path.
            randoms.append((rng.randrange(1 << 32, (U64 - 1) // 3),
                            rng.randrange(U64), rng.randrange(1 << 32, U64)))
        else:
            randoms.append((rng.randrange((U64 - 1) // 3), rng.randrange(U64), rng.randrange(U64)))
    seen, cases = set(), []
    for case in witnesses + grid + randoms:
        if case not in seen and quote_spec(*case) is not None:
            seen.add(case)
            cases.append(case)
    return cases


def compare(label, port, cref, spec):
    bad = [(case, p, c, s) for case, p, c, s in zip(port[0], port[1], cref, spec) if not (p == c == s)]
    return {"function": label, "cases": len(spec), "disagreements": len(bad),
            "first_disagreement": ({"inputs": bad[0][0], "port": bad[0][1], "c": bad[0][2],
                                    "spec": bad[0][3]} if bad else None)}


def main():
    out_path = None
    if "--out" in sys.argv:
        out_path = Path(sys.argv[sys.argv.index("--out") + 1])
    if not shutil.which("gcc"):
        raise SystemExit("gcc is required for the C reference evaluation")
    if not find_lean():
        raise SystemExit("Lean is required (set CRUST_LEAN)")

    dcases = debit_cases()
    dport = lean_eval(HERE / "capped_debit.crust", "debit", dcases)
    with tempfile.TemporaryDirectory(prefix="crust-native-diff-") as tmp:
        dc = c_eval(tmp, "capped_debit", FIXTURES / "capped_debit" / "capped_debit.c",
                    DEBIT_DRIVER, dcases)
        qcases = quote_cases()
        qport = lean_eval(HERE / "swap_quote.crust", "quote", qcases)
        qfixed = c_eval(tmp, "swap_quote_fixed", FIXTURES / "swap_quote" / "swap_quote_fixed.c",
                        QUOTE_DRIVER, qcases)
        # The wrapping kernel divides by (reserve_in + net) mod 2^64, which
        # can be zero on inputs where the spec's own denominator is not;
        # compiled C traps there (SIGFPE) instead of returning a value.
        # The control is only run where it returns at all.
        buggies = [case for case in qcases
                   if (case[1] + (case[0] - case[0] * 3 // 1000)) % U64 != 0]
        qbuggy = c_eval(tmp, "swap_quote_buggy", FIXTURES / "swap_quote" / "swap_quote_buggy.c",
                        QUOTE_DRIVER, buggies)

    dspec = [debit_spec(*case) for case in dcases]
    qspec = [quote_spec(*case) for case in qcases]
    debit = compare("capped_debit", (dcases, dport), dc, dspec)
    quote = compare("swap_quote", (qcases, qport), qfixed, qspec)

    witness = (10_000_000_000, 1_000_000_000, 10_000_000_000)
    wi = qcases.index(witness)
    bspec = [quote_spec(*case) for case in buggies]
    control = {
        "function": "swap_quote_buggy (control)",
        "cases": len(buggies),
        "excluded_wrapped_denominator_zero": len(qcases) - len(buggies),
        "disagreements_with_spec": sum(1 for c, s in zip(qbuggy, bspec) if c != s),
        "witness": {"inputs": witness, "c_output": qbuggy[buggies.index(witness)],
                    "spec_output": qspec[wi], "port_output": qport[wi]},
    }
    widened = sum(1 for a, ri, ro in qcases
                  if (a - a * 3 // 1000) * ro >= U64)
    result = {
        "schema": "crust-c/native-differential/v1",
        "seed": SEED,
        "fidelity": "model-level",
        "note": "Testing on generated inputs, not a proof. The buggy C kernel's "
                "disagreement with the spec is by design; the spec, never the "
                "buggy output, is the ground truth.",
        "capped_debit": debit,
        "swap_quote": quote,
        "swap_quote_widened_cases": widened,
        "control": control,
    }
    result["passed"] = (debit["disagreements"] == 0 and quote["disagreements"] == 0
                        and control["disagreements_with_spec"] > 0
                        and control["witness"]["c_output"] == 680608899
                        and control["witness"]["spec_output"] == 9088422971
                        and control["witness"]["port_output"] == 9088422971)
    payload = json.dumps(result, indent=2) + "\n"
    if out_path:
        out_path.write_text(payload, encoding="utf-8")
    sys.stdout.write(payload)
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
