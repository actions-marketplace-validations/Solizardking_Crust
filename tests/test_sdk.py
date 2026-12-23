"""The Python and TypeScript SDKs: examples, vectors, refusals, and receipts that are checked again."""
import contextlib
import copy
import io
import json
import re
import shutil
import subprocess
import sys
import unittest
from importlib.util import find_spec
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "sdk/python"))
import crust_sdk as sdk  # noqa: E402

BUDGET = (ROOT / "examples/programs/agent_budget.crust").read_text(encoding="utf-8")
CHECK = "    require amount <= budget.limit - budget.spent;\n"
HAS_Z3, HAS_VM = bool(find_spec("z3")), bool(find_spec("solders"))
A, B = "4" * 44, "5" * 44


class AppTest(unittest.TestCase):
    def setUp(self):
        self.build = sdk.build(BUDGET)
        self.app = sdk.App(self.build.idl, A)

    def test_addresses_round_trip_and_junk_is_refused(self):
        for raw in (bytes(32), b"\0" * 3 + b"\x07" * 29, b"\xff" * 32):
            self.assertEqual(sdk.address_bytes(sdk.address(raw)), raw)
        self.assertEqual(sdk.address(bytes(32)), sdk.SYSTEM_PROGRAM)
        for bad in ("", "1" * 33, "z" * 44, "0" * 44, "l" * 40, None, b"1" * 32):
            with self.subTest(bad), self.assertRaises(ValueError):
                sdk.address_bytes(bad)

    def test_mistakes_are_refused_instead_of_guessed(self):
        def spend(accounts, args, name="spend"):
            return lambda: self.app.instruction(name, accounts, args)
        both = {"budget": A, "agent": B}
        for message, call in {
            "missing account agent": spend({"budget": A}, {"amount": 1}),
            "unknown account extra": spend({**both, "extra": A}, {"amount": 1}),
            "missing value amount": spend(both, {}),
            "unknown value other": spend(both, {"amount": 1, "other": 2}),
            "unknown instruction": spend(both, {}, "steal"),
            "not a Solana address": spend({**both, "agent": "nope"}, {"amount": 1}),
            "whole number": spend(both, {"amount": 1 << 64}),
            "2.64": spend(both, {"amount": -1}),
            "from 0": spend(both, {"amount": True}),
            "not a Budget account": lambda: self.app.decode("Budget", bytes(88)),
        }.items():
            with self.subTest(message), self.assertRaisesRegex(ValueError, message):
                call()

    def test_layout_matches_the_compiler(self):
        from compiler.program import parse_program
        for name in ("agent_budget", "escrow", "token_escrow", "launch_curve"):
            source = (ROOT / f"examples/programs/{name}.crust").read_text(encoding="utf-8")
            app = sdk.App(sdk.build(source).idl, A)
            for account in parse_program(source).accounts.values():
                self.assertEqual((app.space(account.name), app.reserve(account.name)), (account.size, account.reserve))

    def test_a_fixed_or_derived_account_cannot_be_replaced(self):
        app = sdk.App(sdk.build(ROOT / "examples/programs/token_escrow.crust").idl, A)
        accounts = dict.fromkeys(("deal", "buyer", "seller", "vault", "to"), B)
        made = app.instruction("release", accounts)
        self.assertEqual([m.address for m in made.accounts[-2:]], [app.authority(B), sdk.TOKEN_PROGRAM])
        for name in ("deal_authority", "token_program"):
            with self.assertRaisesRegex(ValueError, name):
                app.instruction("release", {**accounts, name: A})

    @unittest.skipUnless(HAS_VM, "needs solders")
    def test_the_vault_authority_is_the_one_solana_derives(self):
        from solders.pubkey import Pubkey
        for holder in (A, B, sdk.LocalVm.address("deal")):
            real = Pubkey.find_program_address([sdk.address_bytes(holder)], Pubkey(sdk.address_bytes(A)))[0]
            self.assertEqual(self.app.authority(holder), str(real))


@unittest.skipUnless(HAS_Z3, "needs z3-solver")
class ProofTest(unittest.TestCase):
    def test_only_a_proved_build_is_returned(self):
        with self.assertRaises(sdk.NotProved) as caught:
            sdk.prove(BUDGET.replace(CHECK, ""))
        self.assertIn("BROKEN", str(caught.exception))
        self.assertEqual(caught.exception.receipt["status"], "not proved")

    def test_a_receipt_is_checked_and_never_trusted(self):
        receipt = sdk.prove(BUDGET).receipt
        self.assertRegex(receipt["toolchain"]["compiler_sha256"], "^[0-9a-f]{64}$")
        self.assertEqual(receipt["toolchain"]["crust"], sdk.__version__)
        self.assertEqual(sdk.check_receipt(BUDGET, receipt), [])
        self.assertEqual(sdk.check_receipt(BUDGET, {**receipt, "toolchain": None, "seconds": 9}), [])

        def forged(change):
            copied = copy.deepcopy(receipt)
            change(copied)
            return sdk.check_receipt(BUDGET, copied)
        for change in (lambda r: r.update(elf_sha256="0" * 64), lambda r: r.update(network="mars"), lambda r: r.pop("rules"),
                       lambda r: r["rules"].pop(), lambda r: r["rules"][0].update(rule="ensure budget.spent == 1"),
                       lambda r: r.update(limits=[]), lambda r: r.update(status="not proved"), lambda r: r.update(schema="x"),
                       lambda r: r["bytes"].update(status="not proved"), lambda r: r.update(rules=None)):
            self.assertTrue(forged(change))
        self.assertTrue(sdk.check_receipt(BUDGET + "\n", receipt))
        self.assertTrue(sdk.check_receipt(BUDGET, []))

    def test_a_broken_program_cannot_carry_a_good_receipt(self):
        import hashlib
        broken = BUDGET.replace(CHECK, "")
        receipt = {**sdk.prove(BUDGET).receipt, "source_sha256": hashlib.sha256(broken.encode()).hexdigest()}
        self.assertIn("this program is not proved", sdk.check_receipt(broken, receipt))

    @unittest.skipUnless(HAS_VM, "needs solders")
    def test_the_examples_run_and_match_the_vectors(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("make_vectors", ROOT / "sdk/python/make_vectors.py")
        vectors = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(vectors)
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(vectors.main(check=True), 0, out.getvalue())
        sent = [s for name in vectors.EXAMPLES for s in json.loads((ROOT / f"sdk/vectors/{name}.json").read_text())["sent"]]
        self.assertTrue([s for s in sent if s["code"]], "the vectors must include refused calls")

    @unittest.skipUnless(HAS_VM, "needs solders")
    def test_a_failed_transaction_changes_nothing(self):
        vm = sdk.LocalVm(sdk.prove(ROOT / "examples/programs/escrow.crust"))
        buyer, deal = vm.wallet("buyer", 10**9), vm.address("deal")
        paid = vm.send(vm.app.create("Deal", deal, buyer),
                       vm.app.instruction("open", {"deal": deal, "buyer": buyer}, {"seller": buyer, "amount": 10**12}))
        self.assertFalse(paid.ok)
        self.assertEqual((paid.error, vm.lamports(buyer), vm.data(deal)), ("not enough SOL or tokens to send", 10**9, b""))


class TypeScriptTest(unittest.TestCase):
    def test_the_typescript_sdk_agrees(self):
        node = shutil.which("node")
        found = subprocess.run([node, "--version"], capture_output=True, text=True).stdout if node else ""
        if tuple(int(n) for n in re.findall(r"\d+", found)[:2]) < (22, 18):
            self.skipTest("needs Node 22.18")
        done = subprocess.run([node, "--test", str(ROOT / "sdk/typescript/test/sdk.test.ts")], capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stdout[-2000:])


if __name__ == "__main__":
    unittest.main()
