"""E2B Crust Computer: virtual Linux desktop (XFCE + VNC streaming + compiler browser)."""
from __future__ import annotations

import base64
from dataclasses import dataclass, field
import os
import re
import shlex
import time


@dataclass
class CrustComputerSession:
    sandbox_id: str
    stream_url: str
    view_only_url: str
    resolution: tuple[int, int]
    created_at: float
    timeout_s: int
    workspace_dir: str = "/home/user/crust-workspace"
    system_info: dict = field(default_factory=dict)
    _sandbox: object = field(default=None, repr=False)

    def to_dict(self) -> dict:
        return {
            "sandbox_id": self.sandbox_id,
            "stream_url": self.stream_url,
            "view_only_url": self.view_only_url,
            "resolution": list(self.resolution),
            "created_at": self.created_at,
            "timeout_s": self.timeout_s,
            "workspace_dir": self.workspace_dir,
            "system_info": self.system_info,
        }


def _probe_system_info(sb) -> dict:
    try:
        res = sb.commands.run(
            'echo "KERNEL=$(uname -sr)"; echo "ARCH=$(uname -m)"; '
            'echo "CORES=$(nproc 2>/dev/null || echo ?)"; '
            'echo "MEM=$(free -m 2>/dev/null | awk \'/^Mem:/{print $2}\' || echo ?)"; '
            'echo "PY=$(python3 --version 2>/dev/null || echo missing)"',
            timeout=15,
        )
        kv = {}
        for line in (res.stdout or "").splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                kv[k.strip()] = v.strip()
        return {
            "kernel": kv.get("KERNEL", "unknown"),
            "cpu_arch": kv.get("ARCH", "unknown"),
            "cpu_cores": kv.get("CORES", "?"),
            "memory_mb": kv.get("MEM", "?"),
            "python_version": kv.get("PY", "unknown"),
        }
    except Exception:
        return {}


def launch_crust_computer(
    resolution: tuple[int, int] = (1280, 720),
    dpi: int = 96,
    timeout: int = 600,
    initial_url: str | None = None,
    bootstrap_crust: bool = True,
) -> CrustComputerSession:
    if not os.environ.get("E2B_API_KEY"):
        raise ValueError("E2B_API_KEY must be set to launch a Crust Computer.")

    from e2b_desktop import Sandbox

    template = os.environ.get("CRUST_COMPUTER_TEMPLATE", "").strip()     # built by build_computer.py, with crust on it
    if template and not re.fullmatch(r"[A-Za-z0-9/_:.-]{2,128}", template):
        raise ValueError("Invalid CRUST_COMPUTER_TEMPLATE.")
    sb = Sandbox.create(resolution=resolution, dpi=dpi, timeout=timeout, **({"template": template} if template else {}))
    try:
        sb.stream.start(require_auth=True)
        auth_key = sb.stream.get_auth_key()
        stream_url = sb.stream.get_url(auto_connect=True, view_only=False, auth_key=auth_key, resize="scale")
        view_only_url = sb.stream.get_url(auto_connect=True, view_only=True, auth_key=auth_key, resize="scale")

        setup_parts = ["mkdir -p /home/user/crust-workspace"]
        if bootstrap_crust and not template:
            setup_parts.append(
                "(curl -fsSL https://crust.trade/install.sh | sh; "
                "sudo ln -sf /home/user/.crust/bin/crust /usr/local/bin/crust; "
                "test -d /home/user/crust || git clone --depth 1 https://github.com/Solizardking/Crust.git /home/user/crust"
                ") >/tmp/crust-setup.log 2>&1 &"
            )
        sb.commands.run(" && ".join(setup_parts), timeout=20)
        sys_info = _probe_system_info(sb)

        if initial_url:
            try:
                sb.open(initial_url)
            except Exception:
                sb.commands.run(
                    f"DISPLAY=:0 nohup xdg-open {shlex.quote(initial_url)} >/dev/null 2>&1 &",
                    timeout=10,
                )

        return CrustComputerSession(
            sandbox_id=sb.sandbox_id,
            stream_url=stream_url,
            view_only_url=view_only_url,
            resolution=resolution,
            created_at=time.time(),
            timeout_s=timeout,
            system_info=sys_info,
            _sandbox=sb,
        )
    except Exception:
        try:
            sb.kill()
        except Exception:
            pass
        raise


def list_computer_files(session: CrustComputerSession) -> dict:
    if not session._sandbox:
        raise RuntimeError("Crust Computer session is no longer active.")
    entries = session._sandbox.files.list(session.workspace_dir)
    files = []
    for e in entries:
        files.append({
            "name": getattr(e, "name", ""),
            "path": getattr(e, "path", ""),
            "type": str(getattr(e, "type", "file")),
            "size": int(getattr(e, "size", 0) or 0),
        })
    return {"sandbox_id": session.sandbox_id, "workspace_dir": session.workspace_dir, "files": files}


def exec_computer_command(session: CrustComputerSession, command: str, timeout: int = 60) -> dict:
    if not session._sandbox:
        raise RuntimeError("Crust Computer session is no longer active.")
    sb = session._sandbox
    t0 = time.time()
    res = sb.commands.run(command, timeout=timeout)
    return {
        "sandbox_id": session.sandbox_id,
        "exit_code": res.exit_code,
        "duration_ms": int((time.time() - t0) * 1000),
        "stdout": res.stdout,
        "stderr": res.stderr,
    }


def open_browser_url(session: CrustComputerSession, url: str) -> dict:
    if not session._sandbox:
        raise RuntimeError("Crust Computer session is no longer active.")
    if not (url.startswith("https://") or url.startswith("http://")):
        raise ValueError("URL must start with https:// or http://")
    sb = session._sandbox
    try:
        sb.open(url)
    except Exception:
        sb.commands.run(f"DISPLAY=:0 nohup xdg-open {shlex.quote(url)} >/dev/null 2>&1 &", timeout=10)
    return {"sandbox_id": session.sandbox_id, "opened_url": url}


def push_file_to_computer(session: CrustComputerSession, filename: str, content: str) -> dict:
    if not session._sandbox:
        raise RuntimeError("Crust Computer session is no longer active.")
    safe_name = os.path.basename(filename).strip()
    if not safe_name or "/" in safe_name or safe_name.startswith("."):
        raise ValueError("Invalid filename.")
    remote_path = f"{session.workspace_dir}/{safe_name}"
    session._sandbox.files.write(remote_path, content)
    return {"sandbox_id": session.sandbox_id, "remote_path": remote_path, "bytes": len(content.encode("utf-8"))}


def capture_computer_screenshot(session: CrustComputerSession) -> dict:
    if not session._sandbox:
        raise RuntimeError("Crust Computer session is no longer active.")
    raw = bytes(session._sandbox.screenshot())
    return {
        "sandbox_id": session.sandbox_id,
        "mime": "image/png",
        "size_bytes": len(raw),
        "image_base64": base64.b64encode(raw).decode("ascii"),
    }


def stop_crust_computer(session: CrustComputerSession) -> dict:
    if session._sandbox:
        try:
            session._sandbox.stream.stop()
        except Exception:
            pass
        try:
            session._sandbox.kill()
        except Exception:
            pass
        session._sandbox = None
    return {"sandbox_id": session.sandbox_id, "status": "stopped"}
