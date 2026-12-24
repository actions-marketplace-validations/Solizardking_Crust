"""Check the imported research snapshots against their pinned Git object identities.

    python3 scripts/check_research_snapshot_pins.py              this checkout against the manifest
    python3 scripts/check_research_snapshot_pins.py --upstream   also the manifest against the source repositories

Without --upstream, a change that edits a file and the manifest together still passes. With it,
every kept path must be the same Git object as in the pinned commit of the public source. That
reads tree objects from GitHub over HTTPS and downloads no file contents.
"""
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SOURCE_URL = re.compile(r"https://github\.com/[A-Za-z0-9-]+/[A-Za-z0-9._-]+")
COMMIT = re.compile(r"[0-9a-f]{40}")


def git(*args, root=None):
    return subprocess.check_output(["git", "-C", str(root or ROOT), *args])


def check_checkout(manifest):
    expected = [{"path": "crypto-notes", "sha": manifest["selected_tree"]}] + manifest["retained_paths"]
    for entry in expected:
        actual = git("rev-parse", "HEAD:" + entry["path"]).decode().strip()
        if actual != entry["sha"]:
            raise SystemExit("Research pin mismatch: " + entry["path"])
    lines = git("ls-tree", "-r", "-l", "HEAD:crypto-notes").splitlines()
    blobs = [line.split(b"\t", 1)[0].split() for line in lines]
    if len(blobs) != manifest["selected_files"] or sum(int(row[3]) for row in blobs) != manifest["selected_blob_bytes"]:
        raise SystemExit("Curated snapshot size/count mismatch")
    # Every file must sit under a kept path, or it was never compared with its source.
    kept = [e["path"] for e in manifest["retained_paths"]]
    for name in git("ls-tree", "-r", "-z", "--name-only", "HEAD", "crypto-notes").decode().split("\0"):
        if name and not any(name == k or name.startswith(k + "/") for k in kept):
            raise SystemExit("File outside the kept paths: " + name)
    return len(blobs)


def check_upstream(manifest):
    sources = {"crypto-notes": manifest["source"], **manifest["snapshots"]}
    for entry in manifest["retained_paths"]:
        if entry["path"].split("/", 1)[0] not in sources:
            raise SystemExit("No pinned source for " + entry["path"])
    for folder, source in sources.items():
        if not SOURCE_URL.fullmatch(source["repository"]) or not COMMIT.fullmatch(source["commit"]):
            raise SystemExit("Bad source pin for " + folder)
        with tempfile.TemporaryDirectory() as tmp:
            git("init", "-q", root=tmp)
            git("remote", "add", "origin", source["repository"], root=tmp)
            git("fetch", "-q", "--depth", "1", "--filter=tree:0", "origin", source["commit"], root=tmp)
            if git("rev-parse", source["commit"] + "^{tree}", root=tmp).decode().strip() != source["full_tree"]:
                raise SystemExit("Upstream tree differs from its pin: " + folder)
            for entry in manifest["retained_paths"]:
                top, _, rest = entry["path"].partition("/")
                if top != folder:
                    continue
                actual = git("rev-parse", source["commit"] + ":" + rest, root=tmp).decode().strip()
                if actual != entry["sha"]:
                    raise SystemExit("Not the pinned upstream object: " + entry["path"])
        print("Matches", source["repository"], "at", source["commit"][:12])


def main(argv):
    if argv not in ([], ["--upstream"]):
        raise SystemExit("usage: check_research_snapshot_pins.py [--upstream]")
    manifest = json.loads((ROOT / "research-snapshot-pins.json").read_text(encoding="utf-8"))
    print("Research snapshot pins match; curated files:", check_checkout(manifest))
    if argv:
        check_upstream(manifest)


if __name__ == "__main__":
    main(sys.argv[1:])
