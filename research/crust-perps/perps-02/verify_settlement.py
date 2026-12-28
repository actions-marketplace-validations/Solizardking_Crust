#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""PERPS-02. Offline model replay. Emit canonical evidence on stdout or fail."""
import hashlib
import json
import sys
from collections import Counter
from itertools import product
from pathlib import Path

HERE = Path(__file__).resolve().parent
PACK = HERE.parent
REPO = PACK.parents[1]
sys.path[:0] = [str(REPO), str(PACK / "reference")]

import integer_ref as ref
from compiler.codegen_py import generate_python
from compiler.interp import CrustTrap, call, load_module

MAX = (1 << 64) - 1
MODEL = PACK / "models/accounting.crust"
CHECK = HERE / "settlement.crust"
FIXTURES = PACK / "fixtures/accounting_cases.json"
KINDS = ("fee", "funding")
SCALES = (10_000, 1_000_000)


def same(context, actual, expected):
    if type(actual) is not type(expected) or actual != expected:
        raise ValueError(f"{context}: got {actual!r}, expected {expected!r}")


class Engines:
    """Use only the two checked-in Crust modules, never fixture text as code."""

    def __init__(self, path):
        self.module = load_module(path.read_text(encoding="utf-8"))
        source = generate_python(self.module, {})
        self.digest = hashlib.sha256(source.encode()).hexdigest()
        self.backend = {}
        exec(compile(source, path.name + ".py", "exec"), self.backend)

    def __call__(self, name, *args):
        result = call(self.module, name, *args)
        same((name, args, "generated"), self.backend[name](*args), result)
        return result

    def expect_trap(self, name, *args):
        for op, trap in ((lambda: call(self.module, name, *args), CrustTrap),
                         (lambda: self.backend[name](*args), self.backend["CrustTrap"])):
            try:
                op()
            except trap as exc:
                same(name, str(exc), "u64 overflow/underflow")
            else:
                raise ValueError(f"{name}{args} did not trap")


model = Engines(MODEL)
check = Engines(CHECK)


def prices(inputs):
    lots, ticks = inputs[:2]
    code = model("price_error", *inputs)
    same(inputs, code, ref.price_error(*inputs))
    values = {"price_error": code}
    for k, name in enumerate(KINDS):
        rate = inputs[2 + k]
        args = lots, ticks, rate
        error = name + "_price_error"
        guard = model(error, *args)
        same(args, guard, getattr(ref, error)(*args))
        values[error] = guard
        if guard:
            continue
        size = model("notional", lots, ticks)
        same(inputs, size, lots * ticks)
        q = model(name + "_floor", size, rate)
        r = model(name + "_remainder_num", size, rate)
        same(args, (q, r), divmod(size * rate, SCALES[k]))
        same(args, q, getattr(ref, name + "_floor")(size, rate))
        same(args, r, getattr(ref, name + "_remainder_num")(size, rate))
        values[name] = q
        values[name + "_remainder_num"] = r
    return values


def apply(k, inputs, direction, before):
    name = KINDS[k]
    args = (*inputs, direction, *before)
    expected = getattr(ref, name + "_apply")(*args)
    code = model(name + "_apply_error", *args)
    same((name, args), code, expected["code"])
    same((name, args), code == 0, expected["ok"])
    if code:
        return {"code": code}  # Never run a next-state helper after a refusal.

    lots, ticks = inputs[:2]
    rate = inputs[2 + k]
    size = model("notional", lots, ticks)
    q = model(name + "_floor", size, rate)
    r = model(name + "_remainder_num", size, rate)
    after = (
        model(name + "_next_long", lots, ticks, rate, direction, before[0]),
        model(name + "_next_short", lots, ticks, rate, direction, before[1]),
        model("fee_next_pot", lots, ticks, rate, before[2]) if k == 0 else before[2],
    )
    actual = {"ok": True, "code": code, name: q, name + "_remainder_num": r,
              "long_cash": after[0], "short_cash": after[1], "fee_pot": after[2]}
    same((name, args), actual, expected)
    same(args, sum(after), sum(before))
    same(args, model("conserved_book", *before, *after), True)
    same(args, check("settlement_ok", k, direction, lots * ticks * rate,
                     q, r, *before, *after), True)
    return actual


def price_grid():
    yield from product(range(1, 6), range(1, 6), (0, 1, 25, 30, 10_000),
                       (0, 1, 500, 2000, 1_000_000))
    # One atom either side of a multiple, for both scales at rate 1.
    for scale in SCALES:
        for ticks in (scale - 1, scale, scale + 1):
            # Factor 1,000,001 as 101 × 9901 to stay within the tick cap.
            lots, tick = (101, 9901) if ticks == 1_000_001 else (1, ticks)
            same("boundary", lots * tick, ticks)
            yield lots, tick, 1, 1
    yield 1_000_000, 1_000_000, 10_000, 1_000_000


def book(direction, payer, receiver, pot):
    return (payer, receiver, pot) if direction == 0 else (receiver, payer, pot)


def boundaries():
    unit = (1, 1, 10_000, 1_000_000)
    # Each row pins both codes independently, including irrelevant rates.
    for label, rates, direction, balances, codes in (
        ("zero-lots", (0, 1, 0, 0), 0, (0, 0, 0), (1, 1)),
        ("lots-cap", (1_000_001, 1, 0, 0), 0, (0, 0, 0), (1, 1)),
        ("zero-ticks", (1, 0, 0, 0), 1, (0, 0, 0), (2, 2)),
        ("ticks-cap", (1, 1_000_001, 0, 0), 1, (0, 0, 0), (2, 2)),
        ("fee-only", (1, 1, 10_001, 0), 0, (0, 0, 0), (3, 0)),
        ("funding-only", (1, 1, 0, 1_000_001), 1, (0, 0, 0), (0, 4)),
        ("both-rates", (1, 1, MAX, MAX), 0, (0, 0, 0), (3, 4)),
        ("direction-first", (0, 0, MAX, MAX), 2, (0, 0, 0), (8, 8)),
        ("direction", unit, MAX, (1, 1, 1), (8, 8)),
    ):
        yield label, rates, direction, balances, codes
    for direction in (0, 1):
        for label, balances, codes in (
            ("insufficient", (0, 0, 0), (9, 9)),
            ("underflow-first", (0, MAX, MAX), (9, 9)),
            ("pot-limit", (1, 0, MAX - 1), (0, 0)),
            ("receiver-limit", (1, MAX - 1, 0), (0, 0)),
            ("pot-overflow", (1, 0, MAX), (10, 11)),
            ("receiver-overflow", (1, MAX, 0), (11, 12)),
            ("book-overflow", (1, 1, MAX - 1), (11, 11)),
        ):
            yield f"{label}-{direction}", unit, direction, book(direction, *balances), codes


def arithmetic():
    checks = 0
    for helper in ("notional_fits", "fee_product_fits", "funding_product_fits"):
        for b in (2, 10_000, 1_000_000, MAX):
            for a in (MAX // b, MAX // b + 1, 0):
                fits = a * b <= MAX
                same((helper, a, b), model(helper, a, b), fits)
                same((helper, a, b), ref.mul_fits(a, b), fits)
                checks += 1
    traps = [
        ("notional", MAX, 2),
        ("fee_floor", MAX, 2),
        ("funding_remainder_num", MAX, 2),
        ("fee_next_long", 1, 1, 10_000, 0, 0),
        ("fee_next_pot", 1, 1, 10_000, MAX),
        ("funding_next_short", 1, 1, 1_000_000, 0, MAX),
    ]
    for args in traps:
        model.expect_trap(*args)
    return {"product_guards": checks, "trap_pairs": len(traps)}


def tiny_books():
    """Check all pairs, including changes to the account that must stay fixed."""
    books = [b for b in product(range(4), repeat=3) if sum(b) <= 3]
    counts = Counter()
    for k, direction, q in product(range(2), range(2), range(4)):
        # One half-atom stays unallocated for every move.
        scale = SCALES[k]
        residual = scale // 2
        numerator = q * scale + residual
        for before in books:
            expected = list(before)
            expected[direction] -= q
            expected[2 if k == 0 else 1 - direction] += q
            for after in books:
                args = (k, direction, numerator, q, residual, *before, *after)
                valid = check("settlement_ok", *args)
                same(args, valid, after == tuple(expected))
                if sum(before) != sum(after):
                    counts["unequal_total_refused"] += 1
                else:
                    counts["equal_total_accepted" if valid else "equal_total_refused"] += 1
    return counts


def controls():
    # All mutants keep the book closed. Each changes a different obligation.
    before = (5, 7, 0)
    row = apply(0, (20, 50, 25, 2000), 0, before)
    q, r = row["fee"], row["fee_remainder_num"]
    l, s, p = row["long_cash"], row["short_cash"], row["fee_pot"]
    same("control seed", (q, r, l, s, p), (2, 5000, 3, 7, 2))
    mutations = {
        "divert_fee": (q, r, l, s + 1, p - 1),
        "change_only_residual": (q, r + 1, l, s, p),
        "noncanonical_split": (q - 1, r + 10_000, l + 1, s, p - 1),
        "credit_whole_residual": (q + 1, r, l - 1, s, p + 1),
    }
    for label, (amount, rem, *after) in mutations.items():
        same(label, model("conserved_book", *before, *after), True)
        same(label, check("settlement_ok", 0, 0, 25_000, amount, rem, *before, *after), False)
    return sorted(mutations)


def main():
    digest = hashlib.sha256()
    counts = Counter()
    codes = {name: Counter() for name in KINDS}

    def record(section, *fields):
        counts[section] += 1
        line = json.dumps([section, *fields], sort_keys=True, separators=(",", ":"))
        digest.update((line + "\n").encode())

    def transition(section, label, k, inputs, direction, before, pinned_code):
        result = apply(k, inputs, direction, before)
        same((label, inputs, direction, before, k), result["code"], pinned_code)
        codes[KINDS[k]][pinned_code] += 1
        record(section, label, KINDS[k], inputs, direction, before, result)
        return result

    named = {}
    for case in json.loads(FIXTURES.read_text(encoding="utf-8"))["cases"]:
        label = case["id"]
        same(label, label in named, False)
        inputs = tuple(case[f] for f in ("lots", "ticks", "fee_bps", "funding_ppm"))
        values = prices(inputs)
        same(label, values["price_error"], case.get("expect_price_error", 0))
        for key, value in case.items():
            if key.startswith("expect_"):
                same((label, key), values[key[7:]], value)
        record("named_prices", label, inputs, values)
        named[label] = {"price": values}
        if "long_cash" in case:
            before = tuple(case[f] for f in ("long_cash", "short_cash", "fee_pot"))
            for k, kind in enumerate(KINDS):
                named[label][kind] = transition("named_moves", label, k, inputs,
                                                case["funding_dir"], before, 0)

    for idx, inputs in enumerate(price_grid()):
        values = prices(inputs)
        same(inputs, values["price_error"], 0)
        section = "lattice" if idx < 625 else "rounding_and_caps"
        record(section, inputs, values)
        for k, kind in enumerate(KINDS):
            charge = values[kind]
            for direction in (0, 1):
                for payer in range(max(0, charge - 1), charge + 2):
                    before = book(direction, payer, 7, 3)
                    transition("grid_moves", section, k, inputs, direction, before,
                               9 if payer < charge else 0)

    for label, inputs, direction, before, expected in boundaries():
        values = prices(inputs)
        same(label, values["price_error"], values["fee_price_error"] or values["funding_price_error"])
        record("boundary_prices", label, inputs, values)
        for k in range(2):
            transition("boundary_moves", label, k, inputs, direction, before, expected[k])

    report = {
        "schema": "FICT:perps-02/v1", "counts": counts, "application_codes": codes,
        "named": named, "arithmetic": arithmetic(), "controls_rejected": controls(),
        "candidate_books": tiny_books(),
        "trace_sha256": digest.hexdigest(), "mismatches": 0,
        "generated_python_sha256": {MODEL.name: model.digest, CHECK.name: check.digest},
        "source_sha256": {str(p.relative_to(REPO)): hashlib.sha256(p.read_bytes()).hexdigest()
                          for p in (MODEL, CHECK, FIXTURES, PACK / "parity.py", Path(ref.__file__),
                                    Path(__file__).resolve(), HERE / "run.sh")},
    }
    print(json.dumps(report, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
