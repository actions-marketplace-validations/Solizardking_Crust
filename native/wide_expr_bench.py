#!/usr/bin/env python3
"""Measure and fuzz sbpf-wide-expr on small arithmetic shapes from Solana tasks.

usage: python3 -m native.wide_expr_bench [--baseline OLD_sbpf_wide_expr.py]
                                         [--programs N] [--out receipt.json]

Each shape is only the arithmetic of a task. Nothing here checks accounts,
moves tokens or calls another program, so these CU are not whole-instruction
costs. Every result is compared with the Crust interpreter.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import random
import struct
from pathlib import Path

from compiler import interp
from compiler.sbpf_wide_expr import compile_wide_expr

ROOT = Path(__file__).resolve().parents[1]
QUOTE = ROOT / "native/examples/cpmm_quote.crust"
U = (1 << 64) - 1
SHAPES = {
    "payment fee in bps": "a - muldiv(a, b, 10000)",
    "launchpad fee split": "muldiv(a, 100, 10000) - muldiv(a, 50, 10000)",
    "swap output": "muldiv(a, c, c + a)",
    "royalty and marketplace fee": "a - muldiv(a, 500, 10000) - muldiv(a, 250, 10000)",
    "payment channel balance": "a * 1000000 - c",
    "pro-rata stake share": "muldiv(a, b, c)",
    "stock split or dividend": "muldiv(a, b, 1000000) + c",
    "perps opening margin": "ceildiv(a, b, 10000)",
}


class VM:
    def __init__(self):
        from solders.account import Account
        from solders.instruction import AccountMeta, Instruction
        from solders.keypair import Keypair
        from solders.litesvm import LiteSVM
        from solders.pubkey import Pubkey
        from solders.transaction import Transaction
        from solders.transaction_metadata import TransactionMetadata
        self.t = (Account, AccountMeta, Instruction, Pubkey, Transaction, TransactionMetadata)
        self.vm, self.payer, self.out = LiteSVM(), Keypair(), Pubkey.new_unique()
        self.vm.airdrop(self.payer.pubkey(), 10**12)

    def deploy(self, image):
        pid = self.t[3].new_unique()
        self.vm.add_program(pid, image)
        return pid

    def run(self, pid, words):
        """(value or None on rejection, CU); checks the other output bytes are untouched."""
        Account, AccountMeta, Instruction, _, Transaction, Metadata = self.t
        self.vm.expire_blockhash()
        self.vm.set_account(self.out, Account(10**7, b"\xff" * 48, pid))
        data = struct.pack("<10Q", *words, *[0] * (10 - len(words)))
        ix = Instruction(pid, data, [AccountMeta(self.out, False, True)])
        result = self.vm.send_transaction(Transaction.new_signed_with_payer(
            [ix], self.payer.pubkey(), [self.payer], self.vm.latest_blockhash()))
        ok = isinstance(result, Metadata)
        after = bytes(self.vm.get_account(self.out).data)
        if after[8 if ok else 0:] != b"\xff" * (40 if ok else 48):
            raise AssertionError("wrote outside the result word")
        cu = (result if ok else result.meta()).compute_units_consumed()
        return (struct.unpack_from("<Q", after)[0] if ok else None), cu


def quote(x, y, gross, rate, protocol, fund, minimum, creator_on_output):
    """Independent integer oracle for cpmm_quote; None means refused."""
    if not (rate or creator_on_output):                 # Raydium error 6006 in its default mode
        return None
    if not (x and y and gross and rate < 10**6 and protocol + fund <= 10**6 and x + gross <= U):
        return None
    net = gross - (gross * rate + 999_999) // 10**6
    out = net * y // (x + net)
    return out if out and out >= minimum else None


def quote_cases(seed=402, count=2048):
    rng = random.Random(seed)
    for i in range(2 * count):
        if i % 2:                                       # everyday sizes: products fit u64
            x, y = rng.randint(10**6, 10**9), rng.randint(10**6, 10**9)
            case, small = [x, y, rng.randint(1000, x // 10), 2500, 120000, 40000, 0, 0], True
        else:
            x = rng.randint(1, U - 1)
            protocol = rng.randint(0, 10**6)
            case, small = [x, rng.randint(1, U), rng.randint(1, U - x), rng.randrange(10**6),
                           protocol, rng.randint(0, 10**6 - protocol), 0, 0], False
        if rng.random() < 0.1:
            case[3] = 0
        case[7] = rng.randrange(2)
        out = quote(*case)
        if out is not None:
            case[6] = out + (rng.random() < 0.25)       # the exact minimum, or one above it
        yield case, small


def check_quote(vm, seed=402, count=2048):
    source = QUOTE.read_text(encoding="utf-8")
    image = compile_wide_expr(source)
    pid = vm.deploy(image)
    cost = {"everyday": [], "wide": [], "refused": []}
    for case, small in quote_cases(seed, count):
        got, cu = vm.run(pid, case)
        if got != quote(*case):
            raise AssertionError((case, got, quote(*case)))
        cost["refused" if got is None else "everyday" if small else "wide"].append(cu)
    return {"elf_bytes": len(image), "elf_sha256": hashlib.sha256(image).hexdigest(),
            **{k: {"cases": len(v), "mean_cu": round(sum(v) / len(v), 2), "max_cu": max(v)}
               for k, v in cost.items()}}


def bench_shapes(vm, baseline=None, count=300):
    rows = {}
    for name, body in SHAPES.items():
        source = f"fn f(a: u64, b: u64, c: u64) -> u64 {{ {body} }}"
        module = interp.load_module(source)
        lanes = {"current": compile_wide_expr(source)}
        if baseline and "ceildiv" not in body:          # the baseline had no ceildiv
            lanes["baseline"] = baseline(source)
        pids = {k: vm.deploy(v) for k, v in lanes.items()}
        row = {"expression": body}
        for regime, low, high in (("everyday", 10**6, 10**9), ("wide", 1 << 60, 1 << 62)):
            rng, cost = random.Random(name + regime), {k: [] for k in lanes}
            for _ in range(count):
                words = [rng.randint(low, high), rng.randint(1, 9999), rng.randint(low, high)]
                if name == "payment channel balance" and regime == "wide":
                    words = [rng.randint(1 << 41, 1 << 44), 1, rng.randint(1, 1 << 60)]
                want = interp.call(module, "f", *words)
                for lane, pid in pids.items():
                    got, cu = vm.run(pid, words)
                    if got != want:
                        raise AssertionError((name, lane, words, got, want))
                    cost[lane].append(cu)
            row[regime] = {k: round(sum(v) / count, 2) for k, v in cost.items()}
        row["elf_bytes"] = {k: len(v) for k, v in lanes.items()}
        rows[name] = row
    return rows


def fuzz(vm, programs, seed=1):
    """Random expressions, native result against the interpreter."""
    rng = random.Random(seed)
    edge = [0, 1, 2, 3, U, U - 1, 1 << 63, 1 << 32, (1 << 32) - 1, (1 << 32) + 1,
            (1 << 31) - 1, 1 << 31, (1 << 31) + 1, 10**6, 10**4, 1 << 16]

    def value():
        return rng.choice([rng.choice(edge), rng.getrandbits(64),
                           rng.getrandbits(rng.randint(1, 64))])

    def expr(depth, names):
        if depth == 0 or rng.random() < 0.2:
            return rng.choice([*names, str(value())])
        parts = [expr(depth - 1, names) for _ in range(3)]
        if rng.random() < 0.4:
            return f"{rng.choice(['muldiv', 'ceildiv'])}({', '.join(parts)})"
        return f"({parts[0]} {rng.choice('+-*/%')} {parts[1]})"

    accepted = rejected = 0
    for _ in range(programs):
        source = (f"fn f(a: u64, b: u64, c: u64, d: u64) -> u64 {{ let t = {expr(2, 'abcd')}; "
                  f"{expr(3, 'abcdt')} }}")
        module, pid = interp.load_module(source), vm.deploy(compile_wide_expr(source))
        for _ in range(14):
            words = [value() for _ in range(4)]
            try:
                want = interp.call(module, "f", *words)
            except interp.CrustTrap:
                want = None
            got, _ = vm.run(pid, words)
            if got != want:
                raise AssertionError((source, words, got, want))
            accepted += got is not None
            rejected += got is None
    return {"seed": seed, "programs": programs, "accepted": accepted, "rejected": rejected,
            "mismatches": 0}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--baseline", type=Path, help="an earlier compiler/sbpf_wide_expr.py")
    p.add_argument("--programs", type=int, default=6000)
    p.add_argument("--out", type=Path)
    a = p.parse_args()
    baseline = None
    if a.baseline:
        spec = importlib.util.spec_from_file_location("compiler._wide_baseline", a.baseline)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        baseline = module.compile_wide_expr
    vm = VM()
    receipt = {
        "schema": "crust/wide-expr-bench/v1",
        "vm": "solders 0.29.0 LiteSVM",
        "scope": "arithmetic only; no account checks, token movement or CPI",
        "baseline_sha256": hashlib.sha256(a.baseline.read_bytes()).hexdigest() if a.baseline else None,
        "shapes": bench_shapes(vm, baseline),
        "cpmm_quote": check_quote(vm),
        "fuzz": fuzz(vm, a.programs),
    }
    text = json.dumps(receipt, indent=2) + "\n"
    if a.out:
        a.out.write_text(text, encoding="utf-8")
    print(text, end="")


if __name__ == "__main__":
    main()
