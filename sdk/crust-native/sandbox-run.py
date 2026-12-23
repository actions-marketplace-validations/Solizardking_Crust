"""Offline CLI for the Crust SDK sandbox.

Usage (from the repository root):

    python3 sdk/crust-native/sandbox-run.py SOURCE.crust FUNCTION '[ARGS]'
        [--fuel N] [--memory N] [--max-depth N]

ARGS is a JSON array of typed argument values (numbers are u64, true/false
are bool, strings are str), e.g. '[10000, 250]'. The run receipt (schema
crust/sdk-sandbox-receipt/v1) is printed to stdout. Exit status: 0 when the
run outcome is ok, 1 when it is a typed sandbox error, 2 for usage errors.
No network, files (beyond the named source), or environment are read by
the evaluated program; the receipt contains no timing or host data.
"""
import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from sandbox import run


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Run one Crust function under SDK sandbox limits.")
    parser.add_argument("source", help="path to a .crust source file")
    parser.add_argument("function", help="function name to run")
    parser.add_argument("args", nargs="?", default="[]",
                        help="JSON array of arguments (default '[]')")
    parser.add_argument("--fuel", type=int, default=100_000)
    parser.add_argument("--memory", type=int, default=10_000)
    parser.add_argument("--max-depth", type=int, default=100)
    ns = parser.parse_args(argv)
    try:
        source_text = Path(ns.source).read_text(encoding="utf-8")
    except OSError as exc:
        print(f"cannot read source: {exc}", file=sys.stderr)
        return 2
    try:
        args = json.loads(ns.args)
        if not isinstance(args, list):
            raise ValueError("ARGS must be a JSON array")
    except ValueError as exc:
        print(f"bad ARGS: {exc}", file=sys.stderr)
        return 2
    result = run(source_text, ns.function, args, fuel=ns.fuel,
                 memory=ns.memory, max_depth=ns.max_depth)
    print(json.dumps(result.receipt, sort_keys=True, indent=2))
    return 0 if result.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
