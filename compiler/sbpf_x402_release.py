"""The x402 `release_escrow` instruction as one sBPF v3 program.

The settlement rules come from ``chains/demos/x402_release.crust``: every
branch in ``releaseError`` and both payout amounts are lowered from that
source. This module supplies the fixed adapter around them:

* parse the eight accounts of the x402 ABI and reject any other shape,
* derive the escrow and settlement-state PDAs,
* read the clock sysvar,
* mark the escrow released and its nonce used, then
* pay the recipient and the treasury with two SPL Token transfers signed by
  the escrow PDA.

Only ``release_escrow`` exists. Any other instruction data is rejected.
``verify/x402_release.py`` checks the emitted bytes against the same source.
"""
from __future__ import annotations

from . import ast_nodes as A
from .anchor_idl import account_discriminator, instruction_discriminator
from .errors import CompileError
from .sbpf_finance_wide import Asm, elf
from .spec import check_spec, parse_spec_source

TOKEN_PROGRAM = bytes.fromhex(
    "06ddf6e1d765a193d9cbe146ceeb79ac1cb485ed5f5b37913a8cf5857eff00a9")
ESCROW_SEED = b"escrow"
STATE_SEED = b"settlement"
RELEASED = 1

ERR_ACCOUNTS = 1          # account shape, ownership, binding or PDA mismatch
ERR_ARITHMETIC = 6010     # a checked operation in the source trapped

FIND_PDA = 1213221432
INVOKE_SIGNED = 2720767109
GET_CLOCK = 0xd56b5fe9

ESCROW, ESCROW_TOKEN, RECIPIENT, TREASURY, CALLER, STATE, NONCE, TOKEN = range(8)
DATA_LEN = (211, 165, 165, 165, 0, 58, 49, None)
KEY, OWNER, LAMPORTS, LEN, DATA = 8, 40, 72, 80, 88
MAX_PERMITTED_DATA_INCREASE = 10_240
MAX_DATA_LEN = 10_485_760

# Field offsets inside account data (see sdk/x402-settlement/abi.json).
E_SENDER, E_RECIPIENT, E_ARBITER, E_MINT = 8, 40, 72, 104
E_AMOUNT, E_FEE_BPS, E_NONCE, E_HASH = 136, 144, 146, 154
E_STATUS, E_EXPIRES, E_RELEASED = 186, 195, 203
N_NONCE, N_HASH, N_USED = 8, 16, 48
S_AUTHORITY = 8
T_MINT, T_OWNER = 0, 32

# Tail, relative to the instruction-length word.
IX_LEN = 40
IX_TAG, IX_HASH, IX_PROGRAM = 8, 16, 48

RELEASE_PARAMS = (
    ("status", "u64"), ("nonceUsed", "bool"), ("callerSigned", "bool"),
    ("callerIsSender", "bool"), ("callerIsArbiter", "bool"),
    ("recipientOwnerOk", "bool"), ("mintOk", "bool"), ("now", "u64"),
    ("expiresAt", "u64"), ("amount", "u64"), ("feeBps", "u64"),
)
SIGNATURES = {
    "releaseError": (RELEASE_PARAMS, "u64"),
    "feeOf": ((("amount", "u64"), ("feeBps", "u64")), "u64"),
    "recipientOf": ((("amount", "u64"), ("fee", "u64")), "u64"),
}

LDDW, LDXB, LDXH, LDX, STB, STXB, STX = 0x18, 0x71, 0x69, 0x79, 0x72, 0x73, 0x7b
ADD, ADDI, SUB, MUL, DIV, DIVI, MOD = 0x0f, 0x07, 0x1f, 0x2f, 0x3f, 0x37, 0x9f
OR, XOR, XORI, ANDI, RSHI = 0x4f, 0xaf, 0xa7, 0x57, 0x77
MOV, MOVI, CALL, EXIT = 0xbf, 0xb7, 0x85, 0x95
JA, JEQ, JEQI, JNE, JNEI = 0x05, 0x1d, 0x15, 0x5d, 0x55
JGT, JGTI, JGE, JLT, JLE = 0x2d, 0x25, 0x3d, 0xad, 0xbd


def align8(n: int) -> int:
    return (n + 7) & ~7


def account_starts() -> list[int]:
    """Input-relative start of each account record, given the fixed lengths."""
    out, at = [], 8
    for size in DATA_LEN:
        out.append(at)
        if size is not None:
            at += DATA + align8(size) + MAX_PERMITTED_DATA_INCREASE + 8
    return out


STARTS = account_starts()


def load_kernel(source: str) -> dict:
    """Parse the spec and return its functions by name."""
    spec = check_spec(parse_spec_source(source))
    functions = {fn.name: fn for fn in spec.helpers}
    for name, (params, ret) in SIGNATURES.items():
        fn = functions.get(name)
        if fn is None or tuple(map(tuple, fn.params)) != params or fn.ret_type != ret:
            raise CompileError(f"sbpf-x402-release expects {name} with its documented signature")
    return functions


class Kernel(Asm):
    """Lower pure u64/bool Crust functions. Values live in stack slots."""

    def __init__(self, functions):
        super().__init__()
        self.functions = functions
        self.frame = 0

    # -- frame and constants -------------------------------------------------
    def alloc(self, size: int) -> int:
        self.frame += align8(size)
        if self.frame > 4096:
            raise CompileError("x402 release exceeds one stack frame")
        return -self.frame

    def const(self, reg: int, value: int):
        value &= (1 << 64) - 1
        if value <= 0x7fffffff:
            self.op(MOVI, reg, i=value)
            return
        low, high = value & 0xffffffff, value >> 32
        self.op(LDDW, reg, i=low - (1 << 32) if low >> 31 else low)
        self.op(0, i=high - (1 << 32) if high >> 31 else high)

    # -- expressions ---------------------------------------------------------
    def fail(self, node, message="unsupported expression in the x402 release kernel"):
        raise CompileError(message, getattr(node, "line", 0), getattr(node, "col", 0))

    def simple(self, node, env):
        return isinstance(node, (A.IntLit, A.BoolLit)) or (
            isinstance(node, A.Ident) and node.name in env)

    def value(self, node, env, reg=0, active=()):
        """Evaluate a node into ``reg``. Clobbers r0, r2 and r3."""
        if isinstance(node, (A.IntLit, A.BoolLit)):
            self.const(reg, int(node.value))
        elif isinstance(node, A.Ident) and node.name in env:
            self.op(LDX, reg, 10, env[node.name])
        elif isinstance(node, A.BinOp) and node.op in ("+", "-", "*", "/", "%"):
            self.pair(node.left, node.right, env, active)
            self.arithmetic(node.op)
            if reg != 0:
                self.op(MOV, reg, 0)
        elif isinstance(node, A.Call):
            self.call(node, env, active)
            if reg != 0:
                self.op(MOV, reg, 0)
        elif isinstance(node, A.If):
            otherwise, done = self.fresh("else"), self.fresh("endif")
            self.branch_false(node.cond, env, otherwise, active)
            self.block(node.then, env, active)
            self.jmp(JA, 0, 0, done)
            self.label(otherwise)
            self.block(node.otherwise, env, active)
            self.label(done)
            if reg != 0:
                self.op(MOV, reg, 0)
        elif isinstance(node, (A.Compare, A.Unary)) or (
                isinstance(node, A.BinOp) and node.op in ("&&", "||")):
            no, done = self.fresh("no"), self.fresh("bool")
            self.branch_false(node, env, no, active)
            self.op(MOVI, 0, i=1)
            self.jmp(JA, 0, 0, done)
            self.label(no)
            self.op(MOVI, 0, i=0)
            self.label(done)
            if reg != 0:
                self.op(MOV, reg, 0)
        else:
            self.fail(node)

    def block(self, body, env, active):
        if isinstance(body, A.If):
            self.value(body, env, 0, active)
            return
        if body is None or body.tail is None:
            self.fail(body)
        env = dict(env)
        for stmt in body.stmts:
            if not isinstance(stmt, A.Let):
                self.fail(stmt)
            self.value(stmt.expr, env, 0, active)
            env[stmt.name] = self.alloc(8)
            self.op(STX, 10, 0, env[stmt.name])
        self.value(body.tail, env, 0, active)

    def pair(self, left, right, env, active):
        """Left operand in r2, right operand in r3."""
        self.value(left, env, 2, active)
        if self.simple(right, env):
            self.value(right, env, 3, active)
            return
        slot = self.alloc(8)
        self.op(STX, 10, 2, slot)
        self.value(right, env, 3, active)
        self.op(LDX, 2, 10, slot)

    def arithmetic(self, op):
        """r0 = r2 op r3, with Crust's checked u64 traps."""
        if op == "+":
            self.op(MOV, 0, 2); self.op(ADD, 0, 3)
            self.jmp(JLT, 0, 2, "trap")
        elif op == "-":
            self.jmp(JGT, 3, 2, "trap")
            self.op(MOV, 0, 2); self.op(SUB, 0, 3)
        elif op == "*":
            done = self.fresh("mul")
            self.jmp(JEQI, 3, 0, done, 0)
            self.op(MOVI, 0, i=-1); self.op(DIV, 0, 3)
            self.jmp(JGT, 2, 0, "trap")
            self.label(done)
            self.op(MOV, 0, 2); self.op(MUL, 0, 3)
        else:
            self.jmp(JEQI, 3, 0, "trap", 0)
            self.op(MOV, 0, 2); self.op(DIV if op == "/" else MOD, 0, 3)

    def call(self, node, env, active):
        fn = self.functions.get(node.name)
        if fn is None or node.name in active or len(node.args) != len(fn.params):
            self.fail(node, f"unsupported call to {node.name} in the x402 release kernel")
        local = {}
        for (param, _), arg in zip(fn.params, node.args):
            if isinstance(arg, A.Ident) and arg.name in env:
                local[param] = env[arg.name]
            else:
                self.value(arg, env, 0, active)
                local[param] = self.alloc(8)
                self.op(STX, 10, 0, local[param])
        self.block(fn.body, local, (*active, node.name))

    def branch_false(self, node, env, label, active=()):
        """Fall through when the condition holds, otherwise jump."""
        if isinstance(node, A.BinOp) and node.op == "&&":
            self.branch_false(node.left, env, label, active)
            self.branch_false(node.right, env, label, active)
        elif isinstance(node, A.BinOp) and node.op == "||":
            yes = self.fresh("or")
            self.branch_true(node.left, env, yes, active)
            self.branch_false(node.right, env, label, active)
            self.label(yes)
        elif isinstance(node, A.Unary) and node.op == "!":
            self.branch_true(node.expr, env, label, active)
        elif isinstance(node, A.Compare) and len(node.ops) == 1:
            op, right = node.ops[0]
            self.pair(node.first, right, env, active)
            self.jmp({"==": JNE, "!=": JEQ, "<": JGE, "<=": JGT, ">": JLE, ">=": JLT}[op],
                     2, 3, label)
        else:
            self.value(node, env, 0, active)
            self.jmp(JEQI, 0, 0, label, 0)

    def branch_true(self, node, env, label, active=()):
        if isinstance(node, A.BinOp) and node.op == "||":
            self.branch_true(node.left, env, label, active)
            self.branch_true(node.right, env, label, active)
        elif isinstance(node, A.Unary) and node.op == "!":
            self.branch_false(node.expr, env, label, active)
        elif isinstance(node, A.Compare) and len(node.ops) == 1:
            op, right = node.ops[0]
            self.pair(node.first, right, env, active)
            self.jmp({"==": JEQ, "!=": JNE, "<": JLT, "<=": JLE, ">": JGT, ">=": JGE}[op],
                     2, 3, label)
        else:
            no = self.fresh("not")
            self.branch_false(node, env, no, active)
            self.jmp(JA, 0, 0, label)
            self.label(no)


def compile_x402_release(source: str) -> bytes:
    asm = Kernel(load_kernel(source))
    op, jmp = asm.op, asm.jmp

    # r9 = input, r8 = instruction-length word, r6 and r7 = account records.
    def account(reg, index):
        op(MOV, reg, 9)
        op(ADDI, reg, i=STARTS[index])

    def differ(left, lo, right, ro, words=4):
        """r5 |= left[lo..] ^ right[ro..]"""
        for k in range(0, 8 * words, 8):
            op(LDX, 2, left, lo + k); op(LDX, 3, right, ro + k)
            op(XOR, 2, 3); op(OR, 5, 2)

    def differ_const(reg, off, raw):
        for k in range(0, len(raw), 8):
            op(LDX, 2, reg, off + k)
            asm.const(3, int.from_bytes(raw[k:k + 8], "little"))
            op(XOR, 2, 3); op(OR, 5, 2)

    def differ_byte(reg, off, expected):
        op(LDXB, 2, reg, off); op(XORI, 2, i=expected); op(OR, 5, 2)

    def nonzero(reg):
        """reg = 1 if reg != 0 else 0, without a branch. Clobbers r4."""
        op(MOVI, 4, i=0); op(SUB, 4, reg); op(OR, reg, 4); op(RSHI, reg, i=63)

    def keep(name, reg):
        env[name] = asm.alloc(8)
        op(STX, 10, reg, env[name])

    def keep_equal(name):
        """Record whether the differences collected in r5 are all zero."""
        nonzero(5); op(XORI, 5, i=1); keep(name, 5)

    env = {}

    # 1. Layout. Each record is located only after the ones before it are checked.
    op(MOV, 9, 1)
    op(LDX, 2, 9, 0); jmp(JNEI, 2, 0, "bad_accounts", len(DATA_LEN))
    for index, size in enumerate(DATA_LEN):
        account(6, index)
        op(LDXB, 2, 6, 0); jmp(JNEI, 2, 0, "bad_accounts", 255)
        op(LDX, 2, 6, LEN)
        if size is not None:
            jmp(JNEI, 2, 0, "bad_accounts", size)
        else:
            jmp(JGTI, 2, 0, "bad_accounts", MAX_DATA_LEN)
    op(MOV, 8, 2); op(ADDI, 8, i=7); op(ANDI, 8, i=-8)
    op(ADDI, 8, i=DATA + MAX_PERMITTED_DATA_INCREASE + 8); op(ADD, 8, 6)
    op(LDX, 2, 8, 0); jmp(JNEI, 2, 0, "bad_accounts", IX_LEN)

    # 2. Identity and binding, collected in r5 and tested once.
    op(MOVI, 5, i=0)
    differ_const(8, IX_TAG, bytes(instruction_discriminator("release_escrow")))
    account(6, ESCROW)
    differ(6, OWNER, 8, IX_PROGRAM)
    differ_const(6, DATA, bytes(account_discriminator("Escrow")))
    differ_byte(6, 2, 1)
    differ(6, DATA + E_HASH, 8, IX_HASH)
    account(7, NONCE)
    differ(7, OWNER, 8, IX_PROGRAM)
    differ_const(7, DATA, bytes(account_discriminator("SettledNonce")))
    differ_byte(7, 2, 1)
    differ(7, DATA + N_NONCE, 6, DATA + E_NONCE, 1)
    differ(7, DATA + N_HASH, 6, DATA + E_HASH)
    account(7, ESCROW_TOKEN)
    differ(7, DATA + T_OWNER, 6, KEY)
    for index in (ESCROW_TOKEN, RECIPIENT, TREASURY):
        account(7, index)
        differ_const(7, OWNER, TOKEN_PROGRAM)
    account(6, TOKEN)
    differ_const(6, KEY, TOKEN_PROGRAM)
    account(6, STATE)                               # r7 is the treasury token account
    differ(6, OWNER, 8, IX_PROGRAM)
    differ_const(6, DATA, bytes(account_discriminator("SettlementState")))
    differ(7, DATA + T_OWNER, 6, DATA + S_AUTHORITY)
    jmp(JNEI, 5, 0, "bad_accounts", 0)

    # 3. Facts the source rules are stated over.
    clock = asm.alloc(40)
    op(MOV, 1, 10); op(ADDI, 1, i=clock)
    op(CALL, i=GET_CLOCK - (1 << 32))
    jmp(JNEI, 0, 0, "bad_accounts", 0)
    env["now"] = clock + 32                         # Clock.unix_timestamp
    account(6, ESCROW)
    op(LDXB, 2, 6, DATA + E_STATUS); keep("status", 2)
    op(LDX, 2, 6, DATA + E_EXPIRES); keep("expiresAt", 2)
    op(LDX, 2, 6, DATA + E_AMOUNT); keep("amount", 2)
    op(LDXH, 2, 6, DATA + E_FEE_BPS); keep("feeBps", 2)
    account(7, NONCE)
    op(LDXB, 2, 7, DATA + N_USED); nonzero(2); keep("nonceUsed", 2)
    account(7, CALLER)
    op(LDXB, 2, 7, 1); nonzero(2); keep("callerSigned", 2)
    op(MOVI, 5, i=0); differ(7, KEY, 6, DATA + E_SENDER); keep_equal("callerIsSender")
    op(MOVI, 5, i=0); differ(7, KEY, 6, DATA + E_ARBITER); keep_equal("callerIsArbiter")
    account(7, RECIPIENT)
    op(MOVI, 5, i=0); differ(7, DATA + T_OWNER, 6, DATA + E_RECIPIENT)
    keep_equal("recipientOwnerOk")
    op(MOVI, 5, i=0); differ(7, DATA + T_MINT, 6, DATA + E_MINT)
    for index in (ESCROW_TOKEN, TREASURY):
        account(7, index)
        differ(7, DATA + T_MINT, 6, DATA + E_MINT)
    keep_equal("mintOk")

    # 4. The source rules.
    asm.call(A.Call(name="releaseError", args=[A.Ident(name=n) for n, _ in RELEASE_PARAMS]), env, ())
    jmp(JNEI, 0, 0, "exit", 0)
    asm.call(A.Call(name="feeOf", args=[A.Ident(name="amount"), A.Ident(name="feeBps")]), env, ())
    keep("fee", 0)
    asm.call(A.Call(name="recipientOf", args=[A.Ident(name="amount"), A.Ident(name="fee")]), env, ())
    keep("recipient", 0)

    # 5. PDAs. The escrow bump is kept because it signs the transfers.
    def seed_text(raw):
        at = asm.alloc(len(raw))
        for k, byte in enumerate(raw):
            op(STB, 10, 0, at + k, byte)
        return at

    def seed_entry(at, base, off, length):
        op(MOV, 2, base); op(ADDI, 2, i=off)
        op(STX, 10, 2, at)
        op(MOVI, 2, i=length); op(STX, 10, 2, at + 8)

    found, bump = asm.alloc(32), asm.alloc(8)

    def derive(seeds, count, index):
        op(MOV, 1, 10); op(ADDI, 1, i=seeds)
        op(MOVI, 2, i=count)
        op(MOV, 3, 8); op(ADDI, 3, i=IX_PROGRAM)
        op(MOV, 4, 10); op(ADDI, 4, i=found)
        op(MOV, 5, 10); op(ADDI, 5, i=bump)
        op(CALL, i=FIND_PDA)
        jmp(JNEI, 0, 0, "bad_accounts", 0)
        op(MOVI, 5, i=0)
        account(6, index)
        differ(6, KEY, 10, found)
        jmp(JNEI, 5, 0, "bad_accounts", 0)

    state_text, state_seeds = seed_text(STATE_SEED), asm.alloc(16)
    seed_entry(state_seeds, 10, state_text, len(STATE_SEED))
    derive(state_seeds, 1, STATE)
    escrow_text, seeds = seed_text(ESCROW_SEED), asm.alloc(64)
    account(6, ESCROW)
    seed_entry(seeds, 10, escrow_text, len(ESCROW_SEED))
    seed_entry(seeds + 16, 6, DATA + E_SENDER, 32)
    seed_entry(seeds + 32, 6, DATA + E_NONCE, 8)
    seed_entry(seeds + 48, 10, bump, 1)
    derive(seeds, 3, ESCROW)                        # leaves r6 at the escrow
    signer = asm.alloc(16)
    seed_entry(signer, 10, seeds, 4)

    # 6. Effects before calls. A failed transfer aborts the whole transaction.
    op(STB, 6, 0, DATA + E_STATUS, RELEASED)
    op(LDX, 2, 10, env["now"]); op(STX, 6, 2, DATA + E_RELEASED)
    account(7, NONCE)
    op(STB, 7, 0, DATA + N_USED, 1)

    # 7. Two SPL Token transfers: escrow -> recipient, escrow -> treasury.
    metas, infos = asm.alloc(48), asm.alloc(168)
    data, instruction = asm.alloc(16), asm.alloc(40)

    def meta(slot, index, writable, signs):
        account(7, index)
        op(MOV, 2, 7); op(ADDI, 2, i=KEY); op(STX, 10, 2, metas + 16 * slot)
        op(MOVI, 2, i=writable | signs << 8); op(STX, 10, 2, metas + 16 * slot + 8)

    def info(slot, index):
        at = infos + 56 * slot
        account(7, index)
        for field, off in ((0, KEY), (8, LAMPORTS), (24, DATA), (32, OWNER)):
            op(MOV, 2, 7); op(ADDI, 2, i=off); op(STX, 10, 2, at + field)
        op(LDX, 2, 7, LEN); op(STX, 10, 2, at + 16)
        op(LDX, 2, 7, DATA + align8(DATA_LEN[index]) + MAX_PERMITTED_DATA_INCREASE)
        op(STX, 10, 2, at + 40)
        for k in range(3):                          # signer, writable, executable
            op(LDXB, 2, 7, 1 + k); op(STXB, 10, 2, at + 48 + k)

    account(6, TOKEN)
    op(MOV, 2, 6); op(ADDI, 2, i=KEY); op(STX, 10, 2, instruction)
    op(MOV, 2, 10); op(ADDI, 2, i=metas); op(STX, 10, 2, instruction + 8)
    op(MOVI, 2, i=3); op(STX, 10, 2, instruction + 16)
    op(MOV, 2, 10); op(ADDI, 2, i=data); op(STX, 10, 2, instruction + 24)
    op(MOVI, 2, i=9); op(STX, 10, 2, instruction + 32)
    op(STB, 10, 0, data, 3)                         # TokenInstruction::Transfer
    meta(0, ESCROW_TOKEN, 1, 0); info(0, ESCROW_TOKEN)
    meta(2, ESCROW, 0, 1); info(2, ESCROW)
    for index, name in ((RECIPIENT, "recipient"), (TREASURY, "fee")):
        meta(1, index, 1, 0); info(1, index)
        op(LDX, 2, 10, env[name]); op(STX, 10, 2, data + 1)
        op(MOV, 1, 10); op(ADDI, 1, i=instruction)
        op(MOV, 2, 10); op(ADDI, 2, i=infos)
        op(MOVI, 3, i=3)
        op(MOV, 4, 10); op(ADDI, 4, i=signer)
        op(MOVI, 5, i=1)
        op(CALL, i=INVOKE_SIGNED - (1 << 32))
        jmp(JNEI, 0, 0, "exit", 0)
    op(MOVI, 0, i=0); op(EXIT)

    asm.label("bad_accounts"); op(MOVI, 0, i=ERR_ACCOUNTS); op(EXIT)
    asm.label("trap"); op(MOVI, 0, i=ERR_ARITHMETIC)
    asm.label("exit"); op(EXIT)
    return elf(asm.code())
