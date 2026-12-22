#!/usr/bin/env python3
"""Check the Crust exact-in quote against Raydium cp-swap: rules, bytes and behavior.

usage: python3 -m native.raydium_quote --out-dir DIR [--cases N] [--write-vectors]

1. Lean checks native/RaydiumQuote.lean: the Crust source equals a transcription of Raydium's math.
2. Raydium's own Rust curve code, built from the pinned commit, answers every case. The compiled
   Crust program in LiteSVM, the Crust interpreter and the Lean transcription must agree with it.
3. Z3 checks the compiled bytes against the Crust source for every input.

No wallet, RPC, pool or token account is used.
"""
import argparse
import hashlib
import json
from pathlib import Path
import random
import shutil
import subprocess
import sys
import tempfile

from compiler import interp
from compiler.sbpf_wide_expr import compile_wide_expr
from native.raydium_quote_lean import translate

ROOT = Path(__file__).resolve().parents[1]
QUOTE = ROOT / "native/examples/raydium_exact_in.crust"
FEES = ROOT / "native/examples/raydium_exact_in_fees.crust"
LEAN = ROOT / "native/RaydiumQuote.lean"
CRATE = ROOT / "sdk/raydium-cpmm-reference"
VECTORS = ROOT / "native/receipts/raydium-exact-in-vectors.json"
RAYDIUM = {"repository": "https://github.com/raydium-io/raydium-cp-swap",
           "commit": "3d69122790e97cd6aff24e8ba95940793773f58c", "version": "0.2.0"}
U, RATE = (1 << 64) - 1, 10 ** 6
NAMES = ("x", "y", "gross", "trade_rate", "creator_rate", "protocol_rate", "fund_rate", "creator_on_input",
         "minimum")


class QuoteError(Exception):
    pass


def check(condition, message):
    if not condition:
        raise QuoteError(message)


# -- cases ------------------------------------------------------------------------------------

def edges():
    """Rounding and size limits, in both creator-fee modes."""
    pools = [(1, 1, 1), (1, U, 1), (U - 1, 1, 1), (U - 1, U, 1), (1, U, U - 1), (1 << 63, U, (1 << 63) - 1),
             (1000, 1000, 1), (1000, 1000, 2), (1000, 1000, 1000), (10 ** 6, 10 ** 6, 10 ** 6),
             (10 ** 9, 10 ** 9, 400), (10 ** 9, 10 ** 9, 401), (1 << 32, 1 << 32, 1 << 32),
             ((1 << 32) - 1, (1 << 32) + 1, (1 << 32) - 1), (3, U, 7), (U // 2, U // 3, U // 5),
             (4_000_000, 70_000_000_000, 10), (30_000 - 20, 10_000, 18), (20_000 - 10, 30_000, 10)]
    rates = [(0, 0), (1, 0), (0, 1), (1, 1), (2500, 0), (2500, 500), (100, 10000), (999_999, 0), (0, 999_999),
             (499_999, 500_000)]
    for x, y, gross in pools:
        for trade, creator in rates:
            for on_input in (0, 1):
                yield [x, y, gross, trade, creator, 120_000, 40_000, on_input, 0]
    for protocol, fund in ((0, 0), (RATE, 0), (0, RATE), (400_000, 600_000)):
        yield [10 ** 9, 10 ** 9, 12_345_678, 2500, 500, protocol, fund, 1, 0]


def randoms(count, seed):
    rng = random.Random(seed)
    for i in range(count):
        if i % 2:                                   # everyday sizes: products fit u64
            x, y = rng.randint(10 ** 6, 10 ** 9), rng.randint(10 ** 6, 10 ** 9)
            gross, trade = rng.randint(1000, x // 10), rng.choice((100, 500, 2500, 10_000))
            creator = rng.choice((0, 0, 500, 1000))
        else:
            bits = lambda: rng.getrandbits(rng.randint(1, 64)) or 1
            x, y = min(bits(), U - 1), bits()
            gross, trade = min(bits(), U - x), rng.randrange(RATE)
            creator = rng.randrange(RATE - trade)
            if rng.random() < 0.1:
                trade = creator = 0
        protocol = rng.randint(0, RATE)
        yield [x, y, gross, trade, creator, protocol, rng.randint(0, RATE - protocol), rng.randrange(2), 0]


def outside(count, seed):
    """Inputs outside the stated domain. Raydium cannot hold these; the kernel must refuse them."""
    rng = random.Random(seed)
    for i in range(count):
        c = next(iter(randoms(1, rng.random())))
        k = i % 5
        if k == 0:
            c[0] = 0
        elif k == 1:
            c[1] = 0
        elif k == 2:
            c[2] = U - c[0] + rng.randint(1, max(1, c[0]))
            if c[2] > U:
                c[2] = U
            if c[0] + c[2] <= U:
                continue
        elif k == 3:
            c[3] = RATE - c[4] + rng.randint(0, 5)
        else:
            c[7] = rng.randint(2, U)
        yield c


def ask(binary, cases):
    """Raydium's answers: a list of 7 numbers, or the refusal."""
    text = "".join(" ".join(map(str, c)) + "\n" for c in cases)
    lines = subprocess.run([str(binary)], input=text, capture_output=True, text=True, check=True).stdout.splitlines()
    check(len(lines) == len(cases), "the reference skipped a case")
    return [list(map(int, x.split()[1:])) if x.startswith("ok ") else x[4:] for x in lines]


def with_minimums(binary, bases):
    """Each accepted swap again at its exact output, one below and one above."""
    cases, answers = [], ask(binary, bases)
    for base, answer in zip(bases, answers):
        cases.append(base)
        if isinstance(answer, list):
            out = answer[0]
            cases += [base[:8] + [m] for m in {out - 1, out, min(out + 1, U)}]
    return cases, ask(binary, cases)


# -- the Crust side ------------------------------------------------------------------------------

def kernel_words(case):
    x, y, gross, trade, creator, _, _, on_input, minimum = case
    return [x, y, gross, trade, creator, on_input, minimum]


def interpret(module, case):
    try:
        return interp.call(module, "exact_in", *kernel_words(case))
    except interp.CrustTrap:
        return None


def compare_fees(module, namespace, case, answer):
    """The amounts Raydium records beside an accepted swap."""
    x, y, gross, trade, creator, protocol, fund, on, _ = case
    on = bool(on)

    def call(name, *args):
        value = interp.call(module, name, *args)
        check(namespace[name](*args) == value, "generated Python differs in " + name)
        return value
    fee = call("trade_fee", gross, trade, creator, on)
    got = [fee, call("fee_share", fee, protocol), call("fee_share", fee, fund),
           call("creator_fee", x, y, gross, trade, creator, on),
           call("input_reserve_after", x, gross, trade, creator, on),
           call("output_reserve_after", x, y, gross, trade, creator, on)]
    check(got == answer[1:], f"fees differ on {case}: Raydium {answer[1:]}, Crust {got}")


def check_helper(vm, image, count, seed=7):
    """The 128-bit subroutine the byte proof assumes, against big integers."""
    probe = compile_wide_expr("fn f(a: u64, b: u64, d: u64) -> u64 { muldiv(a, b, d) }")
    start = helper_start(probe)
    check(probe[start:] == image[helper_start(image):], "the quote contains a different muldiv subroutine")
    pid, rng = vm.deploy(probe), random.Random(seed)
    edge = [1, 2, 3, (1 << 32) - 1, 1 << 32, (1 << 32) + 1, (1 << 63) - 1, 1 << 63, (1 << 63) + 1, U - 1, U, RATE]
    cases = [(a, b, d) for a in edge for b in edge for d in edge + [0]]
    for _ in range(count):
        a, b, d = (rng.getrandbits(rng.randint(30, 64)) | 1 << rng.randint(28, 63) for _ in range(3))
        cases.append((a & U, b & U, d & U))
    wide = 0
    for a, b, d in cases:
        want = a * b // d if d and a * b // d <= U else None
        check(vm.run(pid, [a, b, d])[0] == want, f"muldiv({a}, {b}, {d}) is wrong")
        wide += a * b > U
    return {"cases": len(cases), "wide_products": wide, "mismatches": 0}


def helper_start(image):
    """File offset of the subroutine: the target of the first internal call."""
    for at in range(120, len(image), 8):
        if image[at] == 0x85:
            return at + 8 + 8 * int.from_bytes(image[at + 4:at + 8], "little", signed=True)
    raise QuoteError("the program never calls muldiv")


def replay(vm, cases, answers):
    """Compiled program and interpreter against Raydium's answers."""
    from compiler.codegen_py import generate_python
    source = QUOTE.read_text(encoding="utf-8")
    image, module = compile_wide_expr(source), interp.load_module(source)
    fees, namespace = interp.load_module(FEES.read_text(encoding="utf-8")), {}
    exec(generate_python(fees, {}), namespace)
    pid = vm.deploy(image)
    tally, cost = {"accepted": 0}, {"everyday": [], "wide": []}
    for case, answer in zip(cases, answers):
        ok = isinstance(answer, list)
        want = answer[0] if ok else None
        got, cu = vm.run(pid, kernel_words(case))
        check(got == want, f"{dict(zip(NAMES, case))}: Raydium {answer}, program {got}")
        check(interpret(module, case) == want, f"{case}: the interpreter differs from Raydium")
        if ok:
            compare_fees(fees, namespace, case, answer)
            net = case[2]
            cost["everyday" if net * max(case[1], RATE) <= U and all(c > 0 for c in case[:3]) else "wide"].append(cu)
        key = "accepted" if ok else "refused: " + answer
        tally[key] = tally.get(key, 0) + 1
    for case in outside(500, 11):
        check(vm.run(pid, kernel_words(case))[0] is None and interpret(module, case) is None,
              f"{case} is outside the domain but was accepted")
        tally["refused: outside the domain"] = tally.get("refused: outside the domain", 0) + 1
    units = {k: {"cases": len(v), "mean": round(sum(v) / len(v), 1), "max": max(v)} for k, v in cost.items() if v}
    return image, dict(sorted(tally.items())), units


# -- proofs --------------------------------------------------------------------------------------

def generated_section():
    text = LEAN.read_text(encoding="utf-8")
    return text.split("-- BEGIN GENERATED\n")[1].split("-- END GENERATED")[0]


def lean(cases, answers, limit=2000):
    """Check the proof file, then evaluate its transcription of Raydium on Raydium's own answers."""
    check(generated_section() == translate(QUOTE.read_text(encoding="utf-8")),
          "native/RaydiumQuote.lean no longer matches the Crust source")
    subprocess.run(["lean", "-DwarningAsError=true", str(LEAN)], check=True, cwd=ROOT)
    step = max(1, len(cases) // limit)
    rows = [(c, a[0] if isinstance(a, list) else None) for c, a in list(zip(cases, answers))[::step]]
    probe = LEAN.read_text(encoding="utf-8") + """
open Crust.RaydiumQuote in
def agrees (line : String) : Bool :=
  match (line.splitOn " ").map String.toNat! with
  | [x, y, g, t, c, p, f, on, m, ok, want] =>
    raydium x y g t c p f (on == 1) m == if ok == 1 then some want else none
  | _ => false
#eval do
  let lines := (← IO.FS.lines "rows.txt").toList
  IO.println s!"{lines.length} {lines.all agrees}"
#print axioms Crust.RaydiumQuote.kernel_eq_raydium
"""
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / "Rows.lean").write_text(probe, encoding="utf-8")
        (Path(tmp) / "rows.txt").write_text("\n".join(
            " ".join(map(str, [*c, int(a is not None), a or 0])) for c, a in rows) + "\n", encoding="utf-8")
        # Run from tmp with the repository's toolchain, which elan picks by directory.
        shutil.copy(ROOT / "lean-toolchain", tmp)
        done = subprocess.run(["lean", "Rows.lean"], cwd=tmp, capture_output=True, text=True)
    check(done.returncode == 0, "Lean could not evaluate the transcription: " + done.stdout[-500:])
    out = done.stdout.splitlines()
    check(out[0] == f"{len(rows)} true", "the Lean transcription differs from Raydium: " + out[0])
    check(out[1].endswith("depends on axioms: [propext, Classical.choice, Quot.sound]"), "unexpected axioms: " + out[1])
    return {"checker": "Lean 4.36.0", "status": "proved", "theorem": "Crust.RaydiumQuote.kernel_eq_raydium",
            "also": ["minimum_boundary", "product_kept"],
            "scope": "the Crust source equals the Lean transcription of Raydium's math, on Domain",
            "transcription_checked_on_raydium_answers": len(rows)}


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--out-dir", type=Path, required=True)
    p.add_argument("--cases", type=int, default=12000, help="random swaps, before the minimum-output variants")
    p.add_argument("--write-vectors", action="store_true", help="refresh the committed test vectors")
    a = p.parse_args()
    missing = [t for t in ("cargo", "lean", "git") if not shutil.which(t)]
    try:
        import z3  # noqa: F401
        from solders import __version__ as solders
        from native.wide_expr_bench import VM
        from verify.wide_expr import prove
    except ImportError as e:
        missing.append(str(e.name))
    if missing:
        sys.exit("missing: " + ", ".join(missing) + " (see docs/raydium-quote.md)")
    a.out_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run(["cargo", "build", "--release", "--locked", "--quiet"], cwd=CRATE, check=True)
    binary = CRATE / "target/release/raydium-cpmm-reference"
    cases, answers = with_minimums(binary, [*edges(), *randoms(a.cases, 2026)])
    print(f"reference {len(cases)} cases answered by raydium-cp-swap {RAYDIUM['commit'][:7]}")
    if a.write_vectors:
        few, said = with_minimums(binary, [*edges(), *randoms(200, 5)])
        VECTORS.write_text(json.dumps({"raydium": RAYDIUM, "fields": NAMES, "result": [
            "output", "trade_fee", "protocol_fee", "fund_fee", "creator_fee", "input_reserve_after",
            "output_reserve_after"], "cases": "\n".join(" ".join(map(str, c)) + " | " + (
                " ".join(map(str, r)) if isinstance(r, list) else r) for c, r in zip(few, said)).split("\n")},
            indent=0) + "\n", encoding="utf-8")
    vm = VM()
    image, tally, units = replay(vm, cases, answers)
    print(f"replay    {sum(tally.values())} cases match in LiteSVM and the interpreter")
    helper = check_helper(vm, image, 20000)
    rules = lean(cases, answers)
    print("rules     source proved equal to Raydium's math on the stated domain")
    proof = prove(QUOTE.read_text(encoding="utf-8"), image)
    print(f"binary    {len(image)} bytes proved against the source on all {proof['result']['paths']} paths")
    (a.out_dir / "raydium_exact_in.so").write_bytes(image)
    digest = lambda path: hashlib.sha256(path.read_bytes()).hexdigest()
    receipt = {
        "schema": "crust/protocol-replay/v1",
        "protocol": "Raydium cp-swap exact-in quote",
        "instructions": {"quote": "the pricing step of swap_base_input"},
        "reference": {**RAYDIUM, "called": "CurveCalculator::swap_base_input, compiled for the host",
                      "repeated_in_harness": "the zero-output and minimum-output checks that follow it"},
        "crust": {"sources": {q.name: digest(q) for q in (QUOTE, FEES)}},
        "binary": [{"file": "raydium_exact_in.so", "bytes": len(image),
                    "sha256": hashlib.sha256(image).hexdigest()}],
        "rules_proof": rules,
        "binary_proof": {k: v for k, v in proof.items() if k != "result"} | {
            "result": {k: v for k, v in proof["result"].items() if k != "seconds"}},
        "runtimes": [{"runtime": f"LiteSVM (solders {solders})", "passed": True, "outcomes": tally,
                      "fee_amounts_compared": tally["accepted"], "compute_units": units,
                      "muldiv_subroutine": helper}],
        "domain": "0 < x, 0 < y < 2^64, x + gross < 2^64, trade + creator rate below 100%, protocol and "
                  "fund rates at most 100%, as Raydium's config instructions require",
        "execution": {
            "real": ["Raydium's own curve and fee code, on the host", "the exact Crust ELF above, in LiteSVM"],
            "seeded": ["reserves, rates and amounts are given as numbers, not read from a pool"],
            "mocked": []},
        "not_covered": ["Raydium's deployed program, or its code compiled to sBPF", "exact-out swaps",
                        "Token-2022 transfer fees", "pool accounts, status, open time and token transfers"],
        "not_claimed": ["a proof of Raydium's Rust code: the Lean transcription was written by hand and tested",
                        "a proof of the 128-bit muldiv subroutine: it was tested",
                        "a compute comparison with Raydium", "a deployment", "a security audit",
                        "endorsement by Raydium"],
    }
    (a.out_dir / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(f"receipt   {a.out_dir / 'receipt.json'}")


if __name__ == "__main__":
    main()
