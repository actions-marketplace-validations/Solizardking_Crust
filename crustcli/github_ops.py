"""GitHub repository scaffolding, Actions CI/CD workflow generation, and repo push helpers."""
from __future__ import annotations

import base64
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
from urllib.error import HTTPError
from urllib.request import Request, urlopen

GITHUB_API = "https://api.github.com"

# The Crust that generated workflows run: a reviewed commit on main. Raise it on purpose.
CRUST_COMMIT = "1643befd9ec69c3c57dbfe1932e33398d3166630"

_ACTIONS = {
    "CHECKOUT": "actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683 # v4.2.2",
    "PYTHON": "actions/setup-python@a26af69be951a213d495a4c3e4e4022e16d87065 # v5.6.0",
    "UPLOAD": "actions/upload-artifact@ea165f8d65b6e75b540449e92b4886f43607fa02 # v4.6.2",
    "DOWNLOAD": "actions/download-artifact@d3f86a106a0bac45b974a628896c90dbdf5c8093 # v4.3.0",
}


def _slug(name: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "-", name.strip()).strip("-").lower()
    if not cleaned or len(cleaned) > 64:
        raise ValueError("Project name must produce a 1–64 character slug.")
    return cleaned


def build_e2b_ci_workflow(project_name: str, source_rel: str, target: str, chain: str) -> str:
    if not all(re.fullmatch(r"[A-Za-z0-9_./:-]+", v) for v in (project_name, source_rel, target)):
        raise ValueError("the project, source or target has characters that are not allowed in a workflow")
    if target.startswith("sbpf-"):
        compile_step = (
            f"python3 -m crustcli compile {source_rel} --target {target} --out build/{project_name}.so"
            if target != "sbpf-lifecycle"
            else f"python3 -m crustcli compile stdlib/token.crust --target sbpf-lifecycle --out build/{project_name}.so"
        )
    elif target.startswith("chain:"):
        c = target.split(":", 1)[1]
        compile_step = f"python3 -m crustcli compile {source_rel} --chain {c} --out-dir build/package"
    elif target == "omni":
        compile_step = f"python3 -m crustcli omni {source_rel} --out-dir build/omni"
    else:
        compile_step = f"python3 -m crustcli compile {source_rel} --target ir-json --out build/{project_name}.ir.json"

    return f"""name: Crust E2B Sandbox CI

on:
  push:
    branches: [main]
  pull_request:
    types: [opened, synchronize]
  workflow_dispatch:

permissions:
  contents: read

jobs:
  crust-e2b-verify:
    runs-on: ubuntu-24.04
    timeout-minutes: 10
    steps:
      - uses: {_ACTIONS["CHECKOUT"]}
        with:
          persist-credentials: false

      - name: Set up Python 3.12
        uses: {_ACTIONS["PYTHON"]}
        with:
          python-version: "3.12"

      - name: Install E2B SDK
        run: python -m pip install e2b==2.67.1

      - name: Run isolated Crust build & verification in E2B Sandbox
        env:
          E2B_API_KEY: ${{{{ secrets.E2B_API_KEY }}}}
          CRUST_E2B_TEMPLATE: ${{{{ vars.CRUST_E2B_TEMPLATE || 'crust-studio' }}}}
          SOURCE_FILE: {source_rel}
          TARGET: {target}
        run: |
          python - <<'PY'
          import os, json
          from pathlib import Path
          from e2b import Sandbox

          api_key = os.environ.get("E2B_API_KEY")
          if not api_key:
              print("E2B_API_KEY secret not set; skipping remote sandbox verification.")
              raise SystemExit(0)

          source = Path(os.environ["SOURCE_FILE"]).read_text(encoding="utf-8")
          sb = Sandbox.create(template=os.environ["CRUST_E2B_TEMPLATE"], timeout=180)
          try:
              sb.files.write("/tmp/input.crust", source)
              cmd = (
                  "set -eu; mkdir -p /tmp/out; "
                  "cd /opt/crust; "
                  "/opt/crust-venv/bin/python -m crustcli check /tmp/input.crust; "
                  "{compile_step.replace(source_rel, '/tmp/input.crust').replace('build/', '/tmp/out/')}"
              )
              res = sb.commands.run(cmd, timeout=120)
              print(res.stdout)
              if res.exit_code != 0:
                  print(res.stderr)
                  raise SystemExit(res.exit_code)
          finally:
              sb.kill()
          PY
"""


_DEPLOY_WORKFLOW = """name: Crust Solana Deploy (@NAME@)

# Two jobs. `build` compiles and has no secrets. `deploy` holds the keypair, runs none of
# this repository's code, and only sends the exact bytes that `build` produced.
#
# Crust is pinned to one commit. To upgrade, change it in both jobs.
#
# Mainnet is closed by default. It also needs all of these:
#   1. a `solana-mainnet-beta` environment (Settings > Environments) with required reviewers
#   2. in that environment, the variable MAINNET_DEPLOY_ENABLED set to true
#   3. a run from the default branch, with DEPLOY-MAINNET typed in
on:
  workflow_dispatch:
    inputs:
      cluster:
        description: Target Solana cluster
        required: true
        default: @CLUSTER@
        type: choice
        options:
          - edgenet
          - devnet
          - mainnet-beta
      confirm_mainnet:
        description: Type DEPLOY-MAINNET to authorize mainnet-beta deployment
        required: false
        default: ""
        type: string

permissions: {}

concurrency:
  group: solana-deploy-${{ inputs.cluster }}
  cancel-in-progress: false  # stopping halfway can strand SOL in a buffer account

jobs:
  build:
    runs-on: ubuntu-24.04
    timeout-minutes: 10
    permissions:
      contents: read
    outputs:
      sha256: ${{ steps.compile.outputs.sha256 }}
    steps:
      - uses: @CHECKOUT@
        with:
          path: project
          persist-credentials: false
      - uses: @CHECKOUT@
        with:
          repository: Solizardking/Crust
          ref: @COMMIT@
          path: crust
          persist-credentials: false
      - uses: @PYTHON@
        with:
          python-version: "3.12"
      - name: Compile and inspect
        id: compile
        shell: bash
        working-directory: crust
        run: |
          mkdir -p ../dist
          python3 -m crustcli compile ../project/@SOURCE@ --target @TARGET@ --out ../dist/program.so
          python3 -m crustcli solana inspect ../dist/program.so | tee ../dist/elf-inspect.json
          (cd ../dist && sha256sum program.so | tee program.so.sha256)
          echo "sha256=$(cut -d' ' -f1 ../dist/program.so.sha256)" >> "$GITHUB_OUTPUT"
      - uses: @UPLOAD@
        with:
          name: program-${{ github.run_id }}
          path: dist/*
          if-no-files-found: error
          retention-days: 14

  deploy:
    needs: build
    runs-on: ubuntu-24.04
    timeout-minutes: 20
    environment: solana-${{ inputs.cluster }}
    permissions:
      contents: read
    defaults:
      run:
        shell: bash  # adds pipefail, so a failed command piped to tee fails the job
    env:
      CLUSTER: ${{ inputs.cluster }}
    steps:
      - name: Refuse mainnet unless every gate is open
        if: ${{ inputs.cluster == 'mainnet-beta' }}
        env:
          CONFIRM: ${{ inputs.confirm_mainnet }}
          ENABLED: ${{ vars.MAINNET_DEPLOY_ENABLED }}
          REF: ${{ github.ref }}
          DEFAULT_REF: refs/heads/${{ github.event.repository.default_branch }}
        run: |
          [ "$CONFIRM" = DEPLOY-MAINNET ] || { echo "Blocked: type DEPLOY-MAINNET to confirm."; exit 1; }
          [ "$REF" = "$DEFAULT_REF" ] || { echo "Blocked: mainnet deploys run from the default branch only."; exit 1; }
          [ "$ENABLED" = true ] || { echo "Blocked: MAINNET_DEPLOY_ENABLED is not true in the solana-mainnet-beta environment."; exit 1; }
      - uses: @CHECKOUT@
        with:
          repository: Solizardking/Crust
          ref: @COMMIT@
          persist-credentials: false
      - uses: @PYTHON@
        with:
          python-version: "3.12"
      - uses: @DOWNLOAD@
        with:
          name: program-${{ github.run_id }}
          path: dist
      - name: Check these are the bytes that were built
        env:
          BUILT: ${{ needs.build.outputs.sha256 }}
        run: |
          [ "${#BUILT}" = 64 ]
          echo "$BUILT  dist/program.so" | sha256sum -c -
      - name: Install the pinned Agave CLI
        run: |
          python3 scripts/fetch_solana.py "$RUNNER_TEMP/solana"
          echo "$RUNNER_TEMP/solana" >> "$GITHUB_PATH"
      - name: Deploy
        env:
          CONFIRM_MAINNET: ${{ inputs.confirm_mainnet }}
          SOLANA_DEPLOYER_KEYPAIR: ${{ secrets.SOLANA_DEPLOYER_KEYPAIR }}
          # Each cluster sees only the RPC secrets it uses.
          CRUST_RPC_URL: ${{ inputs.cluster == 'devnet' && secrets.CRUST_RPC_URL || '' }}
          SOLANA_TRACKER_RPC_URL: ${{ inputs.cluster == 'mainnet-beta' && secrets.SOLANA_TRACKER_RPC_URL || '' }}
          SOLANA_TRACKER_WSS_URL: ${{ inputs.cluster == 'mainnet-beta' && secrets.SOLANA_TRACKER_WSS_URL || '' }}
          SOLANA_TRACKER_ACCESS_KEY: ${{ inputs.cluster == 'mainnet-beta' && secrets.SOLANA_TRACKER_ACCESS_KEY || '' }}
        run: |
          set -eu
          if [ -z "${SOLANA_DEPLOYER_KEYPAIR:-}" ]; then
            echo "::error::SOLANA_DEPLOYER_KEYPAIR is not set, so nothing was deployed. The compiled program is in the build artifact."
            exit 1
          fi
          umask 077
          keyfile=$(mktemp)
          trap 'rm -f "$keyfile"' EXIT
          printf '%s' "$SOLANA_DEPLOYER_KEYPAIR" > "$keyfile"
          unset SOLANA_DEPLOYER_KEYPAIR
          EXTRA=()
          if [ "$CLUSTER" = "mainnet-beta" ] && [ "$CONFIRM_MAINNET" = "DEPLOY-MAINNET" ]; then
            EXTRA+=(--confirm-mainnet)
          fi
          if [ "$CLUSTER" = "devnet" ] && [ -n "${CRUST_RPC_URL:-}" ]; then
            EXTRA+=(--rpc-url "$CRUST_RPC_URL")
          fi
          # Stops if the RPC is not really the chosen cluster.
          python3 -m crustcli solana deploy dist/program.so \\
            --cluster "$CLUSTER" \\
            --keypair "$keyfile" \\
            "${EXTRA[@]}" | tee dist/deploy-receipt.json
          test "$(jq -r .status dist/deploy-receipt.json)" = deployed
      - name: Upload the deployment receipt
        if: ${{ always() }}
        uses: @UPLOAD@
        with:
          name: crust-solana-${{ inputs.cluster }}-${{ github.run_id }}
          path: dist/*
          if-no-files-found: ignore
          retention-days: 14
"""


def _fill(template: str, **values: str) -> str:
    """Replace each @KEY@. Values end up in a script, so only plain characters are allowed."""
    for key, value in values.items():
        if not re.fullmatch(r"[A-Za-z0-9_./:-]+", value) or ".." in value:
            raise ValueError(f"{key.lower()} has characters that are not allowed in a workflow")
        template = template.replace(f"@{key}@", value)
    for key, value in _ACTIONS.items():
        template = template.replace(f"@{key}@", value)
    return template


def build_solana_deploy_workflow(project_name: str, source_rel: str, target: str, default_cluster: str = "edgenet") -> str:
    if default_cluster not in ("edgenet", "devnet", "mainnet-beta"):
        raise ValueError(f"unknown cluster {default_cluster!r}")
    so_target = target if target.startswith("sbpf-") else "sbpf-token"
    return _fill(_DEPLOY_WORKFLOW, NAME=project_name, SOURCE=source_rel, TARGET=so_target, CLUSTER=default_cluster,
                 COMMIT=CRUST_COMMIT)


# Generated workflows build with the Crust at CRUST_COMMIT, which predates these. Remove this
# check once CRUST_COMMIT points at a commit that can compile them.
PROGRAM_NOT_READY = ("Programs you write yourself can't be sent to GitHub yet: the pinned Crust that builds them there "
                     "doesn't support them.")


def _is_program(source: str) -> bool:
    code = [line.split("//", 1)[0] for line in source.splitlines()]
    words = " ".join(code).split(None, 2)
    return words[:1] == ["program"] or words[:2] == ["standalone", "program"]


def scaffold_repo_files(
    name: str,
    source: str,
    target: str = "sbpf-token",
    chain: str = "solana",
    cluster: str = "edgenet",
) -> dict[str, str]:
    if target == "sbpf-program" or _is_program(source):
        raise ValueError(PROGRAM_NOT_READY)
    slug = _slug(name)
    source_rel = f"src/{slug}.crust"
    sha = hashlib.sha256(source.encode("utf-8")).hexdigest()
    manifest = {
        "schema": "crust/project/v1",
        "name": slug,
        "chain": chain,
        "target": target,
        "default_cluster": cluster,
        "source": source_rel,
        "source_sha256": sha,
    }
    readme = f"""# {slug}

Generated by **Crust Studio & Toolchain** (`crust`).

- **Chain:** `{chain}`
- **Target:** `{target}`
- **Default Solana Cluster:** `{cluster}`
- **Source:** `{source_rel}` (`sha256:{sha[:16]}...`)

## Quickstart

```bash
crust check {source_rel}
crust compile {source_rel} --target {target} --out build/{slug}.so
crust solana info --cluster {cluster}
crust solana deploy build/{slug}.so --cluster {cluster}
```

## GitHub Actions Secrets

- `E2B_API_KEY` — runs isolated Crust compilation & verification in E2B sandboxes
- `SOLANA_DEPLOYER_KEYPAIR` — 64-byte JSON keypair array for Solana program deploys
- `CRUST_RPC_URL` — optional devnet RPC
- `SOLANA_TRACKER_RPC_URL` / `SOLANA_TRACKER_WSS_URL` / `SOLANA_TRACKER_ACCESS_KEY` — Mainnet RPC

Store the keypair in an environment (`solana-edgenet`, `solana-devnet` or `solana-mainnet-beta`,
under Settings > Environments), so only the deploy job can read it. Mainnet is closed until you
add required reviewers to `solana-mainnet-beta` and set its variable `MAINNET_DEPLOY_ENABLED`
to `true`.
"""
    return {
        source_rel: source,
        "crust.json": json.dumps(manifest, indent=2) + "\n",
        "README.md": readme,
        ".github/workflows/crust-e2b-ci.yml": build_e2b_ci_workflow(slug, source_rel, target, chain),
        ".github/workflows/solana-deploy.yml": build_solana_deploy_workflow(slug, source_rel, target, cluster),
    }


def write_scaffold(out_dir: Path, files: dict[str, str]) -> list[str]:
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for rel, content in files.items():
        dest = out_dir / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(content, encoding="utf-8")
        written.append(rel)
    return written


def _gh_request(method: str, path: str, token: str, payload: dict | None = None) -> tuple[int, dict]:
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "crust-studio/1.0",
    }
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = Request(f"{GITHUB_API}{path}", data=data, headers=headers, method=method)
    try:
        with urlopen(req, timeout=20) as resp:
            raw = resp.read()
            return resp.status, json.loads(raw.decode("utf-8")) if raw else {}
    except HTTPError as exc:
        raw = exc.read()
        try:
            body = json.loads(raw.decode("utf-8"))
        except Exception:
            body = {"message": raw.decode("utf-8", errors="replace")}
        return exc.code, body


def _resolve_gh_token(explicit_token: str | None = None, repo: str | None = None) -> tuple[str, str]:
    if explicit_token and explicit_token.strip():
        return explicit_token.strip(), "pat"
    if repo:
        try:
            from .github_app import get_repo_installation_token, is_configured
            if is_configured():
                return get_repo_installation_token(repo), "github-app"
        except Exception:
            pass
    for env_name in ("GITHUB_TOKEN", "GH_TOKEN"):
        val = os.environ.get(env_name, "").strip()
        if val:
            return val, "env-token"
    try:
        proc = subprocess.run(["gh", "auth", "token"], capture_output=True, text=True, timeout=5)
        if proc.returncode == 0 and proc.stdout.strip():
            return proc.stdout.strip(), "gh-cli"
    except OSError:
        pass
    raise ValueError("GitHub App not installed on this repo and no GitHub PAT provided. Install the Crust GitHub App or supply a PAT.")


def push_to_github(
    files: dict[str, str],
    repo: str,
    token: str | None = None,
    branch: str = "main",
    private: bool = False,
    create_if_missing: bool = True,
    commit_message: str = "Deploy Crust project and E2B/Solana GitHub Actions workflows",
    trigger_workflow: str | None = None,
) -> dict:
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo.strip()):
        raise ValueError("Repository must be in 'owner/repo' format.")
    repo = repo.strip()
    owner, repo_name = repo.split("/", 1)
    tok, auth_mode = _resolve_gh_token(token, repo=repo)

    status, info = _gh_request("GET", f"/repos/{repo}", tok)
    created = False
    if status == 404 and create_if_missing and auth_mode != "github-app":
        me_code, me = _gh_request("GET", "/user", tok)
        if me_code != 200:
            raise RuntimeError(f"GitHub auth failed: {me.get('message', me_code)}")
        create_path = "/user/repos" if me.get("login", "").lower() == owner.lower() else f"/orgs/{owner}/repos"
        c_code, c_body = _gh_request("POST", create_path, tok, {
            "name": repo_name,
            "private": bool(private),
            "auto_init": True,
            "description": "Crust smart-contract project with E2B sandbox CI and Solana deployment workflows",
        })
        if c_code not in (200, 201):
            raise RuntimeError(f"Failed to create GitHub repo {repo}: {c_body.get('message', c_code)}")
        created = True
        info = c_body
    elif status != 200:
        raise RuntimeError(f"GitHub repo lookup failed ({status}): {info.get('message', status)}")

    committed = []
    for rel, content in files.items():
        # Check if file already exists to include its sha for updates
        g_code, g_body = _gh_request("GET", f"/repos/{repo}/contents/{rel}?ref={branch}", tok)
        put_body = {
            "message": f"{commit_message}: {rel}",
            "content": base64.b64encode(content.encode("utf-8")).decode("ascii"),
            "branch": branch,
        }
        if g_code == 200 and isinstance(g_body, dict) and g_body.get("sha"):
            put_body["sha"] = g_body["sha"]
        p_code, p_body = _gh_request("PUT", f"/repos/{repo}/contents/{rel}", tok, put_body)
        if p_code not in (200, 201):
            raise RuntimeError(f"Failed to commit {rel} ({p_code}): {p_body.get('message', p_code)}")
        committed.append({
            "path": rel,
            "sha": (p_body.get("content") or {}).get("sha"),
            "commit": (p_body.get("commit") or {}).get("sha"),
        })

    dispatched = None
    if trigger_workflow:
        w_code, w_body = _gh_request(
            "POST",
            f"/repos/{repo}/actions/workflows/{trigger_workflow}/dispatches",
            tok,
            {"ref": branch},
        )
        dispatched = {"workflow": trigger_workflow, "status_code": w_code, "ok": w_code == 204, "detail": w_body}

    return {
        "status": "pushed",
        "auth_mode": auth_mode,
        "repo": repo,
        "branch": branch,
        "created": created,
        "html_url": info.get("html_url") or f"https://github.com/{repo}",
        "actions_url": f"https://github.com/{repo}/actions",
        "files": committed,
        "workflow_dispatch": dispatched,
    }
