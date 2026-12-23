"""Build the release archive from a commit. It writes files and publishes nothing.

    python3 scripts/make_release.py [--ref HEAD] [--out release-out]

The same commit gives the same bytes anywhere: the archive comes from git's own tree and has no
timestamps of its own.
"""
import argparse
import gzip
import hashlib
import io
import json
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
LOCKS = ("native/requirements-install.lock", "requirements-pq.txt", "lean-toolchain")


def git(*args) -> bytes:
    return subprocess.run(["git", "-c", "tar.umask=0022", "-c", "core.autocrlf=false", *args], cwd=ROOT, check=True,
                          capture_output=True).stdout


def build(ref: str) -> tuple[str, bytes, dict]:
    """The archive's name, its bytes and its manifest."""
    commit = git("rev-parse", "--verify", ref + "^{commit}").decode().strip()
    read = lambda path: git("show", f"{commit}:{path}")
    version = re.search(r'^__version__ = "([0-9.]+)"$', read("compiler/version.py").decode(), re.M).group(1)
    tar = git("archive", "--format=tar", f"--prefix=crust-{version}/", commit)
    packed = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=packed, compresslevel=9, mtime=0) as out:
        out.write(tar)
    data = packed.getvalue()
    name = f"crust-{version}.tar.gz"
    return name, data, {
        "schema": "crust/release/v1", "version": version, "tag": f"v{version}", "commit": commit,
        "archive": {"file": name, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(),
                    "tar_sha256": hashlib.sha256(tar).hexdigest()},
        "pins": {path: hashlib.sha256(read(path)).hexdigest() for path in LOCKS},
        "license": "Apache-2.0 for the files LICENSING.md lists. The other files keep their own terms.",
        "limits": ["Developer preview, unaudited, not for real funds."]}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--ref", default="HEAD")
    parser.add_argument("--out", type=Path, default=ROOT / "release-out")
    args = parser.parse_args(argv)
    if args.ref == "HEAD" and git("status", "--porcelain", "--untracked-files=no").strip():
        parser.error("there are uncommitted changes, and the archive would not include them. Commit first, or pass --ref")
    name, data, manifest = build(args.ref)
    args.out.mkdir(parents=True, exist_ok=True)
    record = (json.dumps(manifest, indent=2) + "\n").encode()
    files = {name: data, name.replace(".tar.gz", ".json"): record}
    for file, content in files.items():
        (args.out / file).write_bytes(content)
    (args.out / "SHA256SUMS").write_text(
        "".join(f"{hashlib.sha256(c).hexdigest()}  {f}\n" for f, c in files.items()), encoding="ascii")
    print(f"{args.out / name}\n  commit {manifest['commit']}\n  sha256 {manifest['archive']['sha256']}\nNothing was published.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
