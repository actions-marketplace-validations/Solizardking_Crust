"""What is known about one build, and what is not.

Everything is tied to the SHA-256 of the exact bytes. Change the source and the recorded evidence
stops applying, because the hash no longer matches. Missing evidence is reported as missing.
"""
from __future__ import annotations

import base64
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import platform
import re

from compiler.version import compiler_sha256

ROOT = Path(__file__).resolve().parents[1]
FOLDERS = ("native/receipts", "verify/receipts", "benchmarks/loop")
REPLAY_CASES = {"sbpf-draft-amm": 200, "sbpf-finance-full": 280}


@lru_cache(maxsize=1)
def compiler_digest() -> str:
    """One hash over every compiler source file, by name and content."""
    return compiler_sha256()


def commit() -> str | None:
    for name in ("RENDER_GIT_COMMIT", "RAILWAY_GIT_COMMIT_SHA", "CRUST_COMMIT"):
        value = os.environ.get(name, "")
        if re.fullmatch(r"[0-9a-f]{40}", value):
            return value
    return None


@lru_cache(maxsize=1)
def _receipts() -> dict:
    """SHA-256 to the committed receipts that name it."""
    found = {}
    for folder in FOLDERS:
        for path in sorted((ROOT / folder).glob("*.json")):
            for digest in set(re.findall(r'"([0-9a-f]{64})"', path.read_text(encoding="utf-8"))):
                found.setdefault(digest, []).append(path.relative_to(ROOT).as_posix())
    return found


def proof_scope(sha256: str) -> dict:
    """Proofs about these exact bytes. A proof about a model or a source file does not count here."""
    proved, undecided = [], []
    for name in _receipts().get(sha256, ()):
        data = json.loads((ROOT / name).read_text(encoding="utf-8"))
        if data.get("elf_sha256") == sha256 and isinstance(data.get("results"), list):
            for r in data["results"]:
                (proved if r.get("status") == "proved" else undecided).append(
                    {"covers": r["name"], "paths": r.get("paths"), "solver": data.get("solver"), "receipt": name})
        one = data.get("binary_proof")
        if isinstance(one, dict) and sha256 in (one.get("elf_sha256"), one.get("sha256")):
            proved.append({"covers": one.get("function") or data.get("protocol"), "paths": one["result"]["paths"],
                           "solver": one.get("solver"), "receipt": name})
    if not proved:
        return {"status": "none", "summary": "No proof covers these exact bytes.", "proved": [], "undecided": undecided}
    return {"status": "partial", "proved": proved, "undecided": undecided,
            "summary": "Proved: " + ", ".join(p["covers"] for p in proved) + ". Nothing else in this program is proved."}


def live_proof(row: dict) -> dict:
    """The proof that was just made of these exact bytes and the rules in their source."""
    rules, good = row["rules"], [r for r in row["rules"] if r["status"] == "proved"]
    label = lambda r: {"covers": f"{r['instruction']}: {r['rule']}"}
    whole = row["bytes"]["status"] == "proved"
    if row["status"] != "proved":
        status, summary = "failed", f"Not proved. {len(good)} of {len(rules)} rules hold."
    elif not rules:
        status, summary = "bytes", "The bytes do what the source says. No rules are written, so none were proved."
    else:
        status, summary = "proved", f"The bytes do what the source says, and all {len(rules)} rules hold for every input."
    return {"status": status, "summary": summary + " Made just now with Z3." * whole,
            "proved": [label(r) for r in good], "undecided": [label(r) for r in rules if r["status"] != "proved"]}


def live_replay(target: str, elf: bytes) -> dict:
    """Run the build in a local Solana VM against its reference, when this target has one."""
    none = {"status": "not_run", "cases": 0}
    try:
        import solders  # noqa: F401
        from native import bench_loop
    except ImportError:
        return dict(none, summary="Not run: the local Solana VM is not installed on this server.")
    name = target.removeprefix("sbpf-")
    try:
        if target in REPLAY_CASES:
            r = bench_loop.LOADS[name](elf, 20261222, REPLAY_CASES[target])
            cases, wrong = r["transactions"], r["mismatches"]
        elif name in bench_loop.REPLAYS:
            cases, wrong = len(bench_loop.REPLAYS[name](elf)["cases"]), 0
        else:
            return dict(none, summary="Not run: this target has no replay in Studio.")
    except Exception as exc:                                # a refused or wrong result, or a VM that would not start
        return {"status": "failed", "cases": 0, "summary": f"The replay did not pass ({type(exc).__name__})."}
    return {"status": "failed" if wrong else "passed", "cases": cases, "wrong": wrong,
            "runtime": f"LiteSVM (solders {solders.__version__})",
            "summary": f"{cases} local cases, {wrong} wrong." if wrong else f"{cases} local cases, all as expected."}


def _digest(result: dict) -> str:
    if "sha256" in result:
        return result["sha256"]
    return hashlib.sha256(json.dumps(result.get("files", {}), sort_keys=True).encode()).hexdigest()


def with_evidence(source: str, result: dict, again: dict | None = None, replay: bool = False) -> dict:
    digest = _digest(result)
    native = result.get("status") == "compiled_sbpf"
    evidence = {
        "schema": "crust/build-evidence/v1", "target": result.get("target"),
        "source_sha256": hashlib.sha256(source.encode("utf-8")).hexdigest(), "artifact_sha256": digest,
        "artifact_bytes": result.get("size_bytes"),
        "built_twice": None if again is None else "same bytes" if _digest(again) == digest else "different bytes",
        "toolchain": {"compiler_sha256": compiler_digest(), "commit": commit(), "python": platform.python_version()},
        "proof": proof_scope(digest) if native else {
            "status": "none", "proved": [], "undecided": [], "summary": "No proof covers this output."},
        "replay": live_replay(result["target"], base64.b64decode(result["binary_b64"])) if native and replay else {
            "status": "not_run", "cases": 0, "summary": "Not run for this kind of output." if not native else "Not run."},
        "recorded_in": _receipts().get(digest, []) if native else [],
        "not_covered": ["a security audit", "deployment", "anything outside the proof and replay named here"],
    }
    return dict(result, evidence=evidence)
