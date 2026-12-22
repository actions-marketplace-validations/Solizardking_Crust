"""Check a PQ authorization gate ELF against its Crust source, symbolically.

Reuses the symbolic sBPF engine of ``verify/x402_release.py``. Every account header field
(duplicate marker, flags, key, owner, lamports, length), every data byte the program may read,
the instruction length and data, the program id and the Clock's slot are free variables; the
slot and the cutover are full 64-bit words. On every path the engine explores, Z3 looks for an
input on which the exit code differs from each of two specifications:

* ``specification``: the account contract below, then ``gateError`` evaluated from the Crust
  source by ``verify.x402_release.evaluate`` (it shares the parser with the compiler, not the
  lowering);
* ``reference``: the same contract, then svm-000001's rule and the three bindings written out by
  hand below, independently of the parser and the source.

The engine also requires that no account byte changes and that nothing is called except the clock.

Assumed, not proved: the sBPF semantics and runtime-call model in ``verify/x402_release.py`` (with
the Clock override below), the loader and the serialized input layout, and Z3.
"""
from __future__ import annotations

import hashlib
import time

import z3

from compiler import sbpf_pq_gate as G
from compiler.sbpf_x402_release import DATA, KEY, LAMPORTS, LEN, OWNER
from verify.x402_release import (INPUT, check_identities, STACK_BOTTOM, STACK_TOP, Machine, State, Unproved, bv, constant,
                                 equal, evaluate, split_bytes)

SCHEMA = "crust/pq-gate-proof/v1"
END = G.IX + 8 + G.IX_DATA_LEN + 32          # instruction data, then the program id


class Inputs:
    DATA_FIELDS = {
        G.VERDICT: (("tag", 8), ("valid", 8), ("digest", 32), ("root", 32)),
        G.RECORD: (("tag", 8), ("status", 8), ("authority", 32), ("root", 32), ("cutover", 8)),
        G.AUTHORITY: (),
    }

    def __init__(self):
        self.fixed, self.field = {}, {}
        self.tail = {}
        self.count = z3.BitVec("account_count", 64)
        self._put(0, self.count, 8)
        for index, start in enumerate(G.STARTS[:3]):
            for name, off, width in (("dup", 0, 1), ("signer", 1, 1), ("writable", 2, 1), ("executable", 3, 1),
                                     ("pad", 4, 4), ("key", KEY, 32), ("program", OWNER, 32),
                                     ("lamports", LAMPORTS, 8), ("len", LEN, 8)):
                self._field(index, name, start + off, width)
            off = start + DATA
            for name, width in self.DATA_FIELDS[index]:
                self._field(index, "data." + name, off, width)
                off += width
        self._field("ix", "len", G.IX, 8)
        self._field("ix", "digest", G.IX + 8, 32)
        self._field("ix", "program_id", G.IX + 8 + G.IX_DATA_LEN, 32)
        self.slot = z3.BitVec("clock.slot", 64)

    def _put(self, off, var, width):
        for k, byte in enumerate(split_bytes(var, width)):
            self.fixed[off + k] = byte

    def _field(self, index, name, off, width):
        var = self.field[index, name] = z3.BitVec(f"{index}.{name}", 8 * width)
        self._put(off, var, width)

    def get(self, index, name):
        return self.field[index, name]

    def located(self, index):
        """What must hold before anything at or after account ``index`` may be read (3 = instruction)."""
        facts = [self.count == 3]
        for i, size in enumerate((G.VERDICT_LEN, G.RECORD_LEN, 0)[:index]):
            facts += [self.get(i, "dup") == 255, self.get(i, "len") == size]
        return z3.And(*facts)


class GateMachine(Machine):
    def region(self, s, addr, size, write=False):
        if not isinstance(addr, int):
            raise Unproved("unsupported symbolic address")
        if STACK_BOTTOM <= addr and addr + size <= STACK_TOP:
            return s.stack, addr
        off = addr - INPUT
        if write or off < 0 or off + size > END:
            raise Unproved(f"address {addr:#x} is outside the modelled regions")
        index = max((i for i, start in enumerate(G.STARTS) if start <= off), default=-1)
        if index > s.located:
            if self.refute(z3.Not(self.inputs.located(index))) != z3.unsat:
                raise Unproved(f"region {index} is read before its position is established")
            s.located = index
        if index == 3 and off >= G.IX + 8:
            if self.refute(z3.Not(self.inputs.get("ix", "len") == G.IX_DATA_LEN)) != z3.unsat:
                raise Unproved("instruction data is read before its length is checked")
        if 0 <= index < 3:
            data = G.STARTS[index] + DATA
            if off + size > data and self.refute(
                    z3.Not(self.inputs.get(index, "len") == (G.VERDICT_LEN, G.RECORD_LEN, 0)[index])) != z3.unsat:
                raise Unproved(f"data of account {index} is read before its length is checked")
        return s.fixed, off

    def syscall(self, s, number):
        from compiler.sbpf_x402_release import GET_CLOCK
        if number != GET_CLOCK:
            raise Unproved(f"unmodelled runtime call {number:#x}")
        r = s.reg
        if not isinstance(r[1], int):
            raise Unproved("a runtime call has an argument that is not concrete")
        # Writes the 40-byte Clock and returns 0. Only the slot (bytes 0..8) is named.
        clock = split_bytes(self.inputs.slot, 8) + [z3.BitVec(f"clock.{k}", 8) for k in range(8, 40)]
        self.write_bytes(s, r[1], clock)
        r[0] = 0
        r[1:6] = ["invalid"] * 5


def shape(inputs):
    return z3.And(inputs.located(3), inputs.get("ix", "len") == G.IX_DATA_LEN)


def facts(inputs):
    """Each fact as the docstring of ``compiler/sbpf_pq_gate.py`` defines it."""
    g = inputs.get
    one = z3.BitVecVal(1, 64)
    return {
        "pqValid": z3.And(equal(g(G.VERDICT, "program"), constant(G.VERIFIER_PROGRAM)),
                          g(G.VERDICT, "data.tag") == constant(G.VERDICT_TAG), g(G.VERDICT, "data.valid") == one),
        "edValid": g(G.AUTHORITY, "signer") == 1,
        "registered": z3.And(equal(g(G.RECORD, "program"), constant(G.REGISTRY_PROGRAM)),
                             g(G.RECORD, "data.tag") == constant(G.RECORD_TAG), g(G.RECORD, "data.status") == one),
        "digestBound": equal(g(G.VERDICT, "data.digest"), g("ix", "digest")),
        "ownerBound": equal(g(G.RECORD, "data.authority"), g(G.AUTHORITY, "key")),
        "keyBound": equal(g(G.VERDICT, "data.root"), g(G.RECORD, "data.root")),
        "slot": inputs.slot,
        "cutover": g(G.RECORD, "data.cutover"),
    }


def specification(functions, inputs):
    code, trapped = evaluate(functions, "gateError", [facts(inputs)[n] for n, _ in G.PARAMS])
    bad = z3.BitVecVal(G.ERR_ACCOUNTS, 64)
    return z3.If(shape(inputs), z3.If(trapped, bad, code), bad)


def reference(inputs):
    """svm-000001's rule and the bindings, by hand: no parser, no source, no lowering."""
    f = facts(inputs)
    authorize = z3.And(f["registered"], f["pqValid"], z3.Or(z3.UGE(f["slot"], f["cutover"]), f["edValid"]))
    c = lambda n: z3.BitVecVal(n, 64)
    code = z3.If(z3.Not(f["digestBound"]), c(6101), z3.If(z3.Not(f["ownerBound"]), c(6102),
                 z3.If(z3.Not(f["keyBound"]), c(6103), z3.If(authorize, c(0), c(6100)))))
    return z3.If(shape(inputs), code, c(G.ERR_ACCOUNTS))


def prove(source, image, timeout_ms=30_000):
    check_identities()
    started, inputs = time.monotonic(), Inputs()
    want = specification(G.load_rules(source), inputs)
    hand = reference(inputs)
    machine = GateMachine(image, inputs, timeout_ms)
    paths, codes = [0], {}

    def on_exit(s):
        paths[0] += 1
        if s.calls or s.pdas or any(s.fixed[k] is not v for k, v in inputs.fixed.items()):
            raise Unproved("the program changes an account or calls another program")
        got = bv(s.reg[0])
        for spec in (want, hand):
            answer = machine.refute(got != spec)
            if answer != z3.unsat:
                raise Unproved("the exit code differs from the rules" if answer == z3.sat else "undecided")
        value = s.reg[0] if isinstance(s.reg[0], int) else "symbolic"
        codes[value] = codes.get(value, 0) + 1
    machine.run(State(inputs), on_exit)
    if codes.get(0, 0) < 1:
        raise Unproved("no accepting path")
    return {"schema": SCHEMA,
            "claim": "no modelled input exists on which these ELF bytes disagree with gateError from the Crust "
                     "source, or with the hand-written svm-000001 rule and bindings",
            "elf_sha256": hashlib.sha256(image).hexdigest(), "elf_bytes": len(image),
            "source_sha256": hashlib.sha256(source.encode()).hexdigest(), "solver": "z3 " + z3.get_version_string(),
            "result": {"status": "proved", "paths": paths[0],
                       "paths_by_exit_code": {str(k): codes[k] for k in sorted(codes, key=str)},
                       "seconds": round(time.monotonic() - started, 2)},
            "covers": ["the exit code for every modelled input: all header fields, all data bytes read, "
                       "the 32-byte instruction, a 64-bit slot and a 64-bit cutover",
                       "no account byte changes", "no call except the clock"],
            "assumes": ["the sBPF semantics in verify/x402_release.py", "the Clock model in verify/pq_gate.py "
                        "(sol_get_clock_sysvar writes 40 bytes, slot first, and returns 0)", "the loader and the "
                        "serialized input layout", "Z3"]}
