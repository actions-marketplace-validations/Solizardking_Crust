"""Seeded random walk over the native CTC1 lifecycle ELF (native/token_lifecycle.py).

Complements the fixed 15-case replay.  Every account is created the way a
stock cluster would: System Program CreateAccount (zeroed, owned by the
token program, rent-exempt), then InitMint or InitCell.  No account data is
injected.  After every transaction each full 96-byte mint and cell is
compared with an independent model, and each mint's on-chain supply is
checked against the sum of its cells' balances.

Local fixture keys only; no RPC, wallet or deployment.
"""
import argparse
import hashlib
import json
from pathlib import Path
import random
import struct

ROOT = Path(__file__).resolve().parent.parent
MAX = (1 << 64) - 1
CELL = struct.Struct("<4sB3s32s32sQQQ")


def seeded(tag):
    from solders.keypair import Keypair
    return Keypair.from_seed(hashlib.sha256(b"ctc1-lifecycle-walk:test-only:" + tag.encode()).digest())


class Ledger:
    """Independent model: mints and cells keyed by public key bytes."""

    def __init__(self):
        self.mints, self.cells = {}, {}

    def init_mint(self, key, cap, zeroed=True, signed=True):
        if key in self.mints or key in self.cells or not (cap > 0 and zeroed and signed):
            return False
        self.mints[key] = dict(supply=0, nonce=0, cap=cap)
        return True

    def init_cell(self, key, mint, zeroed=True, signed=True):
        if key in self.mints or key in self.cells or mint not in self.mints or not (zeroed and signed):
            return False
        self.cells[key] = dict(mint=mint, balance=0, nonce=0, epoch=1)
        return True

    def mint(self, mint, cell, amount, nonce):
        m, c = self.mints.get(mint), self.cells.get(cell)
        if m is None or c is None or c["mint"] != mint or amount == 0 or nonce != m["nonce"] or nonce >= MAX:
            return False
        cap = m["cap"]
        if m["supply"] > cap or amount > cap - m["supply"] or c["balance"] > cap or amount > cap - c["balance"]:
            return False
        m["supply"] += amount; c["balance"] += amount; m["nonce"] += 1
        return True

    def burn(self, cell, mint, amount, nonce):
        m, c = self.mints.get(mint), self.cells.get(cell)
        if m is None or c is None or c["mint"] != mint or amount == 0 or nonce != c["nonce"] or nonce >= MAX:
            return False
        if c["epoch"] == 0 or amount > c["balance"] or amount > m["supply"]:
            return False
        m["supply"] -= amount; c["balance"] -= amount; c["nonce"] += 1
        return True

    def transfer(self, src, dst, amount, nonce, epoch):
        s, d = self.cells.get(src), self.cells.get(dst)
        if s is None or d is None or src == dst or s["mint"] != d["mint"]:
            return False
        if s["epoch"] == 0 or epoch != s["epoch"] or d["epoch"] == 0 or nonce != s["nonce"] or nonce >= MAX:
            return False
        if amount == 0 or amount > s["balance"] or amount > MAX - d["balance"]:
            return False
        s["balance"] -= amount; d["balance"] += amount; s["nonce"] += 1
        return True

    def invariant(self):
        return all(m["supply"] == sum(c["balance"] for c in self.cells.values() if c["mint"] == k)
                   for k, m in self.mints.items())


def replay(elf, seed=0x4C494645, steps=400):
    from solders import __version__
    from solders.instruction import AccountMeta, Instruction
    from solders.litesvm import LiteSVM
    from solders.system_program import CreateAccountParams, create_account
    from solders.transaction import Transaction
    from solders.transaction_metadata import TransactionMetadata
    if __version__ != "0.29.0":
        raise ValueError("use pinned Solders 0.29.0")

    vm = LiteSVM()
    program, payer = seeded("program"), seeded("payer")
    pid = program.pubkey()
    vm.add_program(pid, elf)
    vm.airdrop(payer.pubkey(), 10**12)
    rent = vm.minimum_balance_for_rent_exemption(96)
    ledger, log, cu = Ledger(), hashlib.sha256(), {}
    counts = dict(accepted=0, rejected=0, mismatches=0, invariant_failures=0)

    def send(name, ixs, signers, expected):
        vm.expire_blockhash()
        tx = Transaction.new_signed_with_payer(ixs, payer.pubkey(), [payer, *signers], vm.latest_blockhash())
        result = vm.send_transaction(tx)
        ok = isinstance(result, TransactionMetadata)
        counts["accepted" if ok else "rejected"] += 1
        if ok != expected:
            counts["mismatches"] += 1
        if ok:
            units = result.compute_units_consumed
            cu.setdefault(name, []).append(units() if callable(units) else units)
        log.update(struct.pack("<16s??", name.encode()[:16], expected, ok))
        return ok

    def create(kp, owner=None, space=96):
        return create_account(CreateAccountParams(from_pubkey=payer.pubkey(), to_pubkey=kp.pubkey(),
                                                  lamports=rent, space=space, owner=owner or pid))

    def ix(data, metas):
        return Instruction(pid, data, metas)

    def w(k, signer=False, writable=True):
        return AccountMeta(k.pubkey() if hasattr(k, "pubkey") else k, signer, writable)

    def check_state():
        for key, m in ledger.mints.items():
            raw = bytes(vm.get_account(key).data)
            magic, ver, pad, mid, auth, supply, nonce, cap = CELL.unpack(raw)
            if (magic, ver, pad, mid, auth, supply, nonce, cap) != (b"CTM1", 0, bytes(3), bytes(key), bytes(key), m["supply"], m["nonce"], m["cap"]):
                counts["mismatches"] += 1
        for key, c in ledger.cells.items():
            raw = bytes(vm.get_account(key).data)
            magic, ver, pad, mid, auth, bal, nonce, epoch = CELL.unpack(raw)
            if (magic, ver, pad, mid, auth, bal, nonce, epoch) != (b"CTC1", 0, bytes(3), bytes(c["mint"]), bytes(key), c["balance"], c["nonce"], c["epoch"]):
                counts["mismatches"] += 1
        if not ledger.invariant():
            counts["invariant_failures"] += 1
        sums = {}
        for c in ledger.cells.values():
            sums[c["mint"]] = sums.get(c["mint"], 0) + c["balance"]
        for key, m in ledger.mints.items():
            onchain = CELL.unpack(bytes(vm.get_account(key).data))[5]
            if onchain != sums.get(key, 0):
                counts["invariant_failures"] += 1

    # Fixed lifecycle: two mints, cells, and every rejection class.
    mints = [seeded(f"mint{i}") for i in range(2)]
    caps = [1_000_000, MAX]
    for kp, cap in zip(mints, caps):
        exp = ledger.init_mint(kp.pubkey(), cap)
        send("init-mint", [create(kp), ix(struct.pack("<Q", cap), [w(kp, True)])], [kp], exp)
    cells = [seeded(f"cell{i}") for i in range(6)]
    for i, kp in enumerate(cells):
        mint = mints[i % 2].pubkey()
        exp = ledger.init_cell(kp.pubkey(), mint)
        send("init-cell", [create(kp), ix(b"", [w(kp, True), w(mint, False, False)])], [kp], exp)
    check_state()

    # Rejections: each must leave state unchanged.
    m0, c0 = mints[0], cells[0]
    send("reinit-mint", [ix(struct.pack("<Q", 5), [w(m0, True)])], [m0], False)
    send("reinit-cell", [ix(b"", [w(c0, True), w(m0.pubkey(), False, False)])], [c0], False)
    send("cell-as-mint", [ix(b"", [w(cells[1], True), w(c0.pubkey(), False, False)])], [cells[1]], False)
    x = seeded("zero-cap")
    send("zero-cap", [create(x), ix(struct.pack("<Q", 0), [w(x, True)])], [x], False)
    # A zeroed, program-owned account sits uninitialized between transactions;
    # nobody else may claim it there.  Creation and the attempted init are
    # separate transactions because signer status is per transaction.
    x = seeded("no-signer")
    send("create-only", [create(x)], [x], True)
    send("init-mint-no-signer", [ix(struct.pack("<Q", 9), [w(x.pubkey(), False)])], [], False)
    send("init-cell-no-signer", [ix(b"", [w(x.pubkey(), False), w(m0.pubkey(), False, False)])], [], False)
    send("init-mint-late", [ix(struct.pack("<Q", 9), [w(x, True)])], [x], ledger.init_mint(x.pubkey(), 9))
    x = seeded("bad-len")
    send("init-mint-len", [create(x), ix(struct.pack("<QQ", 9, 9), [w(x, True)])], [x], False)
    x = seeded("short")
    send("init-short", [create(x, space=88), ix(struct.pack("<Q", 9), [w(x, True)])], [x], False)
    x, other = seeded("foreign"), seeded("other-program")
    send("init-foreign", [create(x, owner=other.pubkey()), ix(struct.pack("<Q", 9), [w(x, True)])], [x], False)
    loose = seeded("loose-mint")
    send("cell-no-mint", [create(loose), create(x := seeded("orphan")),
                          ix(b"", [w(x, True), w(loose.pubkey(), False, False)])], [loose, x], False)
    send("cell-ix-data", [create(x := seeded("cell-data")),
                          ix(b"\0", [w(x, True), w(m0.pubkey(), False, False)])], [x], False)
    send("cross-mint-transfer", [ix(struct.pack("<QQQ", 1, 0, 1), [w(c0, True), w(cells[1])])], [c0], False)
    check_state()

    # Seeded random walk over mint, transfer and burn.
    rng = random.Random(seed)
    for _ in range(steps):
        kind = rng.choice(["mint", "mint", "transfer", "transfer", "transfer", "burn"])
        mi = rng.randrange(2)
        mk = mints[mi].pubkey()
        own = [k for k in cells if ledger.cells[k.pubkey()]["mint"] == mk]
        if kind == "mint":
            dst = rng.choice(own if rng.random() < 0.9 else cells)
            m = ledger.mints[mk]
            amount = rng.choice([0, 1, rng.randrange(1, 5000), caps[mi], MAX])
            nonce = m["nonce"] if rng.random() < 0.9 else m["nonce"] + 1
            exp = ledger.mint(mk, dst.pubkey(), amount, nonce)
            send("mint", [ix(struct.pack("<QQQ", amount, nonce, 1), [w(mints[mi], True), w(dst)])], [mints[mi]], exp)
        elif kind == "transfer":
            src = rng.choice(own)
            dst = rng.choice(own if rng.random() < 0.9 else cells)
            if dst == src:
                continue
            s = ledger.cells[src.pubkey()]
            amount = rng.choice([0, 1, rng.randrange(1, max(2, s["balance"] + 2)), s["balance"], s["balance"] + 1])
            nonce = s["nonce"] if rng.random() < 0.9 else s["nonce"] + 1
            epoch = 1 if rng.random() < 0.95 else 2
            exp = ledger.transfer(src.pubkey(), dst.pubkey(), amount, nonce, epoch)
            send("transfer", [ix(struct.pack("<QQQ", amount, nonce, epoch), [w(src, True), w(dst)])], [src], exp)
        else:
            src = rng.choice(own)
            s = ledger.cells[src.pubkey()]
            amount = rng.choice([0, 1, s["balance"], s["balance"] + 1, rng.randrange(1, max(2, s["balance"] + 2))])
            nonce = s["nonce"] if rng.random() < 0.9 else s["nonce"] + 1
            exp = ledger.burn(src.pubkey(), mk, amount, nonce)
            send("burn", [ix(struct.pack("<QQQ", amount, nonce, 2), [w(src, True), w(mints[mi])])], [src], exp)
        check_state()

    def stats(xs):
        xs = sorted(xs)
        return dict(count=len(xs), min=xs[0], mean=round(sum(xs) / len(xs), 4), max=xs[-1])
    return dict(
        schema="crust/ctc1-lifecycle-walk/v1",
        scope="local LiteSVM replay with System Program account creation; fixture keys only; no RPC, wallet or deployment",
        runtime="Solders 0.29.0 LiteSVM", seed=seed, steps=steps,
        elf_bytes=len(elf), elf_sha256=hashlib.sha256(elf).hexdigest(),
        transactions=counts["accepted"] + counts["rejected"], **counts,
        final_supply={str(i): ledger.mints[k.pubkey()]["supply"] for i, k in enumerate(mints)},
        outcome_log_sha256=log.hexdigest(),
        success_cu={k: stats(v) for k, v in sorted(cu.items())},
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", type=int, default=0x4C494645)
    parser.add_argument("--steps", type=int, default=400)
    a = parser.parse_args()
    import sys
    sys.path.insert(0, str(ROOT))
    from native.token_lifecycle import build
    elf = build()
    report = replay(elf, a.seed, a.steps)
    print(json.dumps(report, indent=2))
    if report["mismatches"] or report["invariant_failures"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
