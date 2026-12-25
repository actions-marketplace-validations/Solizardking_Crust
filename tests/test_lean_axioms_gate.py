"""Tests for the Lean axioms gate (tools/lean_axioms_gate.py).

The gate compiles the repo's standalone Lean model files and fails
if any theorem depends on sorryAx. These tests pin the scanner's
namespace rules on synthetic sources, exercise check_file against a
fake lean binary (pass, sorryAx, and compile-error behaviours), and
check that every file in the gate's default list exists in the
committed tree. The real-toolchain pass over the committed files is
the gate's own CI job (.github/workflows/lean-axioms-gate.yml).
"""
import importlib.util
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

_spec = importlib.util.spec_from_file_location(
    "lean_axioms_gate", ROOT / "tools" / "lean_axioms_gate.py")
gate = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gate)

SAMPLE = """\
namespace Crust.Sample

theorem alpha : True := trivial

theorem beta : True := trivial
#print axioms alpha

structure Box where
  val : Nat

theorem Box.open : True := trivial

end Crust.Sample

namespace Crust.Sample

theorem gamma : True := trivial

section Helper

theorem delta : True := trivial

end Helper

end Crust.Sample

theorem loose : True := trivial
"""


class ScanTests(unittest.TestCase):
    def test_namespaces_and_existing_prints(self):
        declared, printed = gate.scan(SAMPLE)
        self.assertEqual(
            declared,
            [("Crust.Sample", "alpha"),
             ("Crust.Sample", "beta"),
             ("Crust.Sample", "Box.open"),
             ("Crust.Sample", "gamma"),
             ("Crust.Sample", "delta"),
             ("", "loose")])
        self.assertEqual(printed, {("Crust.Sample", "alpha")})

    def test_section_end_does_not_pop_namespace(self):
        # `end Helper` closes a section; delta is declared after it in
        # SAMPLE's second block and must stay attributed to the
        # namespace (covered by the scan test above), and a named end
        # matching only a suffix still closes the namespace.
        declared, _ = gate.scan(
            "namespace A.B\ntheorem x : True := trivial\nend B\n"
            "theorem y : True := trivial\n")
        self.assertEqual(declared, [("A.B", "x"), ("", "y")])

    def test_missing_prints(self):
        declared, printed = gate.scan(SAMPLE)
        self.assertEqual(
            gate.missing_prints(declared, printed),
            {"Crust.Sample": ["beta", "Box.open", "gamma", "delta"],
             "": ["loose"]})

    def test_fully_qualified_print_covers(self):
        declared, printed = gate.scan(
            "namespace A.B\ntheorem x : True := trivial\nend A.B\n"
            "#print axioms A.B.x\n")
        self.assertEqual(gate.missing_prints(declared, printed), {})

    def test_render_appends_wraps_namespaces(self):
        text = gate.render_appends({"Crust.Sample": ["beta"], "": ["loose"]})
        self.assertIn("namespace Crust.Sample\n#print axioms beta\n"
                      "end Crust.Sample", text)
        self.assertIn("#print axioms loose", text)


FAKE_LEAN_OK = """\
#!/usr/bin/env python3
import sys
src = open(sys.argv[1]).read()
for line in src.splitlines():
    line = line.strip()
    if line.startswith("#print axioms "):
        name = line.split()[-1]
        print(f"'{name}' depends on axioms: [propext, Quot.sound]")
"""

FAKE_LEAN_SORRY = """\
#!/usr/bin/env python3
import sys
src = open(sys.argv[1]).read()
for line in src.splitlines():
    line = line.strip()
    if line.startswith("#print axioms "):
        name = line.split()[-1]
        print(f"'{name}' depends on axioms: [sorryAx]")
"""

FAKE_LEAN_ERROR = """\
#!/usr/bin/env python3
import sys
print("error: unknown constant", file=sys.stderr)
sys.exit(1)
"""

MODEL = """\
namespace M

theorem one : True := trivial

theorem two : True := trivial
#print axioms one

end M
"""


class CheckFileTests(unittest.TestCase):
    def run_gate(self, fake_lean_source):
        tmp = Path(tempfile.mkdtemp())
        (tmp / "Model.lean").write_text(MODEL, encoding="utf-8")
        lean = tmp / "fake-lean"
        lean.write_text(fake_lean_source, encoding="utf-8")
        lean.chmod(0o755)
        if os.name == "nt":  # Windows does not start a script by its #! line
            starter = tmp / "fake-lean.cmd"
            starter.write_text(f'@"{sys.executable}" "{lean}" %*\n')
            lean = starter
        result = gate.check_file(tmp, "Model.lean", str(lean))
        # The temporary gate copy is always removed, and the source
        # is byte-identical afterwards.
        self.assertFalse((tmp / "Model_AxiomsGate.lean").exists())
        self.assertEqual((tmp / "Model.lean").read_text(encoding="utf-8"),
                         MODEL)
        return result

    def test_pass_appends_missing_prints(self):
        result = self.run_gate(FAKE_LEAN_OK)
        self.assertTrue(result["ok"])
        self.assertEqual(result["theorems"], 2)
        self.assertEqual(result["prints_appended"], 1)
        self.assertEqual(result["axiom_reports"], 2)
        self.assertFalse(result["sorryAx"])

    def test_sorryax_fails(self):
        result = self.run_gate(FAKE_LEAN_SORRY)
        self.assertFalse(result["ok"])
        self.assertTrue(result["sorryAx"])

    def test_compile_error_fails(self):
        result = self.run_gate(FAKE_LEAN_ERROR)
        self.assertFalse(result["ok"])
        self.assertEqual(result["lean_exit"], 1)


class DefaultListTests(unittest.TestCase):
    def test_default_files_exist(self):
        for rel in gate.FILES:
            self.assertTrue((ROOT / rel).is_file(),
                            f"gated file missing from tree: {rel}")


if __name__ == "__main__":
    unittest.main()
