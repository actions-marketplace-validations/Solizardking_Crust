#!/bin/sh
# SPDX-License-Identifier: Apache-2.0
set -eu
cd "$(dirname "$0")/../../.."
pack=research/crust-perps
here=$pack/perps-02
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
python3 --version
python3 -B -m compiler check "$pack/models/accounting.crust"
python3 -B -m compiler check "$here/settlement.crust"
python3 -B "$pack/parity.py" > "$tmp/pricing.json"
cat "$tmp/pricing.json"
python3 -B -c '
import json, sys
report = json.load(sys.stdin)
if report["checked"] != report["named_cases"] + report["sweep_cases"]:
    sys.exit("pricing count must include each named case exactly once")
' < "$tmp/pricing.json"
python3 -B "$here/verify_settlement.py" > "$tmp/results.json"
cmp "$here/results.json" "$tmp/results.json"
sha256sum "$tmp/results.json" | cut -d ' ' -f 1
echo "PERPS-02: replay matches results.json byte for byte"
