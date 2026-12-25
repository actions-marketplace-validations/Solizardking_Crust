"""Corner-lattice differential for the two Crust-C proof profiles.

usage: python3 -m crust_c.corner_lattice [--out FILE]

The roadmap's first backend comparison was a small-domain sweep: every pair
of 8-bit capped-debit inputs, plus a handful of full-width boundary pairs.
This runner keeps that sweep unchanged and widens both supported profiles --
capped debit and the constant-product quote -- to the full corner lattice:
every combination of the boundary values defined below for each input.

Boundary values are derived, not sampled. For each input the set holds 0, 1,
the neighbours of the fee and rounding edges, the exact-balance diagonal
(the same set feeds both debit inputs, so amount == balance and
amount == balance +/- 1 occur at every magnitude in the set), values at and
just past the 2^64 wrap point of each intermediate product and sum, and
2^64 - 1. Where a wrap point depends on another input, the set is built so
the lattice crosses it exactly: a net_in of 2^32 against a reserve_out of
2^32 - 1, 2^32 and 2^32 + 1 puts net_in * reserve_out just below, exactly
at, and just past 2^64, and a reserve_in of 2^64 - 1 against a net_in of 1
and 2 puts reserve_in + net_in exactly at and just past 2^64.

Each in-domain case is compared three ways against the mathematical spec:
the Crust-C interpreter on the fixture source, and the fixture compiled by
GCC at -O0, -O2 and -O0 with UBSan. Quote cases outside the profile domain
(amount_in * 3 >= 2^64, or a zero denominator) are counted by reason and
not compared: the proof makes no claim there, so a disagreement there would
not be a counterexample, and agreement would prove nothing either.

Deliberately wrong variants of both profiles run over the same lattice and
the run fails unless every one of them disagrees with the spec somewhere.
This is testing on a defined corpus, not a proof, and it says nothing about
inputs outside the lattice or code from any other compiler.
"""

import argparse
import itertools
import json
import platform
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

from . import semantics
from .canon import sha256_bytes, sha256_text
from .frontend import lower_text
from .replay import find_gcc, gcc_version

SCHEMA = "crust/c-corner-lattice/v1"
MAX = (1 << 64) - 1
ROOT = Path(__file__).resolve().parent.parent
FIXTURES = {
    "capped-debit": ROOT / "fixtures/crust-c/capped_debit/capped_debit.c",
    "constant-product-quote": ROOT / "fixtures/crust-c/swap_quote/swap_quote_fixed.c",
}
SANITIZE = ["-fsanitize=undefined", "-fno-sanitize-recover=undefined"]


class CornerLatticeError(Exception):
    pass


def _around(anchors):
    """Each anchor with its immediate neighbours, clipped to uint64."""
    values = set()
    for anchor in anchors:
        for value in (anchor - 1, anchor, anchor + 1):
            if 0 <= value <= MAX:
                values.add(value)
    return sorted(values)


def _net(amount):
    return amount - amount * 3 // 1000


def _amount_for_net(target):
    """Smallest amount_in whose net_in is exactly target.

    net_in rises by 0 or 1 per unit of amount_in, so every target up to the
    fee-product wrap point is reached; binary search finds where.
    """
    lo, hi = 0, MAX
    while lo < hi:
        mid = (lo + hi) // 2
        if _net(mid) < target:
            lo = mid + 1
        else:
            hi = mid
    if _net(lo) != target:
        raise CornerLatticeError(f"no amount_in gives net_in {target}")
    return lo


def debit_values():
    """Boundary values for balance and amount (one set, so the diagonal is in)."""
    return _around([0, 1, 2, 255, 256, 999, 1000, 1001, 65535, 65536,
                    1 << 31, 1 << 32, 1 << 63, MAX])


def quote_values():
    """Boundary values for amount_in, reserve_in and reserve_out."""
    fee_wrap = MAX // 3          # largest amount_in with amount_in * 3 < 2^64
    amount = _around([
        0, 1, 2, 3,             # fee is 0; net_in is 0, 1, 2, 3
        333, 334,               # 3*a crosses 1000: fee 0 -> 1 (rounding edge)
        666, 667,               # fee 1 -> 2
        999, 1000, 1001,        # fee 2 -> 3 -> 3
        10_000_000_000,         # the refuted narrow-quote witness amount
        # net_in exactly at product wrap points against reserve_out below
        *(_amount_for_net(t) for t in
          ((1 << 32) - 1, 1 << 32, (1 << 32) + 1,
           (1 << 62) - 1, 1 << 62, (1 << 62) + 1)),
        fee_wrap,               # amount_in * 3 == 2^64 - 1; neighbours wrap
        MAX,                    # far past the fee-product wrap point
    ])
    reserve_in = _around([0, 1, 2, 255, 256, 999, 1000, 1001, 1_000_000_000,
                          1 << 32, 1 << 63, MAX])
    reserve_out = _around([0, 1, 2, 3, 4, 5, 999, 1000, 1001, 10_000_000_000,
                           1 << 32, 1 << 62, 1 << 63, MAX])
    return {"amount_in": amount, "reserve_in": reserve_in, "reserve_out": reserve_out}


def debit_cases():
    values = debit_values()
    return list(itertools.product(values, repeat=2))


def quote_cases():
    values = quote_values()
    return list(itertools.product(values["amount_in"], values["reserve_in"],
                                  values["reserve_out"]))


def debit_spec(balance, amount):
    return balance if amount > balance else balance - amount


def quote_spec(amount, reserve_in, reserve_out):
    net = _net(amount)
    return net * reserve_out // (reserve_in + net)


def _quote_exclusion(amount, reserve_in):
    """Why a quote case is outside the profile domain, or None if it is in."""
    if amount * 3 >= 1 << 64:
        return "fee_product_wraps"
    if reserve_in + _net(amount) == 0:
        return "zero_denominator"
    return None


def _small_domain():
    """The roadmap's original sweep, unchanged: all 8-bit debit pairs.

    The reference returns the balance when the amount exceeds it and the
    exact difference otherwise; the second expression subtracts zero for an
    out-of-range debit and the amount otherwise.
    """
    disagreements = 0
    for balance in range(256):
        for amount in range(256):
            reference = balance if amount > balance else balance - amount
            second = balance - (0 if amount > balance else amount)
            disagreements += reference != second
    return {"cases": 256 * 256, "disagreements": disagreements}


def _gcc_outputs(gcc, root, profile, cases):
    """Run the fixture under GCC at -O0, -O2 and -O0+UBSan over all cases."""
    source = FIXTURES[profile].read_text(encoding="utf-8")
    function = "capped_debit" if profile == "capped-debit" else "swap_quote"
    arity = len(cases[0])
    reads = ", ".join(f"&v[{i}]" for i in range(arity))
    call = ", ".join(f"v[{i}]" for i in range(arity))
    harness = (
        "#include <stdio.h>\n#include <stdint.h>\n"
        + source.replace(function + "(", "kernel(", 1)
        + "\nint main(void) {\n  unsigned long long v[%d];\n"
          "  while (scanf(\"%s\", %s) == %d)\n"
          "    printf(\"%%llu\\n\", (unsigned long long)kernel(%s));\n"
          "  return 0;\n}\n"
        % (arity, " ".join(["%llu"] * arity), reads, arity, call)
    )
    stdin = "".join(" ".join(str(value) for value in case) + "\n" for case in cases)
    outputs = {}
    for name, flags in (("O0", ["-O0"]), ("O2", ["-O2"]), ("O0+ubsan", ["-O0", *SANITIZE])):
        src = root / f"{profile}-{name}.c"
        binary = root / f"{profile}-{name}"
        src.write_text(harness, encoding="utf-8")
        built = subprocess.run([gcc, "-std=c11", "-w", *flags, "-o", str(binary), str(src)],
                               capture_output=True, text=True, timeout=600)
        if built.returncode:
            raise CornerLatticeError(f"gcc refused the {profile} fixture: "
                                     + built.stderr.strip()[:600])
        done = subprocess.run([str(binary)], input=stdin,
                              capture_output=True, text=True, timeout=600)
        got = [int(line) for line in done.stdout.split()]
        if done.returncode or done.stderr or len(got) != len(cases):
            raise CornerLatticeError(
                f"{profile} {name} run stopped after {len(got)} of {len(cases)} cases: "
                + done.stderr.strip()[:600])
        outputs[name] = got
    return outputs


def _compare(profile, cases, spec, gcc, root):
    """Interpreter and GCC against the spec; returns counts and failures."""
    function = "capped_debit" if profile == "capped-debit" else "swap_quote"
    params = ("balance", "amount") if profile == "capped-debit" else \
        ("amount_in", "reserve_in", "reserve_out")
    ir = lower_text(FIXTURES[profile].read_text(encoding="utf-8"))
    expected = [spec(*case) for case in cases]
    lanes = {"interpreter": [semantics.evaluate(ir, function, dict(zip(params, case)))
                             for case in cases]}
    lanes.update(_gcc_outputs(gcc, root, profile, cases))
    failures, disagreements = [], {}
    for lane, got in lanes.items():
        bad = [(case, want, have) for case, want, have in zip(cases, expected, got)
               if want != have]
        disagreements[lane] = len(bad)
        failures += [{"profile": profile, "lane": lane,
                      "inputs": dict(zip(params, case)), "spec": want, "got": have}
                     for case, want, have in bad[:5]]
    return disagreements, failures


def _controls(debit, quote_in_domain):
    """Deliberately wrong variants must disagree with the spec on the lattice."""
    def count(cases, wrong, spec):
        return sum(wrong(*case) != spec(*case) for case in cases)

    def narrow_quote(amount, reserve_in, reserve_out):
        # The refuted uint64 kernel: product and sum wrap before dividing.
        net = _net(amount)
        wrapped_denominator = (reserve_in + net) % (1 << 64)
        if wrapped_denominator == 0:
            return None        # undefined there; counted separately below
        return (net * reserve_out) % (1 << 64) // wrapped_denominator

    def fee_rounded_up(amount, reserve_in, reserve_out):
        net = amount - (-(-amount * 3 // 1000))   # ceil instead of floor
        if reserve_in + net == 0:
            return None        # undefined there; counted separately below
        return net * reserve_out // (reserve_in + net)

    narrow_undefined = sum(narrow_quote(*case) is None for case in quote_in_domain)
    narrow_bad = sum(narrow_quote(*case) not in (None, quote_spec(*case))
                     for case in quote_in_domain)
    return {
        "debit_refuses_exact_balance": count(
            debit, lambda b, a: b if a >= b else b - a, debit_spec),
        "debit_unguarded_wrapping": count(
            debit, lambda b, a: (b - a) % (1 << 64), debit_spec),
        "quote_narrow_uint64": narrow_bad,
        "quote_narrow_uint64_undefined": narrow_undefined,
        "quote_fee_rounded_up": sum(
            fee_rounded_up(*case) not in (None, quote_spec(*case))
            for case in quote_in_domain),
        "quote_fee_rounded_up_undefined": sum(
            fee_rounded_up(*case) is None for case in quote_in_domain),
    }


def _revision():
    done = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"],
                          capture_output=True, text=True, timeout=30)
    return done.stdout.strip() if done.returncode == 0 else None


def run():
    gcc = find_gcc()
    if gcc is None:
        raise CornerLatticeError("gcc not found")
    failures = []

    small = _small_domain()
    if small["disagreements"]:
        failures.append({"small_domain": small})

    debit = debit_cases()
    quote = quote_cases()
    excluded = Counter()
    quote_in_domain = []
    for amount, reserve_in, reserve_out in quote:
        reason = _quote_exclusion(amount, reserve_in)
        if reason:
            excluded[reason] += 1
        else:
            quote_in_domain.append((amount, reserve_in, reserve_out))

    with tempfile.TemporaryDirectory(prefix="crust-c-corner-") as tmp:
        root = Path(tmp)
        debit_disagreements, bad = _compare("capped-debit", debit, debit_spec, gcc, root)
        failures += bad
        quote_disagreements, bad = _compare("constant-product-quote", quote_in_domain,
                                            quote_spec, gcc, root)
        failures += bad

    controls = _controls(debit, quote_in_domain)
    for name, disagreements in controls.items():
        if name.endswith("_undefined"):
            continue
        if not disagreements:
            failures.append({"control": name, "message": "wrong arithmetic was not caught"})

    values = quote_values()
    corpus = {"debit_values": debit_values(), "quote_values": values}
    target = subprocess.run([gcc, "-dumpmachine"], capture_output=True, text=True).stdout.strip()
    return {
        "schema": SCHEMA,
        "result": {
            "revision": _revision(),
            "fixtures_sha256": {name: sha256_bytes(path.read_bytes())
                                for name, path in sorted(FIXTURES.items())},
            "corpus": {
                "definition": "every combination of the boundary values per input",
                "boundary_values": corpus,
                "sha256": sha256_text(json.dumps(corpus, sort_keys=True)),
            },
            "small_domain_sweep": small,
            "capped_debit": {
                "boundary_values_per_input": len(debit_values()),
                "cases": len(debit),
                "exact_balance_cases": sum(b == a for b, a in debit),
                "refusal_cases": sum(a > b for b, a in debit),
                "disagreements": debit_disagreements,
            },
            "constant_product_quote": {
                "boundary_values_per_input": {name: len(v) for name, v in values.items()},
                "cases": len(quote),
                "in_domain_cases": len(quote_in_domain),
                "excluded": dict(sorted(excluded.items())),
                "product_at_or_past_2_64": sum(
                    _net(a) * rout >= 1 << 64 for a, _, rout in quote_in_domain),
                "sum_at_or_past_2_64": sum(
                    rin + _net(a) >= 1 << 64 for a, rin, _ in quote_in_domain),
                "disagreements": quote_disagreements,
            },
            "controls_caught": controls,
            "failures": failures[:20],
            "failure_count": len(failures),
            "passed": not failures,
        },
        "environment": {"gcc": gcc_version(gcc), "target": target,
                        "python": platform.python_version()},
        "scope": "the two proof profiles on the defined corner lattice, one compiler "
                 "and target; testing, not a proof",
    }


def main(argv=None) -> int:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--out", type=Path)
    args = p.parse_args(argv)
    try:
        receipt = run()
    except CornerLatticeError as exc:
        print(f"crust: {exc}", file=sys.stderr)
        return 3
    text = json.dumps(receipt, indent=2, sort_keys=True) + "\n"
    if args.out:
        args.out.write_text(text, encoding="utf-8")
    print(text, end="")
    return 0 if receipt["result"]["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
