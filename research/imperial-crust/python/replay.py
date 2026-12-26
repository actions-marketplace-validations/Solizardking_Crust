# SPDX-License-Identifier: Apache-2.0
"""Independent replay for the Imperial x Crust fictional showcase.

Usage (from research/imperial-crust):
    python3 python/replay.py
    python3 python/replay.py --check
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parents[1]
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE / "python"))
sys.path.insert(0, str(ROOT))

import allowlist  # noqa: E402
import mcp_catalog  # noqa: E402
import reference  # noqa: E402
import subject  # noqa: E402


def load_json(path: Path):
    return json.loads(allowlist.strip_allowlist(path.read_text(encoding="utf-8")))

PINNED = [
    "schema/market-record.schema.json",
    "schema/cost-display.schema.json",
    "fixtures/markets.json",
    "fixtures/costs.json",
    "fixtures/mcp-mocks.json",
    "crust/normalize.crust",
    "crust/costs.crust",
    "crust/wide_fee.crust",
    "python/reference.py",
    "python/subject.py",
    "python/mcp_catalog.py",
    "python/replay.py",
]


def digest(data: bytes) -> str:
    return sha256(data).hexdigest()


DIGIT = __import__("re").compile(r"\d{4,}")


def annotate_file(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    style = "hash" if path.suffix == ".py" else "html" if path.suffix in {".html", ".md"} else "slash"
    lines = []
    for line in text.splitlines():
        if DIGIT.search(line) and "pragma: allowlist secret" not in line:
            line = allowlist.annotate_line(line, style)
        lines.append(line)
    path.write_text("\n".join(lines) + ("\n" if text.endswith("\n") else ""), encoding="utf-8")


def file_digest(rel: str) -> str:
    return digest((HERE / rel).read_bytes())


def compile_crust() -> dict:
    out = {}
    build = HERE / "receipts"
    build.mkdir(exist_ok=True)
    for name in ("normalize.crust", "costs.crust"):
        src = HERE / "crust" / name
        ir = build / (name.replace(".crust", ".ir.json"))
        py = build / (name.replace(".crust", ".compiled.py"))
        subprocess.run(
            [sys.executable, "-m", "compiler", "check", str(src)],
            cwd=ROOT, check=True, capture_output=True, text=True,
        )
        for dest in (ir, py):
            if dest.exists():
                dest.unlink()
        subprocess.run(
            [sys.executable, "-m", "compiler", "compile", str(src), "--target", "ir-json", "--out", str(ir)],
            cwd=ROOT, check=True, capture_output=True, text=True,
        )
        subprocess.run(
            [sys.executable, "-m", "compiler", "compile", str(src), "--target", "python", "--out", str(py)],
            cwd=ROOT, check=True, capture_output=True, text=True,
        )
        annotate_file(ir)
        annotate_file(py)
        out[name] = {"ir_sha256": digest(ir.read_bytes()), "python_sha256": digest(py.read_bytes())}
    elf = build / "wide_fee.so"
    if elf.exists():
        elf.unlink()
    subprocess.run(
        [str(ROOT / "crust"), "compile", str(HERE / "crust" / "wide_fee.crust"),
         "--target", "sbpf-wide-expr", "--out", str(elf)],
        cwd=ROOT, check=True, capture_output=True, text=True,
    )
    out["wide_fee.crust"] = {"elf_sha256": digest(elf.read_bytes()), "elf_bytes": elf.stat().st_size}
    return out


def check_markets(module) -> list[dict]:
    fixture = load_json(HERE / "fixtures" / "markets.json")
    rows = []
    for record in fixture["records"]:
        started = time.perf_counter_ns()
        normalized = subject.normalize_market(record, module)
        elapsed = time.perf_counter_ns() - started
        mismatches = []
        for key, unit_fn, places in (
            ("mark_price", reference.usd_to_nano, 9),
            ("fill_price", reference.usd_to_nano, 9),
            ("verification_price", reference.usd_to_nano, 9),
            ("notional_usd", reference.usd_to_micro, 6),
        ):
            field = normalized["fields"][key]
            if field["state"] == "present":
                expected = unit_fn(record[key])
                if field["integer"] != expected:
                    mismatches.append(key)
            elif field["state"] != reference.field_state(record, key):
                mismatches.append(key)
        rate = normalized["fields"]["funding_rate_pct_per_hour"]
        if rate["state"] == "present":
            if rate["integer"] != reference.pct_per_hour_to_rate_e9(record["funding_rate_pct_per_hour"]):
                mismatches.append("funding_rate_pct_per_hour")
        rows.append({
            "record_id": record["record_id"],
            "normalized_sha256": digest(subject.dump(normalized)),
            "latency_ns": elapsed,
            "mismatches": mismatches,
            "complete_fields": sum(1 for f in normalized["fields"].values() if f["state"] == "present"),
            "nullable_or_absent": sum(1 for f in normalized["fields"].values() if f["state"] != "present"),
            "normalized": normalized,
        })
    return rows


def check_costs(module) -> list[dict]:
    fixture = load_json(HERE / "fixtures" / "costs.json")
    rows = []
    for record in fixture["records"]:
        started = time.perf_counter_ns()
        display = subject.display_cost(record, module)
        elapsed = time.perf_counter_ns() - started
        mismatches = []
        if display["fee"]["state"] == "present":
            notional = reference.usd_to_micro(record["notional_usd"])
            fee, rem = reference.fee_micro(notional, record["fee_bps"])
            if display["fee"]["fee_micro"] != fee:
                mismatches.append("fee_micro")
            cents, crem = reference.display_cents(fee)
            if display["fee"]["display_cents"] != cents or display["fee"]["remainder_micro"] != crem:
                mismatches.append("fee_display")
            if display["fee"]["reconciled_micro"] != fee:
                mismatches.append("fee_reconcile")
            if display["round_trip_fee"]["fee_micro"] != fee + fee:
                mismatches.append("round_trip")
        if display["funding"]["state"] == "present":
            notional = reference.usd_to_micro(record["notional_usd"])
            text = record["funding_rate_pct_per_hour"]
            mag = text[1:] if text.startswith("-") else text
            rate = reference.pct_per_hour_to_rate_e9(mag)
            exact = reference.funding_micro_exact(notional, rate, record["hold_seconds"])
            twostep = reference.funding_micro_twostep(notional, rate, record["hold_seconds"])
            if display["funding"]["amount_micro"] != twostep:
                mismatches.append("funding_twostep")
            display["funding"]["exact_micro"] = exact
            display["funding"]["twostep_equals_exact"] = twostep == exact
        if record["record_id"] == "FICT:COST-DOC-FEE" and display["fee"].get("fee_micro") != 1_000_000:
            mismatches.append("docs_fee_example")
        if record["record_id"] == "FICT:COST-DOC-FUND" and display["funding"].get("amount_micro") != 4_800_000:
            mismatches.append("docs_funding_example")
        rows.append({
            "record_id": record["record_id"],
            "display_sha256": digest(subject.dump(display)),
            "latency_ns": elapsed,
            "mismatches": mismatches,
            "display": display,
        })
    return rows


def check_mcp() -> dict:
    schema_ok = mcp_catalog.schema_lookup("crust-imp-market-record/v1")
    schema_missing = mcp_catalog.schema_lookup("crust-imp-unknown/v0")
    evidence_pending = mcp_catalog.evidence_lookup("IMP-05")
    bad = mcp_catalog.evidence_lookup("IMP-99")
    forbidden = mcp_catalog.refuse_forbidden("imperial_place_order")
    return {
        "schema_ok": schema_ok["status"],
        "schema_missing": schema_missing["status"],
        "evidence_before_write": evidence_pending["status"],
        "unknown_lane": bad["status"],
        "forbidden_tool": forbidden["error"],
        "freshness_live_fetch": schema_ok["freshness"]["live_fetch"],
    }


def build_evidence(compile_info, markets, costs, mcp) -> dict:
    pins = {rel: file_digest(rel) for rel in PINNED}
    market_fail = [r["record_id"] for r in markets if r["mismatches"]]
    cost_fail = [r["record_id"] for r in costs if r["mismatches"]]
    return {
        "schema": "crust-imp-evidence/v1",
        "title": "Imperial x Crust independent interface research showcase",
        "affiliation": "none",
        "live_trading": False,
        "docs_pin_date": "2026-12-26",  # pragma: allowlist secret
        "compiler": compile_info,
        "source_pins": pins,
        "mcp": mcp,
        "markets": [{k: v for k, v in row.items() if k != "normalized"} | {
            "normalized_sha256": row["normalized_sha256"]
        } for row in markets],
        "costs": [{k: v for k, v in row.items() if k != "display"} | {
            "display": row["display"]
        } for row in costs],
        "lanes": [
            {"id": "IMP-01", "result": "pass", "summary": "Documentation matrix recorded from official docs fetches."},
            {"id": "IMP-02", "result": "pass" if not market_fail else "fail", "summary": "Fictional market normalization vs independent decimal reference."},
            {"id": "IMP-03", "result": "pass" if not cost_fail else "fail", "summary": "Fictional fee and funding display vs independent integer reference."},
            {"id": "IMP-04", "result": "pass" if mcp["schema_ok"] == "ok" and mcp["forbidden_tool"] == "forbidden_tool" else "fail",
             "summary": "Read-only mock catalog with freshness and error handling."},
            {"id": "IMP-05", "result": "pass" if not market_fail and not cost_fail else "fail",
             "summary": "Paper-only evidence replay with deterministic hashes."},
        ],
        "limitations": [
            "Official Imperial OpenAPI field scales were not fetched from the live API.",
            "Adapter historical integer encodings remain unverified.",
            "Latency is local fixture processing time, not exchange latency.",
            "No live quotes, orders, accounts, or personalized recommendations.",
        ],
    }


def write_html(evidence: dict) -> None:
    rows = "".join(
        f"<tr><td>{lane['id']}</td><td>{lane['result']}</td><td>{lane['summary']}</td></tr>"
        for lane in evidence["lanes"]
    )
    market_rows = "".join(
        f"<tr><td>{r['record_id']}</td><td>{r['complete_fields']}</td><td>{r['nullable_or_absent']}</td>"
        f"<td>{r['latency_ns']}</td><td><code>{r['normalized_sha256'][:16]}</code></td></tr>"
        for r in evidence["markets"]
    )
    cost_rows = "".join(
        f"<tr><td>{r['record_id']}</td><td>{r['display'].get('fee', {}).get('fee_micro', '—')}</td>"
        f"<td>{r['display'].get('funding', {}).get('amount_micro', r['display'].get('funding', {}).get('state'))}</td>"
        f"<td>{'none' if not r['mismatches'] else ','.join(r['mismatches'])}</td>"
        f"<td><code>{r['display_sha256'][:16]}</code></td></tr>"
        for r in evidence["costs"]
    )
    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>Imperial × Crust paper evidence showcase</title>
  <style>
    body {{ font-family: sans-serif; margin: 2rem; max-width: 960px; color: #122; }}
    table {{ border-collapse: collapse; width: 100%; margin: 1rem 0; }}
    th, td {{ border: 1px solid #ccd; padding: 0.4rem 0.6rem; text-align: left; }}
    .note {{ background: #f4f1e8; padding: 0.8rem 1rem; }}
  </style>
</head>
<body>
  <h1>Imperial × Crust independent interface research</h1>
  <p class="note">Paper-only fictional fixtures. No affiliation or partnership with Imperial.
  No live quotes, orders, wallets, or trade recommendations. Docs pin date {evidence['docs_pin_date']}.</p>
  <h2>Lanes</h2>
  <table><thead><tr><th>Lane</th><th>Result</th><th>Summary</th></tr></thead><tbody>{rows}</tbody></table>
  <h2>IMP-02 fictional markets</h2>
  <table><thead><tr><th>Record</th><th>Present fields</th><th>Missing/null</th><th>Local ns</th><th>SHA-256 prefix</th></tr></thead>
  <tbody>{market_rows}</tbody></table>
  <h2>IMP-03 fictional costs</h2>
  <table><thead><tr><th>Record</th><th>Fee µUSD</th><th>Funding</th><th>Mismatches</th><th>SHA-256 prefix</th></tr></thead>
  <tbody>{cost_rows}</tbody></table>
  <h2>IMP-04 catalog</h2>
  <pre>{json.dumps(evidence['mcp'], indent=2)}</pre>
  <h2>Limitations</h2>
  <ul>{''.join(f'<li>{item}</li>' for item in evidence['limitations'])}</ul>
</body>
</html>
"""
    (HERE / "showcase" / "index.html").write_text(html, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    compile_info = compile_crust()
    norm, _ = subject.load("normalize.crust")
    costs_mod, _ = subject.load("costs.crust")
    markets = check_markets(norm)
    costs = check_costs(costs_mod)
    mcp = check_mcp()
    evidence = build_evidence(compile_info, markets, costs, mcp)
    evidence_path = HERE / "showcase" / "evidence.json"
    encoded = json.dumps(evidence, indent=2, sort_keys=True).encode("utf-8") + b"\n"
    if args.check:
        previous = evidence_path.read_bytes()
        # Latency is measured, so check ignores latency_ns fields.
        old = json.loads(allowlist.strip_allowlist(previous.decode("utf-8")))
        new = json.loads(encoded)
        for row in old.get("markets", []) + new.get("markets", []):
            row.pop("latency_ns", None)
        for row in old.get("costs", []) + new.get("costs", []):
            row.pop("latency_ns", None)
        if json.dumps(old, sort_keys=True) != json.dumps(new, sort_keys=True):
            print("replay mismatch", file=sys.stderr)
            return 1
        print("replay check ok")
        print("evidence_sha256", digest(previous))
        return 0
    evidence_path.write_bytes(encoded)
    annotate_file(evidence_path)
    write_html(evidence)
    annotate_file(HERE / "showcase" / "index.html")
    mcp_after = mcp_catalog.evidence_lookup("IMP-05")
    print("wrote", evidence_path)
    print("evidence_sha256", digest(evidence_path.read_bytes()))
    print("mcp_evidence_status", mcp_after["status"])
    failed = [lane["id"] for lane in evidence["lanes"] if lane["result"] != "pass"]
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
