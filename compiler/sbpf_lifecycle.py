"""Compose the audited-shape CTC1 transfer and supply lowerings with native initialization."""
import struct

from .sbpf_pda_cpi import _elf
from .sbpf_supply import compile_supply, MAGIC
from .sbpf_token import compile_token

ROW = struct.Struct("<BBhi")
CODE_OFFSET = 120
A, B, IX1, IX2 = 8, 10440, 10440, 20872


def compile_lifecycle(transfer_source, supply_source):
    transfer, supply = compile_token(transfer_source), compile_supply(supply_source)
    rows, labels, fix = [], {}, []

    def op(code, dst=0, src=0, off=0, imm=0):
        rows.append((code, dst, src, off, imm))

    def jump(code, dst=0, src=0, imm=0, to="reject"):
        fix.append((len(rows), to))
        op(code, dst, src, imm=imm)

    def ld(dst, off, byte=False):
        op(0x71 if byte else 0x79, dst, 1, off)

    def label(name):
        labels[name] = len(rows)

    def copy_words(start, end, dst):
        for k in range(0, end-start, 8):
            ld(2, start+k)
            op(0x7b, 1, 2, dst+k)

    def account(at, signer=False, writable=False):
        for off, expected in ((0,255),(3,0)):
            ld(2, at+off, True)
            jump(0x55, 2, imm=expected)
        if signer:
            ld(2, at+1, True)
            jump(0x55, 2, imm=1)
        if writable:
            ld(2, at+2, True)
            jump(0x55, 2, imm=1)
        ld(2, at+80)
        jump(0x55, 2, imm=96)

    def owner(at, self_offset):
        for k in range(0,32,8):
            ld(2, at+40+k)
            ld(3, self_offset+k)
            jump(0x5d, 2, 3)

    def blank(at):
        for k in range(0,96,8):
            ld(2, at+88+k)
            jump(0x55, 2)

    ld(2, 0)
    jump(0x15, 2, imm=1, to="mint_init")
    jump(0x55, 2, imm=2)
    account(A)
    account(B)
    ld(2, IX2)
    jump(0x15, 2, imm=0, to="cell_init")
    jump(0x55, 2, imm=24)
    ld(2, A+88)
    jump(0x15, 2, imm=MAGIC["mint"], to="supply")
    ld(2, B+88)
    jump(0x15, 2, imm=MAGIC["mint"], to="supply")
    jump(0x05, to="transfer")

    label("mint_init")  # [mint: signer/writable], data = cap (u64).
    account(A, signer=True, writable=True)
    ld(2, IX1)
    jump(0x55, 2, imm=8)
    owner(A, IX1+16)
    blank(A)
    ld(4, IX1+8)
    jump(0x15, 4)
    copy_words(A+8, A+40, A+96)   # Mint identity = its account key.
    copy_words(A+8, A+40, A+128)  # Mint authority = its account key.
    op(0x7b, 1, 4, A+176)
    op(0x7a, 1, off=A+88, imm=MAGIC["mint"])
    jump(0x05, to="ok")

    label("cell_init")  # [cell: signer/writable, mint], empty data.
    account(A, signer=True, writable=True)
    owner(A, IX2+8)
    owner(B, IX2+8)
    blank(A)
    ld(2, B+88)
    jump(0x55, 2, imm=MAGIC["mint"])
    # Strictly bind the stored identity to the reference account.
    for k in range(0,32,8):
        ld(2, B+8+k)
        ld(3, B+96+k)
        jump(0x5d, 2, 3)
    copy_words(B+8, B+40, A+96)
    copy_words(A+8, A+40, A+128)
    op(0x7a, 1, off=A+176, imm=1)  # Classical epoch.
    op(0x7a, 1, off=A+88, imm=MAGIC["cell"])
    label("ok")
    op(0xb7)
    op(0x95)
    label("reject")
    op(0xb7, imm=1)
    op(0x95)

    # Identical bodies with unchanged relative branches and r1 input pointer.
    for name, elf in (("transfer", transfer), ("supply", supply)):
        label(name)
        for code, regs, off, imm in ROW.iter_unpack(elf[CODE_OFFSET:]):
            op(code, regs & 15, regs >> 4, off, imm)
    for i, to in fix:
        code, d, s, _, imm = rows[i]
        rows[i] = (code, d, s, labels[to]-i-1, imm)
    return _elf(rows)
