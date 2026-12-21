"""Prepare a non-executable review record. No wallet, RPC, or transfer code."""
import argparse
import hashlib
import json
from pathlib import Path
import re

ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
FIELDS = {"id", "status", "network", "treasury", "recipient", "lamports",
          "submission_sha256", "review_commit"}


def address(value):
    if type(value) is not str or not 32 <= len(value) <= 44:
        raise ValueError("Expected a public Solana address")
    n = 0
    for c in value:
        if c not in ALPHABET:
            raise ValueError("Invalid public address encoding")
        n = n * 58 + ALPHABET.index(c)
    leading = len(value) - len(value.lstrip("1"))
    if leading + (n.bit_length() + 7) // 8 != 32 or not n:
        raise ValueError("Expected a nonzero 32-byte public address")


def prepare(raw, expected_digest):
    if len(raw) > 4096 or hashlib.sha256(raw).hexdigest() != expected_digest:
        raise ValueError("Claim file size or digest mismatch")

    def members(items):
        result = {}
        for k, v in items:
            if k in result:
                raise ValueError("Duplicate claim field")
            result[k] = v
        return result

    data = json.loads(raw, object_pairs_hook=members)
    if type(data) is not dict or set(data) != FIELDS:
        raise ValueError("Unexpected claim fields")
    if (data["id"] != "CRUST-REPLAY-01" or data["status"] != "reviewed"
            or data["network"] != "mainnet-beta"):
        raise ValueError("Bounty, review status or network does not match")
    if type(data["lamports"]) is not int or data["lamports"] != 694_200_000:
        raise ValueError("Amount must equal the single 694,200,000-lamport award")
    for k, length in (("submission_sha256", 64), ("review_commit", 40)):
        if type(data[k]) is not str or not re.fullmatch(r"[0-9a-f]{%d}" % length, data[k]):
            raise ValueError("Invalid evidence digest or review commit")
    address(data["treasury"])
    address(data["recipient"])
    if data["treasury"] == data["recipient"]:
        raise ValueError("Treasury and recipient must differ")
    return {"schema": "crust/bounty-payout-review/v1", **data,
            "claim_sha256": expected_digest, "chain_checked": False,
            "funding_checked": False, "duplicate_payout_checked": False,
            "reviewer_approval_verified": False, "signed": False, "broadcast": False,
            "scope": "format and digest only; sponsor must recheck and sign manually"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        with args.manifest.open("rb") as f:
            record = prepare(f.read(4097), args.sha256)
        with args.out.open("x", encoding="utf-8") as f:
            json.dump(record, f, indent=2, sort_keys=True)
            f.write("\n")
    except (ValueError, OSError) as exc:
        parser.exit(2, f"Bounty preparation refused: {exc}\n")


if __name__ == "__main__":
    main()
