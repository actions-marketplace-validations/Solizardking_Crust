#!/usr/bin/env python3
"""Dot product in Crust on sBPF: count the work, set the floor, measure, read the asm.

The CPU method (pin a core, count FLOPs, compare with the peak, read the
assembly, profile) maps onto Solana like this:

* The machine is the sBPF VM. Each executed instruction costs 1 compute unit
  (CU), and CU are deterministic, so there is nothing to pin and no noise to
  average away. What must be pinned is the toolchain: this commit, the Python
  version and the LiteSVM build.
* There is no SIMD and no float unit. The vectors are u64, so the dot product is
  integer (or fixed-point) work, and every operation is checked like Crust's.
* The floor is an instruction count. A length-n dot product needs 2n loads,
  n multiplies and n - 1 adds: 4n - 1 instructions unchecked. Checked
  arithmetic adds 4 instructions per multiply (1 when the left factor is 0)
  and 1 per add.

Every variant is compiled from Crust source through ``sbpf-wide-expr``, run in
LiteSVM on the same inputs, and compared word for word with the Crust
interpreter, traps included. The JSON receipt goes to stdout.
"""
import argparse
import hashlib
import json
from pathlib import Path
import platform
import random
import struct
import subprocess
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from compiler.interp import CrustTrap, call, load_module  # noqa: E402
from compiler.sbpf_wide_expr import compile_wide_expr  # noqa: E402

N = 5                      # the fixed ABI carries ten instruction words: five pairs
MAX = (1 << 64) - 1
SCALE = 10 ** 9            # fixed-point scale for the muldiv variant
PARAMS = ", ".join(f"a{i}: u64, b{i}: u64" for i in range(N))
SOURCE = ROOT / "native/examples/dot5.crust"


def lets_source():
    body = "".join(f"    let p{i} = a{i} * b{i};\n" for i in range(N))
    return f"fn dot5(" + PARAMS + ") -> u64 {\n" + body + "    " + " + ".join(f"p{i}" for i in range(N)) + "\n}\n"


def fixed_source():
    terms = " + ".join(f"muldiv(a{i}, b{i}, {SCALE})" for i in range(N))
    return "fn dot5q(" + PARAMS + ") -> u64 {\n    " + terms + "\n}\n"


def empty_source():
    return "fn first(" + PARAMS + ") -> u64 {\n    a0\n}\n"


def variants():
    expr = SOURCE.read_text(encoding="utf-8")
    return [
        # name, source, function, spill_params, what changed
        ("v0 frame copies", lets_source(), "dot5", True,
         "every parameter copied to the frame, every product spilled to a let"),
        ("v1 direct params", lets_source(), "dot5", False,
         "parameters read from the instruction where used"),
        ("v2 one expression", expr, "dot5", False,
         "native/examples/dot5.crust: operands stay in registers r2-r9"),
        ("fixed point 1e9", fixed_source(), "dot5q", False,
         "sum of muldiv(a, b, 1e9): Q9 fixed point, 128-bit products"),
    ]


# ---- a small disassembler for the opcodes this lowering emits --------------------

NAMES = {0x79: "ldxdw", 0x71: "ldxb", 0x7b: "stxdw", 0x0f: "add", 0x07: "add", 0x1f: "sub", 0x2f: "mul",
         0x3f: "div", 0x9f: "mod", 0x67: "lsh", 0xbf: "mov", 0xb7: "mov", 0x15: "jeq", 0x55: "jne", 0x5d: "jne",
         0x2d: "jgt", 0x85: "call", 0x95: "exit"}


def disasm(code):
    out = []
    for pc in range(0, len(code), 8):
        c, regs, off, imm = struct.unpack("<BBhi", code[pc:pc + 8])
        d, s = regs & 15, regs >> 4
        n = NAMES.get(c, f"op{c:#04x}")
        if c in (0x79, 0x71):
            arg = f"r{d}, [r{s}{off:+d}]"
        elif c == 0x7b:
            arg = f"[r{d}{off:+d}], r{s}"
        elif c in (0x15, 0x55):
            arg = f"r{d}, {imm}, {off:+d}"
        elif c in (0x5d, 0x2d):
            arg = f"r{d}, r{s}, {off:+d}"
        elif c == 0x85:
            arg = f"{imm:+d}"
        elif c == 0x95:
            arg = ""
        elif c & 0x08:
            arg = f"r{d}, r{s}"
        else:
            arg = f"r{d}, {imm}"
        out.append(f"{pc // 8:4d}  {n:<6} {arg}".rstrip())
    return out


# ---- LiteSVM ---------------------------------------------------------------------

class Vm:
    def __init__(self):
        from solders.keypair import Keypair
        from solders.litesvm import LiteSVM
        from solders.pubkey import Pubkey
        self.vm, self.payer = LiteSVM(), Keypair.from_seed(bytes(range(32)))
        self.vm.airdrop(self.payer.pubkey(), 10 ** 12)
        self.key = Pubkey.from_bytes(bytes([43]) * 32)
        self.Pubkey, self.n = Pubkey, 0

    def deploy(self, elf):
        self.n += 1
        pid = self.Pubkey.from_bytes(bytes([100 + self.n]) * 32)
        self.vm.add_program(pid, elf)
        return pid

    def run(self, pid, words):
        from solders.account import Account
        from solders.instruction import AccountMeta, Instruction
        from solders.transaction import Transaction
        from solders.transaction_metadata import TransactionMetadata
        self.vm.expire_blockhash()
        self.vm.set_account(self.key, Account(10 ** 7, bytes(48), pid))
        ix = Instruction(pid, struct.pack("<10Q", *words), [AccountMeta(self.key, False, True)])
        r = self.vm.send_transaction(Transaction.new_signed_with_payer(
            [ix], self.payer.pubkey(), [self.payer], self.vm.latest_blockhash()))
        if isinstance(r, TransactionMetadata):
            return struct.unpack("<Q", bytes(self.vm.get_account(self.key).data)[:8])[0], r.compute_units_consumed()
        return None, r.meta().compute_units_consumed()


# ---- inputs ----------------------------------------------------------------------

def inputs(rng, count):
    """Accepted-heavy mix: small, 30-bit, zero factors, boundary sums; plus overflows."""
    cases = [[0] * 10, [1] * 10, [MAX, 1] + [0] * 8, [MAX, 1, 1, 1] + [0] * 6,     # last one overflows the sum
             [1 << 32, 1 << 32] + [0] * 8, [(1 << 32) - 1, (1 << 32) + 1] + [0] * 8]
    while len(cases) < count:
        kind = rng.random()
        if kind < 0.5:
            w = [rng.getrandbits(30) for _ in range(10)]
        elif kind < 0.7:
            w = [rng.getrandbits(30) if rng.random() < 0.7 else 0 for _ in range(10)]
        elif kind < 0.85:
            w = [rng.getrandbits(rng.choice((8, 16, 32))) for _ in range(10)]
        else:
            w = [rng.getrandbits(rng.choice((31, 33, 48, 64))) for _ in range(10)]
        cases.append(w)
    return cases


def floor(words, checked):
    """Instructions a length-5 kernel cannot avoid on this machine."""
    base = 4 * N - 1
    if not checked:
        return base
    return base + sum(4 if words[2 * i] else 1 for i in range(N)) + (N - 1)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cases", type=int, default=2000)
    p.add_argument("--seed", type=int, default=0xD07)
    p.add_argument("--asm", action="store_true", help="print the v2 kernel and exit")
    a = p.parse_args()
    if a.asm:
        code = compile_wide_expr(SOURCE.read_text(encoding="utf-8"))[120:]
        print("\n".join(disasm(code)))
        return
    vm, rng = Vm(), random.Random(a.seed)
    cases = inputs(rng, a.cases)
    empty = vm.deploy(compile_wide_expr(empty_source()))
    overhead = vm.run(empty, [7] + [0] * 9)[1] - 1          # entry guards, the store and exit
    rows, words_ok = [], [w for w in cases if sum(x * y for x, y in zip(w[::2], w[1::2])) <= MAX
                          and all(x * y <= MAX for x, y in zip(w[::2], w[1::2]))]
    for name, src, fn, spill, note in variants():
        elf = compile_wide_expr(src, spill_params=spill)
        mod, pid = load_module(src), vm.deploy(elf)
        cu, kernel, floors, accepted, rejected = [], [], [], 0, 0
        for w in cases:
            try:
                want = call(mod, fn, *w)
            except CrustTrap:
                want = None
            got, units = vm.run(pid, w)
            if got != want:
                raise SystemExit(f"{name}: native {got} vs interpreter {want} on {w}")
            if want is None:
                rejected += 1
                continue
            accepted += 1
            cu.append(units)
            kernel.append(units - overhead)
            if fn == "dot5":
                floors.append(floor(w, True))
        row = {"variant": name, "change": note, "elf_bytes": len(elf),
               "elf_sha256": hashlib.sha256(elf).hexdigest(), "accepted": accepted, "rejected": rejected,
               "cu_mean": round(sum(cu) / len(cu), 3), "cu_min": min(cu), "cu_max": max(cu),
               "kernel_cu_mean": round(sum(kernel) / len(kernel), 3)}
        if floors:
            row["checked_floor_mean"] = round(sum(floors) / len(floors), 3)
            row["kernel_over_floor"] = round(sum(kernel) / sum(floors), 3)
        rows.append(row)
    rev = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    dirty = bool(subprocess.run(["git", "-C", str(ROOT), "status", "--porcelain"], capture_output=True, text=True).stdout)
    import solders
    print(json.dumps({
        "schema": "crust/dot-product-cu/v1",
        "work": {"length": N, "input_bytes": 16 * N, "multiplies": N, "adds": N - 1,
                 "unchecked_floor_instructions": 4 * N - 1,
                 "checked_floor_instructions": "4n - 1 + 4 per multiply (1 if its left factor is 0) + (n - 1)"},
        "fixed_overhead_cu": overhead,
        "variants": rows,
        "cases": len(cases), "accepted_without_overflow": len(words_ok), "seed": a.seed,
        "agrees_with_interpreter": True,
        "pins": {"crust_commit": rev, "tree_clean": not dirty, "python": platform.python_version(),
                 "solders": solders.__version__, "source_sha256": hashlib.sha256(SOURCE.read_bytes()).hexdigest()},
        "executed": "LiteSVM (solders) only; no cluster, wallet, RPC or deployment",
    }, indent=2))


if __name__ == "__main__":
    main()
