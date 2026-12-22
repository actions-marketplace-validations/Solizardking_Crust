"""svm-000003: the PQ authorization gate over the CLAWD PQ key registry's own records.

Like ``sbpf_pq_gate``, this lowers ``authorize`` and ``gateError`` from the Crust source and adds a
fixed adapter that turns accounts into facts. It differs in three ways: the record is the
registry's 120-byte account, the cutover slot is a constant in the program's bytes, and a verdict
has a last slot.

Accounts, in order, all read-only:

0. verdict: 88 bytes, written by ``examples/pq-registry-gate/verifier``. tag ``crustpqv``, valid
   (u64, 1 = valid), the SHA-256 of the intent it verified, the registry commitment that the
   verified key opens to, and the intent's last slot. ``pqValid`` also needs the account to be
   owned by the verifier program.
1. record: 120 bytes, the registry's account. tag ``CLWDPQKR``, version 1, key count, 6 reserved
   bytes, authority, commitment, 8 scheme ids, deposit, registered slot, updated slot.
   ``registered`` also needs the account to be owned by the registry program.
2. authority: the wallet the request is for, with no data. ``edValid`` is its signer flag.

Instruction data: the 32-byte intent digest. A caller must compute it from the action it is about
to perform, never take it from a user. The program reads the Clock and nothing else, writes nothing
and calls nothing else. It does not check that the record is at its PDA: only the registry writes
accounts it owns, and it writes them only at the PDA of the authority they name.

The verifier's id is a test-only fixture. Do not deploy or fund.
"""
from __future__ import annotations

import hashlib

from .errors import CompileError
from .sbpf_finance_wide import elf
from .sbpf_x402_release import (ADDI, CALL, DATA, EXIT, GET_CLOCK, JNEI, KEY, LDX, LDXB, LEN,
                                MAX_PERMITTED_DATA_INCREASE, MOV, MOVI, OR, OWNER, RSHI, STX, SUB,
                                XOR, XORI, Kernel, align8)
from .spec import check_spec, parse_spec_source

VERIFIER_PROGRAM = hashlib.sha256(b"crust-pq-registry-gate:test-only:verifier-program").digest()
# 42u3sULmoTU9FTL26CXeXnDGEHevNy6sqmVQCE4VDDFj, the registry on Solana devnet.
REGISTRY_PROGRAM = bytes.fromhex("2d0f7e7f496b55c731021881af96b69e44d445a3dcd0b8841b8214db056c6d46")
# Test value. A deployment has to choose its own, and changing it means deploying another gate.
CUTOVER_SLOT = 1_000_000

VERDICT, RECORD, AUTHORITY = range(3)
VERDICT_LEN, RECORD_LEN, IX_DATA_LEN = 88, 120, 32
VERDICT_TAG, RECORD_TAG, RECORD_VERSION = b"crustpqv", b"CLWDPQKR", 1
V_VALID, V_DIGEST, V_COMMITMENT, V_LAST = 8, 16, 48, 80
R_VERSION, R_AUTHORITY, R_COMMITMENT, R_UPDATED = 8, 16, 48, 112
ERR_ACCOUNTS = 1
SIZES = (VERDICT_LEN, RECORD_LEN, 0)

AUTHORIZE = (("pqValid", "bool"), ("edValid", "bool"), ("registered", "bool"),
             ("slot", "u64"), ("cutover", "u64"))
PARAMS = (("pqValid", "bool"), ("edValid", "bool"), ("registered", "bool"), ("digestBound", "bool"),
          ("ownerBound", "bool"), ("keyBound", "bool"), ("slot", "u64"), ("cutover", "u64"),
          ("lastSlot", "u64"), ("updated", "u64"))


def _starts():
    out, at = [], 8
    for size in SIZES:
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
            raise CompileError(f"sbpf-pq-registry-gate expects {name} with its documented signature")
    return functions


def compile_pq_registry_gate(source: str, cutover: int = CUTOVER_SLOT) -> bytes:
    if not 0 < cutover < 1 << 64:
        raise CompileError("the cutover slot must be a nonzero u64")
    asm = Kernel(load_rules(source))
    op, jmp = asm.op, asm.jmp
    env = {name: asm.alloc(8) for name, _ in PARAMS}

    def at(reg, index):
        op(MOV, reg, 9)
        op(ADDI, reg, i=STARTS[index])

    def differ(left, lo, right, ro):
        """r5 |= the difference of two 32-byte fields."""
        for k in range(0, 32, 8):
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
    for index, size in enumerate(SIZES):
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
    differ_byte(7, DATA + R_VERSION, RECORD_VERSION); keep_equal("registered")
    differ(6, DATA + V_DIGEST, 9, IX + 8); keep_equal("digestBound")
    differ(7, DATA + R_AUTHORITY, 8, KEY); keep_equal("ownerBound")
    differ(6, DATA + V_COMMITMENT, 7, DATA + R_COMMITMENT); keep_equal("keyBound")
    op(LDX, 2, 6, DATA + V_LAST); op(STX, 10, 2, env["lastSlot"])
    op(LDX, 2, 7, DATA + R_UPDATED); op(STX, 10, 2, env["updated"])
    asm.const(2, cutover); op(STX, 10, 2, env["cutover"])
    clock = asm.alloc(40)
    op(MOV, 1, 10); op(ADDI, 1, i=clock)
    op(CALL, i=GET_CLOCK - (1 << 32) if GET_CLOCK >> 31 else GET_CLOCK)
    jmp(JNEI, 0, 0, "bad_accounts", 0)
    op(LDX, 2, 10, clock); op(STX, 10, 2, env["slot"])

    asm.block(asm.functions["gateError"].body, env, ("gateError",))
    op(EXIT)
    asm.label("trap")                   # gateError has no arithmetic, so nothing jumps here
    asm.label("bad_accounts")
    op(MOVI, 0, i=ERR_ACCOUNTS)
    op(EXIT)
    return elf(asm.code())
