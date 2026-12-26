"""Generate public research portal from curated local evidence. No network."""
from pathlib import Path
import argparse
import html
import json
import sys
import build_catalog

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "site/research.html"
sys.path.insert(0, str(ROOT / "scripts"))
import evidence_catalog  # noqa: E402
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
    catalog = build_catalog.build()
    evidence = evidence_catalog.build()
    bounties = []
    for r in catalog["slots"]:
        refs = " ".join(f'<a href="{esc(x)}">Record ↗</a>' for x in r["references"])
        bounties.append(f'<article class="card searchable"><small>{esc(r["slot_id"])} · {esc(r["status"])}</small><h3>{esc(r["title"])}</h3><p>{esc(r["contributor"] or "Unassigned")} · {r["reward_sol"]:.2f} SOL commitment</p><a href="{esc(r["issue_url"])}">Bounty ↗</a> {refs}</article>')
    counts = {s:sum(x["status"]==s for x in ledger["slots"]) for s in ("open","active","accepted","paid")}
    metrics = "".join(f'<div><strong>{v["count"]}</strong><span>{v["label"]}</span></div>' for v in evidence["levels"].values())
    total = sum(x["reward_sol"] for x in ledger["slots"])
    return f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Crust Research Lab</title><link rel="stylesheet" href="/research.css"><script src="/research.js" defer></script></head>
<body><main><nav><a href="https://crust.trade">🦞 CRUST</a><a href="https://bounty.crust.trade">Bounties</a><a href="/contributors.html">Contributors</a><a href="https://crust.trade/mcp-portal.html">Agent tools</a></nav><header><p class="eyebrow">OPEN SOURCE / SVM NOTES</p><h1>Evidence before<br><span>assurance.</span></h1><p>What we've tested or proved, who checked it, and what's still a prototype.</p><div class="metrics">{metrics}</div></header>
<section><label for="search">Search this page</label><input id="search" type="search" placeholder="Try Bitcoin or a contributor's name" autocomplete="off"><p id="search-status" aria-live="polite"></p></section>
<section id="evidence"><h2>Evidence</h2><p>{evidence_catalog.stamp(evidence)}</p><p>A level says who checked a result. It isn't an audit.</p>{evidence_catalog.groups(evidence)}</section>
<section><h2>Research notes</h2><div class="grid">{''.join(notes)}</div></section>
<section><h2>Research wave</h2><p>Public contribution records, not proof certifications. See the issue for latest status.</p><div class="grid">{''.join(waves)}</div></section>
<section><h2>Community bounty board</h2><p>{len(ledger["slots"])} slots, {total:.2f} SOL committed and not escrowed. {counts["open"]} open · {counts["active"]} active or conditional · {counts["accepted"]} accepted · {counts["paid"]} paid at the bundled snapshot. Live status may differ.</p><a href="https://bounty.crust.trade">Open live board ↗</a><div class="grid">{''.join(bounties)}</div></section><!-- pragma: allowlist secret -->
<section><h2>Connect an agent</h2><p>Use the existing public MCP endpoint. Discover read-only research tools and scope-labeled evidence.</p><code>https://crust.trade/mcp</code><p><a href="/crust-mcp.json" download>Download MCP configuration ↗</a> · <a href="https://crust.trade/SKILL.md">Agent guide ↗</a></p></section>
<footer>Research preview. No wallet, signing, deployment or payout operations. Independent review and source-level claims are distinct from runtime assurance. <a href="https://github.com/Solizardking/Crust/tree/main/svm-notes">Source ↗</a></footer></main></body></html>
'''

def main():
    p=argparse.ArgumentParser();p.add_argument('--check',action='store_true');args=p.parse_args()
    content=build()
    if args.check:
        if OUT.read_text(encoding='utf-8')!=content:raise SystemExit('Portal is stale')
        print('Portal byte-identical')
    else:OUT.write_text(content,encoding='utf-8',newline='\n')
if __name__=='__main__':main()
