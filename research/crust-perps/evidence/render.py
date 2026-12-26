#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Render a static synthetic evidence view. No live data."""
from __future__ import annotations

import html
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import replay  # noqa: E402

OUT = Path(__file__).resolve().parent / "index.html"


def card(title: str, body: str) -> str:
    return f"<section class='card'><h2>{html.escape(title)}</h2>{body}</section>"


def main() -> int:
    tape = replay.load_json_bounded(ROOT / "fixtures" / "synthetic_tape.json")
    rec = replay.replay_tape(tape)
    if not rec["ok"]:
        raise SystemExit("synthetic tape replay failed")
    rows = "".join(
        f"<tr><td>{html.escape(k)}</td><td>{html.escape(str(v))}</td></tr>"
        for k, v in rec["final"].items()
    )
    provenance = "".join(
        f"<tr><td>{html.escape(k)}</td><td class='mono'>{html.escape(str(v))}</td></tr>"
        for k, v in rec["source"].items()
    )
    page = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Crust Perps synthetic evidence (offline)</title>
<style>
body{{margin:0;font:16px/1.5 system-ui,sans-serif;background:#0a0c10;color:#f4f6fc}}
main{{max-width:880px;margin:auto;padding:24px}}
.banner{{background:#3a2a00;color:#ffd166;padding:12px 16px;border-radius:10px;font-weight:700}}
.card{{background:#11151d;border:1px solid #30394a;border-radius:12px;padding:16px;margin:16px 0}}
table{{width:100%;border-collapse:collapse}}
td,th{{border-bottom:1px solid #30394a;padding:8px;text-align:left}}
.mono{{font-family:ui-monospace,Menlo,Consolas,monospace;font-size:13px;word-break:break-all}}
.muted{{color:#aeb8ca}}
</style>
</head>
<body>
<main>
<p class="banner">SYNTHETIC / OFFLINE — fictional market stats and mock receipts only. Not a live router, quote, custody record, return, or deployed-code proof.</p>
<h1>Crust Perps research evidence</h1>
<p class="muted">Market label <span class="mono">{html.escape(rec["market_id"])}</span>. All identifiers start with FICT:. Replay is local and deterministic.</p>
{card("Fictional book after replay", f"<table><tr><th>Field</th><th>Quote atoms</th></tr>{rows}</table><p>Events applied: {rec['events_applied']}. Receipt ok: {rec['ok']}.</p>")}
{card("Mock quote / fee / funding receipts", "<p>These figures come from the checked-in synthetic tape: 20 lots × 50 ticks, 25 bps fee, 2000 ppm funding. They are arithmetic examples, not quotes from any venue.</p><ul><li>Mock fee receipt: floor(1_000 × 25 / 10_000) = 2 quote atoms, remainder numerator 5000.</li><li>Mock funding receipt: floor(1_000 × 2000 / 1_000_000) = 2 quote atoms, remainder numerator 0.</li><li>Mock second fee: 10 lots × 40 ticks × 30 bps → 1 atom, remainder numerator 2000, short pays.</li></ul>")}
{card("Provenance", f"<table><tr><th>Label</th><th>Value</th></tr>{provenance}<tr><td>tape_sha256</td><td class='mono'>{html.escape(str(rec['artifact']['tape_sha256']))}</td></tr><tr><td>source vs model vs artifact</td><td>Source hashes identify .crust and integer_ref.py. The model label is offline-fictional-accounting. The artifact is this local replay receipt. None of these is a compiled sBPF proof.</td></tr></table>")}
{card("What this page does not show", "<ul><li>live_router: false</li><li>quote_validity: false</li><li>custody: false</li><li>returns: false</li><li>deployed_code_proof: false</li></ul>")}
</main>
</body>
</html>
"""
    OUT.write_text(page, encoding="utf-8")
    sidecar = Path(__file__).resolve().parent / "provenance.json"
    sidecar.write_text(json.dumps(rec, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"wrote {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
