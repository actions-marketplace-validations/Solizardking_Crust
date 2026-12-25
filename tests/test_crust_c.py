"""Tests for the Crust C11 subset analyzer (crust_c/).

Covers deterministic IR, fail-closed rejection, the swap_quote
counterexample and verified fix, the capped debit and fee-split profiles, receipt tamper
detection, and the
crust/c-obligations/v1 manifest.
"""

import contextlib
import io
import json
import os
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from crust_c.canon import canonical_bytes
from crust_c.errors import CError
from crust_c.frontend import lower_text
from crust_c.prove import find_lean, prove_file
from crust_c.replay import find_gcc
from crust_c.semantics import evaluate
from crust_c.verify import verify_receipt
from crustcli.main import main

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "fixtures" / "crust-c" / "swap_quote"
BUGGY = FIXTURE / "swap_quote_buggy.c"
FIXED = FIXTURE / "swap_quote_fixed.c"
SPEC = FIXTURE / "spec.json"
DEBIT = ROOT / "fixtures" / "crust-c" / "capped_debit"
FEE = ROOT / "fixtures" / "crust-c" / "fee_split"

WITNESS = {
    "amount_in": 10000000000,  # pragma: allowlist secret
    "reserve_in": 1000000000,  # pragma: allowlist secret
    "reserve_out": 10000000000,  # pragma: allowlist secret
}


def run_cli(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main(argv)
    return code, out.getvalue(), err.getvalue()


class FrontendTests(unittest.TestCase):
    def test_ir_is_deterministic(self):
        text = BUGGY.read_text(encoding="utf-8")
        first = lower_text(text)
        second = lower_text(text)
        self.assertEqual(first, second)
        self.assertEqual(first["schema"], "crust/c-ir/v1")
        body = {k: v for k, v in first.items() if k != "ir_sha256"}
        import hashlib
        digest = hashlib.sha256(canonical_bytes(body)).hexdigest()
        self.assertEqual(first["ir_sha256"], digest)
        self.assertEqual(len(first["source_sha256"]), 64)

    def test_witness_interpreter_values(self):
        buggy = evaluate(lower_text(BUGGY.read_text()), "swap_quote", WITNESS)
        fixed = evaluate(lower_text(FIXED.read_text()), "swap_quote", WITNESS)
        self.assertEqual(buggy, 680608899)
        self.assertEqual(fixed, 9088422971)

    def test_bounded_for_and_const_buffer(self):
        src = """
#include <stdint.h>
static const uint64_t TAPS[4] = {1, 2, 3, 4};
uint64_t tap_sum(void) {
  uint64_t acc = 0;
  for (uint64_t i = 0; i < 4; i++) {
    acc = acc + TAPS[i];
  }
  return acc;
}
"""
        ir = lower_text(src)
        self.assertEqual(evaluate(ir, "tap_sum", {}), 10)
        self.assertEqual(lower_text(src)["ir_sha256"], ir["ir_sha256"])

    def _reject(self, src, needle):
        with self.assertRaises(CError) as caught:
            lower_text(src)
        self.assertIn(needle, str(caught.exception))
        self.assertRegex(str(caught.exception), r"^\d+:\d+:")

    def test_rejects_heap(self):
        self._reject("uint64_t f(uint64_t x) { return malloc(x); }\n", "heap")

    def test_rejects_macro(self):
        self._reject("#define X 1\nuint64_t f(uint64_t x) { return x; }\n", "preprocessor")

    def test_rejects_float(self):
        self._reject("float f(void) { return 0; }\n", "floating-point")

    def test_rejects_recursion(self):
        self._reject("uint64_t f(uint64_t x) { return f(x); }\n", "recursion")

    def test_rejects_varargs(self):
        self._reject("uint64_t f(uint64_t x, ...) { return x; }\n", "varargs")

    def test_rejects_function_pointer(self):
        self._reject(
            "uint64_t f(uint64_t (*p)(uint64_t)) { return 0; }\n",
            "function pointers")

    def _literal_fn(self, literal):
        return (
            "uint64_t f(void) { return " + literal + "; }\n"
        )

    def _literal_value(self, literal):
        ir = lower_text(self._literal_fn(literal))
        return evaluate(ir, "f", {})

    def test_rejects_octal_literals(self):
        for literal in ("010", "00", "07", "010ULL", "08", "09", "077"):
            with self.subTest(literal=literal):
                self._reject(self._literal_fn(literal), "octal literal")

    def test_rejects_binary_literals(self):
        for literal in ("0b10", "0B10", "0b10ULL"):
            with self.subTest(literal=literal):
                self._reject(self._literal_fn(literal), "binary literal")

    def test_accepts_zero_and_hex_literals(self):
        cases = {
            "0": 0,
            "0U": 0,
            "0ULL": 0,
            "0x10": 16,
            "0X10ULL": 16,
            "10": 10,
        }
        for literal, value in cases.items():
            with self.subTest(literal=literal):
                self.assertEqual(self._literal_value(literal), value)

    @unittest.skipUnless(find_gcc(), "gcc required")
    def test_integer_literals_match_gcc(self):
        import subprocess
        accepted = ("0", "0U", "0ULL", "0x10", "0X10ULL", "10", "16")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for literal in accepted:
                src = root / "lit.c"
                src.write_text(
                    "#include <stdint.h>\n"
                    "#include <stdio.h>\n"
                    "uint64_t f(void) { return " + literal + "; }\n"
                    "int main(void) { printf(\"%llu\\n\", "
                    "(unsigned long long)f()); return 0; }\n",
                    encoding="utf-8")
                exe = root / "lit"
                built = subprocess.run(
                    ["gcc", "-std=c11", "-O0", "-o", str(exe), str(src)],
                    capture_output=True, text=True)
                self.assertEqual(built.returncode, 0, built.stderr)
                ran = subprocess.run([str(exe)], capture_output=True, text=True)
                self.assertEqual(ran.returncode, 0, ran.stderr)
                gcc_value = int(ran.stdout.strip())
                self.assertEqual(self._literal_value(literal), gcc_value)

            octal = root / "octal.c"
            octal.write_text(
                "#include <stdint.h>\n"
                "#include <stdio.h>\n"
                "uint64_t f(void) { return 010; }\n"
                "int main(void) { printf(\"%llu\\n\", "
                "(unsigned long long)f()); return 0; }\n",
                encoding="utf-8")
            exe = root / "octal"
            built = subprocess.run(
                ["gcc", "-std=c11", "-O0", "-o", str(exe), str(octal)],
                capture_output=True, text=True)
            self.assertEqual(built.returncode, 0, built.stderr)
            ran = subprocess.run([str(exe)], capture_output=True, text=True)
            self.assertEqual(int(ran.stdout.strip()), 8)
            self._reject(self._literal_fn("010"), "octal literal")

    def test_check_c_cli_accepts_the_fixtures(self):
        for path in (BUGGY, FIXED):
            code, out, err = run_cli(["check-c", str(path), "--spec", str(SPEC), "--json"])
            self.assertEqual(code, 0, err)
            report = json.loads(out)
            self.assertEqual(report["functions"], ["swap_quote"])
            self.assertEqual(report["ir_sha256"], lower_text(path.read_text())["ir_sha256"])
        code, out, err = run_cli(["check-c", str(FIXED)])
        self.assertEqual(code, 0, err)
        self.assertIn("swap_quote(", out)

    def test_empty_and_missing_sources_do_not_crash(self):
        with tempfile.TemporaryDirectory() as tmp:
            empty = Path(tmp) / "empty.c"
            empty.write_text("", encoding="utf-8")
            for argv in (["check-c", str(empty)],
                         ["prove-c", str(empty), "--spec", str(SPEC), "--out", str(Path(tmp) / "r")]):
                self.assertEqual(run_cli(argv)[0], 2, argv)
            self.assertEqual(run_cli(["check-c", str(Path(tmp) / "none.c")])[0], 3)

    def test_check_c_cli_rejects_unsupported(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.c"
            path.write_text("#define X 1\nuint64_t f(uint64_t x) { return x; }\n")
            code, _, err = run_cli(["check-c", str(path)])
            self.assertEqual(code, 2)
            self.assertIn("preprocessor", err)
            self.assertIn(":1:", err)


@unittest.skipUnless(find_gcc(), "gcc required")
class DifferentialTests(unittest.TestCase):
    def test_runner_is_deterministic_and_passes(self):
        from crust_c.differential import run
        first = run(seed=7, functions=400, undefined_sample=20)
        self.assertTrue(first["result"]["passed"], first["result"]["failures"])
        self.assertEqual(first, run(seed=7, functions=400, undefined_sample=20))
        self.assertGreater(first["result"]["defined"]["cases"], 1000)

    def test_runner_fails_on_wrong_arithmetic(self):
        from unittest import mock

        from crust_c import differential, semantics
        original = semantics.Interpreter._binop

        def off_by_one(self, fn, expr, env, depth):
            value = original(self, fn, expr, env, depth)
            return value + 1 if expr["op"] == "mul" and value < 100 else value

        with mock.patch.object(semantics.Interpreter, "_binop", off_by_one):
            result = differential.run(seed=7, functions=200, undefined_sample=0)["result"]
        self.assertFalse(result["passed"])
        self.assertIn("source", result["failures"][0])
        # The planted bug adds one to small products, so nothing but a product should be left.
        self.assertEqual(result["failures"][0]["smallest"],
                         {"source": "uint64_t f(void) { return 0 * 0; }", "args": {},
                          "interpreter": 1, "failure": "value"})

    def test_shrinking_finds_the_edge_of_a_planted_bug(self):
        from unittest import mock

        from crust_c import differential, semantics
        original = semantics.Interpreter._binop

        def wrong_when_large(self, fn, expr, env, depth):
            value = original(self, fn, expr, env, depth)
            return value ^ 1 if expr["op"] == "xor" and value > 777777 else value

        failure = {"build": "O2", "args": {"a": 9, "b": 1 << 40, "c": 5},
                   "source": "uint64_t f(uint8_t a, uint64_t b, uint32_t c) "
                             "{ if ((a > 3)) { return ((b + 1) ^ (c * 2)); } return c; }"}
        gcc = find_gcc()
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(semantics.Interpreter, "_binop", wrong_when_large):
                small = differential._shrink_failure(gcc, Path(tmp), failure)
                again = differential._shrink_failure(gcc, Path(tmp), failure)
            healthy = differential._shrink_failure(gcc, Path(tmp), failure)
        self.assertEqual(small, again)
        self.assertEqual(small["interpreter"], 777778 ^ 1)  # the first value the bug touches
        self.assertIn("^", small["source"])
        self.assertLess(len(small["source"]), 50)
        self.assertIsNone(healthy)                  # nothing to shrink without the bug

    def test_shrinking_keeps_the_same_sanitizer_error(self):
        from unittest import mock

        from crust_c import differential, semantics

        # An interpreter that calls signed overflow defined: UBSan then stops the kernel.
        failure = {"build": "ubsan", "args": {"a": 2147483000, "b": 5000, "c": 0},
                   "source": "int64_t f(int32_t a, int32_t b, int32_t c) { return ((a + b) / (c + 1)); }"}
        with mock.patch.object(semantics, "evaluate", lambda ir, name, args: 0), \
                tempfile.TemporaryDirectory() as tmp:
            small = differential._shrink_failure(find_gcc(), Path(tmp), failure)
        self.assertIn("signed integer overflow", small["failure"])
        self.assertNotIn("/", small["source"])


class ShrinkTests(unittest.TestCase):
    CASE = ("uint64_t f(uint8_t a, uint64_t b, uint32_t c) { uint64_t t = (a + b); return (t * c); }",
            {"a": 200, "b": 1 << 63, "c": 7})

    def test_round_trip(self):
        from crust_c import shrink
        for source, args in (self.CASE, ("uint64_t f(void) { return 0; }", {})):
            self.assertEqual(shrink.render(shrink.parse(source, args)), (source, args))

    def test_every_candidate_is_simpler(self):
        from crust_c import shrink
        case = shrink.parse(*self.CASE)
        found = shrink.candidates(case)
        self.assertTrue(found)
        self.assertTrue(all(shrink._rank(c) < shrink._rank(case) for c in found))
        self.assertEqual(found, shrink.candidates(case))

    def test_unusable_candidates_are_never_tried(self):
        from crust_c import shrink
        case = shrink.parse(*self.CASE)
        usable = lambda c: "t" in c[2]
        tried = []

        def failing(cases):
            tried.extend(cases)
            return [True] * len(cases)

        small = shrink.shrink(case, usable, failing)
        self.assertTrue(all(map(usable, tried)))
        self.assertLess(shrink._rank(small), shrink._rank(case))
        self.assertIsNone(shrink.shrink(case, usable, lambda cases: [False] * len(cases)))


@unittest.skipUnless(find_gcc(), "gcc required")
class CornerLatticeTests(unittest.TestCase):
    def test_corner_lattice_passes_and_is_deterministic(self):
        from crust_c.corner_lattice import run
        first = run()
        self.assertEqual(first, run())
        result = first["result"]
        self.assertTrue(result["passed"], result["failures"])
        self.assertEqual(result["small_domain_sweep"],
                         {"cases": 65536, "disagreements": 0})
        for profile in ("capped_debit", "constant_product_quote"):
            self.assertTrue(all(count == 0 for count in
                                result[profile]["disagreements"].values()), profile)
        quote = result["constant_product_quote"]
        self.assertEqual(quote["cases"],
                         quote["in_domain_cases"] + sum(quote["excluded"].values()))
        self.assertGreater(quote["product_at_or_past_2_64"], 0)
        self.assertGreater(quote["sum_at_or_past_2_64"], 0)
        for name, count in result["controls_caught"].items():
            if not name.endswith("_undefined"):
                self.assertGreater(count, 0, name)

    def test_lattice_crosses_each_wrap_point_exactly(self):
        from crust_c import corner_lattice as lattice
        quote = lattice.quote_cases()
        in_domain = [case for case in quote
                     if lattice._quote_exclusion(case[0], case[1]) is None]
        self.assertTrue(any(amount * 3 == (1 << 64) - 1 for amount, _, _ in quote))
        self.assertTrue(any(amount * 3 == (1 << 64) + 2 for amount, _, _ in quote))
        self.assertTrue(any(lattice._net(a) * rout == 1 << 64
                            for a, _, rout in in_domain))
        for delta in (-1, 0, 1):
            self.assertTrue(any(rin + lattice._net(a) == (1 << 64) + delta
                                for a, rin, _ in in_domain), delta)
        debit = lattice.debit_cases()
        self.assertTrue(any(balance == amount == (1 << 64) - 1
                            for balance, amount in debit))
        self.assertTrue(any(amount == balance + 1 for balance, amount in debit))


@unittest.skipUnless(find_lean() and find_gcc(), "lean and gcc required")
class ProveTests(unittest.TestCase):
    def test_buggy_witness_replay_and_lean_refutation(self):
        result = prove_file(BUGGY, SPEC)
        receipt = result["receipt"]
        self.assertEqual(receipt["schema"], "crust/c-verification-receipt/v1")
        self.assertEqual(receipt["verdict"], "refuted")
        self.assertFalse(receipt["summary"]["verified"])
        witness = receipt["witnesses"][0]
        self.assertEqual(witness["c_output"], 680608899)
        self.assertEqual(witness["spec_output"], 9088422971)
        self.assertEqual(witness["ubsan_exit_code"], 0)
        self.assertTrue(witness["ubsan_silent"])
        obligation = receipt["obligations"][0]
        self.assertEqual(obligation["verdict"], "refuted")
        self.assertEqual(obligation["theorem"], "swap_quote_counterexample")
        self.assertEqual(obligation["axioms"], [])
        self.assertNotIn("sorry", receipt["lean_artifact"])
        self.assertIn("swap_quote_counterexample", receipt["lean_artifact"])

    def test_fixed_proof_axioms_and_verify(self):
        result = prove_file(FIXED, SPEC)
        receipt = result["receipt"]
        self.assertEqual(receipt["verdict"], "verified")
        self.assertEqual(receipt["summary"]["proved"], 3)
        names = [o["name"] for o in receipt["obligations"]]
        self.assertEqual(names, ["division_defined", "matches_spec", "safe_region_equiv"])
        allowed = {"propext", "Classical.choice", "Quot.sound"}
        for obligation in receipt["obligations"]:
            self.assertEqual(obligation["verdict"], "proved")
            self.assertTrue(set(obligation["axioms"]) <= allowed)
            self.assertFalse(obligation["sorry"])
        self.assertNotIn("sorryAx", receipt["lean_artifact"])
        witness = receipt["witnesses"][0]
        self.assertEqual(witness["c_output"], 9088422971)
        self.assertEqual(witness["spec_output"], 9088422971)
        code, messages = verify_receipt(receipt)
        self.assertEqual(code, 0, messages)

    def test_verify_c_tamper_detection(self):
        receipt = prove_file(FIXED, SPEC)["receipt"]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "receipt.json"
            path.write_text(json.dumps(receipt), encoding="utf-8")
            code, out, _ = run_cli(["verify-c", str(path)])
            self.assertEqual(code, 0, out)
            receipt["source_sha256"] = "0" * 64
            path.write_text(json.dumps(receipt), encoding="utf-8")
            code, _, _ = run_cli(["verify-c", str(path)])
            self.assertEqual(code, 2)
            receipt["source_sha256"] = prove_file(FIXED, SPEC)["receipt"]["source_sha256"]
            receipt["obligations"][1]["verdict"] = "refuted"
            path.write_text(json.dumps(receipt), encoding="utf-8")
            code, _, _ = run_cli(["verify-c", str(path)])
            self.assertEqual(code, 2)

    def test_obligations_manifest_schema(self):
        with tempfile.TemporaryDirectory() as tmp:
            receipt_path = Path(tmp) / "receipt.json"
            manifest_path = Path(tmp) / "obligations.json"
            code, out, err = run_cli([
                "prove-c", str(FIXED), "--spec", str(SPEC),
                "--out", str(receipt_path),
                "--obligations-out", str(manifest_path),
            ])
            self.assertEqual(code, 0, out + err)
            manifest = json.loads(manifest_path.read_text())
            self.assertEqual(manifest["schema"], "crust/c-obligations/v1")
            self.assertEqual(len(manifest["source_sha256"]), 64)
            self.assertEqual(len(manifest["ir_sha256"]), 64)
            self.assertTrue(manifest["lean_context"].startswith("import Std.Tactic"))
            self.assertEqual(len(manifest["obligations"]), 3)
            for item in manifest["obligations"]:
                for key in ("lean_context", "statement", "statement_sha256",
                            "source_sha256", "ir_sha256"):
                    self.assertIn(key, item)
                self.assertEqual(item["source_sha256"], manifest["source_sha256"])
                self.assertEqual(item["ir_sha256"], manifest["ir_sha256"])
                self.assertTrue(item["statement"].startswith("(") or item["statement"].startswith(":"))
            receipt = json.loads(receipt_path.read_text())
            self.assertEqual(receipt["schema"], "crust/c-verification-receipt/v1")

    def test_prove_c_buggy_cli_is_not_verified(self):
        code, out, _ = run_cli([
            "prove-c", str(BUGGY), "--spec", str(SPEC),
        ])
        self.assertEqual(code, 3)
        self.assertIn("NOT VERIFIED", out)
        self.assertIn("680608899", out)
        self.assertIn("9088422971", out)
        self.assertNotIn("VERIFIED: ", out.replace("NOT VERIFIED", ""))


DEBIT_BODY = "uint64_t capped_debit(uint64_t balance, uint64_t amount) { %s }"
GUARD = "if (amount > balance) { return balance; } return balance - amount;"


def _profile(body, change=None, source=None):
    """The profile chosen for a debit body, with an optional edit to the spec."""
    from crust_c import profiles
    from crust_c.spec import spec_from_object
    spec = json.loads((DEBIT / "spec.json").read_text())
    if change:
        change(spec)
    text = "#include <stdint.h>\n" + (source or DEBIT_BODY % body)
    return profiles.match(lower_text(text), spec_from_object(spec))


class DebitProfileTests(unittest.TestCase):
    def test_accepts_only_the_exact_shape(self):
        self.assertFalse(_profile(GUARD)["refutes"])
        self.assertFalse(_profile("if (balance < amount) { return balance; } return balance - amount;")["refutes"])
        self.assertTrue(_profile("return balance - amount;")["refutes"])
        self.assertTrue(_profile("if (amount >= balance) { return balance; } return balance - amount;")["refutes"])
        for body in (
            "if (amount > balance) { return 0u; } return balance - amount;",
            "if (amount > balance) { return amount; } return balance - amount;",
            "if (amount > balance) { return balance; } return amount - balance;",
            "if (amount > balance) { return balance; } return balance + amount;",
            "if (amount < balance) { return balance; } return balance - amount;",
            "if (amount == balance) { return balance; } return balance - amount;",
            "if (amount > balance) { return balance; } else { return balance - amount; }",
            "if (amount > balance) { return balance; } return balance - amount - 1u;",
            "if (amount > 100u) { return balance; } return balance - amount;",
            "if (amount > balance) { return balance; } if (amount > 9u) { return balance; } return balance - amount;",
            "uint64_t left = balance - amount; if (amount > balance) { return balance; } return left;",
        ):
            with self.subTest(body=body):
                self.assertIsNone(_profile(body))
        for source in (
            (DEBIT_BODY % GUARD).replace("uint64_t", "uint32_t"),
            (DEBIT_BODY % GUARD).replace("uint64_t", "int64_t"),
            "uint64_t capped_debit(uint64_t amount, uint64_t balance) { %s }" % GUARD,
            "uint64_t capped_debit(uint64_t balance, uint64_t amount, uint64_t cap) { %s }" % GUARD,
        ):
            with self.subTest(source=source):
                self.assertIsNone(_profile(None, source=source))

    def test_accepts_only_the_exact_spec(self):
        def put(key, value):
            return lambda spec: spec.__setitem__(key, value)
        for change in (
            lambda spec: spec.pop("refusal"),
            put("refusal", {"when": "amount >= balance", "result": "balance"}),
            put("refusal", {"when": "amount > balance", "result": "0"}),
            put("result", "balance - amount - 1"),
            put("preconditions", ["amount <= balance"]),
            put("safe_region", ["amount <= balance"]),
        ):
            self.assertIsNone(_profile(GUARD, change))
        for bad in ("amount > balance", {"when": "amount > balance"}, {"when": "amount", "result": "balance"},
                    {"when": "amount > balance", "result": "balance", "lean": "by trivial"}):
            with self.assertRaises(CError):
                _profile(GUARD, put("refusal", bad))

    def test_quote_profile_ignores_no_refusal_rule(self):
        """A refusal the quote theorem does not mention must not be accepted."""
        from crust_c import profiles
        from crust_c.spec import load_spec
        ir, spec = lower_text(FIXED.read_text()), load_spec(SPEC)
        self.assertEqual(profiles.match(ir, spec)["name"], "constant-product-quote")
        spec["refusal_asts"] = (("cmp", ">", ("id", "amount_in"), ("num", 1)), ("num", 0))
        self.assertIsNone(profiles.match(ir, spec))

    def test_check_c_reports_when_no_profile_applies(self):
        code, out, _ = run_cli(["check-c", str(DEBIT / "capped_debit.c"), "--spec", str(DEBIT / "spec.json")])
        self.assertEqual(code, 0)
        self.assertIn("success_debits, refusal_unchanged, matches_spec", out)
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "other.c"
            source.write_text("#include <stdint.h>\n" + DEBIT_BODY % "return balance;")
            code, out, _ = run_cli(["check-c", str(source), "--spec", str(DEBIT / "spec.json")])
        self.assertEqual(code, 0)
        self.assertIn("outside every proof profile", out)


@unittest.skipUnless(find_lean() and find_gcc(), "lean and gcc required")
class DebitProofTests(unittest.TestCase):
    def test_proves_the_debit_and_replays_the_boundaries(self):
        receipt = prove_file(DEBIT / "capped_debit.c", DEBIT / "spec.json")["receipt"]
        self.assertEqual(receipt["verdict"], "verified")
        self.assertEqual([(o["name"], o["verdict"]) for o in receipt["obligations"]],
                         [("success_debits", "proved"), ("refusal_unchanged", "proved"), ("matches_spec", "proved")])
        got = [(*w["inputs"].values(), w["c_output"], w["spec_output"]) for w in receipt["witnesses"][:3]]
        self.assertEqual(got, [(1000, 0, 1000, 1000), (1000, 1000, 0, 0), (1000, 1001, 1000, 1000)])
        self.assertEqual(verify_receipt(receipt)[0], 0)

        for change in (
            lambda r: r["roles"].update(balance="amount", amount="balance"),
            lambda r: r.pop("profile"),
            lambda r: r["spec"]["refusal"].update(result="0"),
            lambda r: r["spec"].pop("refusal"),
            lambda r: r["obligations"][1].update(statement=": True"),
            lambda r: r["obligations"].pop(),
            lambda r: r["witnesses"].pop(),
        ):
            edited = json.loads(json.dumps(receipt))
            change(edited)
            self.assertNotEqual(verify_receipt(edited)[0], 0)

    def test_refutes_the_two_wrong_versions(self):
        for name, inputs, c_out, want in (
            ("unguarded", {"balance": 1000, "amount": 1001}, 2**64 - 1, 1000),
            ("refuses_exact", {"balance": 1000, "amount": 1000}, 1000, 0),
        ):
            receipt = prove_file(DEBIT / f"capped_debit_{name}.c", DEBIT / "spec.json")["receipt"]
            self.assertEqual((receipt["verdict"], receipt["summary"]["proved"]), ("refuted", 0))
            witness = receipt["obligations"][0]["witness"]
            self.assertEqual((witness["inputs"], witness["c_output"], witness["spec_output"]), (inputs, c_out, want))
            self.assertTrue(witness["ubsan_silent"])

    def test_parameter_names_never_reach_lean(self):
        rename = lambda s: s.replace("balance", "theorem").replace("amount", "wrapSub")
        with tempfile.TemporaryDirectory() as tmp:
            source, spec = Path(tmp) / "a.c", Path(tmp) / "a.json"
            source.write_text(rename((DEBIT / "capped_debit.c").read_text()))
            spec.write_text(rename((DEBIT / "spec.json").read_text()))
            receipt = prove_file(source, spec)["receipt"]
        self.assertEqual(receipt["verdict"], "verified")
        self.assertEqual(receipt["roles"], {"balance": "theorem", "amount": "wrapSub"})

    def test_missing_boundary_or_broken_proof_makes_no_claim(self):
        from unittest import mock
        from crust_c import debit
        with tempfile.TemporaryDirectory() as tmp:
            out, short = Path(tmp) / "receipt.json", Path(tmp) / "short.json"
            spec = json.loads((DEBIT / "spec.json").read_text())
            spec["witnesses"].pop(2)
            short.write_text(json.dumps(spec))
            argv = ["prove-c", str(DEBIT / "capped_debit.c"), "--out", str(out), "--spec"]
            code, text, err = run_cli([*argv, str(short)])
            self.assertEqual((code, text, out.exists()), (2, "", False))
            self.assertIn("one above the balance", err)
            good = debit._proofs()
            for broken in (good.replace("theorem debit_refusal", "theorem renamed"),
                           good.replace("exact Nat.sub_add_cancel h", "rfl"),
                           good.replace("exact Nat.sub_add_cancel h", "sorry")):
                self.assertNotEqual(broken, good)
                with mock.patch.object(debit, "_proofs", lambda: broken):
                    code, text, err = run_cli([*argv, str(DEBIT / "spec.json")])
                self.assertEqual((code, text, out.exists()), (2, "", False), err)


MAX = 2**64 - 1


def _fee(edit=None, change=None, name="fee_split"):
    """The profile chosen for a fee-split fixture after an edit to its text or its spec."""
    from crust_c import profiles
    from crust_c.spec import spec_from_object
    spec, text = json.loads((FEE / "spec.json").read_text()), (FEE / f"{name}.c").read_text()
    if change:
        change(spec)
    if edit:
        assert text.count(edit[0]), edit
        text = text.replace(*edit)
    return profiles.match(lower_text(text), spec_from_object(spec))


class FeeProfileTests(unittest.TestCase):
    def test_accepts_the_two_known_forms(self):
        good, broken = _fee(), _fee(name="fee_split_floors_both")
        self.assertEqual((good["name"], good["refutes"]), ("saturating-fee-split", False))
        self.assertEqual((broken["name"], broken["refutes"]), ("saturating-fee-split", True))
        # Same lowered arithmetic: other local names, and a cast C would insert anyway.
        self.assertFalse(_fee(("share", "part"))["refutes"])
        self.assertFalse(_fee(("* bps", "* (unsigned __int128)bps"))["refutes"])

    def test_refuses_every_near_miss(self):
        for edit in (
            ("bps > 10000u", "bps >= 10000u"),                              # equivalent, but not the proved text
            ("bps > 10000u", "bps < 10000u"),
            ("bps > 10000u", "bps > 9999u"),
            ("bps > 10000u", "bps > 10001u"),
            ("bps > 10000u", "amount > 10000u"),
            ("    if (bps > 10000u) {\n        return (unsigned __int128)amount << 64;\n    }\n", ""),
            ("return (unsigned __int128)amount << 64;", "return amount;"),
            ("return (unsigned __int128)amount << 64;", "return (unsigned __int128)bps << 64;"),
            ("return (unsigned __int128)amount << 64;\n    }", "return (unsigned __int128)amount << 64;\n    } else { return amount; }"),
            ("(unsigned __int128)amount * bps", "amount * bps"),            # the product wraps
            ("(unsigned __int128)amount * bps", "(unsigned __int128)(amount * bps)"),
            ("(unsigned __int128)amount * bps", "(unsigned __int128)amount + bps"),
            ("(unsigned __int128)amount * bps", "(unsigned __int128)bps * amount"),
            ("bps / 10000u", "bps / 1000u"),
            ("bps / 10000u", "bps % 10000u"),
            ("bps / 10000u", "(bps / 10000u)"),
            ("amount - share", "share - amount"),
            ("amount - share", "amount - bps"),
            ("amount - share", "amount - share - 1u"),
            ("amount - share", "amount"),
            ("<< 64) | rest", "<< 63) | rest"),
            ("<< 64) | rest", "<< 64) ^ rest"),
            ("<< 64) | rest", "<< 64) | share"),
            ("<< 64) | rest", ") | rest"),
            ("    uint64_t rest", "    share = share + 1u;\n    uint64_t rest"),
            ("    return ((unsigned __int128)share", "    if (rest > 9u) { return 0u; }\n    return ((unsigned __int128)share"),
            ("uint64_t share", "uint32_t share"),
            ("uint64_t rest", "unsigned __int128 rest"),
            ("unsigned __int128 fee_split", "uint64_t fee_split"),
            ("uint64_t amount, uint64_t bps", "uint64_t bps, uint64_t amount"),
            ("uint64_t amount, uint64_t bps", "uint32_t amount, uint64_t bps"),
            ("uint64_t amount, uint64_t bps", "uint64_t amount, uint32_t bps"),
            ("uint64_t amount, uint64_t bps", "uint64_t amount, uint64_t bps, uint64_t cap"),
        ):
            with self.subTest(edit=edit):
                self.assertIsNone(_fee(edit))
        for edit in (("10000u - bps", "9999u - bps"), ("10000u - bps", "bps - 10000u"),
                     ("(10000u - bps) / 10000u", "(10000u - bps) / 1000u"), ("rest = (uint64_t)", "rest = amount - (uint64_t)")):
            with self.subTest(edit=edit):
                self.assertIsNone(_fee(edit, name="fee_split_floors_both"))

    def test_accepts_only_the_exact_spec(self):
        def put(key, value):
            return lambda spec: spec.__setitem__(key, value)
        for change in (
            lambda spec: spec.pop("refusal"),
            put("refusal", {"when": "bps >= 10000", "result": "amount * 2^64"}),
            put("refusal", {"when": "bps > 10000", "result": "amount"}),
            put("result", "amount * bps / 10000 * 2^64"),
            put("result", "amount * bps / 10000 * 2^63 + (amount - amount * bps / 10000)"),
            put("result", "amount * bps / 10000 * 2^64 + (amount - amount * bps / 10000 - 1)"),
            put("preconditions", ["bps <= 10000"]),
            put("safe_region", ["amount * bps < 2^64"]),
        ):
            self.assertIsNone(_fee(change=change))

    def test_model_matches_unbounded_integers_at_the_edges(self):
        good, broken = (lower_text((FEE / f"{n}.c").read_text()) for n in ("fee_split", "fee_split_floors_both"))
        for amount in (0, 1, 9999, 10000, 10001, 2**63, MAX - 1, MAX):
            for bps in (0, 1, 9999, 10000, 10001, 2**63, MAX):
                share = min(amount, amount * bps // 10000)
                args = {"amount": amount, "bps": bps}
                self.assertEqual(divmod(evaluate(good, "fee_split", args), 2**64), (share, amount - share), args)
                lost = int(bps < 10000 and amount * bps % 10000 != 0)
                self.assertEqual(divmod(evaluate(broken, "fee_split", args), 2**64), (share, amount - share - lost), args)

    @unittest.skipUnless(find_gcc(), "gcc required")
    def test_compiled_c_matches_unbounded_integers(self):
        import importlib.util
        found = importlib.util.spec_from_file_location("fee_split_differential", FEE / "differential.py")
        runner = importlib.util.module_from_spec(found)
        found.loader.exec_module(runner)
        first = runner.run()
        self.assertTrue(first["result"]["passed"], first)
        self.assertEqual(set(first["result"]["disagreements"]), {"interpreter", "O0", "O2", "O0+ubsan"})
        self.assertGreater(first["result"]["product_at_or_past_2_64"], 0)
        self.assertEqual(first, runner.run())


@unittest.skipUnless(find_lean() and find_gcc(), "lean and gcc required")
class FeeProofTests(unittest.TestCase):
    def _rejects(self, receipt, changes):
        from unittest import mock
        from crust_c import verify
        prove, done = verify.prove_text, {}

        def once(text, spec, path, environ, on_replay):       # prove each source and spec once
            key = canonical_bytes([text, spec])
            if key not in done:
                done[key] = prove(text, spec, path, environ)
            on_replay(done[key]["receipt"]["witnesses"])
            return done[key]

        with mock.patch.object(verify, "prove_text", once):
            self.assertFalse(verify.check_receipt(receipt)["rejected"])
            for number, change in enumerate(changes):
                edited = json.loads(json.dumps(receipt))
                change(edited)
                with self.subTest(change=number):
                    self.assertNotEqual(edited, receipt)
                    self.assertTrue(verify.check_receipt(edited)["rejected"])

    def test_proves_the_split_and_rejects_edited_receipts(self):
        receipt = prove_file(FEE / "fee_split.c", FEE / "spec.json")["receipt"]
        self.assertEqual(receipt["verdict"], "verified")
        self.assertEqual([(o["name"], o["verdict"]) for o in receipt["obligations"]],
                         [(name, "proved") for name in ("product_fits", "share_capped", "exact_sum", "matches_spec")])
        got = {tuple(w["inputs"].values()): divmod(w["c_output"], 2**64) for w in receipt["witnesses"]}
        for amount, bps, share in ((1000, 0, 0), (1, 5000, 0), (1001, 2500, 250), (1000, 10000, 1000), (1000, 10001, 1000),
                                   (0, 2500, 0), (MAX, 1, MAX // 10000), (MAX, 10000, MAX), (MAX, MAX, MAX)):
            self.assertEqual(got[amount, bps], (share, amount - share))
        self.assertTrue(all(w["matches_spec"] and w["ubsan_silent"] for w in receipt["witnesses"]))
        self.assertEqual(verify_receipt(receipt)[0], 0)
        broken = (FEE / "fee_split_floors_both.c").read_text()
        self._rejects(receipt, (
            lambda r: r.update(source_text=broken),
            lambda r: r["roles"].update(amount="bps", bps="amount"),
            lambda r: r.update(profile="capped-debit"),
            lambda r: r["spec"]["refusal"].update(result="0"),
            lambda r: r["obligations"][2].update(claim=": True"),
            lambda r: r["obligations"].pop(2),
            lambda r: r["witnesses"][1].update(c_output=0),
            lambda r: r["witnesses"].pop(),
            lambda r: r["checker"].update(version="4.36.1"),
        ))

    def test_refutes_the_lossy_split_and_rejects_edited_receipts(self):
        receipt = prove_file(FEE / "fee_split_floors_both.c", FEE / "spec.json")["receipt"]
        self.assertEqual((receipt["verdict"], receipt["summary"]["proved"]), ("refuted", 0))
        self.assertEqual([(o["name"], o["verdict"]) for o in receipt["obligations"]],
                         [("exact_sum", "refuted"), ("matches_spec", "refuted")])
        for obligation in receipt["obligations"]:
            witness = obligation["witness"]
            self.assertEqual((witness["inputs"], witness["c_output"], witness["spec_output"]),
                             ({"amount": 1, "bps": 5000}, 0, 1))
            self.assertTrue(witness["ubsan_silent"])
        self.assertEqual(verify_receipt(receipt)[0], 2)
        self._rejects(receipt, (
            lambda r: r.update(verdict="verified"),
            lambda r: r["obligations"][0].update(verdict="proved"),
            lambda r: r["obligations"][0]["witness"]["inputs"].update(amount=2),
            lambda r: r["summary"].update(refuted=0),
        ))

    def test_check_c_names_the_obligations_each_receipt_has(self):
        for name in ("fee_split", "fee_split_floors_both"):
            code, out, _ = run_cli(["check-c", "--json", str(FEE / f"{name}.c"), "--spec", str(FEE / "spec.json")])
            report = json.loads(out)
            saved = json.loads((RECEIPTS / f"fee-split-{'proved' if name == 'fee_split' else 'refuted'}.json").read_text())
            self.assertEqual((code, report["proof_profile"]), (0, "saturating-fee-split"))
            self.assertEqual(report["spec_obligations"], [o["name"] for o in saved["obligations"]])

    def test_parameter_names_never_reach_lean(self):
        rename = lambda s: s.replace("amount", "theorem").replace("bps", "wrapSub")
        with tempfile.TemporaryDirectory() as tmp:
            source, spec = Path(tmp) / "a.c", Path(tmp) / "a.json"
            source.write_text(rename((FEE / "fee_split.c").read_text()))
            spec.write_text(rename((FEE / "spec.json").read_text()))
            receipt = prove_file(source, spec)["receipt"]
        self.assertEqual(receipt["verdict"], "verified")
        self.assertEqual(receipt["roles"], {"amount": "theorem", "bps": "wrapSub"})

    def test_missing_boundary_or_broken_proof_makes_no_claim(self):
        from unittest import mock
        from crust_c import fee
        with tempfile.TemporaryDirectory() as tmp:
            out, short = Path(tmp) / "receipt.json", Path(tmp) / "short.json"
            argv = ["prove-c", str(FEE / "fee_split.c"), "--out", str(out), "--spec"]
            spec = json.loads((FEE / "spec.json").read_text())
            for keep, needle in ((lambda w: w["bps"] != 10001, "10001 basis points"), (lambda w: w["bps"] != 10000, "10000 basis points"),
                                 (lambda w: w["amount"] * w["bps"] % 10000 == 0 or w["bps"] > 10000, "rounds down")):
                short.write_text(json.dumps({**spec, "witnesses": [w for w in spec["witnesses"] if keep(w)]}))
                code, text, err = run_cli([*argv, str(short)])
                self.assertEqual((code, text, out.exists()), (2, "", False))
                self.assertIn(needle, err)
            good = fee._proofs()
            for old, new in (("theorem fee_exact_sum", "theorem renamed"), ("exact fee_high amount _ha", "rfl"),
                             ("exact fee_high amount _ha", "sorry")):
                broken = good.replace(old, new)
                self.assertNotEqual(broken, good)
                with mock.patch.object(fee, "_proofs", lambda: broken):
                    code, text, err = run_cli([*argv, str(FEE / "spec.json")])
                self.assertEqual((code, text, out.exists()), (2, "", False), err)
            # The same proofs must fail for the lossy remainder.
            with mock.patch.dict(fee._REST, remainder=fee._REST["floors_both"]):
                code, text, err = run_cli([*argv, str(FEE / "spec.json")])
            self.assertEqual((code, text, out.exists()), (2, "", False), err)


RECEIPTS = ROOT / "fixtures" / "crust-c" / "receipts" / "v1"
KERNEL = "#include <stdint.h>\nuint64_t f(uint64_t a) { return a; }\n"


class UntrustedInputTests(unittest.TestCase):
    def test_refuses_text_that_gcc_reads_differently(self):
        """Each comment ends early for gcc, so the constructor would run."""
        hidden = "__attribute__((constructor)) static void h(void) { }\n"
        for comment in ("/* a *\\\n/\n", "/* a *??/\n/\n", "/* a *\\\r\n/\n"):
            with self.assertRaises(CError):
                lower_text(comment + hidden + "/* b */\n" + KERNEL)
        for text in ("// a \\\n", "// a ??/\n", "// a \r b\n", "// \0\n", "// \u202e\n", "/* \x1b */\n",
                     "uint64_t \u0430(uint64_t a) { return a; }\n"):
            with self.subTest(text=text), self.assertRaises(CError):
                lower_text(text + KERNEL)
        lower_text("// caf\u00e9, what? fine.\r\n" + KERNEL)

    def test_size_and_depth_bounds(self):
        from crust_c.limits import MAX_SOURCE_BYTES
        body = "#include <stdint.h>\nuint64_t f(uint64_t a) { %s }"
        for text in (
            body % ("return " + "(" * 10_000 + "a" + ")" * 10_000 + ";"),
            body % ("return a + " + "9" * 9_000 + ";"),
            body % "return a + 1\u00b2;",
            KERNEL + "//" + "x" * MAX_SOURCE_BYTES,
        ):
            with self.assertRaises(CError):
                lower_text(text)
        loops = "".join(f"for (uint32_t i{k} = 0; i{k} < 64; i{k}++) {{ " for k in range(6))
        with self.assertRaisesRegex(CError, "steps"):
            evaluate(lower_text(body % (loops + "a = a + 1u; " + "}" * 6 + " return a;")), "f", {"a": 1})

    def test_spec_bounds(self):
        from crust_c.spec import eval_expr, parse_expr, spec_from_object
        for text in ("(" * 900 + "1" + ")" * 90, "1" * 81, "x" * 1001, 5):
            with self.assertRaises(CError):
                parse_expr(text)
        with self.assertRaises(CError):
            eval_expr(parse_expr("((2^128)^128)^128"), {})
        good = json.loads((DEBIT / "spec.json").read_text())
        spec_from_object(good)
        for change in ({"audited": True}, {"description": 1}, {"function": []}, {"preconditions": "a < 1"},
                       {"witnesses": [{"balance": 1.0, "amount": 1}]}, {"witnesses": [{"balance": True, "amount": 1}]},
                       {"witnesses": ["x"]}, {"witnesses": good["witnesses"] * 5}):
            with self.subTest(change=change), self.assertRaises(CError):
                spec_from_object({**good, **change})

    def test_receipt_files_are_strict_json(self):
        from crust_c.limits import MAX_RECEIPT_BYTES
        from crust_c.verify import load_receipt
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "r.json"
            for data in (b'{"verdict":"refuted","verdict":"verified"}', b"\xff", b"[" * 100_000, b'{"a":NaN}',
                         b'{"a":1.5}', b'{"a":' + b"9" * 5000 + b"}", b" " * (MAX_RECEIPT_BYTES + 1)):
                path.write_bytes(data)
                with self.assertRaises(CError):
                    load_receipt(path)
            with self.assertRaises(CError):
                load_receipt(Path(tmp))

    def test_malformed_receipts_are_unknown_not_a_crash(self):
        from crust_c.verify import NOT_RUN, check_receipt
        good = json.loads((RECEIPTS / "capped-debit-proved.json").read_text())
        for bad in ([], None, {}, {**good, "schema": "crust/c-verification-receipt/v0"}, {**good, "summary": []},
                    {**good, "source_text": 5}, {**good, "audit": "passed"}, {**good, "spec": {}},
                    {k: v for k, v in good.items() if k != "scope"}):
            report = check_receipt(bad)
            self.assertEqual((report["status"], report["rejected"]), ("unknown", True))
            self.assertEqual(set(report["labels"].values()), {NOT_RUN})

    @unittest.skipIf(os.name == "nt", "POSIX process limits")
    def test_children_get_no_credentials_and_are_stopped(self):
        from unittest import mock
        from crust_c import limits
        with mock.patch.dict(os.environ, {"CRUST_TEST_TOKEN": "secret", "LD_PRELOAD": "x", "CPATH": "x"}):
            seen = limits.run(["/usr/bin/env"], 10).stdout
        for name in ("CRUST_TEST_TOKEN", "LD_PRELOAD", "CPATH"):
            self.assertNotIn(name, seen)
        with tempfile.TemporaryDirectory() as tmp:
            marker = Path(tmp) / "late"
            with self.assertRaises(subprocess.TimeoutExpired):
                limits.run(["/bin/sh", "-c", f"(sleep 2; echo x > {marker}) & sleep 30"], 1)
            time.sleep(2.5)
            self.assertFalse(marker.exists(), "a background child outlived the timeout")
        with self.assertRaises(subprocess.SubprocessError):
            limits.run(["/bin/sh", "-c", "head -c 3000000 /dev/zero"], 10)


@unittest.skipUnless(find_lean() and find_gcc(), "lean and gcc required")
class ReceiptCheckTests(unittest.TestCase):
    def test_version_1_fixtures_keep_their_status(self):
        for name, status, model, code in (
            ("capped-debit-proved", "proved", "C model checked", 0),
            ("quote-refuted", "refuted", "Refuted in the C model", 2),
            ("fee-split-proved", "proved", "C model checked", 0),
            ("fee-split-refuted", "refuted", "Refuted in the C model", 2),
        ):
            got, out, _ = run_cli(["verify-c", "--json", str(RECEIPTS / f"{name}.json")])
            report = json.loads(out)
            self.assertEqual((got, report["schema"]), (code, "crust/c-receipt-check/v1"))
            self.assertEqual((report["status"], report["rejected"]), (status, False))
            self.assertEqual(report["labels"], {"c_model": model, "gcc_witness": "GCC witness replayed"})
            self.assertTrue(report["domain"])

    def test_every_field_is_compared(self):
        from unittest import mock
        from crust_c import verify
        from crust_c.verify import _FIELDS, _OPTIONAL, check_receipt
        good = json.loads((RECEIPTS / "capped-debit-proved.json").read_text())
        fresh = prove_file(DEBIT / "capped_debit.c", DEBIT / "spec.json")

        def once(_text, _spec, _path, _environ, on_replay):   # one real proof, compared many times
            on_replay(fresh["receipt"]["witnesses"])
            return fresh

        patch = mock.patch.object(verify, "prove_text", once)
        patch.start()
        self.addCleanup(patch.stop)
        for name in [*_FIELDS, *_OPTIONAL]:
            bad = json.loads(json.dumps(good))
            value = bad[name]
            bad[name] = value + " " if isinstance(value, str) else [*value, 1] if isinstance(value, list) else {**value, "x": 1}
            report = check_receipt(bad)
            if name == "source_path":                        # describes the other machine; reported nowhere
                self.assertEqual(report["status"], "proved")
                self.assertNotIn(bad[name], json.dumps(report))
            else:
                self.assertTrue(report["rejected"], name)
        for key in good["obligations"][0]:
            bad = json.loads(json.dumps(good))
            bad["obligations"][0][key] = "changed"
            self.assertTrue(check_receipt(bad)["rejected"], key)
        for key in good["witnesses"][0]:
            bad = json.loads(json.dumps(good))
            bad["witnesses"][0][key] = "changed"
            self.assertEqual(check_receipt(bad)["rejected"], key not in ("gcc_version", "ubsan_stderr"), key)

    def test_missing_tools_are_unknown_and_not_a_rejection(self):
        from unittest import mock
        from crust_c import prove, replay
        from crust_c.verify import NOT_RUN, check_receipt, exit_code
        good = json.loads((RECEIPTS / "capped-debit-proved.json").read_text())
        report = check_receipt(good, {"CRUST_LEAN": "/nonexistent/lean"})
        self.assertEqual((report["status"], report["rejected"], exit_code(report)), ("unknown", False, 3))
        self.assertEqual(report["labels"], {"c_model": NOT_RUN, "gcc_witness": "GCC witness replayed"})
        with mock.patch.object(prove, "run_lean", lambda *a: (124, "", "lean timed out")):
            self.assertEqual(exit_code(check_receipt(good)), 3)
        with mock.patch.object(replay, "find_gcc", lambda: None):
            report = check_receipt(good)
        self.assertEqual((exit_code(report), set(report["labels"].values())), (3, {NOT_RUN}))
