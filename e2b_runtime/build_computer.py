"""Build the Crust Computer: an E2B Linux desktop with a real `crust` binary already on it.

    python3 scripts/build_release.py --target linux-x64 --with-z3 --out release-out
    export E2B_API_KEY=...
    python3 -m e2b_runtime.build_computer --binary release-out/crust-linux-x64-z3.tar.gz --confirm-build

Then set CRUST_COMPUTER_TEMPLATE=crust-computer where the site runs. Without it, a computer starts from
E2B's plain desktop and installs Crust while you wait. Building uses your E2B account, so it needs
--confirm-build. The build stops if the binary cannot prove the starter program.
"""
from __future__ import annotations

import argparse
import hashlib
import os
from pathlib import Path
import re
import shutil
import tempfile

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = "crust-linux-x64-z3.tar.gz"
WORK = "/home/user/crust-workspace"


def commands(sha256: str) -> tuple[str, str]:
    """The root step that installs the binary, and the user step that proves it works."""
    if not re.fullmatch(r"[0-9a-f]{64}", sha256):
        raise ValueError("a SHA-256 digest is required")
    install = (f"set -eu; echo '{sha256}  /tmp/{ARCHIVE}' | sha256sum -c -; mkdir -p /opt/crust; "
               f"tar -xzf /tmp/{ARCHIVE} -C /opt/crust; install -m 0755 /opt/crust/crust /usr/local/bin/crust; "
               f"rm -f /tmp/{ARCHIVE} /opt/crust/crust; chown -R user:user {WORK}")
    prove = (f"set -eu; cd {WORK}; crust new solana-program --out my_program.crust; "
             "crust program my_program.crust --out-dir build; test -s build/agent_budget.so")
    return install, prove


def build(binary: Path, alias: str = "crust-computer", cpu_count: int = 2, memory_mb: int = 4096):
    if not re.fullmatch(r"[a-z][a-z0-9-]{2,47}", alias):
        raise ValueError("use a lowercase alias (3-48 chars: a-z, 0-9, -)")
    if not binary.is_file():
        raise ValueError(f"{binary} does not exist; build it with scripts/build_release.py first")
    if not os.environ.get("E2B_API_KEY"):
        raise ValueError("E2B_API_KEY must be set in the environment")
    from e2b import Template, default_build_logger

    install, prove = commands(hashlib.sha256(binary.read_bytes()).hexdigest())
    before = os.getcwd()
    with tempfile.TemporaryDirectory(prefix="crust-computer-") as folder:
        shutil.copy2(binary, Path(folder) / ARCHIVE)
        shutil.copytree(ROOT / "examples/programs", Path(folder) / "examples")
        os.chdir(folder)
        try:
            template = (Template(file_context_path=folder).from_template("desktop")
                        .set_user("root")
                        .copy(ARCHIVE, f"/tmp/{ARCHIVE}")
                        .copy("examples", f"{WORK}/examples")
                        .run_cmd(install)
                        .set_user("user")
                        .run_cmd(prove))
            return Template.build(template, alias, cpu_count=cpu_count, memory_mb=memory_mb,
                                  on_build_logs=default_build_logger())
        finally:
            os.chdir(before)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--binary", type=Path, required=True)
    p.add_argument("--alias", default="crust-computer")
    p.add_argument("--confirm-build", action="store_true", help="authorize one template build on your E2B account")
    a = p.parse_args()
    if not a.confirm_build:
        p.error("nothing was built; add --confirm-build to use your E2B account")
    info = build(a.binary, a.alias)
    print(f"Built {a.alias} ({info.template_id}). Set CRUST_COMPUTER_TEMPLATE={a.alias} on the site.")


if __name__ == "__main__":
    main()
