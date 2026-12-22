from pathlib import Path
import importlib.util
import struct
import unittest

from compiler.errors import CompileError
from compiler.sbpf_finance import compile_finance

SRC = (Path(__file__).resolve().parents[1] / "native").joinpath("examples/finance.crust").read_text()


class NativeFinanceTest(unittest.TestCase):
    def test_source_scope(self):
        self.assertEqual(compile_finance(SRC), compile_finance(SRC + "\n// reproducible\n"))
        self.assertNotEqual(compile_finance(SRC), compile_finance(SRC.replace("gross - reserved - owed", "gross - owed - reserved")))
        with self.assertRaises(CompileError):
            compile_finance(SRC.replace("20000000", "20000001"))
        with self.assertRaises(CompileError):
            compile_finance(SRC + "\nfn unsupported() -> u64 { 0 }")

    @unittest.skipUnless(importlib.util.find_spec("solders"), "native replay extra required")
    def test_acceptance_and_atomic_rejection(self):
        from solders.account import Account
        from solders.instruction import AccountMeta, Instruction
        from solders.keypair import Keypair
        from solders.litesvm import LiteSVM
        from solders.pubkey import Pubkey
        from solders.transaction import Transaction
        from solders.transaction_metadata import TransactionMetadata

        def data(op,*args):
            return struct.pack("<10Q",op,*args,*([0]*(9-len(args))))
        vm=LiteSVM()
        p=Keypair.from_seed(bytes(range(32)))
        vm.airdrop(p.pubkey(),10**9)
        pid, key = Pubkey.from_bytes(bytes([42])*32), Pubkey.from_bytes(bytes([43])*32)
        vm.add_program(pid,compile_finance(SRC))
        origin=Account(10_000_000,b"\xff"*48,pid)
        cases=[
            (data(10,10,1,2,3,50,5,4,3), (1,4,38,0,0,0)),
            (data(10,10,1,2,3,3,0,4,0), None),
            (data(10,1,2),None),
            (data(14,49_999_999,49_999_999,19_999_999,1,1),(1,1,50_000_000,50_000_000,20_000_000,0)),
            (data(14,0,0,20_000_000,1,0),(1,0,1,0,20_000_001,0)),
            (data(14,0,0,0,0,2**32-1),(1,0,0,2**32-1,0,0)),
            (data(14,50_000_001,0,0,0,0),None),
            (data(14,0,50_000_001,0,0,0),None),
            (data(14,0,0,20_000_001,0,0),None),
            (data(14,0,0,0,2**32,0),None),
            (data(14,0,0,0,0,2**32),None),
            (data(9,10,0,2**64-1,2**64-1,2**64-1,9),(1,0,0,0,0,0)),
            (data(9,10,0,4,3,2,10),(1,10,0,0,0,0)),
            (data(9,10,2,4,3,2,12),(1,7,0,0,0,0)),
            (data(9,10,2,4,3,2,100),(1,10,0,0,0,0)),
            (data(9,0,0,2**64-1,1,1,0),None),
            (data(9,0,0,0,2**63,2,0),None),
            (data(9,0,0,2**64-1,0,2**64-1,0),(1,2**64-1,0,0,0,0)),
            (data(11,100,4,99,4,1,1),(1,132,132,1,0,0)),
            (data(11,100,4,101,4,1,1),(1,132,132,0,0,0)),
            (data(11,132,4,131,4,1,1),(1,132,132,0,0,0)),
            (data(11,100,4,99,5,1,1),(1,132,133,0,0,0)),
            (data(11,100,4,133,5,1,1),(1,132,133,1,0,0)),
            (data(11,100,4,0,5,1,2),(1,264,266,1,0,0)),
            (data(11,0,0,0,0,2**32,1),None),
            (data(11,0,0,0,0,1,0),None),
            (data(11,0,0,0,0,1,3),None),
            (data(11,0,10485761,0,0,1,1),None),
            (data(11,0,0,0,10485761,1,1),None),
            (data(8),None),
            # Legacy priority wraps the numerator precisely where rounding crosses u64.
            (data(12,0,1400000,1,32768,13176245766935,1),(1,1400000,1,0,5000,0)),
            (data(12,0,1400000,1,32768,13176245766936,1),(1,1400000,1,2**64-1,2**64-1,0)),
            (data(12,1,2**32-1,2**32-1,262144,2**64-1,65535),(1,1400000,67108864,2**64-1,2**64-1,0)),
            (data(12,0,1,0,32768,0,1),None),
            (data(12,1,0,0,32769,0,1),None),
            (data(12,1,0,0,32768,0,0),None),
            (data(12,2,0,0,32768,0,1),None),
            (data(13,1,0,0,0,0,0,0,0,2**64-2500),(1,728,0,0,0,0)),
            (data(13,1,0,0,0,0,0,0,0,2**64-2499),(1,728,1000000//729,0,0,0)),
            (data(13,1,0,0,0,0,0,0,32769,2**40),(1,736,(2**40-1)*1000000//737,0,0,0)),
            (data(13,0),None),
            (data(13,13),None),
            (data(13,1,16321),None),
            (data(14)[:-1],None),
        ]
        for payload, expected in cases:
            with self.subTest(payload=payload.hex()):
                vm.expire_blockhash()
                vm.set_account(key,origin)
                ix=Instruction(pid,payload,[AccountMeta(key,False,True)])
                tx=Transaction.new_signed_with_payer([ix],p.pubkey(),[p],vm.latest_blockhash())
                result=vm.send_transaction(tx)
                self.assertEqual(isinstance(result,TransactionMetadata),expected is not None)
                if expected is None:
                    self.assertIn("Custom(1)",str(result.err()))
                    self.assertEqual(vm.get_account(key),origin)
                else:
                    self.assertEqual(vm.get_account(key).data,struct.pack("<6Q",*expected))
