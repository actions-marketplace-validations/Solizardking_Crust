"""Crust ML kernels: lane proofs, bit-exact outputs and negative controls."""
import json
import random
import shutil
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path

from ml import build, reference
from ml.kernels import ISA, emit_matmul, schedule
from verify.lanes import LaneError, check

ROOT = Path(__file__).resolve().parents[1]
RECEIPT = ROOT / "ml" / "receipts" / "boros-comparison.json"
GCC = shutil.which("gcc")


def cpu_has(flag):
    try:
        return flag in Path("/proc/cpuinfo").read_text()
    except OSError:
        return False


class LaneProofs(unittest.TestCase):
    def test_every_shipped_kernel_is_the_scalar_fold(self):
        for isa, mode in build.VARIANTS.values():
            for name, m, k, n, tiles, proof in build.kernels(isa, mode):
                self.assertEqual(proof["outputs"], m * n, name)

    def test_odd_shapes_and_tails(self):
        for isa in ISA:
            for m, k, n in [(1, 1, 1), (5, 3, 7), (13, 17, 11), (9, 2, 23), (64, 64, 63)]:
                check(m, k, n, schedule(m, k, n, isa))

    def test_one_edit_breaks_the_proof(self):
        # Double the old sum instead of adding the new product.
        tiles = schedule(4, 3, 8)
        at = next(i for i, op in enumerate(tiles[0].body) if op[0] == "acc")
        _, r, v, _ = tiles[0].body[at]
        tiles[0].body[at] = ("acc", r, v, ("add", ("acc",), ("acc",)))
        with self.assertRaises(LaneError) as caught:
            check(4, 3, 8, tiles)
        self.assertIn("differs from the scalar fold", str(caught.exception))

    def test_other_edits_are_rejected(self):
        def mutated(change):
            tiles = schedule(4, 3, 8)
            change(tiles)
            return tiles
        at = next(i for i, op in enumerate(schedule(4, 3, 8)[0].body) if op[0] == "acc")
        edits = {
            "wrong column vector": lambda t: t[0].body.__setitem__(
                at, ("acc", 0, 0, ("add", ("acc",), ("mul", ("a", 0), ("b", 1))))),
            "fused multiply-add": lambda t: t[0].body.__setitem__(
                at, ("acc", 0, 0, ("fma", ("a", 0), ("b", 0), ("acc",)))),
            "dropped update": lambda t: t[0].body.pop(at),
            "shifted load": lambda t: t[0].body.__setitem__(0, ("ldb", 0, 4, 4)),
        }
        for name, change in edits.items():
            with self.assertRaises(LaneError, msg=name):
                check(4, 3, 8, mutated(change))

    def test_fused_schedule_is_not_the_exact_fold(self):
        tiles = schedule(4, 3, 8, "avx512", "fused")
        check(4, 3, 8, tiles, "fused")
        with self.assertRaises(LaneError):
            check(4, 3, 8, tiles, "exact")


class References(unittest.TestCase):
    def test_references_match_the_digests_boros_recorded(self):
        refs = reference.references()
        for name, want in reference.DIGESTS.items():
            self.assertEqual(reference.digest(refs[name]), want, name)

    def test_training_reduces_loss(self):
        for shape, (_, _, w, b) in reference.BATCHES.items():
            tag = "x".join(map(str, shape))
            self.assertLess(reference.loss(shape, reference.references()[f"training_{tag}"]),
                            reference.loss(shape, w + b))


HARNESS = r"""
#include <immintrin.h>
#include <math.h>
#include <stdio.h>
%s
int main(void) {
    static double a[%d], b[%d], c[%d];
    if (fread(a, 8, %d, stdin) != %d || fread(b, 8, %d, stdin) != %d) return 2;
    kernel(a, b, c);
    return fwrite(c, 8, %d, stdout) == %d ? 0 : 3;
}
"""
EDGES = [0.0, -0.0, 5e-324, -5e-324, 2.2250738585072014e-308, 1e-200, -1e-200, 1.0, -1.0,
         1 + 2**-52, 1 - 2**-53, 3.0, 1e16, -1e16, 1e150, -1e150, 0.1, 1 / 3]


@unittest.skipUnless(GCC and cpu_has("avx2"), "needs gcc and an AVX2 CPU")
class BitExact(unittest.TestCase):
    def run_kernel(self, isa, m, k, n, a, b, mode="exact"):
        with tempfile.TemporaryDirectory() as tmp:
            src, exe = Path(tmp) / "k.c", Path(tmp) / "k"
            text = emit_matmul("kernel", m, k, n, schedule(m, k, n, isa, mode))
            src.write_text(HARNESS % (text, m * k, k * n, m * n, m * k, m * k, k * n, k * n, m * n, m * n))
            subprocess.run([GCC, *build.cflags(isa, mode), str(src), "-o", str(exe), "-lm"], check=True)
            out = subprocess.run([str(exe)], input=struct.pack(f"<{len(a) + len(b)}d", *a, *b),
                                 capture_output=True, check=True).stdout
        return out

    def test_generated_kernels_match_the_ordered_reference_bit_for_bit(self):
        rng = random.Random(20261220)
        isas = [isa for isa in ISA if isa == "avx2" or cpu_has("avx512f")]
        for m, k, n in [(13, 17, 11), (5, 9, 7), (32, 16, 8), (16, 32, 8), (64, 64, 64)]:
            for trial in range(3):
                pick = (lambda: rng.choice(EDGES) * rng.choice([1, 1, -1, 0.5, 3])) if trial else \
                       (lambda: rng.uniform(-4, 4))
                a, b = [pick() for _ in range(m * k)], [pick() for _ in range(k * n)]
                want = struct.pack(f"<{m * n}d", *reference.product(m, k, n, a, b))
                for isa in isas:
                    self.assertEqual(self.run_kernel(isa, m, k, n, a, b), want, (isa, m, k, n, trial))

    def test_benchmark_program_reproduces_every_reference(self):
        from ml.bench import native
        with tempfile.TemporaryDirectory() as tmp:
            built = build.build(tmp, "crust")
            got = native("crust", built["binary"], reference.references(), False, True)
        self.assertEqual(len(got), 10)


class Receipt(unittest.TestCase):
    def test_receipt_claims_follow_from_its_samples(self):
        if not RECEIPT.exists():
            self.skipTest("no receipt")
        import statistics
        r = json.loads(RECEIPT.read_text())
        for impl, works in r["samples"].items():
            for work, values in works.items():
                self.assertEqual(len(values), r["rounds"])
                self.assertEqual(statistics.median(values), r["medians"][impl][work])
        for work, row in r["boros_comparison"].items():
            for anchor in ("candle", "native_c"):
                if f"vs_{anchor}" in row:
                    self.assertTrue(row[f"vs_{anchor}"]["crust_faster"], (work, anchor))
        for work, row in r["same_host"].items():
            self.assertTrue(row["fastest"], work)


class BenchmarkHost(unittest.TestCase):
    def test_lanes_the_host_cannot_run_are_not_selected(self):
        from ml.bench import lane_supported
        self.assertTrue(lane_supported("avx2", {"avx2"}))
        self.assertFalse(lane_supported("avx512", {"avx2"}))
        self.assertTrue(lane_supported("avx512", {"avx2", "avx512f"}))
        self.assertFalse(lane_supported("avx2", set()))

    def test_every_shipped_variant_names_a_known_isa(self):
        from ml.bench import lane_supported
        for isa, _ in build.VARIANTS.values():
            lane_supported(isa, set())


if __name__ == "__main__":
    unittest.main()
