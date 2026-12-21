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


def _slug(name: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "-", name.strip()).strip("-").lower()
    if not cleaned or len(cleaned) > 64:
        raise ValueError("Project name must produce a 1–64 character slug.")
    return cleaned


def build_e2b_ci_workflow(project_name: str, source_rel: str, target: str, chain: str) -> str:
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
  pull-requests: write

jobs:
  crust-e2b-verify:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4

      - name: Set up Python 3.12
        uses: actions/setup-python@v5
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


def build_solana_deploy_workflow(project_name: str, source_rel: str, target: str, default_cluster: str = "edgenet") -> str:
    so_target = target if target.startswith("sbpf-") else "sbpf-token"
    return f"""name: Crust Solana Deploy ({project_name})

on:
  workflow_dispatch:
    inputs:
      cluster:
        description: Target Solana cluster
        required: true
        default: {default_cluster}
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

permissions:
  contents: read

jobs:
  compile-and-deploy:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4

      - name: Guard mainnet deployment
        if: ${{{{ github.event.inputs.cluster == 'mainnet-beta' && github.event.inputs.confirm_mainnet != 'DEPLOY-MAINNET' }}}}
        run: |
          echo "Mainnet deployment requires confirm_mainnet=DEPLOY-MAINNET"
          exit 1

      - name: Set up Python 3.12
        uses: actions/setup-python@v5
        with:
          python-version: "3.12"

      - name: Clone Crust compiler toolchain
        run: git clone --depth 1 https://github.com/Solizardking/Crust.git /tmp/crust-toolchain

      - name: Compile native sBPF ELF with Crust
        run: |
          mkdir -p dist
          PYTHONPATH=/tmp/crust-toolchain python3 -m crustcli compile {source_rel} --target {so_target} --out dist/{project_name}.so
          sha256sum dist/{project_name}.so | tee dist/{project_name}.so.sha256

      - name: Verify EdgeNet genesis hash (when targeting edgenet)
        if: ${{{{ github.event.inputs.cluster == 'edgenet' }}}}
        run: |
          GENESIS=$(curl -sS https://edgenet.solana.com/info.json | jq -r .genesis_hash)
          echo "EdgeNet genesis: $GENESIS"
          test "$GENESIS" = "wnK3YuJPu95kQmNkCsSNZVphQBANPDxqXVrwBQndFWk"

      - name: Install Solana CLI (Agave)
        run: |
          sh -c "$(curl -sSfL https://release.anza.xyz/stable/install)"
          echo "$HOME/.local/share/solana/install/active_release/bin" >> "$GITHUB_PATH"

      - name: Deploy sBPF program
        env:
          CLUSTER: ${{{{ github.event.inputs.cluster }}}}
          SOLANA_DEPLOYER_KEYPAIR: ${{{{ secrets.SOLANA_DEPLOYER_KEYPAIR }}}}
          SOLANA_TRACKER_RPC_URL: ${{{{ secrets.SOLANA_TRACKER_RPC_URL }}}}
          SOLANA_TRACKER_ACCESS_KEY: ${{{{ secrets.SOLANA_TRACKER_ACCESS_KEY }}}}
        run: |
          set -eu
          if [ "$CLUSTER" = "edgenet" ]; then
            RPC_URL="https://edgenet.solana.com"
          elif [ "$CLUSTER" = "devnet" ]; then
            RPC_URL="https://api.devnet.solana.com"
          else
            RPC_URL="${{SOLANA_TRACKER_RPC_URL:-https://api.mainnet-beta.solana.com}}"
            if [ -n "${{SOLANA_TRACKER_ACCESS_KEY:-}}" ]; then
              RPC_URL="${{RPC_URL}}?api-key=${{SOLANA_TRACKER_ACCESS_KEY}}"
            fi
          fi
          if [ -z "${{SOLANA_DEPLOYER_KEYPAIR:-}}" ]; then
            echo "SOLANA_DEPLOYER_KEYPAIR secret not configured; compiled artifact uploaded only."
            exit 0
          fi
          umask 077
          printf '%s' "$SOLANA_DEPLOYER_KEYPAIR" > /tmp/deployer.json
          solana program deploy dist/{project_name}.so --url "$RPC_URL" --keypair /tmp/deployer.json --output json > dist/deploy-receipt.json
          rm -f /tmp/deployer.json
          cat dist/deploy-receipt.json

      - name: Upload compiled program & receipt
        uses: actions/upload-artifact@v4
        with:
          name: crust-solana-${{{{ github.event.inputs.cluster }}}}
          path: dist/*
"""


def scaffold_repo_files(
    name: str,
    source: str,
    target: str = "sbpf-token",
    chain: str = "solana",
    cluster: str = "edgenet",
) -> dict[str, str]:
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
- `SOLANA_TRACKER_RPC_URL` / `SOLANA_TRACKER_WSS_URL` / `SOLANA_TRACKER_ACCESS_KEY` — Mainnet RPC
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
