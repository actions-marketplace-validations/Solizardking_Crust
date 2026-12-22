"""CLI: ``python3 -m conformance.pq [run|fetch|verify-vectors] ...``."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import SCHEMES
from . import vectors as V

RESULTS_DIR = Path(__file__).resolve().parent / "results"


def _print_summary(name, doc):
    print(f"{name}: {doc['status']}  ({doc['vector_set']} vectors)")
    for impl in doc["implementations"]:
        t = impl["totals"]
        line = f"  {impl['name']:<14} {impl['status']:<12} " + " ".join(f"{k}={v}" for k, v in t.items())
        print(line + (f"  -- {impl['reason']}" if impl.get("reason") else ""))


def cmd_run(args) -> int:
    from .runner import run_all
    schemes = SCHEMES if "all" in args.scheme else tuple(args.scheme)
    docs = run_all(schemes, full=args.full, rust_bin=args.rust_bin,
                   use_rust=not args.no_rust, allow_unpinned=args.allow_unpinned)
    out = Path(args.out) if args.out else RESULTS_DIR
    if not args.no_write:
        out.mkdir(parents=True, exist_ok=True)
    for name, doc in docs.items():
        _print_summary(name, doc)
        if not args.no_write:
            (out / f"{name}.json").write_text(json.dumps(doc, indent=2) + "\n")
    if not args.no_write:
        print(f"results written to {out}")
    return 1 if any(d["status"] == "failed" for d in docs.values()) else 0


def cmd_fetch(args) -> int:
    from .fetch import main
    return main(args)


def cmd_verify_vectors(args) -> int:
    manifest = V.load_manifest()
    ok = True
    for item in manifest["vectors"]:
        try:
            V.read_subset_bytes(item)
            print(f"  ok       {item['id']}  {item['subset']['sha256']}")
        except V.VectorError as exc:
            print(f"  FAILED   {exc}")
            ok = False
    return 0 if ok else 1


def build_parser():
    p = argparse.ArgumentParser(prog="python3 -m conformance.pq",
                                description="PQ signature conformance against public NIST vectors")
    sub = p.add_subparsers(dest="command")
    r = sub.add_parser("run", help="run scheme tracks (default)")
    r.add_argument("--scheme", nargs="+", default=["all"], choices=[*SCHEMES, "all"])
    r.add_argument("--full", action="store_true", help="use the full fetched vector set")
    r.add_argument("--out", help="results directory (default conformance/pq/results)")
    r.add_argument("--no-write", action="store_true", help="print the summary only")
    r.add_argument("--no-rust", action="store_true", help="do not build/run the Rust harness")
    r.add_argument("--rust-bin", help="prebuilt harness binary (else cargo builds it)")
    r.add_argument("--allow-unpinned", action="store_true",
                   help="run cryptography even if it is not the requirements-pq.txt pin")
    r.set_defaults(func=cmd_run)
    f = sub.add_parser("fetch", help="download and hash-check the full vector set")
    f.add_argument("--force", action="store_true")
    f.add_argument("--check-subset", action="store_true",
                   help="rebuild each subset from the full file and compare")
    f.add_argument("--only", nargs="*")
    f.set_defaults(func=cmd_fetch)
    v = sub.add_parser("verify-vectors", help="check vendored subset hashes")
    v.set_defaults(func=cmd_verify_vectors)
    return p


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0].startswith("-"):
        argv = ["run", *argv]
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
