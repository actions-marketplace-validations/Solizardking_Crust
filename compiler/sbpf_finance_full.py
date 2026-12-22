"""One native Crust ELF for all 14 Rootbit finance opcodes.

Layout:

1. The receipted six-op image (opcodes 9-14, ``compile_finance`` on
   ``native/examples/finance.crust``) runs first, byte-for-byte, including
   its account and instruction-shape prelude and the opcode 10 fast path.
   Its only change is the first dispatch jump ("opcode != 10 -> rest of
   the chain"), retargeted to the code appended below; that code sends
   opcode 13 straight to its six-op body and 9, 11, 12 and 14 back to the
   chain (four extra instructions), so their instructions are otherwise
   the ones measured in ``native/receipts/finance-six-op.json``.
2. Appended: a dispatcher for opcodes 1-8 (the opcode is still in r2 and the
   prelude has already run), hottest margins first, Wallet and Claim from ``sbpf_finance_wide``,
   opcodes 3-8 from ``sbpf_finance_amm``, then shared internal functions
   (128-bit muldiv, its ceiling, the two-share path and mul_scale).

Every jump is pc-relative, so the appended block is position independent.
The builder checks the six-op digest and the patch site before patching.
"""
import hashlib
import struct
from pathlib import Path

from . import ast_nodes as A
from .errors import CompileError
from .parser import parse_source
from .typecheck import check_module
from .sbpf_finance import compile_finance
from .sbpf_finance_wide import _shape
from .sbpf_finance_wide import elf, emit_wallet, IX, MOVI, EXIT, JA, JEQI, JGTI, JLTI
from .sbpf_finance_amm import CallAsm, K, emit_swap, emit_add_liquidity, emit_remove_liquidity, \
    emit_pump, emit_schedule, emit_muldiv_fn, emit_claim_cs

SIX_OP_SHA256 = "40322492baf5255a1369d0dcacf28712d15bd525c0a336f1494921412cabed34"
SIX_OP_SOURCE = Path(__file__).resolve().parent.parent / "native" / "examples" / "finance.crust"
HEADER = 120


def _six_op_text(source):
    """Return (patched text, index of the chain's continuation label)."""
    image = compile_finance(source)
    if hashlib.sha256(image).hexdigest() != SIX_OP_SHA256:
        raise CompileError("six-op finance image differs from the receipted binary")
    text = bytearray(image[HEADER:])
    n = len(text) // 8
    sites = [k for k in range(n)
             if text[8 * k] == 0x55 and text[8 * k + 1] == 0x02
             and struct.unpack_from("<i", text, 8 * k + 4)[0] == 10]
    if len(sites) != 1 or struct.unpack_from("<BBhi", text, 8 * (sites[0] - 1)) != (0x79, 0x12, IX + 8, 0):
        raise CompileError("six-op image: expected exactly one 'opcode != 10' dispatch jump after the opcode load")
    k = sites[0]
    chain = k + struct.unpack_from("<h", text, 8 * k + 2)[0] + 1
    struct.pack_into("<h", text, 8 * k + 2, n - k - 1)   # first instruction after the image
    return bytes(text), chain


def tail_code():
    """Opcodes 1-8 with r2 = opcode and the prelude already checked."""
    asm = CallAsm()
    op, jmp = asm.op, asm.jmp
    k = K(asm, "reject")
    for code, label in ((1, "op1"), (6, "op6"), (3, "op3"), (4, "op3"), (7, "op7"), (8, "op8")):
        jmp(JEQI, 2, 0, label, code)
    jmp(JA, 0, 0, "reject")
    for label, emit in (("op3", lambda: emit_swap(k)), ("op5", lambda: emit_add_liquidity(k)),
                        ("op6", lambda: emit_remove_liquidity(k)), ("op7", lambda: emit_pump(k)),
                        ("op8", lambda: emit_schedule(k)), ("op2", lambda: emit_claim_cs(k)),
                        ("op1", lambda: emit_wallet(asm, "reject", immediate=True))):
        asm.label(label)
        emit()
    asm.label("reject")
    op(MOVI, 0, i=1); op(EXIT)
    emit_muldiv_fn(asm)
    return asm.code(), asm.labels


def full_image(source=None):
    text, chain = _six_op_text(source if source is not None else SIX_OP_SOURCE.read_text())
    n = len(text) // 8
    # Claim and Add Liquidity (the tightest margins) dispatch before the
    # bounce of opcodes above 8 back to the six-op chain.
    # Priority Cost (13) is last in the six-op chain; it jumps straight to
    # its body instead of walking the chain's five opcode tests.
    k = chain
    while True:
        c, rr, off, imm = struct.unpack_from("<BBhi", text, 8 * k)
        if (c, rr) != (0x55, 0x02):
            raise CompileError("six-op image: opcode 13 test not found in the dispatch chain")
        if imm == 13:
            break
        k += off + 1
    head = [(JEQI, 2, "op5", 5), (JEQI, 2, "op2", 2), (JLTI, 2, "tail", 9),
            (JEQI, 2, k + 1, 13), (JA, 0, chain, 0)]
    tail, labels = tail_code()
    labels = dict(labels, tail=0)
    code = b""
    for j, (c, r, label, imm) in enumerate(head):
        here = n + j
        target = label if isinstance(label, int) else n + len(head) + labels[label]
        code += struct.pack("<BBhi", c, r, target - here - 1, imm)
    return elf(text + code + tail)


# Opcodes 3-8 source profile (also native/examples/finance_amm.crust).
AMM_PROFILE = """
fn protocol_rate(fee: u64) -> u64 {
    if fee < 5000000 { fee / 2 } else { if fee <= 10000000 { 2500000 } else { 2500000 + (fee - 10000000) / 10 } }
}

fn swap_ok(real_in: u64, real_out: u64, virt_in: u64, virt_out: u64, rate: u64, compound: u64) -> bool {
    rate >= 500000 && rate <= 890000000 && compound <= 10000
        && virt_in <= 18446744073709551615 - real_in && virt_out <= 18446744073709551615 - real_out
        && real_in + virt_in > 0 && real_out + virt_out > 0
}

fn swap_gross(paid_in: u64, eff_in: u64, eff_out: u64) -> u64 {
    muldiv(paid_in, eff_out, eff_in + paid_in)
}

fn swap_fee(basis: u64, rate: u64) -> u64 {
    ceildiv(basis, rate, 1000000000)
}

fn swap_protocol(basis: u64, rate: u64) -> u64 {
    ceildiv(basis, protocol_rate(rate), 1000000000)
}

fn swap_retained(lp: u64, compound: u64) -> u64 {
    muldiv(lp, compound, 10000)
}

fn add_share(deposit: u64, liq: u64, reserve: u64) -> u64 {
    if reserve == 0 { 18446744073709551615 } else { muldiv(deposit, liq, reserve) }
}

fn add_cost(delta: u64, reserve: u64, liq: u64) -> u64 {
    ceildiv(delta, reserve, liq)
}

fn remove_ok(burn: u64, supply: u64) -> bool {
    burn > 0 && burn <= supply
}

fn remove_share(burn: u64, reserve: u64, supply: u64) -> u64 {
    muldiv(burn, reserve, supply)
}

fn pump_cost(sol: u64) -> u64 {
    sol + ceildiv(sol, 195, 10000) + ceildiv(sol, 30, 10000)
}

fn pump_ok(raised: u64, hard: u64) -> bool {
    raised >= 10000000 && hard >= 10000000 && hard <= 91492610144
}

fn pump_quote(net: u64) -> u64 {
    let raw = muldiv(net, 10000, 10225);
    let one = if pump_cost(raw) <= net { raw } else { raw - 1 };
    if pump_cost(one) <= net { one } else { one - 1 }
}

fn pump_bought(q: u64) -> u64 {
    let curve = ceildiv(q, 1073000000000000, 30000000000 + q) - 1;
    if curve < 793100000000000 { curve } else { 793100000000000 }
}

fn pump_spent(bought: u64) -> u64 {
    pump_cost(muldiv(30000000000, bought, 1073000000000000 - bought) + 1)
}

// Same multiplication order and rounding as the kernel's loop.
fn decay(acc: u64, factor: u64, count: u64) -> u64 {
    if count == 0 { acc } else {
        let next = if count % 2 == 1 { muldiv(acc, factor, 1000000000000000000) } else { acc };
        decay(next, muldiv(factor, factor, 1000000000000000000), count / 2)
    }
}

fn schedule_ok(mode: u64, cliff: u64, periods: u64, cut: u64, vol: u64, depth: u64) -> bool {
    mode <= 2 && cliff >= 500000 && cliff <= 890000000 && periods <= 65535
        && vol <= 16777215 && depth <= 16777215
        && (mode != 1 || periods == 0 || (cut <= cliff && periods * cut <= cliff))
        && (mode != 2 || cut <= 10000)
}

fn schedule_variable(vol: u64, depth: u64) -> u64 {
    ceildiv(vol * vol, depth, 100000000000)
}
"""

def compile_finance_full(source):
    """sbpf-finance-full: the exact opcodes 3-8 profile in, the 14-op ELF out."""
    module = parse_source(source)
    if any(isinstance(f, A.FnDecl) and f.name in ("muldiv", "ceildiv") for f in module.items):
        raise CompileError("muldiv and ceildiv are target intrinsics and cannot be redefined")
    check_module(module)
    expected = parse_source(AMM_PROFILE)
    if _shape(module.items) != _shape(expected.items):
        raise CompileError("sbpf-finance-full requires the exact opcodes 3-8 source profile")
    return full_image()
