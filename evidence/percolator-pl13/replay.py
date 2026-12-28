"""Check PL-13 local file metadata without executing any recorded step."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys


def unique(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"duplicate key: {key}")
        obj[key] = value
    return obj


def require(condition, message):
    if not condition:
        raise ValueError(message)


def fields(obj, names):
    require(isinstance(obj, dict) and obj.keys() == set(names.split()),
            f"expected fields: {names}")


def matches(value, pattern):
    return isinstance(value, str) and re.fullmatch(pattern, value) is not None


def validate(data):
    fields(data, "format fixture runs")
    require(data["format"] == "pl13/v1" and type(data["fixture"]) is bool, "bad header")
    require(isinstance(data["runs"], list) and data["runs"], "expected runs")
    ids = set()
    for run in data["runs"]:
        fields(run, "id repository revision toolchain environment artifacts checks")
        name = run["id"]
        require(matches(name, r"[a-z0-9][a-z0-9_-]*") and name not in ids, "bad or duplicate run")
        ids.add(name)
        require(matches(run["repository"], r"[\w.-]+/[\w.-]+"), "expected owner/repo")
        require(matches(run["revision"], r"[0-9a-f]{40}"), "expected full Git revision")
        require(isinstance(run["environment"], str) and run["environment"].strip(), "empty environment")
        tools = run["toolchain"]
        require(isinstance(tools, dict) and tools, "missing toolchain")
        for tool, version in tools.items():
            require(tool.strip() and matches(version, r"[0-9]+(?:\.[0-9]+){2}"), "expected x.y.z pin")
        fields(run["checks"], "build promise compiler-certificate byte-link")
        for check in run["checks"].values():
            require(isinstance(check, dict), "expected check")
            if check.get("status") == "passed":
                fields(check, "status")
            else:
                fields(check, "status reason")
                require(check["status"] in ("skipped", "failed"), "bad status")
                require(isinstance(check["reason"], str) and check["reason"].strip(), "missing reason")
        files = set()
        require(isinstance(run["artifacts"], list) and run["artifacts"], "missing artifacts")
        for item in run["artifacts"]:
            fields(item, "file bytes sha256")
            path = item["file"]
            require(matches(path, r"[a-z0-9](?:[a-z0-9_.-]*[a-z0-9])?") and path not in files,
                    "expected unique local filename")
            files.add(path)
            require(type(item["bytes"]) is int and item["bytes"] >= 0, "bad size")
            require(matches(item["sha256"], r"[0-9a-f]{64}"), "bad SHA-256")


def measure(root, item):
    path = root / item["file"]
    try:
        if path.is_symlink() or not path.is_file():
            return {"error": "not a regular local file"}
        with path.open("rb") as stream:
            digest = hashlib.sha256()
            size = 0
            for block in iter(lambda: stream.read(65536), b""):
                size += len(block)
                digest.update(block)
    except OSError:
        return {"error": "unreadable file"}
    actual = digest.hexdigest()
    return {"bytes": size, "sha256": actual,
            "size_match": size == item["bytes"], "digest_match": actual == item["sha256"]}


def replay(manifest):
    data = json.loads(manifest.read_text(encoding="utf-8"), object_pairs_hook=unique)
    validate(data)
    report = {"fixture": data["fixture"], "proof_validity": "not_evaluated", "runs": {}}
    for run in data["runs"]:
        files = {a["file"]: measure(manifest.parent, a) for a in run["artifacts"]}
        report["runs"][run["id"]] = {
            "declared_source": {k: run[k] for k in ("repository", "revision", "toolchain", "environment")},
            "reported_checks": run["checks"],
            "observed_files": files,
            "files_match": all(f.get("size_match") and f.get("digest_match") for f in files.values()),
        }
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path, nargs="?", default=Path(__file__).with_name("manifest.json"))
    try:
        report = replay(parser.parse_args().manifest)
    except (ValueError, OSError) as error:
        print(f"invalid manifest: {error}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if all(r["files_match"] for r in report["runs"].values()) else 1


if __name__ == "__main__":
    sys.exit(main())
