"""Local-only runner for the Crust GitHub composite action."""
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile


def _workspace_file(workspace, relative, suffixes, label):
    if not relative or Path(relative).is_absolute():
        raise ValueError(f"{label} must be workspace-relative")
    source = (workspace / relative).resolve()
    if not source.is_relative_to(workspace) or not source.is_file():
        raise ValueError(f"{label} must be an existing file inside the workspace")
    if suffixes and source.suffix not in suffixes:
        raise ValueError(f"{label} must be an existing {'/'.join(sorted(suffixes))} file inside the workspace")
    return source


def main():
    mode = os.environ.get("CRUST_ACTION_MODE", "check")
    if mode not in {"check", "compile", "gate", "verify-artifact"}:
        raise ValueError("mode must be check, compile, gate, or verify-artifact")
    root = Path(__file__).resolve().parents[1]
    env = dict(os.environ)
    for name in ("CRUST_PROVER_URL", "CRUST_PROVER_API_KEY", "CRUST_ARISTOTLE_LIVE",
                 "PYTHONPATH", "PYTHONHOME"):
        env.pop(name, None)
    command = [sys.executable, "-E", "-s", str(root / "crust"), mode]
    spec = env.get("CRUST_ACTION_SPEC", "")
    chain = env.get("CRUST_ACTION_CHAIN", "")
    package = ""
    receipt = ""
    if mode == "gate":
        if spec or chain:
            raise ValueError("gate only runs the bundled corpus; omit spec and chain")
        lean = env.get("CRUST_LEAN", "lean")
        output = subprocess.check_output([lean, "--version"], cwd=root, env=env, text=True,
                                         encoding="utf-8", timeout=15)
        if not re.search(r"\bversion 4\.36\.0(?:,|\s|$)", output):
            raise ValueError("gate requires Lean 4.36.0 on PATH or at CRUST_LEAN")
        fidelity = "model-level"
    elif mode == "verify-artifact":
        if chain:
            raise ValueError("chain is only valid in compile mode")
        workspace = Path(env["GITHUB_WORKSPACE"]).resolve()
        artifact = _workspace_file(
            workspace, env.get("CRUST_ACTION_ARTIFACT", ""),
            {".so", ".elf", ""}, "artifact")
        abi = env.get("CRUST_ACTION_ABI", "")
        if not abi:
            raise ValueError("verify-artifact mode requires abi")
        abi_path = Path(abi)
        if abi_path.suffix == ".json" or "/" in abi or "\\" in abi:
            abi = str(_workspace_file(workspace, abi, {".json"}, "abi"))
        command = [sys.executable, "-E", "-s", str(root / "crust"),
                   "verify-artifact", str(artifact), "--abi", abi]
        if spec:
            spec_file = _workspace_file(workspace, spec, {".crust", ".json"}, "spec")
            command += ["--spec", str(spec_file)]
        vectors = env.get("CRUST_ACTION_VECTORS", "")
        if vectors:
            command += ["--vectors", str(_workspace_file(workspace, vectors, {".json"}, "vectors"))]
        opcode = env.get("CRUST_ACTION_OPCODE", "")
        if opcode:
            command += ["--opcode", str(int(opcode))]
        require = env.get("CRUST_ACTION_REQUIRE_PROVED", "false").strip().lower()
        if require in {"1", "true", "yes"}:
            command.append("--require-proved")
        receipt = str(Path(env["RUNNER_TEMP"]) / "crust-verify-artifact.json")
        command += ["--out", receipt]
        fidelity = "artifact-receipt"
    else:
        workspace = Path(env["GITHUB_WORKSPACE"]).resolve()
        if not spec or Path(spec).is_absolute():
            raise ValueError("spec must be workspace-relative")
        source = (workspace / spec).resolve()
        if not source.is_relative_to(workspace) or source.suffix != ".crust" or not source.is_file():
            raise ValueError("spec must be an existing .crust file inside the workspace")
        command.append(str(source))
        fidelity = "source-check-only"
        if mode == "compile":
            if chain not in {"solana", "bitcoin", "ethereum", "zcash", "cardano"}:
                raise ValueError("compile mode requires a supported chain")
            package = tempfile.mkdtemp(prefix="crust-action-", dir=env["RUNNER_TEMP"])
            command += ["--chain", chain, "--out-dir", package, "--with-compact"]
            fidelity = "model-package-not-proved"
        elif chain:
            raise ValueError("chain is only valid in compile mode")
    rc = subprocess.run(command, cwd=root, env=env, timeout=600).returncode
    if rc:
        return rc
    if mode == "verify-artifact" and receipt:
        import json
        report = json.loads(Path(receipt).read_text(encoding="utf-8"))
        symbolic = report.get("symbolic", {}).get("status")
        replay = report.get("replay", {}).get("status")
        if symbolic == "proved":
            fidelity = "artifact-proved-model"
        elif replay == "passed":
            fidelity = "artifact-replay-only"
        else:
            fidelity = "artifact-unknown"
    with open(env["GITHUB_OUTPUT"], "a", encoding="utf-8") as out:
        out.write(f"fidelity={fidelity}\npackage-dir={package}\nreceipt={receipt}\n")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (KeyError, ValueError, OSError, subprocess.SubprocessError) as exc:
        print(f"Crust action: {exc}", file=sys.stderr)
        raise SystemExit(2)
