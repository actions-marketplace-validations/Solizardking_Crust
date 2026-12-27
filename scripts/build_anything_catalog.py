#!/usr/bin/env python3
"""Generate a pinned, offline research overview from ledger + reviewed notes."""
import argparse
import html
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESEARCH = ROOT / "research/crust-anything"
REPO = "https://github.com/Solizardking/Crust"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def catalog():
    corpus = read(RESEARCH / "corpus.json")
    notes = read(RESEARCH / "coverage-notes.json")
    ledger = read(ROOT / "bounties/ledger.json")
    slots = {s["slot_id"]: s for s in ledger["slots"] if s["slot_id"].startswith("CA-")}
    if len(slots) != 10 or set(slots) != set(notes["lanes"]) or set(slots) != {x["id"] for x in corpus["lanes"]}:
        raise ValueError("ten unique lanes required")
    rows = []
    for lane in corpus["lanes"]:
        sid = lane["id"]
        slot = slots[sid]
        note = notes["lanes"][sid]
        if lane["revision"] not in slot["scope"]:
            raise ValueError("source pin mismatch: " + sid)
        if slot["status"] in ("accepted", "paid") and slot.get("pr_url") != f"{REPO}/pull/{note['pr']}":
            raise ValueError("accepted PR differs; refresh evidence notes: " + sid)
        row = {**lane, **note, "contributor": slot["contributor"],
               "status": slot["status"], "issue_url": slot["issue_url"],
               "reward_sol": slot["reward_sol"], "deadline": slot["deadline"],
               "acceptance_comment_url": slot.get("acceptance_comment_url")}
        rows.append(row)
    return {"schema": "crust-anything/catalog/v1", "notes_as_of": notes["as_of"],
            "ledger_updated_at": ledger.get("updated_at"), "reference_profile": corpus["reference_profile"],
            "reference_active": sum(r["active_reference"] for r in rows),
            "reference_generated": sum(r["blood_generated_reference"] for r in rows),
            "reference": corpus["reference"], "reference_source_pins": corpus["source_pins"],
            "counts": {k: sum(r["status"] == k for r in rows) for k in ("open", "active", "accepted", "paid")},
            "committed_sol": sum(r["reward_sol"] for r in rows), "lanes": rows}


def outputs(c):
    warning = "Each lane uses its own inventory and test domain. Do not sum full functions, partial projections, tables or theorem counts, or treat these denominators as a head-to-head score. The reference profile is historical and not independently rerun here."
    heading = f"{len(c['lanes'])} lanes · {c['counts']['accepted']} accepted · {c['counts']['active']} active · {c['counts']['paid']} paid · {c['committed_sol']:.2f} SOL committed"
    md = ["# Crust Anything coverage", "", heading, "", f"Evidence review date: {c['notes_as_of']}; ledger snapshot: {c['ledger_updated_at']}.", "", warning, "", f"Historical Blood Anything reference: {c['reference_generated']:,}/{c['reference_active']:,} generated. [Reference]({c['reference']}). This is not a Crust result.", ""]
    esc = lambda x: html.escape(str(x), quote=True)
    cards = []
    for r in c["lanes"]:
        pr = f"{REPO}/pull/{r['pr']}" if r["pr"] else None
        md.extend([f"## {r['id']} · {r['repo']}", f"- Status: {r['status']} · @{r['contributor']} · [bounty]({r['issue_url']})" + (f" · [PR]({pr})" if pr else ""), f"- Revision: `{r['revision']}`", f"- Evidence: {r['evidence']}", f"- Inventory: {r['inventory']}", f"- Generated: {r['generated']}", f"- Comparisons: {r['comparison']}", f"- Limits: {r['limits']}", ""])
        links = f'<a href="{esc(r["issue_url"])}">Bounty ↗</a>'
        if pr:
            links += f' · <a href="{esc(pr)}">PR #{r["pr"]} ↗</a>'
        cards.append(f'<article class="card"><small>{esc(r["id"])} · {esc(r["status"])}</small><h3>{esc(r["repo"])}</h3><p>@{esc(r["contributor"])} · {esc(r["evidence"])}</p><p><b>Inventory:</b> {esc(r["inventory"])}</p><p><b>Generated:</b> {esc(r["generated"])}</p><p><b>Comparisons:</b> {esc(r["comparison"])}</p><p><b>Limits:</b> {esc(r["limits"])}</p><p>{links} · <a href="https://github.com/{esc(r["repo"])}/tree/{esc(r["revision"])}">Pinned source ↗</a></p></article>')
    page = f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Crust Anything | Translation research</title><link rel="stylesheet" href="/research.css"></head><body><main>
<nav><a href="/">🦞 CRUST</a><a href="/research.html">Research</a><a href="https://bounty.crust.trade">Bounties</a><a href="{REPO}/tree/main/research/crust-anything">GitHub</a></nav>
<header><p class="eyebrow">RESEARCH / CRUST ANYTHING</p><h1>Translate.<br><span>Check the evidence.</span></h1><p>Exploring automatic Rust-to-Crust lowering across ten real libraries, with exact source pins and scope boundaries.</p></header>
<section><h2>{esc(heading)}</h2><p>Evidence date {esc(c["notes_as_of"])} · ledger snapshot {esc(c["ledger_updated_at"])}. <a href="/anything-catalog.json">Machine-readable snapshot ↗</a></p><p>{esc(warning)}</p><p>Historical Blood Anything reference: {c["reference_generated"]:,}/{c["reference_active"]:,} generated on its own profile. <a href="{esc(c["reference"])}">Reference ↗</a>. Not a Crust result.</p></section>
<section><h2>Build Anything</h2><p>Write an original .crust program and share reproducible local evidence. <a href="https://github.com/Solizardking/Crust/issues/828">Join the open showcase ↗</a> · <a href="https://studio.crust.trade">Open Studio ↗</a>. Showcase participation is not a funded bounty.</p></section>\n<section><h2>Ten research lanes</h2><div class="grid">{''.join(cards)}</div></section>
<footer>Independent open-source research. No production assurance or payments implied.</footer></main></body></html>
'''
    return {RESEARCH / "COVERAGE.md": "\n".join(md)+"\n", ROOT/"site/anything-catalog.json": json.dumps(c, indent=2, ensure_ascii=False)+"\n", ROOT/"site/anything.html": page}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    for path, content in outputs(catalog()).items():
        if args.check:
            if not path.exists() or path.read_text(encoding="utf-8") != content:
                raise SystemExit("stale: " + str(path.relative_to(ROOT)))
        else:
            path.write_text(content, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
