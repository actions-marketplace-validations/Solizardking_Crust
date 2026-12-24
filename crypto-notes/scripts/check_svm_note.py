#!/usr/bin/env python3
"""Check an SVM crypto note (notes/svm-*) against the submission rules.

Stdlib only. Run from the repository root:

    python3 scripts/check_svm_note.py notes/svm-000001-solana-pq-authorization
    python3 scripts/check_svm_note.py --all

It checks structure and evidence labels and scans Lean for escape hatches.
It does not run Lean or Crust; check.sh and the CI workflow do that. A receipt is
only a claim until `crust prove` has been rerun on the spec.
"""
import hashlib
import json
import pathlib
import re
import sys

LABELS = ("model proof", "signature conformance", "executable", "author-reported")
REQUIRED = ("README.md", "EVIDENCE.md", "check.sh")
NAME = re.compile(r"^svm-\d{6}-[a-z0-9]+(-[a-z0-9]+)*$")
FORBIDDEN = [
    (re.compile(r"\bsorry(Ax)?\b"), "sorry"),
    (re.compile(r"\bnative_decide\b"), "native_decide"),
    (re.compile(r"^\s*axiom\s", re.M), "added axiom"),
    (re.compile(r"\badmit\b"), "admit"),
    (re.compile(r"\bskipKernelTC\b"), "skipKernelTC"),
]
STANDARD_AXIOMS = {"propext", "Classical.choice", "Quot.sound"}


def strip_lean_comments(text):
    text = re.sub(r"/-.*?-/", "", text, flags=re.S)
    return re.sub(r"--[^\n]*", "", text)


def check(note):
    errors = []
    if not NAME.match(note.name):
        errors.append(f"folder name must look like svm-000123-short-title, got {note.name}")
    for f in REQUIRED:
        if not (note / f).is_file():
            errors.append(f"missing {f}")
    if (note / "check.sh").is_file() and not (note / "check.sh").stat().st_mode & 0o111:
        errors.append("check.sh must be executable")
    ev = (note / "EVIDENCE.md")
    if ev.is_file():
        text = ev.read_text(encoding="utf-8").lower()
        if not any(l in text for l in LABELS):
            errors.append("EVIDENCE.md uses none of the evidence labels: " + ", ".join(LABELS))
    specs = sorted((note / "spec").glob("*.crust")) if (note / "spec").is_dir() else []
    if not specs:
        errors.append("spec/ must hold at least one .crust file")
    for spec in specs:
        receipt = note / "receipts" / (spec.stem + ".receipt.json")
        if not receipt.is_file():
            errors.append(f"missing receipt for {spec.name}: receipts/{receipt.name} (run crust prove)")
            continue
        try:
            data = json.loads(receipt.read_text(encoding="utf-8"))
        except ValueError as exc:
            errors.append(f"{receipt.name} is not JSON: {exc}")
            continue
        source = spec.read_bytes()
        for pattern, what in FORBIDDEN:
            if pattern.search(re.sub(r"//[^\n]*", "", source.decode("utf-8"))):
                errors.append(f"{spec.name} uses {what}")
        if data.get("source_sha256") != hashlib.sha256(source).hexdigest():
            errors.append(f"{receipt.name} was not made from this {spec.name}")
        for ob in data.get("obligations") or [{}]:
            axioms = ob.get("axioms")
            if ob.get("status") != "proved" or axioms is None or set(axioms) - STANDARD_AXIOMS:
                errors.append(f"{receipt.name}: {ob.get('name')} is {ob.get('status')} on axioms {axioms}")
        if data.get("verdict") not in ("VERIFIED", "verified", "proved"):
            errors.append(f"{receipt.name} verdict is {data.get('verdict')!r}, not verified")
    for lean in note.rglob("*.lean"):
        body = strip_lean_comments(lean.read_text(encoding="utf-8"))
        for pattern, what in FORBIDDEN:
            if pattern.search(body):
                errors.append(f"{lean.relative_to(note)} uses {what}")
    readme = note / "README.md"
    if readme.is_file():
        head = readme.read_text(encoding="utf-8").splitlines()[:3]
        if not head or not head[0].startswith("# " + note.name.split("-")[0] + "-" + note.name.split("-")[1]):
            errors.append("README.md must open with '# svm-000123: Title'")
    return errors


def main(argv):
    root = pathlib.Path("notes")
    if argv[1:] == ["--all"]:
        notes = sorted(p for p in root.glob("svm-*") if p.is_dir())
    else:
        notes = [pathlib.Path(a) for a in argv[1:]]
    if not notes:
        print("usage: check_svm_note.py NOTE_DIR... | --all")
        return 2
    failed = 0
    for note in notes:
        errs = check(note)
        if errs:
            failed += 1
            print(f"FAIL {note}")
            for e in errs:
                print(f"  - {e}")
        else:
            print(f"ok   {note}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
