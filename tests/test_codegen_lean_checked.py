"""Checked-u64 Lean generation: same results as the reference interpreter, and a
refinement theorem about the generated text. The tests in WithLean need Lean."""
import contextlib
import io
import random
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from compiler import interp
from compiler.codegen_lean import _LEAN_RESERVED, _lean_name, _lean_string, generate_checked_module
from compiler.errors import CompileError
from compiler.interp import CrustTrap, load_module
from prover.engine import find_lean
from prover.lean_audit import audit
from tools import checked_u64

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = (ROOT / "tests/fixtures/checked_u64.crust").read_text(encoding="utf-8")
MAX = 2 ** 64 - 1
EDGES = [0, 1, 2, 3, 5, 8, 9999, 10000, 10001, 2 ** 32 - 1, 2 ** 32, 2 ** 32 + 1,
         2 ** 63 - 1, 2 ** 63, MAX - 1, MAX]
LEAN = find_lean()

ARITHMETIC = """
fn add(a: u64, b: u64, d: u64) -> u64 { a + b }
fn sub(a: u64, b: u64, d: u64) -> u64 { a - b }
fn mul(a: u64, b: u64, d: u64) -> u64 { a * b }
fn div(a: u64, b: u64, d: u64) -> u64 { a / b }
fn rem(a: u64, b: u64, d: u64) -> u64 { a % b }
fn floor(a: u64, b: u64, d: u64) -> u64 { muldiv(a, b, d) }
fn ceil(a: u64, b: u64, d: u64) -> u64 { ceildiv(a, b, d) }
fn room(a: u64, b: u64, d: u64) -> u64 { U64_MAX - a }
fn chain(a: u64, b: u64, d: u64) -> bool { a < b / d <= a * b != d }
fn guarded(a: u64, b: u64, d: u64) -> bool { 0 < a <= U64_MAX / a }
"""


def generate(source, namespace="Crust.T"):
    return generate_checked_module(load_module(source), namespace)


def outcome(module, name, args):
    """What the interpreter does, as the Lean term it should equal."""
    try:
        value = interp.call(module, name, *args)
    except CrustTrap:
        return "none"
    return f"some {literal(value)}"


def literal(value):
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value) if isinstance(value, int) else _lean_string(value)


def run_lean(text):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "T.lean"
        path.write_text(text, encoding="utf-8")
        done = subprocess.run([LEAN, str(path)], capture_output=True, text=True,
                              encoding="utf-8", timeout=280)
    return done.returncode, done.stdout + done.stderr


def mismatches(source, cases, expected=None):
    """Evaluate the generated Lean on `cases` and return the ones that differ."""
    module = load_module(source)
    expected = expected or [outcome(module, name, args) for name, args in cases]
    lines = [generate(source)]
    size = 40
    for start in range(0, len(cases), size):
        rows = [f"({i}, Crust.T.{_lean_name(name)} {' '.join(map(literal, args))} == {want})"
                for i, ((name, args), want) in
                enumerate(zip(cases[start:start + size], expected[start:start + size]), start)]
        lines.append("#eval (([" + ",\n ".join(rows)
                     + "] : List (Nat × Bool)).filter (fun r => !r.2)).map (·.1)")
    code, log = run_lean("\n".join(lines))
    blocks = re.findall(r"^\[([\d,\s]*)\]$", log, re.M)
    if code or len(blocks) != -(-len(cases) // size):
        raise AssertionError(log[-3000:])
    return [cases[int(i)] for block in blocks for i in re.findall(r"\d+", block)]


class RandomProgram:
    """Small well-typed programs that use every translated construct."""

    def __init__(self, rng):
        self.rng, self.names = rng, 0

    def u64(self, env, depth):
        rng = self.rng
        if depth == 0 or rng.random() < 0.15:
            return rng.choice([*env, *env, "U64_MAX", str(rng.choice(EDGES)), str(rng.randrange(9))])
        a, b, c = (lambda: self.u64(env, depth - 1)), (lambda: self.u64(env, depth - 1)), \
            (lambda: self.boolean(env, depth - 1))
        kind = rng.randrange(10)
        if kind < 5:
            return f"({a()} {rng.choice('+-*/%')} {b()})"
        if kind < 7:
            return f"{rng.choice(['muldiv', 'ceildiv'])}({a()}, {b()}, {a()})"
        if kind == 7:
            return f"if {c()} {{ {a()} }} else {{ {b()} }}"
        if kind == 8:
            name = self.fresh()
            return (f"match {a()} {{ {rng.randrange(4)} => {b()}, "
                    f"{name} => {self.u64([*env, name], depth - 1)} }}")
        return f"helper({a()}, {b()})"

    def boolean(self, env, depth):
        rng = self.rng
        if depth == 0:
            return f"{rng.choice(env)} {rng.choice(['<', '=='])} {rng.choice(env)}"
        kind = rng.randrange(6)
        if kind < 3:
            ops = [rng.choice(["<", "<=", ">", ">=", "==", "!="]) for _ in range(rng.randint(1, 3))]
            return "(" + self.u64(env, depth - 1) + "".join(
                f" {op} {self.u64(env, depth - 1)}" for op in ops) + ")"
        if kind < 5:
            return (f"({self.boolean(env, depth - 1)} {rng.choice(['&&', '||'])} "
                    f"{self.boolean(env, depth - 1)})")
        return f"!({self.boolean(env, depth - 1)})"

    def fresh(self):
        self.names += 1
        return f"v{self.names}"

    def function(self, name):
        env, body = ["a", "b", "c"], []
        for _ in range(self.rng.randint(1, 3)):
            kind = self.rng.randrange(7)
            if kind == 4:
                body.append(f"if {self.boolean(env, 1)} {{ return {self.u64(env, 1)}; }} "
                            f"else if {self.boolean(env, 1)} {{ return {self.u64(env, 1)}; }};")
            elif kind == 5:
                new = self.rng.choice([self.fresh(), "a"])  # a block may shadow
                body.append(f"if {self.boolean(env, 1)} {{ let {new} = {self.u64(env, 1)}; "
                            f"if {self.boolean([*env, new], 1)} {{ return {new}; }} }};")
            elif kind == 6:
                body.append(f"match {self.u64(env, 1)} {{ 1 => trap(\"one\"), "
                            f"_ => if {self.boolean(env, 1)} {{ return {self.u64(env, 1)}; }} }};")
            elif kind == 0:
                body.append(f"if {self.boolean(env, 2)} {{ return {self.u64(env, 2)}; }};")
            elif kind == 1:
                body.append(f"assert({self.boolean(env, 1)} || {self.boolean(env, 1)});")
            else:
                new = self.fresh()
                body.append(f"let {new} = {self.u64(env, 2)};")
                env.append(new)
        body.append(self.u64(env, 3))
        return f"fn {name}(a: u64, b: u64, c: u64) -> u64 {{\n  " + "\n  ".join(body) + "\n}"


class Generation(unittest.TestCase):
    def test_the_committed_example_is_generator_output(self):
        self.assertTrue(checked_u64.LEAN.read_text(encoding="utf-8")
                        .startswith(checked_u64.generated()))

    def test_operands_run_in_order_and_once(self):
        text = generate("fn f(a: u64, b: u64) -> bool { a < a / b <= b - a }")
        self.assertEqual(text.count("U64.div a b"), 1)
        self.assertLess(text.index("U64.div a b"), text.index("U64.sub b a"))

    def test_callees_come_first(self):
        text = generate("fn f(a: u64) -> u64 { g(a) } fn g(a: u64) -> u64 { a }")
        self.assertLess(text.index("def g "), text.index("def f "))

    def test_what_cannot_be_translated_is_refused(self):
        for source, message in (
                ("fn f(a: u64) -> u64 { f(a) }", "recursive"),
                ("fn f(a: u64) -> u64 { g(a) } fn g(a: u64) -> u64 { f(a) }", "recursive"),
                ("fn f(a: u64) -> u64 { let b = if a > 1 { return 3; } else { 4 }; b }",
                 "return inside an operand"),
                ("fn f(a: u64) -> u64 { if a == 0 { return 1; } }", "if without else"),
                ("fn f(a: u64) -> u64 { if a == 0 { return true; }; 3 }", "return type bool")):
            with self.subTest(source), self.assertRaisesRegex(CompileError, message):
                generate(source)

    def test_never_typed_branch_operands_drop_unreachable_continuation(self):
        cases = (
            'fn f(a: u64) -> u64 { match (if a == 0 { trap("x") } else { trap("y") }) { x => 1 } }',
            'fn f(a: u64) -> bool { (if a == 0 { trap("x") } else { trap("y") }) == true }',
            'fn f(a: u64) -> bool { (if a == 0 { trap("x") } else { trap("y") }) == "hi" }',
            'fn g(b: bool) -> u64 { if b { 1 } else { 2 } }\n'
            'fn f(a: u64) -> u64 { g(match a { 0 => trap("x"), _ => trap("y") }) }',
            'fn f(a: u64) -> u64 { assert(if a == 0 { trap("x") } else { trap("y") }); 1 }',
            'fn f(a: u64) -> u64 { let b: bool = if a == 0 { trap("x") } else { trap("y") }; 1 }',
            'fn f(a: u64) -> bool {\n'
            '  let x = if a == 0 { trap("x") } else { trap("y") };\n'
            '  (x == "a") && (x == true)\n'
            '}',
            'fn f(a: u64) -> str {\n'
            '  if a == 0 { let x = if a == 1 { trap("a") } else { trap("b") }; x } else { "ok" }\n'
            '}',
        )
        for source in cases:
            with self.subTest(source=source):
                text = generate(source)
                self.assertNotIn("Option.bind", text)
                self.assertIn("none", text)
        # Earlier operands still run before a never-typed later operand traps.
        ordered = generate(
            'fn g(x: u64, b: bool) -> u64 { x }\n'
            'fn f(a: u64) -> u64 { g(10 / a, if a == 0 { trap("x") } else { trap("y") }) }'
        )
        self.assertIn("U64.div 10 a", ordered)
        self.assertNotIn("g t'1", ordered)

    def test_bad_namespaces_and_empty_modules_are_refused(self):
        for namespace in ("", "A..B", "A.end", "A\nB", "1A"):
            with self.subTest(namespace), self.assertRaises(ValueError):
                generate("fn f(a: u64) -> u64 { a }", namespace)
        with self.assertRaises(ValueError):
            generate("")


@unittest.skipUnless(LEAN, "needs Lean")
class WithLean(unittest.TestCase):
    def test_arithmetic_agrees_at_the_boundaries(self):
        pairs = [(a, b) for a in EDGES for b in EDGES]
        cases = [(name, (a, b, d)) for name in ("add", "sub", "mul", "div", "rem", "room")
                 for a, b in pairs for d in (1,)]
        rng = random.Random(250)
        cases += [(name, (a, b, rng.choice(EDGES))) for name in ("floor", "ceil", "chain")
                  for a, b in pairs]
        # The product is MAX * (MAX - 2) + 1: only rounding up makes the quotient too large.
        cases += [(name, (MAX - 1, MAX - 1, MAX - 2)) for name in ("floor", "ceil")]
        cases += [("guarded", (0, 1, 1)), ("guarded", (1, 1, 1)), ("guarded", (MAX, 1, 1))]
        cases += [("ceil", (MAX, 2, 2)), ("ceil", (MAX, MAX, MAX)), ("ceil", (MAX, 3, 2)),
                  ("floor", (MAX, MAX, MAX)), ("floor", (2 ** 63, 2, 1)), ("ceil", (1, 1, 0))]
        self.assertEqual(mismatches(ARITHMETIC, cases), [])

    def test_arguments_out_of_range_trap(self):
        cases = [("sub", (MAX + 1, 1, 0)), ("sub", (1, 1, MAX + 1)), ("sub", (MAX, 1, 0))]
        self.assertEqual(mismatches(ARITHMETIC, cases, ["none", "none", f"some {MAX - 1}"]), [])

    def test_control_flow_agrees(self):
        values = [0, 1, 2, 3, 4, 5, 7, 11, 100, 101, 150, 200, 201, 300, MAX]
        cases = [(name, (a,)) for name in ("later", "maxed", "ladder", "nested") for a in values]
        cases += [("early", (a, b)) for a in values for b in (0, 3, 200)]
        cases += [("at", (a, b)) for a in values for b in (0, 1, 3)]
        cases += [("pick", (a, some, text)) for a in values for some in (False, True)
                  for text in ('p"q', "é\n", "")]
        module = load_module(FIXTURE)
        seen = {outcome(module, *case) == "none" for case in cases}
        self.assertEqual(seen, {True, False})
        self.assertEqual(mismatches(FIXTURE, cases), [])

    def test_random_programs_agree(self):
        rng = random.Random(20261223)
        names = [f"f{i}" for i in range(60)]
        program = RandomProgram(rng)
        source = "fn helper(x: u64, y: u64) -> u64 { if x > y { x - y } else { y / x } }\n" \
            + "\n".join(program.function(name) for name in names)
        small = [0, 1, 2, 3, 7, 10]
        cases = [(name, tuple(rng.choice(rng.choice((small, EDGES))) for _ in range(3)))
                 for name in names for _ in range(16)]
        module = load_module(source)
        traps = sum(outcome(module, *case) == "none" for case in cases)
        self.assertTrue(len(cases) // 10 < traps < len(cases) * 9 // 10, traps)
        self.assertEqual(mismatches(source, cases), [])

    def test_never_typed_branch_operands_typecheck_and_trap(self):
        source = (
            'fn take_bool(b: bool) -> u64 { if b { 1 } else { 2 } }\n'
            'fn take_pair(x: u64, b: bool) -> u64 { x }\n'
            'fn m_bind(a: u64) -> u64 { match (if a == 0 { trap("x") } else { trap("y") }) { x => 1 } }\n'
            'fn eq_bool(a: u64) -> bool { (if a == 0 { trap("x") } else { trap("y") }) == true }\n'
            'fn eq_str(a: u64) -> bool { (if a == 0 { trap("x") } else { trap("y") }) == "hi" }\n'
            'fn call_bool(a: u64) -> u64 { take_bool(match a { 0 => trap("x"), _ => trap("y") }) }\n'
            'fn assert_never(a: u64) -> u64 { assert(if a == 0 { trap("x") } else { trap("y") }); 1 }\n'
            'fn let_bool(a: u64) -> u64 { let b: bool = if a == 0 { trap("x") } else { trap("y") }; 1 }\n'
            'fn let_poly(a: u64) -> bool {\n'
            '  let x = if a == 0 { trap("x") } else { trap("y") };\n'
            '  (x == "a") && (x == true)\n'
            '}\n'
            'fn branch_str(a: u64) -> str {\n'
            '  if a == 0 { let x = if a == 1 { trap("a") } else { trap("b") }; x } else { "ok" }\n'
            '}\n'
            'fn arg_order(a: u64) -> u64 { take_pair(10 / a, if a == 0 { trap("x") } else { trap("y") }) }\n'
            'fn short_and(a: u64) -> bool { a == 1 && (if a == 0 { trap("x") } else { trap("y") }) == true }\n'
        )
        names = ("m_bind", "eq_bool", "eq_str", "call_bool", "assert_never",
                 "let_bool", "let_poly", "branch_str", "arg_order", "short_and")
        cases = [(n, (a,)) for n in names for a in (0, 1, 2)]
        self.assertEqual(mismatches(source, cases), [])

    def test_the_comparison_can_fail(self):
        cases = [("add", (MAX, 1, 1)), ("add", (1, 1, 1)), ("sub", (0, 1, 1))]
        self.assertEqual(mismatches(ARITHMETIC, cases, ["some 0", "some 2", "some 0"]),
                         [cases[0], cases[2]])

    def test_reserved_words_cover_the_lean_token_table(self):
        code, log = run_lean(
            "import Lean\nopen Lean\n#eval show CoreM Unit from do\n"
            "  for t in (Parser.getTokenTable (← getEnv)).values do\n"
            "    if t.length > 0 && t.all fun c => c.isAlphanum || c == '_' then IO.println t\n")
        self.assertEqual(code, 0, log)
        self.assertGreater(len(log.split()), 100)
        self.assertEqual(set(log.split()) - _LEAN_RESERVED, set())

    def test_any_crust_identifier_can_be_used(self):
        words = sorted(_LEAN_RESERVED - {"U64_MAX"}) + ["é", "x²", "helper"]
        parts, usable = [], []
        for word in words:
            # As a parameter, and as a function and a parameter at once.
            source = f"fn helper(x: u64) -> u64 {{ x }}\nfn f({word}: u64) -> u64 " \
                     f"{{ let b = {word} + 1; helper({word}) + b }}"
            both = f"fn {word}(x: u64) -> u64 {{ x }}\nfn f({word}: u64) -> u64 {{ {word}({word}) }}"
            try:
                parts += [generate(source, f"T{len(parts)}"), generate(both, f"T{len(parts)}b")]
                usable.append(word)
            except CompileError:
                pass  # reserved in Crust too
        self.assertGreater(len(usable), 100)
        code, log = run_lean("\n".join(parts))
        self.assertEqual((code, log), (0, ""))

    def test_refinement_theorems_hold_for_regenerated_lean(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = checked_u64.main([])
        self.assertEqual(code, 0, out.getvalue())
        names = re.findall(r"^theorem (\w+)", checked_u64.proofs(), re.M)
        self.assertIn("can_open_refines", names)
        for name in names:
            self.assertIn(f"'Crust.CheckedMargin.{name}' ", out.getvalue())
        self.assertIn(f"PASS: {len(names)} theorems", out.getvalue())

    def test_the_proofs_reject_changed_arithmetic(self):
        source = checked_u64.SOURCE.read_text(encoding="utf-8")
        for old, new in (("ceildiv(size * price, imr_bps", "muldiv(size * price, imr_bps"),
                         ("&& notional_fits(size, price)", ""),
                         ("collateral - reserved - margin", "collateral - margin")):
            with self.subTest(old):
                self.assertIn(old, source)
                text = generate(source.replace(old, new, 1), checked_u64.NAMESPACE)
                result = audit(LEAN, text + checked_u64.proofs())
                self.assertFalse(result.accepted)
                self.assertEqual(result.reason, "lean rejected the file")


if __name__ == "__main__":
    unittest.main()
