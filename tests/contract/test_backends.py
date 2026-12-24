"""Structural checks for the contract code generators (no external compiler needed)."""
import pathlib
import unittest

from compiler.contract import load_contract

HERE = pathlib.Path(__file__).resolve().parent
FIXTURES = ["escrow_n1", "gate_n2", "attest_n3"]


def irs():
    for name in FIXTURES:
        yield name, load_contract((HERE / f"{name}.crust").read_text(encoding="utf-8"))


class SolidityTests(unittest.TestCase):
    def test_every_action_and_error_is_emitted(self):
        from compiler.codegen_solidity import generate_solidity
        for name, ir in irs():
            with self.subTest(name):
                out = generate_solidity(ir)
                self.assertEqual(out, generate_solidity(ir))
                self.assertIn(f"contract {ir['name']} {{", out)
                for action in ir["actions"]:
                    self.assertIn(f"function {action['name']}(", out)
                for err in ir["errors_all"]:
                    self.assertIn(f"error {err}();", out)


class AnchorTests(unittest.TestCase):
    def test_every_action_and_error_is_emitted(self):
        from compiler.codegen_anchor import generate_anchor
        for name, ir in irs():
            with self.subTest(name):
                out = generate_anchor(ir)
                self.assertEqual(out, generate_anchor(ir))
                self.assertIn("declare_id!(", out)
                self.assertIn("#[program]", out)
                self.assertIn("pub fn initialize(", out)
                for action in ir["actions"]:
                    self.assertIn(f"pub fn {action['name']}(", out)
                for err in ir["errors_all"]:
                    self.assertIn(err, out)


class LeanTests(unittest.TestCase):
    def test_every_action_is_a_state_function(self):
        from compiler.codegen_lean_contract import generate_lean
        for name, ir in irs():
            with self.subTest(name):
                out = generate_lean(ir)
                self.assertEqual(out, generate_lean(ir))
                self.assertIn(f"namespace Crust.{ir['name']}", out)
                self.assertNotRegex(out, r"\b(sorry|admit)\b")
                for action in ir["actions"]:
                    self.assertRegex(out, rf"\bdef {action['name']}\b")


if __name__ == "__main__":
    unittest.main()
