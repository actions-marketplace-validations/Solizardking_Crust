"""Crust Verify: bytecode proofs, the sBPF model and the specifications."""
import json
import random
import struct
import unittest
from pathlib import Path

try:
    import z3
except ImportError:                                           # pragma: no cover
    z3 = None

ROOT = Path(__file__).resolve().parents[1]
RECEIPT = ROOT / "verify" / "receipts" / "finance-proofs.json"
MAX = (1 << 64) - 1
EDGE = [0, 1, 2, 127, 128, 1023, 1024, 32_768, 65_535, 262_144, 1_400_000, 10_485_760,
        20_000_000, 50_000_000, 67_108_864, 4_294_967_295, 4_294_967_296, 1 << 63, MAX - 1, MAX]


def word(rng):
    r = rng.random()
    if r < 0.45:
        return max(0, min(MAX, rng.choice(EDGE) + rng.choice([-1, 0, 0, 1])))
    if r < 0.8:
        return rng.randrange(1 << rng.choice([8, 16, 24, 32, 40]))
    return rng.getrandbits(64)


@unittest.skipUnless(z3, "needs z3-solver")
class Specifications(unittest.TestCase):
    def test_z3_specs_equal_the_python_reference(self):
        from native.finance_reference import reference
        from verify.finance_spec import SPECS
        rng = random.Random(20261220)
        sym = [z3.BitVec(f"v{i}", 64) for i in range(1, 10)]
        for op, (name, fn) in SPECS.items():
            if op is None:
                continue
            accept, want = fn(sym)
            for _ in range(400):
                v = [word(rng) for _ in range(9)]
                sub = [(s, z3.BitVecVal(x, 64)) for s, x in zip(sym, v)]
                got_ok = z3.is_true(z3.simplify(z3.substitute(accept, *sub)))
                expected = reference([op, *v])
                self.assertEqual(got_ok, expected is not None, (name, v))
                if expected is not None:
                    got = tuple(z3.simplify(z3.substitute(w, *sub)).as_long() for w in want)
                    self.assertEqual(got, expected, (name, v))


@unittest.skipUnless(z3, "needs z3-solver")
class Model(unittest.TestCase):
    def setUp(self):
        from compiler.sbpf_finance_full import full_image
        self.image = full_image()

    def test_model_matches_the_reference_on_fresh_inputs(self):
        from native.finance_reference import reference
        from verify.sbpf import execute
        rng = random.Random(7)
        for n in range(3000):
            op = rng.choice([9, 10, 11, 12, 13, 14, 0, 15, MAX])
            v = [op] + [word(rng) for _ in range(9)]
            expected = reference(v)
            ok, out = execute(self.image, v)
            self.assertEqual((ok, out), (expected is not None, expected or (MAX,) * 6), v)

    def test_model_matches_litesvm(self):
        try:
            from solders.litesvm import LiteSVM
        except ImportError:
            self.skipTest("needs solders")
        from solders.account import Account
        from solders.instruction import AccountMeta, Instruction
        from solders.keypair import Keypair
        from solders.pubkey import Pubkey
        from solders.transaction import Transaction
        from solders.transaction_metadata import TransactionMetadata
        from verify.sbpf import execute
        vm, payer = LiteSVM(), Keypair.from_seed(bytes(range(32)))
        vm.airdrop(payer.pubkey(), 10**12)
        pid, key = Pubkey.from_bytes(bytes([42]) * 32), Pubkey.from_bytes(bytes([43]) * 32)
        vm.add_program(pid, self.image)
        rng = random.Random(11)
        for n in range(400):
            v = [rng.choice([9, 10, 11, 12, 13, 14, 15])] + [word(rng) for _ in range(9)]
            vm.expire_blockhash()
            vm.set_account(key, Account(10_000_000, b"\xff" * 48, pid))
            ix = Instruction(pid, struct.pack("<10Q", *v), [AccountMeta(key, False, True)])
            r = vm.send_transaction(Transaction.new_signed_with_payer(
                [ix], payer.pubkey(), [payer], vm.latest_blockhash()))
            real = (isinstance(r, TransactionMetadata), struct.unpack("<6Q", bytes(vm.get_account(key).data)))
            self.assertEqual(execute(self.image, v), real, v)


@unittest.skipUnless(z3, "needs z3-solver")
class Proofs(unittest.TestCase):
    def setUp(self):
        from compiler.sbpf_finance_full import full_image
        self.image = full_image()

    def test_block_capacity_and_unknown_opcodes_are_proved(self):
        from verify.finance_spec import spec_for
        from verify.sbpf import prove
        for op in (14, None):
            self.assertEqual(prove(self.image, op, spec_for(op))["status"], "proved", op)

    def test_one_edit_breaks_the_proof_and_the_counterexample_is_real(self):
        """Flip one comparison in Block Capacity; the prover returns an input, the model
        confirms the edited bytes get that input wrong."""
        from native.finance_reference import reference
        from verify.finance_spec import spec_for
        from verify.sbpf import HEADER, execute, prove
        trace = []
        execute(self.image, [14, 1, 2, 3, 4, 5, 0, 0, 0, 0], trace=trace)
        text = self.image[HEADER:]
        site = next(pc for pc in reversed(trace) if text[8 * pc] == 0x25)     # last "jump if >"
        edited = bytearray(self.image)
        edited[HEADER + 8 * site] = 0x35                                      # now "jump if >="
        result = prove(bytes(edited), 14, spec_for(14))
        self.assertEqual(result["status"], "counterexample")
        v = result["counterexample"]["input"]
        expected = reference(v)
        self.assertEqual(execute(self.image, v), (expected is not None, expected or (MAX,) * 6))
        self.assertNotEqual(execute(bytes(edited), v), (expected is not None, expected or (MAX,) * 6))


class Receipt(unittest.TestCase):
    def test_receipt_is_for_the_shipped_image(self):
        if not RECEIPT.exists():
            self.skipTest("no receipt")
        import hashlib
        from compiler.sbpf_finance_full import full_image
        r = json.loads(RECEIPT.read_text())
        self.assertEqual(r["elf_sha256"], hashlib.sha256(full_image()).hexdigest())
        for row in r["results"]:
            self.assertIn(row["status"], ("proved", "unknown"))
            self.assertNotEqual(row["status"], "counterexample")


@unittest.skipIf(z3 is None, "z3 not installed")
class CounterexampleIsFinal(unittest.TestCase):
    """A disproof must survive later paths that cannot be decided."""

    def _prove_with_events(self, events, unsupported):
        from unittest import mock
        from verify import sbpf

        class FakeEngine:
            def __init__(self, code, timeout_ms=0):
                self.solver = z3.Solver()

            def run(self, state, on_exit):
                for kind in events:
                    on_exit(kind, None)
                if unsupported:
                    raise sbpf.Unsupported("a later branch cannot be modeled")

        spec = lambda op, v: (z3.BoolVal(True), [z3.BitVecVal(0, 64)] * 6)
        with mock.patch.object(sbpf, "Engine", FakeEngine):
            return sbpf.prove(b"\0" * sbpf.HEADER, 1, spec)

    def test_later_unbounded_path_keeps_the_counterexample(self):
        r = self._prove_with_events(["fault", "unbounded"], unsupported=False)
        self.assertEqual(r["status"], "counterexample")

    def test_later_unsupported_branch_keeps_the_counterexample(self):
        r = self._prove_with_events(["fault"], unsupported=True)
        self.assertEqual(r["status"], "counterexample")

    def test_without_a_counterexample_the_result_is_still_unknown(self):
        self.assertEqual(self._prove_with_events(["unbounded"], False)["status"], "unknown")
        self.assertEqual(self._prove_with_events([], True)["status"], "unknown")


if __name__ == "__main__":
    unittest.main()
