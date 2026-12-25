"""Emit and validate the bounded CA-02 translation in an offline work directory."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import sys

from compiler import codegen_py, ir
from compiler.interp import load_module

import abi
import build
import differential as diff
import geometry
from inventory import inventory
import pixels

HERE = Path(__file__).resolve().parent
CRUST_PIN = "4f6951de8a3c79d874650bf3645bac8346b1a854"
BOOTSTRAP = "536132a9d874bcff088758ba33cb90bf0bb7a5b8"
COMPILER_HASH = "4cd1671ebc896ce3556a081d81ef7ae40e95f6dec68efe416b1b5aaaf32ee178"
COMPILER_FILES = ("__init__", "ast_nodes", "codegen_py", "errors", "interp",
                  "ir", "lexer", "parser", "typecheck")
COMPOSE = {"flip_vertical", "flip_horizontal", "flip_horizontal_mut", "flip_vertical_mut"}
SELECT = {
    "compose": COMPOSE,
    "geometric_transformations": set(diff.GEOMETRY) - COMPOSE,
    "contrast": set(diff.THRESHOLDS),
    "local_binary_patterns": set(diff.SCALARS),
}
ROOTS = {f"imageproc::{m}::{f}" for m, names in SELECT.items() for f in names}


def blocked(row):
    if "macro" in row:
        return "macro_expansion"
    if "{impl#" in row["id"]:
        return "impl_method"
    if row["file"] in {f"src/{m}.rs" for m in SELECT}:
        return "outside_selected_grammars"
    return "outside_selected_modules"


def generate(work):
    rows = inventory(work / "hir.txt")
    parts = [abi.prelude()]
    seen = set()
    scalar_candidates = 0
    counts = Counter()
    table = ["id\tfile\tline\tmacro\tstatus\treason\tselected_source_sha256"]
    sources = {}
    for row in rows:
        key, file, line, name = (row[k] for k in ("id", "file", "line", "name"))
        if file not in sources:
            sources[file] = (work / "imageproc" / file).read_text(encoding="utf-8").splitlines()
        lines = sources[file]
        if not re.search(r"\bfn\s+" + re.escape(name) + r"\b", lines[line - 1]):
            raise ValueError(f"source location mismatch for {key}")
        digest = "-"
        if key in ROOTS:
            # The 12 pinned, top-level bodies have column-zero closing braces
            # and no strings, comments or macros. The grammar consumes every token.
            end = lines.index("}", line)
            source = "\n".join(lines[line - 1:end + 1])
            digest = build.sha(source.encode())
            # A necessary condition of PR #511: a top-level result of
            # u64 or bool. All selected bodies fail even this first gate.
            if re.search(r"->\s*(?:u64|bool)\s*$", source.split("{", 1)[0]):
                scalar_candidates += 1
            if name in diff.GEOMETRY:
                target = geometry.translate(source, name)
                reason = "symbolic_permutation" if name.endswith("_mut") or name in (
                    "rotate90", "rotate270") else "clone_call"
            else:
                target = pixels.translate(source, name)
                reason = {"min_shift": "byte_fold", "count_transitions": "byte_xor_popcount",
                          "threshold": "clone_call", "threshold_mut": "pointwise_match"}[name]
            parts.append(f"// {key} ({file}:{line})\n{target}")
            status = "generated"
            seen.add(name)
        else:
            status, reason = "blocked", blocked(row)
        counts[status, reason] += 1
        table.append("\t".join([key, file, str(line), row.get("macro", ""), status, reason, digest]))
    if scalar_candidates:
        raise ValueError("baseline needs full signature check")
    if len(rows) != 480 or seen != set(diff.ALL):
        raise ValueError("unexpected active profile or missing selected bodies")
    reasons = {s: {r: n for (k, r), n in counts.items() if k == s} for s in ("generated", "blocked")}
    return "\n\n".join(parts) + "\n", "\n".join(table) + "\n", reasons


def replay(work, output, check):
    root = Path(ir.__file__).resolve().parent
    manifest = "".join(f"{build.sha((root / (name + '.py')).read_bytes())}  compiler/{name}.py\n"
                       for name in COMPILER_FILES)
    if build.sha(manifest.encode()) != COMPILER_HASH:
        raise ValueError("Crust compiler drift: use the pinned checkout on PYTHONPATH")
    profile = json.loads((work / "build.json").read_text(encoding="utf-8"))
    if (profile["imageproc"] != build.REV or profile["inputs_sha256"] != build.PINS
            or profile["oracle_rs_sha256"] != build.sha((HERE / "oracle.rs").read_bytes())):
        raise ValueError("wrong build receipt")
    # ELF bytes can vary with absolute paths. Keep this check local to the build.
    if profile.pop("local_oracle_sha256") != build.sha((work / "oracle").read_bytes()):
        raise ValueError("oracle changed after build")
    source, table, reasons = generate(work)
    module = load_module(source)
    typed_ir = ir.lower_module(module, {})
    py = codegen_py.generate_python(module, {})
    backend = {}
    # Only the pinned compiler output for the closed grammar above is executed.
    exec(compile(py, "<crust-python>", "exec"), backend)
    generated = sum(reasons["generated"].values())
    checked = {f["name"] for f in typed_ir["functions"]} & set(diff.ALL)
    executable = {n for n in checked if callable(backend.get(n))}
    if checked != set(diff.ALL) or executable != checked:
        raise ValueError("target missing after IR or backend lowering")
    results = diff.compare(work / "oracle", module, backend)
    blocked_count = sum(reasons["blocked"].values())
    artifacts = {"imageproc.crust": source, "inventory.tsv": table}
    hashes = {name: build.sha(data.encode()) for name, data in artifacts.items()}
    hashes["compiler_inputs"] = COMPILER_HASH
    hashes["typed_ir"] = build.sha(ir.dumps(typed_ir).encode())
    hashes["python_backend"] = build.sha(py.encode())
    receipt = dict(
        schema="crust-anything/imageproc/v1", rust=profile, crust=CRUST_PIN,
        bootstrap_signature_baseline=dict(revision=BOOTSTRAP, selected=generated, eligible=0),
        counts=dict(active=generated + blocked_count, blocked=blocked_count, generated=generated,
                    type_checked=len(checked), executable=len(executable),
                    runtime_tested=len(results["matched"]), formally_proved=0),
        reasons=reasons, differential=results, sha256=hashes, shapes=len(geometry.SHAPES),
    )
    artifacts["receipt.json"] = json.dumps(receipt, indent=2, sort_keys=True) + "\n"
    if not check:
        output.mkdir(parents=True, exist_ok=False)
    for name, data in artifacts.items():
        if check:
            if (output / name).read_bytes() != data.encode():
                raise ValueError(f"artifact mismatch: {name}")
        else:
            (output / name).write_bytes(data.encode())
    print("Python", sys.version.split()[0], receipt["counts"])
    print("Matched", results["total"], "Rust cases across both targets.",
          results["trap_total"], "additional invalid ABI cases trapped in both.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--check", action="store_true", help="compare existing artifacts byte-for-byte")
    args = parser.parse_args()
    replay(args.work.resolve(), args.output.resolve(), args.check)
