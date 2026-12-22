"""Pair Crust's 14-op finance ELF with a Rootbit ELF in one LiteSVM.

    python3 -m native.finance_rematch CRUST_ELF ROOTBIT_ELF CORPUS_CSV --seed N

Accepted lane: every row of an accepted-only corpus made by Rootbit's
``compare/full.py ... --joint SEED`` (index, ten words, six outputs).  Both
binaries must succeed with exactly those outputs.  The score is the mean of
the 14 per-operation mean CU, so every operation has equal weight.

Rejected lane: fresh inputs that ``native.finance_reference`` rejects, with an
equal count per operation.  Both binaries must fail and leave the
account bytes unchanged.  It is reported on its own and never enters the score.
"""
import argparse
import csv
import hashlib
import json
import random
import struct
from pathlib import Path

from native.finance_full_score import NAMES, _realistic, _word, stats
from native.finance_reference import reference


class Pair:
    def __init__(self, crust, rootbit):
        from solders.account import Account
        from solders.keypair import Keypair
        from solders.litesvm import LiteSVM
        from solders.pubkey import Pubkey
        self.vm, self.payer = LiteSVM(), Keypair.from_seed(bytes(range(32)))
        self.vm.airdrop(self.payer.pubkey(), 10**12)
        self.key, self.programs = Pubkey.from_bytes(bytes([43]) * 32), {}
        for name, elf, tag in (("crust", crust, 42), ("rootbit", rootbit, 44)):
            pid = Pubkey.from_bytes(bytes([tag]) * 32)
            self.vm.add_program(pid, elf)
            self.programs[name] = pid, Account(10_000_000, b"\xff" * 48, pid)

    def run(self, name, words):
        from solders.instruction import AccountMeta, Instruction
        from solders.transaction import Transaction
        from solders.transaction_metadata import TransactionMetadata
        pid, origin = self.programs[name]
        self.vm.expire_blockhash()
        self.vm.set_account(self.key, origin)
        ix = Instruction(pid, struct.pack("<10Q", *words), [AccountMeta(self.key, False, True)])
        r = self.vm.send_transaction(Transaction.new_signed_with_payer(
            [ix], self.payer.pubkey(), [self.payer], self.vm.latest_blockhash()))
        ok = isinstance(r, TransactionMetadata)
        return ok, bytes(self.vm.get_account(self.key).data), (r if ok else r.meta()).compute_units_consumed()


def summary(cu):
    rows, wins, ties, losses = {}, 0, 0, 0
    for op, pairs in cu.items():
        w, t = sum(c < r for c, r in pairs), sum(c == r for c, r in pairs)
        wins, ties, losses = wins + w, ties + t, losses + len(pairs) - w - t
        rows[NAMES[op]] = dict(opcode=op, count=len(pairs), crust=stats(c for c, _ in pairs),
                               rootbit=stats(r for _, r in pairs), lower=w, tied=t, higher=len(pairs) - w - t)
    mean = lambda j: round(sum(sum(p[j] for p in v) / len(v) for v in cu.values()) / len(cu), 4)
    return dict(mean_cu=dict(crust=mean(0), rootbit=mean(1)), paired=dict(lower=wins, tied=ties, higher=losses),
                per_operation=rows)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ("crust", "rootbit", "corpus"):
        p.add_argument(name, type=Path)
    p.add_argument("--seed", type=int, required=True)
    p.add_argument("--rejected", type=int, default=2000, help="rejected inputs per operation")
    a = p.parse_args()
    images = a.crust.read_bytes(), a.rootbit.read_bytes()
    pair = Pair(*images)
    accepted, rejected = {op: [] for op in NAMES}, {op: [] for op in NAMES}
    data = a.corpus.read_bytes()
    for row in csv.reader(data.decode().splitlines()):
        row = list(map(int, row))
        words, want = row[1:11], struct.pack("<6Q", *row[11:17])
        got = [pair.run(name, words) for name in ("crust", "rootbit")]
        if any(not ok or out != want for ok, out, _ in got):
            raise SystemExit(f"accepted lane disagrees on {words}")
        accepted[words[0]].append((got[0][2], got[1][2]))
    rng, untouched = random.Random(a.seed), b"\xff" * 48
    for op in NAMES:
        while len(rejected[op]) < a.rejected:
            words = [op, *(_realistic(rng, op) if rng.random() < 0.7 else [_word(rng) for _ in range(9)])]
            if reference(words) is not None:
                continue
            got = [pair.run(name, words) for name in ("crust", "rootbit")]
            if any(ok or out != untouched for ok, out, _ in got):
                raise SystemExit(f"rejected lane disagrees on {words}")
            rejected[op].append((got[0][2], got[1][2]))
    sha = lambda b: hashlib.sha256(b).hexdigest()
    print(json.dumps(dict(
        schema="crust/native-finance-rematch/v1",
        scope="local LiteSVM sampling on this corpus; not a claim about every input",
        seed=a.seed, corpus_sha256=sha(data),
        crust=dict(elf_bytes=len(images[0]), elf_sha256=sha(images[0])),
        rootbit=dict(elf_bytes=len(images[1]), elf_sha256=sha(images[1])),
        accepted=summary(accepted), rejected=summary(rejected)), indent=2))


if __name__ == "__main__":
    main()
