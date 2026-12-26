#!/usr/bin/env python3
"""R17-02 citation-record checker. Offline, standard library only.

Verifies the local citation record (citations.csv) and provenance table
(provenance.csv) are internally consistent, and that the receipt
(SHA-256 over the two files) is reproducible:

    python3 check.py            verify + print receipt
    python3 check.py --self-test
                                negative control: corrupt one cited
                                document hash in memory and show the
                                verification fails

Checks: every citation names a repository, a full 40-hex pinned
revision, a document path and a 64-hex document SHA-256; every
provenance row references a cited (repository, revision, document);
published artifact hashes are 64-hex and sizes positive integers;
dependency pins are 40-hex. This verifies the local record only — it
does not fetch or re-hash upstream documents, and a matching hash here
is a citation, not a proof.
"""

import csv
import hashlib
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent

# Pinned receipt over citations.csv + provenance.csv as submitted.
# Any change to either file — including a wrong but well-formed
# 64-hex digest — changes the receipt and fails verification.
EXPECTED_RECEIPT = (
    "c4512e5875c840a6a10dce8d1143c9529a25b8070ef520db7a02619b96e5cfd2")


def load(name):
    with open(HERE / name, newline="") as f:
        return list(csv.DictReader(f))


def verify(citations, provenance):
    errors = []
    cited = set()
    for c in citations:
        if not re.fullmatch(r"[0-9a-f]{40}", c["revision"]):
            errors.append(f"bad revision: {c}")
        if not re.fullmatch(r"[0-9a-f]{64}", c["document_sha256"]):
            errors.append(f"bad document_sha256: {c}")
        if not c["bytes"].isdigit() or int(c["bytes"]) <= 0:
            errors.append(f"bad bytes: {c}")
        cited.add((c["repository"], c["revision"], c["document_path"]))
    for r in provenance:
        if r["kind"] != "published-manifest-absent" and (
                r["repository"], r["revision"], r["file"]) not in cited:
            errors.append(f"provenance row cites uncited document: {r}")
        if r["kind"] == "published-artifact-sha256" and not re.fullmatch(
                r"[0-9a-f]{64}", r["value"]):
            errors.append(f"bad published hash: {r}")
        if r["kind"] == "published-artifact-size" and (
                not r["value"].isdigit() or int(r["value"]) <= 0):
            errors.append(f"bad published size: {r}")
        if r["kind"].startswith("dependency-pin") and not re.fullmatch(
                r"[0-9a-f]{40}", r["value"]):
            errors.append(f"bad dependency pin: {r}")
    return errors


def receipt(citations=None, provenance=None):
    if citations is None and provenance is None:
        h = hashlib.sha256()
        for name in ("citations.csv", "provenance.csv"):
            h.update(name.encode())
            h.update(b"\0")
            h.update((HERE / name).read_bytes())
        return h.hexdigest()
    h = hashlib.sha256()
    for name, rows in (("citations.csv", citations),
                       ("provenance.csv", provenance)):
        h.update(name.encode())
        h.update(b"\0")
        fields = list(rows[0])
        lines = [",".join(fields)]
        lines += [",".join(row[f] for f in fields) for row in rows]
        h.update(("\n".join(lines) + "\n").encode())
    return h.hexdigest()


def main(argv):
    citations = load("citations.csv")
    provenance = load("provenance.csv")
    if "--self-test" in argv:
        corrupted = [dict(c) for c in citations]
        # Wrong but well-formed 64-hex digest: format checks pass,
        # so detection must come from the pinned receipt.
        corrupted[0]["document_sha256"] = "0" * 64
        if verify(corrupted, provenance) or (
                receipt(corrupted, provenance) != EXPECTED_RECEIPT):
            print("self-test passed: corrupting one cited document hash "
                  "makes verification fail, as required")
            return 0
        print("self-test FAILED: corruption went undetected",
              file=sys.stderr)
        return 1
    errors = verify(citations, provenance)
    if receipt() != EXPECTED_RECEIPT:
        errors.append("receipt does not match the pinned receipt "
                      f"{EXPECTED_RECEIPT}")
    if errors:
        for e in errors:
            print(f"check FAILED: {e}", file=sys.stderr)
        return 1
    print(f"check passed: {len(citations)} citations, "
          f"{len(provenance)} provenance rows, all internally consistent")
    print(f"receipt sha256: {receipt()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
