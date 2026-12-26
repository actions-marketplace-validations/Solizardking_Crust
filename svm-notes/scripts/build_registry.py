"""Build a deterministic metadata index. This does not execute note code."""
from __future__ import annotations
import argparse
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / "registry"
ID = re.compile(r"SVMN-[0-9]{4,}")
HEX = re.compile(r"[0-9a-f]{64}")
COMMIT = re.compile(r"[0-9a-f]{40}")
MAX_BYTES = 1_000_000


def unique_pairs(pairs):
    out = {}
    for key, val in pairs:
        if key in out:
            raise ValueError("Duplicate JSON field")
        out[key] = val
    return out


def read_bytes(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_BYTES:
        raise ValueError("Missing or oversized registry input")
    return path.read_bytes()


def load(path):
    return json.loads(read_bytes(path), object_pairs_hook=unique_pairs)


def digest(path):
    return hashlib.sha256(read_bytes(path)).hexdigest()


def build():
    sources = load(REGISTRY / "sources.json")
    if sources["schema"] != "crust/research-sources/v1":
        raise ValueError("Unexpected registry sources schema")
    rows = sources["notes"]
    if not isinstance(rows, list) or len(rows) > 200:
        raise ValueError("Invalid notes list")
    notes = []
    used = set()
    for row in rows:
        note_id, directory, commit = row["id"], row["directory"], row["source_commit"]
        if not ID.fullmatch(note_id) or note_id in used or not COMMIT.fullmatch(commit):
            raise ValueError("Invalid or duplicate note ID or commit")
        used.add(note_id)
        if not re.fullmatch(note_id.lower() + r"-[a-z0-9-]+", directory):
            raise ValueError("Invalid note directory")
        folder = ROOT / "notes" / directory
        if folder.is_symlink() or not folder.is_dir():
            raise ValueError("Invalid note folder")
        files = {"README.md": digest(folder / "README.md")}
        provenance = row["evidence_format"]
        receipt = None
        if provenance == "crust-svm-research/v1":
            manifest = load(folder / "note.json")
            result = load(folder / "results/receipt.json")
            if manifest["id"] != note_id or result["note"]["id"] != note_id or result["schema"] != provenance:
                raise ValueError("Receipt identity mismatch")
            files.update({"note.json": digest(folder / "note.json"), "results/receipt.json": digest(folder / "results/receipt.json")})
            for path, expected in result.get("files", {}).items():
                if not re.fullmatch(r"[a-zA-Z0-9_.-]+(?:/[a-zA-Z0-9_.-]+)*", path) or ".." in Path(path).parts or not HEX.fullmatch(expected):
                    raise ValueError("Invalid receipt artifact reference")
                candidate = folder / path
                if not candidate.resolve().is_relative_to(folder.resolve()) or digest(candidate) != expected:
                    raise ValueError("Receipt artifact hash mismatch")
                files[path] = expected
            receipt = {"path": "results/receipt.json", "recorded_summary": result["summary"], "recorded_verdict": result["verdict"]}
        elif provenance == "crust/svm-note-evidence/v1":
            result = load(folder / "EVIDENCE.json")
            if result["schema"] != provenance or result["note_id"] != note_id or result["source_commit"] != row.get("author_source_commit", commit):
                raise ValueError("Evidence identity mismatch")
            files["EVIDENCE.json"] = digest(folder / "EVIDENCE.json")
            for artifact in result["artifacts"]:
                path, expected = artifact["path"], artifact["sha256"]
                if not re.fullmatch(r"[a-zA-Z0-9_.-]+(?:/[a-zA-Z0-9_.-]+)*", path) or ".." in Path(path).parts or not HEX.fullmatch(expected):
                    raise ValueError("Invalid artifact reference")
                candidate = folder / path
                if not candidate.resolve().is_relative_to(folder.resolve()) or digest(candidate) != expected:
                    raise ValueError("Artifact hash mismatch")
                files[path] = expected
            receipt = {"path": "EVIDENCE.json", "recorded_summary": {"reproduction": result["reproduction"]["status"]}, "recorded_verdict": "author_reported"}
        elif provenance != "reference_index":
            raise ValueError("Unknown evidence format")
        limitations = row["limitations"]
        if not isinstance(limitations, list) or not limitations or not all(isinstance(v, str) and v for v in limitations):
            raise ValueError("Missing limitations")
        review = row.get("independent_review", {"status": "pending"})
        if review != {"status": "pending"}:
            if set(review) != {"status", "acceptance_url", "reviewed_head"} or review["status"] != "reproduced" or not COMMIT.fullmatch(review["reviewed_head"]) or not re.fullmatch(r"https://github.com/Solizardking/Crust/issues/[0-9]+#issuecomment-[0-9]+", review["acceptance_url"]):
                raise ValueError("Invalid curated review record")
        notes.append({"id": note_id, "title": row["title"], "directory": directory, "source_commit": commit,
                      "evidence_format": provenance, "artifact_sha256": files, "receipt": receipt,
                      "verification_status": "reference_only" if receipt is None else "independent_replay_recorded" if review["status"] == "reproduced" else "committed_receipt_not_replayed",
                      "independent_review": review, "limitations": limitations})
    return {"schema": "crust/research-registry/v1", "notes": sorted(notes, key=lambda row: row["id"])}


def encoded(data):
    return json.dumps(data, sort_keys=True, ensure_ascii=False, indent=2) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    content = encoded(build())
    path = REGISTRY / "index.json"
    if args.check:
        if path.read_text(encoding="utf-8") != content:
            raise SystemExit("Registry is stale")
        print("Registry byte-identical")
    else:
        path.write_text(content, encoding="utf-8", newline="\n")
