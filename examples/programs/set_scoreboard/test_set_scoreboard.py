#!/usr/bin/env python3
"""Replay the compiled set_scoreboard ELF in a local LiteSVM and compare every step
with an independent integer reference.

    python3 examples/programs/set_scoreboard/test_set_scoreboard.py [PROGRAM.so]

Without an argument the source next to this file is compiled with the repository
compiler (no proof needed). With an argument, that .so is loaded instead, e.g. the
one written by `./crust program ... --out-dir`. Local only: no network, keys,
signing for real transactions, funds or deployment. All data is synthetic.
"""
import hashlib
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))
from native.launchpad_replay import Vm, seed  # noqa: E402

U64 = (1 << 64) - 1
SIZE = 8 + 8 * 4  # discriminator + target, score_a, score_b, decided


def disc(name):
    return hashlib.sha256(name.encode()).digest()[:8]


BOARD_TAG = disc("account:Board")


def load_elf():
    if len(sys.argv) > 1:
        return Path(sys.argv[1]).read_bytes(), sys.argv[1]
    from compiler.program_sbpf import compile_program
    return compile_program((HERE / "set_scoreboard.crust").read_text(encoding="utf-8")).elf, "compiled from source"


# --- independent reference (plain integers, imports nothing from Crust) ------

def won(target, a, b):
    return (a >= target and a >= b + 2) or (b >= target and b >= a + 2)


class Refused(Exception):
    pass


class Ref:
    def __init__(self):
        self.s = None  # None = not opened

    def open(self, target):
        if self.s is not None:
            raise Refused("already opened")
        if target == 0:
            raise Refused("target > 0")
        self.s = [target, 0, 0, 0]

    def point(self, side):
        if self.s is None:
            raise Refused("not opened")
        t, a, b, d = self.s
        if d != 0:
            raise Refused("decided")
        if side == "a":
            a += 1
        else:
            b += 1
        if a > U64 or b > U64:
            raise Refused("overflow")
        self.s = [t, a, b, 1 if won(t, a, b) else 0]


# --- LiteSVM side ------------------------------------------------------------

class Chain:
    def __init__(self, elf, label):
        from solders.keypair import Keypair
        self.vm = Vm({})
        self.prog = seed("set_scoreboard:" + label)
        self.vm.vm.add_program(self.vm.pk(self.prog), elf)
        self.board = Keypair.from_seed(seed("set_scoreboard:board:" + label))
        self.addr = bytes(self.board.pubkey())
        self.vm.put(self.addr, bytes(SIZE), self.prog, (128 + SIZE) * 6960)
        self.ref = Ref()

    def raw(self):
        return self.vm.get(self.addr)[0]

    def state(self):
        data = self.raw()
        if data[:8] == bytes(8):
            return None
        assert data[:8] == BOARD_TAG, data[:8].hex()
        return list(struct.unpack("<4Q", data[8:SIZE]))

    def call(self, op, arg=None):
        before = self.raw()
        if op == "open":
            ix = self.vm.ix(self.prog, disc("global:open") + struct.pack("<Q", arg), (self.addr, True, True))
            code, _ = self.vm.send([ix], signers=[self.board])
        else:
            ix = self.vm.ix(self.prog, disc("global:" + op), (self.addr, False, True))
            code, _ = self.vm.send([ix])
        try:
            if op == "open":
                self.ref.open(arg)
            else:
                self.ref.point("a" if op == "point_a" else "b")
            ref_ok = True
        except Refused:
            ref_ok = False
        got = self.state()
        if ref_ok and code != 0:
            raise AssertionError(f"{op}({arg}) refused with {code}, reference accepts")
        if not ref_ok and code == 0:
            raise AssertionError(f"{op}({arg}) accepted, reference refuses")
        if not ref_ok and self.raw() != before:
            raise AssertionError(f"{op}({arg}) refused but changed the account")
        if got != self.ref.s:
            raise AssertionError(f"{op}({arg}): chain {got} != reference {self.ref.s}")
        if got is not None:
            t, a, b, d = got
            assert d in (0, 1) and (d == 1) == won(t, a, b), got
        return code


def play(c, seq):
    for ch in seq:
        c.call("point_a" if ch == "a" else "point_b")


def main():
    elf, origin = load_elf()
    cases = 0
    refused = 0

    def fresh(label):
        return Chain(elf, label)

    # Passing: straight 11-0 win, then the final score is frozen.
    c = fresh("straight")
    assert c.call("open", 11) == 0; cases += 1
    play(c, "a" * 10); assert c.state() == [11, 10, 0, 0]; cases += 10
    c.call("point_a"); assert c.state() == [11, 11, 0, 1]; cases += 1
    for op in ("point_a", "point_b"):
        assert c.call(op) == (6001 if op == "point_a" else 6002); cases += 1; refused += 1
    assert c.state() == [11, 11, 0, 1]

    # Passing: deuce. 10-10, 11-10 and 11-11 are not decided; 12-11 is not; 13-11 is.
    c = fresh("deuce")
    c.call("open", 11); cases += 1
    play(c, "ab" * 10); assert c.state() == [11, 10, 10, 0]; cases += 20
    play(c, "ab"); assert c.state() == [11, 11, 11, 0]; cases += 2
    play(c, "ba"); assert c.state() == [11, 12, 12, 0]; cases += 2
    c.call("point_b"); assert c.state() == [11, 12, 13, 0]; cases += 1
    c.call("point_b"); assert c.state() == [11, 12, 14, 1]; cases += 1
    assert c.call("point_b") == 6002; cases += 1; refused += 1

    # Passing: B wins 9-11; lead of exactly one at the target does not decide.
    c = fresh("b-wins")
    c.call("open", 11); cases += 1
    play(c, "b" * 9 + "a" * 9 + "b"); assert c.state() == [11, 9, 10, 0]; cases += 19
    c.call("point_b"); assert c.state() == [11, 9, 11, 1]; cases += 1

    # Refusal: target 0 is refused and the account stays unopened; target 1 then works.
    c = fresh("zero-target")
    assert c.call("open", 0) == 6000; cases += 1; refused += 1
    assert c.state() is None
    c.call("open", 1); cases += 1
    c.call("point_a"); assert c.state() == [1, 1, 0, 0]; cases += 1  # lead of one is not enough
    c.call("point_a"); assert c.state() == [1, 2, 0, 1]; cases += 1

    # Refusal: opening an already opened board again is refused, state unchanged.
    assert c.call("open", 5) != 0; cases += 1; refused += 1
    assert c.state() == [1, 2, 0, 1]

    # Refusal: points before open are refused.
    c = fresh("unopened")
    assert c.call("point_a") != 0; cases += 1; refused += 1
    assert c.call("point_b") != 0; cases += 1; refused += 1
    assert c.state() is None

    # Refusal: a point whose score would overflow u64 traps and changes nothing.
    c = fresh("overflow")
    c.call("open", U64); cases += 1
    data = bytearray(c.raw())
    data[16:32] = struct.pack("<2Q", U64, U64)  # plant score_a = score_b = u64::MAX (synthetic, still undecided)
    c.vm.put(c.addr, bytes(data), c.prog, (128 + SIZE) * 6960)
    c.ref.s = [U64, U64, U64, 0]
    assert c.call("point_a") != 0; cases += 1; refused += 1
    assert c.state() == [U64, U64, U64, 0]
    assert c.call("point_b") != 0; cases += 1; refused += 1
    assert c.state() == [U64, U64, U64, 0]

    # Exhaustive sweep: every target 1..4, every sequence of up to 9 points, both sides,
    # plus one extra point after the set ends. Each step is compared with the reference.
    sweep = 0
    for target in range(1, 5):
        for length in range(10):
            for bits in range(1 << length):
                c = fresh(f"sweep-{target}-{length}-{bits}")
                c.call("open", target); sweep += 1
                for i in range(length):
                    c.call("point_a" if (bits >> i) & 1 else "point_b"); sweep += 1
                c.call("point_a"); sweep += 1
                c.call("point_b"); sweep += 1
    print(f"set_scoreboard LiteSVM replay ({origin}): ELF SHA-256 {hashlib.sha256(elf).hexdigest()}")
    print(f"named cases: {cases} ({refused} refusals), all matched the reference")
    print(f"sweep: {sweep} steps over targets 1-4 and all sequences of up to 9 points, all matched the reference")


if __name__ == "__main__":
    main()
