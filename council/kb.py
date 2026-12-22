#!/usr/bin/env python3
"""Index-first Crust learnings knowledge base (Python 3 stdlib only).

Commands:
  search <query> [--max 5] [--open]
  validate
  append-handover <area> <text>
  retro [--max-age-days 90] [--as-of YYYY-MM-DD] [--json]   (read-only)
"""
from __future__ import annotations

import argparse
import json
import datetime as _dt
import fcntl
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
INDEX = "INDEX.md"
LEARNINGS = "learnings"
HANDOVERS = "handovers"

REQUIRED_FIELDS = ("id", "category", "scope", "verified_at", "evidence", "saves")
CATEGORIES = frozenset({"verification", "targets", "toolchain", "service", "safety", "workflow"})
SCOPES = frozenset({
    "all-crust-runs", "native-sbpf-v3", "ctc1-preview", "lean-proof",
    "crust-bot-hub", "external-input", "studio",
})
FORBIDDEN_FIELDS = frozenset({"confidence"})

ID_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
INDEX_LINE_RE = re.compile(r"^- `([^`]+)` \| ([^|]+?) \| ([^|]+?) \| (\S.*)$")
MAX_DEFAULT = 5
MAX_LIMIT = 5
MAX_HANDOVER_CHARS = 2000


# ----------------------------------------------------------------- index

def read_index(root: Path):
    """Return (entries, errors). entries: list of dicts in file order."""
    path = root / INDEX
    entries, errors = [], []
    if not path.is_file():
        return entries, [f"{INDEX}: missing"]
    raw = path.read_bytes()
    if raw and not raw.endswith(b"\n"):
        errors.append(f"{INDEX}: file does not end with a newline")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return entries, errors + [f"{INDEX}: not valid UTF-8"]
    seen = {}
    for lineno, line in enumerate(text.split("\n"), 1):
        if not line.startswith("- "):
            if "- `" in line and "` |" in line:
                errors.append(f"{INDEX}:{lineno}: lesson row not at start of line (merged line?)")
            continue
        if line.count("- `") > 1:
            errors.append(f"{INDEX}:{lineno}: merged index lines (more than one lesson on one line)")
            continue
        m = INDEX_LINE_RE.match(line)
        if not m:
            errors.append(f"{INDEX}:{lineno}: malformed index row (expected '- `<id>` | <category> | <scope> | <summary>')")
            continue
        lid, cat, scope, summary = (g.strip() for g in m.groups())
        if not ID_RE.match(lid):
            errors.append(f"{INDEX}:{lineno}: invalid id {lid!r}")
        if lid in seen:
            errors.append(f"{INDEX}:{lineno}: duplicate id {lid!r} (first at line {seen[lid]})")
        seen.setdefault(lid, lineno)
        entries.append({"id": lid, "category": cat, "scope": scope,
                        "summary": summary, "line": lineno, "raw": line})
    return entries, errors


# ------------------------------------------------------------- frontmatter

def parse_frontmatter(text: str):
    """Strict flat 'key: value' frontmatter. Returns (fields, errors)."""
    errors = []
    lines = text.split("\n")
    if not lines or lines[0].strip() != "---":
        return {}, ["missing frontmatter (file must start with '---')"]
    fields = {}
    closed = False
    for i in range(1, len(lines)):
        line = lines[i]
        if line.strip() == "---":
            closed = True
            break
        if not line.strip():
            errors.append(f"frontmatter line {i + 1}: blank line not allowed")
            continue
        if ":" not in line:
            errors.append(f"frontmatter line {i + 1}: expected 'key: value'")
            continue
        raw_key, value = line.split(":", 1)
        key, value = raw_key.strip(), value.strip()
        if raw_key != key or not re.fullmatch(r"[a-z_]+", key):
            errors.append(f"frontmatter line {i + 1}: invalid key {raw_key!r}")
            continue
        if key in fields:
            errors.append(f"frontmatter: duplicate key {key!r}")
        fields[key] = value
    if not closed:
        errors.append("frontmatter not closed with '---'")
    return fields, errors


def check_lesson(path: Path):
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return {}, [f"{path.name}: cannot read ({exc.__class__.__name__})"]
    fields, fm_errors = parse_frontmatter(text)
    errors = [f"{path.name}: {e}" for e in fm_errors]
    for key in REQUIRED_FIELDS:
        if not fields.get(key):
            errors.append(f"{path.name}: missing or empty frontmatter field {key!r}")
    for key in fields:
        if key in FORBIDDEN_FIELDS:
            errors.append(f"{path.name}: field {key!r} is not allowed (use verified_at + evidence)")
        elif key not in REQUIRED_FIELDS:
            errors.append(f"{path.name}: unknown frontmatter field {key!r}")
    lid = fields.get("id", "")
    if lid and lid != path.stem:
        errors.append(f"{path.name}: id {lid!r} does not match filename")
    if lid and not ID_RE.match(lid):
        errors.append(f"{path.name}: invalid id {lid!r}")
    cat = fields.get("category")
    if cat and cat not in CATEGORIES:
        errors.append(f"{path.name}: unknown category {cat!r} (allowed: {', '.join(sorted(CATEGORIES))})")
    scope = fields.get("scope")
    if scope and scope not in SCOPES:
        errors.append(f"{path.name}: unknown scope {scope!r} (allowed: {', '.join(sorted(SCOPES))})")
    va = fields.get("verified_at")
    if va:
        ok = bool(DATE_RE.match(va))
        if ok:
            try:
                _dt.date.fromisoformat(va)
            except ValueError:
                ok = False
        if not ok:
            errors.append(f"{path.name}: verified_at {va!r} is not a YYYY-MM-DD date")
    return fields, errors


# -------------------------------------------------------------- validate

def validate(root: Path):
    entries, errors = read_index(root)
    ldir = root / LEARNINGS
    files = sorted(ldir.glob("*.md")) if ldir.is_dir() else []
    if not ldir.is_dir():
        errors.append(f"{LEARNINGS}/: missing")
    lessons = {}
    for f in files:
        fields, errs = check_lesson(f)
        errors += errs
        lessons[f.stem] = fields
    by_id = {e["id"]: e for e in entries}
    for stem in lessons:
        if stem not in by_id:
            errors.append(f"{LEARNINGS}/{stem}.md: no entry in {INDEX} (orphan lesson)")
    for lid, e in by_id.items():
        if lid not in lessons:
            errors.append(f"{INDEX}:{e['line']}: entry {lid!r} has no {LEARNINGS}/{lid}.md (missing lesson)")
            continue
        fields = lessons[lid]
        for key in ("category", "scope"):
            if fields.get(key) and fields[key] != e[key]:
                errors.append(f"{INDEX}:{e['line']}: {key} {e[key]!r} for {lid!r} differs from frontmatter {fields[key]!r}")
    return errors, len(entries), len(files)


# ---------------------------------------------------------------- search

def _tokens(q: str):
    return [t for t in re.split(r"\s+", q.strip().lower()) if t]


def search_index(root: Path, query: str):
    """Search INDEX.md only. Returns (matches, errors)."""
    entries, errors = read_index(root)
    toks = _tokens(query)
    if not toks:
        return [], errors
    scored = []
    for e in entries:
        hay = e["raw"].lower()
        hits = sum(1 for t in toks if t in hay)
        if hits:
            scored.append((len(toks) - hits, e))
    full = [e for s, e in scored if s == 0]
    chosen = full if full else [e for s, e in sorted(scored, key=lambda x: x[0])]
    return chosen, errors


def _safe_lesson_path(root: Path, lid: str):
    if not ID_RE.match(lid):
        return None
    base = (root / LEARNINGS).resolve()
    p = (base / f"{lid}.md").resolve()
    if p.parent != base or not p.is_file():
        return None
    return p


# -------------------------------------------------------------- handover

def _handover_path(root: Path, area: str) -> Path:
    if not isinstance(area, str) or not SLUG_RE.match(area):
        raise ValueError("invalid area: use 1-64 chars of lowercase letters, digits, '-' (no '/', '.', or '..')")
    base = root / HANDOVERS
    base.mkdir(parents=True, exist_ok=True)
    base_real = base.resolve()
    target = base_real / f"{area}.stand.md"
    if target.is_symlink():
        raise ValueError("refusing to write through a symlink")
    if target.resolve().parent != base_real:
        raise ValueError("path escapes handovers/")
    return target


def append_handover(root: Path, area: str, text: str, now: _dt.datetime | None = None) -> Path:
    text = " ".join(str(text).split())
    if not text:
        raise ValueError("empty handover text")
    if len(text) > MAX_HANDOVER_CHARS:
        raise ValueError(f"handover text longer than {MAX_HANDOVER_CHARS} characters")
    path = _handover_path(root, area)
    stamp = (now or _dt.datetime.now().astimezone()).isoformat(timespec="seconds")
    entry = f"- {stamp} {text}\n".encode("utf-8")
    lock_path = path.parent / ".handover.lock"
    lock_fd = os.open(lock_path, os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(lock_fd, fcntl.LOCK_EX)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW, 0o644)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            size = os.fstat(fd).st_size
            data = entry
            if size == 0:
                data = f"# Handover: {area}\n\n".encode("utf-8") + entry
            else:
                with open(path, "rb") as rf:
                    rf.seek(size - 1)
                    if rf.read(1) != b"\n":
                        data = b"\n" + entry
            view = memoryview(data)
            while view:
                n = os.write(fd, view)  # O_APPEND: always written at end of file
                view = view[n:]
            os.fsync(fd)
        finally:
            os.close(fd)
    finally:
        fcntl.flock(lock_fd, fcntl.LOCK_UN)
        os.close(lock_fd)
    return path



# ------------------------------------------------------------------ retro

RETRO_MAX_AGE_DEFAULT = 90
RETRO_MARKERS = (".git", "crust.py", "studio", "CRUST.md")
URL_RE = re.compile(r"\b[A-Za-z][A-Za-z0-9+.-]*://\S+")
BACKTICK_RE = re.compile(r"`+([^`\n]+)`+")
BARE_TOKEN_RE = re.compile(r"(?<![^\s(\[{\"'])([^\s]+)")
SEGMENT_RE = re.compile(r"^[A-Za-z0-9_.+@-]+$")
EXT_RE = re.compile(r"\.[A-Za-z][A-Za-z0-9]{0,9}$")
LINE_SUFFIX_RE = re.compile(r"(?::\d+(?::\d+)?|#L\d+(?:-L?\d+)?)$")


def evidence_root(kb_dir: Path) -> Path:
    """Repo root that evidence paths are resolved against (read-only check)."""
    parent = kb_dir.resolve().parent
    if any((parent / m).exists() for m in RETRO_MARKERS):
        return parent
    return kb_dir.resolve()


def _clean_token(tok: str) -> str:
    tok = tok.strip("`\"'()[]{}<>|,;*")
    tok = tok.rstrip(".:;,!?")
    tok = LINE_SUFFIX_RE.sub("", tok)
    while tok.startswith("./"):
        tok = tok[2:]
    return tok


def evidence_candidates(evidence: str):
    """Yield path-like tokens from an evidence string (URLs removed first)."""
    text = URL_RE.sub(" ", evidence)
    seen = set()
    # Backticked spans and plain text, in document order.
    spans, pos = [], 0
    for m in BACKTICK_RE.finditer(text):
        spans.append(text[pos:m.start()])
        spans.append(m.group(1))
        pos = m.end()
    spans.append(text[pos:])
    for span in spans:
        for m in BARE_TOKEN_RE.finditer(span):
            tok = _clean_token(m.group(1))
            if tok and tok not in seen:
                seen.add(tok)
                yield tok


def classify_evidence_path(tok: str, root: Path):
    """Return ('repo', rel) for a repo-relative path, ('external', None) for
    absolute/home/parent paths, or (None, None) if the token is not a path."""
    if "://" in tok or "=" in tok or "*" in tok:
        return None, None
    if tok.startswith(("/", "~", "$")):
        return ("external", None) if len(tok) > 1 and "/" in tok else (None, None)
    parts = tok.split("/")
    if ".." in parts:
        return ("external", None) if len(parts) > 1 else (None, None)
    parts = [p for p in parts if p not in ("", ".")]
    if not parts or not all(SEGMENT_RE.match(p) for p in parts):
        return None, None
    if len(parts) == 1:
        name = parts[0]
        if "@" in name:
            return None, None
        if EXT_RE.search(name) and re.search(r"[A-Za-z_-]", name.rsplit(".", 1)[0]):
            return "repo", name
        if ("-" in name or "_" in name) and (root / name).exists() and not name.startswith("."):
            return "repo", name  # extensionless root entry such as lean-toolchain
        return None, None
    if "@" in tok:
        return None, None  # revision-pinned refs
    first = parts[0]
    if not (root / first).exists():
        # Unknown top-level name: local notes folders, or owner/repo GitHub names.
        return None, None
    return "repo", "/".join(parts)


def _inside(root: Path, rel: str) -> bool:
    try:
        target = (root / rel).resolve()
    except OSError:
        return False
    return target == root or root in target.parents


def retro(kb_dir: Path, as_of: _dt.date, max_age_days: int = RETRO_MAX_AGE_DEFAULT):
    """Read-only review of lessons. Returns a report dict; never writes."""
    kb_dir = kb_dir.resolve()
    root = evidence_root(kb_dir)
    ldir = kb_dir / LEARNINGS
    files = sorted(ldir.glob("*.md")) if ldir.is_dir() else []
    lessons = []
    for f in files:
        item = {"id": f.stem, "file": f"{LEARNINGS}/{f.name}", "verified_at": None,
                "age_days": None, "evidence_paths": [], "external_paths": [],
                "missing_evidence_paths": [], "flags": [], "proposed_actions": []}
        try:
            text = f.read_text(encoding="utf-8")
            fields, fm_errors = parse_frontmatter(text)
        except (OSError, UnicodeDecodeError) as exc:
            fields, fm_errors = {}, [f"cannot read ({exc.__class__.__name__})"]
        item["id"] = fields.get("id") or f.stem
        va = fields.get("verified_at", "")
        item["verified_at"] = va or None
        vdate = None
        if va and DATE_RE.match(va):
            try:
                vdate = _dt.date.fromisoformat(va)
            except ValueError:
                vdate = None
        if fm_errors or not va or vdate is None or any(not fields.get(k) for k in REQUIRED_FIELDS):
            item["flags"].append("invalid_frontmatter")
            item["proposed_actions"].append(
                "Fix frontmatter in " + item["file"] + " (run kb.py validate) and re-run retro")
        if vdate is not None:
            age = (as_of - vdate).days
            item["age_days"] = age
            if vdate > as_of:
                item["flags"].append("future_verified_at")
                item["proposed_actions"].append(
                    f"Check verified_at {va}: it is later than as-of {as_of.isoformat()}; correct the date or re-verify")
            elif age > max_age_days:
                item["flags"].append("stale_verified_at")
                item["proposed_actions"].append(
                    f"Re-verify evidence and update verified_at (last verified {va}, {age} days before {as_of.isoformat()}, limit {max_age_days})")
        for tok in evidence_candidates(fields.get("evidence", "")):
            kind, rel = classify_evidence_path(tok, root)
            if kind == "external":
                item["external_paths"].append(tok)
            elif kind == "repo":
                item["evidence_paths"].append(rel)
                if not _inside(root, rel) or not (root / rel).exists():
                    item["missing_evidence_paths"].append(rel)
                    item["flags"].append("missing_evidence_path")
                    item["proposed_actions"].append(
                        f"Update or replace missing evidence path {rel} (not found at the repo root), then re-verify and update verified_at")
        item["flags"] = list(dict.fromkeys(item["flags"]))
        lessons.append(item)
    flagged = [l for l in lessons if l["flags"]]
    return {
        "read_only": True,
        "as_of": as_of.isoformat(),
        "max_age_days": max_age_days,
        "evidence_root": "repo" if root != kb_dir else "kb",
        "checked": len(lessons),
        "flagged": len(flagged),
        "lessons": lessons,
        "note": "retro proposes human review only; it never edits lessons. A present evidence path is not proof the lesson still holds.",
    }


def format_retro(report) -> str:
    lines = [f"retro: checked {report['checked']}, flagged {report['flagged']} "
             f"(as_of {report['as_of']}, max_age_days {report['max_age_days']}; read-only)"]
    if not report["flagged"]:
        lines.append("OK: 0 lessons flagged")
        return "\n".join(lines)
    for l in report["lessons"]:
        if not l["flags"]:
            continue
        lines.append(f"- {l['id']}: {', '.join(l['flags'])} (verified_at {l['verified_at']})")
        for a in l["proposed_actions"]:
            lines.append(f"    propose: {a}")
    lines.append("No files were changed; proposals need dev's review.")
    return "\n".join(lines)


def _parse_as_of(value: str) -> _dt.date:
    if not DATE_RE.match(value):
        raise ValueError(f"--as-of {value!r} is not a YYYY-MM-DD date")
    try:
        return _dt.date.fromisoformat(value)
    except ValueError:
        raise ValueError(f"--as-of {value!r} is not a valid calendar date")



# ------------------------------------------------------------------- cli

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="kb.py", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=str(ROOT), help=argparse.SUPPRESS)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("search", help="search INDEX.md first")
    s.add_argument("query")
    s.add_argument("--max", type=int, default=MAX_DEFAULT, help="max lesson files to open (1-5, default 5)")
    s.add_argument("--open", action="store_true", help="also print up to --max matching lesson files")
    sub.add_parser("validate", help="validate index and lesson frontmatter")
    h = sub.add_parser("append-handover", help="append a timestamped handover entry")
    h.add_argument("area")
    h.add_argument("text")
    r = sub.add_parser("retro", help="read-only review: flag stale/future verified_at and missing evidence paths")
    r.add_argument("--max-age-days", type=int, default=RETRO_MAX_AGE_DEFAULT,
                   help="flag lessons verified more than N days before --as-of (default 90)")
    r.add_argument("--as-of", default=None, help="reference date YYYY-MM-DD (default: today)")
    r.add_argument("--json", action="store_true", help="print the report as JSON")
    a = ap.parse_args(argv)
    root = Path(a.root).resolve()

    if a.cmd == "search":
        if not 1 <= a.max <= MAX_LIMIT:
            print(f"error: --max must be between 1 and {MAX_LIMIT}", file=sys.stderr)
            return 2
        matches, errors = search_index(root, a.query)
        for e in errors:
            print(f"warning: {e}", file=sys.stderr)
        if not matches:
            print(f"no index rows match {a.query!r}")
            return 1
        print(f"{len(matches)} index match(es) in {INDEX}:")
        for e in matches:
            print(e["raw"])
        if a.open:
            for e in matches[: a.max]:
                p = _safe_lesson_path(root, e["id"])
                print(f"\n===== {LEARNINGS}/{e['id']}.md =====")
                print(p.read_text(encoding="utf-8").rstrip("\n") if p else "(lesson file missing or unsafe path)")
            if len(matches) > a.max:
                print(f"\n({len(matches) - a.max} more match(es) not opened; narrow the query)")
        return 0

    if a.cmd == "validate":
        errors, n_idx, n_files = validate(root)
        if errors:
            for e in errors:
                print(f"FAIL: {e}")
            print(f"validate: {len(errors)} problem(s); {n_idx} index rows, {n_files} lesson files")
            return 1
        print(f"validate: OK ({n_idx} index rows, {n_files} lesson files, 1-to-1)")
        return 0

    if a.cmd == "append-handover":
        try:
            p = append_handover(root, a.area, a.text)
        except (ValueError, OSError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        print(f"appended to {HANDOVERS}/{p.name}")
        return 0
    if a.cmd == "retro":
        if a.max_age_days < 0:
            print("error: --max-age-days must be >= 0", file=sys.stderr)
            return 2
        try:
            as_of = _parse_as_of(a.as_of) if a.as_of is not None else _dt.date.today()
        except ValueError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        report = retro(root, as_of, a.max_age_days)
        if a.json:
            print(json.dumps(report, indent=2, sort_keys=True))
        else:
            print(format_retro(report))
        return 1 if report["flagged"] else 0

    return 2


if __name__ == "__main__":
    sys.exit(main())
