"""Tests for the Crust compiler (compiler/): parser, type checker,
IR lowering, Python backend, CLI — with differential tests against the
reference interpreter (core.py for policies, compiler.interp for fns).
"""
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from compiler import interp
from compiler.codegen_py import generate_python
from compiler.errors import CompileError
from compiler.ir import dumps, lower_module
from compiler.parser import parse_source
from compiler.typecheck import check_module
import core as core_mod

SOURCE = (ROOT / "unlock.crust").read_text()


def load(source):
    module = parse_source(source)
    protections = check_module(module)
    return module, protections


def compile_py(source):
    module, protections = load(source)
    text = generate_python(module, protections)
    tmp = tempfile.NamedTemporaryFile("w", suffix=".py", delete=False)
    tmp.write(text)
    tmp.close()
    spec = importlib.util.spec_from_file_location("crust_gen", tmp.name)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def outcome(fn, *args):
    """('ok', value) or ('trap',) — traps compare by kind, not class,
    because the interpreter and generated code define separate
    CrustTrap classes with identical semantics."""
    try:
        return ("ok", fn(*args))
    except Exception as exc:  # noqa: BLE001 - comparing trap behavior
        if type(exc).__name__ == "CrustTrap":
            return ("trap", str(exc))
        raise


class PolicyCompileTests(unittest.TestCase):
    def test_check_and_ir(self):
        module, protections = load(SOURCE)
        ir = lower_module(module, protections)
        self.assertEqual(ir["schema"], "crust/ir/v1")
        self.assertEqual(ir["policies"][0]["name"], "unlock")
        self.assertEqual(ir["policies"][0]["amount"], {"atoms": 1000000})
        self.assertEqual(ir["policies"][0]["profile"], "solana.edgenet.fixture")

    def test_ir_determinism(self):
        module, protections = load(SOURCE)
        self.assertEqual(dumps(lower_module(module, protections)),
                         dumps(lower_module(module, protections)))

    def test_python_codegen_determinism(self):
        module, protections = load(SOURCE)
        self.assertEqual(generate_python(module, protections),
                         generate_python(module, protections))

    def test_reject(self):
        for bad in [SOURCE.replace("edgenet", "mainnet"),
                    SOURCE.replace("finalized", "confirmed"),
                    SOURCE.replace("1000000", "0"),
                    SOURCE.replace("1000000", str(2 ** 64)),
                    SOURCE.replace("bind request;", ""),
                    SOURCE.replace("unlock", "policy"),
                    SOURCE + "\nimport Unsafe",
                    SOURCE.replace("pq_signature none;", ""),
                    SOURCE.replace("encryption none;", ""),
                    SOURCE.replace("boundary public_fixture;", "")]:
            with self.subTest(source=bad), self.assertRaises(CompileError):
                load(bad)

    def test_unselectable_protections_rejected(self):
        for bad in [SOURCE.replace("pq_signature none", "pq_signature pq_required"),
                    SOURCE.replace("encryption none", "encryption aead_required"),
                    SOURCE.replace("encryption none", "encryption pq_aead_required"),
                    SOURCE.replace("boundary public_fixture", "boundary isolated")]:
            with self.subTest(source=bad), self.assertRaises(CompileError):
                load(bad)


class PolicyDifferentialTests(unittest.TestCase):
    """Compiled unlock.py vs core.evaluate: identical receipts."""

    @classmethod
    def setUpClass(cls):
        cls.gen = compile_py(SOURCE)
        cls.p, cls.t = core_mod.lower(SOURCE)
        cls.q = core_mod.Quote("request:1", "recipient:1")
        cls.e = core_mod.Evidence(cls.t, "receipt:1", cls.q.request,
                                  cls.q.recipient, "sol", cls.p.amount, "finalized")

    def _dicts(self, q, e):
        return ({"request": q.request, "recipient": q.recipient},
                {"target": e.target.value, "receipt_id": e.receipt_id,
                 "request": e.request, "recipient": e.recipient,
                 "asset": e.asset, "amount": e.amount.atoms,
                 "evidence_kind": e.evidence_kind})

    def _both(self, q, e, target=None, used=()):
        target = target or self.t
        _, expected = core_mod.evaluate(self.p, target, q, e,
                                        core_mod.State(tuple(used)))
        qd, ed = self._dicts(q, e)
        _, got = self.gen.evaluate(qd, ed, tuple(used), target.value)
        self.assertEqual(expected, got)

    def test_accept_and_replay(self):
        state, r1 = core_mod.evaluate(self.p, self.t, self.q, self.e)
        self.assertEqual(r1["verdict"], "accepted")
        self._both(self.q, self.e)
        _, r2 = core_mod.evaluate(self.p, self.t, self.q, self.e, state)
        self.assertEqual(r2["verdict"], "already_consumed")
        qd, ed = self._dicts(self.q, self.e)
        used, g1 = self.gen.evaluate(qd, ed)
        _, g2 = self.gen.evaluate(qd, ed, used)
        self.assertEqual(r2, g2)

    def test_recheck(self):
        _, r1 = core_mod.evaluate(self.p, self.t, self.q, self.e)
        qd, ed = self._dicts(self.q, self.e)
        self.assertTrue(self.gen.recheck(r1, qd, ed))
        self.assertFalse(self.gen.recheck(dict(r1, kernel_proof="accepted"), qd, ed))

    def test_mismatches(self):
        for ev in [replace(self.e, request="request:2"),
                   replace(self.e, recipient="recipient:2"),
                   replace(self.e, amount=core_mod.Amount(200)),
                   replace(self.e, evidence_kind="pending"),
                   replace(self.e, asset="eth")]:
            with self.subTest(ev=ev):
                self._both(self.q, ev)

    def test_all_targets(self):
        for target, profile in core_mod.PROFILES.items():
            ev = replace(self.e, target=target, asset=profile.asset,
                         evidence_kind=profile.evidence)
            with self.subTest(target=target):
                self._both(self.q, ev, target=target)

    def test_live_mode_both_raise(self):
        with self.assertRaises(NotImplementedError):
            core_mod.step(self.p, self.t, self.q, self.e, mode="live")
        qd, ed = self._dicts(self.q, self.e)
        with self.assertRaises(NotImplementedError):
            self.gen.evaluate(qd, ed, (), "solana.edgenet", "live")


FN_PROGRAMS = {
    "arith": ("fn f(a: u64, b: u64) -> u64 { a * 2 + b - 1 }",
              [(3, 4, 9), (0, 1, 0), (10, 5, 24)]),
    "chained": ("fn f(x: u64) -> bool { 1 <= x <= 10 }",
                [(0, False), (1, True), (10, True), (11, False)]),
    "match_lit": ('fn f(x: u64) -> str { match x { 0 => "zero", 1 => "one", _ => "many" } }',
                  [(0, "zero"), (1, "one"), (7, "many")]),
    "match_bind": ("fn f(x: u64) -> u64 { match x { 0 => 100, y => y + 1 } }",
                   [(0, 100), (4, 5)]),
    "if_chain": ('fn f(x: u64) -> str { if x < 5 { "low" } else if x < 10 { "mid" } else { "high" } }',
                 [(3, "low"), (7, "mid"), (42, "high")]),
    "lets": ("fn f(a: u64) -> u64 { let b: u64 = a + 1; let c = b * 3; c }",
             [(2, 9), (0, 3)]),
    "recurse": ("fn f(n: u64) -> u64 { if n == 0 { 1 } else { n * f(n - 1) } }",
                [(0, 1), (5, 120)]),
    "str_eq": ('fn f(s: str) -> bool { s == "sol" }',
               [("sol", True), ("eth", False)]),
    "logic": ("fn f(a: bool, b: bool) -> bool { !a || (a && b) }",
              [(True, True, True), (True, False, False), (False, False, True)]),
    "return_stmt": ("fn f(a: u64) -> u64 { if a > 3 { return 99; }; a }",
                    [(5, 99), (2, 2)]),
    "assert_ok": ("fn f(a: u64) -> u64 { assert(a > 0); a }",
                  [(3, 3)]),
}


class FnDifferentialTests(unittest.TestCase):
    def test_programs_agree(self):
        for name, (src, cases) in FN_PROGRAMS.items():
            module = interp.load_module(src)
            gen = compile_py(src)
            for case in cases:
                *args, expected = case
                with self.subTest(program=name, args=args):
                    self.assertEqual(interp.call(module, "f", *args), expected)
                    self.assertEqual(getattr(gen, "f")(*args), expected)

    def test_traps_agree(self):
        traps = [
            ("fn f(a: u64) -> u64 { a + 1 }", (2 ** 64 - 1,)),       # overflow
            ("fn f(a: u64) -> u64 { a - 1 }", (0,)),                  # underflow
            ("fn f(a: u64) -> u64 { 10 / a }", (0,)),                 # div by zero
            ("fn f(a: u64) -> u64 { assert(a > 0); a }", (0,)),       # assert
            ('fn f(a: u64) -> u64 { trap("boom") }', (1,)),           # trap()
        ]
        for src, args in traps:
            module = interp.load_module(src)
            gen = compile_py(src)
            with self.subTest(src=src):
                self.assertEqual(outcome(interp.call, module, "f", *args)[0], "trap")
                self.assertEqual(outcome(getattr(gen, "f"), *args)[0], "trap")
                self.assertEqual(outcome(interp.call, module, "f", *args),
                                 outcome(getattr(gen, "f"), *args))


class TypeErrorTests(unittest.TestCase):
    def assert_bad(self, src):
        with self.assertRaises(CompileError):
            load(src)

    def test_type_errors(self):
        self.assert_bad("fn f(a: bool) -> u64 { a + 1 }")            # bool + u64
        self.assert_bad("fn f(a: u64) -> bool { a }")                # return mismatch
        self.assert_bad("fn f(a: u64) -> u64 { b }")                 # unknown ident
        self.assert_bad("fn f(a: u64) -> u64 { g(a) }")              # unknown fn
        self.assert_bad("fn f(a: u64) -> u64 { f(a, a) }")           # arg count
        self.assert_bad("fn f(a: u64) -> u64 { 18446744073709551616 }")  # literal > u64
        self.assert_bad('fn f(s: str) -> bool { s < "x" }')          # str ordering
        self.assert_bad("fn f(a: u64) -> u64 { if a > 0 { 1 } }")    # if without else
        self.assert_bad("fn f(a: u64) -> u64 { match a { 0 => 1, 1 => 2 } }")  # non-exhaustive
        self.assert_bad("fn f(a: u64) -> u64 { let a = 1; a }")      # duplicate binding
        self.assert_bad("fn f(a: u64) -> u64 { let x: bool = a; x }")  # annotation mismatch
        self.assert_bad("fn f(a: u64) -> u64 { if a == 0 { let x: bool = 1; 2 } else { 3 } }")
        self.assert_bad("fn f(a: u64) -> u64 { if a == 0 { return true; }; 3 }")
        self.assert_bad("fn f(a: u64) -> u64 { match a { 0 => 1, 0 => 2, _ => 3 } }")  # dup pattern

    def test_error_has_position(self):
        try:
            load("fn f(a: u64) -> u64 {\n  b\n}")
        except CompileError as exc:
            self.assertEqual(exc.line, 2)
            self.assertIn("unknown identifier", exc.message)
        else:
            self.fail("expected CompileError")


class CliTests(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run([sys.executable, "-m", "compiler", *args],
                              cwd=ROOT, capture_output=True, text=True)

    def test_check_ok(self):
        r = self.run_cli("check", "unlock.crust")
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_compile_targets(self):
        with tempfile.TemporaryDirectory() as td:
            for target, name in [("ir-json", "u.json"), ("python", "u.py")]:
                out = Path(td) / name
                r = self.run_cli("compile", "unlock.crust", "--target", target,
                                 "--out", str(out))
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertTrue(out.exists())
            ir = json.loads((Path(td) / "u.json").read_text())
            self.assertEqual(ir["policies"][0]["name"], "unlock")

    def test_check_bad_file(self):
        with tempfile.TemporaryDirectory() as td:
            bad = Path(td) / "bad.crust"
            bad.write_text("policy unlock { chain solana.mainnet; }")
            r = self.run_cli("check", str(bad))
            self.assertEqual(r.returncode, 1)
            self.assertIn("error", r.stderr)


if __name__ == "__main__":
    unittest.main()
