"""Verify a local payment build and replay. Never authorize network deployment."""
import argparse
import hashlib
import json
from pathlib import Path

from native.payment_replay import ROOT, demo


def check(path, cluster):
    if cluster != "local":
        raise ValueError("Network release blocked. Fixture program IDs, synthetic state and "
                         "unverified executable. See native/PAYMENT.md")
    receipt = demo()
    if receipt != json.loads((ROOT / "native/receipts/payment.json").read_text()):
        raise ValueError("Fresh replay differs from pinned payment receipt")
    if hashlib.sha256(path.read_bytes()).hexdigest() != receipt["programs"]["vault"]["sha256"]:
        raise ValueError("Provided vault ELF differs from replay")
    return receipt


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("elf", type=Path)
    parser.add_argument("--cluster", required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(check(args.elf, args.cluster), indent=2))
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
