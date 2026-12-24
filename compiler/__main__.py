"""Crust compiler CLI.

    python3 -m compiler check <file.crust>
    python3 -m compiler compile <file.crust> --target python|ir-json --out <path>
    python3 -m compiler compile <spec.crust> --chain solana|bitcoin|ethereum|zcash --out-dir <dir>

The --chain form compiles a chain spec (see compiler/spec.py) into a
verification package: a Lean model module (<spec>.lean) and an
obligations manifest (<spec>.obligations.json, crust/obligations/v1).

Exit status: 0 on success, 1 on any compile error (diagnostic on stderr),
2 on usage errors. Works from the repository root; paths are used as given.
"""
import argparse
import sys
from pathlib import Path

from .codegen_py import generate_python
from .errors import CompileError
from .ir import dumps, lower_module
from .parser import parse_source
from .typecheck import check_module

CHAINS = ["solana", "bitcoin", "ethereum", "zcash", "cardano"]
# Stateful `contract` sources (compiler/contract.py). Each target maps to
# (module, function) taking the contract IR and returning the generated text.
CONTRACT_GENERATORS = {
    "contract-ir": ("contract", "dumps"),
    "solidity": ("codegen_solidity", "generate_solidity"),
    "anchor": ("codegen_anchor", "generate_anchor"),
    "lean": ("codegen_lean_contract", "generate_lean"),
}
CONTRACT_TARGETS = list(CONTRACT_GENERATORS)


def _compile_contract(args) -> int:
    import importlib
    from .contract import load_contract
    try:
        source = args.source.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise CompileError(f"cannot read UTF-8 source: {exc}")
    ir = load_contract(source)
    if args.command == "check":
        print(f"{args.source}: ok (contract)")
        return 0
    if args.target not in CONTRACT_TARGETS:
        raise CompileError(f"a contract source needs --target {'|'.join(CONTRACT_TARGETS)}")
    module, function = CONTRACT_GENERATORS[args.target]
    output = getattr(importlib.import_module(f".{module}", __package__), function)(ir)
    if args.out.exists() and args.out.resolve() == args.source.resolve():
        raise CompileError("output would overwrite the input")
    args.out.write_text(output, encoding="utf-8", newline="\n")
    print(f"{args.source}: compiled -> {args.out} ({args.target}, model-level)")
    return 0


def _load(path: Path):
    try:
        source = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise CompileError(f"cannot read UTF-8 source: {exc}")
    module = parse_source(source)
    protections = check_module(module)
    return module, protections


def _load_spec(path: Path):
    from .spec import check_spec, is_spec_source, parse_spec_source
    try:
        source = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise CompileError(f"cannot read UTF-8 source: {exc}")
    if not is_spec_source(source):
        raise CompileError(
            "not a chain spec: this path expects a file whose first "
            "declaration is a `spec` block")
    return check_spec(parse_spec_source(source)), source


def _compile_chain(args) -> int:
    from chains import get_chain
    from .codegen_lean import (canonical_json, generate_module,
                               obligations_manifest)
    spec, source = _load_spec(args.source)
    if args.chain != spec.chain:
        raise CompileError(
            f"chain mismatch: --chain {args.chain} but the spec declares "
            f"chain {spec.chain}")
    chain_module = get_chain(spec.chain)
    try:
        model = generate_module(spec, chain_module)
        manifest = obligations_manifest(spec, source)
        compacted = None
        if args.with_compact:
            from .compact import compact_source
            from .spec import check_spec, parse_spec_source
            compacted = compact_source(source)
            compact_spec = check_spec(parse_spec_source(compacted))
            compact_manifest = obligations_manifest(compact_spec, compacted)
            # Source identity changes; the model and every obligation must not.
            if (generate_module(compact_spec, chain_module) != model or
                {k: v for k, v in compact_manifest.items() if k != "source_sha256"} !=
                {k: v for k, v in manifest.items() if k != "source_sha256"}):
                raise CompileError("compact source does not compile to the same model and goals")

        lean_path = args.out_dir / f"{spec.name}.lean"
        manifest_path = args.out_dir / f"{spec.name}.obligations.json"
        compact_path = args.out_dir / f"{spec.name}.compact.crust"
        outputs = [(lean_path, model.encode("utf-8")),
                   (manifest_path, canonical_json(manifest) + b"\n")]
        if compacted is not None:
            outputs.append((compact_path, compacted.encode("utf-8")))
        if any(path.resolve() == args.source.resolve()
               or (path.exists() and path.samefile(args.source)) for path, _ in outputs):
            raise CompileError("output would overwrite the input; use a separate output directory")
        args.out_dir.mkdir(parents=True, exist_ok=True)
        for path, data in outputs:
            path.write_bytes(data)
    except OSError as exc:
        raise CompileError(f"cannot write verification package: {exc}") from exc
    if compacted is not None:
        print(f"compacted -> {compact_path} (same model and proof goals)")
    print(f"{args.source}: compiled -> {lean_path} + {manifest_path} "
          f"(chain {spec.chain}, model-level)")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="crust-compiler")
    sub = parser.add_subparsers(dest="command", required=True)
    p_check = sub.add_parser("check", help="parse and type-check a .crust file")
    p_check.add_argument("source", type=Path)
    p_compile = sub.add_parser("compile", help="compile a .crust file")
    p_compile.add_argument("source", type=Path)
    p_compile.add_argument("--target", choices=["python", "ir-json"] + CONTRACT_TARGETS)
    p_compile.add_argument("--out", type=Path)
    p_compile.add_argument("--chain", choices=CHAINS,
                           help="compile a chain spec into a verification "
                                "package (requires --out-dir)")
    p_compile.add_argument("--out-dir", type=Path)
    p_compile.add_argument("--with-compact", action="store_true",
                           help="also emit token-preserving source (chain specs only)")
    args = parser.parse_args(argv)
    if args.command == "compile" and args.with_compact and not args.chain:
        parser.error("--with-compact requires --chain")

    try:
        from .contract import is_contract_source
        try:
            _text = args.source.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            _text = ""
        if is_contract_source(_text):
            if args.command == "compile" and (args.chain or not args.out):
                parser.error("contract sources compile with --target ... --out <path>")
            return _compile_contract(args)
        if args.command == "compile" and args.target in CONTRACT_TARGETS:
            raise CompileError(f"--target {args.target} needs a contract source")
        if args.command == "compile" and args.chain:
            if not args.out_dir:
                parser.error("--chain compilation requires --out-dir")
            return _compile_chain(args)
        if args.command == "compile":
            if not args.target:
                parser.error("compile requires --target or --chain")
            if not args.out:
                parser.error("--target compilation requires --out")
        if args.command == "check":
            from .spec import is_spec_source
            try:
                source = args.source.read_text(encoding="utf-8")
            except (OSError, UnicodeError) as exc:
                raise CompileError(f"cannot read UTF-8 source: {exc}")
            if is_spec_source(source):
                _load_spec(args.source)
                print(f"{args.source}: ok")
                return 0
        module, protections = _load(args.source)
    except CompileError as exc:
        print(exc.format(str(args.source)), file=sys.stderr)
        return 1

    if args.command == "check":
        print(f"{args.source}: ok")
        return 0

    if args.target == "ir-json":
        output = dumps(lower_module(module, protections))
    else:
        output = generate_python(module, protections)
    try:
        args.out.write_text(output)
    except OSError as exc:
        print(f"{args.source}: error: cannot write output: {exc}", file=sys.stderr)
        return 1
    print(f"{args.source}: compiled -> {args.out} ({args.target})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
