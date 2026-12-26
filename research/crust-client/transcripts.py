"""Offline parity of declared synthetic client state transcripts.

Inspired by the Lean client's pinned bank-hash comparison workflow.
These are account-model values, not bank hashes or actual ledger replay.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re

from client import AMOUNTS, CAP, U64_MAX, replay

SCHEMA = "crust-client/account-transcript/v1"
MAX_BYTES = 64 * 1024


def fingerprint(data):
    return hashlib.sha256(data).hexdigest()


def candidate():
    receipt = replay()
    return {"schema": SCHEMA, "fixture": "piggy-bank-v1",
            "producer": "local-crust-litesvm",
            "steps": [{"amount": row["amount"], "accepted": row["accepted"],
                       "saved": row["after"]} for row in receipt["steps"]]}


def reference():
    # Independently implement the mathematical integer specification; do not use
    # candidate output, compiled bytes, LocalVm, or its account decoder.
    saved = 0
    steps = []
    for amount in AMOUNTS:
        proposed = saved + amount
        accepted = proposed <= CAP and proposed <= U64_MAX
        if accepted:
            saved = proposed
        steps.append({"amount": str(amount), "accepted": accepted, "saved": saved})
    return {"schema": SCHEMA, "fixture": "piggy-bank-v1",
            "producer": "python-integer-reference", "steps": steps}


def canonical(obj):
    return (json.dumps(obj, indent=2, sort_keys=True) + "\n").encode()


def load(path, expected_sha, producer):
    if not re.fullmatch(r"[0-9a-f]{64}", expected_sha):
        raise ValueError("invalid pinned SHA-256")
    with path.open("rb") as stream:
        data = stream.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES or fingerprint(data) != expected_sha:
        raise ValueError("transcript exceeds size limit or does not match pin")
    obj = json.loads(data)
    if not isinstance(obj, dict) or set(obj) != {"schema", "fixture", "producer", "steps"}:
        raise ValueError("invalid transcript fields")
    if (obj["schema"], obj["fixture"], obj["producer"]) != (SCHEMA, "piggy-bank-v1", producer):
        raise ValueError("invalid transcript identity")
    if canonical(obj) != data:
        raise ValueError("noncanonical transcript")
    rows = obj["steps"]
    if not isinstance(rows, list) or len(rows) != len(AMOUNTS):
        raise ValueError("missing or extra transitions")
    for row, amount in zip(rows, AMOUNTS):
        if (not isinstance(row, dict) or set(row) != {"amount", "accepted", "saved"}
                or row["amount"] != str(amount) or type(row["accepted"]) is not bool
                or type(row["saved"]) is not int or not 0 <= row["saved"] <= CAP):
            raise ValueError("invalid transition")
    return rows


def compare(candidate_path, reference_path, candidate_sha, reference_sha):
    left = load(candidate_path, candidate_sha, "local-crust-litesvm")
    right = load(reference_path, reference_sha, "python-integer-reference")
    if left != right:
        raise ValueError("synthetic account transcript divergence")
    return len(left)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="mode", required=True)
    sub.add_parser("candidate")
    sub.add_parser("reference")
    check = sub.add_parser("compare")
    check.add_argument("candidate", type=Path)
    check.add_argument("reference", type=Path)
    check.add_argument("--candidate-sha256", required=True)
    check.add_argument("--reference-sha256", required=True)
    args = parser.parse_args()
    if args.mode in ("candidate", "reference"):
        import sys
        sys.stdout.buffer.write(canonical(candidate() if args.mode == "candidate" else reference()))
        return
    try:
        count = compare(args.candidate, args.reference, args.candidate_sha256, args.reference_sha256)
    except (ValueError, OSError) as err:
        parser.exit(1, str(err) + "\n")
    print(f"PASS: {count} declared synthetic account transitions match")


if __name__ == "__main__":
    main()
