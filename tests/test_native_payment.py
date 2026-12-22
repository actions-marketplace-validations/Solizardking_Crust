import unittest
from pathlib import Path
from compiler.errors import CompileError
from compiler.sbpf_payment import compile_payment
from studio.service import dispatch


class PaymentTests(unittest.TestCase):
    def test_literal_profile(self):
        source = Path("native/examples/vault.crust").read_text()
        self.assertNotEqual(compile_payment(source), compile_payment(source.replace("crust-vault", "other")))
        for value in ("", "x" * 33, "é" * 17):
            with self.assertRaises(CompileError):
                compile_payment(source.replace("crust-vault", value))
        with self.assertRaises(CompileError):
            compile_payment(source.replace("payout_seed", "vault_seed"))

    def test_fixed_studio_fixture(self):
        for field in ("program", "source", "rpc", "keypair", "amount"):
            with self.assertRaises(ValueError):
                dispatch("/api/payment", {field: "unexpected"})

    def test_network_release_denied(self):
        from native.payment_preflight import check
        for cluster in ("devnet", "testnet", "mainnet-beta", "mainnet", "", "LOCAL"):
            with self.assertRaisesRegex(ValueError, "Network release blocked"):
                check(None, cluster)
