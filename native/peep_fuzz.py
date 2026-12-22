#!/usr/bin/env python3
"""Differential fuzz for ``optimize_elf``: original and optimized ELFs in LiteSVM.

usage: python3 -m native.peep_fuzz [--programs N] [--seed S]

Programs mix 64- and 32-bit ALU, stores and loads of every width, immediate
stores, aliased bases, forward branches and one internal call. Each writes all
its registers and stack slots to an account, which must match byte for byte.
"""
from __future__ import annotations

import argparse
import random
import struct

from compiler.sbpf_finance_wide import elf
from compiler.sbpf_peep import optimize_elf

DATA = 128                                      # output account length
IX = 96 + DATA + 10240 + 8 + 8                  # first instruction-data byte
SLOTS = [-8 * k for k in range(1, 6)]
REGS = range(2, 9)                              # r9 holds a second name for r10
STX = {1: 0x73, 2: 0x6B, 4: 0x63, 8: 0x7B}
ST = {1: 0x72, 2: 0x6A, 4: 0x62, 8: 0x7A}
LDX = {1: 0x71, 2: 0x69, 4: 0x61, 8: 0x79}


def insn(op, dst=0, src=0, off=0, imm=0):
    return struct.pack("<BBhi", op, dst | (src << 4), off, imm)


def generate(rng):
    code = [insn(LDX[8], r, 1, IX + 8 * (r - 2)) for r in REGS]
    code += [insn(STX[8], 10, 2 + i, off) for i, off in enumerate(SLOTS)]
    code += [insn(0xB7, 0, imm=0), insn(0xBF, 9, 10)]
    call_at = rng.choice([None, rng.randrange(5, 40)])
    body = []
    for i in range(40):
        a, b = rng.choice(REGS), rng.choice(REGS)
        slot = rng.choice(SLOTS[:3])            # few slots, so accesses collide
        width = rng.choice([8, 8, 8, 1, 2, 4])
        off = slot + rng.randrange(0, 8 // width) * width
        if i == call_at:
            body.append("call")
            continue
        kind = rng.randrange(12)
        if kind < 3:
            body.append(insn(STX[width], 10, a, off))
        elif kind == 3:
            body.append(insn(ST[width], 10, 0, off, rng.randrange(-5, 300)))
        elif kind < 7:
            body.append(insn(LDX[width], a, 10, off))
        elif kind < 9:
            body.append(insn(0xBF, a, b))                               # mov64 reg
        elif kind == 9:
            op = rng.choice([0x07, 0x47, 0xA7, 0x67, 0x77, 0x04, 0x44, 0xA4, 0x64, 0x74])
            body.append(insn(op, a, imm=rng.choice([0, 0, 1])))
        elif kind == 10:
            body.append(insn(rng.choice([0x15, 0x55, 0x25]), a, off=rng.randrange(0, 4),
                             imm=rng.choice([0, 1, 256])))
        else:                                   # the same slot through the other base
            body.append(insn(STX[width], 9, a, off) if rng.random() < 0.5
                        else insn(LDX[width], a, 9, off))
    code += body
    code += [insn(0xBF, 0, 0)] * 4              # landing pad for the last branches
    code += [insn(STX[8], 1, r, 96 + 8 * (r - 2)) for r in REGS]
    for i, off in enumerate(SLOTS):
        code += [insn(LDX[8], 2, 10, off), insn(STX[8], 1, 2, 96 + 56 + 8 * i)]
    code += [insn(0xB7, 0, imm=0), insn(0x95)]
    callee = len(code)
    code += [insn(0xB7, r, imm=7 * r) for r in (0, 2, 3, 4, 5)]
    code += [insn(0xB7, 0, imm=0), insn(0x95)]
    return b"".join(insn(0x85, 0, 1, 0, callee - i - 1) if c == "call" else c
                    for i, c in enumerate(code))


class VM:
    def __init__(self):
        from solders.keypair import Keypair
        from solders.litesvm import LiteSVM
        from solders.pubkey import Pubkey
        self.vm, self.payer, self.out = LiteSVM(), Keypair(), Pubkey.new_unique()
        self.vm.airdrop(self.payer.pubkey(), 10**12)
        self.new_key = Pubkey.new_unique

    def run(self, image, data):
        from solders.account import Account
        from solders.instruction import AccountMeta, Instruction
        from solders.transaction import Transaction
        from solders.transaction_metadata import TransactionMetadata
        pid = self.new_key()
        self.vm.add_program(pid, image)
        self.vm.set_account(self.out, Account(10**8, bytes(DATA), pid))
        self.vm.expire_blockhash()
        result = self.vm.send_transaction(Transaction.new_signed_with_payer(
            [Instruction(pid, data, [AccountMeta(self.out, False, True)])],
            self.payer.pubkey(), [self.payer], self.vm.latest_blockhash()))
        if not isinstance(result, TransactionMetadata):
            raise AssertionError(result)
        return bytes(self.vm.get_account(self.out).data)


def fuzz(programs, seed=1, optimize=optimize_elf):
    rng, vm = random.Random(seed), VM()
    changed = removed = 0
    for n in range(programs):
        image = elf(generate(rng))
        new, report = optimize(image)
        changed += new != image
        removed += report["removed_instructions"]
        if new == image:
            continue
        if changed % 400 == 0:                  # each VM keeps every program mapped
            vm = VM()
        for _ in range(2):
            data = struct.pack("<7Q", *(rng.choice([0, 1, 256, 1 << 32, rng.getrandbits(64)])
                                        for _ in range(7)))
            if vm.run(image, data) != vm.run(new, data):
                raise AssertionError(f"program {n} (seed {seed}) changed behavior: {report['applied']}")
    return {"seed": seed, "programs": programs, "rewritten": changed,
            "removed_instructions": removed, "mismatches": 0}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--programs", type=int, default=4000)
    p.add_argument("--seed", type=int, default=1)
    a = p.parse_args()
    print(fuzz(a.programs, a.seed))


if __name__ == "__main__":
    main()
