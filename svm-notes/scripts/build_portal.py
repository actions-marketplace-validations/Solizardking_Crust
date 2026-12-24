"""Generate public research portal from curated local evidence. No network."""
from pathlib import Path
import argparse
import html
import json

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "site/research.html"
esc = html.escape

def build():
    registry = json.loads((ROOT / "svm-notes/registry/index.json").read_bytes())
    wave = json.loads((ROOT / "svm-notes/research-wave.json").read_bytes())
    ledger = json.loads((ROOT / "bounties/ledger.json").read_bytes())
    notes = []
    for r in registry["notes"]:
        base = "https://github.com/Solizardking/Crust/blob/" + r["source_commit"] + "/svm-notes/notes/" + r["directory"] + "/"
        receipt = ('<a href="' + esc(base + r["receipt"]["path"]) + '">Receipt ↗</a>') if r["receipt"] else ""
        notes.append(f'<article class="card searchable"><small>{esc(r["id"])} · {esc(r["verification_status"].replace("_"," "))}</small><h3>{esc(r["title"])}</h3><p>{esc(" ".join(r["limitations"]))}</p><p><a href="{esc(base+"README.md")}">Pinned paper ↗</a> {receipt}</p></article>')
    waves = []
    for r in wave["slots"]:
        waves.append(f'<article class="card searchable"><small>{esc(r["slot_id"])} · {esc(r["review_status"].replace("_"," "))}</small><h3>{esc(r["title"])}</h3><p>Contributor: {esc(r["contributor"])} · 0.25 SOL commitment</p><a href="{esc(r["issue_url"])}">Issue ↗</a> <a href="{esc(r["activation_url"])}">Activation ↗</a></article>')
    counts = {s:sum(x["status"]==s for x in ledger["slots"]) for s in ("open","active","accepted","paid")}
    total = sum(x["reward_sol"] for x in ledger["slots"])
    return f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Crust Research Lab</title><link rel="stylesheet" href="/research.css"><script src="/research.js" defer></script></head>
<body><main><nav><a href="https://crust.trade">🦞 CRUST</a><a href="https://bounty.crust.trade">Bounties</a><a href="https://crust.trade/mcp-portal.html">Agent tools</a></nav><header><p class="eyebrow">OPEN SOURCE / SVM NOTES</p><h1>Evidence before<br><span>assurance.</span></h1><p>Browse research, pinned artifacts and independent review status. One community, reproducible findings.</p><div class="metrics"><div><strong>{len(registry["notes"])}</strong><span>Indexed notes</span></div><div><strong>{len(ledger["slots"])}</strong><span>Bounty slots</span></div><div><strong>{total:.2f} SOL</strong><span>Committed, not escrowed</span></div></div></header>
<section><h2>Research library</h2><label for="search">Search notes and contributors</label><input id="search" type="search" placeholder="Try numerical or receipt" autocomplete="off"><p id="search-status" aria-live="polite"></p><div class="grid">{''.join(notes)}</div></section>
<section><h2>Research wave</h2><p>Public contribution records, not proof certifications. See the issue for latest status.</p><div class="grid">{''.join(waves)}</div></section>
<section><h2>Community bounty board</h2><p>{counts["open"]} open · {counts["active"]} active or conditional · {counts["accepted"]} accepted · {counts["paid"]} paid at the bundled snapshot. Live status may differ.</p><a href="https://bounty.crust.trade">Open live board ↗</a></section>
<section><h2>Connect an agent</h2><p>Use the existing public MCP endpoint. Discover read-only research tools and scope-labeled evidence.</p><code>https://crust.trade/mcp</code><p><a href="/crust-mcp.json" download>Download MCP configuration ↗</a> · <a href="https://crust.trade/SKILL.md">Agent guide ↗</a></p></section>
<footer>Research preview. No wallet, signing, deployment or payout operations. Independent review and source-level claims are distinct from runtime assurance. <a href="https://github.com/Solizardking/Crust/tree/main/svm-notes">Source ↗</a></footer></main></body></html>
'''

def main():
    p=argparse.ArgumentParser();p.add_argument('--check',action='store_true');args=p.parse_args()
    content=build()
    if args.check:
        if OUT.read_text(encoding='utf-8')!=content:raise SystemExit('Portal is stale')
        print('Portal byte-identical')
    else:OUT.write_text(content,encoding='utf-8')
if __name__=='__main__':main()
