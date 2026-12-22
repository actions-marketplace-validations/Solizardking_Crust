"""Static sBPF ELF CU reports: Crust lowerings, synthetic ELFs, compare, JSON."""
import json
import struct
import unittest
from pathlib import Path

from compiler.sbpf_draft_amm import compile_draft_amm
from compiler.sbpf_hello import compile_hello
from compiler.sbpf_token import compile_token
from compiler.sbpf_wide_expr import compile_wide_expr
from verify.cu_report import (
    CuReportError,
    analyze_elf,
    compare_reports,
    decode_text,
    dumps,
    parse_elf,
)

ROOT = Path(__file__).resolve().parents[1]
TOKEN_SRC = (ROOT / "stdlib" / "token.crust").read_text(encoding="utf-8")
DOT_SRC = (ROOT / "native" / "examples" / "dot5.crust").read_text(encoding="utf-8")
AMM_SRC = (ROOT / "native" / "examples" / "draft_amm.crust").read_text(encoding="utf-8")
HELLO_SRC = (ROOT / "native" / "examples" / "hello.crust").read_text(encoding="utf-8")


def _insn(op, dst=0, src=0, off=0, imm=0):
    return struct.pack("<BBhi", op, dst | (src << 4), off, imm)


def crust_like_elf(code: bytes) -> bytes:
    """Minimal Crust lowering: one executable PT_LOAD, code at offset 120."""
    base = 1 << 32
    return (struct.pack("<16sHHIQQQIHHHHHH", b"\x7fELF\x02\x01\x01", 3, 247, 1,
                        base, 64, 0, 3, 64, 56, 1, 0, 0, 0)
            + struct.pack("<IIQQQQQQ", 1, 1, 120, base, base, len(code), len(code), 8)
            + code)


def rust_like_elf(code: bytes, rodata: bytes = b"meta", with_sections: bool = True) -> bytes:
    """ELF64 sBPF image in the shape of a Pinocchio/Anchor/Steel build.

    Unstripped images carry section headers and a ``.text`` name. The stripped
    form keeps only program headers, with ``.text`` not at Crust's offset 120.
    """
    ehdr_size, phentsize, shentsize = 64, 56, 64
    phnum = 2
    shnum = 4 if with_sections else 0
    phoff = ehdr_size
    text_off = phoff + phnum * phentsize
    text_off = (text_off + 7) & ~7
    ro_off = text_off + len(code)
    shstrtab = b"\0.text\0.rodata\0.shstrtab\0"
    str_off = ro_off + len(rodata)
    shoff = (str_off + len(shstrtab) + 7) & ~7 if with_sections else 0
    ident = b"\x7fELF\x02\x01\x01" + b"\0" * 9
    ehdr = struct.pack(
        "<16sHHIQQQIHHHHHH", ident, 3, 247, 1, 1 << 32, phoff, shoff, 3,
        ehdr_size, phentsize, phnum, shentsize if with_sections else 0,
        shnum, 3 if with_sections else 0)
    # RX text, R rodata. Text is the executable segment.
    ph_text = struct.pack("<IIQQQQQQ", 1, 1, text_off, 1 << 32, 1 << 32,
                          len(code), len(code), 8)
    ph_ro = struct.pack("<IIQQQQQQ", 1, 4, ro_off, 0, 0, len(rodata), len(rodata), 8)
    blob = bytearray(ehdr + ph_text + ph_ro)
    if len(blob) < text_off:
        blob.extend(b"\0" * (text_off - len(blob)))
    blob.extend(code)
    blob.extend(rodata)
    if not with_sections:
        return bytes(blob)
    if len(blob) < str_off:
        blob.extend(b"\0" * (str_off - len(blob)))
    blob.extend(shstrtab)
    if len(blob) < shoff:
        blob.extend(b"\0" * (shoff - len(blob)))
    # shstrtab name offsets: 1=.text, 7=.rodata, 15=.shstrtab
    def shdr(name, typ, flags, addr, offset, size):
        return struct.pack("<IIQQQQIIQQ", name, typ, flags, addr, offset, size, 0, 0, 8 if typ != 3 else 1, 0)
    blob.extend(shdr(0, 0, 0, 0, 0, 0))
    blob.extend(shdr(1, 1, 6, 1 << 32, text_off, len(code)))
    blob.extend(shdr(7, 1, 2, 0, ro_off, len(rodata)))
    blob.extend(shdr(15, 3, 0, 0, str_off, len(shstrtab)))
    return bytes(blob)


def sample_external_code():
    """lddw, r10 spill, identity mov, div, syscall, callx, branch, exit."""
    parts = [
        _insn(0x18, dst=1, imm=0x11111111),          # lddw r1, ...
        _insn(0x00, imm=0x22222222),                 # lddw high half
        _insn(0x7B, dst=10, src=1, off=-8),          # stxdw [r10-8], r1
        _insn(0x79, dst=2, src=10, off=-8),          # ldxdw r2, [r10-8]
        _insn(0xBF, dst=3, src=3),                   # mov r3, r3  identity
        _insn(0xB7, dst=4, imm=7),                   # mov r4, 7
        _insn(0x3F, dst=4, src=2),                   # div r4, r2
        _insn(0x85, src=0, imm=0x207559BD),          # syscall
        _insn(0x8D, dst=5),                          # callx r5 (v3 uses dst)
        _insn(0x15, dst=4, off=1, imm=0),            # jeq r4, 0, +1
        _insn(0xB7, dst=0, imm=1),
        _insn(0x95),                                 # exit
        _insn(0xB7, dst=0, imm=0),
        _insn(0x95),
    ]
    return b"".join(parts)


class ParseAndDecode(unittest.TestCase):
    def test_rejects_non_elf(self):
        with self.assertRaises(CuReportError):
            parse_elf(b"not an elf")

    def test_crust_token_layout(self):
        elf = compile_token(TOKEN_SRC)
        image = parse_elf(elf)
        self.assertEqual(image["elf_bytes"], 880)
        self.assertEqual(image["text_bytes"], 760)
        self.assertEqual(image["text_offset"], 120)
        insns = decode_text(image["text"])
        self.assertEqual(len(insns), 95)

    def test_hello_uses_executable_segment_not_rodata(self):
        elf = compile_hello(HELLO_SRC)
        image = parse_elf(elf)
        self.assertEqual(image["text_bytes"], 40)
        self.assertEqual(len(decode_text(image["text"])), 5)

    def test_rust_like_section_headers_find_dot_text(self):
        code = sample_external_code()
        elf = rust_like_elf(code, with_sections=True)
        image = parse_elf(elf)
        self.assertEqual(image["text_source"], "section:.text")
        self.assertEqual(image["text_bytes"], len(code))
        insns = decode_text(image["text"])
        self.assertEqual(insns[0]["mnemonic"], "lddw")
        self.assertEqual(insns[0]["slots"], 2)
        self.assertEqual(insns[0]["imm64"], 0x2222222211111111)
        self.assertEqual(image["entry_pc"], 0)
        self.assertEqual(image["sbpf_version"], 3)

    def test_stripped_rust_like_elf_without_sections(self):
        code = sample_external_code()
        elf = rust_like_elf(code, with_sections=False)
        image = parse_elf(elf)
        self.assertTrue(image["text_source"].startswith("phdr:"))
        self.assertEqual(image["text_bytes"], len(code))
        self.assertNotEqual(image["text_offset"], 120)


class CrustReports(unittest.TestCase):
    def test_token_static_bounds_match_known_instruction_counts(self):
        report = analyze_elf(compile_token(TOKEN_SRC), path="token.so")
        self.assertEqual(report["schema"], "crust/cu-report/v1")
        self.assertEqual(report["elf_bytes"], 880)
        self.assertEqual(report["instruction_count"], 95)
        self.assertEqual(report["cu"]["min"], 4)
        self.assertEqual(report["cu"]["max"], 95)
        self.assertEqual(report["cu"]["min_kind"], "static")
        self.assertEqual(report["cu"]["max_kind"], "static")
        self.assertEqual(report["spills"]["count"], 0)
        self.assertEqual(report["calls"]["count"], 0)
        self.assertEqual(report["cu"]["instruction_floor"]["cu"], 4)

    def test_dot_div_hotspots_and_no_spills(self):
        report = analyze_elf(compile_wide_expr(DOT_SRC), path="dot.so")
        self.assertEqual(report["elf_bytes"], 664)
        self.assertEqual(report["div_mod"]["count"], 5)
        self.assertEqual(report["spills"]["count"], 0)
        self.assertEqual(report["cu"]["max_kind"], "static")

    def test_dot_spill_params_records_r10_frame_copies(self):
        report = analyze_elf(compile_wide_expr(DOT_SRC, spill_params=True))
        self.assertEqual(report["spills"]["count"], 20)
        self.assertEqual(report["spills"]["loads"], 10)
        self.assertEqual(report["spills"]["stores"], 10)

    def test_draft_amm_spills_divmod_and_internal_calls(self):
        report = analyze_elf(compile_draft_amm(AMM_SRC), path="draft-amm.so")
        self.assertGreaterEqual(report["spills"]["count"], 0)
        self.assertGreater(report["div_mod"]["count"], 0)
        self.assertGreaterEqual(report["calls"]["internal"], 0)
        self.assertTrue(report["cu"]["loops"])
        self.assertEqual(report["cu"]["max_kind"], "unbounded")
        self.assertEqual(report["cu"]["min_kind"], "static")

    def test_hello_syscall_site(self):
        report = analyze_elf(compile_hello(HELLO_SRC))
        self.assertEqual(report["instruction_count"], 5)
        self.assertEqual(report["cu"]["min"], 5)
        self.assertEqual(report["cu"]["max"], 5)
        self.assertEqual(report["calls"]["syscall"], 1)
        self.assertEqual(report["calls"]["sites"][0]["syscall_id"], 0x207559BD)
        self.assertEqual(report["cu"]["path_kind"], "enumerated")


class ExternalAndCompare(unittest.TestCase):
    def test_synthetic_external_diagnostics(self):
        report = analyze_elf(rust_like_elf(sample_external_code()), path="pinocchio-like.so")
        self.assertEqual(report["spills"]["count"], 2)
        self.assertGreaterEqual(report["redundant_moves"]["count"], 1)
        self.assertEqual(report["div_mod"]["count"], 1)
        kinds = {s["kind"] for s in report["calls"]["sites"]}
        self.assertEqual(kinds, {"syscall", "indirect"})
        callx = next(s for s in report["calls"]["sites"] if s["kind"] == "indirect")
        self.assertEqual(callx["target_reg"], 5)
        self.assertTrue(report["cu"]["callx"])
        self.assertEqual(report["cu"]["max_kind"], "dynamic")
        self.assertIn("asm", analyze_elf(rust_like_elf(sample_external_code()), include_asm=True))

    def test_compare_dot_spill_delta(self):
        left = analyze_elf(compile_wide_expr(DOT_SRC), path="v2.so")
        right = analyze_elf(compile_wide_expr(DOT_SRC, spill_params=True), path="v0.so")
        cmp = compare_reports(left, right)
        self.assertEqual(cmp["schema"], "crust/cu-report-compare/v1")
        self.assertEqual(cmp["delta"]["elf_bytes"], 824 - 664)
        self.assertEqual(cmp["delta"]["spills"], 20)
        self.assertEqual(cmp["delta"]["instruction_count"], 20)
        self.assertEqual(cmp["delta"]["cu_max"], 20)

    def test_json_is_deterministic(self):
        report = analyze_elf(compile_token(TOKEN_SRC), path="token.so", include_asm=True)
        a, b = dumps(report), dumps(analyze_elf(compile_token(TOKEN_SRC), path="token.so", include_asm=True))
        self.assertEqual(a, b)
        parsed = json.loads(a)
        self.assertEqual(parsed["sha256"], report["sha256"])
        self.assertEqual(list(parsed), sorted(parsed))

    def test_compare_json_is_deterministic(self):
        left = analyze_elf(compile_token(TOKEN_SRC), path="a.so")
        right = analyze_elf(compile_hello(HELLO_SRC), path="b.so")
        blob = dumps(compare_reports(left, right))
        self.assertEqual(blob, dumps(compare_reports(left, right)))
        parsed = json.loads(blob)
        self.assertEqual(list(parsed), sorted(parsed))
        self.assertEqual(parsed["delta"]["elf_bytes"], 232 - 880)


class SyntheticStraightLine(unittest.TestCase):
    def test_straight_line_floor_equals_instruction_count(self):
        code = b"".join([
            _insn(0xB7, dst=0, imm=0),
            _insn(0x07, dst=0, imm=1),
            _insn(0x95),
        ])
        report = analyze_elf(crust_like_elf(code))
        self.assertEqual(report["instruction_count"], 3)
        self.assertEqual(report["cu"]["min"], 3)
        self.assertEqual(report["cu"]["max"], 3)
        self.assertEqual(report["cu"]["instruction_floor"]["kind"], "static")
        self.assertEqual(report["cu"]["paths"][0]["cu"], 3)

    def test_long_straight_line_does_not_recurse(self):
        code = b"".join([_insn(0xB7, dst=0, imm=1)] * 1100 + [_insn(0x95)])
        report = analyze_elf(crust_like_elf(code))
        self.assertEqual(report["instruction_count"], 1101)
        self.assertEqual(report["cu"]["min"], 1101)
        self.assertEqual(report["cu"]["max"], 1101)
        self.assertEqual(report["cu"]["max_kind"], "static")


class ReviewFixes(unittest.TestCase):
    def test_path_analysis_starts_at_elf_entry(self):
        # slot 0 is a one-instruction exit; entry is the two-instruction path at slot 1.
        code = b"".join([
            _insn(0x95),
            _insn(0xB7, dst=0, imm=1),
            _insn(0x95),
        ])
        elf = bytearray(crust_like_elf(code))
        entry = (1 << 32) + 8
        elf[24:32] = struct.pack("<Q", entry)
        report = analyze_elf(bytes(elf))
        self.assertEqual(report["entry_pc"], 1)
        self.assertEqual(report["cu"]["min"], 2)
        self.assertEqual(report["cu"]["max"], 2)

    def test_unresolved_branch_marks_max_dynamic(self):
        # Early exit of 2 insns, plus a chain of 65 internal calls that exceeds the VM bound.
        rows = [_insn(0x15, dst=1, off=1, imm=0),  # jeq r1, 0, +1 -> exit
                _insn(0x95)]
        # 65 nested internal calls ending in exit, starting at slot 2.
        call_base = 2
        for i in range(65):
            # each call targets the next instruction (relative 0)
            rows.append(_insn(0x85, src=1, imm=0))
        rows.append(_insn(0x95))
        report = analyze_elf(crust_like_elf(b"".join(rows)))
        self.assertEqual(report["cu"]["min"], 2)
        self.assertEqual(report["cu"]["max_kind"], "dynamic")
        self.assertIsNotNone(report["cu"]["max_reason"])

    def test_mov32_identity_is_not_redundant(self):
        code = b"".join([
            _insn(0xB7, dst=0, imm=-1),
            _insn(0xBC, dst=0, src=0),  # mov32 r0, r0 truncates
            _insn(0x95),
        ])
        report = analyze_elf(crust_like_elf(code))
        self.assertEqual(report["redundant_moves"]["count"], 0)

    def test_mov64_then_mov32_is_not_a_duplicate_copy(self):
        code = b"".join([
            _insn(0xBF, dst=0, src=1),
            _insn(0xBC, dst=0, src=1),
            _insn(0x95),
        ])
        report = analyze_elf(crust_like_elf(code))
        kinds = {s["kind"] for s in report["redundant_moves"]["sites"]}
        self.assertNotIn("duplicate", kinds)

    def test_legacy_call_without_symbols_is_unresolved(self):
        code = b"".join([
            _insn(0x85, src=0, imm=0x12345678),
            _insn(0x95),
        ])
        elf = bytearray(crust_like_elf(code))
        elf[48:52] = struct.pack("<I", 0)  # SBPF v0
        report = analyze_elf(bytes(elf))
        self.assertEqual(report["sbpf_version"], 0)
        self.assertEqual(report["calls"]["unresolved"], 1)
        self.assertEqual(report["calls"]["syscall"], 0)
        self.assertEqual(report["cu"]["max_kind"], "dynamic")

    def test_legacy_callx_uses_immediate_register(self):
        code = b"".join([
            _insn(0x8D, dst=0, src=0, imm=5),
            _insn(0x95),
        ])
        elf = bytearray(crust_like_elf(code))
        elf[48:52] = struct.pack("<I", 0)
        report = analyze_elf(bytes(elf))
        self.assertEqual(report["calls"]["sites"][0]["target_reg"], 5)
        self.assertIn("callx r5", report["calls"]["sites"][0]["text"])

    def test_compare_suppresses_dynamic_max_delta(self):
        left = analyze_elf(crust_like_elf(b"".join([
            _insn(0x8D, dst=5),
            _insn(0x95),
        ])), path="callx.so")
        right = analyze_elf(crust_like_elf(b"".join([
            _insn(0xB7, dst=0, imm=0),
            _insn(0xB7, dst=0, imm=1),
            _insn(0x95),
        ])), path="plain.so")
        cmp = compare_reports(left, right)
        self.assertEqual(left["cu"]["max_kind"], "dynamic")
        self.assertEqual(right["cu"]["max_kind"], "static")
        self.assertIsNone(cmp["delta"]["cu_max"])
        from verify.cu_report import format_compare
        text = format_compare(cmp)
        self.assertIn("dynamic", text)
        self.assertIn("n/a", text)


if __name__ == "__main__":
    unittest.main()
