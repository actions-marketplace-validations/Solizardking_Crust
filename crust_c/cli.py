"""CLI entry points for check-c, prove-c, and verify-c."""

import json
import sys
from pathlib import Path

from .canon import canonical_bytes
from .errors import CError
from .frontend import lower_text, read_source, static_obligations
from . import profiles
from .lean_emit import match_quote
from .prove import prove_file
from .replay import ReplayError
from .spec import SpecError, load_spec
from .verify import check_receipt, exit_code, load_receipt, messages


def _read_c(path: Path):
    """(source text, None), or (None, exit code) after printing the error."""
    try:
        return read_source(path), None
    except CError as exc:
        print(f"crust: {exc.format(str(path))}", file=sys.stderr)
        # Missing files are unverifiable; malformed UTF-8 is invalid.
        if "cannot read" in exc.message:
            return None, 3
        return None, 2


def cmd_check_c(args) -> int:
    text, code = _read_c(args.source)
    if text is None:
        return code
    try:
        ir = lower_text(text)
    except CError as exc:
        print(exc.format(str(args.source)), file=sys.stderr)
        return 2
    report = {
        "schema": ir["schema"],
        "source_sha256": ir["source_sha256"],
        "ir_sha256": ir["ir_sha256"],
        "functions": [fn["name"] for fn in ir["functions"]],
        "static_ub_sites": static_obligations(ir),
        "ir": ir,
    }
    if args.spec is not None:
        try:
            spec = load_spec(args.spec)
        except SpecError as exc:
            print(f"crust: {exc}", file=sys.stderr)
            return 2
        pattern = match_quote(ir, spec["function"])
        report["spec_function"] = spec["function"]
        report["quote_pattern"] = None if pattern is None else pattern["form"]
        profile = profiles.match(ir, spec)
        report["proof_profile"] = None if profile is None else profile["name"]
        report["spec_obligations"] = profiles.obligation_names(profile)
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print(f"{args.source}: {ir['schema']}")
        print(f"  source_sha256 {ir['source_sha256']}")
        print(f"  ir_sha256 {ir['ir_sha256']}")
        for fn in ir["functions"]:
            params = ", ".join(f"{p['type']} {p['name']}" for p in fn["params"])
            print(f"  function {fn['return_type']} {fn['name']}({params})")
        sites = report["static_ub_sites"]
        print(f"  static UB sites: {len(sites)}")
        for site in sites:
            print(f"    line {site['line']}: {site['kind']} ({site['op']})")
        if args.spec is not None:
            if report["proof_profile"] is None:
                print("  status: outside every proof profile; prove-c will refuse it")
            else:
                print(f"  proof profile: {report['proof_profile']}")
                print(f"  spec obligations: {', '.join(report['spec_obligations'])}")
                print("  status: pending (run prove-c to discharge)")
    return 0


def cmd_prove_c(args) -> int:
    text, code = _read_c(args.source)
    if text is None:
        return code
    try:
        result = prove_file(args.source, args.spec)
    except CError as exc:
        print(f"crust: {exc}", file=sys.stderr)
        return 2
    except (SpecError, ReplayError) as exc:
        print(f"crust: {exc}", file=sys.stderr)
        return 3
    receipt = result["receipt"]
    if args.out is not None:
        args.out.write_bytes(canonical_bytes(receipt) + b"\n")
    if args.obligations_out is not None:
        args.obligations_out.write_bytes(canonical_bytes(result["manifest"]) + b"\n")
    for item in receipt["obligations"]:
        print(f"{item['verdict'].upper()}: {item['name']} "
              f"(theorem {item['theorem']}, axioms {item['axioms']})")
        if item["witness"]:
            w = item["witness"]
            print(f"  witness {w['inputs']}")
            print(f"  c_output {w['c_output']} spec_output {w['spec_output']} "
                  f"ubsan_exit {w['ubsan_exit_code']}")
    summary = receipt["summary"]
    if summary["verified"]:
        print(f"VERIFIED: {summary['proved']}/{summary['total']} "
              "(c11 subset model; not machine code)")
        return 0
    print(f"NOT VERIFIED: {summary['refuted']} refuted, "
          f"{summary['proved']} proved")
    return 3


def cmd_verify_c(args) -> int:
    try:
        receipt = load_receipt(args.receipt)
    except CError as exc:
        print(f"crust: {exc}", file=sys.stderr)
        return 2
    report = check_receipt(receipt)
    if getattr(args, "json", False):
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print("\n".join(messages(report)))
    return exit_code(report)
