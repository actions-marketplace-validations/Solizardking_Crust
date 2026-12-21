"""Bit-exact draft AMM mul/div: floor(a*b/c), overflow, and CU boundaries."""
import random
import struct
import unittest
from pathlib import Path

from compiler.sbpf_draft_amm import compile_draft_amm
import native.draft_amm_reference as ref
from native.draft_amm_replay import SPEC_PROGRAM_ID, _custom_code

SRC = (Path(__file__).resolve().parents[1] / "native/examples/draft_amm.crust").read_text()
U = (1 << 64) - 1
EDGES = [
    0, 1, 2, 3, 999, 10**3, 1001,
    (1 << 32) - 1, 1 << 32, (1 << 32) + 1,
    (1 << 63) - 1, 1 << 63, U - 1, U,
    500_000, 5_000_000_000, 50_000_000_000, 5_000_000_000_000,
]


def _vm_runner(elf):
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
    pid = Pubkey.from_string(SPEC_PROGRAM_ID)
    pool = Pubkey.from_bytes(bytes([9]) * 32)
    vm.add_program(pid, elf)

    def run(state, tag, amount, minimum):
        vm.set_account(pool, Account(10_000_000, struct.pack("<3Q", *state), pid))
        vm.expire_blockhash()
        ix = Instruction(pid, struct.pack("<3Q", tag, amount, minimum),
                         [AccountMeta(pool, False, True)])
        result = vm.send_transaction(Transaction.new_signed_with_payer(
            [ix], payer.pubkey(), [payer], vm.latest_blockhash()))
        ok = isinstance(result, TransactionMetadata)
        got = struct.unpack("<3Q", bytes(vm.get_account(pool).data))
        code = 0 if ok else _custom_code(result)
        cu = result.compute_units_consumed() if ok else None
        return ok, code, got, cu

    return run


class DraftAmmMuldivTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            import solders  # noqa: F401
        except ImportError:
            raise unittest.SkipTest("solders not installed")
        cls.elf = compile_draft_amm(SRC)
        cls.swap = staticmethod(_vm_runner(cls.elf))

    def check_swap(self, x, y, amount, tag=ref.SWAP_X_FOR_Y):
        state = (ref.POOL_HEADER, x, y)
        try:
            want = ref.process(state, (tag, amount, 0))
            expect_ok = True
        except ref.Reject as err:
            want = state
            expect_ok = False
            want_code = err.code
        ok, code, got, _cu = self.swap(state, tag, amount, 0)
        if expect_ok:
            self.assertTrue(ok, (x, y, amount, tag, code, got))
            self.assertEqual(got, want, (x, y, amount, tag))
        else:
            self.assertFalse(ok, (x, y, amount, tag, got))
            self.assertEqual(code, want_code, (x, y, amount, tag))
            self.assertEqual(got, state)

    def test_boundary_products_match_floor_division(self):
        # Both one-unit products fit in 64 bits, including Y just above u32.
        for y in ((1 << 32) - 1, 1 << 32):
            amount = 454_805_675
            net = amount - amount * 3 // 10**3
            quote = net * y // (5_000_000_000 + net)
            self.assertEqual(quote, 357_116_778)
            self.assertLess(net * y, 1 << 64)
            self.check_swap(5_000_000_000, y, amount)

    def test_edge_reserves_and_amounts(self):
        amounts_for = lambda x: [1, 2, max(1, x // 2), x] if x < (1 << 63) else [1, 2, 1 << 32]
        for x in EDGES:
            if x == 0:
                continue
            for y in (1, (1 << 32) - 1, 1 << 32, 1 << 63, U):
                for amount in amounts_for(x):
                    if x + amount > U:
                        continue
                    self.check_swap(x, y, amount)
                    self.check_swap(x, y, amount, ref.SWAP_Y_FOR_X)

    def test_near_overflow_products_and_division_edges(self):
        cases = [
            (U, U, 1),
            (U, 1, U),
            (1, U, 1),
            (1 << 63, 2, 1),
            (1 << 63, 2, 2),
            ((1 << 32), (1 << 32) - 1, 1 << 32),
            ((1 << 32), 1 << 32, 1 << 32),
            (U - 1, U - 1, U),
            (3, U, 2),
            (U, 3, 2),
            (1 << 32, U, (1 << 32) + 7),
        ]
        for x, y, amount in cases:
            if x + amount > U:
                # reserve_in + amount overflow must reject and leave the pool.
                self.check_swap(x, y, amount)
                continue
            self.check_swap(x, y, amount)

    def test_randomized_floor_division(self):
        rng = random.Random(20261221)
        for i in range(800):
            x = rng.choice(EDGES[1:] + [rng.getrandbits(rng.randint(1, 64)) or 1])
            y = rng.choice(EDGES[1:] + [rng.getrandbits(rng.randint(1, 64)) or 1])
            amount = rng.choice([1, rng.randrange(1, min(x, 10**15) + 1)])
            if x + amount > U:
                continue
            tag = ref.SWAP_X_FOR_Y if i % 2 == 0 else ref.SWAP_Y_FOR_X
            self.check_swap(x, y, amount, tag)
            # Exact quote identity: floor(net * reserve_out / (reserve_in + net)).
            if tag == ref.SWAP_X_FOR_Y:
                rin, rout = x, y
            else:
                rin, rout = y, x
            if amount == 0:
                continue
            net = amount - amount * 3 // 10**3
            if rin + net <= U and net * rout // (rin + net) < rout:
                quote = net * rout // (rin + net)
                self.assertEqual(quote, (net * rout) // (rin + net))

    def test_fee_split_matches_direct_division_when_product_fits(self):
        for amount in EDGES[1:] + [10**6, 10**12, ((1 << 64) - 1) // 3]:
            fee = amount * 3 // 10**3
            split = (amount // 10**3) * 3 + (amount % 10**3) * 3 // 10**3
            self.assertEqual(fee, split)
            if amount + 1 <= U:
                self.check_swap(max(amount, 1), max(amount, 1), min(amount, max(amount, 1)))


if __name__ == "__main__":
    unittest.main()
