import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from compiler.compact import compact_source
from compiler.errors import CompileError
from compiler.spec import parse_spec_source
from crustcli.main import _watch_compact

ROOT = Path(__file__).resolve().parents[1]


class CompactionTests(unittest.TestCase):
    def test_four_specs_preserve_all_statements(self):
        for path in sorted((ROOT / "chains/examples").glob("*.crust")):
            with self.subTest(path=path.name):
                source = path.read_text(encoding="utf-8")
                compact = compact_source(source)
                a, b = map(parse_spec_source, [source, compact])
                self.assertEqual((a.name, a.chain), (b.name, b.chain))
                self.assertEqual(
                    [(o.name, o.statement, o.proof, o.fidelity) for o in a.obligations],
                    [(o.name, o.statement, o.proof, o.fidelity) for o in b.obligations])
                self.assertLess(len(compact.encode()), len(source.encode()))
                self.assertEqual(compact_source(compact), compact)

    def test_preserves_quotes_unicode_and_token_boundaries(self):
        self.assertEqual(compact_source('foo 2 / / = > "∀ // \\n" // note\n'),
                         'foo 2/ /= >"∀ // \\n"')
        with self.assertRaises(CompileError):
            compact_source('"unterminated')

    def test_watch_recovers_after_incomplete_edit(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "draft.crust"
            path.write_text('"start')
            gen = _watch_compact(path, interval=0)
            self.assertEqual(next(gen)["status"], "invalid")
            path.write_text('"start" // draft')
            self.assertEqual(next(gen)["source"], '"start"')
            path.unlink()
            self.assertEqual(next(gen)["status"], "unavailable")
            path.write_text("a b")
            self.assertEqual(next(gen)["source"], "a b")
            gen.close()

    def test_combined_compile_roundtrip_for_each_chain(self):
        base = [sys.executable, "-m", "crustcli", "compile"]
        fixtures = {"bitcoin": "bitcoin_spend", "ethereum": "ethereum_call",
                    "solana": "solana_transfer", "zcash": "zcash_spend"}
        for chain, name in fixtures.items():
            path = ROOT / "chains/examples" / (name + ".crust")
            with self.subTest(chain=chain), tempfile.TemporaryDirectory() as temp:
                a, b = Path(temp) / "original", Path(temp) / "compact"
                def compile_file(source, folder, extra=()):
                    return subprocess.run(base + [str(source), "--chain", chain,
                                          "--out-dir", str(folder), *extra], cwd=ROOT,
                                          text=True, capture_output=True, check=True)
                compile_file(path, a, ("--with-compact",))
                compact = a / (name + ".compact.crust")
                compile_file(compact, b)
                self.assertLess(compact.stat().st_size, path.stat().st_size)
                model, manifest = name + ".lean", name + ".obligations.json"
                self.assertEqual((a / model).read_bytes(), (b / model).read_bytes())
                m1, m2 = (json.loads((folder / manifest).read_bytes()) for folder in (a, b))
                self.assertNotEqual(m1.pop("source_sha256"), m2.pop("source_sha256"))
                self.assertEqual(m1, m2)
                collision = subprocess.run(base + [str(compact), "--chain", chain,
                    "--out-dir", str(a), "--with-compact"], cwd=ROOT, capture_output=True)
                self.assertEqual(collision.returncode, 2)
                self.assertIn(b"would overwrite", collision.stderr)

    def test_combined_compile_refuses_wrong_target_and_foreign_input(self):
        base = [sys.executable, "-m", "crustcli", "compile"]
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp) / "out"
            source = ROOT / "chains/examples/solana_transfer.crust"
            foreign = Path(temp) / "Token.sol"
            foreign.write_text("contract Token {}")
            for path in (source, foreign):
                result = subprocess.run(base + [str(path), "--chain", "bitcoin",
                    "--out-dir", str(out), "--with-compact"], cwd=ROOT, capture_output=True)
                self.assertEqual(result.returncode, 2)
                self.assertFalse(out.exists())

    def test_cli_explain_and_compact(self):
        source = "chains/examples/solana_transfer.crust"
        base = [sys.executable, "-m", "crustcli"]
        exp = json.loads(subprocess.check_output(base + ["explain", source, "--json"], cwd=ROOT))
        self.assertEqual(exp["verdict"], "not_checked")
        self.assertFalse(exp["bytecode_verified"])
        self.assertFalse(exp["on_chain_verified"])
        self.assertEqual(len(exp["proof_goals"]), 5)
        compact = subprocess.check_output(base + ["compact", source], cwd=ROOT)
        report = json.loads(subprocess.check_output(base + ["compact", source, "--json"], cwd=ROOT))
        self.assertEqual(compact, report["source"].encode())
        self.assertEqual(len(compact), report["compact_bytes"])


if __name__ == "__main__":
    unittest.main()
