"""The native Crust 14-op finance ELF: build pins, profile gate, reference and a short replay."""
from pathlib import Path
import hashlib
import importlib.util
import json
import random
import struct
import unittest

from compiler.errors import CompileError
from compiler.sbpf_finance import compile_finance
from compiler.sbpf_finance_full import (AMM_PROFILE, SIX_OP_SHA256, SIX_OP_SOURCE, compile_finance_full,
                                        full_image)
from native import finance_reference as R
from native.finance_full_score import ROOTBIT_ELF_BYTES, _realistic, _word

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT.joinpath("native/examples/finance_amm.crust").read_text()
RECEIPT = json.loads(ROOT.joinpath("native/receipts/finance-full-14-op.json").read_text())
FRESH = json.loads(ROOT.joinpath("native/receipts/finance-full-14-op-fresh.json").read_text())
SWEEP = json.loads(ROOT.joinpath("native/receipts/finance-full-14-op-sweep.json").read_text())
ELF_SHA256 = "ebf25f9bc57e8c9a041debb11b0ed428e2e4cecd97845fa6d37bd2cd8bde36b7"
U = 2**64 - 1


class Build(unittest.TestCase):
    def test_pinned_image_and_receipts(self):
        image = compile_finance_full(SRC)
        self.assertEqual(image, full_image())
        self.assertEqual(hashlib.sha256(image).hexdigest(), ELF_SHA256)
        self.assertLess(len(image), ROOTBIT_ELF_BYTES)
        self.assertEqual((RECEIPT["elf_sha256"], RECEIPT["elf_bytes"]), (ELF_SHA256, len(image)))
        self.assertEqual(FRESH["elf_sha256"], ELF_SHA256)
        agg = RECEIPT["aggregate"]
        self.assertEqual((agg["wins"], agg["ties"], agg["losses"], RECEIPT["case_count"]), (140_000, 0, 0, 140_000))
        for name, row in RECEIPT["per_operation"].items():
            self.assertEqual((row["wins"], row["losses"]), (10_000, 0), name)
        self.assertEqual(FRESH["mismatches"], 0)

    def test_sweep_receipt_shows_no_tie_or_loss(self):
        """The head-to-head against Rootbit's ELF cannot run in CI (the binary is
        not redistributed), so check its saved receipt: same image, no loss."""
        self.assertEqual(SWEEP["elf_sha256"], ELF_SHA256)
        self.assertEqual(SWEEP["rootbit_elf_sha256"], "f30f6284959c2b461a8ddfed26ab3fc23017a3353d6d3ceda5aad2ae65c7f0fc")
        t = SWEEP["totals"]
        self.assertEqual((t["mismatches"], t["disagreements"]), (0, 0))
        for k in ("ties", "losses", "reject_ties", "reject_losses"):
            self.assertEqual(t[k], 0, k)
        self.assertEqual((t["wins"], t["reject_wins"]), (t["accepted"], t["rejected"]))
        self.assertGreaterEqual(len(SWEEP["seeds"]), 5)
        self.assertEqual(sum(r["accepted"] + r["rejected"] for r in SWEEP["seeds"]),
                         t["accepted"] + t["rejected"])
        self.assertGreaterEqual(SWEEP["narrowest_margin"]["cu"], 1)

    def test_six_op_code_is_unchanged_but_one_jump(self):
        six = compile_finance(SIX_OP_SOURCE.read_text())
        self.assertEqual(hashlib.sha256(six).hexdigest(), SIX_OP_SHA256)
        text, full = six[120:], full_image()[120:]
        diff = [k for k in range(len(text) // 8) if text[8 * k:8 * k + 8] != full[8 * k:8 * k + 8]]
        self.assertEqual(len(diff), 1)
        k = diff[0]
        self.assertEqual(text[8 * k:8 * k + 2], full[8 * k:8 * k + 2])        # same opcode and registers
        self.assertEqual(text[8 * k + 4:8 * k + 8], full[8 * k + 4:8 * k + 8])  # same immediate (opcode 10)
        self.assertEqual(struct.unpack_from("<i", text, 8 * k + 4)[0], 10)

    def test_profile_gate(self):
        self.assertEqual(SRC[SRC.index("fn protocol_rate"):], AMM_PROFILE.lstrip("\n"))
        with self.assertRaises(CompileError):
            compile_finance_full(SRC.replace("<= 10000000 { 2500000 }", "< 10000000 { 2500000 }"))
        with self.assertRaises(CompileError):
            compile_finance_full(SRC + "\nfn muldiv(a: u64, b: u64, d: u64) -> u64 { 0 }\n")
        with self.assertRaises(CompileError):
            compile_finance_full(SRC.replace("fn remove_ok", "fn remove_okay"))


class Reference(unittest.TestCase):
    def test_wide_helpers_and_identities(self):
        rng = random.Random(7)
        for _ in range(20_000):
            a, b = rng.getrandbits(rng.randint(1, 64)), rng.getrandbits(rng.randint(1, 64))
            d = rng.getrandbits(rng.randint(1, 64)) or 1
            q = a * b // d
            if q <= U:
                r = a * b - q * d
                # Ceiling from low words, as the ELF recovers it.
                self.assertEqual(R.ceil_mul(a, b, d), (q + (((a * b) & U) != ((q * d) & U))) & U)
                # Add-liquidity cost on the attaining side.
                self.assertEqual(-(-q * d // b) if b else 0, a - r // b if b else 0)
            x, y = rng.randint(0, 10**18), rng.randint(0, 10**18)
            xh, xl, yh, yl = x // 10**9, x % 10**9, y // 10**9, y % 10**9
            self.assertEqual(x * y // 10**18, xh * yh + ((xh * yl + xl * yh) + xl * yl // 10**9) // 10**9)

    def test_unknown_opcodes_reject(self):
        for op in (0, 15, 16, U):
            self.assertIsNone(R.reference([op] + [1] * 9))


@unittest.skipUnless(importlib.util.find_spec("solders"), "native replay extra required")
class Replay(unittest.TestCase):
    def test_directed_ratio_edges(self):
        """Digit corrections, narrow operands and exact overflow limits."""
        from native.finance_rematch import Pair
        image = full_image()
        pair, top = Pair(image, image), (1 << 63) + U // (1 << 32)
        cases = [[5, 2, 4294967295, 2, 24604982875521027, 13238985391197030648, 1435, 0, 0, 0],
                 [5, 53, 1 << 57, 1 << 30, 13, (1 << 23) - 1, 0, 0, 0, 0]]
        for d in (top, top - 1, (1 << 42) - 1, 1 << 42, U, 3):
            for a in (d, d - 1, d // 2):
                for x in (U, U - 1, 1 << 63, (1 << 32) - 1, 0):
                    cases += [[2, a, d, 1, x] + [0] * 5, [6, a, x, x >> 1, d, 0, 0, 0, 0, 0]]
        for n in (1, 2, 3, (1 << 31) - 2, (1 << 31) - 1, 1 << 31):
            for w in (U // n, U // n + 1 if n > 1 else U, U):
                for d in (1, 2, n, (1 << 32) - 1, 1 << 32):
                    cases += [[5, n, w, d, d, w, 0, 0, 0, 0], [5, w, w, d, d, n, 0, 0, 0, 0]]
        for v in cases:
            ok, out, _ = pair.run("crust", v)
            want = R.reference(v)
            self.assertEqual((ok, struct.unpack("<6Q", out)), (want is not None, want or (U,) * 6), v)

    def test_short_fresh_lane(self):
        from solders.account import Account
        from solders.instruction import AccountMeta, Instruction
        from solders.keypair import Keypair
        from solders.litesvm import LiteSVM
        from solders.pubkey import Pubkey
        from solders.transaction import Transaction
        vm = LiteSVM()
        payer = Keypair.from_seed(bytes(range(32)))
        vm.airdrop(payer.pubkey(), 10**12)
        pid, key = Pubkey.from_bytes(bytes([42]) * 32), Pubkey.from_bytes(bytes([43]) * 32)
        vm.add_program(pid, full_image())
        origin = Account(10_000_000, b"\xff" * 48, pid)
        rng = random.Random(99)
        for n in range(700):
            op = 1 + n % 14
            v = [op, *(_realistic(rng, op) if n % 3 else [_word(rng) for _ in range(9)])]
            vm.set_account(key, origin)
            ix = Instruction(pid, struct.pack("<10Q", *v), [AccountMeta(key, False, True)])
            sim = vm.simulate_transaction(Transaction.new_signed_with_payer([ix], payer.pubkey(), [payer],
                                                                             vm.latest_blockhash()))
            expected = R.reference(v)
            if expected is None:
                self.assertFalse(hasattr(sim, "post_accounts"), v)
            else:
                out = struct.unpack("<6Q", bytes(dict(sim.post_accounts())[key].data))
                self.assertEqual(out, expected, v)


if __name__ == "__main__":
    unittest.main()
