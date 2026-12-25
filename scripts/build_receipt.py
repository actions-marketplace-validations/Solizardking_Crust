#!/usr/bin/env python3
"""Make and check a build receipt for any Solana repository. No wallet, key or network.

    python3 build_receipt.py create --program target/deploy/app.so --check "cargo test --locked" --out receipt.json
    python3 build_receipt.py verify receipt.json --root path/to/checkout [--digest SHA256] [--dump onchain.so]

`create` runs the checks, then records the commit, the tools on PATH, the lock files and the
program hashes. `verify` compares a receipt with a checkout and never runs its commands.

A receipt is what one machine reported. Its digest is the SHA-256 of the file, so
`sha256sum receipt.json` gives it too. Standard library and git only; this file works alone.

Exit codes for `verify`: 0 everything matched, 1 something differs, is missing or had failed,
2 the receipt can't be used.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys

SCHEMA = "crust-build-receipt/v1"
BUILT = "target/deploy/*.so"  # where cargo build-sbf and anchor build put programs
MAX_RECEIPT = 1024 * 1024
LOCKFILES = ("Cargo.lock", "Anchor.toml", "rust-toolchain.toml", "rust-toolchain")
TOOLS = {
    "rustc": ["rustc", "--version"],
    "cargo": ["cargo", "--version"],
    "solana": ["solana", "--version"],
    "cargo-build-sbf": ["cargo-build-sbf", "--version"],
    "anchor": ["anchor", "--version"],
}
LIMITATIONS = [
    "This is what one machine reported. Nothing in it is signed.",
    "It does not prove that the recorded commit or tools produced the program files. Rebuild to check that.",
    "Tool versions are those found on PATH, not proof of which tools ran.",
    "A check's exit code says only that the command returned it.",
    "No chain was read. It does not say what is deployed, or that a program is safe.",
]
HEX40, HEX64 = r"[0-9a-f]{40}", r"[0-9a-f]{64}"


class ReceiptError(ValueError):
    pass


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def trimmed_sha256(data):
    """Hash without trailing zero bytes, so a padded on-chain dump and its source file agree."""
    return sha256(data.rstrip(b"\0"))


def git(root, *args):
    # Command-line safe.directory: container jobs often own the checkout as another user.
    command = ["git", "-c", f"safe.directory={root}", "-c", "core.fsmonitor=false", "-C", str(root), *args]
    try:
        done = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", timeout=120)
    except FileNotFoundError:
        raise ReceiptError("git is not installed") from None
    if done.returncode:
        raise ReceiptError(f"git {args[0]} failed: {done.stderr.strip()[:300]}")
    return done.stdout.strip()


def inside(root, relative):
    """A file in the repository, named by a relative path. Links may not lead out of it."""
    if not relative or Path(relative).is_absolute() or "\\" in relative:
        raise ReceiptError(f"{relative!r} must be a path relative to the repository")
    path = (root / relative).resolve()
    if not path.is_relative_to(root):
        raise ReceiptError(f"{relative} is outside the repository")
    return path


def file_entry(root, relative):
    path = inside(root, relative)
    if not path.is_file():
        raise ReceiptError(f"no file {relative}")
    data = path.read_bytes()
    return {"path": Path(relative).as_posix(), "size": len(data), "sha256": sha256(data)}


def program_entry(root, relative):
    entry = file_entry(root, relative)
    data = inside(root, relative).read_bytes()
    if data[:4] != b"\x7fELF":
        raise ReceiptError(f"{relative} is not an ELF file")
    return {**entry, "trimmed_sha256": trimmed_sha256(data)}


def tool_versions(root):
    found = {}
    for name, command in TOOLS.items():
        try:
            done = subprocess.run(command, cwd=root, capture_output=True, text=True, encoding="utf-8",
                                  errors="replace", timeout=60)
            text = " ".join(done.stdout.split())
            found[name] = text[:300] if done.returncode == 0 and text else None
        except (OSError, subprocess.TimeoutExpired):
            found[name] = None
    return found


def run_check(root, command):
    print(f"check: {command}", flush=True)
    # The checks' own output goes to stderr, so stdout stays readable.
    code = subprocess.run(["bash", "-eo", "pipefail", "-c", command], cwd=root, stdout=sys.stderr).returncode
    print(f"  exit code {code}", flush=True)
    return {"command": command, "exit_code": code}


def find_programs(root):
    return sorted(p.relative_to(root).as_posix() for p in root.glob(BUILT) if p.is_file())


def create(root, programs=(), checks=(), files=(), env=os.environ):
    root = Path(root).resolve()
    if Path(git(root, "rev-parse", "--show-toplevel")).resolve() != root:
        raise ReceiptError("root must be the top folder of a git checkout")
    # Checks first: they may build the programs, and they may change tracked files.
    commit = git(root, "rev-parse", "HEAD^{commit}")
    results = [run_check(root, c) for c in checks]
    if git(root, "rev-parse", "HEAD^{commit}") != commit:
        raise ReceiptError("a check moved HEAD to another commit")
    programs = programs or find_programs(root)
    if not programs:
        failed = "".join(f". This check failed: {r['command']}" for r in results if r["exit_code"])
        raise ReceiptError(f"no program in {BUILT}{failed}. Build first, or name the program files")
    inputs = [name for name in LOCKFILES if (root / name).is_file()]
    inputs += [f for f in files if Path(f).as_posix() not in inputs]
    run = None
    if env.get("GITHUB_ACTIONS") == "true":
        run = {"repository": env.get("GITHUB_REPOSITORY"), "ref": env.get("GITHUB_REF"),
               "run_id": env.get("GITHUB_RUN_ID"), "run_attempt": env.get("GITHUB_RUN_ATTEMPT")}
    receipt = {
        "schema": SCHEMA,
        "source": {
            "commit": commit,
            "tree": git(root, "rev-parse", "HEAD^{tree}"),
            "tracked_changes": bool(git(root, "status", "--porcelain", "--untracked-files=no")),
        },
        "github_run": run,
        "host": f"{platform.system()} {platform.machine()}",
        "tools": tool_versions(root),
        "inputs": [file_entry(root, f) for f in dict.fromkeys(inputs)],
        "programs": [program_entry(root, p) for p in dict.fromkeys(programs)],
        "checks": results,
        "limitations": LIMITATIONS,
        "authorization": False,
    }
    validate(receipt)
    return receipt


def encode(receipt):
    return (json.dumps(receipt, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode()


def _code(text):
    """Text as inline code in a Markdown table cell. The text may come from a pull request."""
    text = " ".join(text.split())
    for char in "&<>|`[]":
        text = text.replace(char, f"&#{ord(char)};")
    return f"<code>{text}</code>"


def summary(receipt, digest):
    """The receipt as Markdown for a CI run page."""
    source = receipt["source"]
    lines = ["### Build receipt", "", f"Commit {_code(source['commit'])}"
             + (", **with changes to tracked files**" if source["tracked_changes"] else ""),
             "", "| Program | Bytes | SHA-256 |", "| --- | --- | --- |"]
    lines += [f"| {_code(p['path'])} | {p['size']:,} | {_code(p['sha256'])} |" for p in receipt["programs"]]
    if receipt["checks"]:
        lines += ["", "| Check | Result |", "| --- | --- |"]
        lines += [f"| {_code(c['command'])} | {'passed' if c['exit_code'] == 0 else 'failed, exit code ' + str(c['exit_code'])} |"
                  for c in receipt["checks"]]
    lines += ["", f"Receipt digest {_code(digest)}", "",
              "This records a build. It is unsigned, and it does not show that a program is safe, audited or deployed.", ""]
    return "\n".join(lines)


def _need(ok, what):
    if not ok:
        raise ReceiptError(f"not a valid receipt: {what}")


def _keys(value, names, where):
    _need(isinstance(value, dict) and set(value) == set(names), f"{where} has the wrong fields")


def _match(value, pattern, where):
    _need(isinstance(value, str) and re.fullmatch(pattern, value), where)


def _text(value, where, optional=False):
    _need((optional and value is None) or (isinstance(value, str) and value), where)


def validate(receipt):
    """Exact fields only: an unknown field is an error, so nothing in a receipt goes unread."""
    _keys(receipt, ("schema", "source", "github_run", "host", "tools", "inputs", "programs", "checks",
                    "limitations", "authorization"), "receipt")
    _need(receipt["schema"] == SCHEMA, f"schema must be {SCHEMA}")
    _need(receipt["authorization"] is False, "authorization must be false")
    _need(receipt["limitations"] == LIMITATIONS, "limitations were changed")
    source = receipt["source"]
    _keys(source, ("commit", "tree", "tracked_changes"), "source")
    # SHA-1 or SHA-256 repositories.
    _match(source["commit"], f"{HEX40}|{HEX64}", "source.commit")
    _match(source["tree"], f"{HEX40}|{HEX64}", "source.tree")
    _need(isinstance(source["tracked_changes"], bool), "source.tracked_changes")
    if receipt["github_run"] is not None:
        _keys(receipt["github_run"], ("repository", "ref", "run_id", "run_attempt"), "github_run")
        for name, value in receipt["github_run"].items():
            _text(value, f"github_run.{name}", optional=True)
    _text(receipt["host"], "host")
    _keys(receipt["tools"], TOOLS, "tools")
    for name, value in receipt["tools"].items():
        _text(value, f"tools.{name}", optional=True)
    for group, extra in (("inputs", ()), ("programs", ("trimmed_sha256",))):
        _need(isinstance(receipt[group], list), group)
        for entry in receipt[group]:
            _keys(entry, ("path", "size", "sha256", *extra), group)
            _text(entry["path"], f"{group} path")
            _need(type(entry["size"]) is int and entry["size"] >= 0, f"{group} size")
            for name in ("sha256", *extra):
                _match(entry[name], HEX64, f"{group} {name}")
        paths = [e["path"] for e in receipt[group]]
        _need(len(paths) == len(set(paths)), f"{group} names a file twice")
    _need(receipt["programs"], "no programs")
    _need(isinstance(receipt["checks"], list), "checks")
    for entry in receipt["checks"]:
        _keys(entry, ("command", "exit_code"), "checks")
        _text(entry["command"], "check command")
        _need(type(entry["exit_code"]) is int, "check exit_code")


def _no_duplicates(pairs):
    out = dict(pairs)
    if len(out) != len(pairs):
        raise ReceiptError("not a valid receipt: a field appears twice")
    return out


def load(path):
    data = Path(path).read_bytes()
    if len(data) > MAX_RECEIPT:
        raise ReceiptError("the receipt is larger than 1 MiB")
    try:
        receipt = json.loads(data.decode("utf-8"), object_pairs_hook=_no_duplicates)
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ReceiptError(f"not JSON: {exc}") from None
    validate(receipt)
    return receipt, sha256(data)


def verify(path, root, digest=None, dump=None):
    """Returns [(ok, text)]. Never runs a command from the receipt."""
    receipt, actual = load(path)
    root = Path(root).resolve()
    out = []
    if digest is not None:
        out.append((actual == digest.lower(), "receipt digest"))
    source = receipt["source"]
    out.append((git(root, "rev-parse", "HEAD^{commit}") == source["commit"], f"commit {source['commit']}"))
    out.append((git(root, "rev-parse", "HEAD^{tree}") == source["tree"], "source tree"))
    out.append((not source["tracked_changes"], "receipt was made without changes to tracked files"))
    out.append((not git(root, "status", "--porcelain", "--untracked-files=no"),
                "this checkout has no changes to tracked files"))
    for group, label in (("inputs", "input"), ("programs", "program")):
        for entry in receipt[group]:
            path = inside(root, entry["path"])
            if not path.is_file():
                out.append((False, f"{label} {entry['path']} (missing; build it first)"))
                continue
            data = path.read_bytes()
            same = len(data) == entry["size"] and sha256(data) == entry["sha256"]
            if group == "programs":
                same = same and trimmed_sha256(data) == entry["trimmed_sha256"]
            out.append((same, f"{label} {entry['path']}"))
    for entry in receipt["checks"]:
        out.append((entry["exit_code"] == 0, f"recorded exit code {entry['exit_code']}: {entry['command']}"))
    if dump is not None:
        found = trimmed_sha256(Path(dump).read_bytes())
        names = [e["path"] for e in receipt["programs"] if e["trimmed_sha256"] == found]
        out.append((bool(names), f"dump {dump} is {', '.join(names) or 'none of the programs'}"))
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description="Make and check a build receipt. No wallet, key or network.")
    commands = parser.add_subparsers(dest="command", required=True)
    make = commands.add_parser("create", help="run checks and record what was built")
    make.add_argument("--root", default=".")
    make.add_argument("--program", action="append", default=[],
                      help=f"a built .so, relative to root; repeatable (default: every {BUILT})")
    make.add_argument("--file", action="append", default=[], help="another file to record; repeatable")
    make.add_argument("--check", action="append", default=[],
                      help="a command to run first; its text is stored in the receipt; repeatable")
    make.add_argument("--out", required=True)
    test = commands.add_parser("verify", help="compare a receipt with a checkout")
    test.add_argument("receipt")
    test.add_argument("--root", default=".")
    test.add_argument("--digest", help="the receipt digest you expect")
    test.add_argument("--dump", help="a file from `solana program dump` to compare with the programs")
    args = parser.parse_args(argv)
    if args.command == "create":
        receipt = create(args.root, args.program, args.check, args.file)
        data = encode(receipt)
        Path(args.out).write_bytes(data)
        print(f"receipt {args.out}\ndigest {sha256(data)}")
        return 1 if any(c["exit_code"] for c in receipt["checks"]) else 0
    results = verify(args.receipt, args.root, args.digest, args.dump)
    for ok, text in results:
        print(f"{'ok  ' if ok else 'FAIL'} {text}")
    print("Checks were not re-run. This compares files; it does not show that a program is safe.")
    return 0 if all(ok for ok, _ in results) else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ReceiptError, OSError) as exc:
        print(f"build receipt: {exc}", file=sys.stderr)
        raise SystemExit(2)
