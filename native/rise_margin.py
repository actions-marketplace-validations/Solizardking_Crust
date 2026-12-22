#!/usr/bin/env python3
"""Check the Phoenix perp margin programs against Rise's own Rust math.

usage: python3 -m native.rise_margin --out-dir DIR [--cases N] [--write-vectors]

1. Lean checks native/RiseMargin.lean: what each Crust source means, for every input.
2. Z3 checks each compiled program against its source, for every input.
3. Rise's `phoenix-rise-math` crate, built from a pinned commit, answers every in-range case. The
   compiled programs in LiteSVM and the interpreter must agree with it, refusals included.
4. Single instructions are changed, and the byte checker must refuse every change that matters.

Leverage between tiers is the exception: Rise uses floating point there, so its answers are compared
with the exact ones and the differences are counted. No wallet, RPC, market or account is used.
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
from native.rise_margin_lean import PROGRAMS, generate, source
from native.swap_route import mutate

ROOT = Path(__file__).resolve().parents[1]
LEAN = ROOT / "native/RiseMargin.lean"
CRATE = ROOT / "sdk/rise-margin-reference"
VECTORS = ROOT / "native/receipts/rise-margin-vectors.json"
RISE = {"repository": "https://github.com/Ellipsis-Labs/rise-public",
        "commit": "e181622f568c444ada2d2db217fa0ef49baddb6c", "crate": "phoenix-rise-math 0.21.2", "license": "MIT"}
U, M32, TICK, BPS, I63 = (1 << 64) - 1, (1 << 32) - 1, 10_000, 10_000, (1 << 63) - 1
THEOREMS = ("margin_eq", "spare_eq", "health_eq", "health_covers", "bid_eq", "leverage_eq")
SAFE, OPEN = {"Safe"}, {"Safe", "AtRisk", "Cancellable"}


class RiseError(Exception):
    pass


def check(condition, message):
    if not condition:
        raise RiseError(message)


# -- the reference in big integers; None is a refusal -----------------------------------------------

def up(n, d):
    return -(-n // d)


def initial(size, mark, tick, leverage):
    ok = max(size, mark) <= M32 and tick <= TICK and leverage and size * mark * tick <= U
    return up(size * mark * tick, leverage) if ok else None


def spare(collateral, need, buffer=0):
    return None if need is None or collateral < need + buffer else collateral - need


def rise_open(collateral, size, mark, tick, leverage, buffer):
    return spare(collateral, initial(size, mark, tick, leverage), buffer)


def rise_health(collateral, size, mark, tick, leverage, bps):
    m = initial(size, mark, tick, leverage)
    return None if m is None or bps > BPS else spare(collateral, m * bps // BPS)


def rise_bid(size, limit, mark, tick, leverage, discount):
    m = initial(size, mark, tick, leverage)
    if m is None or limit > M32 or limit < mark or discount > BPS:
        return None
    total = up(m * discount, BPS) + (limit - mark) * tick * size
    return total if total <= U else None


def rise_leverage(size_1, max_1, size_2, max_2, size):
    if not size_1 <= size <= size_2 or size_1 == size_2 or max_2 > max_1:
        return None
    return (max_1 * (size_2 - size_1) - (max_1 - max_2) * (size - size_1)) // (size_2 - size_1)


REFERENCE = {"rise_margin": initial, "rise_open": rise_open, "rise_health": rise_health, "rise_bid": rise_bid,
             "rise_leverage": rise_leverage}


# -- cases ------------------------------------------------------------------------------------------

DEFAULT_TIERS = ((10 ** 6, 20), (10 ** 7, 10), (10 ** 8, 5), (M32, 1))   # Rise's LeverageTiers::default


def market(rng, everyday):
    """size, mark, tick_size, leverage"""
    if everyday:
        return [rng.randint(1, 10 ** 6), rng.randint(100, 10 ** 6), rng.choice((1, 10, 100)), rng.randint(1, 50)]
    bits = lambda top: min(top, rng.getrandbits(rng.randint(1, top.bit_length())))
    return [bits(M32), bits(M32), bits(TICK), max(1, bits(U))]


def bases(name, count, seed):
    rng = random.Random(f"{name} {seed}")
    for i in range(count):
        everyday = i % 2 == 0
        size, mark, tick, leverage = w = market(rng, everyday)
        need = initial(*w)
        near = rng.randint(need * 3 // 10, need * 3 // 2 + 10) if need is not None else rng.getrandbits(63)
        if name == "rise_margin":
            yield w
        elif name == "rise_open":
            yield [near, *w, 0]
        elif name == "rise_health":
            yield [near, *w, rng.choice((5000, 5500, 6667)) if everyday else rng.randint(0, BPS)]
        elif name == "rise_bid":
            gap = rng.choice((0, rng.randint(0, mark // 20 + 1))) if everyday else rng.getrandbits(rng.randint(0, 32))
            yield [size, min(M32, mark + gap), mark, tick, leverage, rng.choice((BPS, 5000, 8000, rng.randint(0, BPS)))]
        elif i % 4 < 2:                                     # Rise's own default tiers
            (a, l), (b, m) = rng.choice(list(zip(DEFAULT_TIERS, DEFAULT_TIERS[1:])))
            yield [a, l, b, m, rng.randint(a + 1, b)]
        else:                                               # invented tiers, half of them at a whole-number point
            top = rng.randint(2, 100)
            low = rng.randint(1, top)
            gap = rng.randint(1, 40_000) * max(1, top - low)
            a = rng.randint(1, 10 ** 7)
            at = rng.randint(1, max(1, top - low)) * gap // max(1, top - low) if i % 8 < 4 else rng.randint(1, gap)
            yield [a, top, a + gap, low, a + at]


def edges(name):
    e, t = [0, 1, 2, 65_536, M32 - 1, M32], [0, 1, TICK]
    small = [[s, p, k, l] for s in e for p in e for k in t for l in (1, 3, U)]
    if name == "rise_margin":
        yield from small
    elif name in ("rise_open", "rise_health"):
        for w in small:
            for c in (0, 1, 1 << 40, I63):
                yield [c, *w, 0] if name == "rise_open" else [c, *w, 5000]
    elif name == "rise_bid":
        for s, p, k, l in small:
            yield from ([s, q, p, k, l, d] for q in (p, min(M32, p + 1), M32) for d in (0, 1, BPS))
    else:
        for a in (1, 100, 1 << 31):
            for g in (1, 3, 10):
                yield from ([a, y, a + g, z, a + k] for y, z in ((1, 1), (20, 10), (100, 1)) for k in range(1, g + 1))


def cases(name, count, seed=2026):
    """In-range cases, and the accepted ones again on both sides of each limit."""
    for w in [*edges(name), *bases(name, count, seed)]:
        yield w
        out = REFERENCE[name](*w)
        if out is not None and name in ("rise_open", "rise_health"):
            yield from ([w[0] - out + d, *w[1:]] for d in (-1, 0, 1) if 0 <= w[0] - out + d <= I63)


def outside(name, count, seed=11):
    """Values Rise's types cannot hold, and the caller's own buffer. Rise is not asked about these."""
    for w in bases(name, count, seed):
        if name == "rise_leverage":
            a, l, b, m, x = w
            yield from ([a, l, b, m, a - 1], [a, l, b, m, b + 1], [a, l, a, m, a], [a, m, b, l + 1, x], [b, l, a, m, x])
            continue
        at = {"rise_margin": 0, "rise_bid": 0}.get(name, 1)
        for i, v in ((at, M32 + 1), (at + 1, M32 + 1), (at + (3 if name == "rise_bid" else 2), TICK + 1),
                     (at + (4 if name == "rise_bid" else 3), 0)):
            yield [*w[:i], v, *w[i + 1:]]
        if name in ("rise_health", "rise_bid"):
            yield [*w[:5], BPS + 1]
        if name == "rise_bid" and w[2]:
            yield [w[0], w[2] - 1, *w[2:]]
        out = REFERENCE[name](*w)
        if name == "rise_open" and out is not None:
            yield from ([*w[:5], b] for b in (out, out + 1))


# -- Rise --------------------------------------------------------------------------------------------

def question(name, w):
    if name == "rise_open":                                 # Safe means the initial margin is covered
        return ["health", *w[:5], 5000]
    return [name.removeprefix("rise_"), *w]


def ask(binary, name, asked):
    text = "".join(" ".join(map(str, question(name, w))) + "\n" for w in asked)
    lines = subprocess.run([str(binary)], input=text, capture_output=True, text=True, check=True).stdout.splitlines()
    check(len(lines) == len(asked), "the reference skipped a case")
    return lines


def agrees(name, w, answer, got):
    """The outcome of one case, or None when Rise and Crust differ."""
    if answer == "panic":
        return "refused: past u64" if got is None else None
    if name in ("rise_margin", "rise_bid"):
        return "same margin" if got == int(answer) else None
    if name == "rise_leverage":
        gap = None if got is None else got - int(answer)
        return {0: "same leverage", 1: "Rise one lower"}.get(gap)
    line, tier = answer.split()
    if name == "rise_open":
        return ("allowed" if got is not None else "refused: not Safe") if (tier in SAFE) == (got is not None) else None
    if (tier in OPEN) != (got is not None) or got is not None and w[0] - got != int(line):
        return None
    return "above the line" if got is not None else "refused: " + tier


def interpret(module, name, words):
    try:
        return interp.call(module, name.removeprefix("rise_"), *words)
    except interp.CrustTrap:
        return None


def everyday(name, w):
    return w[-1] <= M32 if name == "rise_leverage" else max(w) < 1 << 44


def replay(vm, name, image, asked, answers):
    module, pid = interp.load_module(source(name)), vm.deploy(image)
    tally, units = {}, []

    def run(w):
        got, cu = vm.run(pid, w)                            # also checks that a refusal writes nothing
        check(got == REFERENCE[name](*w) == interpret(module, name, w), f"{name}{w}: Crust disagrees with itself")
        return got, cu
    for w, answer in zip(asked, answers):
        got, cu = run(w)
        kind = agrees(name, w, answer, got)
        check(kind, f"{name}{w}: Rise {answer}, Crust {got}")
        tally[kind] = tally.get(kind, 0) + 1
        if got is not None and everyday(name, w):
            units.append(cu)
    extra = [run(w)[0] for w in outside(name, 200)]
    return dict(sorted(tally.items())), {"cases": len(extra), "refused": extra.count(None)}, {
        "cases": len(units), "mean": round(sum(units) / len(units), 1), "max": max(units)}


def leverage_gaps(binary, count=200_000):
    """How often Rise's floating point differs from the exact answer, by kind of tier."""
    groups = {"Rise's default tiers": [], "invented tiers, at a whole-number point": [],
                                      "invented tiers, anywhere": []}
    keys = list(groups)
    for w in bases("rise_leverage", count, 77):
        default = tuple(w[:2]) in DEFAULT_TIERS and tuple(w[2:4]) in DEFAULT_TIERS
        whole = (w[1] - w[3]) * (w[4] - w[0]) % (w[2] - w[0]) == 0
        groups[keys[0] if default else keys[1] if whole else keys[2]].append(w)
    for (a, l), (b, m) in zip(DEFAULT_TIERS, DEFAULT_TIERS[1:]):
        for k in range(l - m + 1):                          # every default whole-number point and its neighbors
            x = a + k * (b - a) // (l - m)
            groups[keys[0]] += [[a, l, b, m, y] for y in (x - 1, x, x + 1) if a < y <= b]
    out = {}
    for name, asked in groups.items():
        gaps = [rise_leverage(*w) - int(r) for w, r in zip(asked, ask(binary, "rise_leverage", asked))]
        check(set(gaps) <= {0, 1}, "Rise allowed more leverage than the exact answer")
        out[name] = {"cases": len(asked), "same": gaps.count(0), "rise_one_lower": gaps.count(1)}
    return out


# -- proofs and edits --------------------------------------------------------------------------------

def break_binary(vm, name, image, cuts, stop):
    from verify.wide_expr import Unproved, prove
    text, refused, kept = source(name), 0, 0
    sample = [*cases(name, 200, 9), *outside(name, 60, 9)]
    sample = sample[::max(1, len(sample) // 1500)]
    for edited in mutate(image, 120, stop):
        try:
            prove(text, edited, timeout_ms=5000, cuts=cuts)
        except Unproved:
            refused += 1
            continue
        pid = vm.deploy(edited)
        for w in sample:
            check(vm.run(pid, w)[0] == REFERENCE[name](*w), f"{name}: the checker accepted a wrong program on {w}")
        kept += 1
    check(refused, "no edit was refused")
    return {"edits": refused + kept, "refused": refused, "accepted_and_equal_on_replay": kept}


def generated_section():
    return LEAN.read_text(encoding="utf-8").split("-- BEGIN GENERATED\n")[1].split("-- END GENERATED")[0].strip()


def lean():
    check(generated_section() == generate().strip(), "native/RiseMargin.lean no longer matches the Crust sources")
    probe = LEAN.read_text(encoding="utf-8") + "".join(f"#print axioms Crust.RiseMargin.{t}\n" for t in THEOREMS)
    done = subprocess.run(["lean", "-DwarningAsError=true", "--stdin"], input=probe, cwd=ROOT, text=True,
                          capture_output=True)
    check(done.returncode == 0, "Lean refused the proofs: " + done.stdout[-800:])
    lines = done.stdout.replace("\n ", " ").splitlines()
    check(len(lines) == len(THEOREMS), "unexpected Lean output")
    for line in lines:
        used = set(line.split("axioms: [")[1].rstrip("]").replace(",", " ").split())
        check(used <= {"propext", "Classical.choice", "Quot.sound"}, "unexpected axioms: " + line)
    return {"checker": "Lean 4.36.0", "status": "proved", "theorems": ["Crust.RiseMargin." + t for t in THEOREMS],
            "scope": "the exact result of each Crust source on every input, refusals included"}


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--out-dir", type=Path, required=True)
    p.add_argument("--cases", type=int, default=4000, help="random cases per program, before the limit variants")
    p.add_argument("--write-vectors", action="store_true", help="refresh the committed answers")
    a = p.parse_args()
    missing = [t for t in ("cargo", "lean", "git") if not shutil.which(t)]
    try:
        from solders import __version__ as solders
        from native.raydium_quote import check_helper, helper_start
        from native.wide_expr_bench import VM
        from verify.wide_expr import prove
    except ImportError as e:
        missing.append(str(e.name))
    if missing:
        sys.exit("missing: " + ", ".join(missing) + " (see docs/rise-margin.md)")
    a.out_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run(["cargo", "build", "--release", "--locked", "--quiet"], cwd=CRATE, check=True)
    binary = CRATE / "target/release/rise-margin-reference"
    rules = lean()
    print("rules     the meaning of all five sources is proved")
    vm, programs, helper = VM(), {}, None
    for name in PROGRAMS:
        text, cuts = source(name), []
        image = compile_wide_expr(text, cuts=cuts)
        proof = prove(text, image, cuts=cuts)
        proof["result"].pop("seconds")
        helper = helper or check_helper(vm, image, 20000)
        asked = list(cases(name, a.cases))
        tally, extra, units = replay(vm, name, image, asked, ask(binary, name, asked))
        broken = break_binary(vm, name, image, cuts, helper_start(image))
        (a.out_dir / f"{name}.so").write_bytes(image)
        programs[name] = {"source_sha256": hashlib.sha256(text.encode()).hexdigest(), "bytes": len(image),
                          "sha256": hashlib.sha256(image).hexdigest(), "binary_proof": proof["result"],
                          "beside_rise": tally, "not_asked_of_rise": extra, "everyday_compute_units": units,
                          "single_instruction_edits": broken}
        print(f"{name:14s} {len(image)} bytes proved; {len(asked)} cases beside Rise; {units['mean']} CU; "
              f"{broken['refused']} of {broken['edits']} edits refused")
    gaps = leverage_gaps(binary)
    print("leverage  " + "; ".join(f"{k}: {v['rise_one_lower']} of {v['cases']} one lower" for k, v in gaps.items()))
    if a.write_vectors:
        rows = {}
        for name in PROGRAMS:
            few = list(cases(name, 120, 5))
            few = few[::max(1, len(few) // 300)]
            rows[name] = [" ".join(map(str, w)) + " | " + r for w, r in zip(few, ask(binary, name, few))]
        VECTORS.write_text(json.dumps({"rise": RISE, "cases": rows}, indent=0) + "\n", encoding="utf-8")
    receipt = {
        "schema": "crust/rise-margin/v1", "reference": RISE, "rules_proof": rules,
        "binary_proof_assumes": proof["assumes"], "solver": proof["solver"], "programs": programs,
        "leverage_between_tiers": gaps, "muldiv_subroutine": helper, "runtime": f"LiteSVM (solders {solders})",
        "not_covered": ["Phoenix's on-chain program: only its published client math was run",
                        "funding, profit and loss, several markets, spot collateral and withdrawals",
                        "asks, reduce-only orders, more than one order, and orders beside a position",
                        "choosing the tier: the caller supplies the leverage",
                        "reading accounts, placing orders, or moving money"],
        "not_claimed": ["a proof of Rise's Rust code: it was tested beside Crust",
                        "a proof of the 128-bit muldiv subroutine: it was tested", "a compute comparison with Phoenix",
                        "a deployment", "a security audit", "endorsement by Ellipsis Labs"],
    }
    (a.out_dir / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(f"receipt   {a.out_dir / 'receipt.json'}")


if __name__ == "__main__":
    main()
