"""Run a single offline template job and validate the exact expected exports."""
import argparse
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import re
import secrets

from .workbench_template import PIN

OPS = {
    "compile-wide": {"wide.so"},
    "solana-readiness": {"solana-receipt.json"},
    "alpha-replay": {"alpha.bin", "alpha-replay.json"},
}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("operation", choices=OPS)
    p.add_argument("--template", required=True, help="ID of the access-controlled E2B template")
    p.add_argument("--revision", default=PIN)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--confirm-run", action="store_true")
    a = p.parse_args()
    if not a.confirm_run:
        p.error("no VM started; --confirm-run is required")
    if not os.environ.get("E2B_API_KEY"):
        p.error("set a fresh E2B_API_KEY locally")
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.:/-]{2,127}", a.template):
        p.error("invalid template ID")
    if not re.fullmatch(r"[0-9a-f]{40}", a.revision):
        p.error("invalid revision")
    if a.out.exists() or not a.out.parent.is_dir():
        p.error("--out must be a new directory under an existing parent")
    from e2b import Sandbox
    remote = "/tmp/crust-workbench-" + secrets.token_hex(8)
    with ExitStack() as cleanup:
        vm = Sandbox.create(template=a.template, secure=True, allow_internet_access=False, timeout=240)
        cleanup.callback(vm.kill)
        result = vm.commands.run(f"/usr/local/bin/crust-workbench {a.operation} --out {remote}", timeout=180)
        if result.exit_code:
            raise RuntimeError("workbench runtime failed")
        r = json.loads(result.stdout)
        if (r.get("schema") != "crust/e2b-workbench/v1" or r.get("operation") != a.operation
                or r.get("revision") != a.revision or r.get("deployed") is not False
                or r.get("network_verification") is not False or not isinstance(r.get("artifacts"), dict)
                or set(r["artifacts"]) != OPS[a.operation]):
            raise RuntimeError("runtime receipt differs from the request")
        files = {}
        for name, sha in r["artifacts"].items():
            raw = bytes(vm.files.read(f"{remote}/{name}", format="bytes"))
            if len(raw) > 1_048_576 or hashlib.sha256(raw).hexdigest() != sha:
                raise RuntimeError("artifact size or digest mismatch")
            files[name] = raw
        a.out.mkdir(mode=0o700)
        for name, raw in files.items():
            (a.out / name).write_bytes(raw)
        (a.out / "runtime-receipt.json").write_text(json.dumps(r, indent=2) + "\n")
        print(json.dumps(r))


if __name__ == "__main__":
    main()
