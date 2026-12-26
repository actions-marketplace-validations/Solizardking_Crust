#!/bin/sh
# SPDX-License-Identifier: Apache-2.0
set -eu
ROOT=$(CDPATH= cd -- "$(dirname "$0")" && pwd)
REPO=$(CDPATH= cd -- "$ROOT/../.." && pwd)
cd "$REPO"
python3 -m compiler check research/crust-perps/models/accounting.crust
python3 -m compiler check research/crust-perps/models/events.crust
python3 -m compiler check research/crust-perps/models/fee_floor_wide.crust
python3 -m compiler check research/crust-perps/models/funding_floor_wide.crust
python3 research/crust-perps/abi/export_idl.py >/dev/null
python3 research/crust-perps/parity.py >/tmp/crust-perps-parity.json
python3 research/crust-perps/replay.py >/tmp/crust-perps-replay.json
python3 research/crust-perps/replay.py --negative >/tmp/crust-perps-negative.json
python3 research/crust-perps/bench.py --smoke >/tmp/crust-perps-bench.json
python3 research/crust-perps/evidence/render.py
python3 research/crust-perps/test_perps.py
echo "crust-perps checks passed"
