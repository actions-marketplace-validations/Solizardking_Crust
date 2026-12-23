"""The comparison with solana-developers/program-examples: its Crust programs and its table."""
import hashlib
import json
import unittest
from importlib.util import find_spec
from pathlib import Path

from compiler.program_sbpf import compile_program

HERE = Path(__file__).resolve().parents[1] / "benchmarks/program-examples"


class ProgramExamplesTest(unittest.TestCase):
    def setUp(self):
        self.results = json.loads((HERE / "results.json").read_text(encoding="utf-8"))

    def test_the_results_are_about_these_programs(self):
        for name in ("counter", "transfer_sol"):
            elf = compile_program((HERE / f"{name}.crust").read_text(encoding="utf-8")).elf
            self.assertEqual(hashlib.sha256(elf).hexdigest(), self.results[name]["crust"]["elf_sha256"])

    def test_the_table_shows_every_result(self):
        text = (HERE / "README.md").read_text(encoding="utf-8")
        for name in ("counter", "transfer_sol"):
            for row in self.results[name].values():
                self.assertIn(f"| {row['mean_cu']:,.0f} | {row['elf_bytes']:,} |", text)

    @unittest.skipUnless(find_spec("z3"), "needs z3-solver")
    def test_the_crust_programs_are_proved(self):
        from verify.program import prove_program
        for name in ("counter", "transfer_sol"):
            self.assertEqual(prove_program((HERE / f"{name}.crust").read_text(encoding="utf-8"))["status"], "proved")


if __name__ == "__main__":
    unittest.main()
