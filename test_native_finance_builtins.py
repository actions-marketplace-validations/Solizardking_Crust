import random
import struct
import unittest

from compiler.codegen_py import generate_python
from compiler.errors import CompileError
from compiler.interp import CrustTrap, call, load_module
from compiler.sbpf_wide_expr import compile_wide_expr

MAX = (1 << 64) - 1
SOURCE = """fn share(x: u64, y: u64, divisor: u64) -> u64 {
    let original = x;
    muldiv(original, y, divisor)
}"""


class FinanceBuiltins(unittest.TestCase):
    def test_interpreter_and_generated_python(self):
        module = load_module(SOURCE + "\nfn rounded(a: u64, b: u64, d: u64) -> u64 { ceildiv(a,b,d) }")
        # This backend is standalone, including its own trap class.
        namespace = {}
        exec(generate_python(module, {}), namespace)
        for name, args, value in [
            ("share", (MAX, MAX, MAX), MAX),
            ("share", (7, 5, 3), 11),
            ("rounded", (7, 5, 3), 12),
        ]:
            self.assertEqual(call(module, name, *args), value)
            self.assertEqual(namespace[name](*args), value)
        for args in [(1, 0, 0), (MAX, MAX, 1)]:
            with self.assertRaises(CrustTrap):
                call(module, "share", *args)
            with self.assertRaises(namespace["CrustTrap"]):
                namespace["share"](*args)

    def test_profile_gate_and_source_driven_output(self):
        with self.assertRaises(CompileError):
            compile_wide_expr(SOURCE.replace("muldiv(original, y, divisor)",
                                              "if original > y { original } else { y }"))
        with self.assertRaises(CompileError):
            load_module(SOURCE.replace("muldiv(original, y, divisor)", "muldiv(true, y, divisor)"))
        self.assertNotEqual(compile_wide_expr(SOURCE),
                            compile_wide_expr(SOURCE.replace("original, y, divisor", "y, divisor, original")))

    def test_native_litesvm(self):
        try:
            from solders.account import Account
            from solders.instruction import AccountMeta, Instruction
            from solders.keypair import Keypair
            from solders.litesvm import LiteSVM
            from solders.pubkey import Pubkey
            from solders.transaction import Transaction
            from solders.transaction_metadata import TransactionMetadata
        except ImportError:
            self.skipTest("requires native replay extra")
        vm = LiteSVM()
        payer = Keypair.from_seed(bytes(range(32)))
        vm.airdrop(payer.pubkey(), 10**12)
        pid, key = Pubkey.from_bytes(bytes([42])*32), Pubkey.from_bytes(bytes([43])*32)
        vm.add_program(pid, compile_wide_expr(SOURCE))
        high_pid = Pubkey.from_bytes(bytes([44])*32)
        literal = SOURCE.replace("muldiv(original, y, divisor)", str(MAX-1))
        vm.add_program(high_pid, compile_wide_expr(literal))
        origin = b"\xff" * 48
        vm.set_account(key, Account(10_000_000, origin, high_pid))
        ix = Instruction(high_pid, bytes(80), [AccountMeta(key, False, True)])
        self.assertIsInstance(vm.send_transaction(Transaction.new_signed_with_payer(
            [ix], payer.pubkey(), [payer], vm.latest_blockhash())), TransactionMetadata)
        self.assertEqual(bytes(vm.get_account(key).data), struct.pack("<Q", MAX-1) + origin[8:])
        rng = random.Random(182)
        inputs = [(MAX, MAX, d) for d in (0, 1, 1<<31, 1<<32, 1<<63, MAX)]
        for _ in range(1800):
            inputs.append(tuple(rng.getrandbits(rng.randint(1,64)) for i in range(3)))
        for a,b,d in inputs:
            vm.expire_blockhash()
            vm.set_account(key, Account(10_000_000, origin, pid))
            ix = Instruction(pid, struct.pack("<10Q", a,b,d,0,0,0,0,0,0,0), [AccountMeta(key, False, True)])
            r = vm.send_transaction(Transaction.new_signed_with_payer([ix], payer.pubkey(), [payer], vm.latest_blockhash()))
            q = a*b//d if d else MAX+1
            self.assertEqual(isinstance(r, TransactionMetadata), q<=MAX, (a,b,d))
            expected = struct.pack("<Q",q)+origin[8:] if q<=MAX else origin
            self.assertEqual(bytes(vm.get_account(key).data), expected, (a,b,d))
