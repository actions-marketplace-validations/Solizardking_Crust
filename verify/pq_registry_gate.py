"""Check an svm-000003 gate ELF against its Crust source, symbolically.

The method is ``verify/pq_gate.py``'s: every account header field, every data byte the program may
read, the instruction, the program id and the Clock's slot are free, and on every path Z3 looks for
an input on which the exit code differs from the Crust source, or from the rule written by hand in
``reference``. The cutover is the constant given to ``prove``. No account may change, and nothing
may be called except the clock.

Assumed, not proved: the sBPF semantics in ``verify/x402_release.py``, the Clock model in
``verify/pq_gate.py``, the loader and the serialized input layout, and Z3.
"""
from __future__ import annotations

import hashlib
import time

import z3

from compiler import sbpf_pq_registry_gate as G
from compiler.sbpf_x402_release import DATA, KEY, LAMPORTS, LEN, OWNER
from verify import pq_gate as base
from verify.x402_release import (INPUT, STACK_BOTTOM, STACK_TOP, State, Unproved, bv, check_identities, constant,
                                 equal, evaluate)

SCHEMA = "crust/pq-registry-gate-proof/v1"
END = G.IX + 8 + G.IX_DATA_LEN + 32          # instruction data, then the program id


class Inputs(base.Inputs):
    DATA_FIELDS = {
        G.VERDICT: (("tag", 8), ("valid", 8), ("digest", 32), ("commitment", 32), ("last", 8)),
        G.RECORD: (("tag", 8), ("version", 1), ("count", 1), ("reserved", 6), ("authority", 32),
                   ("commitment", 32), ("schemes", 16), ("deposit", 8), ("registered", 8), ("updated", 8)),
        G.AUTHORITY: (),
    }

    def __init__(self):
        self.fixed, self.field, self.tail = {}, {}, {}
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
            if off != start + DATA + G.SIZES[index]:
                raise ValueError("the modelled fields do not cover the account")
        self._field("ix", "len", G.IX, 8)
        self._field("ix", "digest", G.IX + 8, 32)
        self._field("ix", "program_id", G.IX + 8 + G.IX_DATA_LEN, 32)
        self.slot = z3.BitVec("clock.slot", 64)

    def located(self, index):
        facts = [self.count == 3]
        for i, size in enumerate(G.SIZES[:index]):
            facts += [self.get(i, "dup") == 255, self.get(i, "len") == size]
        return z3.And(*facts)


class GateMachine(base.GateMachine):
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
        if index == 3 and off >= G.IX + 8 and self.refute(
                z3.Not(self.inputs.get("ix", "len") == G.IX_DATA_LEN)) != z3.unsat:
            raise Unproved("instruction data is read before its length is checked")
        if 0 <= index < 3 and off + size > G.STARTS[index] + DATA and self.refute(
                z3.Not(self.inputs.get(index, "len") == G.SIZES[index])) != z3.unsat:
            raise Unproved(f"data of account {index} is read before its length is checked")
        return s.fixed, off


def shape(inputs):
    return z3.And(inputs.located(3), inputs.get("ix", "len") == G.IX_DATA_LEN)


def facts(inputs, cutover):
    """Each fact as the docstring of ``compiler/sbpf_pq_registry_gate.py`` defines it."""
    g = inputs.get
    return {
        "pqValid": z3.And(equal(g(G.VERDICT, "program"), constant(G.VERIFIER_PROGRAM)),
                          g(G.VERDICT, "data.tag") == constant(G.VERDICT_TAG), g(G.VERDICT, "data.valid") == 1),
        "edValid": g(G.AUTHORITY, "signer") == 1,
        "registered": z3.And(equal(g(G.RECORD, "program"), constant(G.REGISTRY_PROGRAM)),
                             g(G.RECORD, "data.tag") == constant(G.RECORD_TAG), g(G.RECORD, "data.version") == 1),
        "digestBound": equal(g(G.VERDICT, "data.digest"), g("ix", "digest")),
        "ownerBound": equal(g(G.RECORD, "data.authority"), g(G.AUTHORITY, "key")),
        "keyBound": equal(g(G.VERDICT, "data.commitment"), g(G.RECORD, "data.commitment")),
        "slot": inputs.slot,
        "cutover": z3.BitVecVal(cutover, 64),
        "lastSlot": g(G.VERDICT, "data.last"),
        "updated": g(G.RECORD, "data.updated"),
    }


def specification(functions, inputs, cutover):
    f = facts(inputs, cutover)
    code, trapped = evaluate(functions, "gateError", [f[n] for n, _ in G.PARAMS])
    bad = z3.BitVecVal(G.ERR_ACCOUNTS, 64)
    return z3.If(shape(inputs), z3.If(trapped, bad, code), bad)


def reference(inputs, cutover):
    """The rule by hand: no parser, no source, no lowering."""
    f = facts(inputs, cutover)
    authorize = z3.And(f["registered"], f["pqValid"], z3.Or(z3.UGE(f["slot"], f["cutover"]), f["edValid"]))
    code = z3.If(authorize, z3.BitVecVal(0, 64), z3.BitVecVal(6100, 64))
    for number, refused in ((6105, z3.UGE(f["updated"], f["cutover"])), (6104, z3.UGT(f["slot"], f["lastSlot"])),
                            (6103, z3.Not(f["keyBound"])), (6102, z3.Not(f["ownerBound"])),
                            (6101, z3.Not(f["digestBound"]))):
        code = z3.If(refused, z3.BitVecVal(number, 64), code)
    return z3.If(shape(inputs), code, z3.BitVecVal(G.ERR_ACCOUNTS, 64))


def prove(source, image, cutover=G.CUTOVER_SLOT, timeout_ms=30_000):
    check_identities()
    started, inputs = time.monotonic(), Inputs()
    specs = (specification(G.load_rules(source), inputs, cutover), reference(inputs, cutover))
    machine = GateMachine(image, inputs, timeout_ms)
    codes = {}

    def on_exit(s):
        if s.calls or s.pdas or any(s.fixed[k] is not v for k, v in inputs.fixed.items()):
            raise Unproved("the program changes an account or calls another program")
        for spec in specs:
            answer = machine.refute(bv(s.reg[0]) != spec)
            if answer != z3.unsat:
                raise Unproved("the exit code differs from the rules" if answer == z3.sat else "undecided")
        value = s.reg[0] if isinstance(s.reg[0], int) else "symbolic"
        codes[value] = codes.get(value, 0) + 1
    machine.run(State(inputs), on_exit)
    if not codes.get(0):
        raise Unproved("no accepting path")
    return {"schema": SCHEMA,
            "claim": "no modelled input exists on which these ELF bytes disagree with gateError from the Crust "
                     "source at this cutover, or with the rule written by hand",
            "elf_sha256": hashlib.sha256(image).hexdigest(), "elf_bytes": len(image), "cutover": cutover,
            "source_sha256": hashlib.sha256(source.encode()).hexdigest(), "solver": "z3 " + z3.get_version_string(),
            "result": {"status": "proved", "paths": sum(codes.values()),
                       "paths_by_exit_code": {str(k): codes[k] for k in sorted(codes, key=str)},
                       "seconds": round(time.monotonic() - started, 2)}}
