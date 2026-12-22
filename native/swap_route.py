#!/usr/bin/env python3
"""Check the swap-route programs: Meteora DLMM quotes, a two-pool round trip, and settlement.

usage: python3 -m native.swap_route --out-dir DIR [--cases N]

1. Lean checks native/SwapRoute.lean: what each Crust source means, for every u64 input.
2. Z3 checks each compiled program against its source, for every input.
3. The programs run in LiteSVM and the interpreter beside a big-integer reference.
4. Single instructions are changed, and the byte checker must refuse every change that matters.

The reference is written here from Meteora's published formulas; native/meteora_compare.py checks it
against Meteora's client. Meteora's, Raydium's and Jupiter's on-chain programs are not run. No wallet, RPC, pool or token account is used.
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
from compiler.sbpf_wide_expr import compile_wide_expr
from native.swap_route_lean import PROGRAMS, generate, source

ROOT = Path(__file__).resolve().parents[1]
LEAN = ROOT / "native/SwapRoute.lean"
U, Q64, FEE, CAP = (1 << 64) - 1, 1 << 64, 10 ** 9, 10 ** 8
THEOREMS = {"dlmm_sell_x": "sellX_eq", "dlmm_sell_y": "sellY_eq", "round_trip": "roundTrip_eq",
            "settle_swap": "settle_eq"}


class RouteError(Exception):
    pass


def check(condition, message):
    if not condition:
        raise RouteError(message)


# -- the reference: one wide price, plain integers; None is a refusal ------------------------------

def after_fee(amount, rate, scale):
    return amount - -(-amount * rate // scale)


def sell_x(gross, rate, price_hi, price_lo, bin_out, minimum):
    if rate > CAP:
        return None
    out = after_fee(gross, rate, FEE) * (price_hi * Q64 + price_lo) // Q64
    return out if 0 < out <= bin_out and out >= minimum else None


def sell_y(gross, rate, price_lo, bin_out, minimum):
    if rate > CAP or not price_lo:
        return None
    out = after_fee(gross, rate, FEE) * Q64 // price_lo
    return out if 0 < out <= bin_out and out >= minimum else None


def round_trip(x, y, spent, raydium_rate, price_hi, price_lo, bin_out, dlmm_rate, cost, minimum):
    if not (x and y and raydium_rate < 10 ** 6 and dlmm_rate <= CAP and x + spent <= U):
        return None
    net = after_fee(spent, raydium_rate, 10 ** 6)
    back = after_fee(net * y // (x + net), dlmm_rate, FEE) * (price_hi * Q64 + price_lo) // Q64
    return back - spent - cost if back <= bin_out and back >= spent + cost + minimum else None


def settle_swap(in_before, in_after, max_in, out_before, out_after, min_out):
    ok = in_before >= in_after and in_before - in_after <= max_in and out_after - out_before >= min_out
    return out_after - out_before if ok else None


REFERENCE = {"dlmm_sell_x": sell_x, "dlmm_sell_y": sell_y, "round_trip": round_trip, "settle_swap": settle_swap}


# -- cases -----------------------------------------------------------------------------------------

def bin_price(step, i):
    """Q64.64 price of bin i: (1 + step / 10000) ^ i, rounded down."""
    a, b = (10_000 + step) ** abs(i), 10_000 ** abs(i)
    return a * Q64 // b if i >= 0 else b * Q64 // a


def bases(name, count, seed):
    """Everyday cases, using real bin steps, mixed with numbers of every size."""
    rng = random.Random(f"{name} {seed}")
    word = lambda: rng.getrandbits(rng.randint(1, 64))
    step = lambda: rng.choice((1, 2, 5, 10, 20, 25, 50, 80, 100, 200, 400))
    for i in range(count):
        everyday, s = i % 2, step()
        reach = int(30_000 / s)                             # prices from about 0.05 to 20
        price = bin_price(s, rng.randint(-reach, reach)) if everyday else word() * Q64 + word()
        rate = rng.choice((0, 100_000, 1_000_000, 2_500_000, 20_000_000)) if everyday else rng.randint(0, CAP)
        gross = rng.randint(1, 10 ** 12) if everyday else word()
        if name == "dlmm_sell_x":
            if not everyday and rng.random() < .7:          # keep the output near u64 instead of far above it
                price = rng.getrandbits(rng.randint(1, max(1, 128 - gross.bit_length())))
            yield [gross, rate, price // Q64, price % Q64, U, 0]
        elif name == "dlmm_sell_y":
            price = bin_price(s, -rng.randint(1, reach)) if everyday else word()
            yield [gross, rate, price, U, 0]
        elif name == "round_trip":
            x, y = (rng.randint(10 ** 9, 10 ** 13), rng.randint(10 ** 9, 10 ** 13)) if everyday else (word(), word())
            spent = rng.randint(1, max(1, x // rng.choice((10, 1000, 100_000)))) if everyday else word() % (U - x + 1)
            fair = x * Q64 // max(1, y)                     # A per B in the first pool, then a gap
            price = min(Q64 * Q64 - 1, fair * rng.randint(9_000, 13_000) // 10_000)
            yield [x, y, spent, rng.choice((100, 500, 2500, 10_000)) if everyday else rng.randrange(10 ** 6),
                   price // Q64, price % Q64, U, rate, rng.randint(0, 10_000) if everyday else 0, 0]
        else:
            a, b = (word(), word()) if not everyday else (rng.randint(0, 10 ** 12), rng.randint(0, 10 ** 12))
            lo, hi = sorted((a, b)) if rng.random() < .9 else (a, b)
            before = word()
            yield [hi, lo, U, before, min(U, before + word()), 0]


# For each program: where its limits sit, and the value at which each limit is exactly met.
def limits(name, w, out):
    if name == "dlmm_sell_x":
        return {4: out, 5: out}
    if name == "dlmm_sell_y":
        return {3: out, 4: out}
    if name == "round_trip":
        return {6: out + w[2] + w[8], 8: out + w[8], 9: out}
    return {1: w[0], 2: w[0] - w[1], 5: out}


def edges(name):
    e = [0, 1, 2, (1 << 32) - 1, 1 << 32, (1 << 63) + 1, U - 1, U]
    if name == "dlmm_sell_x":
        for g in e:
            for r in (0, 1, CAP, CAP + 1, U):
                for p in (0, 1, (1 << 32) - 1, 1 << 32, Q64 - 1, Q64, Q64 + 1, Q64 * Q64 - 1):
                    yield [g, r, p // Q64, p % Q64, U, 0]
    elif name == "dlmm_sell_y":
        yield from ([g, r, p, U, 0] for g in e for r in (0, 1, CAP, CAP + 1, U) for p in e)
    elif name == "round_trip":
        for x in e:
            for y in e:
                for g in e:
                    for r, s in ((0, 0), (999_999, CAP), (10 ** 6, 0), (0, CAP + 1), (2500, 10 ** 6)):
                        yield [x, y, g, r, 1, 0, U, s, 0, 0]
    else:
        yield from ([a, b, m, c, d, 0] for a in e for b in e for m in (0, 1, U) for c in e for d in e)


def cases(name, count, seed=2026):
    """Each case, and each accepted one again on both sides of every limit."""
    for w in [*edges(name), *bases(name, count, seed)]:
        yield w
        out = REFERENCE[name](*w)
        if out is not None:
            for at, value in limits(name, w, out).items():
                for v in {value - 1, value, value + 1}:
                    if 0 <= v <= U:
                        yield [*w[:at], v, *w[at + 1:]]


def everyday(name, w):
    return max(w[:3]) < 1 << 44 if name in ("round_trip", "settle_swap") else w[0] < 1 << 44


# -- checks ----------------------------------------------------------------------------------------

def function(name):
    return name.removeprefix("dlmm_")


def interpret(module, name, words):
    try:
        return interp.call(module, function(name), *words)
    except interp.CrustTrap:
        return None


def replay(vm, name, image, count):
    module, pid = interp.load_module(source(name)), vm.deploy(image)
    tally, units = {"accepted": 0, "refused": 0}, []
    for w in cases(name, count):
        want = REFERENCE[name](*w)
        got, cu = vm.run(pid, w)                            # also checks that a refusal writes nothing
        check(got == want, f"{name}{tuple(w)}: expected {want}, the program gave {got}")
        check(interpret(module, name, w) == want, f"{name}{tuple(w)}: the interpreter differs")
        tally["refused" if want is None else "accepted"] += 1
        if want is not None and everyday(name, w):
            units.append(cu)
    return tally, {"cases": len(units), "mean": round(sum(units) / len(units), 1), "max": max(units)}


def mutate(image, start, stop):
    """Every program that differs in one instruction before the shared division routine."""
    for at in range(start, stop, 8):
        op, imm = image[at], int.from_bytes(image[at + 4:at + 8], "little", signed=True)
        if image[at - 8] == 0x18 or op == 0x85:             # the second half of a wide constant, or a call
            continue
        edits = [(at + 4, ((imm + 1) & 0xffffffff).to_bytes(4, "little"))] if not op & 8 or op in (0x18,) else []
        swaps = {0x0f: 0x1f, 0x1f: 0x0f, 0x3f: 0x9f, 0x9f: 0x3f, 0x2f: 0x0f, 0x2d: 0x3d, 0x25: 0x35, 0x15: 0x55,
                 0x55: 0x15, 0xa5: 0xb5, 0x1d: 0x5d}
        if op in swaps:
            edits.append((at, bytes([swaps[op]])))
        for where, new in edits:
            yield image[:where] + new + image[where + len(new):]


def break_binary(vm, name, image, cuts, stop):
    """The checker may accept an edited program only if no replay case tells it from the source."""
    from verify.wide_expr import Unproved, prove
    text = source(name)
    sample = [w for w in cases(name, 60, 9)]
    refused, accepted = 0, []
    for edited in mutate(image, 120, stop):
        try:
            prove(text, edited, timeout_ms=5000, cuts=cuts)
        except Unproved:
            refused += 1
            continue
        pid = vm.deploy(edited)
        for w in sample[::max(1, len(sample) // 1500)]:
            check(vm.run(pid, w)[0] == REFERENCE[name](*w), f"{name}: the checker accepted a wrong program on {w}")
        accepted.append(edited)
    check(refused, "no edit was refused")
    return {"edits": refused + len(accepted), "refused": refused, "accepted_and_equal_on_replay": len(accepted)}


def generated_section():
    return LEAN.read_text(encoding="utf-8").split("-- BEGIN GENERATED\n")[1].split("-- END GENERATED")[0].strip()


def lean():
    check(generated_section() == generate().strip(), "native/SwapRoute.lean no longer matches the Crust sources")
    names = [*THEOREMS.values(), "roundTrip_never_short"]
    probe = LEAN.read_text(encoding="utf-8") + "".join(f"#print axioms Crust.SwapRoute.{t}\n" for t in names)
    done = subprocess.run(["lean", "-DwarningAsError=true", "--stdin"], input=probe, cwd=ROOT, text=True,
                          capture_output=True)
    check(done.returncode == 0, "Lean refused the proofs: " + done.stdout[-800:])
    allowed = {"propext", "Classical.choice", "Quot.sound"}
    lines = done.stdout.replace("\n ", " ").splitlines()
    check(len(lines) == len(names), "unexpected Lean output")
    for line in lines:
        used = set(line.split("axioms: [")[1].rstrip("]").replace(",", " ").split())
        check(used <= allowed, "unexpected axioms: " + line)
    return {"checker": "Lean 4.36.0", "status": "proved", "theorems": ["Crust.SwapRoute." + t for t in names],
            "scope": "the exact result of each Crust source on every u64 input, refusals included"}


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--out-dir", type=Path, required=True)
    p.add_argument("--cases", type=int, default=3000, help="random cases per program, before the limit variants")
    a = p.parse_args()
    missing = [] if shutil.which("lean") else ["lean"]
    try:
        from solders import __version__ as solders
        from native.raydium_quote import check_helper, helper_start
        from native.wide_expr_bench import VM
        from verify.wide_expr import prove
    except ImportError as e:
        missing.append(str(e.name))
    if missing:
        sys.exit("missing: " + ", ".join(missing) + " (see docs/swap-route.md)")
    a.out_dir.mkdir(parents=True, exist_ok=True)
    rules = lean()
    print("rules     the meaning of all four sources is proved")
    vm, programs, helper = VM(), {}, None
    for name in PROGRAMS:
        text, cuts = source(name), []
        image = compile_wide_expr(text, cuts=cuts)
        proof = prove(text, image, cuts=cuts)
        proof["result"].pop("seconds")
        stop = len(image)
        if name != "settle_swap":
            stop = helper_start(image)
            helper = helper or check_helper(vm, image, 20000)
        tally, units = replay(vm, name, image, a.cases)
        broken = break_binary(vm, name, image, cuts, stop)
        (a.out_dir / f"{name}.so").write_bytes(image)
        programs[name] = {"source_sha256": hashlib.sha256(text.encode()).hexdigest(), "bytes": len(image),
                          "sha256": hashlib.sha256(image).hexdigest(), "binary_proof": proof["result"],
                          "replay": tally, "everyday_compute_units": units, "single_instruction_edits": broken}
        print(f"{name:12s} {len(image)} bytes proved; {sum(tally.values())} cases match; {units['mean']} CU; "
              f"{broken['refused']} of {broken['edits']} edits refused")
    receipt = {
        "schema": "crust/swap-route/v1",
        "rules_proof": rules, "binary_proof_assumes": proof["assumes"], "solver": proof["solver"],
        "programs": programs, "muldiv_subroutine": helper,
        "runtime": f"LiteSVM (solders {solders})",
        "reference": "big integers in native/swap_route.py, written from Meteora's published DLMM formulas",
        "not_covered": ["Meteora's, Raydium's and Jupiter's on-chain programs: none was run",
                        "swaps that cross bins, limit orders, and pools that take the fee from the output",
                        "transfer fees", "reading pools, moving tokens, or calling another program"],
        "not_claimed": ["a proof of the 128-bit muldiv subroutine: it was tested", "a profitable trade",
                        "a deployment", "a security audit", "endorsement by any of these teams"],
    }
    (a.out_dir / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(f"receipt   {a.out_dir / 'receipt.json'}")


if __name__ == "__main__":
    main()
