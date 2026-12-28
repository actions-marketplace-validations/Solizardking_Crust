"""Run DEFAI-04 fixtures through model and independent reference.

Usage:
    python3 research/defai/lp-accounting/run.py           # print receipts
    python3 research/defai/lp-accounting/run.py --check   # compare against
        the reference and the saved results.json, exit nonzero on mismatch
"""

import hashlib
import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from model import run_fixture          # noqa: E402
from reference import reference_fixture  # noqa: E402


def main():
    fixtures = json.loads((HERE / "fixtures.json").read_text())["fixtures"]
    results = []
    mismatches = 0
    for fixture in fixtures:
        got = run_fixture(fixture)
        want = reference_fixture(fixture)
        if got != want:
            mismatches += 1
            print(f"MISMATCH {fixture['name']}")
            print(" model    ", json.dumps(got, sort_keys=True))
            print(" reference", json.dumps(want, sort_keys=True))
        results.append(got)
    payload = {"fixtures": results}
    canonical = json.dumps(payload, indent=2, sort_keys=True) + "\n"
    digest = hashlib.sha256(canonical.encode()).hexdigest()
    if "--check" in sys.argv:
        saved = (HERE / "results.json").read_text()
        if saved != canonical:
            print("results.json does not match a fresh run")
            return 1
        if mismatches:
            print(f"{mismatches} fixture(s) disagree with the reference")
            return 1
        epochs = sum(len(r["epochs"]) for r in results)
        print(f"OK {len(results)} fixtures, {epochs} epochs, model matches "
              f"independent reference, results.json sha256 {digest}")
        return 0
    print(canonical, end="")
    print(f"# results sha256 {digest}", file=sys.stderr)
    return 1 if mismatches else 0


if __name__ == "__main__":
    raise SystemExit(main())
