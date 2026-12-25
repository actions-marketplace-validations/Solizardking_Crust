"""Compare three host compilations. No command is taken from a receipt."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
SCHEMA = "crust/host-object-receipt/v1"
FLAGS = ["-std=c11", "-O2", "-g0", "-ffreestanding", "-fno-ident",
         "-fno-lto", "-c", "cartons.c", "-o", "cartons.o"]
COMMENT = b"/* Same cartons, different source bytes. */\n"
INPUTS = ("cartons.c", "replay.py", "test_replay.py", "receipt.json")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def distinct(pairs):
    result = {}
    for name, value in pairs:
        require(name not in result, f"duplicate field: {name!r}")
        result[name] = value
    return result


def reject_number(value):
    raise ValueError(f"expected integer, got {value}")


def decode(data):
    return json.loads(data.decode("utf-8"), object_pairs_hook=distinct,
                      parse_constant=reject_number, parse_float=reject_number)


def fields(value, names):
    require(type(value) is dict and value.keys() == set(names.split()),
            f"expected exactly these fields: {names}")


def hex_id(value, width=64):
    require(type(value) is str and len(value) == width and
            re.fullmatch("[0-9a-f]+", value), f"expected {width} lowercase hex digits")


def describe(data):
    return {"sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}


def compiler_digest(path):
    digest = hashlib.sha256()
    with open(path, "rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def validate(receipt, source):
    fields(receipt, "schema source_commit toolchain builds")
    require(receipt["schema"] == SCHEMA, "unsupported schema")
    hex_id(receipt["source_commit"], 40)
    tool = receipt["toolchain"]
    fields(tool, "compiler_sha256 version target arguments")
    hex_id(tool["compiler_sha256"])
    for key in ("version", "target"):
        require(type(tool[key]) is str and tool[key].strip(), f"invalid {key}")
    require(tool["arguments"] == FLAGS, "unexpected compilation arguments")
    builds = receipt["builds"]
    fields(builds, "first repeat comment")
    for name, build in builds.items():
        fields(build, "source object")
        expected = source + COMMENT if name == "comment" else source
        fields(build["source"], "sha256 bytes")
        require(type(build["source"]["bytes"]) is int and build["source"] == describe(expected),
                f"{name}: source mismatch")
        obj = build["object"]
        fields(obj, "sha256 bytes")
        hex_id(obj["sha256"])
        require(type(obj["bytes"]) is int and obj["bytes"] > 0, "invalid object size")


def check_archive(source):
    evidence = decode((HERE / "EVIDENCE.json").read_bytes())
    require(evidence["schema"] == "crust/svm-note-evidence/v1" and
            evidence["note_id"] == "SVMN-0332", "wrong evidence header")
    files = evidence["artifacts"]
    require([f["path"] for f in files] == list(INPUTS), "wrong evidence inputs")
    contents = {}
    for entry, name in zip(files, INPUTS):
        data = (HERE / name).read_bytes()
        contents[name] = data
        require(entry["sha256"] == describe(data)["sha256"], f"{name}: digest mismatch")
    require(contents["cartons.c"] == source, "source changed while reading")
    receipt = decode(contents["receipt.json"])
    validate(receipt, source)
    require(receipt["source_commit"] == evidence["source_commit"], "revision mismatch")
    return receipt


def build(cc, source, revision):
    path = shutil.which(cc)
    require(path is not None, f"compiler not found: {cc}")
    compiler = str(Path(path).resolve())
    env = {"PATH": os.defpath, "LC_ALL": "C", "TZ": "UTC", "SOURCE_DATE_EPOCH": "0"}

    def identify(arg):
        output = subprocess.check_output([compiler, arg], env=env, timeout=30)
        return output.decode("utf-8").splitlines()[0]

    tool = {"version": identify("--version"), "target": identify("-dumpmachine"),
            "compiler_sha256": compiler_digest(compiler),
            "arguments": FLAGS}
    rows, raw = {}, {}
    with tempfile.TemporaryDirectory() as tmp:
        for name in ("first", "repeat", "comment"):
            cwd = Path(tmp) / name
            cwd.mkdir()
            data = source + COMMENT if name == "comment" else source
            (cwd / "cartons.c").write_bytes(data)
            subprocess.run([compiler, *FLAGS], cwd=cwd, env=env, check=True,
                           timeout=30, umask=0o022)
            raw[name] = (cwd / "cartons.o").read_bytes()
            rows[name] = {"source": describe(data), "object": describe(raw[name])}
    result = {"schema": SCHEMA, "source_commit": revision, "toolchain": tool,
              "builds": rows}
    validate(result, source)
    for name in ("repeat", "comment"):
        print(f"first vs {name}: source_equal={rows['first']['source'] == rows[name]['source']} "
              f"object_equal={raw['first'] == raw[name]}", file=sys.stderr)
    return result, raw["first"] == raw["repeat"]


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--cc", default="clang", help="trusted local C compiler")
    modes = ap.add_mutually_exclusive_group()
    modes.add_argument("--capture", metavar="SOURCE_COMMIT", help="emit a fresh receipt")
    modes.add_argument("--archive", action="store_true", help="check files without compiling")
    modes.add_argument("--local", action="store_true", help="test same-host repeatability only")
    args = ap.parse_args()
    source = (HERE / "cartons.c").read_bytes()
    if args.capture is not None:
        hex_id(args.capture, 40)
        current, same = build(args.cc, source, args.capture)
        print(json.dumps(current, indent=2, sort_keys=True))
        return 0 if same else 1
    saved = check_archive(source)
    print("archive: local digests and receipt structure match", file=sys.stderr)
    if args.archive:
        return 0
    actual, same = build(args.cc, source, saved["source_commit"])
    if not same:
        print("repeat build differs", file=sys.stderr)
        return 1
    if args.local:
        print("local repeat matched; exact archive replay not requested", file=sys.stderr)
        return 0
    for key in ("toolchain", "builds"):
        if actual[key] != saved[key]:
            print(f"exact replay mismatch: {key}", file=sys.stderr)
            return 1
    print("exact replay: toolchain and all three records match", file=sys.stderr)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        print(f"check failed: {exc}", file=sys.stderr)
        sys.exit(2)
