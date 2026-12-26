#!/usr/bin/env python3
"""CA-06 differential comparison driver.

Compares every one of the ten generated .crust source bodies against the Rust
bodies they were lowered from, using the committed fixtures in this directory:

  per_body_out.txt   compact fixture from `rustc -O harness.rs && ./harness --per-body`:
                     one line per source body, <file>:<line> <fn> <inputset> <values>
                     with inputset char133 | byte128 | byte256 | divceil12
                     (see the header of per_body_out.txt / harness.rs)
  err_out.txt        the 8 error/edge div_ceil rows from harness_err.rs
  regex/*.crust      the ten generated files

Each .crust file is parsed and typechecked as its own module (the two
`is_*escapable_character` bodies get their crate's `is_meta_character` helper,
the only body they call) and called directly through `compiler.interp`, so
all ten bodies are exercised -- including the alternate spelling
(`is_escapable_character`) and the regex-lite copies that a by-name combined
module would deduplicate.

Defaults are relative to this directory, so from anywhere in the repo:

    python3 research/crust-anything/compare_all.py

For a regenerated run (fresh outputs from lower.py / harness.rs):

    python3 research/crust-anything/compare_all.py \
        --crust-dir /tmp/out --per-body /tmp/per_body_out.txt \
        --err-out /tmp/err_out.txt \
        --report /tmp/compare_report.json --receipts /tmp/per_function_receipts.json

--crust-root defaults to the repository containing this script (its
`compiler/parser.py`), or $CRUST_ROOT, or the current directory.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent

# Source body (pinned tree, file:line) -> generated .crust file.
BODY_TO_CRUST = {
    "regex-syntax/src/ast/parse.rs:103": "is_hex.crust",
    "regex-syntax/src/lib.rs:262": "is_meta_character.crust",
    "regex-syntax/src/lib.rs:305": "is_escapeable_character.crust",
    "regex-syntax/src/lib.rs:378": "is_word_byte.crust",
    "regex-automata/src/nfa/thompson/backtrack.rs:1881": "div_ceil.crust",
    "regex-automata/src/util/interpolate.rs:323": "is_valid_cap_letter.crust",
    "regex-lite/src/hir/mod.rs:45": "regex_lite_is_meta_character.crust",
    "regex-lite/src/hir/mod.rs:71": "is_escapable_character.crust",
    "regex-lite/src/hir/parse.rs:1377": "regex_lite_is_hex.crust",
    "regex-lite/src/interpolate.rs:276": "regex_lite_is_valid_cap_letter.crust",
}

# The only cross-body call in the ten generated files: is_*escapable_character
# calls is_meta_character. Each spelling gets its own crate's helper.
DEPS = {
    "is_escapeable_character.crust": ["is_meta_character.crust"],
    "is_escapable_character.crust": ["regex_lite_is_meta_character.crust"],
}

# Bodies whose Rust body also has the 8 error/edge div_ceil rows.
EDGE_BODIES = {"regex-automata/src/nfa/thompson/backtrack.rs:1881"}


def sha256_text(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def find_crust_root(cli_value):
    cands = []
    if cli_value:
        cands.append(Path(cli_value))
    else:
        env = os.environ.get("CRUST_ROOT")
        if env:
            cands.append(Path(env))
        cands += [HERE.parents[1], HERE.parents[2] if len(HERE.parents) > 2 else HERE, Path.cwd()]
    for c in cands:
        if (c / "compiler" / "parser.py").is_file():
            return c.resolve()
    raise SystemExit(
        "Crust compiler not found (looked for compiler/parser.py). "
        "Run from a Crust checkout or pass --crust-root PATH."
    )


CHAR_INPUTS = list(range(128)) + [233, 223, 937, 20013, 128512]
BYTE128 = list(range(128))
BYTE256 = list(range(256))
DIV_CEIL_PAIRS = [(0, 1), (1, 1), (9, 3), (10, 3), (11, 3), (12, 3), (13, 5),
                  (100, 7), (255, 16), (1_000_000, 3), (2**64 - 2, 2), (2**64 - 1, 1)]


def load_per_body(path: Path):
    """Return {body_key: {fn, kind, vectors: [(args_tuple, want)]}}.

    per_body_out.txt is the compact fixture from `harness.rs --per-body`:
        <file>:<line> <fn> <inputset> <values>
    with inputset char133 | byte128 | byte256 | divceil12 (see its header).
    """
    bodies = {}
    for ln, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not raw.strip() or raw.startswith("#"):
            continue
        p = raw.split()
        if len(p) != 4:
            raise SystemExit(f"{path}:{ln}: expected 4 fields: {raw[:80]!r}")
        key, fn, inputset, values = p
        if key in bodies:
            raise SystemExit(f"{path}:{ln}: duplicate body {key}")
        if inputset == "char133":
            want = [int(c) for c in values]
            if len(want) != len(CHAR_INPUTS) or any(w not in (0, 1) for w in want):
                raise SystemExit(f"{path}:{ln}: char133 needs {len(CHAR_INPUTS)} bits")
            vectors = [((cp,), w) for cp, w in zip(CHAR_INPUTS, want)]
            kind = "char"
        elif inputset in ("byte128", "byte256"):
            seq = BYTE128 if inputset == "byte128" else BYTE256
            want = [int(c) for c in values]
            if len(want) != len(seq) or any(w not in (0, 1) for w in want):
                raise SystemExit(f"{path}:{ln}: {inputset} needs {len(seq)} bits")
            vectors = [((b,), w) for b, w in zip(seq, want)]
            kind = "byte"
        elif inputset == "divceil12":
            want = [int(x) for x in values.split(",")]
            if len(want) != len(DIV_CEIL_PAIRS):
                raise SystemExit(f"{path}:{ln}: divceil12 needs {len(DIV_CEIL_PAIRS)} values")
            vectors = [(pair, w) for pair, w in zip(DIV_CEIL_PAIRS, want)]
            kind = "pair"
        else:
            raise SystemExit(f"{path}:{ln}: unknown inputset {inputset!r}")
        bodies[key] = {"fn": fn, "kind": kind, "vectors": vectors}
    return bodies


def load_err_rows(path: Path):
    rows = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        if not raw.strip():
            continue
        p = raw.split()
        if len(p) < 4 or p[0] != "div_ceil":
            raise SystemExit(f"{path}: unexpected line {raw!r}")
        a, b, status = int(p[1]), int(p[2]), p[3]
        if status == "ok":
            rows.append((a, b, "ok", int(p[4])))
        else:
            rows.append((a, b, "panic", None))
    return rows


def norm(v):
    if isinstance(v, bool):
        return 1 if v else 0
    return v


def fn_name_of(src: str) -> str:
    m = re.search(r"(?m)^\s*fn\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(", src)
    if not m:
        raise SystemExit("no fn found in crust source")
    return m.group(1)


def main(argv=None):
    ap = argparse.ArgumentParser(description="CA-06 per-body differential comparison")
    ap.add_argument("--crust-root", default=None, help="Crust checkout containing compiler/parser.py")
    ap.add_argument("--crust-dir", default=str(HERE / "regex"), help="directory with the ten .crust files")
    ap.add_argument("--per-body", default=str(HERE / "per_body_out.txt"), help="per-body fixture from harness.rs --per-body")
    ap.add_argument("--rust-out", default=str(HERE / "rust_out.txt"), help="401-row benign table (aggregate fixture)")
    ap.add_argument("--err-out", default=str(HERE / "err_out.txt"), help="8 error/edge rows")
    ap.add_argument("--report", default=str(HERE / "compare_report.json"), help="summary JSON to write")
    ap.add_argument("--receipts", default=str(HERE / "per_function_receipts.json"), help="per-function receipts JSON to write")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)

    crust_root = find_crust_root(args.crust_root)
    sys.path.insert(0, str(crust_root))
    from compiler.parser import parse_source
    from compiler.typecheck import check_module
    from compiler.interp import call, CrustTrap

    crust_dir = Path(args.crust_dir)
    per_body = load_per_body(Path(args.per_body))
    err_rows = load_err_rows(Path(args.err_out))

    missing = [k for k in BODY_TO_CRUST if k not in per_body]
    extra = [k for k in per_body if k not in BODY_TO_CRUST]
    if missing or extra:
        raise SystemExit(f"per-body fixture does not match the ten bodies; missing={missing} extra={extra}")
    if len(BODY_TO_CRUST) != 10:
        raise SystemExit("expected 10 bodies")

    receipts = []
    crust_values = {}   # (body_key, args) -> crust result (normalised)
    total_cmp = total_mm = 0
    edge_cmp = edge_mm = 0
    for body, fname in BODY_TO_CRUST.items():
        p = crust_dir / fname
        src = p.read_text(encoding="utf-8")
        fn = fn_name_of(src)
        exp = per_body[body]
        if fn != exp["fn"]:
            raise SystemExit(f"{fname}: fn is {fn!r}, fixture body {body} says {exp['fn']!r}")
        rec = {
            "body": body,
            "fn": fn,
            "crust_file": f"regex/{fname}",
            "crust_sha256": sha256_text(src),
            "kind": exp["kind"],
            "vectors": len(exp["vectors"]),
            "mismatches": 0,
            "standalone_typecheck": True,
            "standalone_error": None,
            "module_files": [fname],
            "deps": [],
        }
        # 1) standalone typecheck (records that the two is_*escapable_character
        #    bodies need their is_meta_character helper).
        try:
            m0 = parse_source(src)
            check_module(m0)
        except Exception as ex:  # noqa: BLE001
            rec["standalone_typecheck"] = False
            rec["standalone_error"] = f"{type(ex).__name__}: {ex}"[:200]
        # 2) per-body module = this file + its dependency (if any)
        deps = DEPS.get(fname, [])
        parts = []
        for d in deps:
            ds = (crust_dir / d).read_text(encoding="utf-8")
            parts.append(ds)
            rec["module_files"].append(d)
        parts.append(src)
        rec["deps"] = [f"regex/{d}" for d in deps]
        module_src = "\n".join(parts)
        m = parse_source(module_src)
        check_module(m)
        # 3) call this body's own function on every fixture input
        for a, want in exp["vectors"]:
            try:
                got = norm(call(m, fn, *a))
            except CrustTrap:
                got = "CrustTrap"
            crust_values[(body, a)] = got
            total_cmp += 1
            if got != want:
                rec["mismatches"] += 1
                if len(rec.setdefault("mismatch_samples", [])) < 5:
                    rec["mismatch_samples"].append({"args": list(a), "want": want, "got": got})
        # 4) error/edge rows for div_ceil
        if body in EDGE_BODIES:
            rec["edge_vectors"] = len(err_rows)
            rec["edge_mismatches"] = 0
            for a, b, status, want in err_rows:
                try:
                    v = call(m, fn, a, b)
                    got_s, got_v = "ok", norm(v)
                except CrustTrap:
                    got_s, got_v = "panic", None
                ok = (got_s == "panic") if status == "panic" else (got_s == "ok" and got_v == want)
                edge_cmp += 1
                if not ok:
                    rec["edge_mismatches"] += 1
                    edge_mm += 1
                    rec.setdefault("edge_mismatch_samples", []).append(
                        {"args": [a, b], "want": [status, want], "got": [got_s, got_v]})
        else:
            rec["edge_vectors"] = 0
            rec["edge_mismatches"] = 0
        total_mm += rec["mismatches"]
        receipts.append(rec)

    # 5) the 401-row aggregate fixture must agree with the per-body fixture
    #    (this is the count reconciliation: 128 + 5 + 12 + 256 = 401).
    by_key = {k: dict(v["vectors"]) for k, v in per_body.items()}
    row_counts = {"byte": 0, "char": 0, "div_ceil": 0, "cap": 0}
    consist = 0
    consist_bad = []
    for raw in Path(args.rust_out).read_text(encoding="utf-8").splitlines():
        if not raw.strip():
            continue
        p = raw.split()
        kind = p[0]
        row_counts[kind] = row_counts.get(kind, 0) + 1
        if kind == "byte":
            b = int(p[1])
            want = [int(x) for x in p[2:]]
            got = [by_key["regex-syntax/src/ast/parse.rs:103"][(b,)],
                   by_key["regex-syntax/src/lib.rs:262"][(b,)],
                   by_key["regex-syntax/src/lib.rs:305"][(b,)],
                   by_key["regex-syntax/src/lib.rs:378"][(b,)]]
        elif kind == "char":
            c = int(p[1])
            want = [int(x) for x in p[2:]]
            got = [by_key["regex-syntax/src/ast/parse.rs:103"][(c,)],
                   by_key["regex-syntax/src/lib.rs:262"][(c,)],
                   by_key["regex-syntax/src/lib.rs:305"][(c,)]]
        elif kind == "div_ceil":
            a, b, w = int(p[1]), int(p[2]), int(p[3])
            want = [w]
            got = [by_key["regex-automata/src/nfa/thompson/backtrack.rs:1881"][(a, b)]]
        elif kind == "cap":
            b, w = int(p[1]), int(p[2])
            want = [w]
            got = [by_key["regex-automata/src/util/interpolate.rs:323"][(b,)]]
        else:
            raise SystemExit(f"unknown rust_out row kind {kind!r}")
        consist += 1
        if got != want:
            consist_bad.append({"row": raw, "per_body": got})
    rows = sum(row_counts.values())

    # 6) aggregate "benign" and "edge" checks, computed through the per-body
    #    crust values (not a by-name combined module).
    benign_mm = []
    benign_rows = 0
    for raw in Path(args.rust_out).read_text(encoding="utf-8").splitlines():
        if not raw.strip():
            continue
        p = raw.split()
        kind = p[0]
        benign_rows += 1
        if kind == "byte":
            b = int(p[1])
            want = [int(x) for x in p[2:]]
            got = [crust_values[("regex-syntax/src/ast/parse.rs:103", (b,))],
                   crust_values[("regex-syntax/src/lib.rs:262", (b,))],
                   crust_values[("regex-syntax/src/lib.rs:305", (b,))],
                   crust_values[("regex-syntax/src/lib.rs:378", (b,))]]
        elif kind == "char":
            c = int(p[1])
            want = [int(x) for x in p[2:]]
            got = [crust_values[("regex-syntax/src/ast/parse.rs:103", (c,))],
                   crust_values[("regex-syntax/src/lib.rs:262", (c,))],
                   crust_values[("regex-syntax/src/lib.rs:305", (c,))]]
        elif kind == "div_ceil":
            a, b, w = int(p[1]), int(p[2]), int(p[3])
            want = [w]
            got = [crust_values[("regex-automata/src/nfa/thompson/backtrack.rs:1881", (a, b))]]
        elif kind == "cap":
            b, w = int(p[1]), int(p[2])
            want = [w]
            got = [crust_values[("regex-automata/src/util/interpolate.rs:323", (b,))]]
        if got != want:
            benign_mm.append({"line": raw, "rust": want, "crust": got})

    edge_mm_list = []
    divkey = "regex-automata/src/nfa/thompson/backtrack.rs:1881"
    dm = parse_source("\n".join((crust_dir / f).read_text(encoding="utf-8")
                                for f in ["div_ceil.crust"]))
    check_module(dm)
    for a, b, status, want in err_rows:
        try:
            v = call(dm, "div_ceil", a, b)
            got_s, got_v = "ok", norm(v)
        except CrustTrap:
            got_s, got_v = "panic", None
        ok = (got_s == "panic") if status == "panic" else (got_s == "ok" and got_v == want)
        if not ok:
            edge_mm_list.append({"args": [a, b], "rust": [status, want], "crust": [got_s, got_v]})

    report = {
        "per_body": {"bodies": len(receipts), "comparisons": total_cmp, "edge_comparisons": edge_cmp,
                     "mismatches": total_mm + edge_mm},
        "benign": {"rows": benign_rows, "mismatches": benign_mm},
        "edge": {"rows": len(err_rows), "mismatches": edge_mm_list},
        "fixture_consistency": {"rust_out_rows": rows, "row_kinds": row_counts,
                                "mismatches": consist_bad},
    }
    Path(args.report).write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    receipts_doc = {
        "schema": "crust-anything/ca06-per-function-receipts/v1",
        "pinned_source": "rust-lang/regex@fde4946d4a3cb367338a21493ec91ec7106a12b4",
        "fixtures": {"per_body": "per_body_out.txt", "rust_out": "rust_out.txt", "err_out": "err_out.txt"},
        "totals": {"bodies": len(receipts), "comparisons": total_cmp,
                   "edge_comparisons": edge_cmp, "mismatches": total_mm + edge_mm},
        "functions": receipts,
    }
    Path(args.receipts).write_text(json.dumps(receipts_doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    if not args.quiet:
        print(json.dumps({
            "bodies": len(receipts), "comparisons": total_cmp, "edge_comparisons": edge_cmp,
            "mismatches": total_mm + edge_mm,
            "benign_rows": benign_rows, "benign_mismatches": len(benign_mm),
            "edge_rows": len(err_rows), "edge_mismatches": len(edge_mm_list),
            "fixture_rows": rows, "fixture_consistency_mismatches": len(consist_bad),
            "row_kinds": row_counts,
        }, indent=1))
    return 0 if (total_mm + edge_mm) == 0 and not benign_mm and not edge_mm_list and not consist_bad else 1


if __name__ == "__main__":
    raise SystemExit(main())
