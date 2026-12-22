"""One command for the x402 release preview: build, prove, call and replay.

    ./crust x402-preview --out-dir /tmp/x402-preview

Each step is a separate claim and gets its own section in the receipt. A step
that fails stops the run. Nothing here uses a wallet or a public RPC endpoint.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = ROOT / "chains/demos/x402_release.crust"
APP = ROOT / "sdk/x402-release"
REFERENCE = ROOT / "native/receipts/x402-release.json"
SCHEMA = "crust/x402-release-preview/v1"
LEAN_VERSION = "4.36.0"


class PreviewError(RuntimeError):
    pass


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def run(cmd, log: Path, cwd: Path = ROOT, **kwargs) -> str:
    """Run a command, keep its output in ``log``, and return stdout."""
    done = subprocess.run([str(c) for c in cmd], cwd=cwd, text=True, capture_output=True, **kwargs)
    log.write_text(done.stdout + done.stderr, encoding="utf-8")
    if done.returncode:
        tail = "\n".join((done.stderr or done.stdout).strip().splitlines()[-12:])
        raise PreviewError(f"{Path(str(cmd[0])).name} failed (full output in {log})\n{tail}")
    return done.stdout


def _version(cmd) -> str:
    try:
        return subprocess.run(cmd, cwd=ROOT, text=True, capture_output=True, timeout=120).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def find_tools(agave: bool, validator: str | None) -> dict:
    """Locate everything first, so one run reports every missing tool."""
    from prover.engine import find_lean
    missing = []
    lean = find_lean()
    if not lean or LEAN_VERSION not in _version([lean, "--version"]):
        missing.append(f"Lean {LEAN_VERSION}: install elan from https://github.com/leanprover/elan, then run "
                       f"`elan toolchain install leanprover/lean4:v{LEAN_VERSION}`")
    try:
        import z3
        solver = z3.get_version_string()
    except ImportError:
        solver = None
        missing.append("Z3: python3 -m pip install z3-solver")
    cargo = shutil.which("cargo")
    if not cargo:
        missing.append("Rust: install rustup from https://rustup.rs (the pinned toolchain installs itself)")
    node = shutil.which("node")
    parts = re.findall(r"\d+", _version([node, "--version"])) if node else []
    if not parts or (int(parts[0]), int(parts[1])) < (22, 6):
        missing.append("Node 22.6 or newer: https://nodejs.org")
    if agave:
        validator = validator or shutil.which("solana-test-validator")
        if not validator or not Path(validator).is_file():
            missing.append("Agave: install the Solana CLI, or pass --validator PATH to solana-test-validator")
    if missing:
        raise PreviewError("missing tools\n  - " + "\n  - ".join(missing))
    return dict(lean=lean, z3=solver, cargo=cargo, node=node, validator=validator if agave else None)


def git_revision() -> dict:
    sha = _version(["git", "rev-parse", "HEAD"])
    return {"commit": sha or None, "clean": bool(sha) and not _version(["git", "status", "--porcelain"])}


def prove_rules(lean: str, out: Path) -> dict:
    """Kernel-check the obligations and the link to the settlement model."""
    from prover.engine import prove_spec, receipt_bytes
    receipt = prove_spec(SPEC)
    (out / "rules.receipt.json").write_bytes(receipt_bytes(receipt))
    total = len(receipt["obligations"])
    proved = [o["name"] for o in receipt["obligations"]
              if o["status"] == "proved" and o["backend"] == "lean-local"]
    if not total or len(proved) != total:
        raise PreviewError("Lean did not prove every obligation; see rules.receipt.json")
    with tempfile.TemporaryDirectory() as tmp:
        run([lean, "-DwarningAsError=true", "-o", Path(tmp) / "X402Settlement.olean",
             ROOT / "native/X402Settlement.lean"], out / "lean-model.log")
        text = run([lean, "-DwarningAsError=true", ROOT / "native/X402Release.lean"], out / "lean-link.log",
                   env={**os.environ, "LEAN_PATH": tmp})
    if "sorryAx" in text or "admitted_iff_model_releases" not in text:
        raise PreviewError("the Lean link to the settlement model was not checked")
    return {"checker": f"Lean {LEAN_VERSION}", "status": "proved",
            "obligations": f"{len(proved)}/{total}",
            "model_link": "Crust.X402Release.admitted_iff_model_releases",
            "scope": "the release rules, not the compiled program"}


def clients_agree(app: Path, node: str, out: Path) -> dict:
    request = out / "client-request.json"
    request.write_text(run([app, "--request"], out / "client-request.log"), encoding="utf-8")
    built = out / "typescript-instruction.json"
    built.write_text(run([node, "--experimental-strip-types", "--no-warnings", APP / "ts/encode.ts", request],
                         out / "typescript.log"), encoding="utf-8")
    return json.loads(run([app, "--compare", built], out / "client-compare.log"))


def preview(out: Path, agave: bool = False, validator: str | None = None, say=print) -> dict:
    out = out.resolve()
    if out.exists():
        raise PreviewError(f"{out} already exists; choose a new directory")
    tools = find_tools(agave, validator)
    out.mkdir(parents=True)

    from compiler.sbpf_x402_release import compile_x402_release
    from verify.x402_release import receipt as byte_proof
    source = SPEC.read_text(encoding="utf-8")
    image = compile_x402_release(source)
    elf = out / "x402-release.so"
    elf.write_bytes(image)
    digest = sha256(image)
    say(f"build     {len(image)} bytes, sha256 {digest}")

    rules = prove_rules(tools["lean"], out)
    say(f"rules     {rules['obligations']} obligations proved, and linked to the settlement model")

    proof = byte_proof(image, source)
    (out / "bytes.receipt.json").write_text(json.dumps(proof, indent=2) + "\n", encoding="utf-8")
    if proof["result"]["status"] != "proved":
        raise PreviewError("the binary was not proved: "
                           + (proof["result"].get("reason") or proof["result"]["status"]))
    say(f"binary    proved against the rules on all {proof['result']['paths']} paths")

    say("app       building the Rust app (the first build takes a few minutes)")
    # Run inside the crate so that rustup reads its pinned rust-toolchain.toml.
    run([tools["cargo"], "build", "--locked"], out / "cargo.log", cwd=APP,
        env={k: v for k, v in os.environ.items() if k != "RUSTUP_TOOLCHAIN"})
    target = Path(os.environ.get("CARGO_TARGET_DIR", APP / "target"))
    app = (target if target.is_absolute() else APP / target) / "debug" / (
        "x402-release.exe" if os.name == "nt" else "x402-release")
    clients = clients_agree(app, tools["node"], out)
    say(f"clients   Rust and TypeScript agree on {clients['instruction_bytes']} bytes "
        f"and {clients['accounts']} accounts")

    runtimes = []
    for name, extra in [("litesvm", [])] + ([("agave", ["--validator", tools["validator"]])] if agave else []):
        report = json.loads(run([app, "--elf", elf, *extra], out / f"{name}.log"))
        runtimes.append(report)
        say(f"replay    {report['runtime']}: {sum(c['passed'] for c in report['cases'])}"
            f"/{len(report['cases'])} cases passed")

    receipt = {
        "schema": SCHEMA,
        "instruction": "release_escrow",
        "revision": git_revision(),
        "source": {"path": str(SPEC.relative_to(ROOT)), "sha256": sha256(source.encode("utf-8"))},
        "binary": {"bytes": len(image), "sha256": digest},
        "rules_proof": rules,
        "binary_proof": proof,
        "clients": clients,
        "runtimes": runtimes,
        "execution": {
            "real": ["the exact ELF above", "both SPL Token transfers", "PDA derivation and signing",
                     "the clock sysvar", "transaction rollback"],
            "seeded": ["the escrow, settlement-state, settled-nonce, mint and token accounts are written "
                       "directly, because no program here creates them"],
            "mocked": [],
        },
        "not_implemented": ["initialize", "create_escrow", "refund_escrow", "record_payment"],
        "not_claimed": ["a deployment", "a security audit", "correctness of the compiler for other sources"],
    }
    if REFERENCE.is_file():
        want = json.loads(REFERENCE.read_text(encoding="utf-8"))
        receipt["matches_committed_binary"] = want["binary"]["sha256"] == digest
        if not receipt["matches_committed_binary"]:
            raise PreviewError(f"built {digest}, but the committed receipt names {want['binary']['sha256']}")
        say("match     same binary as the committed receipt")
    (out / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    say(f"receipt   {out / 'receipt.json'}")
    return receipt
