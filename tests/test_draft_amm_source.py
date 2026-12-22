"""Offline source-sensitivity regression for the draft AMM backend."""
import importlib.util
import struct
import unittest
from pathlib import Path

from compiler.errors import CompileError
from compiler.sbpf_draft_amm import compile_draft_amm
from native import draft_amm_reference as ref
from native.draft_amm_replay import SPEC_PROGRAM_ID, run_replay

SRC = (Path(__file__).resolve().parents[1] / "native/examples/draft_amm.crust").read_text()


def run_swap(elf, state, tag, amount, minimum):
    from solders.account import Account
    from solders.instruction import AccountMeta, Instruction
    from solders.keypair import Keypair
    from solders.litesvm import LiteSVM
    from solders.pubkey import Pubkey
    from solders.transaction import Transaction
    from solders.transaction_metadata import TransactionMetadata
    from native.draft_amm_replay import _custom_code

    vm = LiteSVM()
    payer = Keypair.from_seed(bytes(range(32)))
    vm.airdrop(payer.pubkey(), 10**12)
    pid = Pubkey.from_string(SPEC_PROGRAM_ID)
    pool = Pubkey.from_bytes(bytes([7]) * 32)
    vm.add_program(pid, elf)
    vm.set_account(pool, Account(10_000_000, struct.pack("<3Q", *state), pid))
    ix = Instruction(pid, struct.pack("<3Q", tag, amount, minimum),
                     [AccountMeta(pool, False, True)])
    result = vm.send_transaction(Transaction.new_signed_with_payer(
        [ix], payer.pubkey(), [payer], vm.latest_blockhash()))
    code = 0 if isinstance(result, TransactionMetadata) else _custom_code(result)
    return code, struct.unpack("<3Q", bytes(vm.get_account(pool).data))


@unittest.skipUnless(importlib.util.find_spec("solders"), "native replay extra required")
class DraftAmmSourceTests(unittest.TestCase):
    def test_baseline_replay(self):
        r, failures = run_replay()
        self.assertFalse(failures)
        self.assertEqual((r["controls_pass"], r["swaps_pass"]), (7, 100))

    def test_fee_edit_changes_elf_and_both_swap_directions(self):
        needle = "muldiv(amount, 3, 1000)"
        self.assertEqual(SRC.count(needle), 1)
        a = compile_draft_amm(SRC)
        b = compile_draft_amm(SRC.replace(needle, "muldiv(amount, 5, 1000)"))
        self.assertNotEqual(a, b)
        self.assertEqual(a, compile_draft_amm("// comment only\n" + SRC))
        state = (ref.POOL_HEADER, 500_000, 500_000)
        amount = 10_000
        def quote(rate):
            net = amount - amount * rate // 1000
            return net * 500_000 // (500_000 + net)
        for tag in (ref.SWAP_X_FOR_Y, ref.SWAP_Y_FOR_X):
            for elf, rate in ((a, 3), (b, 5)):
                x, y = 510_000, 500_000 - quote(rate)
                expected = (ref.POOL_HEADER, x, y) if tag == ref.SWAP_X_FOR_Y else (ref.POOL_HEADER, y, x)
                self.assertEqual(run_swap(elf, state, tag, amount, quote(rate)), (0, expected))
            self.assertEqual(run_swap(b, state, tag, amount, quote(3)), (6000, state))

    def test_checked_arithmetic_leaves_pool_unchanged(self):
        elf = compile_draft_amm(SRC)
        state = (ref.POOL_HEADER, ref.MASK64, 500_000)
        self.assertEqual(run_swap(elf, state, ref.SWAP_X_FOR_Y, 1, 0), (6002, state))

    def test_wide_products_use_exact_fallback(self):
        elf = compile_draft_amm(SRC)
        vectors = (
            (500_000, 500_000, (1 << 64) // 2),
            (1 << 62, 1 << 62, 1 << 61),
            (1 << 34, 1 << 36, 1 << 35),
            (1 << 32, (1 << 32) - 1, 1 << 32),
        )
        for x, y, amount in vectors:
            state = (ref.POOL_HEADER, x, y)
            for tag in (ref.SWAP_X_FOR_Y, ref.SWAP_Y_FOR_X):
                q = ref.quote_only(state, tag, amount)
                self.assertEqual(run_swap(elf, state, tag, amount, q),
                                 (0, ref.process(state, (tag, amount, q))))
                self.assertEqual(run_swap(elf, state, tag, amount, q + 1), (6000, state))

    def test_exact_minimum_source_mutation(self):
        state = (ref.POOL_HEADER, 500_000, 500_000)
        tag, amount = ref.SWAP_X_FOR_Y, 10_000
        q = ref.quote_only(state, tag, amount)
        self.assertEqual(SRC.count("q < minimum"), 1)
        elf = compile_draft_amm(SRC.replace("q < minimum", "q <= minimum"))
        self.assertEqual(run_swap(elf, state, tag, amount, q), (6000, state))

    def test_unsupported_expression_rejected(self):
        with self.assertRaises(CompileError):
            compile_draft_amm(SRC.replace("reserve_out - q", "reserve_out % q"))

    def test_muldiv_keeps_earlier_arguments_across_later_products(self):
        needle = "muldiv(net, reserve_out, reserve_in + net)"
        self.assertEqual(SRC.count(needle), 1)
        elf = compile_draft_amm(SRC.replace(needle, "muldiv(net, reserve_out * 1, reserve_in + net)"))
        state = (ref.POOL_HEADER, 500_000, 500_000)
        amount = 1_000
        expected = ref.process(state, (ref.SWAP_X_FOR_Y, amount, 0))
        self.assertEqual(run_swap(elf, state, ref.SWAP_X_FOR_Y, amount, 0), (0, expected))


if __name__ == "__main__":
    unittest.main()
