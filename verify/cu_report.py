"""Static sBPF ELF compute-unit report and disassembly.

Parses Crust-emitted ELFs and Rust-built Pinocchio / Anchor / Steel ELFs,
decodes the sBPF instruction stream, and reports:

* static size: ELF bytes, ``.text`` bytes, instruction count
* per-path instruction CU bounds (min / max) where the CFG is decidable
* optimization diagnostics: r10 spills, redundant moves, div/mod, call sites

On Solana each executed sBPF instruction costs 1 CU. Syscall *extra* cost is
dynamic and is reported separately from the static instruction count. Loops
and ``callx`` make the maximum dynamic. This module does not execute the
program and does not claim a measured LiteSVM CU receipt.
"""
from __future__ import annotations

import hashlib
import json
import struct
from collections import Counter, deque

SCHEMA = "crust/cu-report/v1"
COMPARE_SCHEMA = "crust/cu-report-compare/v1"

# ELF
EI_NIDENT = 16
ET_DYN, ET_EXEC = 3, 2
EM_BPF, EM_SBPF = 247, 0x107
PT_LOAD = 1
PF_X = 1
SHT_SYMTAB = 2
SHT_STRTAB = 3
SHT_DYNSYM = 11
STT_FUNC = 2

# Instruction classes / opcodes used by sBPF.
LDDW = 0x18
CALL, CALLX, EXIT, JA = 0x85, 0x8D, 0x95, 0x05

LDX_OPS = {0x61, 0x69, 0x71, 0x79}          # w, h, b, dw
ST_OPS = {0x62, 0x6A, 0x72, 0x7A}           # imm stores
STX_OPS = {0x63, 0x6B, 0x73, 0x7B}          # reg stores
MEM_OPS = LDX_OPS | ST_OPS | STX_OPS | {LDDW}

ALU64_IMM = {
    0x07: "add", 0x17: "sub", 0x27: "mul", 0x37: "div", 0x47: "or",
    0x57: "and", 0x67: "lsh", 0x77: "rsh", 0x87: "neg", 0x97: "mod",
    0xA7: "xor", 0xB7: "mov", 0xC7: "arsh",
}
ALU64_REG = {
    0x0F: "add", 0x1F: "sub", 0x2F: "mul", 0x3F: "div", 0x4F: "or",
    0x5F: "and", 0x6F: "lsh", 0x7F: "rsh", 0x9F: "mod", 0xAF: "xor",
    0xBF: "mov", 0xCF: "arsh",
}
ALU32_IMM = {
    0x04: "add32", 0x14: "sub32", 0x24: "mul32", 0x34: "div32", 0x44: "or32",
    0x54: "and32", 0x64: "lsh32", 0x74: "rsh32", 0x84: "neg32", 0x94: "mod32",
    0xA4: "xor32", 0xB4: "mov32", 0xC4: "arsh32",
}
ALU32_REG = {
    0x0C: "add32", 0x1C: "sub32", 0x2C: "mul32", 0x3C: "div32", 0x4C: "or32",
    0x5C: "and32", 0x6C: "lsh32", 0x7C: "rsh32", 0x9C: "mod32", 0xAC: "xor32",
    0xBC: "mov32", 0xCC: "arsh32",
}
JMP_IMM = {
    0x15: "jeq", 0x25: "jgt", 0x35: "jge", 0x45: "jset", 0x55: "jne",
    0x65: "jsgt", 0x75: "jsge", 0xA5: "jlt", 0xB5: "jle", 0xC5: "jslt",
    0xD5: "jsle",
}
JMP_REG = {
    0x1D: "jeq", 0x2D: "jgt", 0x3D: "jge", 0x4D: "jset", 0x5D: "jne",
    0x6D: "jsgt", 0x7D: "jsge", 0xAD: "jlt", 0xBD: "jle", 0xCD: "jslt",
    0xDD: "jsle",
}
JMP32_IMM = {
    0x16: "jeq32", 0x26: "jgt32", 0x36: "jge32", 0x46: "jset32", 0x56: "jne32",
    0x66: "jsgt32", 0x76: "jsge32", 0xA6: "jlt32", 0xB6: "jle32", 0xC6: "jslt32",
    0xD6: "jsle32",
}
JMP32_REG = {
    0x1E: "jeq32", 0x2E: "jgt32", 0x3E: "jge32", 0x4E: "jset32", 0x5E: "jne32",
    0x6E: "jsgt32", 0x7E: "jsge32", 0xAE: "jlt32", 0xBE: "jle32", 0xCE: "jslt32",
    0xDE: "jsle32",
}
DIVMOD_OPS = {
    0x37, 0x3F, 0x97, 0x9F,  # 64-bit
    0x34, 0x3C, 0x94, 0x9C,  # 32-bit
}
MOV64_REG = 0xBF
MOV32_REG = 0xBC
MOV_REG_OPS = {MOV64_REG, MOV32_REG}
ENDIAN_OPS = {0xD4: "le", 0xDC: "be"}

MAX_ENUM_PATHS = 32
MAX_STATES = 32768
MAX_CALL_DEPTH = 64  # matches the sBPF VM nested-call bound


class CuReportError(ValueError):
    """The bytes are not a usable sBPF ELF."""


def dumps(obj) -> str:
    """Deterministic JSON: sorted keys, stable separators, trailing newline."""
    return json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=True) + "\n"


def _u16(data, off):
    return struct.unpack_from("<H", data, off)[0]


def _u32(data, off):
    return struct.unpack_from("<I", data, off)[0]


def _u64(data, off):
    return struct.unpack_from("<Q", data, off)[0]


def parse_elf(data: bytes) -> dict:
    """Locate the sBPF text of an ELF64 image.

    Prefers a ``.text`` section when section headers are present (typical
    unstripped Rust builds). Otherwise uses the executable ``PT_LOAD``
    (Crust lowerings and ``llvm-objcopy --strip-all`` Pinocchio ELFs).
    """
    if not isinstance(data, (bytes, bytearray)):
        raise CuReportError("ELF input must be bytes")
    data = bytes(data)
    if len(data) < 64:
        raise CuReportError("artifact is too small to be an ELF64 sBPF binary")
    if data[:4] != b"\x7fELF":
        raise CuReportError("artifact does not start with ELF magic")
    ei_class, ei_data = data[4], data[5]
    if ei_class != 2 or ei_data != 1:
        raise CuReportError("expected a little-endian ELF64 image")
    e_type, e_machine = struct.unpack_from("<HH", data, 16)
    e_entry = _u64(data, 24)
    e_phoff, e_shoff = _u64(data, 32), _u64(data, 40)
    e_flags = _u32(data, 48)
    e_ehsize, e_phentsize, e_phnum = struct.unpack_from("<HHH", data, 52)
    e_shentsize, e_shnum, e_shstrndx = struct.unpack_from("<HHH", data, 58)
    if e_machine not in (EM_BPF, EM_SBPF):
        raise CuReportError(f"ELF machine 0x{e_machine:x} is not sBPF/BPF")

    phdrs = []
    if e_phoff and e_phnum:
        if e_phentsize < 56:
            raise CuReportError("program header entry is too small")
        for i in range(e_phnum):
            off = e_phoff + i * e_phentsize
            if off + 56 > len(data):
                raise CuReportError("program header table is truncated")
            p_type, p_flags, p_offset, p_vaddr, p_paddr, p_filesz, p_memsz, p_align = (
                struct.unpack_from("<IIQQQQQQ", data, off))
            phdrs.append({
                "type": p_type, "flags": p_flags, "offset": p_offset,
                "vaddr": p_vaddr, "filesz": p_filesz, "memsz": p_memsz,
            })

    sections = []
    if e_shoff and e_shnum and e_shentsize >= 64 and e_shoff + e_shnum * e_shentsize <= len(data):
        raw = []
        for i in range(e_shnum):
            off = e_shoff + i * e_shentsize
            sh_name, sh_type, sh_flags, sh_addr, sh_offset, sh_size = struct.unpack_from(
                "<IIQQQQ", data, off)
            sh_link, sh_info, sh_addralign, sh_entsize = struct.unpack_from("<IIQQ", data, off + 40)
            raw.append({
                "name_off": sh_name, "type": sh_type, "flags": sh_flags,
                "addr": sh_addr, "offset": sh_offset, "size": sh_size,
                "link": sh_link, "entsize": sh_entsize,
            })
        strtab = b""
        if 0 <= e_shstrndx < len(raw):
            s = raw[e_shstrndx]
            end = s["offset"] + s["size"]
            if s["offset"] <= len(data) and end <= len(data):
                strtab = data[s["offset"]:end]
        for s in raw:
            name = ""
            if strtab and s["name_off"] < len(strtab):
                name = strtab[s["name_off"]:].split(b"\0", 1)[0].decode("ascii", "replace")
            sections.append({
                "name": name, "type": s["type"], "offset": s["offset"],
                "size": s["size"], "addr": s["addr"],
                "link": s.get("link", 0), "entsize": s.get("entsize", 0),
            })

    text_off = text_size = text_vaddr = None
    text_source = None
    for s in sections:
        if s["name"] == ".text" and s["size"] >= 8:
            text_off, text_size, text_source = s["offset"], s["size"], "section:.text"
            text_vaddr = s["addr"]
            break
    if text_off is None:
        exec_loads = [p for p in phdrs if p["type"] == PT_LOAD and (p["flags"] & PF_X) and p["filesz"] >= 8]
        if exec_loads:
            # Prefer a dedicated executable segment over a whole-file mapping.
            chosen = min(exec_loads, key=lambda p: (p["offset"] == 0, -p["filesz"]))
            text_off, text_size, text_source = chosen["offset"], chosen["filesz"], "phdr:executable"
            text_vaddr = chosen["vaddr"]
            if text_off == 0:
                mapped = _entry_file_offset(e_entry, phdrs)
                if mapped is not None and mapped + 8 <= len(data):
                    text_off = mapped
                    text_size = chosen["filesz"] - (mapped - chosen["offset"])
                    text_source = "phdr:executable+entry"
                else:
                    skip = e_ehsize + e_phnum * e_phentsize
                    skip = (skip + 7) & ~7
                    if skip + 8 <= chosen["filesz"]:
                        text_off, text_size = skip, chosen["filesz"] - skip
                        text_source = "phdr:executable+skip-headers"
    if text_off is None:
        # Crust's compact lowering: one PT_LOAD, code immediately after the 120-byte header.
        if len(data) > 120 and (len(data) - 120) >= 8:
            text_off, text_size, text_source = 120, len(data) - 120, "fallback:offset-120"
            text_vaddr = e_entry
        else:
            raise CuReportError("could not locate an sBPF text segment")
    if text_off < 0 or text_size < 8 or text_off + text_size > len(data):
        raise CuReportError("sBPF text segment is truncated or empty")
    text = data[text_off:text_off + text_size]
    if len(text) % 8:
        # Trailing padding is common; decode the aligned prefix and record the tail.
        aligned = len(text) - (len(text) % 8)
        if aligned < 8:
            raise CuReportError("sBPF text is shorter than one instruction")
        text = text[:aligned]
        text_size = aligned

    if text_vaddr is None:
        text_vaddr = _text_vaddr(text_off, phdrs, e_entry)
    entry_pc = _entry_pc(e_entry, text_off, text_size, text_vaddr, phdrs)
    version = _sbpf_version(e_flags)
    functions = _function_registry(data, sections, text_vaddr, text_size)

    machine = {EM_BPF: "EM_BPF", EM_SBPF: "EM_SBPF"}[e_machine]
    return {
        "elf_bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "machine": machine,
        "e_flags": e_flags,
        "sbpf_version": version,
        "entry": e_entry,
        "entry_pc": entry_pc,
        "type": e_type,
        "text_offset": text_off,
        "text_vaddr": text_vaddr,
        "text_bytes": text_size,
        "text_source": text_source,
        "program_headers": len(phdrs),
        "section_headers": len(sections),
        "sections": [{"name": s["name"], "offset": s["offset"], "size": s["size"]}
                     for s in sections if s["name"]],
        "functions": functions,
        "text": text,
    }


def _entry_file_offset(entry, phdrs):
    for p in phdrs:
        if p["type"] != PT_LOAD:
            continue
        if p["vaddr"] <= entry < p["vaddr"] + p["filesz"]:
            return p["offset"] + (entry - p["vaddr"])
    return None


def _sbpf_version(e_flags):
    """sBPF version from ELF e_flags, matching anza-xyz/sbpf."""
    return e_flags if e_flags in (0, 1, 2, 3, 4) else None


def _static_syscalls(version):
    return version in (3, 4)


def _text_vaddr(text_off, phdrs, e_entry):
    for p in phdrs:
        if p["type"] != PT_LOAD:
            continue
        if p["offset"] <= text_off < p["offset"] + p["filesz"]:
            return p["vaddr"] + (text_off - p["offset"])
    return e_entry


def _entry_pc(e_entry, text_off, text_size, text_vaddr, phdrs):
    """Translate the ELF entry address into a text-relative instruction PC."""
    rel = None
    if text_vaddr is not None and text_vaddr <= e_entry < text_vaddr + text_size:
        rel = e_entry - text_vaddr
    else:
        mapped = _entry_file_offset(e_entry, phdrs)
        if mapped is not None and text_off <= mapped < text_off + text_size:
            rel = mapped - text_off
    if rel is None:
        raise CuReportError("ELF entry point is outside the sBPF text")
    if rel % 8:
        raise CuReportError("ELF entry point is not instruction-aligned")
    return rel // 8


def murmur3_32(data: bytes, seed: int = 0) -> int:
    """MurmurHash3 x86 32-bit, seed 0: the sBPF ``hash_symbol_name`` function."""
    c1, c2 = 0xCC9E2D51, 0x1B873593
    h = seed & 0xFFFFFFFF
    nblocks = len(data) // 4
    for i in range(nblocks):
        k = int.from_bytes(data[i * 4:(i + 1) * 4], "little")
        k = (k * c1) & 0xFFFFFFFF
        k = ((k << 15) | (k >> 17)) & 0xFFFFFFFF
        k = (k * c2) & 0xFFFFFFFF
        h ^= k
        h = ((h << 13) | (h >> 19)) & 0xFFFFFFFF
        h = (h * 5 + 0xE6546B64) & 0xFFFFFFFF
    tail = data[nblocks * 4:]
    k = 0
    if len(tail) >= 3:
        k ^= tail[2] << 16
    if len(tail) >= 2:
        k ^= tail[1] << 8
    if len(tail) >= 1:
        k ^= tail[0]
        k = (k * c1) & 0xFFFFFFFF
        k = ((k << 15) | (k >> 17)) & 0xFFFFFFFF
        k = (k * c2) & 0xFFFFFFFF
        h ^= k
    h ^= len(data)
    h ^= h >> 16
    h = (h * 0x85EBCA6B) & 0xFFFFFFFF
    h ^= h >> 13
    h = (h * 0xC2B2AE35) & 0xFFFFFFFF
    h ^= h >> 16
    return h


def _function_registry(data, sections, text_vaddr, text_size):
    """Map legacy call hashes to text PCs using ELF function symbols."""
    registry = {}
    if text_vaddr is None:
        return registry
    by_index = list(sections)
    for sec in sections:
        if sec["type"] not in (SHT_SYMTAB, SHT_DYNSYM):
            continue
        entsize = sec["entsize"] or 24
        if entsize < 24 or sec["link"] >= len(by_index):
            continue
        strtab_sec = by_index[sec["link"]]
        str_off, str_size = strtab_sec["offset"], strtab_sec["size"]
        if str_off + str_size > len(data) or sec["offset"] + sec["size"] > len(data):
            continue
        strtab = data[str_off:str_off + str_size]
        count = sec["size"] // entsize
        for i in range(count):
            off = sec["offset"] + i * entsize
            st_name, st_info, _st_other, _st_shndx, st_value, _st_size = struct.unpack_from(
                "<IBBHQQ", data, off)
            if (st_info & 0x0F) != STT_FUNC or st_value == 0:
                continue
            if not (text_vaddr <= st_value < text_vaddr + text_size):
                continue
            if st_name >= len(strtab):
                continue
            name = strtab[st_name:].split(b"\0", 1)[0]
            if not name:
                continue
            pc = (st_value - text_vaddr) // 8
            registry[murmur3_32(name)] = pc
    return registry


def _callx_reg(version, dst, src, imm):
    if version in (3, 4):
        return dst
    if version == 2:
        return src
    return imm & 0x0F


def _classify_call(insn, pc, version, functions):
    """Return (kind, target_pc_or_None). kind is internal, syscall, or unresolved."""
    imm = insn["imm"]
    if _static_syscalls(version):
        if insn["src"] == 1:
            return "internal", pc + 1 + imm
        return "syscall", None
    key = imm & 0xFFFFFFFF
    if key in functions:
        return "internal", functions[key]
    if functions:
        # Registry is present: hashes that are not local functions are syscalls.
        return "syscall", None
    return "unresolved", None


def _sext32(imm):
    return imm - (1 << 32) if imm >= (1 << 31) else imm


def decode_text(text: bytes, version=3, functions=None) -> list[dict]:
    """Decode an 8-byte-slot sBPF text section. ``lddw`` occupies two slots."""
    if len(text) % 8:
        raise CuReportError("sBPF text length is not a multiple of 8")
    functions = functions or {}
    nslots = len(text) // 8
    insns = []
    pc = 0
    while pc < nslots:
        opcode, regs, off, imm = struct.unpack_from("<BBhi", text, pc * 8)
        dst, src = regs & 0x0F, regs >> 4
        slots = 1
        mnemonic, kind, form = _classify(opcode)
        imm64 = _sext32(imm) & ((1 << 64) - 1) if opcode != LDDW else None
        if opcode == LDDW:
            if pc + 1 >= nslots:
                raise CuReportError(f"truncated lddw at pc {pc}")
            _, _, _, imm_hi = struct.unpack_from("<BBhi", text, (pc + 1) * 8)
            imm64 = (imm & 0xFFFFFFFF) | ((imm_hi & 0xFFFFFFFF) << 32)
            slots = 2
            mnemonic, kind, form = "lddw", "mem", "imm"
        insn = {
            "pc": pc,
            "slots": slots,
            "opcode": opcode,
            "mnemonic": mnemonic,
            "class": kind,
            "form": form,
            "dst": dst,
            "src": src,
            "off": off,
            "imm": imm,
            "imm64": imm64 if opcode == LDDW else _sext32(imm),
            "version": version,
        }
        if opcode == CALLX:
            insn["callx_reg"] = _callx_reg(version, dst, src, imm)
        if opcode == CALL:
            call_kind, call_target = _classify_call(insn, pc, version, functions)
            insn["call_kind"] = call_kind
            insn["call_target"] = call_target
        insn["text"] = format_insn(insn)
        insns.append(insn)
        pc += slots
    return insns


def _classify(opcode):
    if opcode in ALU64_IMM:
        return ALU64_IMM[opcode], "alu", "imm"
    if opcode in ALU64_REG:
        return ALU64_REG[opcode], "alu", "reg"
    if opcode in ALU32_IMM:
        return ALU32_IMM[opcode], "alu", "imm"
    if opcode in ALU32_REG:
        return ALU32_REG[opcode], "alu", "reg"
    if opcode == JA:
        return "ja", "jmp", "none"
    if opcode in JMP_IMM:
        return JMP_IMM[opcode], "jmp", "imm"
    if opcode in JMP_REG:
        return JMP_REG[opcode], "jmp", "reg"
    if opcode in JMP32_IMM:
        return JMP32_IMM[opcode], "jmp", "imm"
    if opcode in JMP32_REG:
        return JMP32_REG[opcode], "jmp", "reg"
    if opcode == CALL:
        return "call", "call", "imm"
    if opcode == CALLX:
        return "callx", "call", "reg"
    if opcode == EXIT:
        return "exit", "exit", "none"
    if opcode in LDX_OPS:
        width = {0x61: "w", 0x69: "h", 0x71: "b", 0x79: "dw"}[opcode]
        return f"ldx{width}", "mem", "load"
    if opcode in STX_OPS:
        width = {0x63: "w", 0x6B: "h", 0x73: "b", 0x7B: "dw"}[opcode]
        return f"stx{width}", "mem", "store"
    if opcode in ST_OPS:
        width = {0x62: "w", 0x6A: "h", 0x72: "b", 0x7A: "dw"}[opcode]
        return f"st{width}", "mem", "store-imm"
    if opcode in ENDIAN_OPS:
        return ENDIAN_OPS[opcode], "alu", "imm"
    if opcode == LDDW:
        return "lddw", "mem", "imm"
    return f"op{opcode:#04x}", "other", "unknown"


def format_insn(insn: dict) -> str:
    m, d, s, off, imm = insn["mnemonic"], insn["dst"], insn["src"], insn["off"], insn["imm"]
    form, kind = insn["form"], insn["class"]
    if m == "lddw":
        return f"lddw r{d}, {insn['imm64']:#x}"
    if form == "load":
        return f"{m} r{d}, [r{s}{off:+d}]"
    if form == "store":
        return f"{m} [r{d}{off:+d}], r{s}"
    if form == "store-imm":
        return f"{m} [r{d}{off:+d}], {imm}"
    if m == "ja":
        return f"ja {off:+d}"
    if kind == "jmp" and m not in ("call", "callx", "exit"):
        if form == "reg":
            return f"{m} r{d}, r{s}, {off:+d}"
        return f"{m} r{d}, {imm}, {off:+d}"
    if m == "call":
        kind = insn.get("call_kind")
        if kind == "internal":
            target = insn.get("call_target")
            if _static_syscalls(insn.get("version")):
                return f"call {imm:+d}  ; internal"
            return f"call {imm & 0xFFFFFFFF:#x}  ; internal pc {target}"
        if kind == "unresolved":
            return f"call {imm & 0xFFFFFFFF:#x}  ; unresolved"
        return f"call {imm & 0xFFFFFFFF:#x}  ; syscall"
    if m == "callx":
        reg = insn.get("callx_reg", s)
        return f"callx r{reg}"
    if m == "exit":
        return "exit"
    if m in ("neg", "neg32", "le", "be"):
        return f"{m} r{d}"
    if form == "reg":
        return f"{m} r{d}, r{s}"
    if form == "imm":
        return f"{m} r{d}, {imm}"
    return f"{m} r{d}, r{s}, {off:+d}, {imm}"


def _by_pc(insns):
    return {i["pc"]: i for i in insns}


def _jump_target(insn, pc):
    return pc + 1 + insn["off"]


def _call_target(insn, pc):
    return pc + 1 + insn["imm"]


def _successors(insn, pc, nslots):
    """CFG successors ignoring call/return. Returns list of ('next'|'jump'|'call'|'exit'|'callx', target)."""
    nxt = pc + insn["slots"]
    m = insn["mnemonic"]
    if m == "exit":
        return [("exit", None)]
    if m == "ja":
        return [("jump", _jump_target(insn, pc))]
    if insn["class"] == "jmp":
        return [("next", nxt), ("jump", _jump_target(insn, pc))]
    if m == "call":
        kind = insn.get("call_kind")
        if kind == "internal":
            return [("call", insn.get("call_target"), nxt)]
        if kind == "unresolved":
            return [("unresolved-call", None)]
        return [("syscall", nxt)]
    if m == "callx":
        return [("callx", nxt)]
    if nxt > nslots:
        return [("falloff", None)]
    return [("next", nxt)]


def analyze_paths(insns: list[dict], start: int | None = None) -> dict:
    """Static min/max instruction-CU from the entry, following internal calls.

    Each decoded instruction counts as 1 CU. A loop makes the maximum
    unbounded. ``callx`` makes the maximum dynamic. Syscall extra CU is
    not included.
    """
    if not insns:
        return _empty_paths("no instructions")
    by_pc = _by_pc(insns)
    nslots = insns[-1]["pc"] + insns[-1]["slots"]
    if start is None:
        start = insns[0]["pc"]
    if start not in by_pc:
        return _empty_paths("ELF entry PC is not a decoded instruction")

    # Min: BFS on (pc, stack). First top-level exit is the shortest path.
    min_cu, min_path, min_ok, saw_callx, saw_loop, unresolved = _min_path(
        by_pc, nslots, start)
    max_cu, max_path, max_kind, max_reason = _max_path(by_pc, nslots, start)
    paths, path_kind = _enumerate_paths(by_pc, nslots, start)

    floor_kind = "static" if min_ok else "dynamic"
    max_static = max_kind == "static"
    return {
        "cu_min": min_cu,
        "cu_max": max_cu,
        "cu_min_kind": floor_kind,
        "cu_max_kind": max_kind,
        "instruction_floor": {
            "cu": min_cu,
            "kind": floor_kind,
            "note": "shortest terminating path from the entry; 1 CU per sBPF instruction; syscall extras excluded",
        },
        "loops": saw_loop or max_kind == "unbounded",
        "callx": saw_callx,
        "unresolved_targets": unresolved,
        "min_path": min_path,
        "max_path": max_path if max_static else None,
        "paths": paths,
        "path_kind": path_kind,
        "max_reason": max_reason,
        "syscall_extra_cu": "dynamic",
    }


def _empty_paths(reason):
    return {
        "cu_min": None, "cu_max": None,
        "cu_min_kind": "dynamic", "cu_max_kind": "dynamic",
        "instruction_floor": {"cu": None, "kind": "dynamic", "note": reason},
        "loops": False, "callx": False, "unresolved_targets": [],
        "min_path": None, "max_path": None, "paths": [],
        "path_kind": "none", "max_reason": reason,
        "syscall_extra_cu": "dynamic",
    }


def _step_state(by_pc, nslots, pc, stack):
    insn = by_pc.get(pc)
    if insn is None:
        return None, "unresolved"
    succs = _successors(insn, pc, nslots)
    out = []
    for item in succs:
        tag = item[0]
        if tag == "exit":
            if stack:
                out.append((stack[-1], stack[:-1], "return"))
            else:
                out.append((None, stack, "halt"))
        elif tag == "call":
            _, target, ret = item
            if target not in by_pc:
                return None, "unresolved"
            if len(stack) >= MAX_CALL_DEPTH:
                return None, "call-depth"
            out.append((target, stack + (ret,), "call"))
        elif tag == "unresolved-call":
            return None, "unresolved-call"
        elif tag in ("next", "jump", "syscall", "callx"):
            target = item[1]
            if tag != "callx" and target not in by_pc and target != nslots:
                return None, "unresolved"
            if target == nslots:
                return None, "falloff"
            if target not in by_pc:
                return None, "unresolved"
            out.append((target, stack, tag))
        else:
            return None, tag
    return out, None


def _min_path(by_pc, nslots, start):
    q = deque([(start, tuple(), 1, (start,))])
    seen = {(start, tuple())}
    saw_callx = False
    unresolved = []
    states = 0
    while q:
        pc, stack, cu, path = q.popleft()
        states += 1
        if states > MAX_STATES:
            return None, None, False, saw_callx, True, unresolved
        stepped, err = _step_state(by_pc, nslots, pc, stack)
        if err:
            unresolved.append({"pc": pc, "reason": err})
            continue
        insn = by_pc[pc]
        if insn["mnemonic"] == "callx":
            saw_callx = True
        for nxt, nstack, tag in stepped:
            if tag == "halt":
                return cu, list(path), True, saw_callx, False, unresolved
            key = (nxt, nstack)
            if key in seen:
                continue
            seen.add(key)
            q.append((nxt, nstack, cu + 1, path + (nxt,)))
    return None, None, False, saw_callx, False, unresolved


def _max_path(by_pc, nslots, start):
    """Longest path; unbounded if a cycle is reachable. Iterative, no Python recursion."""
    memo = {}
    visiting = set()
    cycle = False
    unresolved = False
    # Frame: [pc, stack, succs, idx, best, best_path]
    frames = [[start, tuple(), None, 0, None, None]]
    while frames:
        fr = frames[-1]
        pc, stack, succs, idx, best, best_path = fr
        key = (pc, stack)
        if succs is None:
            if key in memo:
                frames.pop()
                _apply_subpath(frames, memo[key], pc)
                continue
            if key in visiting:
                cycle = True
                memo[key] = None
                frames.pop()
                continue
            visiting.add(key)
            stepped, err = _step_state(by_pc, nslots, pc, stack)
            if err:
                unresolved = True
                visiting.discard(key)
                memo[key] = None
                frames.pop()
                continue
            fr[2] = stepped
            continue
        if idx < len(succs):
            nxt, nstack, tag = succs[idx]
            fr[3] = idx + 1
            if tag == "halt":
                if best is None or 1 > best:
                    fr[4], fr[5] = 1, (pc,)
                continue
            child = (nxt, nstack)
            if child in visiting:
                cycle = True
                continue
            if child in memo:
                _apply_subpath(frames, memo[child], pc)
                continue
            frames.append([nxt, nstack, None, 0, None, None])
            continue
        visiting.discard(key)
        memo[key] = None if best is None else (best, best_path)
        frames.pop()
        _apply_subpath(frames, memo[key], pc)

    result = memo.get((start, tuple()))
    if cycle:
        return None, None, "unbounded", "a cycle is reachable from the entry"
    if unresolved:
        if result is None:
            return None, None, "dynamic", "unresolved control-flow target"
        return result[0], list(result[1]), "dynamic", "a reachable branch is unresolved; maximum is not a proven upper bound"
    if result is None:
        return None, None, "dynamic", "no terminating path"
    if _reachable_callx(by_pc, nslots, start):
        return result[0], list(result[1]), "dynamic", "callx target is unknown; bound counts the callx itself"
    return result[0], list(result[1]), "static", None


def _apply_subpath(frames, sub, child_pc):
    if not frames or sub is None:
        return
    parent = frames[-1]
    cand, cand_path = 1 + sub[0], (parent[0],) + sub[1]
    if parent[4] is None or cand > parent[4]:
        parent[4], parent[5] = cand, cand_path


def _reachable_callx(by_pc, nslots, start):
    q = deque([(start, tuple())])
    seen = {(start, tuple())}
    while q:
        pc, stack = q.popleft()
        insn = by_pc.get(pc)
        if insn and insn["mnemonic"] == "callx":
            return True
        stepped, err = _step_state(by_pc, nslots, pc, stack)
        if err or not stepped:
            continue
        for nxt, nstack, tag in stepped:
            if tag == "halt":
                continue
            key = (nxt, nstack)
            if key not in seen:
                seen.add(key)
                q.append(key)
    return False


def _enumerate_paths(by_pc, nslots, start):
    found = []
    overflow = False
    # Iterative DFS: (pc, stack, path, seen, succs, idx)
    stack = [[start, tuple(), (start,), frozenset(), None, 0]]
    while stack:
        if overflow:
            break
        fr = stack[-1]
        pc, callstack, path, seen, succs, idx = fr
        key = (pc, callstack)
        if succs is None:
            if len(found) >= MAX_ENUM_PATHS:
                overflow = True
                break
            if key in seen:
                overflow = True
                break
            stepped, err = _step_state(by_pc, nslots, pc, callstack)
            if err or not stepped:
                stack.pop()
                continue
            fr[4] = stepped
            fr[3] = seen | {key}
            continue
        if idx < len(succs):
            nxt, nstack, tag = succs[idx]
            fr[5] = idx + 1
            if tag == "halt":
                found.append({"cu": len(path), "kind": "static", "pcs": list(path)})
            else:
                stack.append([nxt, nstack, path + (nxt,), fr[3], None, 0])
            continue
        stack.pop()
    if overflow:
        return [], "many"
    found.sort(key=lambda p: (p["cu"], p["pcs"]))
    return found, "enumerated"


def diagnose(insns: list[dict]) -> dict:
    spills, copies, divmod_sites, calls = [], [], [], []
    jump_targets = set()
    by_pc = _by_pc(insns)
    nslots = insns[-1]["pc"] + insns[-1]["slots"] if insns else 0
    for insn in insns:
        pc = insn["pc"]
        for item in _successors(insn, pc, nslots):
            if item[0] in ("jump", "call"):
                jump_targets.add(item[1] if item[0] == "jump" else item[1])
            if item[0] == "call":
                jump_targets.add(item[2])
        opcode = insn["opcode"]
        if opcode in LDX_OPS and insn["src"] == 10:
            spills.append(_site(insn, "load"))
        elif opcode in STX_OPS | ST_OPS and insn["dst"] == 10:
            spills.append(_site(insn, "store"))
        if opcode == MOV64_REG and insn["dst"] == insn["src"]:
            copies.append(_site(insn, "identity"))
        if opcode in DIVMOD_OPS:
            divmod_sites.append(_site(insn, insn["mnemonic"]))
        if insn["mnemonic"] == "call":
            kind = insn.get("call_kind") or "syscall"
            site = _site(insn, kind)
            if kind == "internal":
                site["target"] = insn.get("call_target")
            else:
                site["syscall_id"] = insn["imm"] & 0xFFFFFFFF
            calls.append(site)
        elif insn["mnemonic"] == "callx":
            site = _site(insn, "indirect")
            site["target_reg"] = insn.get("callx_reg", insn["src"])
            calls.append(site)

    copies.extend(_redundant_block_copies(insns, jump_targets))
    copies.sort(key=lambda s: (s["pc"], s["kind"]))
    # Deduplicate identity already recorded if also caught as consecutive.
    uniq, seen = [], set()
    for c in copies:
        key = (c["pc"], c["kind"])
        if key not in seen:
            seen.add(key)
            uniq.append(c)

    by_class = Counter(i["class"] for i in insns)
    by_mnemonic = Counter(i["mnemonic"] for i in insns)
    return {
        "instruction_count": len(insns),
        "slot_count": nslots,
        "by_class": dict(sorted(by_class.items())),
        "by_mnemonic": dict(sorted(by_mnemonic.items())),
        "spills": {
            "count": len(spills),
            "loads": sum(1 for s in spills if s["kind"] == "load"),
            "stores": sum(1 for s in spills if s["kind"] == "store"),
            "sites": spills,
        },
        "redundant_moves": {"count": len(uniq), "sites": uniq},
        "div_mod": {"count": len(divmod_sites), "sites": divmod_sites},
        "calls": {
            "count": len(calls),
            "syscall": sum(1 for c in calls if c["kind"] == "syscall"),
            "internal": sum(1 for c in calls if c["kind"] == "internal"),
            "unresolved": sum(1 for c in calls if c["kind"] == "unresolved"),
            "indirect": sum(1 for c in calls if c["kind"] == "indirect"),
            "sites": calls,
        },
    }


def _site(insn, kind):
    return {"pc": insn["pc"], "kind": kind, "text": insn["text"]}


def _redundant_block_copies(insns, jump_targets):
    """Flag consecutive duplicate movs and dead copies inside straight-line runs."""
    extra = []
    i = 0
    while i < len(insns):
        # Start a block at i; extend until control flow or a join target.
        block = [insns[i]]
        j = i + 1
        while j < len(insns):
            prev = insns[j - 1]
            cur = insns[j]
            if cur["pc"] in jump_targets:
                break
            if prev["class"] in ("jmp", "call", "exit") or prev["mnemonic"] in ("ja", "exit", "call", "callx"):
                break
            block.append(cur)
            j += 1
        extra.extend(_scan_block_copies(block))
        i = j if j > i else i + 1
    return extra


def _scan_block_copies(block):
    extra = []
    for a, b in zip(block, block[1:]):
        if (a["opcode"] == b["opcode"] and a["opcode"] in MOV_REG_OPS
                and a["dst"] == b["dst"] and a["src"] == b["src"]
                and a["form"] == "reg" and b["form"] == "reg"):
            extra.append(_site(b, "duplicate"))
    # Dead copy: mov rD, rS then rD written before any read, D != S.
    for idx, insn in enumerate(block):
        if insn["opcode"] not in MOV_REG_OPS or insn["form"] != "reg":
            continue
        dst, src = insn["dst"], insn["src"]
        if dst == src:
            continue
        dead = False
        for later in block[idx + 1:]:
            reads, writes = _reg_use(later)
            if dst in reads:
                break
            if dst in writes:
                dead = True
                break
        if dead:
            extra.append(_site(insn, "dead"))
    return extra


def _reg_use(insn):
    reads, writes = set(), set()
    form, m, d, s = insn["form"], insn["mnemonic"], insn["dst"], insn["src"]
    if form == "load":
        reads.add(s)
        writes.add(d)
    elif form == "store":
        reads.add(d)
        reads.add(s)
    elif form == "store-imm":
        reads.add(d)
    elif m == "lddw":
        writes.add(d)
    elif m in ("neg", "neg32", "le", "be"):
        reads.add(d)
        writes.add(d)
    elif insn["class"] == "alu":
        writes.add(d)
        if form == "reg":
            reads.add(s)
            if m not in ("mov", "mov32"):
                reads.add(d)
        elif m not in ("mov", "mov32"):
            reads.add(d)
    elif insn["class"] == "jmp" and m != "ja":
        reads.add(d)
        if form == "reg":
            reads.add(s)
    elif m == "call":
        # Internal calls clobber caller-saved regs; treat conservatively as a barrier.
        reads.update(range(1, 10))
        writes.update(range(0, 10))
    elif m == "callx":
        reads.add(insn.get("callx_reg", s))
        reads.update(range(1, 6))
        writes.update(range(0, 6))
    elif m == "exit":
        reads.add(0)
    return reads, writes


def analyze_elf(data: bytes, path: str | None = None, include_asm: bool = False) -> dict:
    image = parse_elf(data)
    insns = decode_text(image["text"], version=image["sbpf_version"], functions=image["functions"])
    diag = diagnose(insns)
    paths = analyze_paths(insns, start=image["entry_pc"])
    report = {
        "schema": SCHEMA,
        "path": path,
        "elf_bytes": image["elf_bytes"],
        "sha256": image["sha256"],
        "machine": image["machine"],
        "sbpf_flags": image["e_flags"],
        "sbpf_version": image["sbpf_version"],
        "entry_pc": image["entry_pc"],
        "text_bytes": image["text_bytes"],
        "text_offset": image["text_offset"],
        "text_source": image["text_source"],
        "instruction_count": diag["instruction_count"],
        "slot_count": diag["slot_count"],
        "by_class": diag["by_class"],
        "by_mnemonic": diag["by_mnemonic"],
        "cu": {
            "min": paths["cu_min"],
            "max": paths["cu_max"],
            "min_kind": paths["cu_min_kind"],
            "max_kind": paths["cu_max_kind"],
            "instruction_floor": paths["instruction_floor"],
            "loops": paths["loops"],
            "callx": paths["callx"],
            "path_kind": paths["path_kind"],
            "paths": paths["paths"],
            "min_path_pcs": paths["min_path"],
            "max_path_pcs": paths["max_path"],
            "max_reason": paths["max_reason"],
            "syscall_extra_cu": paths["syscall_extra_cu"],
            "unit": "1 CU per executed sBPF instruction; syscall extras are dynamic",
        },
        "spills": diag["spills"],
        "redundant_moves": diag["redundant_moves"],
        "div_mod": diag["div_mod"],
        "calls": diag["calls"],
        "notes": [
            "Static analysis of the shipped sBPF bytes; not a LiteSVM measurement.",
            "CU bounds count instructions on CFG paths from the entry.",
            "Syscall extra CU, CPI callee cost, and unbounded loops are dynamic.",
        ],
    }
    if include_asm:
        report["asm"] = [f"{i['pc']:4d}  {i['text']}" for i in insns]
    return report


def compare_reports(left: dict, right: dict) -> dict:
    def delta(a, b):
        if a is None or b is None:
            return None
        return b - a

    keys = (
        ("elf_bytes", left["elf_bytes"], right["elf_bytes"]),
        ("text_bytes", left["text_bytes"], right["text_bytes"]),
        ("instruction_count", left["instruction_count"], right["instruction_count"]),
        ("cu_min", left["cu"]["min"] if left["cu"]["min_kind"] == "static" else None,
         right["cu"]["min"] if right["cu"]["min_kind"] == "static" else None),
        ("cu_max", left["cu"]["max"] if left["cu"]["max_kind"] == "static" else None,
         right["cu"]["max"] if right["cu"]["max_kind"] == "static" else None),
        ("spills", left["spills"]["count"], right["spills"]["count"]),
        ("redundant_moves", left["redundant_moves"]["count"], right["redundant_moves"]["count"]),
        ("div_mod", left["div_mod"]["count"], right["div_mod"]["count"]),
        ("calls", left["calls"]["count"], right["calls"]["count"]),
    )
    return {
        "schema": COMPARE_SCHEMA,
        "left": left,
        "right": right,
        "delta": {name: delta(a, b) for name, a, b in keys},
        "notes": [
            "Delta is right minus left.",
            "A null CU delta means at least one side is unbounded, dynamic, or undecidable.",
        ],
    }


def format_report(report: dict, asm: bool = False) -> str:
    cu = report["cu"]
    lines = []
    title = report.get("path") or "sBPF ELF"
    lines.append(f"cu-report  {title}")
    lines.append(f"  ELF           {report['elf_bytes']} B   sha256 {report['sha256'][:16]}…")
    lines.append(f"  .text         {report['text_bytes']} B   {report['instruction_count']} instructions"
                 f"  ({report['text_source']})")
    lines.append(f"  CU min/max    {_fmt_cu(cu['min'], cu['min_kind'])} / {_fmt_cu(cu['max'], cu['max_kind'])}"
                 f"     floor {_fmt_cu(cu['instruction_floor']['cu'], cu['instruction_floor']['kind'])}")
    if cu["max_reason"]:
        lines.append(f"  CU note       {cu['max_reason']}")
    if cu["path_kind"] == "enumerated":
        costs = ", ".join(str(p["cu"]) for p in cu["paths"])
        lines.append(f"  paths         {len(cu['paths'])} static: {costs}")
    else:
        lines.append(f"  paths         {cu['path_kind']}")
    sp, mv, dm, cl = report["spills"], report["redundant_moves"], report["div_mod"], report["calls"]
    lines.append(f"  spills        {sp['count']}  ({sp['loads']} ldx / {sp['stores']} stx against r10)")
    lines.append(f"  copies        {mv['count']} redundant moves")
    lines.append(f"  div/mod       {dm['count']}")
    unresolved = cl.get("unresolved", 0)
    lines.append(f"  calls         {cl['count']}  ({cl['syscall']} syscall, {cl['internal']} internal, {cl['indirect']} callx, {unresolved} unresolved)")
    breakdown = "  ".join(f"{k} {v}" for k, v in sorted(report["by_mnemonic"].items(), key=lambda kv: (-kv[1], kv[0])))
    lines.append(f"  breakdown     {breakdown}")
    _append_sites(lines, "spill sites", sp["sites"])
    _append_sites(lines, "copy sites", mv["sites"])
    _append_sites(lines, "div/mod sites", dm["sites"])
    _append_sites(lines, "call sites", cl["sites"])
    lines.append("  static instruction CU; syscall extras are dynamic. Not a LiteSVM receipt.")
    if asm and report.get("asm"):
        lines.append("asm")
        lines.extend("  " + row for row in report["asm"])
    return "\n".join(lines) + "\n"


def format_compare(cmp: dict, asm: bool = False) -> str:
    left, right, delta = cmp["left"], cmp["right"], cmp["delta"]
    lines = [
        "cu-report compare",
        f"  left   {left.get('path') or left['sha256'][:16]}",
        f"  right  {right.get('path') or right['sha256'][:16]}",
        "",
        f"  {'':16} {'left':>10} {'right':>10} {'delta':>10}",
    ]
    rows = [
        ("ELF bytes", left["elf_bytes"], right["elf_bytes"], delta["elf_bytes"]),
        (".text bytes", left["text_bytes"], right["text_bytes"], delta["text_bytes"]),
        ("instructions", left["instruction_count"], right["instruction_count"], delta["instruction_count"]),
        ("CU min", _fmt_cu(left["cu"]["min"], left["cu"]["min_kind"]),
         _fmt_cu(right["cu"]["min"], right["cu"]["min_kind"]), delta["cu_min"]),
        ("CU max", _fmt_cu(left["cu"]["max"], left["cu"]["max_kind"]),
         _fmt_cu(right["cu"]["max"], right["cu"]["max_kind"]), delta["cu_max"]),
        ("spills", left["spills"]["count"], right["spills"]["count"], delta["spills"]),
        ("copies", left["redundant_moves"]["count"], right["redundant_moves"]["count"], delta["redundant_moves"]),
        ("div/mod", left["div_mod"]["count"], right["div_mod"]["count"], delta["div_mod"]),
        ("calls", left["calls"]["count"], right["calls"]["count"], delta["calls"]),
    ]
    for name, a, b, d in rows:
        lines.append(f"  {name:16} {_cell(a):>18} {_cell(b):>18} {_delta(d):>10}")
    lines.append("  delta = right - left. Static instruction CU; not a LiteSVM receipt.")
    if asm:
        for side in (left, right):
            lines.append(f"asm  {side.get('path') or side['sha256'][:16]}")
            for row in side.get("asm") or []:
                lines.append("  " + row)
    return "\n".join(lines) + "\n"


def _fmt_cu(value, kind):
    if value is None:
        return f"unbounded ({kind})" if kind == "unbounded" else f"n/a ({kind})"
    return f"{value} ({kind})"


def _cell(value):
    return "n/a" if value is None else str(value)


def _delta(value):
    if value is None:
        return "n/a"
    return f"{value:+d}"


def _append_sites(lines, title, sites, limit=8):
    if not sites:
        return
    lines.append(f"  {title}")
    for site in sites[:limit]:
        lines.append(f"    pc {site['pc']:<4d}  {site['kind']:<10} {site['text']}")
    if len(sites) > limit:
        lines.append(f"    … {len(sites) - limit} more")
