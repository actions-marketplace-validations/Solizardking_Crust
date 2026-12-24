#!/usr/bin/env python3
"""Machine-checked Z3 proof for the compiled sBPF v3 ELF against launchpad.crust.

Proves, over ALL possible serialized Solana inputs (not a sample), using Crust's
own symbolic sBPF interpreter (`verify.exact`) and specification (`verify.program.Meaning`):

1. Every short-division core in the compiled ELF computes exact floor(a * b / c).
2. The shared 128-by-64 division routine computes exact floor(r6 * r7 / r8) or
   signals overflow/div-by-zero identically.
3. Every speculative full-word header flag check (acc0, acc1, trade acc2, claim acc2)
   is proved equivalent to byte-level dup/signer/writable checks, preserving exact
   ERR_NO_MATCH vs ERR_ACCOUNT precedence on all 64-bit flag words.
4. For EVERY possible input, executing the compiled ELF bytes from pc = 0
   terminates without fault and produces the EXACT same return code (0 on accept,
   exact error code 1, 2, 3, 4, or 6005..6019 on reject) and the EXACT same
   account mutations as ``examples/launchpad/launchpad.crust`` on ``buy``,
   ``sell``, and ``claim_fees`` (and returns ERR_NO_MATCH = 3 on all other inputs).
5. Every ``ensure`` and ``always`` rule declared in ``launchpad.crust`` for
   ``buy``, ``sell``, and ``claim_fees`` holds.

Nothing in ``build.py`` is trusted: every lemma and the whole-program proof run
directly on the compiled ``.so`` ELF bytes. PCs are untrusted hints only.

Usage (from repo root):
    python3 examples/launchpad/entries/0sumTX-round2/prove.py --elf examples/launchpad/entries/0sumTX-round2/launchpad_sbpf.so --out examples/launchpad/entries/0sumTX-round2/proof.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import multiprocessing
import os
import sys
import time
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
for p in (str(ROOT), str(HERE)):
    if p not in sys.path:
        sys.path.insert(0, p)

import z3

from compiler.program import ERR_NO_MATCH, parse_program
from verify.exact import INPUT, Input, Machine, explore
from verify.program import (
    Meaning,
    Stop,
    _check_divide_shell,
    _core_lemma,
    _core_step,
    _divide_step,
    prove_rule,
    rules_of,
)
from verify.programs import Accept, Divider, Reject, _need, amm_lemmas, compare

from build import (
    ACC0,
    ACC1,
    C_ACC2,
    C_ACC2_DATA_LEN,
    C_IX_LEN,
    C_IX_TAG,
    T_ACC2,
    T_ACC2_DATA_LEN,
    T_IX_LEN,
    T_IX_TAG,
    TAG_BUY,
    TAG_CLAIM,
    TAG_SELL,
    build_program,
)

CHALLENGE_OPS = ("buy", "sell", "claim_fees")
SOURCE_PATH = ROOT / "examples/launchpad/launchpad.crust"

LIMITS = [
    "Proves the compiled ELF bytes against the meaning of buy, sell, and claim_fees in examples/launchpad/launchpad.crust for all serialized inputs, and proves all ensure/always rules on those three instructions.",
    "Other instructions of launchpad.crust are not implemented and are proved to return ERR_NO_MATCH (3).",
    "Trusts Crust's verify.exact sBPF model, Z3's refutations, Solana's serialized input layout, and the runtime's rollback on error.",
    "Does not cover compute limits, the loader, or rules not written in launchpad.crust. An automated proof, not an audit.",
]


@dataclass(frozen=True)
class _BuildAdapter:
    elf: bytes
    program: object
    divider: object
    cores: tuple


def challenge_meaning(program, src):
    """Exact specification of launchpad.crust restricted to buy, sell, claim_fees."""
    for ins in program.instructions:
        if ins.name not in CHALLENGE_OPS:
            continue
        m = Meaning(program, ins, src)
        if m.matches():
            try:
                m.check_accounts()
                m.run()
                return Accept(m.writes)
            except Stop as stop:
                return Reject(stop.code)
    return Reject(ERR_NO_MATCH)


def _prove_writable_flag_lemma(elf: bytes, start_pc: int, ok_pc: int, not_dup_pc: int, not_writable_pc: int, off: int):
    """Prove that the speculative 64-bit writable-account flag check at start_pc:
      - preserves r0, r1, r10 and performs zero memory writes;
      - reaches ok_pc           iff byte(off) == 255 and byte(off + 2) == 1;
      - reaches not_dup_pc      iff byte(off) != 255;
      - reaches not_writable_pc iff byte(off) == 255 and byte(off + 2) != 1.
    """
    stops = (ok_pc, not_dup_pc, not_writable_pc)

    def check(path):
        m = Machine(elf, Input(path))
        m.input.split(off, (0x0001_00FF,))
        r0_in = path.fresh("r0_in")
        m.reg[0] = r0_in
        for r in range(2, 10):
            m.reg[r] = None
        kind, pc = m.run(start_pc, stops)
        _need(kind == "stop", f"flag check left unexpectedly at {pc}")
        _need(m.reg[1] == INPUT and m.reg[10] == Machine.FRAME, "pointer changed in flag check")
        _need(path.equal(m.reg[0], r0_in), "r0 changed in flag check")
        _need(not m.stores and not m.stack and not m.logs, "flag check has side effects")
        dup = m.input.byte(off)
        wr = m.input.byte(off + 2)
        if pc == ok_pc:
            _need(path.equal(dup, 255) and path.equal(wr, 1), "ok_pc reached with bad flags")
        elif pc == not_dup_pc:
            _need(dup != 255, "not_dup_pc reached with dup == 255")
        else:
            _need(path.equal(dup, 255) and wr != 1, "not_writable_pc reached with bad condition")

    return explore(check)


def _writable_flag_step(ok_pc: int, not_dup_pc: int, not_writable_pc: int, off: int):
    def step(m):
        _need(m.reg[1] == INPUT and m.reg[10] == Machine.FRAME, "pointer lost before flag check")
        for r in range(2, 10):
            m.reg[r] = None
        if m.input.byte(off) != 255:
            return not_dup_pc
        if m.input.byte(off + 2) != 1:
            return not_writable_pc
        return ok_pc

    return step


def _prove_claim_acc2_lemma(elf: bytes, labels: dict[str, int]):
    """Prove the claim_fees acc2 flag check at claim.acc2_start."""
    start_pc = labels["claim.acc2_start"]
    ok_pc = labels["claim.acc2_ok"]
    err3_pc = labels["err.3"]
    err1_pc = labels["err.1"]
    stops = (ok_pc, err3_pc, err1_pc)

    def check(path):
        m = Machine(elf, Input(path))
        m.input.split(C_ACC2, (0x0001_00FF,))
        r0_in = path.fresh("r0_in")
        m.reg[0] = r0_in
        for r in range(2, 10):
            m.reg[r] = None
        kind, pc = m.run(start_pc, stops)
        _need(kind == "stop", f"claim acc2 check left unexpectedly at {pc}")
        _need(m.reg[1] == INPUT and m.reg[10] == Machine.FRAME, "pointer changed")
        _need(path.equal(m.reg[0], r0_in), "r0 changed")
        _need(not m.stores and not m.stack and not m.logs, "side effects")
        dup = m.input.byte(C_ACC2)
        wr = m.input.byte(C_ACC2 + 2)
        if dup != 255:
            _need(pc == err3_pc, "bad dup did not go to err.3")
        elif wr == 1:
            _need(pc == ok_pc, "valid flags did not go to ok_pc")
        else:
            matched = (
                m.input.word(C_ACC2_DATA_LEN) == 0
                and m.input.word(C_IX_LEN) == 8
                and m.input.word(C_IX_TAG) == TAG_CLAIM
            )
            _need(pc == (err1_pc if matched else err3_pc), "wrong error on non-writable claim acc2")

    return explore(check)


def _claim_acc2_step(labels: dict[str, int]):
    ok_pc, err3_pc, err1_pc = labels["claim.acc2_ok"], labels["err.3"], labels["err.1"]

    def step(m):
        _need(m.reg[1] == INPUT and m.reg[10] == Machine.FRAME, "pointer lost before claim acc2 check")
        for r in range(2, 10):
            m.reg[r] = None
        if m.input.byte(C_ACC2) != 255:
            return err3_pc
        if m.input.byte(C_ACC2 + 2) == 1:
            return ok_pc
        if (
            m.input.word(C_ACC2_DATA_LEN) == 0
            and m.input.word(C_IX_LEN) == 8
            and m.input.word(C_IX_TAG) == TAG_CLAIM
        ):
            return err1_pc
        return err3_pc

    return step


def _prove_trade_dispatch_lemma(elf: bytes, labels: dict[str, int]):
    """Prove trade acc2 flag + length + ix_len + ix_tag dispatch at trade.dispatch_start."""
    start_pc = labels["trade.dispatch_start"]
    buy_pc = labels["buy.body"]
    sell_pc = labels["sell.body"]
    err3_pc = labels["err.3"]
    err1_pc = labels["err.1"]
    stops = (buy_pc, sell_pc, err3_pc, err1_pc)

    def check(path):
        m = Machine(elf, Input(path))
        m.input.split(T_ACC2, (0x0001_01FF,))
        r0_in = path.fresh("r0_in")
        m.reg[0] = r0_in
        for r in range(2, 10):
            m.reg[r] = None
        kind, pc = m.run(start_pc, stops)
        _need(kind == "stop", f"trade dispatch left unexpectedly at {pc}")
        _need(m.reg[1] == INPUT and m.reg[10] == Machine.FRAME, "pointer changed")
        _need(path.equal(m.reg[0], r0_in), "r0 changed")
        _need(not m.stores and not m.stack and not m.logs, "side effects")
        if m.input.byte(T_ACC2) != 255 or m.input.word(T_ACC2_DATA_LEN) != 0 or m.input.word(T_IX_LEN) != 24:
            _need(pc == err3_pc, "non-matching trade shape did not go to err.3")
            return
        tag = m.input.word(T_IX_TAG)
        if tag == TAG_BUY:
            want = buy_pc if m.input.byte(T_ACC2 + 1) == 1 else err1_pc
            _need(pc == want, "wrong target for TAG_BUY")
        elif tag == TAG_SELL:
            want = sell_pc if (m.input.byte(T_ACC2 + 1) == 1 and m.input.byte(T_ACC2 + 2) == 1) else err1_pc
            _need(pc == want, "wrong target for TAG_SELL")
        else:
            _need(pc == err3_pc, "unknown trade tag did not go to err.3")

    return explore(check)


def _trade_dispatch_step(labels: dict[str, int]):
    buy_pc, sell_pc = labels["buy.body"], labels["sell.body"]
    err3_pc, err1_pc = labels["err.3"], labels["err.1"]

    def step(m):
        _need(m.reg[1] == INPUT and m.reg[10] == Machine.FRAME, "pointer lost before trade dispatch")
        for r in range(2, 10):
            m.reg[r] = None
        if m.input.byte(T_ACC2) != 255 or m.input.word(T_ACC2_DATA_LEN) != 0 or m.input.word(T_IX_LEN) != 24:
            return err3_pc
        tag = m.input.word(T_IX_TAG)
        if tag == TAG_BUY:
            return buy_pc if m.input.byte(T_ACC2 + 1) == 1 else err1_pc
        if tag == TAG_SELL:
            return sell_pc if (m.input.byte(T_ACC2 + 1) == 1 and m.input.byte(T_ACC2 + 2) == 1) else err1_pc
        return err3_pc

    return step


_RULE_CTX: dict = {}


def _init_rule_worker(source_text: str, elf: bytes) -> None:
    program = parse_program(source_text)
    _, cores, divider, _ = build_program()
    adapter = _BuildAdapter(elf=elf, program=program, divider=divider, cores=tuple(cores))
    rules = [(ins, label, line, check) for ins, label, line, check in rules_of(program) if ins.name in CHALLENGE_OPS]
    _RULE_CTX["adapter"] = adapter
    _RULE_CTX["rules"] = rules


def _run_rule_worker(idx: int) -> dict:
    ins, label, line, check = _RULE_CTX["rules"][idx]
    failure = prove_rule(_RULE_CTX["adapter"], ins, check)
    row = {"instruction": ins.name, "rule": label, "line": line, "status": "proved"}
    if failure:
        reason, example = failure
        row.update(status="broken" if example else "not proved", reason=reason)
        if example:
            row["example"] = example
    return row


def prove_entry(elf_path: Path | None = None, jobs: int | None = None, verbose: bool = True) -> dict:
    started = time.time()
    source = SOURCE_PATH.read_text(encoding="utf-8")
    program = parse_program(source)

    built_elf, cores, divider, labels = build_program()
    if elf_path is not None:
        elf = elf_path.read_bytes()
        if elf != built_elf:
            raise ValueError(f"{elf_path} bytes differ from build_program()")
    else:
        elf = built_elf

    adapter = _BuildAdapter(elf=elf, program=program, divider=divider, cores=tuple(cores))

    def log(msg: str) -> None:
        if verbose:
            print(f"[{time.time() - started:5.1f}s] {msg}", flush=True)

    # Step 1: Prove divider & short-division lemmas directly on the ELF bytes.
    log("proving 128-bit divider lemmas...")
    _check_divide_shell(adapter)
    lemmas = amm_lemmas(
        elf,
        Divider(None, divider.start, divider.split, divider.normal, divider.done, divider.overflow),
    )
    cuts = {divider.entry: _divide_step(divider)}
    for i, core in enumerate(cores):
        log(f"proving short division lemma {i + 1}...")
        lemmas[f"short division {i + 1}"] = _core_lemma(adapter, core)
        cuts[core.start] = _core_step(core)

    # Step 2: Prove compositional header/flag lemmas directly on the ELF bytes.
    log("proving header flag lemmas...")
    lemmas["acc0 flags"] = _prove_writable_flag_lemma(
        elf, labels["acc0.flags_start"], labels["acc0.flags_ok"], labels["err.3"], labels["slow.match_then_err_acct"], ACC0
    )
    cuts[labels["acc0.flags_start"]] = _writable_flag_step(
        labels["acc0.flags_ok"], labels["err.3"], labels["slow.match_then_err_acct"], ACC0
    )
    lemmas["acc1 flags"] = _prove_writable_flag_lemma(
        elf, labels["acc1.flags_start"], labels["acc1.flags_ok"], labels["err.3"], labels["slow.match_then_err_acct"], ACC1
    )
    cuts[labels["acc1.flags_start"]] = _writable_flag_step(
        labels["acc1.flags_ok"], labels["err.3"], labels["slow.match_then_err_acct"], ACC1
    )
    lemmas["claim acc2 flags"] = _prove_claim_acc2_lemma(elf, labels)
    cuts[labels["claim.acc2_start"]] = _claim_acc2_step(labels)
    lemmas["trade dispatch"] = _prove_trade_dispatch_lemma(elf, labels)
    cuts[labels["trade.dispatch_start"]] = _trade_dispatch_step(labels)

    # Step 3: Exhaustive symbolic execution of the compiled ELF bytes from pc = 0.
    log("proving whole-program bytecode equivalence against launchpad.crust...")

    def check_path(path):
        machine = Machine(elf, Input(path))
        want = challenge_meaning(program, machine.input)
        compare(path, machine, machine.run(cuts=cuts), want)

    byte_stats = explore(check_path, limit=50_000)
    log(f"bytecode equivalence PROVED ({byte_stats['paths']} paths, {byte_stats['queries']} queries)")

    # Step 4: Prove every ensure / always rule for buy, sell, claim_fees.
    target_rules = [(ins, label, line, check) for ins, label, line, check in rules_of(program) if ins.name in CHALLENGE_OPS]
    workers = jobs if jobs is not None else min(8, os.cpu_count() or 1)
    log(f"proving {len(target_rules)} ensure & always rules (jobs={workers})...")
    if workers > 1:
        with multiprocessing.get_context("spawn").Pool(workers, _init_rule_worker, (source, elf)) as pool:
            rule_results = pool.map(_run_rule_worker, range(len(target_rules)), chunksize=1)
    else:
        rule_results = []
        for ins, label, line, check in target_rules:
            failure = prove_rule(adapter, ins, check)
            row = {"instruction": ins.name, "rule": label, "line": line, "status": "proved"}
            if failure:
                reason, example = failure
                row.update(status="broken" if example else "not proved", reason=reason)
                if example:
                    row["example"] = example
            rule_results.append(row)

    ok = all(r["status"] == "proved" for r in rule_results)
    return {
        "schema": "crust/launchpad-entry-proof/v1",
        "source": "examples/launchpad/launchpad.crust",
        "source_sha256": hashlib.sha256(source.encode()).hexdigest(),
        "instructions_proved": list(CHALLENGE_OPS),
        "elf_sha256": hashlib.sha256(elf).hexdigest(),
        "elf_bytes": len(elf),
        "z3": z3.get_version_string(),
        "status": "proved" if ok else "not proved",
        "bytes": {"status": "proved", **byte_stats, "lemmas": lemmas},
        "rules": rule_results,
        "limits": LIMITS,
        "seconds": round(time.time() - started, 2),
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--elf", type=Path, help="Optional path to .so to verify against build.py")
    ap.add_argument("--out", type=Path, help="Optional path to write JSON proof receipt")
    ap.add_argument("--jobs", type=int, default=None, help="Parallel worker processes for rule proofs")
    args = ap.parse_args()
    receipt = prove_entry(args.elf, jobs=args.jobs)
    text = json.dumps(receipt, indent=2) + "\n"
    if args.out:
        args.out.write_text(text, encoding="utf-8")
    print(f"status: {receipt['status'].upper()} ({receipt['seconds']}s)")
    print(f"elf:    {receipt['elf_bytes']} bytes, sha256={receipt['elf_sha256']}")
    print(f"bytes:  {receipt['bytes']['paths']} paths, {receipt['bytes']['queries']} Z3 queries")
    for name, st in receipt["bytes"]["lemmas"].items():
        print(f"  lemma {name:20s}: {st['paths']} paths, {st['queries']} queries")
    proved_rules = sum(1 for r in receipt["rules"] if r["status"] == "proved")
    print(f"rules:  {proved_rules}/{len(receipt['rules'])} proved")
    if receipt["status"] != "proved":
        sys.exit(1)


if __name__ == "__main__":
    main()
