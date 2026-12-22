"""The PQ authorization gate of svm-000001: source, Lean model, bytes and LiteSVM agree."""
import hashlib
import struct
import unittest
from importlib.util import find_spec
from pathlib import Path

from compiler import sbpf_pq_gate as G
from compiler.codegen_lean import translate_fn
from compiler.errors import CompileError
from compiler.sbpf_finance_wide import elf
from compiler.spec import check_spec, parse_spec_source

ROOT = Path(__file__).resolve().parents[1]
NOTE = ROOT / "examples/crypto-notes/svm-hybrid-pq-authorization"
SOURCE = (NOTE / "program.crust").read_text(encoding="utf-8")
LEAN = (NOTE / "lean/SvmPqGate.lean").read_text(encoding="utf-8")
HAVE_Z3 = find_spec("z3") is not None
HAVE_SOLDERS = find_spec("solders") is not None


def authorize(p, e, r, s, c):
    """svm-000001, spec/svm_pq_authorize.crust, written out again."""
    return r and p and (s >= c or e)


def gate(p, e, r, d, o, k, s, c):
    if not d:
        return 6101
    if not o:
        return 6102
    if not k:
        return 6103
    return 0 if authorize(p, e, r, s, c) else 6100


class Source(unittest.TestCase):
    def test_rule_is_svm_000001_verbatim(self):
        self.assertIn("registered && pqValid && (slot >= cutover || edValid)", SOURCE)
        for name in ("classical_alone_denied", "unregistered_denied", "hybrid_before_cutover",
                     "pq_only_after_cutover", "digest_binding", "owner_binding"):
            self.assertIn(f"obligation {name}", SOURCE)

    def test_lean_defs_are_codegen_output(self):
        """The Lean file's functions are exactly what crust prove generates from program.crust."""
        for fn in check_spec(parse_spec_source(SOURCE)).helpers:
            self.assertIn(translate_fn(fn), LEAN, fn.name)

    def test_signature_is_enforced(self):
        with self.assertRaises(CompileError):
            G.compile_pq_gate(SOURCE.replace("keyBound: bool, slot", "keyBound: u64, slot"))
        with self.assertRaises(CompileError):
            G.compile_pq_gate(SOURCE.replace("fn authorize(", "fn authorise(").replace(
                "if authorize(", "if authorise("))


class Build(unittest.TestCase):
    def test_deterministic_small_and_bounded(self):
        image = G.compile_pq_gate(SOURCE)
        self.assertEqual(image, G.compile_pq_gate(SOURCE))
        self.assertLess(len(image), 4096)
        from verify.cu_report import analyze_elf
        report = analyze_elf(image)
        self.assertEqual(report["sbpf_version"], 3)
        self.assertEqual(report["cu"]["max_kind"], "static")
        self.assertLessEqual(report["cu"]["max"], 400)

    def test_cli_target(self):
        from crustcli.main import _sbpf_emitters
        self.assertEqual(_sbpf_emitters()["sbpf-pq-gate"](SOURCE), G.compile_pq_gate(SOURCE))

    def test_instruction_offsets_fit_sbpf(self):
        self.assertLess(G.IX + 8 + G.IX_DATA_LEN, 1 << 15)


@unittest.skipUnless(HAVE_Z3, "z3-solver is not installed")
class Symbolic(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from verify import pq_gate
        cls.V = pq_gate
        cls.image = G.compile_pq_gate(SOURCE)

    def test_bytes_match_source_and_reference(self):
        result = self.V.prove(SOURCE, self.image)["result"]
        self.assertEqual(result["status"], "proved")
        self.assertEqual(set(result["paths_by_exit_code"]), {"0", "1", "6100", "6101", "6102", "6103"})

    def test_a_changed_rule_is_caught(self):
        for old, new in (("slot >= cutover", "slot > cutover"), ("|| edValid", "&& edValid"),
                         ("registered && pqValid", "pqValid"), ("{ 6102 }", "{ 6103 }")):
            with self.subTest(old=old):
                with self.assertRaises(self.V.Unproved):
                    self.V.prove(SOURCE, G.compile_pq_gate(SOURCE.replace(old, new, 1)))

    def test_a_changed_source_is_caught_by_the_hand_reference(self):
        """Source and bytes changed together still disagree with the hand-written rule."""
        changed = SOURCE.replace("slot >= cutover", "slot > cutover", 1)
        with self.assertRaises(self.V.Unproved):
            self.V.prove(changed, G.compile_pq_gate(changed))

    def test_a_flipped_comparison_in_the_bytes_is_caught(self):
        text = bytearray(self.image[120:])
        sites = [k for k in range(len(text) // 8) if text[8 * k] == 0x3d]      # jge reg, reg
        self.assertTrue(sites)
        for k in sites:
            mutant = bytearray(text)
            mutant[8 * k] = 0x2d                                                # jgt reg, reg
            with self.assertRaises(self.V.Unproved):
                self.V.prove(SOURCE, elf(bytes(mutant)))

    def test_pinned_constants_are_checked(self):
        text = self.image[120:]
        word = int.from_bytes(G.VERIFIER_PROGRAM[:4], "little")
        imm = struct.pack("<I", word)
        at = next(k for k in range(len(text) // 8) if text[8 * k] == 0x18 and text[8 * k + 4:8 * k + 8] == imm)
        mutant = bytearray(text)
        mutant[8 * at + 4] ^= 1
        with self.assertRaises(self.V.Unproved):
            self.V.prove(SOURCE, elf(bytes(mutant)))


@unittest.skipUnless(HAVE_SOLDERS, "solders (LiteSVM) is not installed")
class LiteSVM(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from native import pq_gate as harness
        cls.H = harness
        cls.out, cls.rows = harness.run(SOURCE)

    def test_every_path_returns_the_written_code(self):
        exits = {p["exit"] for p in self.out["paths"]}
        self.assertEqual(exits, {0, 1, 6100, 6101, 6102, 6103})
        for p in self.out["paths"]:
            self.assertLess(p["compute_units"], 1_000, p)

    def test_grid_follows_the_rule(self):
        self.assertEqual(len(self.rows), 64 * len(self.H.BOUNDARY))
        for r in self.rows:
            f = r["facts"]
            want = gate(*(f[n] for n in self.H.FACTS), r["slot"], r["cutover"])
            self.assertEqual(r["code"], want, r)

    def test_grid_equals_the_committed_lean_table(self):
        got = [tuple(r["facts"][n] for n in self.H.FACTS) + (r["slot"], r["cutover"], r["code"])
               for r in self.rows]
        self.assertEqual(got, self.H.table_rows(LEAN))

    def test_u64_edges_are_in_the_grid(self):
        pairs = {(r["slot"], r["cutover"]) for r in self.rows}
        top = (1 << 64) - 1
        self.assertTrue({(top, top), (top - 1, top), (0, top), (top, 0), (0, 0)} <= pairs)


class Table(unittest.TestCase):
    def test_committed_table_follows_the_rule(self):
        from native import pq_gate as harness
        rows = harness.table_rows(LEAN)
        self.assertEqual(len(rows), 512)
        for *bits, s, c, code in rows:
            self.assertEqual(code, gate(*bits, s, c))

    def test_table_needs_no_forbidden_lean(self):
        from crustcli.note import audit_lean
        self.assertEqual(audit_lean(LEAN), [])

    def test_keys_are_test_only(self):
        self.assertEqual(G.VERIFIER_PROGRAM, hashlib.sha256(b"crust-pq-gate:test-only:verifier-program").digest())


if __name__ == "__main__":
    unittest.main()
