"""Build the pinned inputs offline. Run only in an isolated, reviewed environment."""

import argparse
import hashlib
import json
import os
import subprocess
import tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent
TARGET = "x86_64-unknown-linux-gnu"
REV = "f28465ed1dcf35c55f9a7ebf2b22033bed168354"
TOOLS = {
    "rustc": "59807616e1fa2540724bfbac14d7976d7e4a3860",
    "cargo": "f2d3ce0bd7f24a49f8f72d9000448f8838c4e850",
}
PINS = {
    "Cargo.toml": "eb545db537be73ca2999c21e6fc39756a65290d36d82a0d20eb7553d6cefd77a",
    "README.md": "75b3fd04a2e2cfb0633ff6ad2a1014555eb736ac30a763a1aa1631f35c723803",
    "LICENSE": "5bffc7c9c5b2b2d31391f9022d5b744c17eedb8ef983aac5a5b72c0d9aeca6b5",
    "src": "f69986d7f0db99194135f10d0b2d37d26172d3f0b302f1c6b23a838fb26deaba",
    "Cargo.lock": "2c28be97b675d7b297aac353adc4755e5a463d628a39ebfa8b22b94ea48686b8",
    "deps.json": "c8b243313fa418f00e0ec8cc0a58db455819e42f24c613783073596aa882ed69",
}
# Upstream's wasm test runner is checked, but never copied or used.
CONFIG = "9ff2ef513df9e780376850768592b6fffda0a564450146f0a776523b1aaa58c5"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def stage(src, dst):
    config = src / ".cargo"
    if os.path.lexists(src / "build.rs") or config.is_symlink():
        raise ValueError("unexpected build script or config link")
    if config.exists():
        cfg = config / "config.toml"
        if list(config.iterdir()) != [cfg] or cfg.is_symlink() or sha(cfg.read_bytes()) != CONFIG:
            raise ValueError("unexpected Cargo configuration")
    files = [src / name for name in ("Cargo.toml", "README.md", "LICENSE", "src")]
    files.extend((src / "src").rglob("*"))
    data = {}
    for path in files:
        if path.is_symlink() or not (path.is_dir() or path.is_file()):
            raise ValueError("expected only regular files and directories")
        if path.is_file():
            data[path.relative_to(src).as_posix()] = path.read_bytes()
    # Equivalent to SHA256 of sorted sha256sum lines for every src/ file.
    manifest = "".join(f"{sha(data[k])}  {k}\n" for k in sorted(data) if k.startswith("src/"))
    data["Cargo.lock"] = (HERE / "Cargo.lock").read_bytes()
    deps = (HERE / "deps.json").read_bytes()
    hashes = {k: sha(v) for k, v in data.items() if "/" not in k}
    hashes.update(src=sha(manifest.encode()), **{"deps.json": sha(deps)})
    if hashes != PINS or data["LICENSE"] != (HERE / "LICENSE-imageproc").read_bytes():
        raise ValueError("source, license, lockfile or dependency pin mismatch")
    for name, blob in data.items():
        (dst / name).parent.mkdir(parents=True, exist_ok=True)
        (dst / name).write_bytes(blob)
    return json.loads(deps)


def check_deps(rows, tree, lock):
    # cargo tree does not compile any packages. Match the active graph before building.
    sums = {(p["name"], p["version"]): p.get("checksum")
            for p in tomllib.loads(lock.read_text(encoding="utf-8"))["package"]}
    expected = set()
    for dep in rows:
        name, version = dep["name"], dep["version"]
        if sums[name, version] != dep["checksum"]:
            raise ValueError(f"wrong locked checksum for {name}")
        expected.add(f"{name} v{version}|{dep['license']}|{','.join(dep['features'])}")
    if set(tree.splitlines()[1:]) != expected:
        raise ValueError("dependency, license or feature drift")


def build(src, work):
    work.mkdir(parents=True, exist_ok=False)
    crate = work / "imageproc"
    deps = stage(src, crate)
    env = {k: os.environ[k] for k in ("PATH", "HOME", "CARGO_HOME", "RUSTUP_HOME", "RUSTUP_TOOLCHAIN")
           if k in os.environ}
    env.update(CARGO_TARGET_DIR=str(work / "target"), CARGO_NET_OFFLINE="true",
               CARGO_PROFILE_DEV_OPT_LEVEL="0", CARGO_PROFILE_DEV_DEBUG="0",
               CARGO_PROFILE_DEV_OVERFLOW_CHECKS="true", LC_ALL="C.UTF-8")

    def run(*cmd, out=subprocess.PIPE, bootstrap=False):
        settings = dict(env, RUSTC_BOOTSTRAP="imageproc") if bootstrap else env
        return subprocess.run(cmd, cwd=work, env=settings, check=True, stdout=out, text=True).stdout

    for tool, commit in TOOLS.items():
        version = run(tool, "-vV").splitlines()
        if not {f"commit-hash: {commit}", "release: 1.95.0", f"host: {TARGET}"}.issubset(version):
            raise ValueError(f"unexpected {tool} toolchain")
    args = ["--manifest-path", "imageproc/Cargo.toml", "--locked", "--offline",
            "--no-default-features", "--target", TARGET]
    tree = run("cargo", "tree", *args, "-e", "normal,build", "--prefix", "none",
               "--no-dedupe", "--format", "{p}|{l}|{f}")
    check_deps(deps, tree, crate / "Cargo.lock")
    for dump, mode in (("hir.txt", "hir-tree"), ("hygiene.txt", "expanded,hygiene")):
        with (work / dump).open("wb") as out:
            run("cargo", "rustc", *args, "--lib", "--", "-Zunpretty=" + mode,
                out=out, bootstrap=True)
    run("cargo", "build", *args, "--lib")
    target = Path("target") / TARGET / "debug"
    run("rustc", "--edition=2024", "--target", TARGET, "-C", "overflow-checks=yes",
        "-L", f"dependency={target}/deps", "--extern", f"imageproc={target}/libimageproc.rlib",
        HERE / "oracle.rs", "-o", "oracle")
    receipt = dict(imageproc=REV, target=TARGET, toolchain="1.95.0", commits=TOOLS,
                   inputs_sha256=PINS, oracle_rs_sha256=sha((HERE / "oracle.rs").read_bytes()),
                   features=[], profile="dev", opt_level=0, debug=0, overflow_checks=True,
                   dependencies=len(deps), bootstrap="imageproc (rustc dumps only)")
    receipt["local_oracle_sha256"] = sha((work / "oracle").read_bytes())
    result = json.dumps(receipt, sort_keys=True, indent=2) + "\n"
    (work / "build.json").write_text(result, encoding="utf-8")
    print(result, end="")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    parser.add_argument("work", type=Path)
    args = parser.parse_args()
    build(args.checkout.resolve(), args.work.resolve())
