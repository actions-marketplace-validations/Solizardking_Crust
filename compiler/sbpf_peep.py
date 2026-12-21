"""Conservative post-compile sBPF peephole optimizer.

Only rewrites instruction patterns that are locally proved redundant:
identity moves, ALU identities, ``lddw`` of a signed 32-bit immediate,
jumps whose both edges fall through, and same-register store/reload pairs
that are not join points. Every applied change is listed with the original
PC and text. Callers must re-verify the rewritten ELF; this module does
not claim semantic equivalence by itself.
"""
from __future__ import annotations

import hashlib
import struct
from pathlib import Path

from compiler.sbpf_finance_wide import elf as compact_elf
from verify.cu_report import CuReportError, decode_text, parse_elf

PEEP_SCHEMA = "crust/sbpf-peep/v1"
LDDW = 0x18
JA = 0x05
MOV64_IMM = 0xB7
SIGNED32_MIN = -(1 << 31)
SIGNED32_MAX = (1 << 31) - 1

# ALU identities: (mnemonic, imm) pairs that leave the destination unchanged.
ALU_IDENTITY = {
    ("add", 0), ("sub", 0), ("or", 0), ("xor", 0), ("lsh", 0), ("rsh", 0),
    ("arsh", 0), ("mul", 1), ("div", 1),
    ("add32", 0), ("sub32", 0), ("or32", 0), ("xor32", 0), ("lsh32", 0),
    ("rsh32", 0), ("mul32", 1), ("div32", 1),
}

UPSTREAM = {
    "identity-mov": (
        "Do not emit mov64 rX, rX. If a later join needs a copy, emit it once "
        "on the path that actually changes the register."
    ),
    "alu-identity": (
        "Fold add/sub/or/xor/shift by 0 and mul/div by 1 in the emitter."
    ),
    "lddw-to-mov": (
        "Use mov/mov32 when the constant fits in a signed 32-bit immediate; "
        "reserve lddw for true 64-bit values."
    ),
    "split-constant": (
        "Replace mov/lsh/or reconstructions of a 64-bit constant with one lddw."
    ),
    "fallthrough-jump": (
        "Drop jumps whose taken and fallthrough edges are the next instruction."
    ),
    "store-reload-same": (
        "After stxdw [mem], rS, keep rS live and skip an immediate ldxdw rS, [mem]."
    ),
    "copy-back": (
        "After mov rD, rS, do not emit mov rS, rD unless a join path needs the restore."
    ),
    "dead-reload": (
        "If a loaded input word is still live in a register, reuse that register "
        "instead of reloading from the ABI pointer."
    ),
}


class PeepError(ValueError):
    """The ELF cannot be rewritten safely."""


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def analyze_peepholes(data: bytes) -> dict:
    image, insns = _decode(data)
    findings = find_peepholes(insns)
    return {
        "schema": PEEP_SCHEMA,
        "elf_bytes": len(data),
        "sha256": sha256_bytes(data),
        "instruction_count": len(insns),
        "findings": findings,
        "applicable": [item for item in findings if item["apply"]],
        "held": [item for item in findings if not item["apply"]],
        "notes": [
            "Findings come from the decoded instruction stream.",
            "apply=true patterns are locally safe; still re-verify the rewritten ELF.",
            "Held findings need a join-aware rewrite or an upstream compiler change.",
        ],
    }


def optimize_elf(data: bytes) -> tuple[bytes, dict]:
    image, insns = _decode(data)
    original = [_clone(insn) for insn in insns]
    applied = []
    changed = True
    while changed:
        changed = False
        findings = find_peepholes(insns)
        drop = set()
        replace = {}
        for item in findings:
            if not item["apply"]:
                continue
            if item["action"] == "delete":
                drop.add(item["pc"])
            elif item["action"] == "replace-mov":
                replace[item["pc"]] = item["replace_imm"]
        if not drop and not replace:
            break
        insns, step = _apply(insns, drop, replace)
        applied.extend(step)
        changed = True
    new_text = encode_insns(insns)
    if image["text_offset"] != 120 or image["section_headers"]:
        # Rebuild compact images only; other layouts stay report-only.
        if applied:
            raise PeepError(
                "peephole rewrite currently emits compact 120-byte sBPF images only"
            )
        new_elf = data
    else:
        new_elf = compact_elf(new_text)
    report = {
        "schema": PEEP_SCHEMA,
        "before": {
            "elf_bytes": len(data),
            "sha256": sha256_bytes(data),
            "instruction_count": len(original),
        },
        "after": {
            "elf_bytes": len(new_elf),
            "sha256": sha256_bytes(new_elf),
            "instruction_count": len(insns),
        },
        "removed_instructions": len(original) - len(insns),
        "delta_bytes": len(new_elf) - len(data),
        "applied": applied,
        "held": [item for item in find_peepholes(original) if not item["apply"]],
        "runtime_cu_measured": False,
        "proof_recheck_required": True,
        "notes": [
            "This rewrite changes executable sBPF bytes; it is not gzip packaging.",
            "Runtime CU changes only if LiteSVM measures a difference after the rewrite.",
            "Formal proofs and independent verifiers must be rechecked on the new bytes.",
            "Fold each applied pattern into the upstream emitter so the compiler, "
            "not a post-pass, owns the sequence.",
        ],
    }
    return new_elf, report


def find_peepholes(insns: list[dict]) -> list[dict]:
    targets = _jump_targets(insns)
    findings = []
    findings.extend(_identity_moves(insns))
    findings.extend(_alu_identities(insns))
    findings.extend(_lddw_to_mov(insns))
    findings.extend(_split_constants(insns))
    findings.extend(_fallthrough_jumps(insns))
    findings.extend(_store_reload_same(insns, targets))
    findings.extend(_copy_back(insns, targets))
    findings.extend(_dead_reloads(insns, targets))
    findings.sort(key=lambda item: (item["pc"], item["id"]))
    return findings


def encode_insns(insns: list[dict]) -> bytes:
    out = bytearray()
    for insn in insns:
        opcode = insn["opcode"]
        dst, src = insn["dst"], insn["src"]
        regs = (dst & 0x0F) | ((src & 0x0F) << 4)
        if insn["mnemonic"] == "lddw":
            imm64 = insn["imm64"] & ((1 << 64) - 1)
            lo = _signed32(imm64 & 0xFFFFFFFF)
            hi = _signed32(imm64 >> 32)
            out += struct.pack("<BBhi", LDDW, regs, 0, lo)
            out += struct.pack("<BBhi", 0, 0, 0, hi)
            continue
        out += struct.pack("<BBhi", opcode, regs, insn["off"], insn["imm"])
    return bytes(out)


def _decode(data: bytes):
    try:
        image = parse_elf(data)
        insns = decode_text(
            image["text"], version=image["sbpf_version"], functions=image["functions"]
        )
    except CuReportError as exc:
        raise PeepError(str(exc)) from exc
    return image, insns


def _clone(insn: dict) -> dict:
    return dict(insn)


def _signed32(value: int) -> int:
    value &= 0xFFFFFFFF
    return value - (1 << 32) if value >= (1 << 31) else value


def _jump_targets(insns: list[dict]) -> set[int]:
    targets = set()
    by_pc = {insn["pc"] for insn in insns}
    for insn in insns:
        if insn["class"] == "jmp" or insn["mnemonic"] == "ja":
            targets.add(insn["pc"] + 1 + insn["off"])
        if insn["mnemonic"] == "call" and insn.get("call_kind") == "internal":
            target = insn.get("call_target")
            if target is not None:
                targets.add(target)
            else:
                targets.add(insn["pc"] + 1 + insn["imm"])
    return {pc for pc in targets if pc in by_pc or True}


def _finding(insn, fid, summary, apply, action, **extra):
    item = {
        "id": fid,
        "pc": insn["pc"],
        "text": insn["text"],
        "summary": summary,
        "apply": apply,
        "action": action,
        "upstream": UPSTREAM[fid],
        "proof_recheck_required": True,
    }
    item.update(extra)
    return item


def _identity_moves(insns):
    out = []
    for insn in insns:
        if insn["mnemonic"] == "mov" and insn["form"] == "reg" and insn["dst"] == insn["src"]:
            out.append(_finding(
                insn, "identity-mov",
                f"identity move {insn['text']} does not change r{insn['dst']}",
                True, "delete",
            ))
    return out


def _alu_identities(insns):
    out = []
    for insn in insns:
        if insn["form"] != "imm":
            continue
        if (insn["mnemonic"], insn["imm"]) in ALU_IDENTITY:
            out.append(_finding(
                insn, "alu-identity",
                f"{insn['text']} leaves r{insn['dst']} unchanged",
                True, "delete",
            ))
    return out


def _lddw_to_mov(insns):
    out = []
    for insn in insns:
        if insn["mnemonic"] != "lddw":
            continue
        value = insn["imm64"]
        signed = value - (1 << 64) if value >= (1 << 63) else value
        if SIGNED32_MIN <= signed <= SIGNED32_MAX:
            out.append(_finding(
                insn, "lddw-to-mov",
                f"lddw r{insn['dst']}, {value} fits in a signed 32-bit mov",
                True, "replace-mov", replace_imm=signed,
            ))
    return out


def _split_constants(insns):
    out = []
    i = 0
    while i < len(insns):
        insn = insns[i]
        if insn["mnemonic"] not in ("mov", "mov32") or insn["form"] != "imm":
            i += 1
            continue
        dst = insn["dst"]
        value = insn["imm64"] & ((1 << 64) - 1)
        n = 1
        saw_shift = False
        j = i + 1
        while j < len(insns) and insns[j]["dst"] == dst:
            cur = insns[j]
            if cur["mnemonic"] in ("lsh", "lsh32") and cur["form"] == "imm":
                value = (value << (cur["imm"] & 63)) & ((1 << 64) - 1)
                saw_shift = True
                n += 1
                j += 1
                continue
            if cur["mnemonic"] in ("or", "add", "or32", "add32") and cur["form"] == "imm":
                imm = cur["imm64"] & ((1 << 64) - 1)
                if cur["mnemonic"].startswith("or"):
                    value |= imm
                else:
                    value = (value + imm) & ((1 << 64) - 1)
                n += 1
                j += 1
                continue
            break
        if saw_shift and n >= 2 and value > 0x7FFFFFFF:
            out.append(_finding(
                insn, "split-constant",
                f"{n}-instruction reconstruction of {value} can be one lddw",
                False, "report", count=n, value=value,
            ))
            i = j
            continue
        i += 1
    return out


def _fallthrough_jumps(insns):
    out = []
    for insn in insns:
        if insn["mnemonic"] in ("call", "callx", "exit"):
            continue
        if insn["class"] != "jmp" and insn["mnemonic"] != "ja":
            continue
        target = insn["pc"] + 1 + insn["off"]
        fall = insn["pc"] + insn["slots"]
        if insn["mnemonic"] == "ja" and target == fall:
            out.append(_finding(
                insn, "fallthrough-jump",
                f"{insn['text']} jumps to the next instruction",
                True, "delete",
            ))
        elif insn["class"] == "jmp" and insn["off"] == 0:
            out.append(_finding(
                insn, "fallthrough-jump",
                f"{insn['text']} has offset 0, so both edges fall through",
                True, "delete",
            ))
    return out


def _store_reload_same(insns, targets):
    out = []
    for i, insn in enumerate(insns[:-1]):
        nxt = insns[i + 1]
        if insn["form"] != "store" or nxt["form"] != "load":
            continue
        if insn["dst"] != nxt["src"] or insn["off"] != nxt["off"]:
            continue
        same = insn["src"] == nxt["dst"]
        join = nxt["pc"] in targets
        apply = same and not join
        out.append(_finding(
            nxt, "store-reload-same",
            (
                f"{nxt['text']} reloads the value just stored by {insn['text']}"
                + ("" if same else f"; replace with mov r{nxt['dst']}, r{insn['src']} "
                   "only if that register stays live")
                + ("; held because the reload is a jump target" if join else "")
            ),
            apply, "delete" if apply else "report",
            store_pc=insn["pc"], store_text=insn["text"],
        ))
    return out


def _copy_back(insns, targets):
    out = []
    for i, insn in enumerate(insns[:-1]):
        nxt = insns[i + 1]
        if not (insn["mnemonic"] == nxt["mnemonic"] == "mov"
                and insn["form"] == nxt["form"] == "reg"
                and insn["dst"] == nxt["src"] and insn["src"] == nxt["dst"]
                and insn["dst"] != insn["src"]):
            continue
        join = nxt["pc"] in targets
        out.append(_finding(
            nxt, "copy-back",
            (
                f"{nxt['text']} copies back {insn['text']}"
                + ("; held because a jump lands on the restore" if join
                   else "; the restore is redundant on this straight-line path")
            ),
            not join, "delete" if not join else "report",
            first_pc=insn["pc"], first_text=insn["text"],
        ))
    return out


def _dead_reloads(insns, targets):
    """Flag a reload of an ABI word that is still live in some register."""
    out = []
    live = {}  # (src, off, opcode) -> dst
    block_barrier = True
    for insn in insns:
        if insn["pc"] in targets or block_barrier:
            live = {}
            block_barrier = False
        if insn["form"] == "load" and insn["src"] == 1:
            key = (insn["src"], insn["off"], insn["opcode"])
            holder = live.get(key)
            if holder is not None and holder != insn["dst"]:
                join = insn["pc"] in targets
                out.append(_finding(
                    insn, "dead-reload",
                    (
                        f"{insn['text']} reloads a word already held in r{holder}"
                        + ("; held at a join" if join else "")
                    ),
                    False, "report", holder=holder,
                ))
            live[key] = insn["dst"]
        reads_writes_dst = insn["dst"]
        # Invalidate holders whose register is overwritten.
        if insn["form"] != "store":
            live = {k: v for k, v in live.items() if v != reads_writes_dst}
            if insn["form"] == "load" and insn["src"] == 1:
                live[(insn["src"], insn["off"], insn["opcode"])] = insn["dst"]
        if insn["class"] in ("jmp", "call", "exit") or insn["mnemonic"] in (
            "ja", "exit", "call", "callx",
        ):
            block_barrier = True
            live = {}
    return out


def _apply(insns, drop, replace):
    applied = []
    surv_by_old = []
    for insn in insns:
        if insn["pc"] in drop:
            applied.append({"pc": insn["pc"], "text": insn["text"], "action": "delete"})
            continue
        new_insn = _clone(insn)
        if insn["pc"] in replace:
            imm = replace[insn["pc"]]
            new_insn.update({
                "opcode": MOV64_IMM,
                "mnemonic": "mov",
                "class": "alu",
                "form": "imm",
                "src": 0,
                "off": 0,
                "imm": imm,
                "imm64": imm if imm >= 0 else imm + (1 << 64),
                "slots": 1,
                "text": f"mov r{insn['dst']}, {imm}",
            })
            applied.append({
                "pc": insn["pc"],
                "text": insn["text"],
                "action": "replace-mov",
                "after": new_insn["text"],
            })
        surv_by_old.append((insn["pc"], insn, new_insn))

    old_pc_to_new = {}
    new_slot = 0
    for old_pc, old_insn, new_insn in surv_by_old:
        old_pc_to_new[old_pc] = new_slot
        if new_insn["slots"] == 2:
            old_pc_to_new[old_pc + 1] = new_slot + 1
        new_slot += new_insn["slots"]
    end_slot = new_slot

    def map_target(old_target):
        if old_target in old_pc_to_new:
            return old_pc_to_new[old_target]
        later = [pc for pc in old_pc_to_new if pc >= old_target]
        if later:
            return old_pc_to_new[min(later)]
        return end_slot

    rewritten = []
    for old_pc, old_insn, insn in surv_by_old:
        new_insn = _clone(insn)
        new_pc = old_pc_to_new[old_pc]
        new_insn["pc"] = new_pc
        if new_insn["class"] == "jmp" or new_insn["mnemonic"] == "ja":
            old_target = old_pc + 1 + old_insn["off"]
            new_target = map_target(old_target)
            new_off = new_target - (new_pc + 1)
            if not -32768 <= new_off <= 32767:
                raise PeepError(f"rewritten jump at old pc {old_pc} exceeds 16-bit offset")
            new_insn["off"] = new_off
        if new_insn["mnemonic"] == "call" and new_insn.get("call_kind") == "internal":
            old_target = old_insn.get("call_target")
            if old_target is None:
                old_target = old_pc + 1 + old_insn["imm"]
            new_target = map_target(old_target)
            new_insn["imm"] = new_target - (new_pc + 1)
            new_insn["call_target"] = new_target
        rewritten.append(new_insn)
    return rewritten, applied
