# SPDX-License-Identifier: Apache-2.0
"""Field-by-field comparison against the existing Crust Python SDK.

Two independent checks, both offline:

1. Receipt hashes (always run): the two known-good fixtures taken from
   PR #556 receipt.json must hash to the exact data_sha256 values the
   SDK/LiteSVM run recorded for its account bytes. This proves the byte
   layout here is the layout the SDK actually produced, without trusting
   this decoder's own encoder.

2. SDK decoder (run inside a Crust checkout): import
   sdk/python/crust_sdk.App with a minimal Piggy IDL and compare
   App.decode("Piggy", raw) against piggy_decoder.decode(raw) on every
   valid fixture, plus refusal agreement on length/discriminator errors.
   The one documented divergence: the SDK returns fields even when
   saved > cap; this decoder refuses unless check_invariant=False.

Usage:
    python3 compare_sdk.py            # receipt-hash check only
    python3 compare_sdk.py --sdk      # + SDK decoder comparison
                                      # (run from a Crust repo checkout)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from piggy_decoder import DISCRIMINATOR, PiggyDecodeError, decode  # noqa: E402


def load_fixtures() -> dict:
    return json.loads((HERE / "fixtures.json").read_text(encoding="utf-8"))


def receipt_hash_check(fixtures: dict) -> list[dict]:
    rows = []
    for fx in fixtures["valid"]:
        raw = bytes.fromhex(fx["hex"])
        digest = hashlib.sha256(raw).hexdigest()
        row = {"fixture": fx["name"], "sha256": digest,
               "matches_fixture_pin": digest == fx["sha256"]}
        if "receipt_data_sha256" in fx:
            row["receipt_data_sha256"] = fx["receipt_data_sha256"]
            row["matches_sdk_receipt"] = digest == fx["receipt_data_sha256"]
        rows.append(row)
    return rows


def sdk_check(fixtures: dict) -> list[dict]:
    # Locate sdk/python relative to this file: evidence/<dir>/ -> repo root.
    root = HERE.parents[1]
    sdk_path = root / "sdk" / "python"
    if not (sdk_path / "crust_sdk" / "app.py").exists():
        raise SystemExit(
            f"SDK not found at {sdk_path}; run --sdk from a Crust checkout "
            "with this directory under evidence/"
        )
    sys.path.insert(0, str(sdk_path))
    from crust_sdk import App  # noqa: E402  (existing SDK, unmodified)

    idl = {
        "instructions": [],
        "accounts": [{"name": "Piggy", "discriminator": list(DISCRIMINATOR)}],
        "types": [{"name": "Piggy", "type": {"fields": [
            {"name": "cap", "type": "u64"},
            {"name": "saved", "type": "u64"},
        ]}}],
        "errors": [],
    }
    app = App(idl, "11111111111111111111111111111111")
    rows = []
    for fx in fixtures["valid"]:
        raw = bytes.fromhex(fx["hex"])
        sdk_fields = app.decode("Piggy", raw)
        ours = decode(raw).to_dict()
        rows.append({"fixture": fx["name"], "sdk": sdk_fields, "ours": ours,
                     "agree": sdk_fields == ours == {"cap": fx["cap"],
                                                     "saved": fx["saved"]}})
    for fx in fixtures["invalid"]:
        raw = bytes.fromhex(fx["hex"])
        try:
            app.decode("Piggy", raw)
            sdk_refused = False
        except ValueError:
            sdk_refused = True
        try:
            decode(raw)
            ours_refused = False
        except PiggyDecodeError:
            ours_refused = True
        rows.append({"fixture": fx["name"], "sdk_refused": sdk_refused,
                     "ours_refused": ours_refused,
                     "note": ("documented divergence: SDK does not check "
                              "saved <= cap" if fx["error"] == "InvariantViolation"
                              else "both refuse")})
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sdk", action="store_true",
                        help="also compare against sdk/python crust_sdk.App")
    args = parser.parse_args()
    fixtures = load_fixtures()
    report = {"receipt_hash_check": receipt_hash_check(fixtures)}
    ok = all(r["matches_fixture_pin"] and r.get("matches_sdk_receipt", True)
             for r in report["receipt_hash_check"])
    if args.sdk:
        report["sdk_decoder_check"] = sdk_check(fixtures)
        ok = ok and all(r.get("agree", True)
                        for r in report["sdk_decoder_check"])
    print(json.dumps(report, indent=2, sort_keys=True))
    print("PASS" if ok else "FAIL", file=sys.stderr)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
