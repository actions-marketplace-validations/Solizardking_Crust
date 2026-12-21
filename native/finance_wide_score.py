"""Receipts for the isolated native wide image: Wallet (1) and Claim (2).

score: pair the pinned Rust harness CSV for the isolated wide ELF with the
       unmodified full Rootbit baseline CSV (success-only corpus).
fresh: replay fresh seeded cases, including rejections, on Solders LiteSVM
       against Python big integers.  A development cross-check, not a ranking.
"""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import random
import statistics
import struct

BASELINE = "a3f6d6fb04983ab88253ec1c2a7359cb64a1fc14ae21d6c890c40980aa96f832"
ROOTBIT = "e582f7d8cfd868076718add547b241a0d04b6fce"
U = 2**64 - 1


def digest(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def stats(values):
    xs = sorted(values)
    return dict(mean=statistics.mean(xs), min=xs[0], p95=xs[(95 * len(xs) + 99) // 100 - 1], max=xs[-1])


OPS = {1: "Wallet", 2: "Claim"}


def rows(p):
    with Path(p).open() as f:
        return {(int(r["operation"]), int(r["case"])): int(r["cu"])
                for r in csv.DictReader(f) if int(r["operation"]) in OPS}


def reference(op, w):
    """Independent big-integer semantics; None means reject."""
    if op == 1:
        floor, raised, bps, paid, request = w[:5]
        if not (floor >= 10_000_000 and 1 <= bps <= 10_000):
            return None
        limit = max(floor, raised) * bps // 10_000
        left = max(limit - paid, 0)
        return (1, limit, left, int(request <= left), 0, 0)
    if op == 2:
        paid, raised, used, purchased = w[:4]
        if not (raised > 0 and paid <= raised and used <= raised):
            return None
        return (1, paid * purchased // raised, paid * (raised - used) // raised, 0, 0, 0)
    return None


def score(a):
    if digest(a.baseline) != BASELINE:
        raise SystemExit("baseline differs from the pinned Rootbit Rust CSV")
    base, native = rows(a.baseline), rows(a.candidate)
    with a.corpus.open() as f:
        fixtures = [r for r in csv.reader(f)]
    keys = [(int(r[1]), int(r[0])) for r in fixtures]
    if len(keys) != 10000 * len(OPS) or len(set(keys)) != len(keys) or set(keys) != base.keys() or base.keys() != native.keys():
        raise SystemExit("paired keys or counts differ")
    wide = {(2, int(r[0])) for r in fixtures if int(r[1]) == 2 and int(r[3]) >> 42}

    def block(ks):
        pairs = [(base[k], native[k]) for k in ks]
        return dict(count=len(pairs), rootbit=stats(x for x, _ in pairs), crust=stats(y for _, y in pairs),
                    wins=sum(y < x for x, y in pairs), ties=sum(y == x for x, y in pairs),
                    losses=sum(y > x for x, y in pairs))
    info = dict(
        schema="crust/native-finance-wide/v2",
        scope="isolated two-op (Wallet, Claim) ELF vs full 14-op Rootbit; development measurement, not a ranking",
        harness="unmodified decisions --full rootbit; LiteSVM 0.18.1; output account asserted by the harness",
        rootbit_commit=ROOTBIT, case_count=len(keys), accepted=len(keys),
        elf_bytes=a.elf.stat().st_size, elf_sha256=digest(a.elf),
        filtered_corpus_sha256=digest(a.corpus), native_csv_sha256=digest(a.candidate),
        baseline_full_csv_sha256=digest(a.baseline),
        workloads={name: dict(opcode=op, **block([k for k in keys if k[0] == op])) for op, name in OPS.items()},
        claim_by_path={"raised_below_2^42": block([k for k in keys if k[0] == 2 and k not in wide]),
                       "raised_at_least_2^42": block([k for k in keys if k in wide])})
    print(json.dumps(info, indent=2))


def fresh(a):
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
    rng = random.Random(a.seed)
    bits = lambda: rng.getrandbits(rng.choice([1, 21, 22, 32, 41, 42, 43, 48, 63, 64]))
    cases = []
    for _ in range(a.count):
        b = bits()
        p = rng.choice([0, 1, b, max(b - 1, 0), rng.randint(0, b), rng.randint(0, b), rng.getrandbits(64)])
        c = rng.choice([0, b, rng.randint(0, b), rng.randint(0, b), rng.getrandbits(64)])
        d = rng.choice([0, 1, U, rng.getrandbits(64), rng.getrandbits(rng.randint(1, 64)), rng.randint(10**10, 10**15)])
        cases.append((2, p, b, c, d, 0))
        floor = rng.choice([9_999_999, 10_000_000, 10_000_001, U, bits(), rng.randint(10**7, 10**11)])
        bps = rng.choice([0, 1, 2, 9_999, 10_000, 10_001, rng.randint(1, 10_000), rng.randint(1, 10_000), bits()])
        limit = max(floor, b) * min(bps, 10_000) // 10_000
        paid = rng.choice([0, limit, max(limit - 1, 0), min(limit + 1, U), rng.randint(0, limit), U])
        left = max(limit - paid, 0)
        request = rng.choice([0, left, min(left + 1, U), max(left - 1, 0), bits()])
        cases.append((1, floor, b, bps, paid, request))
    h, mismatches = hashlib.sha256(), 0
    tally = {name: dict(accepted=0, rejected=0) for name in OPS.values()}
    cu = {"Wallet": [], "Claim raised<2^42": [], "Claim raised>=2^42": []}
    for op, *w in cases:
        vm.expire_blockhash()
        vm.set_account(key, origin)
        ix = Instruction(pid, struct.pack("<10Q", op, *w, *[0] * (9 - len(w))), [AccountMeta(key, False, True)])
        result = vm.send_transaction(Transaction.new_signed_with_payer([ix], payer.pubkey(), [payer], vm.latest_blockhash()))
        ok = isinstance(result, TransactionMetadata)
        out = struct.unpack("<6Q", bytes(vm.get_account(key).data))
        expected = reference(op, w)
        if expected is None:
            tally[OPS[op]]["rejected"] += 1
            mismatches += ok or out != (U,) * 6
        else:
            tally[OPS[op]]["accepted"] += 1
            mismatches += not ok or out != expected
            if ok:
                units = result.compute_units_consumed
                lane = "Wallet" if op == 1 else "Claim raised<2^42" if w[1] < 2**42 else "Claim raised>=2^42"
                cu[lane].append(units() if callable(units) else units)
        h.update(struct.pack("<6Q?6Q", op, *w, ok, *out))
    print(json.dumps(dict(
        schema="crust/native-finance-wide-fresh/v2",
        scope="fresh seeded Wallet and Claim cases on Solders LiteSVM vs Python big integers; includes rejections",
        seed=a.seed, case_count=len(cases), by_operation=tally,
        mismatches=mismatches, rejection_account_unchanged=mismatches == 0,
        elf_sha256=digest(a.elf), results_sha256=h.hexdigest(),
        success_cu={k: stats(v) for k, v in cu.items()},
    ), indent=2))
    if mismatches:
        raise SystemExit(1)


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("score")
    for name in ("baseline", "candidate", "corpus", "elf"):
        s.add_argument(name, type=Path)
    s.set_defaults(fn=score)
    f = sub.add_parser("fresh")
    f.add_argument("elf", type=Path)
    f.add_argument("--seed", type=int, required=True)
    f.add_argument("--count", type=int, default=20000, help="cases per operation")
    f.set_defaults(fn=fresh)
    a = parser.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
