# SPDX-License-Identifier: Apache-2.0
"""Read-only schema and evidence lookup over bundled fictional snapshots."""
from __future__ import annotations

from hashlib import sha256
from pathlib import Path
import json
import allowlist

HERE = Path(__file__).resolve().parents[1]
REPO = HERE.parents[1]
ALLOWED_SCHEMAS = {
    "crust-imp-market-record/v1": HERE / "schema" / "market-record.schema.json",
    "crust-imp-cost-display/v1": HERE / "schema" / "cost-display.schema.json",
    "crust-perps-accounting-record/v1": REPO / "research" / "crust-perps" / "schemas" / "accounting-record.schema.json",
}
ALLOWED_LANES = {"IMP-01", "IMP-02", "IMP-03", "IMP-04", "IMP-05"}
FORBIDDEN = (
    "account", "credential", "wallet", "order", "route", "routing", "sign", "secret",
    "jwt", "private", "withdraw", "deposit",
)


def _read(path: Path) -> bytes | None:
    try:
        return path.read_bytes()
    except OSError:
        return None


def _object(raw: bytes | None) -> dict:
    if raw is None:
        return {}
    try:
        value = json.loads(allowlist.strip_allowlist(raw.decode("utf-8")))
    except (ValueError, RecursionError):
        return {}
    return value if isinstance(value, dict) else {}


def _snapshot() -> tuple[dict, bytes | None]:
    # Hash exactly the bytes used for lane lookup, even during a replay write.
    raw = _read(HERE / "showcase" / "evidence.json")
    mocks = _object(_read(HERE / "fixtures" / "mcp-mocks.json"))
    meta = mocks.get("freshness")
    date = meta.get("docs_pin_date") if isinstance(meta, dict) else None
    freshness = {
        "mode": "bundled_snapshot",
        "live_fetch": False,
        "live_api_called": False,
        "docs_pin_date": date if isinstance(date, str) else None,
        "evidence_sha256": sha256(raw).hexdigest() if raw is not None else None,
        "status_meaning": "bundled snapshot; not a live Imperial or Crust hosted fetch",
    }
    return {"freshness": freshness, "live_api_called": False}, raw


def schema_lookup(schema_id: str) -> dict:
    base, _ = _snapshot()
    if not isinstance(schema_id, str) or not schema_id.strip() or len(schema_id) > 64:
        return {**base, "status": "error", "error": "invalid_schema_id"}
    path = ALLOWED_SCHEMAS.get(schema_id)
    if path is None:
        return {**base, "status": "not_found", "schema_id": schema_id}
    raw = _read(path)
    schema = _object(raw)
    props = schema.get("properties")
    tag = props.get("schema") if isinstance(props, dict) else None
    if raw is None or not isinstance(tag, dict) or tag.get("const") != schema_id:
        return {**base, "status": "unavailable", "schema_id": schema_id}
    return {
        **base,
        "status": "ok",
        "schema_id": schema_id,
        "sha256": sha256(raw).hexdigest(),
        "schema": schema,
    }


def evidence_lookup(lane: str) -> dict:
    base, raw = _snapshot()
    if not isinstance(lane, str) or lane not in ALLOWED_LANES:
        return {**base, "status": "error", "error": "unknown_lane"}
    data = _object(raw)
    rows = data.get("lanes")
    unavailable = {**base, "status": "unavailable", "lane": lane}
    if data.get("schema") != "crust-imp-evidence/v1" or not isinstance(rows, list):
        return unavailable
    found = None
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("id"), str):
            return unavailable
        if row["id"] != lane:
            continue
        if found is not None or row.get("result") not in ("pass", "fail") or not isinstance(row.get("summary"), str):
            return unavailable
        found = {key: row[key] for key in ("id", "result", "summary")}
    if found is None:
        return {**base, "status": "not_found", "lane": lane}
    return {**base, "status": "ok", "lane": found}


def refuse_forbidden(name: str) -> dict:
    lowered = name.casefold() if isinstance(name, str) else ""
    forbidden = any(token in lowered for token in FORBIDDEN)
    return {"status": "error", "error": "forbidden_tool" if forbidden else "unknown_tool"}
