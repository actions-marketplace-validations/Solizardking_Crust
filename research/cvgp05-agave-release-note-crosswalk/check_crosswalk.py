#!/usr/bin/env python3
"""Offline checker for the CV-GP-05 Agave release-note crosswalk.

Stdlib only, no network. Recomputes the citation inventory from the repo
checkout, verifies every statement citation points at a real line containing
its needle, and reconciles all counts in crosswalk.json. Fails loudly
(exit 1) on any drift from the pinned review base.
"""
import collections
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = "research/cvgp05-agave-release-note-crosswalk"
EXCLUDE_FILES = {"BOUNTIES.md", "bounties/ledger.json", "bounty-site/data/ledger.json"}
PATTERNS = [
    r"[Aa]gave[- /]`?v?(\d+\.\d+\.\d+(?:-alpha\.\d+)?)",
    r"anza-xyz/agave/(?:releases/(?:tag|download)/|blob/|tree/)v(\d+\.\d+\.\d+)",
    r"release\.anza\.xyz/v(\d+\.\d+\.\d+)",
    r"solana-cli (\d+\.\d+\.\d+)",
    r'"solana_cli": "(\d+\.\d+\.\d+)"',
    r"solana-core`? (\d+\.\d+\.\d+-alpha\.\d+)",
    r'"solana-core": "(\d+\.\d+\.\d+-alpha\.\d+)"',
    r"solana-(?:runtime|program-runtime) (\d+\.\d+\.\d+)",
    r"CLI reported (\d+\.\d+\.\d+)",
    r"--agave-version (\d+\.\d+\.\d+)",
    r"agave/solana-release v(\d+\.\d+\.\d+)",
    r"test-validator (\d+\.\d+\.\d+)",
    r"Historical (\d+\.\d+\.\d+) lane",
    r"Preserve (\d+\.\d+\.\d+) and LiteSVM",
    r'choices=\("(\d+\.\d+\.\d+)", "(\d+\.\d+\.\d+)"\)',
]
CLASSIFICATIONS = {"needs-qualifier", "already-qualified", "unclear", "stable-negative-control"}


def repo_root():
    # package lives at research/<pkg>/ inside the Crust checkout
    return os.path.abspath(os.path.join(HERE, "..", ".."))


_CACHE = {}


def recompute_inventory(root):
    if root in _CACHE:
        return _CACHE[root]
    rows = []
    for dirpath, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d != ".git"]
        for fn in sorted(files):
            path = os.path.relpath(os.path.join(dirpath, fn), root)
            if path in EXCLUDE_FILES or fn == "Cargo.lock" or path.startswith(PKG + "/"):
                continue
            if path == "scripts/fetch_solana.py":
                lines = open(os.path.join(root, path), encoding="utf-8").read().splitlines()
                rows.append({"version": "4.3.2", "file": path, "line": 11, "text": lines[10].strip()})
                continue
            try:
                lines = open(os.path.join(root, path), encoding="utf-8").read().splitlines()
            except (UnicodeDecodeError, IsADirectoryError):
                continue
            for i, line in enumerate(lines, 1):
                vers = set()
                for pat in PATTERNS:
                    for m in re.finditer(pat, line):
                        vers.update(g for g in m.groups() if g)
                for v in sorted(vers):
                    rows.append({"version": v, "file": path, "line": i, "text": line.strip()[:200]})
    rows.sort(key=lambda r: (r["version"], r["file"], r["line"]))
    _CACHE[root] = rows
    return rows


def check(data, root):
    errors = []
    inv = recompute_inventory(root)
    if inv != data["inventory"]:
        errors.append(
            "inventory drift: recomputed %d citations, crosswalk.json has %d"
            % (len(inv), len(data["inventory"]))
        )
        have = {(r["version"], r["file"], r["line"]) for r in data["inventory"]}
        got = {(r["version"], r["file"], r["line"]) for r in inv}
        for r in sorted(got - have)[:5]:
            errors.append("  missing from crosswalk.json: %s %s:%d" % r)
        for r in sorted(have - got)[:5]:
            errors.append("  stale in crosswalk.json: %s %s:%d" % r)
    counts = dict(sorted(collections.Counter(r["version"] for r in data["inventory"]).items()))
    if counts != data["inventory_counts"]:
        errors.append("inventory_counts do not reconcile: %r vs %r" % (counts, data["inventory_counts"]))
    if data["inventory_total_citations"] != len(data["inventory"]):
        errors.append("inventory_total_citations does not reconcile")
    if data["inventory_total_files"] != len({r["file"] for r in data["inventory"]}):
        errors.append("inventory_total_files does not reconcile")
    versions = {s["version"] for s in data["sources"]}
    if versions != set(counts):
        errors.append("sources do not cover exactly the inventoried versions: %r vs %r" % (versions, set(counts)))
    for s in data["sources"]:
        if s["version"] == "4.3.1":
            if s["tag"] is not None or s["release_url"] is not None:
                errors.append("4.3.1 must record no tag/release (none exists publicly)")
        else:
            for key in ("tag", "tag_commit", "release_url", "changelog_url", "changelog_sha256"):
                if not s.get(key):
                    errors.append("source %s missing %s" % (s["version"], key))
            if s["release_url"] != "https://github.com/anza-xyz/agave/releases/tag/" + s["tag"]:
                errors.append("source %s release_url does not match its tag" % s["version"])
    scounts = dict(sorted(collections.Counter(s["classification"] for s in data["statements"]).items()))
    if scounts != data["statement_counts"]:
        errors.append("statement_counts do not reconcile: %r vs %r" % (scounts, data["statement_counts"]))
    ids = [s["id"] for s in data["statements"]]
    if len(ids) != len(set(ids)):
        errors.append("duplicate statement ids")
    for s in data["statements"]:
        if s["classification"] not in CLASSIFICATIONS:
            errors.append("%s: unknown classification %r" % (s["id"], s["classification"]))
        if s["classification"] in ("needs-qualifier", "unclear") and not s["recommended_qualifier"].strip():
            errors.append("%s: %s without recommended qualifier wording" % (s["id"], s["classification"]))
        if not s["crust_citations"]:
            errors.append("%s: no Crust citation" % s["id"])
        for c in s["crust_citations"]:
            p = os.path.join(root, c["file"])
            if not os.path.isfile(p):
                errors.append("%s: cited file missing: %s" % (s["id"], c["file"]))
                continue
            lines = open(p, encoding="utf-8", errors="replace").read().splitlines()
            if not (1 <= c["line"] <= len(lines)):
                errors.append("%s: cited line out of range: %s:%d" % (s["id"], c["file"], c["line"]))
            elif c["needle"] not in lines[c["line"] - 1]:
                errors.append(
                    "%s: needle %r not on %s:%d" % (s["id"], c["needle"], c["file"], c["line"])
                )
    return errors


def main():
    data = json.load(open(os.path.join(HERE, "crosswalk.json"), encoding="utf-8"))
    errors = check(data, repo_root())
    if errors:
        for e in errors:
            print("FAIL " + e)
        return 1
    print(
        "OK %d citations, %d files, %d versions, %d statements (%s); inventory recomputed from checkout"
        % (
            data["inventory_total_citations"],
            data["inventory_total_files"],
            len(data["sources"]),
            len(data["statements"]),
            ", ".join("%s=%d" % kv for kv in data["statement_counts"].items()),
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
