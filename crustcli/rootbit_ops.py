"""CLI handlers for the Rootbit × Crust bridge."""
from __future__ import annotations

import json
import sys
from pathlib import Path

from compiler.rootbit_bridge import (
    RootbitBridgeError,
    compile_rootbit,
    dumps as compile_dumps,
)
from compiler.rootbit_pack import (
    MAX_ELF,
    MAX_GZIP,
    RootbitPackError,
    dumps as pack_dumps,
    pack_artifact,
    read_bounded,
    unpack_verified,
)
from compiler.rootbit_parse import RootbitParseError
from compiler.sbpf_peep import PeepError, analyze_peepholes, optimize_elf
from native.rootbit_compare import compare_elfs, dumps as compare_dumps
from verify.rootbit_audit import RootbitAuditError, audit, dumps as audit_dumps, format_audit


def _refuse_existing(*paths: Path) -> None:
    resolved = [path.resolve() for path in paths if path is not None]
    if len(set(resolved)) != len(resolved):
        raise FileExistsError("output paths must be distinct")
    for path in paths:
        if path is not None and (path.exists() or path.is_symlink()):
            raise FileExistsError(f"refusing to overwrite {path}")


def cmd_rootbit_compile(args) -> int:
    out_dir = args.out_dir
    try:
        if out_dir is not None:
            out_dir.mkdir(parents=True, exist_ok=True)
            elf_path = args.out or (out_dir / (args.source.stem + ".so"))
            crust_path = args.crust_out or (out_dir / (args.source.stem + ".crust"))
            receipt_path = args.receipt or (out_dir / (args.source.stem + ".receipt.json"))
        else:
            if args.out is None:
                print("crust rootbit-compile: --out or --out-dir is required", file=sys.stderr)
                return 2
            elf_path = args.out
            crust_path = args.crust_out
            receipt_path = args.receipt
        _refuse_existing(elf_path, crust_path, receipt_path)
        result = compile_rootbit(
            args.source,
            kernel=args.kernel,
            fixtures=args.fixtures,
            baseline=args.baseline,
        )
    except FileNotFoundError as exc:
        print(f"crust rootbit-compile: {exc}", file=sys.stderr)
        return 3
    except FileExistsError as exc:
        print(f"crust rootbit-compile: {exc}", file=sys.stderr)
        return 2
    except RootbitParseError as exc:
        print(exc.format(str(args.source)), file=sys.stderr)
        return 2
    except RootbitBridgeError as exc:
        print(exc.format(str(args.source)), file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"crust rootbit-compile: {exc}", file=sys.stderr)
        return 3
    try:
        elf_path.write_bytes(result["elf"])
        if crust_path is not None:
            crust_path.write_text(result["crust_source"], encoding="utf-8")
        receipt = dict(result["receipt"])
        receipt["elf_path"] = str(elf_path)
        if crust_path is not None:
            receipt["crust_path"] = str(crust_path)
        text = compile_dumps(receipt)
        if receipt_path is not None:
            receipt_path.write_text(text, encoding="utf-8")
    except OSError as exc:
        print(f"crust rootbit-compile: {exc}", file=sys.stderr)
        return 3
    if args.json:
        sys.stdout.write(text)
    else:
        print(
            f"{elf_path}: {receipt['elf_bytes']} bytes "
            f"({receipt['target']}, kernel {receipt['kernel']})"
        )
        if crust_path is not None:
            print(f"{crust_path}: checked Crust source")
        print(f"sha256 {receipt['sha256']}")
        if receipt.get("litesvm") and receipt["litesvm"].get("cu"):
            cu = receipt["litesvm"]["cu"]
            print(f"LiteSVM mean CU {cu['mean']} over {receipt['litesvm']['cases']} cases")
        elif args.fixtures:
            print("LiteSVM CU was not measured")
        print("Download size and runtime CU are reported separately.")
    return 0


def cmd_rootbit_audit(args) -> int:
    elf = args.elf
    source = args.source
    if elf is None and source is None:
        print("crust rootbit-audit: pass an ELF and/or --source", file=sys.stderr)
        return 2
    try:
        report = audit(elf_path=elf, source_path=source, compare_path=args.compare)
    except RootbitAuditError as exc:
        message = str(exc)
        print(f"crust rootbit-audit: {message}", file=sys.stderr)
        return 3 if message.startswith("cannot read") else 2
    if args.json:
        sys.stdout.write(audit_dumps(report))
    else:
        sys.stdout.write(format_audit(report))
    return 0


def cmd_rootbit_compare(args) -> int:
    try:
        before = args.before.read_bytes()
        after = args.after.read_bytes()
        report = compare_elfs(
            before, after,
            profile=args.profile,
            seed=args.seed,
            generated=args.generated,
        )
    except OSError as exc:
        print(f"crust rootbit-compare: {exc}", file=sys.stderr)
        return 3
    except ImportError:
        print("crust rootbit-compare: Solders 0.29.0 is required", file=sys.stderr)
        return 3
    except (ValueError, RuntimeError) as exc:
        print(f"crust rootbit-compare: {exc}", file=sys.stderr)
        return 2
    text = compare_dumps(report)
    if args.out is not None:
        try:
            _refuse_existing(args.out)
            args.out.write_text(text, encoding="utf-8")
        except (OSError, FileExistsError) as exc:
            print(f"crust rootbit-compare: {exc}", file=sys.stderr)
            return 2
    if args.json or args.out is None:
        sys.stdout.write(text)
    else:
        before_cu = report["before"]["summary"]["all"]["mean_cu"]
        after_cu = report["after"]["summary"]["all"]["mean_cu"]
        print(
            f"{args.profile}: {report['case_count']} frozen cases, "
            f"0 mismatches, mean CU {before_cu:.3f} -> {after_cu:.3f}"
        )
        print(
            f"ELF bytes {report['before']['elf_bytes']} -> {report['after']['elf_bytes']} "
            "(download/deploy size; not a CU claim)"
        )
    return 0


def cmd_rootbit_peep(args) -> int:
    try:
        data = args.elf.read_bytes()
    except OSError as exc:
        print(f"crust rootbit-peep: cannot read {args.elf}: {exc}", file=sys.stderr)
        return 3
    try:
        if args.report_only:
            report = analyze_peepholes(data)
            sys.stdout.write(json.dumps(report, indent=2, sort_keys=True) + "\n")
            return 0
        new_elf, report = optimize_elf(data)
    except PeepError as exc:
        print(f"crust rootbit-peep: {exc}", file=sys.stderr)
        return 2
    if args.out is not None:
        try:
            _refuse_existing(args.out)
            args.out.write_bytes(new_elf)
        except (OSError, FileExistsError) as exc:
            print(f"crust rootbit-peep: {exc}", file=sys.stderr)
            return 2
    if args.verify:
        try:
            verified = compare_elfs(
                data, new_elf,
                profile=args.profile,
                seed=args.seed,
                generated=args.generated,
            )
        except ImportError:
            print("crust rootbit-peep: --verify needs Solders 0.29.0", file=sys.stderr)
            return 3
        except (ValueError, RuntimeError) as exc:
            print(f"crust rootbit-peep: verification failed: {exc}", file=sys.stderr)
            return 2
        report["runtime_cu_measured"] = True
        report["verification"] = {
            "profile": verified["profile"],
            "case_count": verified["case_count"],
            "output_mismatches": verified["output_mismatches"],
            "before_mean_cu": verified["before"]["summary"]["all"]["mean_cu"],
            "after_mean_cu": verified["after"]["summary"]["all"]["mean_cu"],
            "paired_counts": verified["paired_counts"],
        }
    text = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.json or args.out is None:
        sys.stdout.write(text)
    else:
        print(
            f"{args.out}: {report['after']['elf_bytes']} bytes, "
            f"removed {report['removed_instructions']} instruction(s)"
        )
        print("Proofs and independent verifiers must be rechecked on the new bytes.")
        if report.get("verification"):
            ver = report["verification"]
            print(
                f"LiteSVM {ver['case_count']} cases, mismatches {ver['output_mismatches']}, "
                f"mean CU {ver['before_mean_cu']:.3f} -> {ver['after_mean_cu']:.3f}"
            )
    return 0


def cmd_rootbit_pack(args) -> int:
    try:
        raw = read_bounded(args.elf, MAX_ELF)
        packed, receipt = pack_artifact(raw)
        _refuse_existing(args.out, args.receipt)
        args.out.write_bytes(packed)
        if args.receipt is not None:
            args.receipt.write_text(pack_dumps(receipt), encoding="utf-8")
    except OSError as exc:
        print(f"crust rootbit-pack: {exc}", file=sys.stderr)
        return 3
    except (RootbitPackError, FileExistsError) as exc:
        print(f"crust rootbit-pack: {exc}", file=sys.stderr)
        return 2
    if args.json:
        sys.stdout.write(pack_dumps(receipt))
    else:
        print(
            f"{args.out}: gzip {receipt['transport_gzip']['bytes']} bytes "
            f"from raw ELF {receipt['raw_elf']['bytes']} bytes"
        )
        print("Restore the raw ELF before execution. Runtime CU is unchanged.")
    return 0


def cmd_rootbit_unpack(args) -> int:
    try:
        packed = read_bounded(args.gzip, MAX_GZIP)
        raw = unpack_verified(packed, args.expected_raw_sha256)
        _refuse_existing(args.out)
        args.out.write_bytes(raw)
    except OSError as exc:
        print(f"crust rootbit-unpack: {exc}", file=sys.stderr)
        return 3
    except (RootbitPackError, FileExistsError) as exc:
        print(f"crust rootbit-unpack: {exc}", file=sys.stderr)
        return 2
    print(f"{args.out}: restored {len(raw)} raw ELF bytes")
    return 0
