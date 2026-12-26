# SPDX-License-Identifier: Apache-2.0
"""Usage: python -I -B replay.py CRUST_DIR (SWAGGER_YAML | --offline) [--emit NEW_DIRECTORY]"""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import normalize as subject
import reference

SCHEMA = "3ffe3406c673e992806dae27bf33c307acd67f4a718f12e2e6e2b8c3960dc565"
TOOL = "73bd64ab7260810a826b66e1022accb630c2f73e86e9e2379a03fd2282bc6689"
IR = "3c5e81b591c889fcb665f2f6814e37db56e4ea88f2c052f2439f406d8993b016"
PY = "49038ebaeaae1ce0f1d2f7d3074c064ff0c9e3a06f96e5856dfcd5ea6d47bb01"


def check(ok, label):
    if not ok:
        raise ValueError(label)


def digest(data):
    return sha256(data).hexdigest()


def validator(path):
    import yaml
    from openapi_schema_validator import OAS30Validator

    raw = path.read_bytes()
    check(digest(raw) == SCHEMA, "swagger.yaml bytes differ")
    schemas = yaml.safe_load(raw)["components"]["schemas"]

    def expand(x):
        if isinstance(x, list):
            return [expand(y) for y in x]
        if not isinstance(x, dict):
            return x
        if "$ref" in x:
            # Only the five local schema nodes reachable from QuoteResponse.
            # An OAS 3.0 Reference Object ignores siblings, e.g. SwapMode's required.
            prefix = "#/components/schemas/"
            check(x["$ref"].startswith(prefix), "non-local reference")
            return expand(schemas[x["$ref"][len(prefix):]])
        return {k: expand(v) for k, v in x.items()}

    oracle = OAS30Validator(expand(schemas["QuoteResponse"]))

    def reject(record):
        error = next(oracle.iter_errors(record), None)
        if error is not None:
            return tuple(error.absolute_path), error.validator
        return None

    return reject


def build(root):
    names = "__init__ ast_nodes codegen_py errors interp ir lexer parser typecheck".split()
    src = b"".join(n.encode() + b"\0" + (root / "compiler" / f"{n}.py").read_bytes()
                   + b"\0" for n in names)
    check(digest(src) == TOOL, "compiler bytes differ (use LF)")
    sys.path.insert(0, str(root.resolve()))
    from compiler import interp, ir, codegen_py, parser, typecheck

    source = (HERE / "weights.crust").read_text(encoding="utf8")
    ast = parser.parse_source(source)
    protections = typecheck.check_module(ast)
    tree = ir.dumps(ir.lower_module(ast, protections)).encode()
    code = codegen_py.generate_python(ast, protections).encode()
    check(digest(tree) == IR and digest(code) == PY, "compiler output differs")
    namespace = {}
    exec(compile(code, "weights.compiled.py", "exec"), namespace)
    model = interp.load_module(source)
    engines = [
        ("ast", lambda name, *args: interp.call(model, name, *args), interp.CrustTrap),
        ("emitted", lambda name, *args: namespace[name](*args), namespace["CrustTrap"]),
    ]
    return engines, {"weights.ir.json": tree, "weights.compiled.py": code}


def unique(items):
    obj = dict(items)
    check(len(items) == len(obj), "duplicate member in fixture")
    return obj


def corpus(reject, engines):
    rows, accepted = [], {}
    for line in (HERE / "cases.jsonl").read_bytes().splitlines():
        case = json.loads(line, object_pairs_hook=unique)
        name, record, goal = case["id"], case["record"], case["expect"]
        check(all(row["id"] != name for row in rows), "duplicate case")
        row = {"id": name, "verdict": goal}
        rows.append(row)
        err = reject(record)
        check((err is not None) == (goal == "schema"), f"{name} schema")
        if err is not None:
            row["rejection"] = [list(err[0]), err[1]]
            continue
        original = reference.canonical(record)
        expected = reference.expected(record)
        check((expected is None) == (goal == "profile"), f"{name} reference")
        for backend, call, trap in engines:
            tag = f"{name} {backend}"
            # Fresh parse for each engine. Only its genuine profile rejects qualify.
            item = json.loads(line, object_pairs_hook=unique)["record"]
            try:
                result = subject.normalize(call, item)
            except (subject.ProfileError, trap) as e:
                check(goal == "profile", f"{tag} unexpected reject: {e}")
                row[backend] = [type(e).__name__, str(e)]
                continue
            check(goal == "accept", f"{tag} missed rejection")
            wire, audit = result
            check(reference.canonical(item) == original, f"{tag} mutated input")
            check(wire == expected[0], f"{tag} bytes")
            check(reference.canonical(audit) == reference.canonical(expected[1]), f"{tag} audit")
            restored = json.loads(wire, object_pairs_hook=unique)
            check(reject(restored) is None, f"{tag} output schema")
            check(subject.normalize(call, restored) == result, f"{tag} second pass")
            row.update(sha256=digest(wire), normalized=restored, audit=audit)
            accepted[name] = wire
    for name in ("absent", "null", "zero", "AB", "large"):
        check(accepted[name] == accepted[name + "-rekeyed"], f"key order {name}")
    check(len({accepted[n] for n in ("absent", "null", "zero")}) == 3, "lost state")
    check(accepted["AB"] != accepted["BA"], "lost array order")
    check(b'"inAmount":"9007199254740993"' in accepted["large"], "lost precision")
    check(b'"outAmount":"00042"' in accepted["large"], "lost spelling")
    return rows


def scalars(engines):
    bad = [
        ("pct_key", False, True, 0), ("pct_key", False, False, 1),
        ("pct_key", True, True, 1), ("pct_key", True, False, 256),
        ("pct_state", 258), ("pct_value", 0), ("pct_value", 1),
        ("bp_key", False, 1), ("bp_key", True, 65536), ("bp_present", 65537),
        ("bp_value", 0), ("nearest_whole", 65536), ("push_digit", 0, 10),
        ("push_digit", 1844674407370955161, 6),
    ]
    for backend, call, trap in engines:
        for key in range(258):
            state = call("pct_state", key)
            want = "absent" if key == 0 else "null" if key == 1 else "integer"
            check(state == want, f"{backend} state {key}")
            n = call("pct_value", key) if key >= 2 else 0
            check(n == max(key - 2, 0), f"{backend} percent {key}")
            check(call("pct_key", key != 0, key == 1, n) == key, "percent inversion")
        check(not call("bp_present", 0) and call("bp_key", False, 0) == 0, "bps unset")
        for n in range(65536):
            key = call("bp_key", True, n)
            check(key == n + 1 and call("bp_present", key), f"{backend} bps tag {n}")
            check(call("bp_value", key) == n, f"{backend} bps inversion {n}")
            check(call("nearest_whole", n) == reference.rounded(n), f"{backend} round {n}")
        for args in bad:
            try:
                call(*args)
            except trap:
                continue
            raise ValueError(f"{backend} missed trap {args}")
    return {"percent_codes": 258, "bps_codes": 65537, "rounded": 65536, "traps": len(bad)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("schema", nargs="?", type=Path, help="pinned swagger.yaml for OAS30Validator")
    mode.add_argument("--offline", action="store_true", help="in-tree fixture rules, stdlib only")
    parser.add_argument("--emit", type=Path, help="new directory for local build and results")
    args = parser.parse_args()
    if args.offline:
        from shape import reject
        print("Gate: local fixture rules (no OpenAPI library)")
    else:
        reject = validator(args.schema)
        print("Gate: OAS30Validator", SCHEMA)
    engines, files = build(args.root)
    rows = corpus(reject, engines)
    counts = Counter(r["verdict"] for r in rows)
    check(counts == {"accept": 25, "schema": 11, "profile": 9}, "fixture counts")
    print("Record outcomes", dict(counts))
    print("Per engine", scalars(engines))
    results = b"".join(reference.canonical(row) + b"\n" for row in rows)
    check(results == (HERE / "results.jsonl").read_bytes(), "recorded evidence differs")
    if args.emit:
        args.emit.mkdir()
        for name, content in {**files, "results.jsonl": results}.items():
            (args.emit / name).write_bytes(content)

    print("IR", IR)
    print("Python", PY)
    print("Results", digest(results))


if __name__ == "__main__":
    main()
