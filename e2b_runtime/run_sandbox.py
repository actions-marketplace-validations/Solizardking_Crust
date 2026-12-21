"""Start one isolated E2B VM, run one named Crust job, download checked artifacts."""
from __future__ import annotations

import argparse
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import re
import secrets

from .runtime import OPS, OUTPUTS, REV


def run_job_cli(operation: str, template: str, out: Path,
                source: Path | None = None, target: str | None = None) -> dict:
    if not re.fullmatch(r"[A-Za-z0-9/_:.-]{3,128}", template):
        raise ValueError("invalid template identifier")
    if not os.environ.get("E2B_API_KEY"):
        raise ValueError("E2B_API_KEY must be set in the environment")
    if out.exists() or not out.parent.is_dir():
        raise ValueError("--out must be a new directory under an existing parent")

    from e2b import Sandbox

    remote = "/tmp/crust-job-" + secrets.token_hex(8)
    with ExitStack() as cleanup:
        sb = Sandbox.create(template=template, timeout=180, secure=True, allow_internet_access=False)
        cleanup.callback(sb.kill)
        cmd = f"/opt/crust-venv/bin/python /opt/crust-runtime.py {operation} --out {remote} --lean /opt/lean/bin/lean"
        if operation == "compile-source":
            if not source or not target:
                raise ValueError("compile-source requires --source and --target")
            remote_src = f"/tmp/input-{secrets.token_hex(6)}.crust"
            sb.files.write(remote_src, source.read_text(encoding="utf-8"))
            cmd += f" --source {remote_src} --target {target}"
        result = sb.commands.run(cmd, timeout=120)
        if result.exit_code != 0:
            raise RuntimeError(f"remote Crust job failed: {(result.stderr or result.stdout)[-1000:]}")
        receipt = json.loads(result.stdout)
        hashes = receipt.get("artifacts", {})
        if receipt.get("schema") != "crust/e2b-runtime/v1" or receipt.get("operation") != operation:
            raise RuntimeError("remote receipt schema or operation mismatch")
        if operation != "compile-source":
            if (receipt.get("crust_revision") != REV
                    or receipt.get("deployed") is not False
                    or set(hashes) != set(OUTPUTS[operation])):
                raise RuntimeError("remote receipt does not match the requested job")
        files = {}
        for name, expected in hashes.items():
            raw = bytes(sb.files.read(remote + "/" + name, format="bytes"))
            if len(raw) > 2**20 or hashlib.sha256(raw).hexdigest() != expected:
                raise RuntimeError("artifact failed size or digest check: " + name)
            files[name] = raw
        out.mkdir(mode=0o700)
        for name, raw in files.items():
            (out / name).write_bytes(raw)
        (out / "runtime-receipt.json").write_text(json.dumps(receipt, indent=2) + "\n")
    return receipt


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("operation", choices=OPS)
    p.add_argument("--template", required=True, help="ID or alias of the authorized private template")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--source", type=Path, default=None)
    p.add_argument("--target", default=None)
    p.add_argument("--confirm-run", action="store_true", help="authorize one short sandbox run")
    a = p.parse_args()
    if not a.confirm_run:
        p.error("no VM started: use --confirm-run")
    receipt = run_job_cli(a.operation, a.template, a.out, a.source, a.target)
    print(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    main()
