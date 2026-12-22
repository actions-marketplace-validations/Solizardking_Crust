"""crust bench receipts for draft-amm and Schedule B."""
import json
import tempfile
import unittest
from pathlib import Path

from native.bench import markdown_table, run_bench

ROOT = Path(__file__).resolve().parents[1]


class BenchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            import solders  # noqa: F401
        except ImportError:
            raise unittest.SkipTest("solders not installed")

    def test_draft_amm_receipt_has_hashes_and_split_cu(self):
        receipt = run_bench("draft-amm")
        self.assertEqual(receipt["schema"], "crust/bench-receipt/v1")
        self.assertEqual(receipt["demo"], "draft-amm")
        row = receipt["programs"][0]
        self.assertEqual(row["name"], "crust")
        self.assertEqual(len(row["elf_sha256"]), 64)
        self.assertGreater(row["elf_bytes"], 0)
        self.assertGreater(row["instruction_count"], 0)
        self.assertGreater(row["accepted_cu"]["count"], 0)
        self.assertGreater(row["rejected_cu"]["count"], 0)
        self.assertTrue(row["all_pass"])
        self.assertTrue(receipt["same_vm_comparable"])
        self.assertEqual(receipt["anchor_idl"]["errors"][0]["code"], 6000)
        self.assertEqual(receipt["codama"]["kind"], "rootNode")
        table = markdown_table(receipt)
        self.assertIn("SHA-256", table)
        self.assertIn(row["elf_sha256"], table)
        self.assertTrue(receipt["external_receipts"])
        self.assertFalse(receipt["external_receipts"][0]["rerun"])

    def test_schedule_b_receipt_and_against_same_elf(self):
        receipt = run_bench("schedule-b")
        row = receipt["programs"][0]
        self.assertTrue(row["all_pass"])
        self.assertEqual(receipt["anchor_idl"]["instructions"][0]["name"], "quote_fees")
        with tempfile.TemporaryDirectory() as tmp:
            elf = Path(tmp) / "schedule_b.so"
            from compiler.sbpf_schedule_b import compile_schedule_b
            elf.write_bytes(compile_schedule_b(
                (ROOT / "native/examples/schedule_b.crust").read_text(encoding="utf-8")))
            compared = run_bench("schedule-b", against={"copy": elf})
            self.assertEqual(len(compared["programs"]), 2)
            self.assertTrue(compared["same_vm_comparable"])
            self.assertEqual(
                compared["programs"][0]["elf_sha256"],
                compared["programs"][1]["elf_sha256"],
            )

    def test_cli_writes_json_and_markdown(self):
        from crustcli.main import main
        import contextlib
        import io
        with tempfile.TemporaryDirectory() as tmp:
            receipt = Path(tmp) / "bench.json"
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = main(["bench", "schedule-b", "--json", "--out", str(receipt)])
            self.assertEqual(code, 0, err.getvalue())
            data = json.loads(receipt.read_text(encoding="utf-8"))
            self.assertEqual(data["demo"], "schedule-b")
            self.assertIn("schedule-b", out.getvalue())
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = main(["bench", "draft-amm"])
            self.assertEqual(code, 0, err.getvalue())
            self.assertIn("| crust |", out.getvalue())


if __name__ == "__main__":
    unittest.main()
