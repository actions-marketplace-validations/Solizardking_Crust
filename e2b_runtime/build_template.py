"""Build a private E2B Crust template with pinned Crust, Lean 4.36.0, Solders, and optional Solana CLI."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import re

from .runtime import LEAN_COMMIT, REV

HERE = Path(__file__).resolve().parent
LEAN_URL = "https://github.com/leanprover/lean4/releases/download/v4.36.0/lean-4.36.0-linux.tar.zst"
DEFAULT_LEAN_SHA256 = "2b7ab1ed8b92d2e6abfaf41344823b510064dbc9c0260cac73eb496ab2dea6eb"


def build_template(
    alias: str,
    lean_sha256: str = DEFAULT_LEAN_SHA256,
    rev: str = REV,
    include_solana_cli: bool = False,
    cpu_count: int = 2,
    memory_mb: int = 4096,
):
    if not re.fullmatch(r"[a-z][a-z0-9-]{2,47}", alias):
        raise ValueError("use a project-specific lowercase alias (3-48 chars: a-z, 0-9, -)")
    if not re.fullmatch(r"[0-9a-f]{64}", lean_sha256):
        raise ValueError("a pinned official Lean archive SHA-256 digest is required")
    if not re.fullmatch(r"[0-9a-f]{40}", rev):
        raise ValueError("rev must be a 40-char git commit SHA")
    if not os.environ.get("E2B_API_KEY"):
        raise ValueError("E2B_API_KEY must be set in the environment")

    from e2b import Template, default_build_logger

    solana_step = ""
    if include_solana_cli:
        solana_step = (
            "curl -sSfL https://release.anza.xyz/v2.2.14/solana-release-x86_64-unknown-linux-gnu.tar.bz2 "
            "-o /tmp/solana.tar.bz2 && "
            "mkdir -p /opt/solana && tar -xjf /tmp/solana.tar.bz2 --strip-components=1 -C /opt/solana && "
            "ln -sf /opt/solana/bin/solana /usr/local/bin/solana && "
            "ln -sf /opt/solana/bin/solana-keygen /usr/local/bin/solana-keygen && "
            "rm -f /tmp/solana.tar.bz2; "
        )

    install = (
        "set -eu; apt-get update; apt-get install -y --no-install-recommends "
        "bzip2 ca-certificates curl git jq python3 python3-venv zstd; "
        "git init /opt/crust; git -C /opt/crust remote add origin https://github.com/Solizardking/Crust.git; "
        f"git -C /opt/crust fetch --depth=1 origin {rev}; "
        f"git -C /opt/crust checkout --detach {rev}; "
        f"test \"$(git -C /opt/crust rev-parse HEAD)\" = {rev}; "
        f"printf '%s\\n' {rev} >/opt/crust/.crust-e2b-revision; "
        "python3 -m venv /opt/crust-venv; "
        "/opt/crust-venv/bin/python -m pip install --only-binary=:all: "
        "solders==0.29.0 jsonalias==0.1.1 typing_extensions==4.16.0 cryptography==46.0.5; "
        "mkdir -p /opt/lean; "
        f"curl -fSL --max-time 300 {LEAN_URL} -o /tmp/crust-lean.tar.zst; "
        f"echo '{lean_sha256}  /tmp/crust-lean.tar.zst' | sha256sum -c -; "
        "tar --zstd -xf /tmp/crust-lean.tar.zst --strip-components=1 -C /opt/lean; "
        f"/opt/lean/bin/lean --version | grep -F {LEAN_COMMIT}; "
        "rm -f /tmp/crust-lean.tar.zst; "
        + solana_step
        + "rm -rf /opt/crust/.git /var/lib/apt/lists/*"
    )

    prev_cwd = os.getcwd()
    os.chdir(HERE)
    try:
        template = (
            Template()
            .from_image("debian:bookworm-slim")
            .set_user("root")
            .run_cmd(install)
            .copy("runtime.py", "/opt/crust-runtime.py")
            .run_cmd(
                "set -eu; p=/opt/crust-venv/bin/python; "
                "test -f /opt/crust-runtime.py; "
                "$p /opt/crust-runtime.py compile --out /tmp/crust-build-smoke; "
                "rm -rf /tmp/crust-build-smoke"
            )
        )
        info = Template.build(
            template,
            alias,
            cpu_count=cpu_count,
            memory_mb=memory_mb,
            on_build_logs=default_build_logger(),
        )
        return info
    finally:
        os.chdir(prev_cwd)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--alias", required=True)
    p.add_argument("--lean-sha256", default=DEFAULT_LEAN_SHA256,
                   help="pinned SHA-256 of the official Lean Linux x86_64 archive")
    p.add_argument("--rev", default=REV, help="pinned 40-char Crust git commit")
    p.add_argument("--with-solana-cli", action="store_true",
                   help="also install Agave Solana CLI inside the E2B template")
    p.add_argument("--confirm-build", action="store_true",
                   help="authorize one provider template build")
    a = p.parse_args()
    if not a.confirm_build:
        p.error("no build started; use --confirm-build after reviewing your E2B limits")
    info = build_template(
        alias=a.alias,
        lean_sha256=a.lean_sha256,
        rev=a.rev,
        include_solana_cli=a.with_solana_cli,
    )
    print(f"Built template: {info.template_id} (alias={a.alias})")


if __name__ == "__main__":
    main()
