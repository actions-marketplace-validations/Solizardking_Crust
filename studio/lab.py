"""The Research Lab: committed notes, evidence and proof scope, for reading. No wallet, no account.

Everything here comes from files in this repository. Nothing is run, fetched or signed. A result is
shown with the SHA-256 it is about, and the page says when the file has changed since then.
"""
from __future__ import annotations

from functools import lru_cache
import hashlib
import json
from pathlib import Path

from crustcli import lab

ROOT = Path(__file__).resolve().parents[1]
GITHUB = "https://github.com/Solizardking/Crust/blob/main/"


def _link(target: str) -> str:
    return target if target.startswith("https://") else GITHUB + target


def _now(row: dict, root: Path) -> str:
    """Is the file on this server the one that the report is about?"""
    if "repository" in row:
        return "pinned"
    path = root / row["path"]
    if not path.is_file():
        return "missing"
    return "same" if hashlib.sha256(path.read_bytes()).hexdigest() == row.get("sha256") else "changed"


def _artifact(row: dict, root: Path) -> dict:
    url = (f"https://github.com/{row['repository']}/blob/{row['commit']}/{row['path']}"
           if "repository" in row else GITHUB + row["path"])
    keep = ("id", "kind", "status", "reason", "sha256", "theorems", "refutes", "generated_theorems")
    return dict({k: row.get(k) for k in keep}, url=url, now=_now(row, root))


def _record(path: Path) -> dict:
    record = json.loads(path.read_text(encoding="utf-8"))
    return {"url": GITHUB + f"evidence/records/{path.name}", "question": record["question"],
            "limitations": record["limitations"],
            "evidence": [{k: e.get(k) for k in ("kind", "status", "network", "scope", "command")} for e in record["evidence"]]}


def _reproduction(path: Path) -> dict:
    report = json.loads(path.read_text(encoding="utf-8"))
    return {"url": GITHUB + f"research/lab/reproductions/{path.name}", "date": report["date"], "by": report["by"],
            "summary": report["summary"], "problems": lab.problems(report)}


def build(root: Path = ROOT) -> dict:
    catalog = lab.load_catalog(root)
    report = json.loads((root / lab.REPORT).read_text(encoding="utf-8"))
    groups = []
    for group in [*catalog["groups"], {"id": "other", "title": "Other", "about": "New proofs without a description yet.",
                                       "scope": "Not described yet.", "docs": [], "limits": []}]:
        rows = [_artifact(r, root) for r in report["results"] if r["group"] == group["id"]]
        if rows:
            groups.append({**{k: group[k] for k in ("id", "title", "about", "scope", "limits")},
                           "docs": [{"title": t, "url": _link(u)} for t, u in group["docs"]], "artifacts": rows})
    env = report["environment"]
    return {
        "schema": "crust/studio-lab/v1", "date": report["date"], "by": report["by"], "summary": report["summary"],
        "environment": {k: env[k] for k in ("crust_commit", "lean", "lean_sha256", "leanchecker_sha256", "system")},
        "refused_fakes": report["refused_fakes"], "limits": report["limits"], "groups": groups,
        "baselines": report["baselines"], "programs": report["programs"],
        "records": [_record(p) for p in sorted((root / "evidence" / "records").glob("*.json"))],
        "reproductions": [_reproduction(p) for p in sorted((root / "research" / "lab" / "reproductions").glob("*.json"))],
        "links": {"report": GITHUB + "research/lab/REPORT.md", "guide": GITHUB + "research/lab/README.md",
                  "submit": "https://github.com/Solizardking/Crust/issues/new?template=reproduction.yml"},
    }


@lru_cache(maxsize=1)
def payload() -> dict:
    """The files do not change while the server runs, so they are read once."""
    return build()
