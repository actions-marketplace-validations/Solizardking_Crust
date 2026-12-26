# SPDX-License-Identifier: Apache-2.0
"""Independent, schema-admitted records only. No Crust import, tag codec or digit fold."""
from decimal import Decimal, ROUND_HALF_UP
import json
import re


def canonical(record):
    return json.dumps(record, ensure_ascii=False, separators=(",", ":"),
                      sort_keys=True, allow_nan=False).encode("utf-8")


def rounded(bp):
    return int((Decimal(bp) / Decimal(100)).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def classify(step):
    pct, bp = step.get("percent"), step.get("bps")
    if "percent" not in step:
        state = "absent"
    else:
        state = "null" if pct is None else "integer"
    display = None if bp is None else rounded(bp)
    if pct is None or bp is None:
        relation = {(False, False): "neither-numeric", (True, False): "percent-only",
                    (False, True): "bps-only"}[pct is not None, bp is not None]
    elif Decimal(pct) == Decimal(bp) / 100:
        relation = "equal"
    elif display == pct:
        relation = "equal-after-rounding"
    else:
        relation = "different"
    return [state, display, relation]


def expected(record):
    """Return (wire bytes, independent audit columns) or None outside the local profile."""
    fee = record.get("platformFee", {})
    bounds = [(record["slippageBps"], 16), (record.get("contextSlot", 0), 64),
              (fee.get("feeBps", 0), 16)]
    values = [record[key] for key in ("inAmount", "outAmount", "otherAmountThreshold")]
    if "amount" in fee:
        values.append(fee["amount"])
    for step in record["routePlan"]:
        if step.get("percent") is not None:
            bounds.append((step["percent"], 8))
        bounds.append((step.get("bps", 0), 16))
        values.extend([step["swapInfo"]["inAmount"], step["swapInfo"]["outAmount"]])
    if any(type(n) is not int or n < 0 or n.bit_length() > bits for n, bits in bounds):
        return None
    if any(not re.fullmatch("[0-9]+", s) or int(s) >= 2**64 for s in values):
        return None
    return canonical(record), {
        "magnitudes": [str(int(s)) for s in values],
        "steps": [classify(s) for s in record["routePlan"]],
    }
