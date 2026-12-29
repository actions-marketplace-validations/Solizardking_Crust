#!/usr/bin/env python3
"""Bounded sweep for BUILD-11: model and reference over generated cases, not just fixtures.

Usage, from the repository root:
    python3 research/native-build/build-11/sweep_reservations.py [--cases 2000]

The fixtures in `fixtures_reservations.json` are hand-picked cases with names. This sweep is
the other half: a fixed-seed generator that leans on the boundaries of the domain (0, 1, 2,
MAX-2, MAX-1, MAX) and compares the Crust model against the independent reference on
every generated case. It is deterministic: the same seed and count always produce the same
digest, so a reviewer can rerun it and compare.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

import reference_reservations as ref  # noqa: E402
from compiler.interp import call, load_module  # noqa: E402

MODEL = HERE / "reservation_model.crust"
SEED = 20270106
MAX = 4294967295
EDGES = [0, 1, 2, MAX - 2, MAX - 1, MAX]

ARITY = {
    "request_status": 5,
    "overlaps": 4,
    "reserve_status": 7,
    "return_status": 3,
    "held_units": 2,
    "held_status": 2,
}


def generate(rng: random.Random, cases: int) -> list[tuple[str, list[int]]]:
    names = sorted(ARITY)
    out = []
    for i in range(cases):
        fn = names[i % len(names)]
        args = []
        for _ in range(ARITY[fn]):
            args.append(rng.choice(EDGES) if rng.random() < 0.5 else rng.randint(0, MAX))
        out.append((fn, args))
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cases", type=int, default=2000)
    args = parser.parse_args()

    module = load_module(MODEL.read_text())
    rng = random.Random(SEED)
    cases = generate(rng, args.cases)

    rows = []
    problems = []
    for fn, fn_args in cases:
        model_value = int(call(module, fn, *fn_args))
        ref_value = ref.evaluate(fn, fn_args)
        rows.append([fn, fn_args, model_value, ref_value])
        if model_value != ref_value:
            problems.append(f"{fn}{tuple(fn_args)}: model {model_value} != reference {ref_value}")

    digest = hashlib.sha256(
        json.dumps({"seed": SEED, "cases": rows}, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()

    if problems:
        for line in problems[:20]:
            print("PROBLEM:", line, file=sys.stderr)
        print(f"sweep FAILED: {len(problems)} disagreements of {len(cases)} cases", file=sys.stderr)
        return 1

    print(f"sweep OK: {len(cases)} cases, model and reference agree, seed {SEED}, digest {digest[:32]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
