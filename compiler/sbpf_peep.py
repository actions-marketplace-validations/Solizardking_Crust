"""Conservative post-compile sBPF peephole optimizer.

Rewrites instruction patterns that are locally proved redundant:
identity moves, ALU identities, ``lddw`` of a signed 32-bit immediate,
jumps whose both edges fall through, store/reload pairs, copy-backs, and
duplicate stack reloads. Join targets are rewritten only when every
incoming predecessor establishes the same register/slot equivalence.
When predecessors disagree, the finding stays held and lists those PCs.
Every applied change is listed with the original PC and text. Callers
must re-verify the rewritten ELF; this module does not claim semantic
equivalence by itself.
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
# 32-bit forms are not identities: they also rewrite the upper half.
ALU_IDENTITY = {
    ("add", 0), ("sub", 0), ("or", 0), ("xor", 0), ("lsh", 0), ("rsh", 0),
    ("arsh", 0), ("mul", 1), ("div", 1),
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
        "After stxdw [mem], rS, keep rS live and skip an immediate ldxdw of the "
        "same slot, including at a join when every predecessor agrees."
    ),
    "copy-back": (
        "After mov rD, rS, do not emit mov rS, rD unless a join path needs the restore."
    ),
    "duplicate-reload": (
        "After a load of an unchanged stack slot, reuse the live holder instead of "
        "reloading the same slot."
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
            "Held findings list disagreeing predecessor PCs for an upstream compiler fix.",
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
        replace_reg = {}
        for item in findings:
            if not item["apply"]:
                continue
            if item["action"] == "delete":
                drop.add(item["pc"])
            elif item["action"] == "replace-mov":
                replace[item["pc"]] = item["replace_imm"]
            elif item["action"] == "replace-mov-reg":
                replace_reg[item["pc"]] = item["replace_src"]
        if not drop and not replace and not replace_reg:
            break
        insns, step = _apply(insns, drop, replace, replace_reg)
        applied.extend(step)
        changed = True
    new_text = encode_insns(insns)
    if image["text_offset"] != 120 or image["section_headers"] or image["entry_pc"] != 0:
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
    cfg = build_cfg(insns)
    findings = []
    findings.extend(_identity_moves(insns))
    findings.extend(_alu_identities(insns))
    findings.extend(_lddw_to_mov(insns))
    findings.extend(_split_constants(insns))
    findings.extend(_fallthrough_jumps(insns))
    findings.extend(_store_reload_same(insns, targets, cfg))
    findings.extend(_copy_back(insns, targets, cfg))
    findings.extend(_duplicate_reloads(insns, cfg))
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


def _successors(insn: dict, by_pc: dict[int, dict]) -> list[int]:
    nxt = insn["pc"] + insn["slots"]
    mnemonic = insn["mnemonic"]
    if mnemonic == "exit":
        return []
    if mnemonic == "ja":
        target = insn["pc"] + 1 + insn["off"]
        return [target] if target in by_pc else []
    if insn["class"] == "jmp":
        out = []
        if nxt in by_pc:
            out.append(nxt)
        target = insn["pc"] + 1 + insn["off"]
        if target in by_pc and target not in out:
            out.append(target)
        return out
    if mnemonic == "call" and insn.get("call_kind") == "internal":
        out = []
        target = insn.get("call_target")
        if target is None:
            target = insn["pc"] + 1 + insn["imm"]
        if target in by_pc:
            out.append(target)
        if nxt in by_pc:
            out.append(nxt)
        return out
    return [nxt] if nxt in by_pc else []


def build_cfg(insns: list[dict]) -> dict:
    """Predecessor/successor map for the decoded instruction stream."""
    by_pc = {insn["pc"]: insn for insn in insns}
    succs = {insn["pc"]: _successors(insn, by_pc) for insn in insns}
    preds = {insn["pc"]: [] for insn in insns}
    for pc, targets in succs.items():
        for target in targets:
            if pc not in preds[target]:
                preds[target].append(pc)
    for pc in preds:
        preds[pc].sort()
    return {"by_pc": by_pc, "succs": succs, "preds": preds}


_WIDTHS = {"b": 1, "h": 2, "w": 4, "dw": 8}


def _slot_key(insn: dict) -> tuple[int, int] | None:
    """The full-width slot a register store or load names, if any.

    Narrow accesses truncate, so a register never equals such a slot."""
    if insn["mnemonic"] == "stxdw":
        return (insn["dst"], insn["off"])
    if insn["mnemonic"] == "ldxdw":
        return (insn["src"], insn["off"])
    return None


def _is_store(insn: dict) -> bool:
    return insn["form"] in ("store", "store-imm")


def _survives_store(slot: tuple[int, int], insn: dict) -> bool:
    """Whether an 8-byte slot is untouched by a store of any width.

    Two different base registers may hold the same address."""
    suffix = insn["mnemonic"].removeprefix("stx").removeprefix("st")
    width = _WIDTHS.get(suffix, 8)
    base, off = slot
    return base == insn["dst"] and (off + 8 <= insn["off"] or insn["off"] + width <= off)


def _writes_reg(insn: dict) -> int | None:
    if insn["form"] == "store" or insn["mnemonic"] in ("ja", "exit", "call", "callx"):
        return None
    if insn["class"] == "jmp":
        return None
    if insn["form"] in ("load", "imm", "reg") or insn["mnemonic"] in ("neg", "neg32", "le", "be", "lddw"):
        return insn["dst"]
    return None


def _transfer_facts(facts: dict, insn: dict) -> dict:
    if insn["mnemonic"] in ("call", "callx"):
        # A callee or syscall may write memory and r0-r5.
        return {"slots": {}, "equals": {}}
    slots = dict(facts["slots"])
    equals = {reg: set(group) for reg, group in facts["equals"].items()}

    def kill_reg(reg: int) -> None:
        group = set(equals.get(reg, {reg}))
        aliases = group - {reg}
        equals.pop(reg, None)
        for other in group:
            if other in equals:
                equals[other].discard(reg)
                if equals[other] == {other}:
                    equals.pop(other, None)
        for key, holder in list(slots.items()):
            if holder == reg:
                replacement = next((alias for alias in sorted(aliases) if alias != reg), None)
                if replacement is None:
                    slots.pop(key, None)
                else:
                    slots[key] = replacement
            if key[0] == reg:
                slots.pop(key, None)

    def union(a: int, b: int) -> None:
        left = set(equals.get(a, {a}))
        right = set(equals.get(b, {b}))
        merged = left | right
        for reg in merged:
            equals[reg] = set(merged)

    written = _writes_reg(insn)
    if written is not None:
        kill_reg(written)
    key = _slot_key(insn)
    if _is_store(insn):
        slots = {slot: holder for slot, holder in slots.items() if _survives_store(slot, insn)}
        if key is not None:
            slots[key] = insn["src"]
    elif insn["form"] == "load":
        # A load into its own base register no longer names the same address.
        if key is not None and insn["dst"] != insn["src"]:
            holder = slots.get(key)
            if holder is not None:
                union(insn["dst"], holder)
            slots[key] = insn["dst"]
    elif insn["mnemonic"] == "mov" and insn["form"] == "reg":
        union(insn["dst"], insn["src"])
        for key, holder in list(slots.items()):
            if holder == insn["src"]:
                slots[key] = insn["dst"]
    return {"slots": slots, "equals": equals}


def _intersect_facts(items: list[dict]) -> dict:
    if not items:
        return {"slots": {}, "equals": {}}
    slots = dict(items[0]["slots"])
    for other in items[1:]:
        slots = {
            key: holder
            for key, holder in slots.items()
            if other["slots"].get(key) == holder
        }
    equals: dict[int, set[int]] = {}
    first = items[0]["equals"]
    for reg, group in first.items():
        agreed = set(group)
        for other in items[1:]:
            agreed &= set(other["equals"].get(reg, {reg}))
        if len(agreed) > 1:
            equals[reg] = agreed
    return {"slots": slots, "equals": equals}


def analyze_facts(insns: list[dict], cfg: dict | None = None) -> dict[int, dict]:
    """Must-analysis of stack-slot holders and register equality at each PC."""
    cfg = cfg or build_cfg(insns)
    empty = {"slots": {}, "equals": {}}
    incoming = {insn["pc"]: {"slots": {}, "equals": {}} for insn in insns}
    outgoing = {insn["pc"]: {"slots": {}, "equals": {}} for insn in insns}
    if not insns:
        return incoming
    # The program entry and every internal function start with nothing known.
    entries = {insns[0]["pc"]}
    for insn in insns:
        if insn["mnemonic"] == "call" and insn.get("call_kind") == "internal":
            target = insn.get("call_target")
            entries.add(insn["pc"] + 1 + insn["imm"] if target is None else target)
    changed = True
    while changed:
        changed = False
        for insn in insns:
            pc = insn["pc"]
            preds = cfg["preds"][pc]
            if pc in entries or not preds:
                inn = {"slots": {}, "equals": {}}
            else:
                inn = _intersect_facts([outgoing[pred] for pred in preds])
            out = _transfer_facts(inn, insn)
            if inn != incoming[pc] or out != outgoing[pc]:
                incoming[pc] = inn
                outgoing[pc] = out
                changed = True
    return incoming


def _preds_disagree_note(preds: list[int]) -> str:
    listed = ", ".join(str(pc) for pc in preds) if preds else "none"
    return f"; held because predecessors disagree (incoming PCs {listed})"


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


def _store_reload_same(insns, targets, cfg):
    facts_in = analyze_facts(insns, cfg)
    out = []
    for i, insn in enumerate(insns[:-1]):
        nxt = insns[i + 1]
        slot = _slot_key(nxt)
        if insn["mnemonic"] != "stxdw" or nxt["mnemonic"] != "ldxdw" or slot != _slot_key(insn):
            continue
        preds = list(cfg["preds"].get(nxt["pc"], []))
        join = nxt["pc"] in targets or len(preds) > 1
        incoming = facts_in.get(nxt["pc"], {"slots": {}, "equals": {}})
        holder = incoming["slots"].get(slot)
        src_live = holder == insn["src"] or insn["src"] in incoming["equals"].get(holder or -1, set())
        same = insn["src"] == nxt["dst"]
        apply = False
        action = "report"
        replace_src = None
        note = ""
        if holder is not None and (src_live or holder == nxt["dst"]):
            if nxt["dst"] == holder or nxt["dst"] in incoming["equals"].get(holder, set()):
                apply = True
                action = "delete"
            else:
                apply = True
                action = "replace-mov-reg"
                replace_src = holder if holder is not None else insn["src"]
        elif join:
            note = _preds_disagree_note(preds)
        elif not same:
            note = (
                f"; replace with mov r{nxt['dst']}, r{insn['src']} "
                "only if that register stays live"
            )
        extra = {
            "store_pc": insn["pc"],
            "store_text": insn["text"],
            "predecessors": preds,
            "join": join,
        }
        if replace_src is not None:
            extra["replace_src"] = replace_src
        out.append(_finding(
            nxt, "store-reload-same",
            (
                f"{nxt['text']} reloads the value just stored by {insn['text']}"
                + note
                + ("; join predecessors agree on the slot holder" if apply and join else "")
            ),
            apply, action,
            **extra,
        ))
    return out


def _copy_back(insns, targets, cfg):
    facts_in = analyze_facts(insns, cfg)
    out = []
    for i, insn in enumerate(insns[:-1]):
        nxt = insns[i + 1]
        if not (insn["mnemonic"] == nxt["mnemonic"] == "mov"
                and insn["form"] == nxt["form"] == "reg"
                and insn["dst"] == nxt["src"] and insn["src"] == nxt["dst"]
                and insn["dst"] != insn["src"]):
            continue
        preds = list(cfg["preds"].get(nxt["pc"], []))
        join = nxt["pc"] in targets or len(preds) > 1
        incoming = facts_in.get(nxt["pc"], {"slots": {}, "equals": {}})
        agreed = (
            nxt["src"] in incoming["equals"].get(nxt["dst"], set())
            or nxt["dst"] in incoming["equals"].get(nxt["src"], set())
        )
        apply = agreed or not join
        note = ""
        if apply and join:
            note = "; join predecessors agree the registers are already equal"
        elif not apply:
            note = _preds_disagree_note(preds) if join else ""
        elif not join:
            note = "; the restore is redundant on this straight-line path"
        out.append(_finding(
            nxt, "copy-back",
            f"{nxt['text']} copies back {insn['text']}" + note,
            apply, "delete" if apply else "report",
            first_pc=insn["pc"], first_text=insn["text"],
            predecessors=preds, join=join,
        ))
    return out


def _duplicate_reloads(insns, cfg):
    """Rewrite a later reload of an unchanged slot when a live holder exists.

    The first load in a block may itself be a join target. After that load
    executes, a later reload of the same unchanged slot can reuse a live
    holder even if the first load sat on a join.
    """
    out = []
    holders: dict[tuple[int, int], set[int]] = {}
    loaded: set[tuple[int, int]] = set()
    block_barrier = True
    join_pcs = {pc for pc, preds in cfg["preds"].items() if len(preds) > 1}
    facts_in = analyze_facts(insns, cfg)
    for insn in insns:
        if block_barrier or insn["pc"] in join_pcs:
            incoming = facts_in.get(insn["pc"], {"slots": {}, "equals": {}})
            holders = {}
            for slot, dest in incoming["slots"].items():
                group = set(incoming["equals"].get(dest, {dest}))
                holders[slot] = group
            loaded = set()
            block_barrier = False
        key = _slot_key(insn)
        if insn["form"] == "load" and key is not None:
            live = set(holders.get(key, set()))
            if key in loaded and live:
                preferred = insn["dst"] if insn["dst"] in live else min(live)
                if preferred != insn["dst"]:
                    out.append(_finding(
                        insn, "duplicate-reload",
                        (
                            f"{insn['text']} reloads an unchanged slot already held in r{preferred}"
                        ),
                        True, "replace-mov-reg",
                        replace_src=preferred, holder=preferred,
                        join=insn["pc"] in join_pcs,
                        predecessors=list(cfg["preds"].get(insn["pc"], [])),
                    ))
                else:
                    out.append(_finding(
                        insn, "duplicate-reload",
                        f"{insn['text']} reloads a slot already held in r{preferred}",
                        True, "delete",
                        holder=preferred, join=insn["pc"] in join_pcs,
                        predecessors=list(cfg["preds"].get(insn["pc"], [])),
                    ))
        written = _writes_reg(insn)
        if written is not None:
            next_holders = {}
            for slot, dests in holders.items():
                if slot[0] == written:
                    continue
                kept = set(dests)
                kept.discard(written)
                if kept:
                    next_holders[slot] = kept
            holders = next_holders
            loaded &= set(holders)
            if insn["form"] == "load" and key is not None and insn["dst"] != insn["src"]:
                holders.setdefault(key, set()).add(insn["dst"])
                loaded.add(key)
        if _is_store(insn):
            holders = {slot: regs for slot, regs in holders.items() if _survives_store(slot, insn)}
            loaded &= set(holders)
            if key is not None:
                holders[key] = {insn["src"]}
                loaded.discard(key)
        if insn["mnemonic"] == "mov" and insn["form"] == "reg":
            holders = {
                slot: ({insn["dst"]} | (dests - {insn["dst"]}) if insn["src"] in dests
                       else dests - {insn["dst"]})
                for slot, dests in holders.items()
            }
            holders = {slot: dests for slot, dests in holders.items() if dests}
        if insn["class"] in ("jmp", "call", "exit") or insn["mnemonic"] in (
            "ja", "exit", "call", "callx",
        ):
            block_barrier = True
            holders = {}
            loaded = set()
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


def _apply(insns, drop, replace, replace_reg=None):
    replace_reg = replace_reg or {}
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
        elif insn["pc"] in replace_reg:
            src = replace_reg[insn["pc"]]
            new_insn.update({
                "opcode": 0xBF,
                "mnemonic": "mov",
                "class": "alu",
                "form": "reg",
                "src": src,
                "off": 0,
                "imm": 0,
                "imm64": 0,
                "slots": 1,
                "text": f"mov r{insn['dst']}, r{src}",
            })
            applied.append({
                "pc": insn["pc"],
                "text": insn["text"],
                "action": "replace-mov-reg",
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
