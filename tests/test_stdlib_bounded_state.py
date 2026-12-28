"""Unit tests for stdlib/bounded_state.crust and BUILD-10 reusable starter.

Runs on Python 3.10+ stdlib only (no external packages required). Verifies
parity between `compiler.interp`, the compiled Python backend, and the
independent integer reference, plus mutation controls, unsupported-feature
probes, and deterministic `--no-proof` compilation of `quota_starter.crust`.
"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STARTER_DIR = ROOT / "examples" / "build10-reusable-starter"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(STARTER_DIR))

from compiler import interp  # noqa: E402
from compiler.codegen_py import generate_python  # noqa: E402
from compiler import ir as ir_mod  # noqa: E402
from compiler.parser import parse_source  # noqa: E402
from compiler.typecheck import check_module  # noqa: E402
import verify_starter as vs  # noqa: E402

U64_MAX = (1 << 64) - 1


class BoundedStateStdlibTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.src = (ROOT / "stdlib" / "bounded_state.crust").read_text(encoding="utf-8")
        cls.mod = parse_source(cls.src)
        cls.prot = check_module(cls.mod)
        cls.py_src = generate_python(cls.mod, cls.prot)
        cls.gen = vs.load_compiled_py(cls.py_src)

    def test_deterministic_ir_and_python_emission(self):
        mod2 = parse_source(self.src)
        prot2 = check_module(mod2)
        self.assertEqual(
            ir_mod.dumps(ir_mod.lower_module(self.mod, self.prot)),
            ir_mod.dumps(ir_mod.lower_module(mod2, prot2)),
        )
        self.assertEqual(self.py_src, generate_python(mod2, prot2))

    def test_differential_suite_zero_mismatches(self):
        summary = vs.run_differential_suite(self.mod, self.gen)
        self.assertEqual(summary["mismatches"], 0)
        self.assertGreater(summary["direct_cases_ok"], 0)
        self.assertGreater(summary["direct_cases_trap"], 0)
        self.assertEqual(summary["trajectories"], 150)

    def test_mutation_controls_all_caught(self):
        summary = vs.run_mutation_controls(self.mod)
        self.assertEqual(summary["caught"], summary["total"])
        self.assertEqual(summary["total"], 6)

    def test_unsupported_feature_probes_all_rejected(self):
        summary = vs.run_unsupported_probes()
        self.assertEqual(summary["rejected"], summary["total"])
        self.assertEqual(summary["total"], 8)

    def test_edge_cases_fail_closed(self):
        self.assertEqual(vs.eval_crust_interp(self.mod, "clamp_u64", (5, 10, 2))[0], "trap")
        self.assertEqual(vs.eval_crust_interp(self.mod, "bps_floor", (100, 10_001))[0], "trap")
        self.assertEqual(vs.eval_crust_interp(self.mod, "bps_ceil", (100, 10_001))[0], "trap")
        self.assertEqual(vs.eval_crust_interp(self.mod, "div_ceil", (U64_MAX, 2)), ("ok", 1 << 63))
        self.assertEqual(vs.eval_crust_interp(self.mod, "midpoint_u64", (U64_MAX, U64_MAX)), ("ok", U64_MAX))
        self.assertEqual(vs.eval_crust_interp(self.mod, "permits_live_execution", ("live",)), ("ok", False))

    def test_companion_program_noproof_and_expected_results(self):
        noproof = vs.run_program_noproof_check()
        idl_bytes = noproof.pop("idl_bytes")
        self.assertTrue(noproof["two_run_byte_identical"])
        self.assertEqual(vs.EXPECTED_IDL_PATH.read_bytes(), idl_bytes)
        expected = json.loads(vs.EXPECTED_RESULTS_PATH.read_text(encoding="utf-8"))
        self.assertEqual(expected["core"]["companion_program_noproof"], noproof)


if __name__ == "__main__":
    unittest.main()
