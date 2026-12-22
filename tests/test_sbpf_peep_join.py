"""Join-aware sBPF peephole analysis: synthetic CFG fixtures."""
from __future__ import annotations

import struct
import unittest

from compiler.sbpf_finance_wide import elf as compact_elf
from compiler.sbpf_peep import analyze_peepholes, build_cfg, find_peepholes, optimize_elf
from verify.cu_report import decode_text, parse_elf


def insn(op, dst=0, src=0, off=0, imm=0):
    return struct.pack("<BBhi", op, dst | (src << 4), off, imm)


def decode(code: bytes):
    image = parse_elf(compact_elf(code))
    return decode_text(image["text"], version=image["sbpf_version"], functions=image["functions"])


# Opcodes used below.
STXDW, LDXDW = 0x7B, 0x79
MOV, DIV_IMM = 0xBF, 0x37
JA, JEQ_IMM, EXIT = 0x05, 0x15, 0x95
MOV_IMM = 0xB7


class JoinAwarePeepTests(unittest.TestCase):
    def test_straight_line_store_reload_still_applies(self):
        code = b"".join([
            insn(STXDW, 10, 4, -24),
            insn(LDXDW, 4, 10, -24),
            insn(EXIT),
        ])
        findings = find_peepholes(decode(code))
        hit = next(item for item in findings if item["id"] == "store-reload-same")
        self.assertTrue(hit["apply"])
        self.assertEqual(hit["action"], "delete")

    def test_join_store_reload_applies_when_predecessors_agree(self):
        # Both sides store r4 to [r10-24], then join on the reload.
        # Jump target is pc+1+off.
        # pc: 0 jeq r1, 0, +2 -> pc 3
        #     1 stxdw [r10-24], r4
        #     2 ja +1 -> pc 4
        #     3 stxdw [r10-24], r4
        #     4 ldxdw r4, [r10-24]   # join from pc 2 and pc 3
        #     5 exit
        code = b"".join([
            insn(JEQ_IMM, 1, imm=0, off=2),
            insn(STXDW, 10, 4, -24),
            insn(JA, off=1),
            insn(STXDW, 10, 4, -24),
            insn(LDXDW, 4, 10, -24),
            insn(EXIT),
        ])
        insns = decode(code)
        cfg = build_cfg(insns)
        self.assertEqual(cfg["preds"][4], [2, 3])
        findings = find_peepholes(insns)
        hit = next(item for item in findings if item["id"] == "store-reload-same" and item["pc"] == 4)
        self.assertTrue(hit["apply"], hit)
        self.assertTrue(hit["join"])
        new, report = optimize_elf(compact_elf(code))
        self.assertGreaterEqual(report["removed_instructions"], 1)
        self.assertTrue(report["proof_recheck_required"])
        self.assertLess(len(new), len(compact_elf(code)))

    def test_join_store_reload_held_when_predecessors_disagree(self):
        # One path stores r4; the other jumps over the store onto the reload.
        # pc: 0 jeq r1, 0, +1 -> pc 2
        #     1 stxdw [r10-24], r4
        #     2 ldxdw r2, [r10-24]  # join from pc 0 and pc 1
        #     3 exit
        code = b"".join([
            insn(JEQ_IMM, 1, imm=0, off=1),
            insn(STXDW, 10, 4, -24),
            insn(LDXDW, 2, 10, -24),
            insn(EXIT),
        ])
        insns = decode(code)
        findings = find_peepholes(insns)
        hits = [item for item in findings if item["id"] == "store-reload-same"]
        self.assertTrue(hits)
        held = hits[0]
        self.assertFalse(held["apply"], held)
        self.assertEqual(held["predecessors"], [0, 1])
        self.assertIn("predecessors disagree", held["summary"])
        report = analyze_peepholes(compact_elf(code))
        self.assertTrue(any(not item["apply"] for item in report["held"]))

    def test_duplicate_reload_after_join_rewrites_when_slot_unchanged(self):
        # After a join-target load, a later reload of the same unchanged slot
        # reuses a live holder. r3 is overwritten by div, but r0 still holds
        # the value stored into [r10-24].
        # pc: 0 jeq r1, 0, +1 -> pc 2
        #     1 ja +0 -> pc 2
        #     2 stxdw [r10-24], r0
        #     3 ldxdw r3, [r10-24]
        #     4 div r3, 20
        #     5 ldxdw r2, [r10-24]
        #     6 exit
        code = b"".join([
            insn(JEQ_IMM, 1, imm=0, off=1),
            insn(JA, off=0),
            insn(STXDW, 10, 0, -24),
            insn(LDXDW, 3, 10, -24),
            insn(DIV_IMM, 3, imm=20),
            insn(LDXDW, 2, 10, -24),
            insn(EXIT),
        ])
        findings = find_peepholes(decode(code))
        dup = next(item for item in findings if item["id"] == "duplicate-reload")
        self.assertTrue(dup["apply"], dup)
        self.assertEqual(dup["action"], "replace-mov-reg")
        self.assertEqual(dup["replace_src"], 0)
        new, report = optimize_elf(compact_elf(code))
        self.assertTrue(report["proof_recheck_required"])
        rewritten = decode_text(
            parse_elf(new)["text"],
            version=parse_elf(new)["sbpf_version"],
            functions=parse_elf(new)["functions"],
        )
        texts = [item["text"] for item in rewritten]
        self.assertTrue(any(text.startswith("mov r2, r0") for text in texts), texts)

    def test_copy_back_join_applies_when_predecessors_agree(self):
        # Both paths emit mov r8, r2 before joining on mov r2, r8.
        # pc: 0 jeq +2 -> pc 3; 1 mov r8,r2; 2 ja +1 -> pc 4;
        #     3 mov r8,r2; 4 mov r2,r8; 5 exit
        code = b"".join([
            insn(JEQ_IMM, 1, imm=0, off=2),
            insn(MOV, 8, 2),
            insn(JA, off=1),
            insn(MOV, 8, 2),
            insn(MOV, 2, 8),
            insn(EXIT),
        ])
        findings = find_peepholes(decode(code))
        hit = next(item for item in findings if item["id"] == "copy-back")
        self.assertTrue(hit["apply"], hit)
        self.assertTrue(hit["join"])

    def test_copy_back_join_held_when_predecessors_disagree(self):
        # One path copies r8 from r2; the other jumps straight to the restore.
        # pc: 0 jeq +1 -> pc 2; 1 mov r8, r2; 2 mov r2, r8; 3 exit
        code = b"".join([
            insn(JEQ_IMM, 1, imm=0, off=1),
            insn(MOV, 8, 2),
            insn(MOV, 2, 8),
            insn(EXIT),
        ])
        findings = find_peepholes(decode(code))
        hit = next(item for item in findings if item["id"] == "copy-back")
        self.assertFalse(hit["apply"], hit)
        self.assertIn("predecessors disagree", hit["summary"])
        self.assertTrue(hit["predecessors"])

    def test_duplicate_reload_kept_when_no_live_holder_remains(self):
        # After the first load, both the load dest and the original store
        # register are overwritten, so the later reload must stay.
        code = b"".join([
            insn(STXDW, 10, 0, -24),
            insn(LDXDW, 3, 10, -24),
            insn(MOV_IMM, 3, imm=1),
            insn(MOV_IMM, 0, imm=2),
            insn(LDXDW, 2, 10, -24),
            insn(EXIT),
        ])
        findings = find_peepholes(decode(code))
        self.assertFalse(any(item["id"] == "duplicate-reload" and item["pc"] == 4
                             for item in findings))
        new, _ = optimize_elf(compact_elf(code))
        rewritten = decode_text(
            parse_elf(new)["text"],
            version=parse_elf(new)["sbpf_version"],
            functions=parse_elf(new)["functions"],
        )
        texts = [item["text"] for item in rewritten]
        self.assertIn("ldxdw r2, [r10-24]", texts)

    def test_jump_offsets_preserved_after_join_rewrite(self):
        code = b"".join([
            insn(JEQ_IMM, 1, imm=0, off=2),
            insn(STXDW, 10, 4, -24),
            insn(JA, off=1),
            insn(STXDW, 10, 4, -24),
            insn(LDXDW, 4, 10, -24),
            insn(MOV_IMM, 0, imm=0),
            insn(EXIT),
        ])
        new, report = optimize_elf(compact_elf(code))
        self.assertTrue(report["applied"])
        image = parse_elf(new)
        insns = decode_text(image["text"], version=image["sbpf_version"],
                            functions=image["functions"])
        # Every remaining jump still lands on a decoded instruction.
        pcs = {item["pc"] for item in insns}
        for item in insns:
            if item["class"] == "jmp" or item["mnemonic"] == "ja":
                target = item["pc"] + 1 + item["off"]
                self.assertIn(target, pcs, item)


class LimbSplitAuditTests(unittest.TestCase):
    def test_detects_lddw_2_32_div_mod_mul(self):
        from verify.rootbit_audit import audit
        import tempfile
        from pathlib import Path
        # lddw r9, 0x100000000; div r3, r9; mod r4, r9; mul r5, r9; exit  # pragma: allowlist secret
        lddw = struct.pack("<BBhi", 0x18, 9, 0, 0) + struct.pack("<BBhi", 0, 0, 0, 1)
        code = b"".join([
            lddw,
            insn(0x3F, 3, 9),  # div r3, r9
            insn(0x9F, 4, 9),  # mod r4, r9
            insn(0x2F, 5, 9),  # mul r5, r9
            insn(EXIT),
        ])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "limb.so"
            path.write_bytes(compact_elf(code))
            report = audit(elf_path=path)
        hits = [item for item in report["findings"] if item["id"] == "limb-split-div"]
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["count"], 3)
        self.assertEqual(hits[0]["pc"], 0)
        self.assertEqual(hits[0]["use_pcs"], [2, 3, 4])
        self.assertIn("rsh 32", hits[0]["fix"])

    def test_shift_mask_limb_split_is_not_flagged(self):
        from verify.rootbit_audit import audit
        import tempfile
        from pathlib import Path
        code = b"".join([
            insn(0xBF, 3, 2),     # mov r3, r2
            insn(0x77, 3, imm=32),  # rsh r3, 32
            insn(0x57, 2, imm=-1),  # and r2, 0xffffffff (imm is signed 32)
            insn(EXIT),
        ])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "shift.so"
            path.write_bytes(compact_elf(code))
            report = audit(elf_path=path)
        self.assertFalse(any(item["id"] == "limb-split-div" for item in report["findings"]))


if __name__ == "__main__":
    unittest.main()
