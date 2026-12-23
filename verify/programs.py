"""Whole-program proofs for the six Crust programs that run on Solana.

Each ``*_spec`` below says what a program must do for *any* serialized input.
It is ordinary Python, takes its rules from the program's documentation or
reference model rather than from the emitter, and runs both on symbols (to
prove) and on integers (to test against a real sBPF VM).

A spec returns ``Accept(writes, logs)`` or ``Reject(code)``. ``writes`` maps an
input offset to the 8-byte value left there; every other input word must be
unchanged. On rejection the Solana runtime discards account changes, so only
the error code is compared.

    python -m verify.programs [name ...] [--elf PATH] [--json]
"""
import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

from .exact import INPUT, MAX, W, Input, Machine, Unproved, _padd, _poly, explore

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "native") not in sys.path:
    sys.path.insert(0, str(ROOT / "native"))


@dataclass
class Accept:
    writes: dict = field(default_factory=dict)
    logs: tuple = ()


@dataclass
class Reject:
    code: int = 1


# --- Solana's serialized input -------------------------------------------
# count | per account: dup, signer, writable, executable, pad(4), key(32),
# owner(32), lamports, data_len, data, 10240 spare, rent epoch | ix_len, ix,
# program id. Offsets hold once the earlier lengths have been checked.

class Account:
    def __init__(self, src, at, data_len):
        self.src, self.at, self.data = src, at, at + 88
        self.end = self.data + (data_len + 7 & ~7) + 10240 + 8
        self.data_len = data_len

    def unique(self): return self.src.byte(self.at) == 255
    def signer(self): return self.src.byte(self.at + 1) == 1
    def writable(self): return self.src.byte(self.at + 2) == 1
    def executable(self): return self.src.byte(self.at + 3) != 0
    def sized(self): return self.src.word(self.at + 80) == self.data_len
    def key(self): return self.at + 8
    def owner(self): return self.at + 40


def same32(src, a, b):
    return all(src.word(a + k) == src.word(b + k) for k in range(0, 32, 8))


# --- specifications ------------------------------------------------------

def hello_spec(src):
    return Accept(logs=(b"Hello, world!",))


def counter_spec(src):
    """One unique, signing, writable, non-executable 8-byte account: add one."""
    a = Account(src, 8, 8)
    if not (src.word(0) == 1 and a.unique() and a.signer() and a.writable()
            and not a.executable() and a.sized()):
        return Reject()
    value = src.word(a.data)
    return Reject() if value == MAX else Accept({a.data: value + 1})


def checked_debit_spec(src):
    """No accounts, three words (before, amount, after): after == before - amount."""
    if not (src.word(0) == 0 and src.word(8) == 24):
        return Reject()
    before, amount, after = (src.word(16 + 8 * i) for i in range(3))
    return Accept() if amount <= before and before - amount == after else Reject()


def finance_spec(src):
    """Operations 9 to 14 of the reference model; every other operation rejects."""
    from finance_reference import reference
    a = Account(src, 8, 48)
    if not (src.word(0) == 1 and a.writable() and a.sized()):
        return Reject()
    if not (src.word(a.end) == 80 and same32(src, a.owner(), a.end + 88)):
        return Reject()
    v = [src.word(a.end + 8 + 8 * i) for i in range(10)]
    op = next((op for op in range(9, 15) if v[0] == op), None)
    out = reference([op] + v[1:]) if op else None
    return Reject() if out is None else Accept({a.data + 8 * i: x for i, x in enumerate(out)})


CTC1 = int.from_bytes(b"CTC1", "little")  # magic, classical mode, reserved zeros


def token_spec(src):
    """CTC1 transfer: cell = magic, mint, authority, balance, nonce, epoch."""
    if src.word(0) != 2:
        return Reject()
    a = Account(src, 8, 96)
    if not (a.unique() and a.writable() and not a.executable() and a.sized()):
        return Reject()
    b = Account(src, a.end, 96)
    if not (b.unique() and b.writable() and not b.executable() and b.sized()):
        return Reject()
    ix, (mint, auth, balance, nonce, epoch) = b.end, (8, 40, 72, 80, 88)
    if not (a.signer() and src.word(ix) == 24
            and src.word(a.data) == CTC1 and src.word(b.data) == CTC1
            and same32(src, a.owner(), ix + 32) and same32(src, b.owner(), ix + 32)
            and same32(src, a.key(), a.data + auth) and same32(src, a.data + mint, b.data + mint)):
        return Reject()
    amount, want_nonce, want_epoch = (src.word(ix + 8 + 8 * i) for i in range(3))
    have, seen = src.word(a.data + balance), src.word(a.data + nonce)
    if not (src.word(a.data + epoch) != 0 and src.word(a.data + epoch) == want_epoch
            and src.word(b.data + epoch) != 0 and seen == want_nonce and seen != MAX):
        return Reject()
    received = src.word(b.data + balance) + amount
    if amount == 0 or amount > have or received > MAX:
        return Reject()
    return Accept({a.data + balance: have - amount, b.data + balance: received,
                   a.data + nonce: seen + 1})


def amm_spec(src):
    """Constant-product pool, 0.3% fee rounded down, floor quote, u64 reserves."""
    from draft_amm_reference import (ERR_ALREADY_INIT, ERR_NO_LIQUIDITY, ERR_SLIPPAGE,
                                     ERR_ZERO_INPUT, INIT, POOL_HEADER, SWAP_X_FOR_Y, SWAP_Y_FOR_X)
    a = Account(src, 8, 24)
    if not (src.word(0) == 1 and a.writable() and a.sized()):
        return Reject()
    if not (src.word(a.end) == 24 and same32(src, a.owner(), a.end + 32)):
        return Reject()
    tag, amount, minimum = (src.word(a.end + 8 + 8 * i) for i in range(3))
    kind, x, y = a.data, a.data + 8, a.data + 16
    if tag == INIT:
        if src.word(kind) != 0:
            return Reject(ERR_ALREADY_INIT)
        if amount == 0 or minimum == 0:
            return Reject(ERR_ZERO_INPUT)
        return Accept({kind: POOL_HEADER, x: amount, y: minimum})
    if tag == SWAP_X_FOR_Y:
        into, out = x, y
    elif tag == SWAP_Y_FOR_X:
        into, out = y, x
    else:
        return Reject(ERR_NO_LIQUIDITY)
    if src.word(kind) != POOL_HEADER:
        return Reject(ERR_NO_LIQUIDITY)
    if amount == 0:
        return Reject(ERR_ZERO_INPUT)
    reserve_in, reserve_out = src.word(into), src.word(out)
    net = amount - amount * 3 // 1000
    if reserve_in + net > MAX:
        return Reject(ERR_NO_LIQUIDITY)
    quote = net * reserve_out // (reserve_in + net)
    if quote == 0 or quote >= reserve_out:
        return Reject(ERR_NO_LIQUIDITY)
    if quote < minimum:
        return Reject(ERR_SLIPPAGE)
    if reserve_in + amount > MAX:
        return Reject(ERR_NO_LIQUIDITY)
    return Accept({into: reserve_in + amount, out: reserve_out - quote})


LIMITS = [
    "Proves the compiled instructions against the specification in verify/programs.py, for any serialized input.",
    "Trusts this checker's model of sBPF, Z3's refutations, Solana's input layout and the runtime's rollback on error.",
    "Does not cover compute limits, the loader, or whether the specification is what a user wants.",
    "An automated check, not an audit.",
]


# --- proving -------------------------------------------------------------

def _need(ok, what):
    if not ok:
        raise Unproved(what)


def compare(path, machine, end, want):
    """Every observable of the finished run equals the specification."""
    kind, pc = end
    if kind == "fault":
        # The VM aborts the transaction, which is a rejection without a code.
        raise Unproved(f"the program faults at instruction {pc}")
    _need(kind == "exit", f"stopped at {pc}")
    code = machine.reg[0]
    if isinstance(want, Reject):
        _need(want.code != 0 and path.equal(code, want.code), f"error code is not {want.code}")
        return
    _need(path.equal(code, 0), "the program rejects an input the specification accepts")
    _need(tuple(machine.logs) == tuple(want.logs), f"logs {machine.logs!r}")
    for off in {**machine.stores, **want.writes}:
        expected = want.writes[off] if off in want.writes else machine.input.word(off)
        _need(path.equal(machine.final(off), expected), f"input word {off} has the wrong final value")


def prove_spec(elf, spec, cuts=None, splits=None):
    """``splits`` lists (offset, values) to consider one at a time; it only divides the work."""
    def check(path):
        machine = Machine(elf, Input(path))
        for off, values in splits or ():
            machine.input.split(off, values)
        compare(path, machine, machine.run(cuts=cuts and cuts(path)), spec(machine.input))
    return explore(check)


def prove_finance(elf):
    # The operation, and Rent's exemption factor, which multiplies a product.
    return prove_spec(elf, finance_spec, splits=((10400, range(9, 15)), (10448, (1, 2))))


# The AMM inlines one 64x64/64 divider per direction. Reasoning about it in
# place would mix it with everything else, so it is proved once as lemmas about
# the program's own instructions and then used as a step. These offsets are
# hints, not assumptions: a wrong one makes the proof fail, never pass.

@dataclass(frozen=True)
class Divider:
    fee: int        # r0 = floor(amount * 3 / 1000), possibly computed in parts
    start: int      # r6 * r7 / r8, r8 != 0
    split: int      # (r9 * 2^64 + r5) / r8
    normal: int     # the same with r2 >= 2^63 and r9 < r2
    done: int       # quotient in r0
    overflow: int   # quotient does not fit


DIVIDERS = (Divider(75, 86, 181, 237, 290, 576), Divider(337, 348, 443, 499, 552, 576))
LOW32 = (1 << 32) - 1


def _is_floor(path, q, a, d):
    """Prove q == floor(a / d), given d > 0, from q*d <= a < q*d + d."""
    rest = a - q * d
    return (path.refuted(_padd({(): -1}, _poly(rest), -1))
            and path.refuted(_padd(_poly(rest), _poly(d), -1)))


def _finish(machine, q, pc):
    """Leave a divider: only r0 (quotient), r1 and the frame pointer survive."""
    for r in range(2, 10):
        machine.reg[r] = None
    machine.reg[0] = q
    return pc


def _quotient_step(a, d, done, overflow):
    """Replace a divider by the lemma about it: r0 = floor(a / d), or overflow."""
    def step(m):
        _need(m.reg[1] == INPUT, "input pointer lost before a division")
        n, k = a(m.reg), d(m.reg)
        _need(k > 0, "division by zero")
        q = n // k
        return _finish(m, None, overflow) if q > MAX else _finish(m, q, done)
    return step


def _lemma(elf, at, stops, setup, goal, cuts=None):
    def check(path):
        m = Machine(elf, Input(path))
        for r in range(2, 10):
            m.reg[r] = None
        m.reg[0] = None
        ghost = setup(path, m.reg)
        kind, pc = m.run(at, stops, cuts and cuts(path))
        _need(kind == "stop", f"left the divider at {pc}")
        _need(m.reg[1] == INPUT and m.reg[10] == Machine.FRAME, "a pointer register changed")
        _need(not m.stores and not m.stack and not m.logs, "the divider has side effects")
        goal(path, m.reg, pc, ghost)
    return explore(check)


def _wide(R):
    return R[9] * W + R[5]


def amm_lemmas(elf, d):
    """The divider at ``d`` computes floor(r6 * r7 / r8), or reports overflow."""
    ends = (d.done, d.overflow)

    def quotient(path, R, pc, ghost):
        a, k = ghost
        if pc == d.done:
            _need(_is_floor(path, R[0], a, k), "wrong quotient")
        else:
            _need(path.refuted(_poly(k * W - a - 1)),
                  "reports overflow for a quotient that fits")

    def normal_in(path, R):
        R[2], R[9], R[5] = path.fresh("d"), path.fresh("hi"), path.fresh("lo")
        R[4] = LOW32
        path.assume(_poly(R[2] - (1 << 63)))
        path.assume(_poly(R[2] - R[9] - 1))
        return _wide(R), R[2]

    def split_in(path, R):
        R[8], R[9], R[5] = path.fresh("d"), path.fresh("hi"), path.fresh("lo")
        R[4] = LOW32
        path.assume(_poly(R[8] - 1))
        return _wide(R), R[8]

    def split_cuts(path):
        step = _quotient_step(_wide, lambda R: R[2], d.done, d.overflow)

        def at_normal(m):
            R = m.reg
            _need(R[2] >= 1 << 63 and R[9] < R[2] and path.equal(R[4], LOW32), "divisor not normalized")
            return step(m)
        return {d.normal: at_normal}

    def start_in(path, R):
        R[6], R[7], R[8] = path.fresh("a"), path.fresh("b"), path.fresh("d")
        path.assume(_poly(R[8] - 1))
        return R[6] * R[7], R[8]

    def product(path, R, pc, ghost):
        a, k = ghost
        if pc != d.split:
            return quotient(path, R, pc, ghost)
        _need(path.equal(_wide(R), a) and path.equal(R[8], k) and path.equal(R[4], LOW32), "wrong 128-bit product")
        _need(path.refuted(_poly(R[9] - W)) and path.refuted(_poly(R[5] - W)), "product words out of range")

    return {"normalized division": _lemma(elf, d.normal, ends, normal_in, quotient),
            "128/64 division": _lemma(elf, d.split, ends, split_in, quotient, split_cuts),
            "128-bit product": _lemma(elf, d.start, (d.split,) + ends, start_in, product)}


def prove_amm(elf):
    lemmas = {}
    for name, d in zip(("x for y", "y for x"), DIVIDERS):
        for lemma, stats in amm_lemmas(elf, d).items():
            lemmas[f"{name}: {lemma}"] = stats

    def fee_step(d):
        def step(m):
            fee = m.input.word(10384) * 3 // 1000
            _need(m.input.path.equal(m.reg[0], fee), "wrong fee")
            m.reg[0] = fee
            return d.fee
        return step

    def cuts(path):
        steps = {d.start: _quotient_step(lambda R: R[6] * R[7], lambda R: R[8], d.done, d.overflow)
                 for d in DIVIDERS}
        return {**steps, **{d.fee: fee_step(d) for d in DIVIDERS}}
    return {**prove_spec(elf, amm_spec, cuts), "lemmas": lemmas}


@dataclass(frozen=True)
class Program:
    source: str
    target: str
    spec: object
    claim: str
    prove: object = None


PROGRAMS = {
    "hello": Program("native/examples/hello.crust", "sbpf-hello", hello_spec,
                     "logs exactly \"Hello, world!\", succeeds and changes nothing"),
    "counter": Program("native/examples/counter.crust", "sbpf-counter", counter_spec,
                       "adds one, or rejects a bad account and u64 overflow"),
    "checked-debit": Program("native/examples/checked_debit.crust", "sbpf-canary", checked_debit_spec,
                             "succeeds exactly when after = before - amount without underflow"),
    "finance": Program("native/examples/finance.crust", "sbpf-finance", finance_spec,
                       "operations 9 to 14 match the integer reference; every other operation rejects", prove_finance),
    "token": Program("stdlib/token.crust", "sbpf-token", token_spec,
                     "moves the amount, conserves the total, bumps the nonce, or rejects"),
    "draft-amm": Program("native/examples/draft_amm.crust", "sbpf-draft-amm", amm_spec,
                         "init and both swaps follow the pool formula exactly, with 128-bit quotes and checked reserves", prove_amm),
}


def prove(name, elf):
    """Try to prove one program. ``status`` is "proved" or "not proved"."""
    program, start = PROGRAMS[name], time.time()
    row = {"program": name, "elf_sha256": hashlib.sha256(elf).hexdigest(), "elf_bytes": len(elf),
           "claim": program.claim}
    try:
        stats = program.prove(elf) if program.prove else prove_spec(elf, program.spec)
        row.update(status="proved", **stats)
    except Unproved as error:
        row.update(status="not proved", reason=str(error))
    row["seconds"] = round(time.time() - start, 1)
    return row


def program_elf(name):
    """Build one program from its Crust source."""
    program = PROGRAMS[name]
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "program.so"
        subprocess.run([sys.executable, "-m", "crustcli", "compile", program.source, "--target", program.target,
                        "--out", str(out)], cwd=ROOT, check=True, capture_output=True)
        return out.read_bytes()


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m verify.programs", description="Prove Crust programs.")
    parser.add_argument("name", nargs="*", choices=[*PROGRAMS, []], help="default: all six")
    parser.add_argument("--elf", type=Path, help="check this file instead of building from source")
    parser.add_argument("--out", type=Path, help="write a JSON receipt")
    args = parser.parse_args(argv)
    names = args.name or list(PROGRAMS)
    if args.elf and len(names) != 1:
        parser.error("--elf needs exactly one program name")
    rows = []
    for name in names:
        row = prove(name, args.elf.read_bytes() if args.elf else program_elf(name))
        rows.append(row)
        detail = f"{row['paths']} paths" if row["status"] == "proved" else row["reason"]
        print(f"{name}: {row['status']} ({detail}, {row['seconds']} s). {row['claim']}.", flush=True)
    if args.out:
        receipt = {"schema": "crust/program-proofs/v1", "limits": LIMITS, "programs": rows}
        args.out.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    return 0 if all(r["status"] == "proved" for r in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
