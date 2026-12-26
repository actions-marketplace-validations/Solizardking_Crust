# SPDX-License-Identifier: Apache-2.0
"""Compare the fixture rules to the pinned library on the corpus and extra probes."""
from copy import deepcopy
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import replay
import shape


def probes(node):
    """Each variant deletes, replaces or adds a single part of a populated record."""
    for value in (None, False, True, -1, 0, 1, 1.0, 0.125, 256, 65536,
                  "", "V1", "V2", "ExactIn", "ExactOut", [], {}, [{}]):
        yield value
    if isinstance(node, dict):
        yield {**node, "extra": [None, {"key": True}]}
        for key, item in node.items():
            yield {k: v for k, v in node.items() if k != key}
            for changed in probes(item):
                yield {**node, key: changed}
    if isinstance(node, list):
        for i, item in enumerate(node):
            for changed in probes(item):
                yield node[:i] + [changed] + node[i + 1:]


def main():
    if len(sys.argv) != 2:
        raise SystemExit("usage: python -I -B compare.py SWAGGER_YAML")
    oracle = replay.validator(Path(sys.argv[1]))
    cases = [json.loads(line, object_pairs_hook=replay.unique)
             for line in (HERE / "cases.jsonl").read_bytes().splitlines()]

    def compare(label, record):
        expected = oracle(record)
        actual = shape.reject(record)
        replay.check(expected == actual, f"{label}: OAS {expected} vs local {actual}")
        return expected

    for case in cases:
        err = compare(case["id"], case["record"])
        replay.check((err is not None) == (case["expect"] == "schema"), case["id"])
        if err is not None:
            print(case["id"], ".".join(map(str, err[0])) or "(root)", err[1])
    print("Corpus comparisons", len(cases))

    sample = deepcopy(next(c["record"] for c in cases if c["id"] == "absent"))
    sample.update(instructionVersion="V1", platformFee={"amount": "1", "feeBps": 2},
                  contextSlot=7, timeTaken=0.125)
    first = sample["routePlan"][0]
    first["percent"] = None
    first["swapInfo"]["label"] = "FICT:paper"
    sample["routePlan"].append(deepcopy(first))
    replay.check(compare("seed", sample) is None, "invalid mutation seed")
    rejected = 0
    for count, candidate in enumerate(probes(sample), 1):
        rejected += compare(f"probe {count}", candidate) is not None
    print("Probe comparisons", count, "rejected", rejected, "mismatches 0")


if __name__ == "__main__":
    main()
