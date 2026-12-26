# SPDX-License-Identifier: Apache-2.0
"""Independent decimal/integer reference. No Crust import."""
from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_FLOOR
import json
import re

USD_MICRO = Decimal(1_000_000)
USD_NANO = Decimal(1_000_000_000)
PCT_E9 = Decimal(1_000_000_000)
CANON_DEC = re.compile(r"^(0|[1-9][0-9]*)(\.[0-9]+)?$")


def canonical(record: object) -> bytes:
    return json.dumps(record, ensure_ascii=False, separators=(",", ":"),
                      sort_keys=True, allow_nan=False).encode("utf-8")


def parse_decimal(text: str, max_places: int) -> Decimal:
    if not isinstance(text, str) or not CANON_DEC.fullmatch(text):
        raise ValueError("non-canonical decimal")
    if "." in text and len(text.split(".", 1)[1]) > max_places:
        raise ValueError("too many fractional digits")
    try:
        value = Decimal(text)
    except InvalidOperation as exc:
        raise ValueError("invalid decimal") from exc
    if value < 0:
        raise ValueError("negative")
    return value


def usd_to_micro(text: str) -> int:
    scaled = parse_decimal(text, 6) * USD_MICRO
    if scaled != scaled.to_integral_value():
        raise ValueError("micro remainder")
    value = int(scaled)
    if value >= 2**64:
        raise ValueError("exceeds u64")
    return value


def usd_to_nano(text: str) -> int:
    scaled = parse_decimal(text, 9) * USD_NANO
    if scaled != scaled.to_integral_value():
        raise ValueError("nano remainder")
    value = int(scaled)
    if value >= 2**64:
        raise ValueError("exceeds u64")
    return value


def pct_per_hour_to_rate_e9(text: str) -> int:
    # 0.001% per hour -> 10000 rate_e9. percent * 1e7 = rate_e9?  # pragma: allowlist secret
    # 0.001 percent = 0.001; rate fraction = 0.001 / 100 = 1e-5; * 1e9 = 10000.  # pragma: allowlist secret
    pct = parse_decimal(text, 9)
    rate = (pct / Decimal(100)) * PCT_E9
    if rate != rate.to_integral_value():
        raise ValueError("rate remainder")
    value = int(rate)
    if value >= 2**64:
        raise ValueError("exceeds u64")
    return value


def fee_micro(notional_micro: int, fee_bps: int) -> tuple[int, int]:
    product = notional_micro * fee_bps
    return product // 10000, product % 10000  # pragma: allowlist secret


def funding_micro_exact(notional_micro: int, rate_e9: int, seconds: int) -> int:
    return (notional_micro * rate_e9 * seconds) // (1_000_000_000 * 3600)  # pragma: allowlist secret


def funding_micro_twostep(notional_micro: int, rate_e9: int, seconds: int) -> int:
    hourly = (notional_micro * rate_e9) // 1_000_000_000
    return (hourly * seconds) // 3600  # pragma: allowlist secret


def display_cents(usd_micro: int) -> tuple[int, int]:
    return usd_micro // 10000, usd_micro % 10000  # pragma: allowlist secret


def field_state(record: dict, key: str) -> str:
    if key not in record:
        return "absent"
    return "null" if record[key] is None else "present"


def floor_decimal_usd(usd_micro: int) -> str:
    whole = Decimal(usd_micro) / USD_MICRO
    return str(whole.quantize(Decimal("0.000001"), rounding=ROUND_FLOOR))  # pragma: allowlist secret
