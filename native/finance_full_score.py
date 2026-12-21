"""Score the native Crust 14-op finance ELF against Rootbit v2.5.0.

score: pair an unmodified ``decisions --full rootbit`` CSV for the Crust ELF
       with the pinned Rootbit baseline CSV, case by case, on the full
       140,000-case official corpus.
fresh: replay fresh seeded cases for all 14 opcodes, including rejections and
       boundary values, on Solders LiteSVM against ``native.finance_reference``
       (Python big integers).  A rejection must fail with the account unchanged.
       With ``--rootbit ELF`` (the pinned Rootbit reference binary, not
       distributed here) every case also runs on Rootbit: outputs and
       accept/reject must agree, and compute units are paired case by case.
"""
import argparse
import csv
import hashlib
import json
import random
import struct
from pathlib import Path

from native.finance_reference import reference

ROOTBIT = "e582f7d8cfd868076718add547b241a0d04b6fce"
BASELINE = "a3f6d6fb04983ab88253ec1c2a7359cb64a1fc14ae21d6c890c40980aa96f832"
CORPUS = "9efd6a62061d39bcda875181901b6516611bc8c7f90e9a1c9c04f7196245d0db"
ROOTBIT_ELF_BYTES = 10248
ROOTBIT_ELF_SHA256 = "f30f6284959c2b461a8ddfed26ab3fc23017a3353d6d3ceda5aad2ae65c7f0fc"
U = (1 << 64) - 1
NAMES = {1: "Wallet", 2: "Claim", 3: "Swap (input fee)", 4: "Swap (output fee)", 5: "Add Liquidity",
         6: "Remove Liquidity", 7: "Pump Curve", 8: "Fee Schedule", 9: "Vesting", 10: "Vault Coverage",
         11: "Rent Transition", 12: "Compute Budget", 13: "Priority Cost", 14: "Block Fit"}


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def stats(values):
    s = sorted(values)
    return dict(mean=round(sum(s) / len(s), 4), min=s[0], p95=s[(len(s) * 95 + 99) // 100 - 1], max=s[-1])


def rows(path):
    with open(path) as f:
        return {(int(r["operation"]), int(r["case"])): (int(r["cu"]), int(r["bytes"])) for r in csv.DictReader(f)}


def score(a):
    if digest(a.baseline) != BASELINE:
        raise SystemExit("baseline differs from the pinned Rootbit Rust CSV")
    if digest(a.corpus) != CORPUS:
        raise SystemExit("corpus differs from the pinned official 140,000-case corpus")
    base, native = rows(a.baseline), rows(a.candidate)
    if base.keys() != native.keys() or len(base) != 140_000:
        raise SystemExit("paired keys or counts differ")
    size = a.elf.stat().st_size
    if {b for _, b in native.values()} != {size}:
        raise SystemExit("harness ELF size differs from the scored ELF")
    per_op, wins, ties, losses = {}, 0, 0, 0
    for op in range(1, 15):
        pairs = [(base[k][0], native[k][0]) for k in sorted(base) if k[0] == op]
        w, t, l = (sum(y < x for x, y in pairs), sum(y == x for x, y in pairs), sum(y > x for x, y in pairs))
        wins, ties, losses = wins + w, ties + t, losses + l
        per_op[NAMES[op]] = dict(opcode=op, count=len(pairs), rootbit=stats(x for x, _ in pairs),
                                 crust=stats(y for _, y in pairs), wins=w, ties=t, losses=l)
    every = [(base[k][0], native[k][0]) for k in base]
    print(json.dumps(dict(
        schema="crust/native-finance-full/v1",
        scope="one native Crust ELF for all 14 opcodes vs the full 14-op Rootbit v2.5.0 reference ELF",
        harness="unmodified decisions --full rootbit (Rust 1.100.1, LiteSVM 0.18.1); output account asserted by the harness",
        rootbit_commit=ROOTBIT, corpus_sha256=CORPUS, baseline_csv_sha256=BASELINE,
        native_csv_sha256=digest(a.candidate), case_count=len(every),
        elf_bytes=size, rootbit_elf_bytes=ROOTBIT_ELF_BYTES, elf_sha256=digest(a.elf),
        aggregate=dict(rootbit=stats(x for x, _ in every), crust=stats(y for _, y in every),
                       wins=wins, ties=ties, losses=losses),
        per_operation=per_op,
    ), indent=2))
    if losses or ties:
        raise SystemExit(1)


# Boundary palette: kernel thresholds and word-size edges, each with +-1.
EDGES = sorted({e + d for e in (0, 2, 10, 12, 20, 64, 128, 1000, 1024, 10_000, 10_225, 16_320, 32_768, 65_535,
                                262_144, 500_000, 1_400_000, 5_000_000, 10_000_000, 16_777_215, 20_000_000,
                                50_000_000, 67_108_864, 890_000_000, 10**9, 1 << 32, 91_492_610_144, 1 << 42,
                                10**11, 30_000_000_000, 793_100_000_000_000, 1_073_000_000_000_000, 10**18,
                                1 << 63, U)
                for d in (-1, 0, 1) if 0 <= e + d <= U})


def _word(rng):
    pick = rng.random()
    if pick < 0.3:
        return rng.choice(EDGES)
    if pick < 0.6:
        return rng.getrandbits(rng.randint(1, 64))
    return rng.randint(0, 10 ** rng.randint(1, 19)) & U


def _realistic(rng, op):
    """Mostly-valid inputs per opcode, so accepts and rejects both occur."""
    r, b = rng.randint, lambda n: rng.getrandbits(n)
    w = [_word(rng) for _ in range(9)]
    if op in (3, 4):
        w[:7] = [b(r(20, 64)), b(r(20, 64)), b(r(0, 40)), b(r(0, 40)), b(r(1, 60)), r(400_000, 900_000_000), r(0, 10_001)]
    elif op == 5:
        w[:6] = [b(r(1, 64)), b(r(1, 64)), b(r(0, 64)), b(r(0, 64)), b(r(0, 64)), b(r(0, 20))]
    elif op == 6:
        d = b(r(1, 64)); w[:6] = [r(0, d), b(r(0, 64)), b(r(0, 64)), d, b(r(0, 30)), b(r(0, 30))]
    elif op == 7:
        w[:2] = [r(9_000_000, 10**12), r(9_000_000, 10**11)]
    elif op == 8:
        w[:9] = [r(0, 3), r(400_000, 900_000_000), r(0, 70_000), r(0, 5_000), r(0, 12_000),
                 b(r(1, 40)), b(r(1, 40)), r(0, 17_000_000), r(0, 17_000_000)]
    elif op == 1:
        w[:5] = [r(9_000_000, 10**12), b(r(1, 64)), r(0, 10_001), b(r(1, 64)), b(r(1, 64))]
    elif op == 2:
        t = b(r(1, 64)); w[:4] = [r(0, t), t, r(0, t), b(r(1, 64))]
    elif op == 9:
        w[:6] = [b(r(1, 40)), b(r(0, 20)), b(r(1, 60)), b(r(1, 40)), b(r(1, 20)), b(r(1, 40))]
    elif op == 10:
        w[:8] = [b(64), b(61), b(61), b(61), b(64), b(61), b(61), b(61)]
    elif op == 11:
        size = r(0, 10_485_761)
        w[:6] = [b(r(0, 40)), size, b(r(0, 40)), rng.choice([size, r(0, 10_485_761)]), r(0, 1 << 32), r(0, 3)]
    elif op == 12:
        w[:6] = [r(0, 2), r(0, 1 << 32), r(0, 1 << 32), 1024 * r(31, 257), b(r(0, 64)), r(0, 65_536)]
    elif op == 13:
        w[:9] = [r(0, 13), r(0, 16_321), r(0, 16_321), r(0, 16_321), r(0, 65), b(r(0, 20)),
                 r(0, 1_400_001), r(0, 67_108_865), b(r(0, 64))]
    elif op == 14:
        w[:5] = [r(0, 50_000_001), r(0, 50_000_001), r(0, 20_000_001), b(r(0, 32)), b(r(0, 32))]
    return w


def _fresh(a):
    from solders.account import Account
    from solders.instruction import AccountMeta, Instruction
    from solders.keypair import Keypair
    from solders.litesvm import LiteSVM
    from solders.pubkey import Pubkey
    from solders.transaction import Transaction
    from solders.transaction_metadata import TransactionMetadata
    vm = LiteSVM()
    payer = Keypair.from_seed(bytes(range(32)))
    vm.airdrop(payer.pubkey(), 10**12)
    pid, key = Pubkey.from_bytes(bytes([42]) * 32), Pubkey.from_bytes(bytes([43]) * 32)
    vm.add_program(pid, a.elf.read_bytes())
    origin = Account(10_000_000, b"\xff" * 48, pid)
    rb_pid = Pubkey.from_bytes(bytes([44]) * 32)
    if a.rootbit:
        if digest(a.rootbit) != ROOTBIT_ELF_SHA256:
            raise SystemExit("--rootbit is not the pinned Rootbit v2.5.0 reference ELF")
        vm.add_program(rb_pid, a.rootbit.read_bytes())
    rb_origin = Account(10_000_000, b"\xff" * 48, rb_pid)
    head = {NAMES[op]: dict(accepted=0, wins=0, ties=0, losses=0, rejected=0, reject_wins=0,
                            reject_ties=0, reject_losses=0) for op in NAMES}
    disagreements = 0
    margin = {NAMES[op]: dict(accepted=None, rejected=None) for op in NAMES}

    def units(meta):
        u = meta.compute_units_consumed
        return u() if callable(u) else u

    def run(program, account, v):
        vm.expire_blockhash()
        vm.set_account(key, account)
        ix = Instruction(program, struct.pack("<10Q", *v), [AccountMeta(key, False, True)])
        r = vm.send_transaction(Transaction.new_signed_with_payer([ix], payer.pubkey(), [payer], vm.latest_blockhash()))
        ok = isinstance(r, TransactionMetadata)
        return ok, struct.unpack("<6Q", bytes(vm.get_account(key).data)), units(r if ok else (r.meta() if callable(r.meta) else r.meta))
    rng = random.Random(a.seed)
    h, mismatches = hashlib.sha256(), 0
    tally = {NAMES[op]: dict(accepted=0, rejected=0) for op in NAMES}
    cu = {NAMES[op]: [] for op in NAMES}
    extra = [0, 15, U]                                       # unknown opcodes reject
    for n in range(a.count):
        op = 1 + n % 14 if n % 50 else rng.choice(extra)
        w = _realistic(rng, op) if rng.random() < 0.7 else [_word(rng) for _ in range(9)]
        v = [op, *w]
        ok, out, spent = run(pid, origin, v)
        expected = reference(v)
        if a.rootbit:
            rb_ok, rb_out, rb_spent = run(rb_pid, rb_origin, v)
            disagreements += (rb_ok, rb_out) != (ok, out)
            if name := NAMES.get(op):
                row, tag = head[name], "" if ok else "reject_"
                row["accepted" if ok else "rejected"] += 1
                row[tag + ("wins" if spent < rb_spent else "ties" if spent == rb_spent else "losses")] += 1
                kind = "accepted" if ok else "rejected"
                m = margin[name]
                m[kind] = rb_spent - spent if m[kind] is None else min(m[kind], rb_spent - spent)
        name = NAMES.get(op)
        if expected is None:
            if name:
                tally[name]["rejected"] += 1
            mismatches += ok or out != (U,) * 6
        else:
            tally[name]["accepted"] += 1
            mismatches += not ok or out != expected
            if ok:
                cu[name].append(spent)
        h.update(struct.pack("<10Q?6Q", *v, ok, *out))
    result = dict(
        schema="crust/native-finance-full-fresh/v1",
        scope="fresh seeded cases for all 14 opcodes (plus unknown opcodes) on Solders LiteSVM vs Python big integers; includes rejections and boundary values",
        seed=a.seed, case_count=a.count, by_operation=tally,
        mismatches=mismatches, rejection_account_unchanged=mismatches == 0,
        elf_bytes=a.elf.stat().st_size, elf_sha256=digest(a.elf), results_sha256=h.hexdigest(),
        success_cu={k: stats(v) for k, v in cu.items() if v},
        **(dict(rootbit_head_to_head=dict(
            rootbit_elf_sha256=ROOTBIT_ELF_SHA256, disagreements=disagreements,
            note="same inputs on both binaries in one LiteSVM; outputs, accept/reject and CU compared case by case",
            by_operation=head, min_margin_cu=margin)) if a.rootbit else {}),
    )
    return result


def fresh(a):
    result = _fresh(a)
    print(json.dumps(result, indent=2))
    if result["mismatches"] or result.get("rootbit_head_to_head", {}).get("disagreements"):
        raise SystemExit(1)


def sweep(a):
    """Head to head over several seeds; one receipt with per-seed rows and totals."""
    if not a.rootbit:
        raise SystemExit("sweep needs --rootbit")
    rows, tot = [], dict(accepted=0, wins=0, ties=0, losses=0, rejected=0, reject_wins=0, reject_ties=0, reject_losses=0)
    mism = dis = 0
    narrow = None
    for seed in a.seeds:
        r = _fresh(argparse.Namespace(elf=a.elf, seed=seed, count=a.count, rootbit=a.rootbit))
        h = r["rootbit_head_to_head"]
        sums = {k: sum(v[k] for v in h["by_operation"].values()) for k in tot}
        for k in tot:
            tot[k] += sums[k]
        mism += r["mismatches"]; dis += h["disagreements"]
        for name, m in h["min_margin_cu"].items():
            for kind, v in m.items():
                if v is not None and (narrow is None or v < narrow[0]):
                    narrow = (v, name, kind)
        rows.append(dict(seed=seed, case_count=a.count, mismatches=r["mismatches"],
                         disagreements=h["disagreements"], results_sha256=r["results_sha256"], **sums))
    print(json.dumps(dict(
        schema="crust/native-finance-full-sweep/v1",
        scope="same seeded inputs on Crust's ELF and Rootbit's pinned ELF in one LiteSVM; outputs, accept/reject and CU compared case by case",
        elf_bytes=a.elf.stat().st_size, elf_sha256=digest(a.elf),
        rootbit_elf_bytes=a.rootbit.stat().st_size, rootbit_elf_sha256=ROOTBIT_ELF_SHA256,
        seeds=rows, totals=dict(tot, mismatches=mism, disagreements=dis),
        narrowest_margin=dict(cu=narrow[0], operation=narrow[1], kind=narrow[2]) if narrow else None,
        note="sampling, not a proof: it supports 'cheaper on every case tried', not 'on every possible input'",
    ), indent=2))
    if mism or dis or tot["ties"] or tot["losses"] or tot["reject_ties"] or tot["reject_losses"]:
        raise SystemExit(1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("score")
    for name in ("baseline", "candidate", "corpus", "elf"):
        s.add_argument(name, type=Path)
    s.set_defaults(fn=score)
    f = sub.add_parser("fresh")
    f.add_argument("elf", type=Path)
    f.add_argument("--seed", type=int, required=True)
    f.add_argument("--count", type=int, default=28_000)
    f.add_argument("--rootbit", type=Path, help="pinned Rootbit reference ELF for a head-to-head lane")
    f.set_defaults(fn=fresh)
    w = sub.add_parser("sweep")
    w.add_argument("elf", type=Path)
    w.add_argument("--rootbit", type=Path, required=True)
    w.add_argument("--seeds", type=int, nargs="+", required=True)
    w.add_argument("--count", type=int, default=28_000)
    w.set_defaults(fn=sweep)
    a = parser.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
