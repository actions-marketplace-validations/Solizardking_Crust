"""Offline preview of a user-selected public evidence record.

No artifact paths or commands in the record are opened or executed.
Schema validity describes format only; it is not proof verification.
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from check_evidence import SCHEMA, problems

MAX_BYTES = 128 * 1024


def unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate object key")
        result[key] = value
    return result


def preview(raw):
    if len(raw) > MAX_BYTES:
        raise ValueError("receipt exceeds preview limit")
    record = json.loads(raw, object_pairs_hook=unique_pairs)
    errors = problems(record, SCHEMA)
    if errors:
        raise ValueError("record does not match solana-evidence/v1")
    return {
        "schema": "crustium/receipt-preview/v1",
        "input_sha256": hashlib.sha256(raw).hexdigest(),
        "source_commit": record["source_commit"],
        "project": record["project"],
        "format_valid": True,
        "reported_evidence": [
            {"kind": e["kind"], "status": e["status"], "network": e["network"]}
            for e in record["evidence"]
        ],
        "artifact_checks_performed": False,
        "proof_checks_performed": False,
        "authorization": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("receipt", type=Path, help="Local public JSON receipt selected by the user")
    args = parser.parse_args()
    try:
        with args.receipt.open("rb") as f:
            raw = f.read(MAX_BYTES + 1)
        print(json.dumps(preview(raw), sort_keys=True, indent=2))
    except (OSError, ValueError, RecursionError):
        print("Receipt refused: invalid, unavailable or exceeds preview limits.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
