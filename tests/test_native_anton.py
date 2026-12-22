"""Local differential checks: Crust interpreter, Python, modeled byte execution.

The modeled instruction reader is not LiteSVM or proof of the Solana loader.
The independent runtime is tested separately by native.anton_replay.
"""
import struct
import tempfile
import contextlib
import io
import unittest
from pathlib import Path

from compiler import interp
from compiler.codegen_py import generate_python
from compiler.errors import CompileError
from compiler.parser import parse_source
from compiler.typecheck import check_module
from compiler.sbpf_anton import compile_anton
from native.anton_vectors import FIELDS, MAX, oracle, sample_vectors

SOURCE = (Path(__file__).resolve().parents[1] / "native/examples/anton_trade.crust").read_text()
# Source-order permutation drives a different ABI, not different semantics.
START = SOURCE.index("(") + 1
END = SOURCE.index(")", START)
REVERSED = SOURCE[:START] + ", ".join(f"{n}: u64" for n in reversed(FIELDS)) + SOURCE[END:]


def model_run(image, frame):
    if len(image) < 128 or image[:7] != b"\x7fELF\x02\x01\x01" or (len(image)-120) % 8:
        raise ValueError("not a bounded image")
    rows = list(struct.iter_unpack("<BBhi", image[120:]))
    r = [0] * 11
    pc = 0
    for _ in range(len(rows)):
        if not 0 <= pc < len(rows):
            return None
        op, pair, off, imm = rows[pc]
        d, s = pair & 15, pair >> 4
        if d > 10 or s > 10:
            return None
        step = 1
        if op == 0x79:
            if s != 1 or off < 0 or off+8 > len(frame):
                return None
            r[d] = int.from_bytes(frame[off:off+8], "little")
        elif op == 0xb7:
            r[d] = imm & MAX
        elif op == 0x1f:
            r[d] = (r[d]-r[s]) & MAX
        elif op in (0x15, 0x55, 0xad, 0x5d):
            if off <= 0:
                return None
            take = ({0x15: r[d] == imm, 0x55: r[d] != imm,
                     0xad: r[d] < r[s], 0x5d: r[d] != r[s]})[op]
            if take:
                step += off
        elif op == 0x95:
            return r[0]
        else:
            return None
        pc += step
    return None


def frame(values, count=0):
    payload = struct.pack("<10Q", *values)
    return struct.pack("<QQ", count, len(payload)) + payload


class AntonCanaryTests(unittest.TestCase):
    def test_differential_all_paths(self):
        for src, reversed_order in ((SOURCE, False), (REVERSED, True)):
            ir = interp.load_module(src)
            ast = parse_source(src)
            protection = check_module(ast)
            py = {}
            exec(compile(generate_python(ast, protection), "<generated-crust>", "exec"), py)
            image = compile_anton(src)
            self.assertEqual(image, compile_anton(src))
            for x in sample_vectors():
                args = tuple(reversed(x)) if reversed_order else x
                expected = oracle(x)
                self.assertEqual(interp.call(ir, "anton_trade", *args), expected)
                self.assertEqual(py["anton_trade"](*args), expected)
                self.assertEqual(model_run(image, frame(args)), 0 if expected else 1)
        self.assertNotEqual(compile_anton(SOURCE), compile_anton(REVERSED))

    def test_reject_noncanonical_programs(self):
        for changed in (SOURCE.replace("amount != 0", "amount == 0"),
                        SOURCE.replace("nonce == expected_nonce", "nonce != expected_nonce"),
                        SOURCE.replace("next_nonce - 1", "next_nonce - 2"),
                        SOURCE.replace("balance - amount", "balance + amount"),
                        SOURCE + "\nfn hidden() -> bool { true }"):
            with self.assertRaises(CompileError):
                compile_anton(changed)

    def test_headers_and_truncated_inputs(self):
        elf = compile_anton(SOURCE)
        good = frame(sample_vectors()[0])
        self.assertEqual(model_run(elf, good), 0)
        self.assertEqual(model_run(elf, frame(sample_vectors()[0], count=1)), 1)
        for n in (0, 8, 79, 81, 88):
            self.assertEqual(model_run(elf, struct.pack("<QQ", 0, n) + bytes(n)), 1)
        for n in range(len(good)):
            self.assertNotEqual(model_run(elf, good[:n]), 0)

    def test_cli_reproducible_and_no_overwrite(self):
        from crustcli.main import main
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "anton.so"
            source = Path(__file__).resolve().parents[1] / "native/examples/anton_trade.crust"
            args = ["compile", str(source), "--target", "sbpf-anton", "--out", str(dest)]
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(main(args), 0)
                self.assertEqual(dest.read_bytes(), compile_anton(SOURCE))
                self.assertNotEqual(main(args), 0)
                self.assertEqual(dest.read_bytes(), compile_anton(SOURCE))

    def test_source_trivia_preserves_elf(self):
        self.assertEqual(compile_anton(SOURCE), compile_anton("\n// trivia\n"+SOURCE))


if __name__ == "__main__":
    unittest.main()
