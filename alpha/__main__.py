"""Train, verify and resume proof-carrying checkpoints with no network."""
import argparse
import json
from pathlib import Path
from .engine import Run, MAX_FILE, canonical, decode, digest, encode, produce, read_small, verify_chain, zero


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("dataset", type=Path)
    p.add_argument("--segment", nargs=2, action="append", default=[],
                   metavar=("CHECKPOINT", "RECEIPT"), help="prior segments in order from genesis")
    sub = p.add_subparsers(dest="mode", required=True)
    train = sub.add_parser("train")
    train.add_argument("--steps", type=int, required=True)
    train.add_argument("--out-dir", type=Path, required=True)
    sub.add_parser("verify")
    a = p.parse_args(argv)
    try:
        run = Run.from_object(json.loads(read_small(a.dataset)))
        if len(a.segment) > 256:
            raise ValueError("segment count exceeds CLI profile")
        if a.mode == "verify" and not a.segment:
            raise ValueError("supply at least one segment to verify")
        chain = ((read_small(checkpoint), json.loads(read_small(receipt)))
                 for checkpoint, receipt in a.segment)
        parent = verify_chain(run, chain)
        if a.mode == "verify":
            print(json.dumps({"verified": True, "scope": "explicit training replay",
                              "step": decode(run, parent)[0], "checkpoint_sha256": digest(parent)}))
            return 0
        after, report = produce(run, parent, a.steps)
        receipt = canonical(report) + b"\n"
        if len(receipt) > MAX_FILE:
            raise ValueError("receipt too large; use a shorter segment")
        a.out_dir.mkdir(exist_ok=False)
        (a.out_dir / "checkpoint.bin").write_bytes(after)
        (a.out_dir / "receipt.json").write_bytes(receipt)
        print(json.dumps({"step": decode(run, after)[0], "checkpoint_sha256": digest(after),
                          "scope": "candidate transcript; run verify for an independent replay"}))
        return 0
    except (ValueError, OSError, TypeError) as e:
        p.exit(2, f"crust-alpha: {e}\n")


if __name__ == "__main__":
    raise SystemExit(main())
