"""Deterministic differential tests: Crust interpreter and compiled Python
backend vs the independent reference model. Finite tests, not a proof."""
import hashlib
import importlib.util
import json
import random
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

from compiler.interp import call, load_module  # noqa: E402
import reference_model as ref  # noqa: E402

U = (1 << 64) - 1
SOURCE = (HERE / "net_account.crust").read_text()
MODULE = load_module(SOURCE)
SEED = 20261226


def compiled_backend():
    tmp = Path(tempfile.mkdtemp(prefix="crust-net-")) / "net_account_gen.py"
    subprocess.run([sys.executable, "-m", "compiler", "compile", str(HERE / "net_account.crust"),
                    "--target", "python", "--out", str(tmp)], cwd=ROOT, check=True,
                   capture_output=True)
    spec = importlib.util.spec_from_file_location("net_account_gen", tmp)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod, tmp


GEN, GEN_PATH = compiled_backend()


def gen_call(name, *args):
    fn = getattr(GEN, name)
    return fn(*args)


def values(rng, n):
    edges = [0, 1, 2, 199, 200, 299, 300, 399, 400, 599, 600, 4095, 4096, 4097,
             65535, 65536, 65537, U - 1, U]
    out = list(edges)
    for _ in range(n):
        out.append(rng.choice([rng.randrange(0, 700), rng.randrange(0, 5000),
                               rng.randrange(0, 70000), rng.randrange(0, U + 1)]))
    return out


class Differential(unittest.TestCase):
    cases = 0
    mismatches = 0
    digest = hashlib.sha256()

    def agree(self, name, ref_fn, *args):
        a = call(MODULE, name, *args)
        b = gen_call(name, *args)
        c = ref_fn(*args)
        type(self).cases += 1
        if not (a == b == c) or type(a) is not type(c):
            type(self).mismatches += 1
        self.assertEqual(a, c, (name, args))
        self.assertEqual(b, c, (name, args, "compiled backend"))
        rec = json.dumps([name, list(args), c], separators=(",", ":"), sort_keys=True)
        type(self).digest.update(rec.encode() + b"\n")

    def test_01_status(self):
        rng = random.Random(SEED)
        for s in list(range(0, 1001)) + values(rng, 200):
            self.agree("classify_status", ref.classify_status, s)

    def test_02_arithmetic(self):
        rng = random.Random(SEED + 1)
        vals = values(rng, 60)
        for a in vals:
            for b in (0, 1, U - a, min(U, U - a + 1), rng.randrange(0, U + 1)):
                self.agree("add_fits", ref.add_fits, a, b)
                self.agree("sat_add", ref.sat_add, a, b)
                self.agree("chunk_overflows", ref.chunk_overflows, a, b)
                self.agree("chunk_step", ref.chunk_step, a, b)

    def test_03_bytes(self):
        rng = random.Random(SEED + 2)
        vals = values(rng, 12)
        for _ in range(1500):
            ov = rng.random() < 0.15
            body, mx, used, total = (rng.choice(vals) for _ in range(4))
            self.agree("byte_check", ref.byte_check, ov, body, mx, used, total)
        for body in (0, 4095, 4096, 4097, U):
            for mx in (4096, U):
                for used in (0, 61440, 65536, U):
                    self.agree("byte_check", ref.byte_check, False, body, mx, used, 65536)
                    self.agree("byte_check", ref.byte_check, True, body, mx, used, 65536)

    def test_04_lengths_and_requests(self):
        rng = random.Random(SEED + 3)
        vals = values(rng, 20)
        for has in (False, True):
            for x in vals:
                for y in vals[:12]:
                    self.agree("declared_length_ok", ref.declared_length_ok, has, x, y)
                    self.agree("length_consistent", ref.length_consistent, has, x, y)
        for a in vals:
            for b in (0, 1, 8, 64):
                self.agree("request_allowed", ref.request_allowed, a, b)

    def test_05_lifecycle(self):
        for state in range(0, 8):
            self.agree("is_terminal", ref.is_terminal, state)
            self.agree("is_known_state", ref.is_known_state, state)
            for event in range(0, 8):
                self.agree("transition", ref.transition, state, event)
        self.agree("transition", ref.transition, U, U)

    def test_06_results(self):
        rng = random.Random(SEED + 4)
        vals = values(rng, 10)
        statuses = [0, 101, 200, 204, 301, 404, 500, 599, 600, U]
        for _ in range(3000):
            args = (rng.choice(statuses), rng.randrange(0, 7), rng.random() < 0.1,
                    rng.choice(vals), rng.choice([0, 4096, 65536, U]), rng.choice(vals),
                    rng.choice([0, 65536, U]), rng.random() < 0.5, rng.choice(vals),
                    rng.randrange(0, 10), rng.choice([0, 1, 8]))
            self.agree("classify_result", ref.classify_result, *args)
        # Documented boundary fixtures.
        base = dict(max_body=4096, used=0, total=65536)
        fixtures = [
            ((200, 1, False, 0, 4096, 0, 65536, False, 0, 0, 8), 1),
            ((200, 1, False, 4096, 4096, 0, 65536, True, 4096, 0, 8), 1),
            ((200, 1, False, 4097, 4096, 0, 65536, True, 4097, 0, 8), 4),
            ((200, 4, False, 4097, 4096, 0, 65536, False, 0, 0, 8), 4),
            ((200, 2, False, 10, 4096, 0, 65536, False, 0, 0, 8), 5),
            ((200, 3, False, 10, 4096, 0, 65536, False, 0, 0, 8), 6),
            ((200, 0, False, 10, 4096, 0, 65536, False, 0, 0, 8), 7),
            ((302, 1, False, 0, 4096, 0, 65536, False, 0, 0, 8), 2),
            ((503, 1, False, 0, 4096, 0, 65536, False, 0, 0, 8), 3),
            ((700, 1, False, 0, 4096, 0, 65536, False, 0, 0, 8), 0),
            ((200, 1, False, 10, 4096, 0, 65536, True, 11, 0, 8), 8),
            ((200, 1, False, 10, 4096, 65530, 65536, False, 0, 0, 8), 4),
            ((200, 1, False, 10, 4096, 0, 65536, False, 0, 8, 8), 9),
            ((200, 1, True, 5, 4096, 0, 65536, False, 0, 0, 8), 4),
        ]
        for args, want in fixtures:
            self.assertEqual(ref.classify_result(*args), want, args)
            self.agree("classify_result", ref.classify_result, *args)


def summary():
    return {
        "cases": Differential.cases,
        "mismatches": Differential.mismatches,
        "corpus_sha256": Differential.digest.hexdigest(),
        "seed": SEED,
    }


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(Differential)
    res = unittest.TextTestRunner(verbosity=1).run(suite)
    print(json.dumps(summary(), sort_keys=True))
    sys.exit(0 if res.wasSuccessful() else 1)
