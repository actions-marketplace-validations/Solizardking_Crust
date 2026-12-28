import unittest
from solana_spl_types import *

class TestTypes(unittest.TestCase):
    def test_base58_pubkey(self):
        self.assertEqual(pubkey_to_base58(bytes(32)), "11111111111111111111111111111111")
        self.assertEqual(pubkey_from_base58("11111111111111111111111111111111"), bytes(32))
        k = bytes(range(32)); self.assertEqual(pubkey_from_base58(pubkey_to_base58(k)), k)
    def test_base58_negative(self):
        for bad in ["0", "O", "l", "", "111"]:
            with self.assertRaises(ValueError): pubkey_from_base58(bad)
    def test_lamports(self):
        self.assertEqual(lamports_to_sol(1_500_000_000), "1.5")
        self.assertEqual(lamports_to_sol(1), "0.000000001")
        self.assertEqual(sol_to_lamports("2.25"), 2_250_000_000)
        with self.assertRaises(ValueError): sol_to_lamports("0.0000000001")
        with self.assertRaises(ValueError): lamports_to_sol(-1)
    def test_token_amount(self):
        self.assertEqual(format_token_amount(258, 6), "0.000258")
        self.assertEqual(parse_token_amount("1.000001", 6), 1_000_001)
        with self.assertRaises(ValueError): parse_token_amount("1.0000001", 6)
    def test_u64_le(self):
        self.assertEqual(pack_u64_le(258), bytes([2,1,0,0,0,0,0,0]))
        self.assertEqual(unpack_u64_le(bytes([2,1,0,0,0,0,0,0])), 258)
        with self.assertRaises(ValueError): unpack_u64_le(bytes(7))
        with self.assertRaises(ValueError): pack_u64_le(2**64)
    def test_mint_roundtrip(self):
        m = SplMint(bytes([1])*32, 1_000_000, 6, True, None)
        data = m.pack(); self.assertEqual(len(data), 82)
        self.assertEqual(data[36:44], pack_u64_le(1_000_000)); self.assertEqual(data[44], 6)
        self.assertEqual(SplMint.unpack(data), m)
        with self.assertRaises(ValueError): SplMint.unpack(data[:81])
    def test_account_roundtrip(self):
        a = SplTokenAccount(bytes([2])*32, bytes([3])*32, 258)
        data = a.pack(); self.assertEqual(len(data), 165)
        self.assertEqual(data[64:72], bytes([2,1,0,0,0,0,0,0]))
        self.assertEqual(SplTokenAccount.unpack(data), a)
        with self.assertRaises(ValueError): SplTokenAccount.unpack(data + b"\0")
    def test_bad_coption(self):
        m = bytearray(SplMint(None,0,9,True,None).pack()); m[0]=2
        with self.assertRaises(ValueError): SplMint.unpack(bytes(m))

if __name__ == "__main__":
    unittest.main()
