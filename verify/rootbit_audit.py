"""sBPF bottleneck auditor for Rootbit-compiled (or any) ELFs.

Uses Crust's static ``cu-report`` decoder to flag instruction patterns that
Crust's native lowerings avoid: multi-instruction 64-bit constants instead
of ``lddw``, wide multiply/divide without a 64-bit product fast path,
stack spill traffic, redundant moves, and ELF size bloat.
"""
from __future__ import annotations

import json
from pathlib import Path

from compiler.sbpf_peep import find_peepholes
from verify.cu_report import (
    CuReportError,
    analyze_elf,
    decode_text,
    diagnose,
    parse_elf,
)

AUDIT_SCHEMA = "crust/rootbit-audit/v1"

# ALU / MOV immediates are signed 32-bit; larger constants need lddw or a
# multi-instruction reconstruction.
_IMM32_MAX = 0x7FFFFFFF

PASSES = [
    {
        "id": "lddw",
        "title": "Emit lddw for 64-bit constants",
        "detail": (
            "sBPF lddw loads a full 64-bit immediate in one instruction "
            "(two slots). Reconstructing the same constant with mov/lsh/or/add "
            "costs extra CU on every execution."
        ),
    },
    {
        "id": "product-fast-path",
        "title": "Keep a 64-bit product fast path before wide mul/div",
        "detail": (
            "When a*b fits in u64, one mul and one div are exact. Fall back to "
            "the 128-bit path only when the high half is nonzero."
        ),
    },
    {
        "id": "register-wide",
        "title": "Keep wide mul/div operands in registers",
        "detail": (
            "Spill/reload traffic around 128-bit helpers dominates short finance "
            "kernels. Crust's draft-AMM lowering keeps vn0 and counted shifts in "
            "registers."
        ),
    },
    {
        "id": "constant-fee",
        "title": "Specialize constant-fee mul/div",
        "detail": (
            "A constant fee such as three per thousand can use one multiply/divide when the "
            "product fits in u64, with the split form as fallback."
        ),
    },
    {
        "id": "reduce-spills",
        "title": "Reduce stack spills in hot blocks",
        "detail": (
            "Each r10 spill or reload is an extra instruction CU. Keep live "
            "scalars in r2-r9 across straight-line arithmetic."
        ),
    },
    {
        "id": "limb-split",
        "title": "Split 32-bit limbs with shifts and masks",
        "detail": (
            "lddw rX, 0x100000000 followed by div/mod/mul by rX is a 32-bit "  # pragma: allowlist secret
            "limb split. Use rsh 32 / lsh 32 / and 0xffffffff instead of "
            "64-bit division or modulo by 2^32."
        ),
    },
]


class RootbitAuditError(ValueError):
    """The audit input cannot be read or is not a usable sBPF ELF."""


def dumps(obj) -> str:
    return json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=True) + "\n"


def audit(
    *,
    elf_path: Path | None = None,
    source_path: Path | None = None,
    compare_path: Path | None = None,
) -> dict:
    if elf_path is None and source_path is None:
        raise RootbitAuditError("audit needs an sBPF ELF, a Rootbit source file, or both")
    report = {
        "schema": AUDIT_SCHEMA,
        "elf": None,
        "source": None,
        "compare": None,
        "findings": [],
        "runtime_cu": {
            "estimated_instruction_savings": 0,
            "unit": "1 CU per avoided executed sBPF instruction; not a LiteSVM receipt",
            "note": "Only compiler lowering or a verified peephole rewrite can change runtime CU.",
        },
        "download_size": {
            "estimated_elf_byte_savings": 0,
            "note": (
                "Static ELF bytes and unused sections affect download/deploy size. "
                "Gzip packaging is a separate transport step and does not change CU."
            ),
        },
        "add_liquidity": None,
        "peepholes": None,
        "passes": PASSES,
        "notes": [
            "Static analysis of shipped sBPF bytes and optional Rootbit source.",
            "Estimated CU savings are instruction-count hints, not a LiteSVM receipt.",
            "Download size and runtime CU are reported separately.",
            "Crust lowerings named in the pass list are the concrete compiler fixes.",
            "Issue 17 reported a post-compile peephole on Rootbit v3.5; this auditor "
            "reports only patterns present in the supplied ELF.",
        ],
    }
    if source_path is not None:
        report["source"] = _audit_source(source_path)
        report["findings"].extend(report["source"]["findings"])
    image = None
    insns = None
    if elf_path is not None:
        image, insns, elf_report = _load_elf(elf_path)
        elf_findings, savings = _audit_insns(image, insns, elf_report)
        report["elf"] = elf_report
        report["findings"].extend(elf_findings)
        report["runtime_cu"]["estimated_instruction_savings"] += savings["cu"]
        report["download_size"]["estimated_elf_byte_savings"] += savings["bytes"]
        report["peepholes"] = {
            "findings": find_peepholes(insns),
        }
        report["peepholes"]["applicable"] = [
            item for item in report["peepholes"]["findings"] if item["apply"]
        ]
        report["add_liquidity"] = profile_add_liquidity(insns, image)
    if compare_path is not None:
        _, _, other = _load_elf(compare_path)
        report["compare"] = {
            "path": str(compare_path),
            "elf_bytes": other["elf_bytes"],
            "sha256": other["sha256"],
            "instruction_count": other["instruction_count"],
            "spills": other["spills"]["count"],
            "delta_bytes": (report["elf"]["elf_bytes"] - other["elf_bytes"])
            if report["elf"] else None,
            "delta_instructions": (
                report["elf"]["instruction_count"] - other["instruction_count"]
            ) if report["elf"] else None,
        }
    report["finding_count"] = len(report["findings"])
    report["severity_counts"] = _severity_counts(report["findings"])
    return report


def format_audit(report: dict) -> str:
    lines = [
        "Crust Rootbit audit",
        f"findings: {report['finding_count']}",
        (
            "estimated runtime CU savings (static): "
            f"{report['runtime_cu']['estimated_instruction_savings']}"
        ),
        (
            "estimated download/ELF byte savings (static): "
            f"{report['download_size']['estimated_elf_byte_savings']}"
        ),
        "gzip packaging is reported separately and does not change runtime CU.",
    ]
    add = report.get("add_liquidity")
    if add:
        lines.append(
            f"Add Liquidity profile: {add['instruction_count']} instructions "
            f"from pc {add.get('entry_pc')}"
        )
        for item in add.get("redundant") or []:
            lines.append(
                f"  redundant pc {item['pc']}: {item['text']} — {item['reason']}"
            )
        if not add.get("redundant"):
            lines.append("  no redundant Add Liquidity instructions proved from this disassembly")
    peep = report.get("peepholes") or {}
    if peep.get("findings"):
        lines.append(
            f"peepholes: {len(peep.get('applicable') or [])} applicable, "
            f"{len(peep['findings'])} total"
        )
    elf = report.get("elf")
    if elf:
        lines.append(
            f"ELF {elf['path']}: {elf['elf_bytes']} bytes, "
            f"{elf['instruction_count']} instructions, "
            f"sha256 {elf['sha256']}"
        )
        cu = elf["cu"]
        lines.append(
            f"static CU min/max: {cu['min']} / {cu['max']} "
            f"({cu['min_kind']} / {cu['max_kind']})"
        )
        lines.append(
            f"spills {elf['spills']['count']}, "
            f"redundant moves {elf['redundant_moves']['count']}, "
            f"lddw {elf['lddw_count']}, "
            f"div/mod {elf['div_mod']['count']}"
        )
    source = report.get("source")
    if source:
        lines.append(f"source {source['path']}: {source['kind']}")
    if report.get("compare"):
        cmp_ = report["compare"]
        lines.append(
            f"compare {cmp_['path']}: delta bytes {cmp_['delta_bytes']}, "
            f"delta instructions {cmp_['delta_instructions']}"
        )
    if not report["findings"]:
        lines.append("no bottleneck findings")
    for item in report["findings"]:
        offset = item.get("offset")
        where = f" @ pc {item['pc']}" if item.get("pc") is not None else ""
        if offset is not None:
            where += f" (file +{offset})"
        save = ""
        if item.get("save_cu") or item.get("save_bytes"):
            save = f"  save ~{item.get('save_cu', 0)} CU / {item.get('save_bytes', 0)} B"
        lines.append(f"- [{item['severity']}] {item['id']}{where}: {item['summary']}{save}")
        if item.get("fix"):
            lines.append(f"    fix: {item['fix']}")
    lines.append("suggested compiler passes:")
    for pas in report["passes"]:
        lines.append(f"  * {pas['title']}: {pas['detail']}")
    return "\n".join(lines) + "\n"


def _load_elf(path: Path):
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise RootbitAuditError(f"cannot read {path}: {exc}") from exc
    try:
        image = parse_elf(data)
        insns = decode_text(
            image["text"], version=image["sbpf_version"], functions=image["functions"]
        )
        report = analyze_elf(data, path=str(path), include_asm=False)
    except CuReportError as exc:
        raise RootbitAuditError(str(exc)) from exc
    diag = diagnose(insns)
    report["lddw_count"] = sum(1 for insn in insns if insn["mnemonic"] == "lddw")
    report["path"] = str(path)
    report["spills"] = diag["spills"]
    report["redundant_moves"] = diag["redundant_moves"]
    report["div_mod"] = diag["div_mod"]
    return image, insns, report


def _audit_insns(image, insns, elf_report):
    findings = []
    savings = {"cu": 0, "bytes": 0}
    findings.extend(_find_split_constants(insns, image, savings))
    findings.extend(_find_limb_splits(insns, savings))
    findings.extend(_find_wide_arith(insns, savings))
    findings.extend(_find_spills(insns, elf_report, savings))
    findings.extend(_find_moves(elf_report, savings))
    findings.extend(_find_elf_bloat(image, elf_report, savings))
    return findings, savings


def _find_split_constants(insns, image, savings):
    findings = []
    i = 0
    while i < len(insns):
        seq = _constant_sequence(insns, i)
        if seq is None:
            i += 1
            continue
        length, value, pc = seq
        if length >= 2 and value > _IMM32_MAX:
            extra = length - 1  # lddw is one instruction
            save_bytes = max(0, length * 8 - 16)
            pc_off = image["text_offset"] + pc * 8
            findings.append({
                "id": "split-constant",
                "severity": "high",
                "pc": pc,
                "offset": pc_off,
                "count": length,
                "value": value,
                "summary": (
                    f"{length}-instruction 64-bit constant {value} "
                    f"instead of one lddw"
                ),
                "save_cu": extra,
                "save_bytes": save_bytes,
                "fix": PASSES[0]["detail"],
            })
            savings["cu"] += extra
            savings["bytes"] += save_bytes
            i += length
            continue
        i += 1
    return findings


def _constant_sequence(insns, start):
    insn = insns[start]
    if insn["mnemonic"] not in ("mov", "mov32"):
        return None
    if insn["form"] != "imm":
        return None
    value = insn["imm64"] & ((1 << 64) - 1)
    dst = insn["dst"]
    length = 1
    j = start + 1
    saw_shift = False
    while j < len(insns):
        cur = insns[j]
        if cur["dst"] != dst:
            break
        if cur["mnemonic"] in ("lsh", "lsh32") and cur["form"] == "imm":
            value = (value << (cur["imm"] & 63)) & ((1 << 64) - 1)
            saw_shift = True
            length += 1
            j += 1
            continue
        if cur["mnemonic"] in ("or", "add", "or32", "add32") and cur["form"] == "imm":
            imm = cur["imm64"] & ((1 << 64) - 1)
            if cur["mnemonic"].startswith("or"):
                value |= imm
            else:
                value = (value + imm) & ((1 << 64) - 1)
            length += 1
            j += 1
            continue
        break
    if not saw_shift:
        return None
    return length, value, insn["pc"]


_LIMB_SPLIT = 0x100000000  # pragma: allowlist secret
_LIMB_OPS = {"div", "mod", "mul", "div32", "mod32", "mul32"}


def _find_limb_splits(insns, savings):
    """Detect lddw rX, 0x100000000 used as a 32-bit limb split divisor."""  # pragma: allowlist secret
    findings = []
    i = 0
    while i < len(insns):
        insn = insns[i]
        if insn["mnemonic"] != "lddw" or (insn.get("imm64") or 0) != _LIMB_SPLIT:
            i += 1
            continue
        reg = insn["dst"]
        uses = []
        j = i + 1
        while j < len(insns):
            cur = insns[j]
            if cur["mnemonic"] in _LIMB_OPS and cur["form"] == "reg" and cur["src"] == reg:
                uses.append({
                    "pc": cur["pc"],
                    "text": cur["text"],
                    "mnemonic": cur["mnemonic"],
                    "dst": cur["dst"],
                })
            written = cur["dst"] if cur["form"] != "store" and cur["class"] not in (
                "jmp", "call", "exit") else None
            if cur["mnemonic"] in ("call", "callx"):
                # Caller-saved r0-r5 may be clobbered; stop if the limb reg is among them.
                if 0 <= reg <= 5:
                    break
            if written == reg:
                break
            if cur["mnemonic"] == "exit":
                break
            j += 1
        if uses:
            findings.append({
                "id": "limb-split-div",
                "severity": "high",
                "pc": insn["pc"],
                "offset": None,
                "register": reg,
                "count": len(uses),
                "uses": uses,
                "use_pcs": [item["pc"] for item in uses],
                "summary": (
                    f"lddw r{reg}, 0x100000000 at pc {insn['pc']} is followed by "  # pragma: allowlist secret
                    f"{len(uses)} div/mod/mul use(s) at pc "
                    + ", ".join(str(item["pc"]) for item in uses)
                    + "; replace with rsh 32 / lsh 32 / and 0xffffffff"
                ),
                "save_cu": len(uses),
                "save_bytes": 0,
                "fix": PASSES[-1]["detail"],
            })
            savings["cu"] += len(uses)
        i += 1
    return findings


def _find_wide_arith(insns, savings):
    findings = []
    mul32 = [insn for insn in insns if insn["mnemonic"] in ("mul32",)]
    mul64 = [insn for insn in insns if insn["mnemonic"] == "mul"]
    rsh32 = [
        insn for insn in insns
        if insn["mnemonic"] == "rsh" and insn["form"] == "imm" and insn["imm"] == 32
    ]
    loops = _back_edges(insns)
    high_zero_checks = _high_half_checks(insns)
    wide = len(mul32) >= 2 or (len(mul64) >= 1 and len(rsh32) >= 1)
    if wide and not high_zero_checks:
        pc = (mul32 or mul64)[0]["pc"]
        save_cu = 4 if loops else 2
        findings.append({
            "id": "wide-arith",
            "severity": "high",
            "pc": pc,
            "offset": None,
            "mul32": len(mul32),
            "mul64": len(mul64),
            "rsh32": len(rsh32),
            "loops": len(loops),
            "summary": (
                "wide multiply/divide sequence without a 64-bit product "
                f"fast path ({len(mul32)} mul32, {len(rsh32)} rsh-32, "
                f"{len(loops)} loop back-edge(s))"
            ),
            "save_cu": save_cu,
            "save_bytes": 0,
            "fix": PASSES[1]["detail"] + " " + PASSES[3]["detail"],
        })
        savings["cu"] += save_cu
    elif loops and any(insn["mnemonic"] in ("div", "mod", "div32", "mod32") for insn in insns):
        pc = loops[0]
        findings.append({
            "id": "div-loop",
            "severity": "medium",
            "pc": pc,
            "offset": None,
            "loops": len(loops),
            "summary": (
                f"division helper contains {len(loops)} loop back-edge(s); "
                "a counted register-resident path is cheaper on short operands"
            ),
            "save_cu": 2,
            "save_bytes": 0,
            "fix": PASSES[2]["detail"],
        })
        savings["cu"] += 2
    return findings


def _high_half_checks(insns):
    hits = []
    for i, insn in enumerate(insns):
        if insn["mnemonic"] not in ("mul", "mul32"):
            continue
        window = insns[i + 1:i + 8]
        if any(
            cur["mnemonic"] in ("jeq", "jne", "jeq32", "jne32")
            and cur["form"] == "imm"
            and cur["imm"] == 0
            for cur in window
        ):
            hits.append(insn["pc"])
    return hits


def _back_edges(insns):
    edges = []
    by_index = {insn["pc"]: i for i, insn in enumerate(insns)}
    for insn in insns:
        if insn["class"] != "jmp" and insn["mnemonic"] != "ja":
            if insn["mnemonic"] != "ja" and not str(insn["mnemonic"]).startswith("j"):
                continue
        if insn["mnemonic"] in ("call", "callx", "exit"):
            continue
        if insn["class"] != "jmp":
            continue
        target = insn["pc"] + insn["off"] + insn["slots"]
        if target <= insn["pc"] and target in by_index:
            edges.append(insn["pc"])
    return edges


def _find_spills(insns, elf_report, savings):
    findings = []
    spills = elf_report["spills"]
    count = spills["count"]
    n = max(1, elf_report["instruction_count"])
    density = count / n
    hot = _hot_spill_sites(insns, spills["sites"], elf_report)
    if count >= 8 or density >= 0.12:
        save_cu = max(1, count // 4)
        findings.append({
            "id": "stack-spills",
            "severity": "high" if density >= 0.2 or count >= 16 else "medium",
            "pc": hot[0]["pc"] if hot else (spills["sites"][0]["pc"] if spills["sites"] else None),
            "offset": None,
            "count": count,
            "loads": spills["loads"],
            "stores": spills["stores"],
            "density": round(density, 4),
            "hot_spots": hot[:8],
            "summary": (
                f"{count} stack spill/reload sites "
                f"({spills['stores']} stores, {spills['loads']} loads, "
                f"density {density:.2%})"
            ),
            "save_cu": save_cu,
            "save_bytes": save_cu * 8,
            "fix": PASSES[4]["detail"] + " " + PASSES[2]["detail"],
        })
        savings["cu"] += save_cu
        savings["bytes"] += save_cu * 8
    elif hot:
        findings.append({
            "id": "hot-spills",
            "severity": "low",
            "pc": hot[0]["pc"],
            "offset": None,
            "count": len(hot),
            "hot_spots": hot[:8],
            "summary": f"{len(hot)} spill/reload site(s) on the longest static path",
            "save_cu": len(hot),
            "save_bytes": 0,
            "fix": PASSES[4]["detail"],
        })
        savings["cu"] += len(hot)
    return findings


def _hot_spill_sites(insns, sites, elf_report):
    path = set(elf_report.get("cu", {}).get("max_path_pcs") or [])
    if not path:
        path = set(elf_report.get("cu", {}).get("min_path_pcs") or [])
    hot = [site for site in sites if site["pc"] in path]
    return hot


def _find_moves(elf_report, savings):
    findings = []
    moves = elf_report["redundant_moves"]
    if moves["count"]:
        findings.append({
            "id": "redundant-moves",
            "severity": "medium" if moves["count"] >= 3 else "low",
            "pc": moves["sites"][0]["pc"],
            "offset": None,
            "count": moves["count"],
            "sites": moves["sites"][:12],
            "summary": f"{moves['count']} redundant register move(s)",
            "save_cu": moves["count"],
            "save_bytes": moves["count"] * 8,
            "fix": "Drop identity mov64 rX, rX and duplicate consecutive copies.",
        })
        savings["cu"] += moves["count"]
        savings["bytes"] += moves["count"] * 8
    return findings


def _find_elf_bloat(image, elf_report, savings):
    findings = []
    sections = image.get("sections") or []
    unused = [
        sec for sec in sections
        if sec["name"] not in (".text", ".rodata", ".shstrtab", "")
        and sec["size"]
    ]
    header_bytes = image["text_offset"]
    padding = max(0, image["elf_bytes"] - image["text_offset"] - image["text_bytes"])
    if image["section_headers"] and (unused or padding >= 16 or header_bytes > 120):
        save_bytes = padding + sum(sec["size"] for sec in unused)
        if image["section_headers"]:
            save_bytes += image["section_headers"] * 64
        findings.append({
            "id": "elf-bloat",
            "severity": "medium" if save_bytes >= 64 else "low",
            "pc": None,
            "offset": 0,
            "section_headers": image["section_headers"],
            "unused_sections": unused,
            "padding_bytes": padding,
            "text_offset": header_bytes,
            "summary": (
                f"ELF carries {image['section_headers']} section header(s), "
                f"{len(unused)} unused named section(s), "
                f"{padding} padding byte(s) past text"
            ),
            "save_cu": 0,
            "save_bytes": save_bytes,
            "fix": (
                "Strip unused sections and emit a compact sBPF image: "
                "one executable PT_LOAD, 120-byte header, aligned text."
            ),
        })
        savings["bytes"] += save_bytes
    elif padding >= 32:
        findings.append({
            "id": "elf-padding",
            "severity": "low",
            "pc": None,
            "offset": image["text_offset"] + image["text_bytes"],
            "padding_bytes": padding,
            "summary": f"{padding} trailing or alignment padding bytes after sBPF text",
            "save_cu": 0,
            "save_bytes": padding,
            "fix": "Trim alignment padding that is not required by the loader.",
        })
        savings["bytes"] += padding
    return findings


def _audit_source(path: Path) -> dict:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise RootbitAuditError(f"cannot read {path}: {exc}") from exc
    findings = []
    lowered = text.lower()
    lines = text.splitlines()

    def add(fid, severity, summary, fix, line=None):
        findings.append({
            "id": fid,
            "severity": severity,
            "pc": None,
            "offset": None,
            "line": line,
            "summary": summary,
            "save_cu": 0,
            "save_bytes": 0,
            "fix": fix,
        })

    if "u128" in lowered:
        add(
            "source-u128",
            "medium",
            "source uses u128 / wide fields; lower through a 64-bit product fast path",
            PASSES[1]["detail"],
        )
    if "muldiv" in lowered:
        add(
            "source-muldiv",
            "low",
            "source uses muldiv; specialize constant factors and keep the 64-bit fast path",
            PASSES[3]["detail"] + " " + PASSES[1]["detail"],
        )
    for i, line in enumerate(lines, start=1):
        stripped = line.split("//", 1)[0]
        for token in stripped.replace("(", " ").replace(")", " ").replace(",", " ").split():
            if token.isdigit() and int(token) > _IMM32_MAX:
                add(
                    "source-wide-literal",
                    "low",
                    f"literal {token} does not fit in a signed 32-bit immediate",
                    PASSES[0]["detail"],
                    i,
                )
                break
        if stripped.strip().startswith("for "):
            add(
                "source-unrolled-loop",
                "low",
                "bounded for-loops unroll; each copy repeats spill and constant traffic",
                "Unroll only after constant folding, and keep accumulators in registers.",
                i,
            )
    kind = "json-ir" if path.suffix.lower() == ".json" or text.lstrip().startswith("{") else "rootbit"
    return {
        "path": str(path),
        "kind": kind,
        "bytes": len(text.encode("utf-8")),
        "findings": findings,
    }


def profile_add_liquidity(insns, image) -> dict:
    """Disassemble the Add Liquidity body and list only proved redundant work."""
    entry = _add_liquidity_entry(insns)
    body = _reachable_from(insns, entry) if entry is not None else []
    body_set = set(body)
    redundant = []
    live = {}
    targets = set()
    by_pc = {insn["pc"]: insn for insn in insns}
    for insn in insns:
        if insn["class"] == "jmp" or insn["mnemonic"] == "ja":
            targets.add(insn["pc"] + 1 + insn["off"])
    for pc in body:
        insn = by_pc[pc]
        if insn["form"] == "load" and insn["src"] == 1:
            key = (insn["off"], insn["opcode"])
            holder = live.get(key)
            if holder is not None and pc not in targets:
                redundant.append({
                    "pc": pc,
                    "text": insn["text"],
                    "reason": (
                        f"input word at [r1{insn['off']:+d}] is still live in r{holder}"
                    ),
                    "holder": holder,
                })
            live[key] = insn["dst"]
        if insn["form"] != "store":
            live = {k: v for k, v in live.items() if v != insn["dst"]}
            if insn["form"] == "load" and insn["src"] == 1:
                live[(insn["off"], insn["opcode"])] = insn["dst"]
        if insn["mnemonic"] == "mov" and insn["form"] == "reg" and insn["dst"] == insn["src"]:
            redundant.append({
                "pc": pc, "text": insn["text"],
                "reason": "identity register move",
            })
        if insn["mnemonic"] in ("call", "callx") or pc in targets:
            live = {}
    # Consecutive copy-back inside the body, only when the restore is not a join.
    ordered = [by_pc[pc] for pc in body]
    for a, b in zip(ordered, ordered[1:]):
        if (a["mnemonic"] == b["mnemonic"] == "mov" and a["form"] == b["form"] == "reg"
                and a["dst"] == b["src"] and a["src"] == b["dst"] and a["dst"] != a["src"]):
            redundant.append({
                "pc": b["pc"],
                "text": b["text"],
                "reason": (
                    f"copy-back of {a['text']}"
                    + ("; held as a jump target" if b["pc"] in targets else "")
                ),
                "held": b["pc"] in targets,
            })
    proved = [item for item in redundant if not item.get("held")]
    return {
        "workload": "Add Liquidity",
        "opcode": 5,
        "entry_pc": entry,
        "instruction_count": len(body),
        "pcs": body,
        "asm": [f"{pc:4d}  {by_pc[pc]['text']}" for pc in body],
        "redundant": proved,
        "held": [item for item in redundant if item.get("held")],
        "text_offset": image.get("text_offset"),
        "note": (
            "Only instructions whose redundancy is visible in this disassembly "
            "are listed. Absence of a finding is not a claim that the lowering is optimal."
        ),
    }


def _add_liquidity_entry(insns):
    by_pc = {insn["pc"]: insn for insn in insns}
    for insn in insns:
        if insn["mnemonic"] in ("jeq", "jne") and insn["form"] == "imm" and insn["imm"] == 5:
            if insn["mnemonic"] == "jeq":
                return insn["pc"] + 1 + insn["off"]
            return insn["pc"] + insn["slots"]
    # Rootbit range-style dispatch: jgt opcode, 5 then jle opcode, 4; fallthrough is 5.
    for i, insn in enumerate(insns[:-1]):
        nxt = insns[i + 1]
        if (insn["mnemonic"] == "jgt" and insn["form"] == "imm" and insn["imm"] == 5
                and nxt["mnemonic"] == "jle" and nxt["form"] == "imm" and nxt["imm"] == 4
                and insn["dst"] == nxt["dst"]):
            return nxt["pc"] + nxt["slots"]
    return None


def _reachable_from(insns, start):
    by_pc = {insn["pc"]: insn for insn in insns}
    if start not in by_pc:
        return []
    nslots = insns[-1]["pc"] + insns[-1]["slots"]
    seen = []
    stack = [start]
    visited = set()
    while stack:
        pc = stack.pop()
        if pc in visited or pc not in by_pc:
            continue
        visited.add(pc)
        seen.append(pc)
        insn = by_pc[pc]
        if insn["mnemonic"] == "exit":
            continue
        nxt = pc + insn["slots"]
        if insn["mnemonic"] == "ja":
            stack.append(pc + 1 + insn["off"])
            continue
        if insn["class"] == "jmp":
            stack.append(nxt)
            stack.append(pc + 1 + insn["off"])
            continue
        if insn["mnemonic"] == "call" and insn.get("call_kind") == "internal":
            # Stay in the caller body; helpers are profiled separately.
            stack.append(nxt)
            continue
        if nxt <= nslots:
            stack.append(nxt)
    return sorted(seen)


def _severity_counts(findings):
    counts = {"high": 0, "medium": 0, "low": 0}
    for item in findings:
        counts[item["severity"]] = counts.get(item["severity"], 0) + 1
    return counts
