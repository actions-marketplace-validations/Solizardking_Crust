"""Re-run the repository's Crust program prover and compare an existing receipt."""
from __future__ import annotations

import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
REPOSITORY = ROOT.parents[1]
SOURCE = ROOT / "stake_plan.crust"
RECEIPT = ROOT / "proof-build" / "defai05_stake_plan.proof.json"


def main() -> int:
    try:
        sys.path.insert(0, str(REPOSITORY))
        source = SOURCE.read_text(encoding="utf-8")
        receipt = json.loads(RECEIPT.read_text(encoding="utf-8"))
        from verify.program import check_receipt

        differences = check_receipt(source, receipt)
    except (OSError, UnicodeError, json.JSONDecodeError, ImportError) as exc:
        print(f"REPLAY ERROR: {exc}", file=sys.stderr)
        return 2
    if differences:
        print("RECEIPT MISMATCH:")
        for difference in differences:
            print(f"- {difference}")
        return 1
    print("MATCHES: Crust independently re-proved the source and compared the saved proof receipt.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
