"""Private, pinned Crust compiler / proof workbench; never publishes itself."""
import argparse
import os
import re

from .build_template import DEFAULT_LEAN_SHA256, LEAN_URL
from .runtime import LEAN_COMMIT

PIN = "c8dcd25657eb0941f9e1ac47e78cf3f3a296a567"
ALIAS = "crust-workbench-v2"


def install(profile=PIN):
    if not re.fullmatch("[0-9a-f]{40}", profile):
        raise ValueError("Crust revision must be a full SHA")
    return f"""set -eu
export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y --no-install-recommends ca-certificates curl git zstd python3 python3-venv binutils libpython3.11
# Debian stores the bundled PSF and downstream notices in package documentation.
if [ ! -f /usr/lib/python3.11/LICENSE.txt ]; then
  install -m 644 /usr/share/doc/python3.11/copyright /usr/lib/python3.11/LICENSE.txt
fi
git init -q /opt/crust
git -C /opt/crust fetch -q --depth=1 https://github.com/Solizardking/Crust.git {profile}
git -C /opt/crust checkout -q --detach FETCH_HEAD
test "$(git -C /opt/crust rev-parse HEAD)" = '{profile}'
printf '%s\\n' '{profile}' >/opt/crust/.crust-e2b-revision
python3 -m venv /opt/crust-venv
p=/opt/crust-venv/bin/python
"$p" -m pip install --no-cache-dir --only-binary=:all: -r /opt/crust/native/requirements-replay.txt -r /opt/crust/requirements-pq.txt pyinstaller==6.13.0
mkdir /opt/lean
curl --proto '=https' -fSL --max-time 300 '{LEAN_URL}' -o /tmp/crust-lean.tar.zst
printf '%s  %s\\n' '{DEFAULT_LEAN_SHA256}' /tmp/crust-lean.tar.zst | sha256sum -c -
tar --zstd -xf /tmp/crust-lean.tar.zst -C /opt/lean --strip-components=1
/opt/lean/bin/lean --version | grep -F '{LEAN_COMMIT}'
cd /opt/crust
"$p" scripts/build_release.py --target linux-x64 --out /tmp/crust-release
mkdir /opt/crust-bin
tar -xzf /tmp/crust-release/crust-linux-x64.tar.gz -C /opt/crust-bin
install -m 755 /opt/crust-bin/crust /usr/local/bin/crust
printf '%s\\n' '#!/bin/sh' 'cd /opt/crust' 'exec /opt/crust-venv/bin/python -m e2b_runtime.workbench_job "$@"' >/usr/local/bin/crust-workbench
chmod 755 /usr/local/bin/crust-workbench
rm -rf /opt/crust/.git /tmp/crust-release /tmp/crust-lean.tar.zst /var/lib/apt/lists/*
"""


def template(revision=PIN):
    from e2b import Template
    return (Template().from_image("debian:bookworm-slim").set_user("root")
            .run_cmd(install(revision))
            .copy("e2b_runtime/workbench_job.py", "/opt/crust/e2b_runtime/workbench_job.py")
            .run_cmd("id user >/dev/null 2>&1 || useradd -m -s /bin/sh user; chmod -R a+rX /opt/crust /opt/crust-bin /opt/crust-venv /opt/lean")
            .set_envs({"CRUST_LEAN": "/opt/lean/bin/lean", "PATH": "/opt/lean/bin:/usr/local/bin:/usr/bin:/bin"})
            .set_user("user")
            .run_cmd("crust-workbench self-test --out /tmp/crust-template-self-test && rm -rf /tmp/crust-template-self-test"))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--alias", default=ALIAS)
    p.add_argument("--revision", default=PIN)
    p.add_argument("--print-install", action="store_true")
    p.add_argument("--confirm-build", action="store_true")
    p.add_argument("--ack-authorized-source-upload", action="store_true")
    a = p.parse_args()
    if not re.fullmatch(r"crust-[a-z0-9-]{2,42}", a.alias):
        p.error("use a new crust- alias")
    if a.print_install:
        print(install(a.revision), end="")
        return
    if not a.confirm_build or not a.ack_authorized_source_upload:
        p.error("no build started; explicitly confirm provider build and source processing")
    if not os.path.isfile("e2b_runtime/workbench_job.py"):
        p.error("run from the Crust repository root")
    if not os.environ.get("E2B_API_KEY"):
        p.error("set a fresh E2B_API_KEY via your local secret store")
    from e2b import Template, default_build_logger
    info = Template.build(template(a.revision), a.alias, cpu_count=2, memory_mb=4096,
                          on_build_logs=default_build_logger())
    print(f"Template verified by build smoke: {info.template_id} ({a.alias}). Check team-only visibility before use.")


if __name__ == "__main__":
    main()
