#!/usr/bin/env python3
"""Differential runner for the fee-split fixture.

Compares fee_split.c with the mathematical spec, computed here with unbounded
integers, on the spec's witnesses, a grid of boundary values and seeded random
inputs. The C runs three ways: Crust's interpreter, and the compiler named gcc
at -O0, -O2 and -O0 with UBSan. fee_split_floors_both.c runs as a control: it
must lose exactly one unit when the share does not divide evenly, and nothing
otherwise.

This is testing on the inputs tried, not a proof. The proofs are the
obligations in the receipts, and they are about Crust's C model.

Usage: python3 fixtures/crust-c/fee_split/differential.py [--random N] [--seed S] [--out FILE]
"""
import argparse
import json
import random
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from crust_c.canon import sha256_bytes  # noqa: E402
from crust_c.frontend import lower_text  # noqa: E402
from crust_c.replay import find_gcc, gcc_version  # noqa: E402
from crust_c.semantics import evaluate  # noqa: E402
from crust_c.spec import load_spec  # noqa: E402

U64 = 1 << 64
GOOD, BROKEN = HERE / "fee_split.c", HERE / "fee_split_floors_both.c"
LANES = {"O0": ["-O0"], "O2": ["-O2"],
         "O0+ubsan": ["-O0", "-fsanitize=undefined", "-fno-sanitize-recover=undefined"]}
AMOUNTS = (0, 1, 2, 3, 9999, 10000, 10001, (1 << 32) - 1, 1 << 32, U64 // 10000, U64 // 10000 + 1,
           (1 << 63) - 1, 1 << 63, U64 - 2, U64 - 1)
RATES = (0, 1, 2, 2500, 3333, 5000, 9998, 9999, 10000, 10001, 10002, 20000,
         (1 << 32) - 1, 1 << 32, (1 << 63) - 1, 1 << 63, U64 - 2, U64 - 1)
DRIVER = r"""
#include <stdint.h>
#include <stdio.h>
unsigned __int128 fee_split(uint64_t amount, uint64_t bps);
int main(void) {
    unsigned long long a, b;
    while (scanf("%llu %llu", &a, &b) == 2) {
        unsigned __int128 r = fee_split(a, b);
        printf("%llu %llu\n", (unsigned long long)(r >> 64), (unsigned long long)r);
    }
    return 0;
}
"""


def spec(amount, bps):
    """(share, remainder) in unbounded integers."""
    share = min(amount, amount * bps // 10000)
    return share, amount - share


def cases(count, seed):
    witnesses = [(w["amount"], w["bps"]) for w in load_spec(HERE / "spec.json")["witnesses"]]
    rng = random.Random(seed)
    # Amounts of every size. Three rates in four are at or near the cap or below it.
    drawn = [(rng.getrandbits(rng.randint(1, 64)),
              rng.randrange(10002) if rng.randrange(4) else rng.getrandbits(rng.randint(1, 64)))
             for _ in range(count)]
    return list(dict.fromkeys(witnesses + [(a, b) for a in AMOUNTS for b in RATES] + drawn))


def compiled(gcc, folder, source, flags, feed, count):
    main, exe = folder / "driver.c", folder / "driver"
    main.write_text(DRIVER, encoding="utf-8")
    subprocess.run([gcc, "-std=c11", *flags, "-o", str(exe), str(main), str(source)],
                   check=True, capture_output=True, text=True)
    done = subprocess.run([str(exe)], input=feed, capture_output=True, text=True)
    rows = [tuple(map(int, line.split())) for line in done.stdout.splitlines()]
    if done.returncode or done.stderr or len(rows) != count:
        raise SystemExit(f"{source.name} stopped after {len(rows)} of {count} cases: {done.stderr[:400]}")
    return rows


def run(count=2000, seed=1):
    gcc = find_gcc()
    if gcc is None:
        raise SystemExit("gcc not found")
    inputs = cases(count, seed)
    want = [spec(a, b) for a, b in inputs]
    feed = "".join(f"{a} {b}\n" for a, b in inputs)
    ir = lower_text(GOOD.read_text(encoding="utf-8"))
    got = {"interpreter": [divmod(evaluate(ir, "fee_split", {"amount": a, "bps": b}), U64) for a, b in inputs]}
    with tempfile.TemporaryDirectory(prefix="crust-c-fee-") as tmp:
        for lane, flags in LANES.items():
            got[lane] = compiled(gcc, Path(tmp), GOOD, flags, feed, len(inputs))
        broken = compiled(gcc, Path(tmp), BROKEN, LANES["O2"], feed, len(inputs))
    wrong = {lane: sum(g != w for g, w in zip(rows, want)) for lane, rows in got.items()}
    uneven = [b < 10000 and a * b % 10000 != 0 for a, b in inputs]
    unexpected = sum((share, rest + lost) != w for (share, rest), lost, w in zip(broken, uneven, want))
    return {
        "schema": "crust/c-fee-split-differential/v1",
        "result": {
            "seed": seed,
            "random_draws": count,
            "cases": len(inputs),
            "cases_sha256": sha256_bytes(feed.encode("ascii")),
            "fixtures_sha256": {p.name: sha256_bytes(p.read_bytes()) for p in (GOOD, BROKEN)},
            "saturated_cases": sum(b > 10000 for _, b in inputs),
            "product_at_or_past_2_64": sum(a * b >= U64 for a, b in inputs),
            "disagreements": wrong,
            "control_loses_one_unit": sum(uneven),
            "control_unexpected": unexpected,
            "passed": not any(wrong.values()) and not unexpected and any(uneven),
        },
        "environment": {"gcc": gcc_version(gcc)},
        "scope": "one compiler and target on the inputs listed; testing, not a proof",
    }


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--random", type=int, default=2000)
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--out", type=Path)
    args = p.parse_args(argv)
    report = run(args.random, args.seed)
    text = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.out:
        args.out.write_text(text, encoding="utf-8")
    print(text, end="")
    return 0 if report["result"]["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
