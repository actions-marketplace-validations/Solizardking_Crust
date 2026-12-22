"""Tests for kb.py (stdlib unittest)."""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import kb  # noqa: E402


def run_cli(*args, root=None):
    cmd = [sys.executable, str(HERE / "kb.py")]
    if root is not None:
        cmd += ["--root", str(root)]
    cmd += list(args)
    return subprocess.run(cmd, capture_output=True, text=True)


def row_ids(stdout):
    ids = []
    for line in stdout.splitlines():
        if line.startswith("- `"):
            ids.append(line.split("`")[1])
    return ids


class KBCopy(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="crust-kb-test-"))
        self.root = self.tmp / "kb"
        shutil.copytree(HERE, self.root, ignore=shutil.ignore_patterns("__pycache__", "handovers"))
        (self.root / "handovers").mkdir(exist_ok=True)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def lesson(self, name):
        return self.root / "learnings" / name

    def assertInvalid(self, needle):
        errors, _, _ = kb.validate(self.root)
        self.assertTrue(errors, "validate unexpectedly passed")
        self.assertTrue(any(needle in e for e in errors), f"{needle!r} not in {errors}")
        p = run_cli("validate", root=self.root)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)


class SearchTests(unittest.TestCase):
    def test_offline_cargo(self):
        p = run_cli("search", "offline cargo")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(row_ids(p.stdout), ["offline-cargo-registry-blocker"])

    def test_exact_elf(self):
        p = run_cli("search", "exact-ELF")
        self.assertEqual(p.returncode, 0, p.stderr)
        ids = row_ids(p.stdout)
        self.assertIn("lean-exact-elf-vs-model", ids)
        self.assertTrue(set(ids) <= {"lean-exact-elf-vs-model", "four-stage-separation"}, ids)

    def test_proxy_ip(self):
        p = run_cli("search", "proxy IP")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(row_ids(p.stdout), ["hub-auth-and-proxy-ip"])

    def test_search_reads_index_only(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            shutil.copy(HERE / "INDEX.md", root / "INDEX.md")  # no learnings/ dir at all
            matches, errors = kb.search_index(root, "proxy IP")
            self.assertEqual([m["id"] for m in matches], ["hub-auth-and-proxy-ip"])
            self.assertEqual(errors, [])

    def test_open_respects_max(self):
        p = run_cli("search", "crust", "--open", "--max", "2")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertLessEqual(p.stdout.count("===== learnings/"), 2)
        p = run_cli("search", "crust", "--max", "6")
        self.assertEqual(p.returncode, 2)

    def test_no_match(self):
        p = run_cli("search", "zzzz-no-such-term")
        self.assertEqual(p.returncode, 1)


class ValidateTests(KBCopy):
    def test_repo_passes(self):
        errors, n_idx, n_files = kb.validate(HERE)
        self.assertEqual(errors, [])
        self.assertEqual(n_idx, n_files)
        self.assertTrue(6 <= n_files <= 8, n_files)
        p = run_cli("validate")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)

    def test_copy_passes(self):
        self.assertEqual(kb.validate(self.root)[0], [])

    def test_missing_frontmatter_field(self):
        f = self.lesson("lean-exact-elf-vs-model.md")
        lines = [l for l in f.read_text().split("\n") if not l.startswith("evidence:")]
        f.write_text("\n".join(lines))
        self.assertInvalid("missing or empty frontmatter field 'evidence'")

    def test_missing_verified_at(self):
        f = self.lesson("four-stage-separation.md")
        f.write_text("\n".join(l for l in f.read_text().split("\n") if not l.startswith("verified_at:")))
        self.assertInvalid("missing or empty frontmatter field 'verified_at'")

    def test_bad_verified_at(self):
        f = self.lesson("four-stage-separation.md")
        f.write_text(f.read_text().replace("verified_at: 2026-12-21", "verified_at: yesterday"))
        self.assertInvalid("is not a YYYY-MM-DD date")

    def test_no_frontmatter(self):
        f = self.lesson("hub-auth-and-proxy-ip.md")
        f.write_text("# no frontmatter\n")
        self.assertInvalid("missing frontmatter")

    def test_confidence_rejected(self):
        f = self.lesson("hub-auth-and-proxy-ip.md")
        f.write_text(f.read_text().replace("saves:", "confidence: 0.9\nsaves:", 1))
        self.assertInvalid("'confidence' is not allowed")

    def test_unknown_category(self):
        f = self.lesson("target-classification-before-benchmarks.md")
        f.write_text(f.read_text().replace("category: targets", "category: gotcha"))
        self.assertInvalid("unknown category 'gotcha'")

    def test_unknown_scope(self):
        f = self.lesson("target-classification-before-benchmarks.md")
        f.write_text(f.read_text().replace("scope: native-sbpf-v3", "scope: alle"))
        self.assertInvalid("unknown scope 'alle'")

    def test_missing_index_entry_orphan_lesson(self):
        idx = self.root / "INDEX.md"
        idx.write_text("".join(l for l in idx.read_text().splitlines(True) if "hub-auth-and-proxy-ip" not in l))
        self.assertInvalid("orphan lesson")

    def test_index_entry_without_lesson(self):
        self.lesson("hub-auth-and-proxy-ip.md").unlink()
        self.assertInvalid("missing lesson")

    def test_merged_index_lines(self):
        idx = self.root / "INDEX.md"
        text = idx.read_text()
        lines = text.split("\n")
        i = next(n for n, l in enumerate(lines) if l.startswith("- `four-stage"))
        lines[i] = lines[i] + lines[i + 1]  # drop the newline between two rows
        del lines[i + 1]
        idx.write_text("\n".join(lines))
        self.assertInvalid("merged index lines")

    def test_missing_trailing_newline(self):
        idx = self.root / "INDEX.md"
        idx.write_text(idx.read_text().rstrip("\n"))
        self.assertInvalid("does not end with a newline")

    def test_category_mismatch(self):
        idx = self.root / "INDEX.md"
        idx.write_text(idx.read_text().replace("| toolchain | ctc1-preview |", "| safety | ctc1-preview |"))
        self.assertInvalid("differs from frontmatter")


class HandoverTests(KBCopy):
    def test_three_appends_no_duplication(self):
        for n in ("first entry", "second entry", "third entry"):
            p = run_cli("append-handover", "hub", n, root=self.root)
            self.assertEqual(p.returncode, 0, p.stderr)
        text = (self.root / "handovers" / "hub.stand.md").read_text()
        entries = [l for l in text.splitlines() if l.startswith("- ")]
        self.assertEqual(len(entries), 3, text)
        for n in ("first entry", "second entry", "third entry"):
            self.assertEqual(text.count(n), 1, text)
        self.assertEqual(text.count("# Handover: hub"), 1)
        self.assertTrue(entries[0].endswith("first entry") and entries[2].endswith("third entry"))
        self.assertTrue(text.endswith("\n"))

    def test_direct_api_appends(self):
        for i in range(5):
            kb.append_handover(self.root, "kb", f"entry {i}")
        text = (self.root / "handovers" / "kb.stand.md").read_text()
        self.assertEqual(len([l for l in text.splitlines() if l.startswith("- ")]), 5)

    def test_rejects_traversal(self):
        outside = self.tmp / "evil.stand.md"
        for area in ("../evil", "../../evil", "..", "a/../../evil", "/tmp/evil", "Hub", "a.b", ""):
            p = run_cli("append-handover", area, "x", root=self.root)
            self.assertEqual(p.returncode, 2, f"{area!r}: {p.stdout}{p.stderr}")
            with self.assertRaises(ValueError):
                kb.append_handover(self.root, area, "x")
        self.assertFalse(outside.exists())
        self.assertFalse((self.root / "evil.stand.md").exists())
        self.assertEqual(list((self.root / "handovers").glob("*.stand.md")), [])

    def test_rejects_symlink(self):
        victim = self.tmp / "victim.txt"
        victim.write_text("keep\n")
        (self.root / "handovers" / "link.stand.md").symlink_to(victim)
        p = run_cli("append-handover", "link", "x", root=self.root)
        self.assertEqual(p.returncode, 2)
        self.assertEqual(victim.read_text(), "keep\n")

    def test_rejects_empty_text(self):
        p = run_cli("append-handover", "hub", "   ", root=self.root)
        self.assertEqual(p.returncode, 2)


# ------------------------------------------------------------------ retro

import datetime
import hashlib
import json
import os


def snapshot(base):
    """SHA-256 of every file (and symlink target) plus the directory listing."""
    snap = {}
    for dirpath, dirnames, filenames in os.walk(base):
        rel_dir = os.path.relpath(dirpath, base)
        snap["dir:" + rel_dir] = sorted(dirnames + filenames)
        for name in filenames:
            p = Path(dirpath) / name
            rel = os.path.relpath(p, base)
            if p.is_symlink():
                snap[rel] = "symlink:" + os.readlink(p)
            else:
                snap[rel] = hashlib.sha256(p.read_bytes()).hexdigest()
    return snap


def run_cli_nobc(*args, root=None):
    cmd = [sys.executable, "-B", str(HERE / "kb.py")]
    if root is not None:
        cmd += ["--root", str(root)]
    cmd += list(args)
    return subprocess.run(cmd, capture_output=True, text=True)


class RetroRepo(unittest.TestCase):
    """A fake repo: <tmp>/repo/{studio,docs,...} + <tmp>/repo/council (KB copy)."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="crust-kb-retro-"))
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        (self.repo / ".git").mkdir()
        for d in ("studio", "docs"):
            (self.repo / d).mkdir()
        (self.repo / "studio" / "hub.py").write_text("# hub\n")
        (self.repo / "studio" / "__main__.py").write_text("# main\n")
        (self.repo / "docs" / "language.md").write_text("# language\n")
        for f in ("DEVELOPER-PREVIEW.md", "lean-toolchain", "test_studio_hub.py",
                  "test_studio.py", "test_security_hardening.py"):
            (self.repo / f).write_text("x\n")
        self.root = self.repo / "council"
        shutil.copytree(HERE, self.root, ignore=shutil.ignore_patterns("__pycache__", "handovers"))
        (self.root / "handovers").mkdir(exist_ok=True)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def set_evidence(self, lesson, evidence):
        f = self.root / "learnings" / lesson
        lines = f.read_text().split("\n")
        lines = [f"evidence: {evidence}" if l.startswith("evidence:") else l for l in lines]
        f.write_text("\n".join(lines))

    def retro_json(self, *args):
        p = run_cli_nobc("retro", "--json", *args, root=self.root)
        return p, json.loads(p.stdout)

    def lesson_report(self, data, lid):
        return next(l for l in data["lessons"] if l["id"] == lid)


class RetroRepoTests(RetroRepo):
    def test_clean_fake_repo(self):
        p, data = self.retro_json("--as-of", "2026-12-21")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(data["flagged"], 0)
        self.assertEqual(data["evidence_root"], "repo")

    def test_cited_file_absent(self):
        (self.repo / "studio" / "hub.py").unlink()
        p, data = self.retro_json("--as-of", "2026-12-21")
        self.assertEqual(p.returncode, 1)
        rep = self.lesson_report(data, "hub-auth-and-proxy-ip")
        self.assertIn("missing_evidence_path", rep["flags"])
        self.assertEqual(rep["missing_evidence_paths"], ["studio/hub.py"])
        self.assertTrue(any("Update or replace missing evidence path studio/hub.py" in a
                            for a in rep["proposed_actions"]))
        self.assertEqual(data["flagged"], 1)

    def test_cited_root_file_absent(self):
        (self.repo / "DEVELOPER-PREVIEW.md").unlink()
        p, data = self.retro_json("--as-of", "2026-12-21")
        self.assertEqual(p.returncode, 1)
        rep = self.lesson_report(data, "lean-exact-elf-vs-model")
        self.assertEqual(rep["missing_evidence_paths"], ["DEVELOPER-PREVIEW.md"])

    def test_extensionless_root_entry_recognized_while_present(self):
        p, data = self.retro_json("--as-of", "2026-12-21")
        rep = self.lesson_report(data, "lean-exact-elf-vs-model")
        self.assertIn("lean-toolchain", rep["evidence_paths"])
        # Known limitation: once deleted, a bare extensionless name cannot be
        # told apart from prose, so it is not reported as missing.
        (self.repo / "lean-toolchain").unlink()
        p, data = self.retro_json("--as-of", "2026-12-21")
        rep = self.lesson_report(data, "lean-exact-elf-vs-model")
        self.assertNotIn("lean-toolchain", rep["evidence_paths"])
        self.assertEqual(rep["missing_evidence_paths"], [])

    def test_lesson_cites_nonexistent_path(self):
        self.set_evidence("four-stage-separation.md", "checked studio/nonexistent.py and docs/language.md")
        p, data = self.retro_json("--as-of", "2026-12-21")
        self.assertEqual(p.returncode, 1)
        rep = self.lesson_report(data, "four-stage-separation")
        self.assertEqual(rep["missing_evidence_paths"], ["studio/nonexistent.py"])
        self.assertEqual(rep["evidence_paths"], ["studio/nonexistent.py", "docs/language.md"])
        text = run_cli_nobc("retro", "--as-of", "2026-12-21", root=self.root)
        self.assertIn("studio/nonexistent.py", text.stdout)
        self.assertIn("propose:", text.stdout)

    def test_urls_external_and_abstract_not_flagged(self):
        self.set_evidence(
            "four-stage-separation.md",
            "https://github.com/Solizardking/Crust/blob/main/studio/missing.py "
            "and /tmp/run/studio/missing.py and ~/.cargo/registry/studio/missing.py "
            "and crust-onboarding-notes/RECORD.md and kevkaseeker-source/ai-council-public "
            "and other/worktree@41ac10e/docs/missing.md and ../outside/studio/missing.py "
            "and memory notes from 2026-12-21")
        p, data = self.retro_json("--as-of", "2026-12-21")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rep = self.lesson_report(data, "four-stage-separation")
        self.assertEqual(rep["missing_evidence_paths"], [])
        self.assertEqual(rep["flags"], [])

    def test_line_suffix_and_backticks(self):
        self.set_evidence("four-stage-separation.md",
                          "see `studio/hub.py:12` and (docs/language.md), plus `studio/gone.py:3`.")
        p, data = self.retro_json("--as-of", "2026-12-21")
        rep = self.lesson_report(data, "four-stage-separation")
        self.assertEqual(rep["evidence_paths"], ["studio/hub.py", "docs/language.md", "studio/gone.py"])
        self.assertEqual(rep["missing_evidence_paths"], ["studio/gone.py"])

    def test_symlink_escape_counts_as_missing(self):
        outside = self.tmp / "outside.py"
        outside.write_text("x\n")
        (self.repo / "studio" / "link.py").symlink_to(outside)
        self.set_evidence("four-stage-separation.md", "checked studio/link.py")
        p, data = self.retro_json("--as-of", "2026-12-21")
        rep = self.lesson_report(data, "four-stage-separation")
        self.assertEqual(rep["missing_evidence_paths"], ["studio/link.py"])

    def test_future_verified_at(self):
        p, data = self.retro_json("--as-of", "2026-12-20")
        self.assertEqual(p.returncode, 1)
        self.assertEqual(data["flagged"], 6)
        for l in data["lessons"]:
            self.assertIn("future_verified_at", l["flags"])

    def test_boundary_equal_max_age_not_stale(self):
        as_of = (datetime.date(2026, 12, 21) + datetime.timedelta(days=90)).isoformat()
        p, data = self.retro_json("--as-of", as_of, "--max-age-days", "90")
        self.assertEqual(data["flagged"], 0, p.stdout)
        as_of = (datetime.date(2026, 12, 21) + datetime.timedelta(days=91)).isoformat()
        p, data = self.retro_json("--as-of", as_of, "--max-age-days", "90")
        self.assertEqual(data["flagged"], 6)

    def test_invalid_frontmatter_flagged(self):
        f = self.root / "learnings" / "four-stage-separation.md"
        f.write_text(f.read_text().replace("verified_at: 2026-12-21", "verified_at: someday"))
        p, data = self.retro_json("--as-of", "2026-12-21")
        self.assertEqual(p.returncode, 1)
        rep = self.lesson_report(data, "four-stage-separation")
        self.assertIn("invalid_frontmatter", rep["flags"])

    def test_read_only_in_fake_repo(self):
        (self.repo / "studio" / "hub.py").unlink()
        before_repo = snapshot(self.tmp)
        for args in (("--as-of", "2026-12-21"), ("--as-of", "2027-06-01"),
                     ("--as-of", "2027-06-01", "--json"), ("--as-of", "bad")):
            run_cli_nobc("retro", *args, root=self.root)
        kb.retro(self.root, datetime.date(2027, 6, 1))
        self.assertEqual(snapshot(self.tmp), before_repo)


class RetroRealRepoTests(unittest.TestCase):
    def test_clean_pass_current_lessons(self):
        p = run_cli_nobc("retro", "--as-of", "2026-12-21", "--max-age-days", "90")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("checked 6, flagged 0", p.stdout)
        self.assertIn("OK: 0 lessons flagged", p.stdout)

    def test_default_as_of_is_today(self):
        p = run_cli_nobc("retro", "--json")
        data = json.loads(p.stdout)
        self.assertEqual(data["as_of"], datetime.date.today().isoformat())
        self.assertEqual(data["max_age_days"], 90)

    def test_stale_detection(self):
        p = run_cli_nobc("retro", "--as-of", "2027-06-01", "--max-age-days", "90")
        self.assertEqual(p.returncode, 1)
        self.assertIn("checked 6, flagged 6", p.stdout)
        self.assertEqual(p.stdout.count("stale_verified_at"), 6)
        self.assertIn("Re-verify evidence and update verified_at", p.stdout)

    def test_json_output(self):
        p = run_cli_nobc("retro", "--as-of", "2027-06-01", "--json")
        self.assertEqual(p.returncode, 1)
        data = json.loads(p.stdout)
        for key in ("read_only", "as_of", "max_age_days", "checked", "flagged", "lessons"):
            self.assertIn(key, data)
        self.assertTrue(data["read_only"])
        self.assertEqual((data["checked"], data["flagged"]), (6, 6))
        for l in data["lessons"]:
            for key in ("id", "verified_at", "flags", "missing_evidence_paths", "proposed_actions"):
                self.assertIn(key, l)
            self.assertEqual(l["flags"], ["stale_verified_at"])
        p = run_cli_nobc("retro", "--as-of", "2026-12-21", "--json")
        self.assertEqual(p.returncode, 0)
        self.assertEqual(json.loads(p.stdout)["flagged"], 0)

    def test_invalid_arguments_rejected(self):
        for args in (("--as-of", "yesterday"), ("--as-of", "2026-13-01"), ("--as-of", "2026-1-1"),
                     ("--as-of", "2026-02-30"), ("--as-of", "2026/12/21"),
                     ("--max-age-days", "-1"), ("--max-age-days", "abc")):
            p = run_cli_nobc("retro", *args)
            self.assertEqual(p.returncode, 2, f"{args}: {p.stdout}{p.stderr}")
            self.assertEqual(p.stdout, "")
            self.assertIn("error", p.stderr)
        p = run_cli_nobc("retro", "--max-age-days", "0", "--as-of", "2026-12-21")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)

    def test_strictly_read_only(self):
        before = snapshot(HERE)
        for args in ((), ("--as-of", "2026-12-21"), ("--as-of", "2027-06-01"),
                     ("--as-of", "2027-06-01", "--json"), ("--json",),
                     ("--as-of", "nope"), ("--max-age-days", "-5")):
            run_cli_nobc("retro", *args)
        kb.retro(HERE, datetime.date(2027, 6, 1))
        self.assertEqual(snapshot(HERE), before)
        self.assertFalse((HERE / "handovers" / ".handover.lock").exists())


if __name__ == "__main__":
    unittest.main()
