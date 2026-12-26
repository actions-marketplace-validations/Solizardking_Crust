#!/usr/bin/env python3
"""Build the one evidence catalog that the research site, the Crust-C page and MCP all read.

    python3 scripts/evidence_catalog.py                       write the catalog
    python3 scripts/evidence_catalog.py --check               fail if it is stale or a record is wrong
    python3 scripts/evidence_catalog.py --pins                also hash each receipt at its pinned commit (needs history)
    python3 scripts/evidence_catalog.py --release "Added X"   publish changed records as a new version

A level is worked out from who checked the work. It can't be written in a record.
"""
import argparse
import datetime
import hashlib
import html
import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "evidence/catalog/records.json"
SCHEMA = "crust/evidence-catalog/v1"
URL = "https://crust.trade/evidence-catalog.json"
LEVELS = {
    "reproduced": ("Reproduced", "Someone other than the author reran it and got the same result."),
    "reviewed": ("Reviewed", "Someone else reviewed it or reran part of it, but nobody has repeated the whole result."),
    "recorded": ("Author's run only", "The author pinned a receipt. Nobody else has recorded a rerun."),
    "prototype": ("Prototype", "Designs, drafts and work waiting for review. Don't rely on these."),
}
KINDS = ("proof", "test", "benchmark", "build", "review", "design", "counterexample")
OUTCOMES = ("same_result", "partial", "review")
FIELDS = {"id", "title", "track", "kind", "author", "claim", "result", "repository", "revision", "source", "receipts",
          "checks", "limit"}
REPOS = "Crust|crust-svm|percolator-crust|pqai|crypto-notes|cuda-crust"
LINK = re.compile(rf"https://github\.com/Solizardking/(?:{REPOS})/(?:(?:issues|pull)/\d+(?:#issuecomment-\d+)?"
                  r"|(?:tree|blob)/[0-9a-f]{40}(?:/[\w.-]+)*)")
HANDLE = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})")
MAINTAINER = "Solizardking"
esc = html.escape


def level(record) -> str:
    others = [c for c in record["checks"] if c["by"].lower() != record["author"].lower()]
    if any(c["outcome"] == "same_result" for c in others):
        return "reproduced"
    if others:
        return "reviewed"
    return "recorded" if record["receipts"] else "prototype"


def digest(records) -> str:
    return hashlib.sha256(json.dumps(records, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def problems(records) -> list:
    out, seen = [], set()
    for r in records:
        where = r.get("id", "a record")
        if set(r) != FIELDS:
            out.append(f"{where}: wrong fields {sorted(set(r) ^ FIELDS)}")
            continue
        if not re.fullmatch(r"EV-\d{4}", where) or where in seen:
            out.append(f"{where}: bad or repeated id")
        seen.add(where)
        if r["kind"] not in KINDS or not HANDLE.fullmatch(r["author"]) or not re.fullmatch(r"[0-9a-f]{40}", r["revision"]):
            out.append(f"{where}: bad kind, author or revision")
        if not re.fullmatch(rf"Solizardking/(?:{REPOS})", r["repository"]) or not LINK.fullmatch(r["source"]):
            out.append(f"{where}: bad repository or source")
        for key in ("title", "track", "claim", "result", "limit"):
            if not isinstance(r[key], str) or not 1 <= len(r[key]) <= 200:
                out.append(f"{where}: {key} must be 1 to 200 characters")
        for x in r["receipts"]:
            if set(x) != {"path", "sha256"} or not re.fullmatch(r"\w[\w./-]*", x["path"]) or ".." in x["path"] \
                    or not re.fullmatch(r"[0-9a-f]{64}", x["sha256"]):
                out.append(f"{where}: bad receipt")
        for c in r["checks"]:
            if set(c) != {"by", "outcome", "found", "url"} or c["outcome"] not in OUTCOMES or not HANDLE.fullmatch(c["by"]) \
                    or not LINK.fullmatch(c["url"]) or not 1 <= len(c["found"]) <= 200:
                out.append(f"{where}: bad check")
            elif c["by"].lower() == r["author"].lower():
                out.append(f"{where}: the author can't check their own work")
    return out


def pin_problems(records) -> list:
    """Hash the receipts that are in this repository at their pinned commits."""
    out = []
    for r in records:
        for x in r["receipts"] if r["repository"] == "Solizardking/Crust" else ():
            run = subprocess.run(["git", "show", f"{r['revision']}:{x['path']}"], cwd=ROOT, capture_output=True)
            if run.returncode:
                out.append(f"{r['id']}: {x['path']} isn't available at {r['revision'][:12]}")
            elif hashlib.sha256(run.stdout).hexdigest() != x["sha256"]:
                out.append(f"{r['id']}: {x['path']} has a different hash at {r['revision'][:12]}")
    return out


def build(data=None) -> dict:
    data = data or json.loads(SOURCE.read_bytes())
    records, versions = data["records"], data["versions"]
    bad = problems(records)
    if data["schema"] != "crust/evidence-records/v1" or [v["version"] for v in versions] != list(range(1, len(versions) + 1)):
        bad.append("the schema or version list is wrong")
    elif not versions or versions[-1]["records_sha256"] != digest(records):
        bad.append('the records changed. Run with --release "what changed" to publish a new version')
    if bad:
        raise ValueError("; ".join(bad))
    rows = [{**r, "level": level(r)} for r in records]
    return {"schema": SCHEMA, "url": URL, **versions[-1],
            "levels": {k: {"label": a, "meaning": b, "count": sum(r["level"] == k for r in rows)} for k, (a, b) in LEVELS.items()},
            "records": rows,
            "limits": ["A level says who checked a result. It is not an audit, and it does not make a program safe to use.",
                       "Each result holds only for its pinned revision and stated limit.",
                       "Some reruns were done by the Crust maintainer. Each check names who did it."]}


def encoded() -> str:
    return json.dumps(build(), ensure_ascii=False, indent=2) + "\n"


def card(r) -> str:
    checks, source = links(r)
    return (f'<article class="card searchable ev" id="{r["id"].lower()}"><small>{r["id"]} · {esc(r["track"])} · {r["kind"]}</small>'
            f'<h3>{esc(r["title"])}</h3><p>{esc(r["claim"])}</p><p><b>Result:</b> {esc(r["result"])}</p>'
            + (f'<ul class="checks">{checks}</ul>' if checks else "")
            + f'<p class="limit"><b>Limit:</b> {esc(r["limit"])}</p><p>{source}</p></article>')


def stamp(catalog) -> str:
    return (f'Evidence catalog version {catalog["version"]}, {catalog["date"]} · '
            f'<a href="/evidence-catalog.json">JSON ↗</a> · {catalog["records_sha256"][:12]}')


def groups(catalog, track=None) -> str:
    out = []
    for key, info in catalog["levels"].items():
        rows = [r for r in catalog["records"] if r["level"] == key and track in (None, r["track"])]
        if rows:
            out.append(f'<div class="level {key}"><h3>{info["label"]} <span>{len(rows)}</span></h3><p>{info["meaning"]}</p>'
                       f'<div class="grid">{"".join(map(card, rows))}</div></div>')
    return "".join(out)


def links(r) -> tuple:
    """A result's checks and its source and receipts, as HTML."""
    pinned = f"https://github.com/{r['repository']}/blob/{r['revision']}/"
    checks = "".join(
        f'<li><b>{"Maintainer" if c["by"] == MAINTAINER else "@" + esc(c["by"])}:</b> {esc(c["found"])} '
        f'<a href="{esc(c["url"])}">Report ↗</a></li>' for c in r["checks"])
    receipts = "".join(f' · <a href="{esc(pinned + x["path"])}" title="SHA-256 {x["sha256"]}">{esc(x["path"].rsplit("/", 1)[-1])} ↗</a>'
                       for x in r["receipts"])
    return checks, f'By @{esc(r["author"])} · <a href="{esc(r["source"])}">Source ↗</a>{receipts}'


def row(r) -> str:
    """One result on the evidence page: a line that opens."""
    checks, source = links(r)
    return (f'<details class="ev" id="{r["id"].lower()}"><summary><b>{esc(r["title"])}</b><span>{esc(r["track"])} · {r["kind"]}</span></summary>'
            f'<div><p>{esc(r["claim"])}</p><p><b>Result:</b> {esc(r["result"])}</p>' + (f'<ul>{checks}</ul>' if checks else "")
            + f'<p><b>Limit:</b> {esc(r["limit"])}</p><p>{source} · <a href="#{r["id"].lower()}">{r["id"]}</a></p></div></details>')


def fill(name, body) -> str:
    page = (ROOT / "site" / name).read_text(encoding="utf-8")
    out, n = re.subn(r"(<!-- evidence -->).*?(<!-- /evidence -->)", lambda m: m[1] + body + m[2], page, flags=re.S)
    if n != 1:
        raise ValueError(f"site/{name} must have one evidence block")
    return out


def crust_c_page() -> str:
    """The Crust-C page, with its results filled in from the catalog."""
    catalog = build()
    return fill("c.html", f'<p>{stamp(catalog)}</p>{groups(catalog, "Crust-C")}')


def evidence_page() -> str:
    """The evidence page, with every result filled in from the catalog."""
    catalog = build()
    body = "".join(f'<div class="evl {key}" id="{key}"><h3>{info["label"]} <span>{info["count"]}</span></h3><p>{info["meaning"]}</p>'
                   + "\n".join(row(r) for r in catalog["records"] if r["level"] == key) + "</div>\n"
                   for key, info in catalog["levels"].items())
    return fill("evidence.html", f'<p class="note">{stamp(catalog)}</p>\n{body}')


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--check", action="store_true")
    p.add_argument("--pins", action="store_true")
    p.add_argument("--release", metavar="WHAT_CHANGED")
    a = p.parse_args()
    if a.release:
        data = json.loads(SOURCE.read_bytes())
        if bad := problems(data["records"]):
            raise SystemExit("\n".join(bad))
        now = digest(data["records"])
        if data["versions"] and data["versions"][-1]["records_sha256"] == now:
            raise SystemExit("Nothing changed since the last version")
        data["versions"].append({"version": len(data["versions"]) + 1, "date": datetime.datetime.now(datetime.timezone.utc).date().isoformat(),
                                 "records_sha256": now, "change": a.release})
        SOURCE.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    try:
        outputs = {"evidence-catalog.json": encoded(), "c.html": crust_c_page(), "evidence.html": evidence_page()}
    except ValueError as e:
        raise SystemExit(str(e))
    if a.pins and (bad := pin_problems(build()["records"])):
        raise SystemExit("\n".join(bad))
    for name, text in outputs.items():
        path = ROOT / "site" / name
        if a.check:
            if not path.exists() or path.read_text(encoding="utf-8") != text:
                raise SystemExit(f"site/{name} is stale. Run python3 scripts/evidence_catalog.py")
        else:
            path.write_text(text, encoding="utf-8", newline="\n")
    c = build()
    print(f"Version {c['version']}: " + ", ".join(f"{v['count']} {k}" for k, v in c["levels"].items()))


if __name__ == "__main__":
    main()
