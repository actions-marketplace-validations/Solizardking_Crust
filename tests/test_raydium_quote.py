import json
import unittest

from compiler import interp
from compiler.sbpf_wide_expr import compile_wide_expr
from native.raydium_quote import (FEES, QUOTE, VECTORS, QuoteError, compare_fees, generated_section,
                                  helper_start, interpret, kernel_words, outside)
from native.raydium_quote_lean import translate

SOURCE = QUOTE.read_text(encoding="utf-8")


def vectors():
    """Answers recorded from Raydium's own code by `python3 -m native.raydium_quote --write-vectors`."""
    rows = []
    for line in json.loads(VECTORS.read_text(encoding="utf-8"))["cases"]:
        case, answer = line.split(" | ")
        rows.append((list(map(int, case.split())),
                     answer if answer[0].isalpha() else list(map(int, answer.split()))))
    return rows


def matches(source, rows):
    module = interp.load_module(source)
    return all(interpret(module, c) == (a[0] if isinstance(a, list) else None) for c, a in rows)


class RaydiumRules(unittest.TestCase):
    def test_rules_match_raydium_answers(self):
        from compiler.codegen_py import generate_python
        rows, namespace = vectors(), {}
        self.assertTrue(matches(SOURCE, rows))
        fees = interp.load_module(FEES.read_text(encoding="utf-8"))
        exec(generate_python(fees, {}), namespace)
        accepted = [(c, a) for c, a in rows if isinstance(a, list)]
        self.assertGreater(len(accepted), 500)
        self.assertEqual({a for _, a in rows if isinstance(a, str)}, {"no-result", "zero-output", "slippage"})
        for case, answer in accepted:
            compare_fees(fees, namespace, case, answer)
        wrong = [*accepted[0][1][:-1], accepted[0][1][-1] + 1]
        with self.assertRaises(QuoteError):
            compare_fees(fees, namespace, accepted[0][0], wrong)

    def test_edited_rules_are_refuted(self):
        rows = vectors()
        for old, new in (("ceildiv(gross,", "muldiv(gross,"), ("ceildiv(swapped,", "muldiv(swapped,"),
                         ("muldiv(net,", "ceildiv(net,"), ("x + net)", "x + gross)"),
                         ("creator_rate * creator_on_output", "0 * creator_on_output"),
                         ("trade_rate + creator_rate * creator_on_input", "trade_rate + creator_rate"),
                         ("1 / (input_rate + creator_on_output)", "1 / (input_rate + 1)"),
                         ("= 1 / out;", "= 1 / (out + 1);"), ("out - minimum", "out - minimum - 1"),
                         ("out - minimum", "(out + 1) - minimum")):
            self.assertEqual(SOURCE.count(old), 1, old)
            self.assertFalse(matches(SOURCE.replace(old, new), rows), old + " -> " + new)

    def test_out_of_domain_inputs_are_refused(self):
        module = interp.load_module(SOURCE)
        for case in outside(300, 3):
            self.assertIsNone(interpret(module, case), case)

    def test_lean_kernel_is_generated_from_this_source(self):
        self.assertEqual(generated_section(), translate(SOURCE))

    def test_receipt_describes_this_program(self):
        import hashlib
        receipt = json.loads((VECTORS.parent / "raydium-exact-in.json").read_text(encoding="utf-8"))
        image = compile_wide_expr(SOURCE)
        self.assertEqual(receipt["binary"][0]["sha256"], hashlib.sha256(image).hexdigest())
        self.assertEqual(receipt["binary_proof"]["elf_sha256"], hashlib.sha256(image).hexdigest())
        for path in (QUOTE, FEES):
            self.assertEqual(receipt["crust"]["sources"][path.name], hashlib.sha256(path.read_bytes()).hexdigest())
        self.assertEqual(receipt["execution"]["mocked"], [])


class RaydiumProgram(unittest.TestCase):
    def test_program_matches_raydium_answers(self):
        try:
            from native.wide_expr_bench import VM
            vm = VM()
        except ImportError:
            self.skipTest("solders is not installed")
        pid = vm.deploy(compile_wide_expr(SOURCE))
        for case, answer in vectors():
            self.assertEqual(vm.run(pid, kernel_words(case))[0], answer[0] if isinstance(answer, list) else None, case)


class WideExprProof(unittest.TestCase):
    """The byte proof accepts the compiler's output and refuses changed bytes or a changed source."""

    def setUp(self):
        try:
            from verify import wide_expr
        except ImportError:
            self.skipTest("z3-solver is not installed")
        self.wide = wide_expr

    def test_quote_is_proved(self):
        result = self.wide.prove(SOURCE, compile_wide_expr(SOURCE))["result"]
        self.assertEqual((result["status"], result["accepting"] > 0, result["rejecting"] > 0), ("proved", True, True))

    def test_changed_program_or_source_is_refused(self):
        source = "fn f(a: u64, b: u64, d: u64, m: u64) -> u64 { let q = ceildiv(a, b, d); let r = q - m; q }"
        image = compile_wide_expr(source)
        self.wide.prove(source, image)
        for old, new in (("ceildiv", "muldiv"), ("q - m", "m - q"), ("; q }", "; r }"), ("(a, b, d)", "(a, d, b)")):
            with self.assertRaises(self.wide.Unproved):
                self.wide.prove(source.replace(old, new), image)
        from compiler.sbpf_finance_wide import elf
        body = bytearray(image[120:])
        first = next(i for i in range(0, len(body), 8) if body[i] == 0x2D)
        for at, value in ((first, 0xBD), (helper_start(image) - 120, 0x79)):     # a guard; the subroutine
            broken = bytearray(body)
            broken[at] = value
            with self.assertRaises(self.wide.Unproved):
                self.wide.prove(source, elf(bytes(broken)))
        with self.assertRaises(self.wide.Unproved):
            self.wide.prove(source, image[:24] + bytes([image[24] ^ 8]) + image[25:])


if __name__ == "__main__":
    unittest.main()
