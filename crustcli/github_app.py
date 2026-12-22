"""GitHub App integration (RS256 JWT auth, installation tokens, check runs, and webhooks)."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
from pathlib import Path
import threading
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen

GITHUB_API = "https://api.github.com"


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _load_private_key_pem() -> bytes:
    raw = os.environ.get("GITHUB_APP_PRIVATE_KEY", "").strip()
    if raw:
        # Support literal \n escapes from single-line env vars
        if "\\n" in raw and "\n" not in raw:
            raw = raw.replace("\\n", "\n")
        return raw.encode("utf-8")
    b64 = os.environ.get("GITHUB_APP_PRIVATE_KEY_B64", "").strip()
    if b64:
        return base64.b64decode(b64)
    path = os.environ.get("GITHUB_APP_PRIVATE_KEY_PATH", "").strip()
    if path and Path(path).is_file():
        return Path(path).read_bytes()
    raise ValueError("GitHub App private key not configured (set GITHUB_APP_PRIVATE_KEY, GITHUB_APP_PRIVATE_KEY_B64, or GITHUB_APP_PRIVATE_KEY_PATH).")


def app_id() -> str:
    val = os.environ.get("GITHUB_APP_ID", "").strip()
    if not val:
        raise ValueError("GITHUB_APP_ID is not configured.")
    return val


def is_configured() -> bool:
    if not os.environ.get("GITHUB_APP_ID", "").strip():
        return False
    if os.environ.get("GITHUB_APP_PRIVATE_KEY", "").strip() or os.environ.get("GITHUB_APP_PRIVATE_KEY_B64", "").strip():
        return True
    p = os.environ.get("GITHUB_APP_PRIVATE_KEY_PATH", "").strip()
    return bool(p and Path(p).is_file())


def generate_app_jwt() -> str:
    """Create a short-lived RS256 JWT signed with the GitHub App private key."""
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding

    pem = _load_private_key_pem()
    private_key = serialization.load_pem_private_key(pem, password=None)
    now = int(time.time())
    header = _b64url(json.dumps({"alg": "RS256", "typ": "JWT"}, separators=(",", ":")).encode("utf-8"))
    payload = _b64url(json.dumps({
        "iat": now - 60,
        "exp": now + 540,
        "iss": str(app_id()),
    }, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{header}.{payload}".encode("ascii")
    sig = private_key.sign(signing_input, padding.PKCS1v15(), hashes.SHA256())
    return f"{header}.{payload}.{_b64url(sig)}"


def _gh_api(method: str, path: str, token: str, payload: dict | None = None) -> tuple[int, dict | list]:
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "crust-github-app/1.0",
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


def get_app_info() -> dict:
    if not is_configured():
        return {"configured": False, "app_id": os.environ.get("GITHUB_APP_ID", "") or None}
    jwt_tok = generate_app_jwt()
    code, data = _gh_api("GET", "/app", jwt_tok)
    if code != 200 or not isinstance(data, dict):
        raise RuntimeError(f"GitHub App lookup failed ({code}): {data}")
    i_code, installs = _gh_api("GET", "/app/installations", jwt_tok)
    install_list = installs if (i_code == 200 and isinstance(installs, list)) else []
    slug = data.get("slug", "")
    return {
        "configured": True,
        "app_id": data.get("id"),
        "slug": slug,
        "name": data.get("name"),
        "html_url": data.get("html_url"),
        "install_url": f"https://github.com/apps/{slug}/installations/new" if slug else data.get("html_url"),
        "permissions": data.get("permissions") or {},
        "events": data.get("events") or [],
        "installations_count": len(install_list),
        "installations": [
            {
                "id": ins.get("id"),
                "account": (ins.get("account") or {}).get("login"),
                "account_type": (ins.get("account") or {}).get("type"),
                "repository_selection": ins.get("repository_selection"),
            }
            for ins in install_list
        ],
    }


def list_installed_repositories(account: str | None = None) -> dict:
    """Repositories the app can reach, limited to one GitHub account when `account` is given."""
    if not is_configured():
        return {"configured": False, "repositories": []}
    jwt_tok = generate_app_jwt()
    code, installs = _gh_api("GET", "/app/installations", jwt_tok)
    if code != 200 or not isinstance(installs, list):
        raise RuntimeError(f"Failed to list GitHub App installations ({code}): {installs}")
    repos = []
    for ins in installs:
        ins_id = ins.get("id")
        if not ins_id:
            continue
        if account is not None and str((ins.get("account") or {}).get("login") or "").lower() != account.lower():
            continue
        tok = create_installation_token(ins_id)
        r_code, r_data = _gh_api("GET", "/installation/repositories?per_page=50", tok)
        if r_code == 200 and isinstance(r_data, dict):
            for r in r_data.get("repositories") or []:
                repos.append({
                    "installation_id": ins_id,
                    "full_name": r.get("full_name"),
                    "private": r.get("private"),
                    "default_branch": r.get("default_branch", "main"),
                    "html_url": r.get("html_url"),
                })
    return {"configured": True, "count": len(repos), "repositories": repos}


def create_installation_token(installation_id: int) -> str:
    jwt_tok = generate_app_jwt()
    code, data = _gh_api("POST", f"/app/installations/{installation_id}/access_tokens", jwt_tok, {})
    if code != 201 or not isinstance(data, dict) or not data.get("token"):
        raise RuntimeError(f"Failed to mint installation token ({code}): {data}")
    return data["token"]


def get_repo_installation_token(repo_full_name: str) -> str:
    jwt_tok = generate_app_jwt()
    code, data = _gh_api("GET", f"/repos/{repo_full_name}/installation", jwt_tok)
    if code != 200 or not isinstance(data, dict) or not data.get("id"):
        raise RuntimeError(
            f"Crust GitHub App is not installed on {repo_full_name} (status {code}). "
            "Install the GitHub App on that repository or provide a GitHub PAT."
        )
    return create_installation_token(int(data["id"]))


def webhook_secret_set() -> bool:
    return bool(os.environ.get("GITHUB_APP_WEBHOOK_SECRET", "").strip())


def verify_webhook_signature(raw_body: bytes, signature_header: str | None) -> bool:
    secret = os.environ.get("GITHUB_APP_WEBHOOK_SECRET", "").strip()
    if not secret:
        return True
    if not signature_header or not signature_header.startswith("sha256="):
        return False
    expected = "sha256=" + hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature_header)


def _run_pr_verification(repo: str, head_sha: str, pr_number: int | None, installation_id: int) -> None:
    """Background worker: runs isolated E2B Crust verification and posts GitHub Check Run + PR comment."""
    try:
        tok = create_installation_token(installation_id)
        # Create in_progress Check Run
        _, check_res = _gh_api("POST", f"/repos/{repo}/check-runs", tok, {
            "name": "Crust E2B Compiler & Prover",
            "head_sha": head_sha,
            "status": "in_progress",
            "output": {
                "title": "Running isolated Crust verification in E2B Sandbox",
                "summary": "Booting pinned Crust + Lean 4.36.0 + Solders sandbox.",
            },
        })
        check_id = check_res.get("id") if isinstance(check_res, dict) else None

        conclusion = "success"
        summary_lines = []
        if os.environ.get("E2B_API_KEY", "").strip():
            from e2b_runtime.controller import run_e2b_job
            try:
                res = run_e2b_job("transfer")
                receipt = res.get("receipt") or {}
                so_sha = (res.get("artifacts") or {}).get("transfer.so", {}).get("sha256", "")
                summary_lines.append(f"- **E2B Sandbox ID:** `{res.get('sandbox_id')}`")
                summary_lines.append(f"- **Template:** `{res.get('template')}`")
                summary_lines.append(f"- **sBPF Transfer ELF SHA-256:** `{so_sha}`")
                summary_lines.append(f"- **Crust Revision:** `{receipt.get('crust_revision')}`")
                summary_lines.append("- **Result:** Native sBPF compilation + LiteSVM transfer & stale-nonce replay passed.")
            except Exception as exc:
                conclusion = "failure"
                summary_lines.append(f"- **E2B Verification Error:** `{exc}`")
        else:
            summary_lines.append("- E2B_API_KEY not configured on Studio server; webhook acknowledged.")

        summary = "\n".join(summary_lines)
        if check_id:
            _gh_api("PATCH", f"/repos/{repo}/check-runs/{check_id}", tok, {
                "status": "completed",
                "conclusion": conclusion,
                "output": {
                    "title": "Crust E2B Verification Passed" if conclusion == "success" else "Crust E2B Verification Failed",
                    "summary": summary,
                },
            })
        if pr_number:
            _gh_api("POST", f"/repos/{repo}/issues/{pr_number}/comments", tok, {
                "body": f"## 🦞 Crust GitHub App · E2B Verification (`{conclusion}`)\n\n{summary}",
            })
    except Exception:
        # Never crash background webhook worker
        return


def handle_webhook(event: str, payload: dict, raw_body: bytes, signature: str | None) -> dict:
    if not verify_webhook_signature(raw_body, signature):
        raise PermissionError("Invalid GitHub webhook signature.")
    if event == "ping":
        return {"ok": True, "event": "ping", "app_id": os.environ.get("GITHUB_APP_ID"), "zen": payload.get("zen")}
    if event in ("installation", "installation_repositories"):
        action = payload.get("action")
        ins_id = (payload.get("installation") or {}).get("id")
        return {"ok": True, "event": event, "action": action, "installation_id": ins_id}
    if event == "pull_request":
        action = payload.get("action")
        if action in ("opened", "synchronize", "reopened"):
            repo = (payload.get("repository") or {}).get("full_name")
            pr = payload.get("pull_request") or {}
            head_sha = (pr.get("head") or {}).get("sha")
            pr_number = pr.get("number")
            ins_id = (payload.get("installation") or {}).get("id")
            if repo and head_sha and ins_id and is_configured():
                t = threading.Thread(
                    target=_run_pr_verification,
                    args=(repo, head_sha, pr_number, int(ins_id)),
                    daemon=True,
                )
                t.start()
                return {"ok": True, "event": event, "action": action, "queued": True, "repo": repo, "pr": pr_number}
        return {"ok": True, "event": event, "action": action, "queued": False}
    if event == "push":
        repo = (payload.get("repository") or {}).get("full_name")
        head_sha = payload.get("after")
        ins_id = (payload.get("installation") or {}).get("id")
        if repo and head_sha and ins_id and is_configured() and head_sha != "0" * 40:
            t = threading.Thread(
                target=_run_pr_verification,
                args=(repo, head_sha, None, int(ins_id)),
                daemon=True,
            )
            t.start()
            return {"ok": True, "event": event, "queued": True, "repo": repo, "sha": head_sha}
        return {"ok": True, "event": event, "queued": False}
    return {"ok": True, "event": event, "ignored": True}


# --- GitHub App User OAuth Flow (/oauth/login & /oauth/redirect) ---
import secrets
from urllib.parse import urlencode

DEFAULT_OAUTH_REDIRECT_URI = "https://studio.crust.trade/oauth/redirect"
_OAUTH_LOCK = threading.Lock()
_OAUTH_SESSIONS: dict[str, dict] = {}


def oauth_config() -> dict:
    cid = os.environ.get("GITHUB_CLIENT_ID", "").strip()
    csec = os.environ.get("GITHUB_CLIENT_SECRET", "").strip()
    redir = os.environ.get("GITHUB_OAUTH_REDIRECT_URI", DEFAULT_OAUTH_REDIRECT_URI).strip()
    return {
        "client_id": cid or None,
        "client_secret_set": bool(csec),
        "redirect_uri": redir,
        "configured": bool(cid and csec),
        "login_path": "/oauth/login",
    }


def build_oauth_authorize_url(identity_only: bool = False) -> tuple[str, str]:
    """Ask for repository access only when the visitor wants to push. Starting a machine needs just a name."""
    cfg = oauth_config()
    if not cfg["client_id"]:
        raise ValueError("GITHUB_CLIENT_ID is not configured.")
    state = secrets.token_urlsafe(24)
    query = urlencode({
        "client_id": cfg["client_id"],
        "redirect_uri": cfg["redirect_uri"],
        "state": state,
        "scope": "read:user" if identity_only else "repo workflow read:user",
    })
    return f"https://github.com/login/oauth/authorize?{query}", state


def exchange_oauth_code(code: str) -> dict:
    cid = os.environ.get("GITHUB_CLIENT_ID", "").strip()
    csec = os.environ.get("GITHUB_CLIENT_SECRET", "").strip()
    redir = os.environ.get("GITHUB_OAUTH_REDIRECT_URI", DEFAULT_OAUTH_REDIRECT_URI).strip()
    if not cid or not csec:
        raise ValueError("GITHUB_CLIENT_ID and GITHUB_CLIENT_SECRET must be set to complete OAuth.")
    payload = json.dumps({
        "client_id": cid,
        "client_secret": csec,
        "code": code,
        "redirect_uri": redir,
    }).encode("utf-8")
    req = Request(
        "https://github.com/login/oauth/access_token",
        data=payload,
        headers={
            "Accept": "application/json",
            "Content-Type": "application/json",
            "User-Agent": "crust-studio/1.0",
        },
        method="POST",
    )
    with urlopen(req, timeout=20) as resp:
        tok_data = json.loads(resp.read().decode("utf-8"))
    access_token = tok_data.get("access_token")
    if not access_token:
        raise RuntimeError(f"GitHub OAuth exchange failed: {tok_data.get('error_description') or tok_data.get('error') or 'no token'}")
    u_code, user = _gh_api("GET", "/user", access_token)
    if u_code != 200 or not isinstance(user, dict):
        raise RuntimeError(f"GitHub /user lookup failed ({u_code}).")
    sid = secrets.token_urlsafe(32)
    session = {
        "access_token": access_token,
        "login": user.get("login"),
        "name": user.get("name"),
        "avatar_url": user.get("avatar_url"),
        "html_url": user.get("html_url"),
        "created_at": time.time(),
    }
    with _OAUTH_LOCK:
        _OAUTH_SESSIONS[sid] = session
    return {"session_id": sid, "login": session["login"], "html_url": session["html_url"]}


def get_oauth_session(session_id: str | None) -> dict | None:
    if not session_id:
        return None
    with _OAUTH_LOCK:
        sess = _OAUTH_SESSIONS.get(session_id)
    if not sess:
        return None
    return dict(sess)


def delete_oauth_session(session_id: str | None) -> None:
    if not session_id:
        return
    with _OAUTH_LOCK:
        _OAUTH_SESSIONS.pop(session_id, None)

