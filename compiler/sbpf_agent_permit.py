"""``permitError`` from ``chains/demos/agent_permit.crust`` as a read-only sBPF v3 program.

Accounts, in order, all read-only:

0. note: 112 bytes, owned by this program. tag, agent, delegate, owner, expires_at. Demo format.
1. delegate: the wallet asking to act. It must sign, and it holds no data.
2. record: Metaplex's ExecutionDelegateRecordV1, 104 bytes, or the empty account a revoke leaves.
3. agent: the Metaplex Core asset.

The instruction carries no data. The program writes nothing and calls nothing except the clock: it
returns 0 or an error. It cannot act for the agent, hold funds, or stop anyone who skips it.
"""
from __future__ import annotations

from .errors import CompileError
from .sbpf_finance_wide import elf
from .sbpf_x402_release import (ADD, ADDI, ANDI, CALL, DATA, EXIT, GET_CLOCK, JGTI, JNEI, KEY, LDX, LDXB, LEN,
                                MAX_DATA_LEN, MAX_PERMITTED_DATA_INCREASE, MOV, MOVI, OR, OWNER, STX, SUB, XOR, XORI,
                                RSHI, JEQI, Kernel, align8)
from .spec import check_spec, parse_spec_source

NOTE, DELEGATE, RECORD, AGENT = range(4)
NOTE_LEN, RECORD_LEN, MIN_AGENT_LEN = 112, 104, 43
NOTE_TAG = b"crustnot"
N_AGENT, N_DELEGATE, N_OWNER, N_EXPIRES = 8, 40, 72, 104
# Metaplex ExecutionDelegateRecordV1 and Core AssetV1, from mpl-agent a46fba6 and mpl-core c85a8f2.
RECORD_KIND, R_DELEGATE, R_AGENT = 2, 40, 72
AGENT_KIND, A_OWNER = 1, 1
TOOLS_PROGRAM = bytes.fromhex(
    "06bf0e86b2c62859008f48047ba29f0c8c868103043ef5605ee16488b772f22f")  # TLREGni9ZEyGC3vnPZtqUh95xQ8oPqJSvNjvB7FGK8S
CORE_PROGRAM = bytes.fromhex(
    "af54ab10bd97a542a09ef7b39889dd0cd394a4cce9dfa6cdc97ebe2d235ba748")  # CoREENxT6tW1HoK8ypY1SxRMZTcVPm7R94rH4PZNhX7d
ERR_ACCOUNTS = 1
TAIL_PROGRAM = 8                                # after the instruction-length word, with no data

PARAMS = (("recordLive", "bool"), ("forThisAgent", "bool"), ("forThisDelegate", "bool"),
          ("delegateSigned", "bool"), ("noteMatches", "bool"), ("setByOwner", "bool"),
          ("now", "u64"), ("expiresAt", "u64"))


def _starts():
    out, at = [], 8
    for size in (NOTE_LEN, 0, RECORD_LEN):
        out.append(at)
        at += DATA + align8(size) + MAX_PERMITTED_DATA_INCREASE + 8
    return [*out, at]


STARTS = _starts()                              # the last one assumes a record with data


def load_rules(source: str) -> dict:
    functions = {fn.name: fn for fn in check_spec(parse_spec_source(source)).helpers}
    fn = functions.get("permitError")
    if fn is None or tuple(map(tuple, fn.params)) != PARAMS or fn.ret_type != "u64":
        raise CompileError("sbpf-agent-permit expects permitError with its documented signature")
    return functions


def compile_agent_permit(source: str) -> bytes:
    asm = Kernel(load_rules(source))
    op, jmp = asm.op, asm.jmp
    env = {name: asm.alloc(8) for name, _ in PARAMS}

    def at(reg, index):
        op(MOV, reg, 9)
        op(ADDI, reg, i=STARTS[index])

    def differ(left, lo, right, ro):
        """r5 |= the difference of two 32-byte keys."""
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

    def header(reg, index, size):
        at(reg, index)
        op(LDXB, 2, reg, 0); jmp(JNEI, 2, 0, "bad_accounts", 255)
        op(LDX, 2, reg, LEN)
        if size is not None:
            jmp(JNEI, 2, 0, "bad_accounts", size)

    # Shape. Each account is located only after the ones before it are checked.
    op(MOV, 9, 1)
    op(LDX, 2, 9, 0); jmp(JNEI, 2, 0, "bad_accounts", 4)
    header(6, NOTE, NOTE_LEN)
    header(6, DELEGATE, 0)
    header(6, RECORD, None)
    op(MOVI, 5, i=0)
    for name in env:
        op(STX, 10, 5, env[name])
    jmp(JEQI, 2, 0, "decide", 0)                # revoked or never granted: every fact stays false
    jmp(JNEI, 2, 0, "bad_accounts", RECORD_LEN)
    header(7, AGENT, None)
    jmp(JGTI, 2, 0, "bad_accounts", MAX_DATA_LEN)
    op(MOVI, 3, i=MIN_AGENT_LEN); jmp(0x2d, 3, 2, "bad_accounts")
    op(MOV, 8, 2); op(ADDI, 8, i=7); op(ANDI, 8, i=-8)
    op(ADDI, 8, i=DATA + MAX_PERMITTED_DATA_INCREASE + 8); op(ADD, 8, 7)
    op(LDX, 2, 8, 0); jmp(JNEI, 2, 0, "bad_accounts", 0)
    differ_const(7, OWNER, CORE_PROGRAM); differ_byte(7, DATA, AGENT_KIND)
    jmp(JNEI, 5, 0, "bad_accounts", 0)

    # Facts, from the accounts named in the module docstring.
    differ_const(6, OWNER, TOOLS_PROGRAM); differ_byte(6, DATA, RECORD_KIND); keep_equal("recordLive")
    differ(6, DATA + R_AGENT, 7, KEY); keep_equal("forThisAgent")
    at(1, DELEGATE)
    differ(6, DATA + R_DELEGATE, 1, KEY); keep_equal("forThisDelegate")
    differ_byte(1, 1, 1); keep_equal("delegateSigned")
    at(6, NOTE)
    differ(6, OWNER, 8, TAIL_PROGRAM); differ_const(6, DATA, NOTE_TAG)
    differ(6, DATA + N_AGENT, 7, KEY); differ(6, DATA + N_DELEGATE, 1, KEY); keep_equal("noteMatches")
    differ(6, DATA + N_OWNER, 7, DATA + A_OWNER); keep_equal("setByOwner")
    op(LDX, 2, 6, DATA + N_EXPIRES); op(STX, 10, 2, env["expiresAt"])
    clock = asm.alloc(40)
    op(MOV, 1, 10); op(ADDI, 1, i=clock); op(CALL, i=GET_CLOCK - (1 << 32) if GET_CLOCK >> 31 else GET_CLOCK)
    jmp(JNEI, 0, 0, "bad_accounts", 0)
    op(LDX, 2, 10, clock + 32); op(STX, 10, 2, env["now"])

    asm.label("decide")
    asm.block(asm.functions["permitError"].body, env, ("permitError",))
    op(EXIT)
    asm.label("trap")                           # permitError has no arithmetic, so nothing jumps here
    asm.label("bad_accounts")
    op(MOVI, 0, i=ERR_ACCOUNTS)
    op(EXIT)
    return elf(asm.code())
