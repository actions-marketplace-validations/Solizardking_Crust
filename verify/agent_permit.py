"""Prove one agent-permit ELF against ``chains/demos/agent_permit.crust``.

Reuses the symbolic sBPF engine of ``verify/x402_release.py``. Every account field, flag, length,
instruction word, the clock and the program id are free. On every path Z3 looks for an input on
which the exit code differs from ``specification`` below, which evaluates ``permitError`` from the
Crust source without the compiler. The engine also requires that no account byte changes and that
nothing is called except the clock.

Assumed, not proved: the sBPF semantics and the runtime-call model in ``verify/x402_release.py``,
the loader and the serialized input layout.
"""
from __future__ import annotations

import hashlib
import time

import z3

from compiler import sbpf_agent_permit as P
from compiler.sbpf_x402_release import DATA, KEY, LAMPORTS, LEN, MAX_DATA_LEN, MAX_PERMITTED_DATA_INCREASE, OWNER
from verify.x402_release import (INPUT, MASK, STACK_BOTTOM, STACK_TOP, Machine, State, Unproved, bv, constant,
                                 equal, evaluate, norm, split_bytes)

SCHEMA = "crust/agent-permit-proof/v1"
END = P.STARTS[P.AGENT] + DATA + P.MIN_AGENT_LEN        # the asset bytes the program may read


class Inputs:
    """One variable per field. Records after the third sit where they do when it holds data."""

    DATA_FIELDS = {
        P.NOTE: (("tag", 8), ("agent", 32), ("delegate", 32), ("owner", 32), ("expires", 8)),
        P.DELEGATE: (),
        P.RECORD: (("kind", 1), ("bump", 1), ("padding", 6), ("profile", 32), ("delegate", 32), ("agent", 32)),
        P.AGENT: (("kind", 1), ("owner", 32), ("rest", P.MIN_AGENT_LEN - 33)),
    }

    def __init__(self):
        self.fixed, self.tail, self.field = {}, {}, {}
        self.count = z3.BitVec("account_count", 64)
        self._put(self.fixed, 0, self.count, 8)
        for index, start in enumerate(P.STARTS):
            for name, off, width in (("dup", 0, 1), ("signer", 1, 1), ("writable", 2, 1), ("executable", 3, 1),
                                     ("pad", 4, 4), ("key", KEY, 32), ("program", OWNER, 32),
                                     ("lamports", LAMPORTS, 8), ("len", LEN, 8)):
                self._field(self.fixed, index, name, start + off, width)
            off = start + DATA
            for name, width in self.DATA_FIELDS[index]:
                self._field(self.fixed, index, "data." + name, off, width)
                off += width
        length = self.field[P.AGENT, "len"]
        self.tail_base = z3.simplify(
            z3.BitVecVal(INPUT + P.STARTS[P.AGENT] + DATA + MAX_PERMITTED_DATA_INCREASE + 8, 64)
            + ((length + 7) & z3.BitVecVal(MASK - 7, 64)))
        self._field(self.tail, "ix", "len", 0, 8)
        self._field(self.tail, "ix", "program_id", P.TAIL_PROGRAM, 32)
        self.now = z3.BitVec("clock.unix_timestamp", 64)

    def _put(self, region, off, var, width):
        for k, byte in enumerate(split_bytes(var, width)):
            region[off + k] = byte

    def _field(self, region, index, name, off, width):
        var = self.field[index, name] = z3.BitVec(f"{index}.{name}", 8 * width)
        self._put(region, off, var, width)

    def get(self, index, name):
        return self.field[index, name]

    def located(self, index):
        """What must hold before the header of account ``index`` may be read."""
        facts = [self.count == 4]
        for i, sizes in enumerate(((P.NOTE_LEN,), (0,), (P.RECORD_LEN,))[:index]):
            facts += [self.get(i, "dup") == 255, z3.Or(*[self.get(i, "len") == n for n in sizes])]
        return z3.And(*facts)


class PermitMachine(Machine):
    def region(self, s, addr, size, write=False):
        g = self.inputs.get
        if isinstance(addr, int):
            if STACK_BOTTOM <= addr and addr + size <= STACK_TOP:
                return s.stack, addr
            off = addr - INPUT
            if write or off < 0 or off + size > END:
                raise Unproved(f"address {addr:#x} is outside the modelled regions")
            index = max((i for i, start in enumerate(P.STARTS) if start <= off), default=-1)
            if index > s.located:
                if self.refute(z3.Not(self.inputs.located(index))) != z3.unsat:
                    raise Unproved(f"account {index} is read before its position is established")
                s.located = index
            if off >= P.STARTS[index] + DATA and index in (P.RECORD, P.AGENT):
                enough = g(index, "len") == P.RECORD_LEN if index == P.RECORD else \
                    z3.UGE(g(index, "len"), P.MIN_AGENT_LEN)
                if self.refute(z3.Not(enough)) != z3.unsat:
                    raise Unproved(f"data of account {index} is read before its length is checked")
            return s.fixed, off
        delta = norm(addr - self.inputs.tail_base)
        if write or not isinstance(delta, int) or delta + size > P.TAIL_PROGRAM + 32:
            raise Unproved("unsupported symbolic address")
        ready = [self.inputs.located(P.AGENT), g(P.AGENT, "dup") == 255,
                 z3.ULE(g(P.AGENT, "len"), MAX_DATA_LEN)]
        if delta >= 8:                                  # the program id follows empty instruction data
            ready.append(g("ix", "len") == 0)
        if self.refute(z3.Not(z3.And(*ready))) != z3.unsat:
            raise Unproved("the instruction is read before its position is established")
        return s.tail, delta


def specification(functions, inputs):
    """The exit code for every input: the account contract, then the Crust rule."""
    g = inputs.get
    record = lambda name: g(P.RECORD, "data." + name)
    note = lambda name: g(P.NOTE, "data." + name)
    shape = z3.And(inputs.located(P.RECORD), g(P.RECORD, "dup") == 255)
    agent = z3.And(g(P.RECORD, "len") == P.RECORD_LEN, g(P.AGENT, "dup") == 255,
                   z3.UGE(g(P.AGENT, "len"), P.MIN_AGENT_LEN), z3.ULE(g(P.AGENT, "len"), MAX_DATA_LEN),
                   g("ix", "len") == 0, equal(g(P.AGENT, "program"), constant(P.CORE_PROGRAM)),
                   g(P.AGENT, "data.kind") == P.AGENT_KIND)
    facts = {
        "recordLive": z3.And(equal(g(P.RECORD, "program"), constant(P.TOOLS_PROGRAM)), record("kind") == P.RECORD_KIND),
        "forThisAgent": equal(record("agent"), g(P.AGENT, "key")),
        "forThisDelegate": equal(record("delegate"), g(P.DELEGATE, "key")),
        "delegateSigned": g(P.DELEGATE, "signer") == 1,
        "noteMatches": z3.And(equal(g(P.NOTE, "program"), g("ix", "program_id")), note("tag") == constant(P.NOTE_TAG),
                              equal(note("agent"), g(P.AGENT, "key")), equal(note("delegate"), g(P.DELEGATE, "key"))),
        "setByOwner": equal(note("owner"), g(P.AGENT, "data.owner")),
        "now": inputs.now, "expiresAt": note("expires"),
    }
    code, trapped = evaluate(functions, "permitError", [facts[n] for n, _ in P.PARAMS])
    nothing = [z3.BoolVal(False)] * 6 + [z3.BitVecVal(0, 64)] * 2
    empty, _ = evaluate(functions, "permitError", nothing)
    bad = z3.BitVecVal(P.ERR_ACCOUNTS, 64)
    return z3.If(z3.Not(shape), bad, z3.If(g(P.RECORD, "len") == 0, empty,
                 z3.If(agent, z3.If(trapped, bad, code), bad)))


def prove(source, image, timeout_ms=30_000):
    started, inputs = time.monotonic(), Inputs()
    want = specification(P.load_rules(source), inputs)
    machine = PermitMachine(image, inputs, timeout_ms)
    paths, codes = [0], {}

    def on_exit(s):
        paths[0] += 1
        if s.calls or s.pdas or any(s.fixed[k] is not v for k, v in inputs.fixed.items()):
            raise Unproved("the program changes an account or calls another program")
        got = bv(s.reg[0])
        answer = machine.refute(got != want)
        if answer != z3.unsat:
            raise Unproved("the exit code differs from the rules" if answer == z3.sat else "undecided")
        value = s.reg[0] if isinstance(s.reg[0], int) else "symbolic"
        codes[value] = codes.get(value, 0) + 1
    machine.run(State(inputs), on_exit)
    if codes.get(0, 0) < 1:
        raise Unproved("no accepting path")
    return {"schema": SCHEMA, "claim": "no modelled input exists on which these ELF bytes and the rules disagree",
            "elf_sha256": hashlib.sha256(image).hexdigest(), "elf_bytes": len(image),
            "source_sha256": hashlib.sha256(source.encode()).hexdigest(), "solver": "z3 " + z3.get_version_string(),
            "result": {"status": "proved", "paths": paths[0], "paths_by_exit_code": {str(k): codes[k] for k in
                       sorted(codes, key=str)}, "seconds": round(time.monotonic() - started, 2)},
            "covers": ["the exit code for every input", "no account byte changes", "no call except the clock"],
            "assumes": ["the sBPF semantics and clock model in verify/x402_release.py", "the loader",
                        "the serialized input layout"]}
