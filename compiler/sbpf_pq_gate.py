"""``gateError`` of a PQ authorization gate spec as a read-only sBPF v3 program.

The rule is svm-000001's ``authorize(pqValid, edValid, registered, slot, cutover)``; ``gateError``
adds digest, owner and key binding. Both functions are lowered from the Crust source by the
``Kernel`` of ``sbpf_x402_release``. This module supplies the fixed adapter that turns accounts
into the eight facts.

Accounts, in order, all read-only:

0. verdict: 80 bytes, the PQ verifier's result. tag ``crustpqv``, valid (u64, 1 = valid), the
   32-byte message digest it verified, and the 32-byte commitment of the PQ key it verified with.
   ``pqValid`` holds only when the account is owned by ``VERIFIER_PROGRAM``. The verifier itself
   (ML-DSA, FN-DSA, ...) is a separate program and out of scope.
1. record: 88 bytes, the PQ key registry record. tag ``crustpqr``, status (u64, 1 = active), the
   Ed25519 authority, the committed PQ key root and the cutover slot. ``registered`` holds only
   when the account is owned by ``REGISTRY_PROGRAM``.
2. authority: the wallet the request is for, with no data. ``edValid`` is its signer flag: the
   runtime has verified its Ed25519 signature over the transaction.

Instruction data: the 32-byte digest of this instruction's intent. The program reads the Clock
sysvar (``slot``) and nothing else. It writes nothing and calls nothing else: it returns 0 or an
error. Any other account count, duplicate account or data length returns ``ERR_ACCOUNTS``.

Program ids and keys are test-only fixtures. Do not deploy or fund.
"""
from __future__ import annotations

import hashlib

from .errors import CompileError
from .sbpf_finance_wide import elf
from .sbpf_x402_release import (CALL, DATA, EXIT, GET_CLOCK, JNEI, KEY, LDX, LDXB, LEN,
                                MAX_PERMITTED_DATA_INCREASE, MOV, MOVI, OR, OWNER, RSHI, STX, SUB,
                                XOR, XORI, ADDI, Kernel, align8)
from .spec import check_spec, parse_spec_source


def _test_id(name: str) -> bytes:
    return hashlib.sha256(b"crust-pq-gate:test-only:" + name.encode()).digest()


VERIFIER_PROGRAM = _test_id("verifier-program")
REGISTRY_PROGRAM = _test_id("registry-program")

VERDICT, RECORD, AUTHORITY = range(3)
VERDICT_LEN, RECORD_LEN, IX_DATA_LEN = 80, 88, 32
VERDICT_TAG, RECORD_TAG = b"crustpqv", b"crustpqr"
V_VALID, V_DIGEST, V_ROOT = 8, 16, 48
R_STATUS, R_AUTHORITY, R_ROOT, R_CUTOVER = 8, 16, 48, 80
ERR_ACCOUNTS = 1
CLOCK_SLOT = 0

PARAMS = (("pqValid", "bool"), ("edValid", "bool"), ("registered", "bool"),
          ("digestBound", "bool"), ("ownerBound", "bool"), ("keyBound", "bool"),
          ("slot", "u64"), ("cutover", "u64"))
AUTHORIZE = (("pqValid", "bool"), ("edValid", "bool"), ("registered", "bool"),
             ("slot", "u64"), ("cutover", "u64"))


def _starts():
    out, at = [], 8
    for size in (VERDICT_LEN, RECORD_LEN, 0):
        out.append(at)
        at += DATA + align8(size) + MAX_PERMITTED_DATA_INCREASE + 8
    return [*out, at]


STARTS = _starts()                      # STARTS[3] is the instruction-length word
IX = STARTS[3]


def load_rules(source: str) -> dict:
    functions = {fn.name: fn for fn in check_spec(parse_spec_source(source)).helpers}
    for name, params, ret in (("gateError", PARAMS, "u64"), ("authorize", AUTHORIZE, "bool")):
        fn = functions.get(name)
        if fn is None or tuple(map(tuple, fn.params)) != params or fn.ret_type != ret:
            raise CompileError(f"sbpf-pq-gate expects {name} with its documented signature")
    return functions


def compile_pq_gate(source: str) -> bytes:
    asm = Kernel(load_rules(source))
    op, jmp = asm.op, asm.jmp
    env = {name: asm.alloc(8) for name, _ in PARAMS}

    def at(reg, index):
        op(MOV, reg, 9)
        op(ADDI, reg, i=STARTS[index])

    def differ(left, lo, right, ro, words=4):
        """r5 |= the difference of two 8*words-byte fields."""
        for k in range(0, 8 * words, 8):
            op(LDX, 2, left, lo + k); op(LDX, 3, right, ro + k); op(XOR, 2, 3); op(OR, 5, 2)

    def differ_const(reg, off, raw):
        for k in range(0, len(raw), 8):
            op(LDX, 2, reg, off + k); asm.const(3, int.from_bytes(raw[k:k + 8], "little"))
            op(XOR, 2, 3); op(OR, 5, 2)

    def differ_byte(reg, off, expected):
        op(LDXB, 2, reg, off); op(XORI, 2, i=expected); op(OR, 5, 2)

    def keep_equal(name):
        """name = (r5 == 0), without a branch; then clear r5."""
        op(MOVI, 4, i=0); op(SUB, 4, 5); op(OR, 5, 4); op(RSHI, 5, i=63); op(XORI, 5, i=1)
        op(STX, 10, 5, env[name]); op(MOVI, 5, i=0)

    # Shape: three distinct accounts with exact lengths, then a 32-byte instruction.
    op(MOV, 9, 1)
    op(LDX, 2, 9, 0); jmp(JNEI, 2, 0, "bad_accounts", 3)
    for index, size in ((VERDICT, VERDICT_LEN), (RECORD, RECORD_LEN), (AUTHORITY, 0)):
        at(6, index)
        op(LDXB, 2, 6, 0); jmp(JNEI, 2, 0, "bad_accounts", 255)
        op(LDX, 2, 6, LEN); jmp(JNEI, 2, 0, "bad_accounts", size)
    op(LDX, 2, 9, IX); jmp(JNEI, 2, 0, "bad_accounts", IX_DATA_LEN)

    # Facts. r6 = verdict, r7 = record, r8 = authority.
    at(6, VERDICT); at(7, RECORD); at(8, AUTHORITY)
    op(MOVI, 5, i=0)
    differ_const(6, OWNER, VERIFIER_PROGRAM); differ_const(6, DATA, VERDICT_TAG)
    differ_const(6, DATA + V_VALID, (1).to_bytes(8, "little")); keep_equal("pqValid")
    differ_byte(8, 1, 1); keep_equal("edValid")
    differ_const(7, OWNER, REGISTRY_PROGRAM); differ_const(7, DATA, RECORD_TAG)
    differ_const(7, DATA + R_STATUS, (1).to_bytes(8, "little")); keep_equal("registered")
    differ(6, DATA + V_DIGEST, 9, IX + 8); keep_equal("digestBound")
    differ(7, DATA + R_AUTHORITY, 8, KEY); keep_equal("ownerBound")
    differ(6, DATA + V_ROOT, 7, DATA + R_ROOT); keep_equal("keyBound")
    op(LDX, 2, 7, DATA + R_CUTOVER); op(STX, 10, 2, env["cutover"])
    clock = asm.alloc(40)
    op(MOV, 1, 10); op(ADDI, 1, i=clock)
    op(CALL, i=GET_CLOCK - (1 << 32) if GET_CLOCK >> 31 else GET_CLOCK)
    jmp(JNEI, 0, 0, "bad_accounts", 0)
    op(LDX, 2, 10, clock + CLOCK_SLOT); op(STX, 10, 2, env["slot"])

    asm.block(asm.functions["gateError"].body, env, ("gateError",))
    op(EXIT)
    asm.label("trap")                   # gateError has no arithmetic, so nothing jumps here
    asm.label("bad_accounts")
    op(MOVI, 0, i=ERR_ACCOUNTS)
    op(EXIT)
    return elf(asm.code())
