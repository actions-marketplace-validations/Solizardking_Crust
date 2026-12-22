#!/usr/bin/env python3
"""Run the PQ authorization gate (compiler/sbpf_pq_gate.py) in LiteSVM.

usage: python3 -m native.pq_gate [--source PATH] [--out PATH] [--lean-table PATH]

* ``named_cases``: one case per exit path the program has, with the compute units LiteSVM
  charged for it (this is the "CU per path" table).
* ``grid``: every one of the 2^6 combinations of the six boolean facts, crossed with boundary
  (slot, cutover) pairs including 0 and 2^64-1. Each combination is encoded in accounts, the
  transaction runs, and the exit code is recorded. ``lean_table`` writes the rows as a Lean
  theorem that the Lean ``gateError`` gives exactly those codes, checked by Lean's kernel.

Everything runs inside a local LiteSVM. All program ids and keys are fixed test-only values.
"""
from __future__ import annotations

import argparse
import hashlib
import itertools
import json
from pathlib import Path

from compiler import sbpf_pq_gate as G

ROOT = Path(__file__).resolve().parents[1]
NOTE = ROOT / "examples/crypto-notes/svm-hybrid-pq-authorization"
SOURCE = NOTE / "program.crust"
U64_MAX = (1 << 64) - 1
CUTOVER = 1_000_000
FACTS = ("pqValid", "edValid", "registered", "digestBound", "ownerBound", "keyBound")
# (slot, cutover): below, at and above a small cutover, and the edges of u64.
BOUNDARY = ((CUTOVER - 1, CUTOVER), (CUTOVER, CUTOVER), (CUTOVER + 1, CUTOVER), (0, 0),
            (0, U64_MAX), (U64_MAX - 1, U64_MAX), (U64_MAX, U64_MAX), (U64_MAX, 0))


class GateError(Exception):
    pass


def check(condition, message):
    if not condition:
        raise GateError(message)


def keypair(name):
    from solders.keypair import Keypair
    return Keypair.from_seed(hashlib.sha256(b"crust-pq-gate:test-only:" + name.encode()).digest())


def key(name):
    return bytes(keypair(name).pubkey())


PROGRAM = "gate-program"
DIGEST = hashlib.sha256(b"crust-pq-gate:test-only:intent").digest()
ROOT_KEY = hashlib.sha256(b"crust-pq-gate:test-only:pq-key-root").digest()


def verdict(valid=1, digest=DIGEST, root=ROOT_KEY, tag=G.VERDICT_TAG):
    return tag + valid.to_bytes(8, "little") + digest + root


def record(authority, cutover, status=1, root=ROOT_KEY, tag=G.RECORD_TAG):
    return tag + status.to_bytes(8, "little") + authority + root + cutover.to_bytes(8, "little")


def case(slot=CUTOVER + 5, cutover=CUTOVER, signed=True, **change):
    """An authorized request, then the changes."""
    authority = "authority"
    out = {"slot": slot, "signer": authority, "signed": signed, "authority": key(authority),
           "verdict": {"key": key("verdict"), "program": G.VERIFIER_PROGRAM, "data": verdict()},
           "record": {"key": key("record"), "program": G.REGISTRY_PROGRAM, "data": record(key(authority), cutover)},
           "digest": DIGEST}
    for name, value in change.items():
        if isinstance(value, dict):
            out[name].update(value)
        else:
            out[name] = value
    return out


def from_facts(f, slot, cutover):
    """One encoding of a fact assignment in accounts (the symbolic check covers every encoding)."""
    other = hashlib.sha256(b"crust-pq-gate:test-only:other").digest()
    c = case(slot=slot, cutover=cutover, signed=f["edValid"])
    c["verdict"]["data"] = verdict(valid=1 if f["pqValid"] else 0,
                                   root=ROOT_KEY if f["keyBound"] else other)
    c["record"]["data"] = record(c["authority"] if f["ownerBound"] else key("stranger"), cutover,
                                 status=1 if f["registered"] else 0)
    c["digest"] = DIGEST if f["digestBound"] else other
    return c


def expected(c):
    """The answer written out from svm-000001 and the bindings, without the source or compiler."""
    v, r = c["verdict"], c["record"]
    if len(v["data"]) != 80 or len(r["data"]) != 88 or len(c["digest"]) != 32:
        return 1
    pq = v["program"] == G.VERIFIER_PROGRAM and v["data"][:16] == G.VERDICT_TAG + (1).to_bytes(8, "little")
    reg = r["program"] == G.REGISTRY_PROGRAM and r["data"][:16] == G.RECORD_TAG + (1).to_bytes(8, "little")
    cutover = int.from_bytes(r["data"][80:88], "little")
    if v["data"][16:48] != c["digest"]:
        return 6101
    if r["data"][16:48] != c["authority"]:
        return 6102
    if v["data"][48:80] != r["data"][48:80]:
        return 6103
    return 0 if reg and pq and (c["slot"] >= cutover or c["signed"]) else 6100


def named_cases():
    """One case per exit path (the program has 16 paths; these reach each exit code)."""
    v, r = verdict(), record(key("authority"), CUTOVER)
    yield "hybrid before cutover: both signatures", case(slot=CUTOVER - 1)
    yield "PQ only after cutover: no Ed25519 signature", case(slot=CUTOVER, signed=False)
    yield "PQ only before cutover", case(slot=CUTOVER - 1, signed=False)
    yield "classical alone: verifier says invalid", case(verdict={"data": verdict(valid=0)})
    yield "verdict written by another program", case(verdict={"program": key("another-program")})
    yield "unregistered: record status 0", case(record={"data": record(key("authority"), CUTOVER, status=0)})
    yield "record written by another program", case(record={"program": key("another-program")})
    yield "verifier attested a different digest", case(digest=bytes(32))
    yield "record belongs to another authority", case(record={"data": record(key("stranger"), CUTOVER)})
    yield "verdict for a different PQ key", case(verdict={"data": verdict(root=bytes(32))})
    yield "verdict account has the wrong length", case(verdict={"data": v + b"\0"})
    yield "record account has the wrong length", case(record={"data": r[:80]})
    yield "instruction is not 32 bytes", case(digest=DIGEST + b"\0")


class Lite:
    def __init__(self, elf):
        from solders import __version__
        from solders.litesvm import LiteSVM
        from solders.pubkey import Pubkey
        self.name, self.pk, self.vm = f"LiteSVM (solders {__version__})", Pubkey.from_bytes, LiteSVM()
        self.vm.add_program(self.pk(key(PROGRAM)), elf)
        self.vm.airdrop(keypair("fee-payer").pubkey(), 10 ** 12)

    def set_slot(self, slot):
        clock = self.vm.get_clock()
        clock.slot = slot
        self.vm.set_clock(clock)

    def run(self, c):
        """(exit code, compute units, whether the two data accounts are unchanged)"""
        from solders.account import Account
        from solders.instruction import AccountMeta, Instruction
        from solders.message import Message
        from solders.transaction import Transaction
        pk = self.pk
        rows = []
        for name in ("verdict", "record"):
            a = c[name]
            self.vm.set_account(pk(a["key"]), Account((128 + len(a["data"])) * 6960, a["data"], pk(a["program"])))
            rows.append(a["key"])
        self.set_slot(c["slot"])
        before = [bytes(self.vm.get_account(pk(k)).data) for k in rows]
        metas = [AccountMeta(pk(c["verdict"]["key"]), False, False), AccountMeta(pk(c["record"]["key"]), False, False),
                 AccountMeta(pk(c["authority"]), c["signed"], False)]
        ix = Instruction(pk(key(PROGRAM)), c["digest"], metas)
        payer = keypair("fee-payer")
        signers = [payer] + ([keypair(c["signer"])] if c["signed"] else [])
        self.vm.expire_blockhash()
        result = self.vm.send_transaction(Transaction(signers, Message([ix], payer.pubkey()), self.vm.latest_blockhash()))
        same = [bytes(self.vm.get_account(pk(k)).data) for k in rows] == before
        if hasattr(result, "err"):
            code = getattr(result.err().err, "code", None)
            check(code is not None, f"unexpected runtime error {result.err()}")
            return code, result.meta().compute_units_consumed(), same
        return 0, result.compute_units_consumed(), same


def grid():
    for slot, cutover in BOUNDARY:
        for bits in itertools.product((False, True), repeat=len(FACTS)):
            yield dict(zip(FACTS, bits)), slot, cutover


def run_grid(lite):
    rows = []
    for f, slot, cutover in grid():
        c = from_facts(f, slot, cutover)
        code, cu, same = lite.run(c)
        check(same, "the program changed an account")
        rows.append({"facts": f, "slot": slot, "cutover": cutover, "code": code, "cu": cu,
                     "expected": expected(c)})
    return rows


TABLE_BEGIN = "-- BEGIN GENERATED TABLE (native/pq_gate.py; do not edit)"
TABLE_END = "-- END GENERATED TABLE"


def lean_table(rows) -> str:
    """The grid as Lean data and one kernel-checked theorem over it."""
    b = lambda x: "true" if x else "false"
    lines = [TABLE_BEGIN,
             "/-- Exit codes the emitted sBPF bytes returned in LiteSVM, one row per input:",
             "    (pqValid, edValid, registered, digestBound, ownerBound, keyBound, slot, cutover, code). -/",
             "def observed : List (Bool × Bool × Bool × Bool × Bool × Bool × Nat × Nat × Nat) := ["]
    body = [f"  ({', '.join(b(r['facts'][n]) for n in FACTS)}, {r['slot']}, {r['cutover']}, {r['code']})"
            for r in rows]
    lines += [",\n".join(body), "]", "",
              "set_option maxRecDepth 100000 in",
              "/-- Lean's `gateError` gives exactly the observed exit code on every row. -/",
              "theorem observed_matches_gateError :",
              "    observed.all (fun ⟨p, e, r, d, o, k, s, c, code⟩ => gateError p e r d o k s c == code) = true := by",
              "  decide", "",
              "set_option maxRecDepth 100000 in",
              f"theorem observed_length : observed.length = {len(rows)} := by decide",
              TABLE_END]
    return "\n".join(lines)


def table_rows(text: str):
    """Parse the generated table back out of a Lean file."""
    start, end = text.index(TABLE_BEGIN), text.index(TABLE_END)
    rows = []
    for line in text[start:end].splitlines():
        line = line.strip().rstrip(",")
        if line.startswith("(") and line.endswith(")"):
            parts = [p.strip() for p in line[1:-1].split(",")]
            if len(parts) == 9:
                rows.append(tuple(p == "true" for p in parts[:6]) + tuple(int(p) for p in parts[6:]))
    return rows


def run(source_text, lean_path=None):
    elf = G.compile_pq_gate(source_text)
    lite = Lite(elf)
    paths = []
    for name, c in named_cases():
        code, cu, same = lite.run(c)
        want = expected(c)
        check(same, f"{name}: the program changed an account")
        check(code == want, f"{name}: exit {code}, expected {want}")
        paths.append({"case": name, "exit": code, "compute_units": cu})
    rows = run_grid(lite)
    check(all(r["code"] == r["expected"] for r in rows), "a grid row disagrees with the written rule")
    out = {"schema": "crust/pq-gate-litesvm/v1", "runtime": lite.name,
           "elf_sha256": hashlib.sha256(elf).hexdigest(), "elf_bytes": len(elf),
           "source_sha256": hashlib.sha256(source_text.encode()).hexdigest(),
           "paths": paths,
           "grid": {"rows": len(rows), "facts": list(FACTS), "boundary_pairs": [list(p) for p in BOUNDARY],
                    "codes": {str(k): sum(1 for r in rows if r["code"] == k) for k in sorted({r["code"] for r in rows})},
                    "cu_min": min(r["cu"] for r in rows), "cu_max": max(r["cu"] for r in rows)},
           "keys": "test-only, derived from sha256('crust-pq-gate:test-only:' + name)"}
    table = lean_table(rows)
    if lean_path:
        path = Path(lean_path)
        text = path.read_text(encoding="utf-8")
        if TABLE_BEGIN in text:
            text = text[:text.index(TABLE_BEGIN)] + table + text[text.index(TABLE_END) + len(TABLE_END):]
        else:
            text = text.rstrip("\n") + "\n\n" + table + "\n"
        path.write_text(text, encoding="utf-8")
    return out, rows


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--source", default=str(SOURCE))
    ap.add_argument("--out", help="write the LiteSVM receipt here")
    ap.add_argument("--lean-table", help="rewrite the generated table section of this Lean file")
    args = ap.parse_args(argv)
    out, _ = run(Path(args.source).read_text(encoding="utf-8"), args.lean_table)
    text = json.dumps(out, indent=2, sort_keys=True) + "\n"
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    print(text, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
