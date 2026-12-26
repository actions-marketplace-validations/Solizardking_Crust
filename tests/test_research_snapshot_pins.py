"""The snapshot pin check must catch a changed file, even when the manifest is changed with it."""
import importlib.util
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("snapshot_pins", ROOT / "scripts" / "check_research_snapshot_pins.py")
pins = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(pins)
MANIFEST = json.loads((ROOT / "research-snapshot-pins.json").read_text(encoding="utf-8"))


def run(root, *args):
    subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class Pins(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.up, self.repo = Path(self.tmp.name, "up"), Path(self.tmp.name, "repo")
        for root, folder in ((self.up, self.up / "notes"), (self.repo, self.repo / "crypto-notes" / "notes")):
            folder.mkdir(parents=True)
            (folder / "a.md").write_text("one\n")
            run(root, "init", "-q")
            run(root, "add", "-A")
            run(root, "commit", "-qm", "x")
        rev = lambda root, what: pins.git("rev-parse", what, root=root).decode().strip()  # noqa: E731
        run(self.up, "config", "uploadpack.allowFilter", "true")
        self.manifest = {
            "source": {"repository": self.up.as_uri(), "commit": rev(self.up, "HEAD"),
                       "full_tree": rev(self.up, "HEAD^{tree}")},
            "snapshots": {}, "selected_files": 1, "selected_blob_bytes": 4,
            "selected_tree": rev(self.repo, "HEAD:crypto-notes"),
            "retained_paths": [{"path": "crypto-notes/notes", "sha": rev(self.repo, "HEAD:crypto-notes/notes")}]}
        for target, value in (("ROOT", self.repo), ("SOURCE_URL", mock.Mock(fullmatch=lambda url: True))):
            patch = mock.patch.object(pins, target, value)
            patch.start()
            self.addCleanup(patch.stop)

    def edit(self, name="crypto-notes/notes/a.md", text="two\n"):
        path = self.repo / name
        path.write_text(text)
        run(self.repo, "add", "-A")
        run(self.repo, "commit", "-qm", "edit")

    def repin(self):
        rev = lambda what: pins.git("rev-parse", what).decode().strip()  # noqa: E731
        self.manifest["selected_tree"] = rev("HEAD:crypto-notes")
        self.manifest["retained_paths"][0]["sha"] = rev("HEAD:crypto-notes/notes")

    def test_untouched_snapshot_passes_both_checks(self):
        self.assertEqual(pins.check_checkout(self.manifest), 1)
        pins.check_upstream(self.manifest)

    def test_changed_file_is_caught(self):
        self.edit()
        with self.assertRaisesRegex(SystemExit, "pin mismatch"):
            pins.check_checkout(self.manifest)

    def test_changed_file_and_manifest_are_caught_upstream(self):
        self.edit()
        self.repin()
        self.assertEqual(pins.check_checkout(self.manifest), 1)
        with self.assertRaisesRegex(SystemExit, "Not the pinned upstream object"):
            pins.check_upstream(self.manifest)

    def test_added_file_outside_the_kept_paths_is_caught(self):
        self.edit("crypto-notes/extra.md", "x")
        self.repin()
        self.manifest.update(selected_files=2, selected_blob_bytes=5)
        with self.assertRaisesRegex(SystemExit, "outside the kept paths"):
            pins.check_checkout(self.manifest)

    def test_path_without_a_source_is_caught(self):
        self.manifest["retained_paths"].append({"path": "other/notes", "sha": "0" * 40})
        with self.assertRaisesRegex(SystemExit, "No pinned source"):
            pins.check_upstream(self.manifest)


class Manifest(unittest.TestCase):
    def test_every_source_is_an_exact_public_commit(self):
        for source in [MANIFEST["source"], *MANIFEST["snapshots"].values()]:
            self.assertRegex(source["repository"], pins.SOURCE_URL)
            self.assertRegex(source["commit"], pins.COMMIT)
            self.assertRegex(source["full_tree"], pins.COMMIT)

    def test_clean_room_onboarding_merge_is_pinned(self):
        pin = MANIFEST["snapshots"]["clawd-clean-room"]
        self.assertEqual(pin["repository"], "https://github.com/Solizardking/clawd-clean-room")
        self.assertEqual(pin["commit"], "79debaaaef8d2e4feb952385dcc9650aa77c294b")
        self.assertEqual(pin["full_tree"], "cee88676c765b79a7c9dacb893792bbdfd6802cf")

    def test_ci_compares_with_the_source_repositories(self):
        workflow = (ROOT / ".github/workflows/research-snapshot-pins.yml").read_text(encoding="utf-8")
        self.assertIn("check_research_snapshot_pins.py --upstream", workflow)


if __name__ == "__main__":
    unittest.main()
