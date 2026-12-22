"""Pinned vault builds: same addresses as Solana, and no authority anywhere else."""
import hashlib
import random
import struct
import unittest
from pathlib import Path

from compiler.errors import CompileError
from compiler.pda import find_program_address
from compiler.sbpf_token import compile_token
from compiler.sbpf_vault import compile_vault_candidate
from crust_token import CLASSICAL, Cell

try:
    from solders.pubkey import Pubkey
except ImportError:
    Pubkey = None

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / "native/examples/token_vault.crust").read_text(encoding="utf-8")
TOKEN_SOURCE = (ROOT / "stdlib/token.crust").read_text(encoding="utf-8")


def seed_key(name):
    return hashlib.sha256(("pinned-vault:" + name).encode()).digest()


class Derivation(unittest.TestCase):
    def test_bad_inputs(self):
        for seeds, program in (([b"a"], b"x" * 31), ([b"a" * 33], b"x" * 32), ([b""] * 16, b"x" * 32)):
            with self.assertRaises(ValueError):
                find_program_address(seeds, program)

    @unittest.skipIf(Pubkey is None, "solders not installed")
    def test_matches_solders(self):
        rng, bumps = random.Random(3), set()
        for _ in range(400):
            program = rng.randbytes(32)
            seeds = [rng.randbytes(rng.randint(0, 32)) for _ in range(rng.randint(0, 4))]
            address, bump = Pubkey.find_program_address(seeds, Pubkey.from_bytes(program))
            self.assertEqual(find_program_address(seeds, program), (bytes(address), bump))
            bumps.add(bump)
        self.assertGreater(len(bumps), 4)           # exercised real retries, not only 255


@unittest.skipIf(Pubkey is None, "solders not installed")
class Authority(unittest.TestCase):
    def setUp(self):
        from solders.keypair import Keypair
        from solders.litesvm import LiteSVM
        self.ctrl, self.payer, self.dest = (Keypair.from_seed(seed_key(n)) for n in ("ctrl", "payer", "dest"))
        self.program, self.token, self.counter, self.elsewhere = (
            Pubkey.from_bytes(seed_key(n)) for n in ("program", "token", "counter", "elsewhere"))
        self.vm = LiteSVM()
        self.vm.airdrop(self.payer.pubkey(), 10**9)
        self.vm.add_program(self.token, compile_token(TOKEN_SOURCE))
        self.elf = self.build(program=bytes(self.program))
        self.vault = Pubkey.find_program_address([b"ctc1-vault"], self.program)[0]

    def build(self, **extra):
        return compile_vault_candidate(SOURCE, controller=bytes(self.ctrl.pubkey()),
                                       token=bytes(self.token), counter=bytes(self.counter), **extra)

    def pay(self, program, source):
        """(accepted, logs, every account unchanged)"""
        from solders.account import Account
        from solders.instruction import AccountMeta, Instruction
        from solders.transaction import Transaction
        from solders.transaction_metadata import TransactionMetadata
        self.vm.add_program(program, self.elf)
        for key, data, owner in (
                (self.counter, struct.pack("<Q", 1), program),
                (source, Cell(b"m" * 32, bytes(source), 100, 0, 1, CLASSICAL).encode(), self.token),
                (self.dest.pubkey(), Cell(b"m" * 32, bytes(self.dest.pubkey()), 50, 0, 1, CLASSICAL).encode(), self.token)):
            self.vm.set_account(key, Account(10**7, data, owner))
        keys = (self.counter, source, self.dest.pubkey())
        before = [self.vm.get_account(k) for k in keys]
        ix = Instruction(program, struct.pack("<QQQ", 30, 0, 1), [
            AccountMeta(self.ctrl.pubkey(), True, False), AccountMeta(self.counter, False, True),
            AccountMeta(source, False, True), AccountMeta(self.dest.pubkey(), False, True),
            AccountMeta(self.token, False, False)])
        self.vm.expire_blockhash()
        result = self.vm.send_transaction(Transaction.new_signed_with_payer(
            [ix], self.payer.pubkey(), [self.payer, self.ctrl], self.vm.latest_blockhash()))
        ok = isinstance(result, TransactionMetadata)
        logs = (result if ok else result.meta()).logs()
        return ok, "\n".join(logs), before == [self.vm.get_account(k) for k in keys]

    def test_pays_at_its_own_address(self):
        ok, _, unchanged = self.pay(self.program, self.vault)
        self.assertTrue(ok)
        self.assertFalse(unchanged)

    def test_cannot_sign_when_loaded_at_another_address(self):
        # The built-in bump gives either no address or a different one elsewhere.
        reasons = ("Provided seeds do not result in a valid address", "signer privilege escalated")
        seen = set()
        for n in range(12):
            ok, logs, unchanged = self.pay(Pubkey.from_bytes(seed_key(f"elsewhere-{n}")), self.vault)
            self.assertFalse(ok)
            self.assertTrue(unchanged)
            self.assertNotIn(f"Program {self.token} success", logs)
            seen |= {r for r in reasons if r in logs}
        self.assertEqual(seen, set(reasons), logs)

    def test_other_programs_vault_is_refused_before_the_call(self):
        other = Pubkey.find_program_address([b"ctc1-vault"], self.elsewhere)[0]
        for program in (self.program, self.elsewhere):
            ok, logs, unchanged = self.pay(program, other)
            self.assertFalse(ok)
            self.assertTrue(unchanged)
            self.assertNotIn(f"Program {self.token} invoke", logs)

    def test_non_canonical_address_is_refused(self):
        canonical = Pubkey.find_program_address([b"ctc1-vault"], self.program)[1]
        for bump in range(canonical - 1, -1, -1):
            try:
                source = Pubkey.create_program_address([b"ctc1-vault", bytes([bump])], self.program)
                break
            except Exception:
                continue
        ok, _, unchanged = self.pay(self.program, source)
        self.assertFalse(ok)
        self.assertTrue(unchanged)

    def test_build_inputs(self):
        self.assertNotEqual(self.elf, self.build())
        self.assertLess(len(self.elf), len(self.build()))
        for bad in (b"x" * 31, bytes(32), b"V" * 32, bytes(self.counter)):
            with self.assertRaises(CompileError):
                self.build(program=bad)


if __name__ == "__main__":
    unittest.main()
