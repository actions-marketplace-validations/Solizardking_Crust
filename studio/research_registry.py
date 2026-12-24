"""Read-only metadata from an explicitly curated local research index."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INDEX = ROOT / "svm-notes" / "registry" / "index.json"
BASE = "https://github.com/Solizardking/Crust/blob/"


def records():
    try:
        if INDEX.stat().st_size > 1_000_000:
            raise ValueError("Oversized registry")
        data = json.loads(INDEX.read_bytes())
        if data["schema"] != "crust/research-registry/v1" or len(data["notes"]) > 200:
            raise ValueError("Invalid registry")
        rows = data["notes"]
        if not isinstance(rows, list):
            raise ValueError("Invalid notes")
        seen = set()
        for row in rows:
            note_id = row["id"]
            if not re.fullmatch(r"SVMN-[0-9]{4,}", note_id) or note_id in seen:
                raise ValueError("Invalid or duplicate ID")
            seen.add(note_id)
            if not re.fullmatch(r"[0-9a-f]{40}", row["source_commit"]):
                raise ValueError("Invalid source pin")
            if not re.fullmatch(note_id.lower() + r"-[a-z0-9-]+", row["directory"]):
                raise ValueError("Invalid note directory")
            if row["verification_status"] not in ("reference_only", "committed_receipt_not_replayed", "independent_replay_recorded"):
                raise ValueError("Invalid verification state")
        return rows
    except (OSError, KeyError, TypeError, ValueError):
        return None


def link(row):
    return BASE + row["source_commit"] + "/svm-notes/notes/" + row["directory"] + "/"


def summary(row):
    return {"id": row["id"], "title": row["title"], "paper_url": link(row) + "README.md",
            "verification_status": row["verification_status"],
            "independent_review": row["independent_review"], "limitations": row["limitations"]}


def call(name, args):
    rows = records()
    if rows is None:
        return {"status": "unavailable"}
    if name == "crust_research_list":
        return {"status": "snapshot", "notes": [summary(row) for row in rows]}
    if name == "crust_research_search":
        query = args["query"]
        if not isinstance(query, str) or not 1 <= len(query.strip()) <= 128:
            raise ValueError("Query must be 1–128 characters")
        query = query.strip().casefold()
        return {"status": "snapshot", "notes": [summary(row) for row in rows if query in (row["id"] + " " + row["title"]).casefold()]}
    value = args["note_id"]
    if not isinstance(value, str) or not re.fullmatch(r"SVMN-[0-9]{4,}", value):
        raise ValueError("Invalid note ID")
    row = next((row for row in rows if row["id"] == value), None)
    if row is None:
        return {"status": "not_found"}
    result = summary(row)
    if name == "crust_research_get":
        return {"status": "snapshot", **result, "source_commit": row["source_commit"]}
    if name == "crust_research_evidence":
        receipt = row["receipt"]
        return {"status": "snapshot", **result, "artifact_sha256": row["artifact_sha256"],
                "receipt": receipt, "receipt_url": link(row)+receipt["path"] if receipt else None,
                "proof_replayed": False}
    return {"status": "snapshot", **result, "proof_replayed": False}
