"""Crust Studio extended services: codegen, multi-chain & sBPF compilation, E2B, Solana Playground, GitHub."""
from __future__ import annotations

import base64
import hashlib
import json
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener
import os
from pathlib import Path
import tempfile

from compiler.errors import CompileError
from crustcli.codegen import generate_code, list_templates
from crustcli.github_app import is_configured as github_app_configured
from crustcli.github_ops import push_to_github, scaffold_repo_files
from crustcli.solana_ops import (
    ALLOWED_RPC_METHODS,
    CLUSTERS,
    GENESIS,
    _find_solana_cli,
    b58_decoded_length,
    cluster_config,
    is_spendable_wallet,
    cluster_info,
    execute_rpc_method,
    network_identity,
    get_balance,
    inspect_elf,
    probe_all_clusters,
    request_airdrop,
)
from studio.hub import SlidingWindowLimiter
from e2b_runtime.controller import (
    e2b_status,
    exec_in_computer,
    list_files_in_computer,
    open_in_computer_browser,
    push_source_to_computer,
    run_e2b_interpreter,
    run_e2b_job,
    screenshot_computer,
    start_computer,
    stop_computer,
    verify_e2b_template,
)
from e2b_runtime.trigger_ops import (
    dispatch_task as trigger_dispatch,
    get_run as trigger_get_run,
    trigger_status,
)

ROOT = Path(__file__).resolve().parents[1]
MAX_SOURCE = 16384

SBPF_EMITTERS = (
    "sbpf-program",
    "sbpf-token",
    "sbpf-token-supply",
    "sbpf-lifecycle",
    "sbpf-hello",
    "sbpf-counter",
    "sbpf-finance",
    "sbpf-finance-full",
    "sbpf-payment",
    "sbpf-ctc1-vault",
    "sbpf-pda-cpi",
    "sbpf-canary",
    "sbpf-anton",
    "sbpf-draft-amm",
)
CHAIN_TARGETS = ("chain:solana", "chain:bitcoin", "chain:ethereum", "chain:zcash")


def _clean_source(source) -> str:
    if type(source) is not str or not 1 <= len(source) <= MAX_SOURCE:
        raise ValueError(f"Source must contain 1–{MAX_SOURCE} characters.")
    return source


def studio_health() -> dict:
    e2b = e2b_status()
    return {
        "status": "ok",
        "service": "crust-studio",
        "e2b": e2b,
        "github_app": {"configured": github_app_configured()},
        "trigger": trigger_status(),
        "solana_cli_local": bool(_find_solana_cli()),
        "clusters": {c: cluster_config(c) for c in CLUSTERS},
        "templates_count": len(list_templates()),
    }


def _emit_sbpf(source: str, target: str) -> bytes:
    if target == "sbpf-program":
        from compiler.program_sbpf import compile_program_elf
        return compile_program_elf(source)
    if target == "sbpf-token":
        from compiler.sbpf_token import compile_token
        return compile_token(source)
    if target == "sbpf-token-supply":
        from compiler.sbpf_supply import compile_supply
        return compile_supply(source)
    if target == "sbpf-lifecycle":
        from compiler.sbpf_lifecycle import compile_lifecycle
        supply = (ROOT / "stdlib" / "token_supply.crust").read_text(encoding="utf-8")
        return compile_lifecycle(source, supply)
    if target == "sbpf-hello":
        from compiler.sbpf_hello import compile_hello
        return compile_hello(source)
    if target == "sbpf-counter":
        from compiler.sbpf_counter import compile_counter
        return compile_counter(source)
    if target == "sbpf-finance":
        from compiler.sbpf_finance import compile_finance
        return compile_finance(source)
    if target == "sbpf-finance-full":
        from compiler.sbpf_finance_full import compile_finance_full
        return compile_finance_full(source)
    if target == "sbpf-payment":
        from compiler.sbpf_payment import compile_payment
        return compile_payment(source)
    if target == "sbpf-ctc1-vault":
        from compiler.sbpf_vault import compile_vault
        return compile_vault(source)
    if target == "sbpf-pda-cpi":
        from compiler.sbpf_pda_cpi import compile_pda_cpi
        return compile_pda_cpi(source)
    if target == "sbpf-canary":
        from compiler.sbpf_canary import compile_sbpf
        return compile_sbpf(source)
    if target == "sbpf-anton":
        from compiler.sbpf_anton import compile_anton
        return compile_anton(source)
    if target == "sbpf-draft-amm":
        from compiler.sbpf_draft_amm import compile_draft_amm
        return compile_draft_amm(source)
    raise ValueError(f"Unsupported sBPF target '{target}'.")


def build(source: str, target: str, replay: bool = False) -> dict:
    """Compile in the sandbox, with the evidence for these exact bytes."""
    from studio import sandbox
    if type(target) is not str:
        raise ValueError("Target must be a string.")
    return sandbox.run("build", _clean_source(source), target, replay)


def _artifact(body: dict) -> bytes:
    """The ELF a request is about: bytes it carries, or a fresh sandboxed build."""
    if body.get("binary_b64"):
        return base64.b64decode(body["binary_b64"])
    if body.get("source") and body.get("target"):
        built = build(body["source"], body["target"])
        if built.get("status") != "compiled_sbpf":
            raise ValueError("This needs a native Solana target.")
        return base64.b64decode(built["binary_b64"])
    raise ValueError("Provide either binary_b64 or (source + sBPF target).")



CRUST_FAUCET_CLAIM = "https://launch.crust.trade/api/faucet/claim"
CRUST_FAUCET_NETWORKS = {"devnet": "devnet", "edgenet": "edgenet"}
_MAINNET_REFUSAL = "Choose devnet or edgenet. This faucet never pays on mainnet."
_PRIVATE_KEY_REFUSAL = "That looks like a private key. Studio does not accept keys. Nothing was stored."
# Hosted Studio posts from one server IP, so the caller, the cluster wallet, and a bot handle are limited.
FAUCET_CLIENT_LIMITER = SlidingWindowLimiter(6, 60.0)
FAUCET_WALLET_LIMITER = SlidingWindowLimiter(3, 60.0)
FAUCET_HANDLE_LIMITER = SlidingWindowLimiter(6, 60.0)
_FAUCET_RESPONSE_FIELDS = {
    "ok": bool,
    "network": str,
    "wallet": str,
    "amountSol": (int, float),
    "signature": str,
    "confirmed": bool,
    "code": str,
    "error": str,
    "retryAt": (int, float),
    "balanceSol": (int, float),
}


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise HTTPError(req.full_url, code, "redirect refused", headers, fp)


def faucet_limit_target(cluster, wallet) -> tuple[str, str] | None:
    """Return (network, wallet) when a claim may be charged, else None."""
    if not isinstance(cluster, str) or cluster not in CRUST_FAUCET_NETWORKS:
        return None
    if not isinstance(wallet, str) or not wallet.strip():
        return None
    wallet = wallet.strip()
    if not is_spendable_wallet(wallet):
        return None
    return CRUST_FAUCET_NETWORKS[cluster], wallet


def check_faucet_limits(client: str, wallet: str | None = None, cluster: str | None = None,
                        handle: str | None = None) -> None:
    """Limit hosted faucet claims by caller, and valid claims by cluster wallet and bot handle."""
    client_key = str(client or "local")
    target = faucet_limit_target(cluster, wallet)
    handle_key = handle.strip() if isinstance(handle, str) and handle.strip() else None
    FAUCET_CLIENT_LIMITER.peek(client_key)
    if target is not None:
        network, address = target
        if handle_key:
            FAUCET_HANDLE_LIMITER.peek(handle_key)
        FAUCET_WALLET_LIMITER.peek(f"{network}:{address}")
    FAUCET_CLIENT_LIMITER.check(client_key)
    if target is None:
        return
    network, address = target
    if handle_key:
        FAUCET_HANDLE_LIMITER.check(handle_key)
    FAUCET_WALLET_LIMITER.check(f"{network}:{address}")


def _allowlisted_faucet_response(data: dict) -> dict:
    out = {}
    for name, expected in _FAUCET_RESPONSE_FIELDS.items():
        if name not in data:
            continue
        value = data[name]
        if expected is bool:
            if type(value) is bool:
                out[name] = value
        elif expected is str:
            if type(value) is str:
                out[name] = value
        elif type(value) in expected and type(value) is not bool:
            out[name] = value
    return out


def crust_faucet_claim(body: dict) -> dict:
    """Ask the Crust faucet on launch.crust.trade for test SOL.

    Only the public address and the network name are sent. The faucet decides;
    Studio returns an allowlisted subset of that answer, including HTTP refusals,
    so the playground can show the reason instead of reporting an airdrop.
    """
    cluster = body.get("cluster", "edgenet")
    wallet = body.get("pubkey")
    if not isinstance(cluster, str) or cluster in ("mainnet", "mainnet-beta") or cluster not in CRUST_FAUCET_NETWORKS:
        shown = cluster if isinstance(cluster, str) else ""
        return {
            "ok": False,
            "source": "crust-faucet",
            "network": shown,
            "code": "bad_network",
            "error": _MAINNET_REFUSAL,
            "faucet_status": 400,
            "claimed": False,
        }
    network = CRUST_FAUCET_NETWORKS[cluster]
    if not isinstance(wallet, str) or not wallet.strip():
        raise ValueError("Enter a public wallet address. Never paste a private key.")
    wallet = wallet.strip()
    decoded = b58_decoded_length(wallet)
    if decoded == 64:
        raise ValueError(_PRIVATE_KEY_REFUSAL)
    if not is_spendable_wallet(wallet):
        return {
            "ok": False,
            "source": "crust-faucet",
            "network": network,
            "code": "bad_wallet",
            "error": "That isn't a Solana wallet address.",
            "claimed": False,
        }
    payload = json.dumps({"wallet": wallet, "network": network}).encode()
    req = Request(
        CRUST_FAUCET_CLAIM,
        data=payload,
        method="POST",
        headers={"Content-Type": "application/json", "Accept": "application/json"},
    )
    opener = build_opener(_NoRedirect)
    status = 0
    raw = b""
    try:
        with opener.open(req, timeout=30) as resp:
            status = resp.status
            raw = resp.read(65536)
    except HTTPError as exc:
        status = exc.code
        raw = exc.read(65536) if exc.fp else b""
    except (URLError, TimeoutError, OSError):
        return {
            "ok": False,
            "source": "crust-faucet",
            "network": network,
            "code": "unreachable",
            "error": "The Crust faucet could not be reached. Nothing was claimed.",
            "claimed": False,
        }
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        data = None
    if not isinstance(data, dict):
        return {
            "ok": False,
            "source": "crust-faucet",
            "network": network,
            "code": "bad_response",
            "error": "The Crust faucet returned a response Studio could not read.",
            "faucet_status": status,
            "claimed": False,
        }
    out = _allowlisted_faucet_response(data)
    out["source"] = "crust-faucet"
    out["faucet_status"] = status
    out["claimed"] = data.get("ok") is True
    if "ok" not in out:
        out["ok"] = False
    return out


def require_network(cluster: str, rpc_url: str | None = None) -> dict:
    identity = network_identity(cluster, rpc_url)
    if not identity["verified"]:
        raise ValueError(f"{cluster} is not verified, so nothing was sent. {identity['reason']}")
    return identity


def mainnet_enabled() -> bool:
    """Off unless whoever runs this server turns it on."""
    return os.environ.get("CRUST_STUDIO_MAINNET", "").strip().lower() in ("1", "true", "yes")


def deploy_plan(body: dict) -> dict:
    """The commands to deploy from the owner's own machine. Studio never holds a key, signs or sends."""
    cluster = body.get("cluster", "edgenet")
    if cluster == "mainnet-beta" and not mainnet_enabled():
        raise ValueError("Mainnet is read-only in Studio.")
    elf = _artifact(body)
    info = inspect_elf(elf)
    if not info["valid_sbpf"]:
        raise ValueError(f"This is not a Solana program image ({info['machine']}).")
    url = cluster_config(cluster, body.get("rpc_url"))["rpc_url"]
    return {"status": "sign_locally", "cluster": cluster, "network": require_network(cluster, body.get("rpc_url")),
            "elf": info, "commands": [
                f"sha256sum program.so   # must print {info['sha256']}",
                f"solana genesis-hash --url {url}   # must print {GENESIS[cluster]}",
                f"solana program deploy program.so --url {url} --keypair <YOUR_KEYPAIR_FILE>"],
            "note": "Nothing was signed or sent. Download the .so and run these on your own machine, where your key stays."}


def compile_any(source: str, target: str) -> dict:
    source = _clean_source(source)
    if type(target) is not str:
        raise ValueError("Target must be a string.")
    target = target.strip()

    if target in SBPF_EMITTERS:
        elf = _emit_sbpf(source, target)
        elf_info = inspect_elf(elf)
        return {
            "status": "compiled_sbpf",
            "target": target,
            "chain": "solana",
            "filename": f"{target.replace('-', '_')}.so",
            "size_bytes": len(elf),
            "sha256": elf_info["sha256"],
            "elf": elf_info,
            "binary_b64": base64.b64encode(elf).decode("ascii"),
            "warning": "Local fixture shape only — review before funding." if target in ("sbpf-payment", "sbpf-ctc1-vault", "sbpf-draft-amm") else None,
        }

    if target in ("ir-json", "python"):
        from compiler.codegen_py import generate_python
        from compiler.ir import dumps, lower_module
        from compiler.parser import parse_source
        from compiler.typecheck import check_module
        mod = parse_source(source)
        prot = check_module(mod)
        if target == "ir-json":
            text = dumps(lower_module(mod, prot))
            fname = "program.ir.json"
        else:
            text = generate_python(mod, prot)
            fname = "program.py"
        return {
            "status": "compiled_target",
            "target": target,
            "filename": fname,
            "size_bytes": len(text.encode("utf-8")),
            "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
            "output_text": text,
        }

    if target in CHAIN_TARGETS:
        chain = target.split(":", 1)[1]
        import compiler.__main__ as compiler_cli
        with tempfile.TemporaryDirectory(prefix="crust-studio-chain-") as tmp:
            tmp_dir = Path(tmp)
            src_file = tmp_dir / "spec.crust"
            out_dir = tmp_dir / "out"
            src_file.write_text(source, encoding="utf-8")
            code = compiler_cli.main(["compile", str(src_file), "--chain", chain, "--out-dir", str(out_dir), "--with-compact"])
            if code != 0:
                raise CompileError(f"Chain compilation failed for {chain}.")
            files = {}
            for path in sorted(out_dir.iterdir()):
                if path.is_file():
                    files[path.name] = path.read_text(encoding="utf-8", errors="replace")
        return {
            "status": "compiled_chain_package",
            "target": target,
            "chain": chain,
            "files": files,
            "file_count": len(files),
        }

    if target == "omni":
        from compiler.omnichain import compile_omni
        with tempfile.TemporaryDirectory(prefix="crust-studio-omni-") as tmp:
            out_dir = Path(tmp) / "omni"
            report = compile_omni(source, out_dir)
            files = {}
            for path in sorted(out_dir.rglob("*")):
                if path.is_file():
                    files[path.relative_to(out_dir).as_posix()] = path.read_text(encoding="utf-8", errors="replace")
        return {
            "status": "compiled_omni",
            "target": "omni",
            "chain": "omni",
            "report": report,
            "files": files,
        }

    raise ValueError(f"Unsupported compilation target '{target}'.")


def dispatch_extended(path: str, body: dict) -> dict | None:
    if not isinstance(body, dict):
        raise ValueError("JSON object body expected.")

    if path == "/api/generate":
        tpl = body.get("template_id")
        if not isinstance(tpl, str):
            raise ValueError("template_id is required.")
        params = body.get("params") or {}
        if not isinstance(params, dict):
            raise ValueError("params must be an object.")
        return generate_code(tpl, params)

    if path == "/api/prove-program":
        from studio import sandbox
        try:
            return sandbox.run("prove", _clean_source(body.get("source")))
        except sandbox.SandboxLimit:
            raise ValueError("This proof needs more time than Studio allows. Nothing was proved. "
                             "Run it on your own machine: crust program file.crust --out-dir build") from None

    if path == "/api/compile-native":
        return build(body.get("source"), body.get("target"), replay=body.get("replay") is not False)

    if path == "/api/e2b/run":
        op = body.get("operation", "compile")
        template = body.get("template")
        source = body.get("source")
        target = body.get("target")
        return run_e2b_job(operation=op, template=template, source=source, target=target)

    owner_id = str(body.get("_owner_id") or "default")

    if path == "/api/e2b/computer/start":
        res = body.get("resolution") or [1280, 720]
        if not (isinstance(res, list) and len(res) == 2 and all(isinstance(v, int) and 640 <= v <= 1920 for v in res)):
            raise ValueError("resolution must be [width, height] between 640 and 1920.")
        timeout = int(body.get("timeout", 600))
        if not 60 <= timeout <= 1800:
            raise ValueError("timeout must be between 60 and 1800 seconds.")
        url = body.get("initial_url")
        if url is not None and (not isinstance(url, str) or not (url.startswith("https://") or url.startswith("http://"))):
            raise ValueError("initial_url must start with https:// or http://")
        return start_computer(resolution=(res[0], res[1]), timeout=timeout, initial_url=url, owner_id=owner_id)

    if path == "/api/e2b/computer/exec":
        sid = body.get("sandbox_id")
        cmd = body.get("command")
        if not isinstance(sid, str) or not isinstance(cmd, str) or not 1 <= len(cmd) <= 2048:
            raise ValueError("sandbox_id and command (1–2048 chars) are required.")
        return exec_in_computer(sid, cmd, owner_id=owner_id)

    if path == "/api/e2b/computer/open":
        sid = body.get("sandbox_id")
        url = body.get("url")
        if not isinstance(sid, str) or not isinstance(url, str):
            raise ValueError("sandbox_id and url are required.")
        return open_in_computer_browser(sid, url, owner_id=owner_id)

    if path == "/api/e2b/computer/push":
        sid = body.get("sandbox_id")
        filename = body.get("filename", "program.crust")
        content = _clean_source(body.get("source"))
        if not isinstance(sid, str) or not isinstance(filename, str):
            raise ValueError("sandbox_id, filename, and source are required.")
        return push_source_to_computer(sid, filename, content, owner_id=owner_id)

    if path == "/api/e2b/computer/screenshot":
        sid = body.get("sandbox_id")
        if not isinstance(sid, str):
            raise ValueError("sandbox_id is required.")
        return screenshot_computer(sid, owner_id=owner_id)

    if path == "/api/e2b/computer/stop":
        sid = body.get("sandbox_id")
        if not isinstance(sid, str):
            raise ValueError("sandbox_id is required.")
        return stop_computer(sid, owner_id=owner_id)

    if path == "/api/solana/info":
        cluster = body.get("cluster", "edgenet")
        rpc_url = body.get("rpc_url")
        return cluster_info(cluster, rpc_url)

    if path == "/api/solana/balance":
        cluster = body.get("cluster", "edgenet")
        pubkey = body.get("pubkey")
        rpc_url = body.get("rpc_url")
        return dict(get_balance(cluster, pubkey, rpc_url), network=network_identity(cluster, rpc_url))

    if path == "/api/solana/airdrop":
        cluster = body.get("cluster", "edgenet")
        pubkey = body.get("pubkey")
        sol = float(body.get("sol", 2.0))
        rpc_url = body.get("rpc_url")
        require_network(cluster, rpc_url)
        return request_airdrop(cluster, pubkey, sol, rpc_url)

    if path == "/api/solana/crust-faucet":
        return crust_faucet_claim(body)

    if path == "/api/solana/deploy":
        return deploy_plan(body)

    if path == "/api/github/scaffold":
        name = body.get("name", "crust-program")
        source = _clean_source(body.get("source"))
        target = body.get("target", "sbpf-token")
        chain = body.get("chain", "solana")
        cluster = body.get("cluster", "edgenet")
        files = scaffold_repo_files(name=name, source=source, target=target, chain=chain, cluster=cluster)
        return {"status": "scaffolded", "name": name, "files": files, "file_count": len(files)}

    if path == "/api/github/push":
        repo = body.get("repo")
        name = body.get("name", "crust-program")
        source = _clean_source(body.get("source"))
        target = body.get("target", "sbpf-token")
        chain = body.get("chain", "solana")
        cluster = body.get("cluster", "edgenet")
        token = body.get("github_token")
        branch = body.get("branch", "main")
        private = bool(body.get("private", False))
        trigger_workflow = body.get("trigger_workflow") or None
        files = scaffold_repo_files(name=name, source=source, target=target, chain=chain, cluster=cluster)
        return push_to_github(
            files=files,
            repo=repo,
            token=token,
            branch=branch,
            private=private,
            trigger_workflow=trigger_workflow,
        )

    if path == "/api/trigger/dispatch":
        task_id = body.get("task_id")
        payload = body.get("payload") or {}
        idempotency_key = body.get("idempotency_key")
        return trigger_dispatch(task_id=task_id, payload=payload, idempotency_key=idempotency_key)

    if path == "/api/trigger/status":
        run_id = body.get("run_id")
        return trigger_get_run(run_id=run_id)

    if path == "/api/pipeline":
        from studio import sandbox
        return sandbox.run("pipeline", _clean_source(body.get("source")))

    if path == "/api/e2b/test-template":
        return verify_e2b_template(template=body.get("template"))

    if path == "/api/e2b/interpreter":
        return run_e2b_interpreter(
            code=body.get("code"),
            language=body.get("language", "python"),
            template=body.get("template"),
        )

    if path == "/api/e2b/computer/files":
        sid = body.get("sandbox_id")
        if not isinstance(sid, str):
            raise ValueError("sandbox_id is required.")
        return list_files_in_computer(sid, owner_id=owner_id)

    if path == "/api/solana/rpc":
        cluster = body.get("cluster", "edgenet")
        method = body.get("method", "getSlot")
        params = body.get("params") or []
        rpc_url = body.get("rpc_url")
        return execute_rpc_method(cluster, method, params, rpc_url_override=rpc_url)

    if path == "/api/solana/probe-all":
        return probe_all_clusters()

    if path == "/api/sbpf/disassemble":
        from crustcli.solana_ops import disassemble_sbpf
        elf_bytes = _artifact(body)
        return disassemble_sbpf(elf_bytes)

    if path == "/api/solana/rehearsal":
        from studio.workbench import run_rehearsal
        return run_rehearsal(body.get("kind", "transfer"), use_e2b=bool(body.get("use_e2b", False)))

    if path == "/api/clawd/prove":
        from studio.workbench import clawd_prove
        return clawd_prove(
            body.get("source"),
            mode=body.get("mode", "auto"),
            model=body.get("model", "SolanaOS/lean-prover-7b-GGUF"),
            max_tokens=int(body.get("max_tokens", 512)),
        )

    if path == "/api/solana/readback":
        from crustcli.solana_ops import readback_program
        cluster = body.get("cluster", "edgenet")
        found = readback_program(cluster, body.get("program_id"), rpc_url_override=body.get("rpc_url"))
        identity = network_identity(cluster, body.get("rpc_url"))
        return dict(found, network=identity, verified_executable=found["verified_executable"] and identity["verified"])

    if path == "/api/solana/multisig-proposal":
        from crustcli.solana_ops import build_multisig_proposal
        elf_bytes = _artifact(body)
        return build_multisig_proposal(
            elf_bytes=elf_bytes,
            cluster=body.get("cluster", "edgenet"),
            authority=body.get("authority"),
            signers=body.get("signers") or [],
            threshold=int(body.get("threshold", 1)),
            program_id=body.get("program_id") or None,
            pq_attestation_sha256=body.get("pq_attestation_sha256") or None,
        )

    if path == "/api/pq/attest":
        from studio.workbench import pq_attestation_payload, pq_sign_ephemeral_and_verify
        b64 = base64.b64encode(_artifact(body)).decode("ascii")
        net = body.get("network", "solana.edgenet")
        if body.get("sign_ephemeral"):
            return pq_sign_ephemeral_and_verify(b64, net)
        return pq_attestation_payload(b64, net)

    return None


def _ast_to_dict(node, depth: int = 0):
    if depth > 10:
        return "..."
    if node is None or isinstance(node, (str, int, float, bool)):
        return node
    if isinstance(node, (list, tuple)):
        return [_ast_to_dict(x, depth + 1) for x in node]
    if isinstance(node, dict):
        return {str(k): _ast_to_dict(v, depth + 1) for k, v in node.items()}
    if hasattr(node, "__dataclass_fields__"):
        out = {"_node": type(node).__name__}
        for fname in node.__dataclass_fields__:
            if fname == "span":
                continue
            out[fname] = _ast_to_dict(getattr(node, fname), depth + 1)
        return out
    return str(node)


def inspect_pipeline(source: str) -> dict:
    """Inspect real Crust compiler stages: Lexer -> Parser (AST) -> Typecheck -> Typed IR."""
    import time as _time
    from compiler.ast_nodes import FnDecl, PolicyDecl
    from compiler.ir import lower_module
    from compiler.lexer import tokenize
    from compiler.parser import parse_source
    from compiler.spec import is_spec_source, parse_spec_source
    from compiler.typecheck import check_module

    source = _clean_source(source)
    stages = []

    t0 = _time.perf_counter()
    tokens = tokenize(source)
    stages.append({
        "stage": "lexer",
        "title": "1. Lexer & Tokenization",
        "status": "ok",
        "duration_ms": round((_time.perf_counter() - t0) * 1000, 2),
        "summary": f"{len(tokens)} tokens scanned",
    })

    if is_spec_source(source):
        t1 = _time.perf_counter()
        spec = parse_spec_source(source)
        stages.append({
            "stage": "parser",
            "title": "2. Chain Spec Parser (AST)",
            "status": "ok",
            "duration_ms": round((_time.perf_counter() - t1) * 1000, 2),
            "summary": f"spec '{spec.name}' on chain '{spec.chain}' · {len(spec.obligations)} obligation(s)",
        })
        return {
            "mode": "chain_spec",
            "stages": stages,
            "token_count": len(tokens),
            "tokens_preview": [{"kind": t.kind, "value": t.value, "line": t.line} for t in tokens[:60]],
            "ast": _ast_to_dict(spec),
            "ir": None,
        }

    t1 = _time.perf_counter()
    module = parse_source(source)
    n_policies = sum(1 for item in module.items if isinstance(item, PolicyDecl))
    n_fns = sum(1 for item in module.items if isinstance(item, FnDecl))
    stages.append({
        "stage": "parser",
        "title": "2. Recursive-Descent Parser (AST)",
        "status": "ok",
        "duration_ms": round((_time.perf_counter() - t1) * 1000, 2),
        "summary": f"{n_policies} policy(s), {n_fns} function(s)",
    })

    t2 = _time.perf_counter()
    protections = check_module(module)
    stages.append({
        "stage": "typecheck",
        "title": "3. Type & Protection Boundary Checker",
        "status": "ok",
        "duration_ms": round((_time.perf_counter() - t2) * 1000, 2),
        "summary": "Checked u64 arithmetic & explicit protection boundaries verified",
    })

    t3 = _time.perf_counter()
    ir = lower_module(module, protections)
    stages.append({
        "stage": "ir",
        "title": "4. Typed IR Lowering (crust/ir/v1)",
        "status": "ok",
        "duration_ms": round((_time.perf_counter() - t3) * 1000, 2),
        "summary": f"Schema {ir.get('schema')} · ready for sBPF v3, Python, or Lean 4 emission",
    })

    return {
        "mode": "module",
        "stages": stages,
        "token_count": len(tokens),
        "tokens_preview": [{"kind": t.kind, "value": t.value, "line": t.line} for t in tokens[:60]],
        "ast": _ast_to_dict(module),
        "ir": ir,
    }


def crust_reference() -> dict:
    return {
        "allowed_rpc_methods": list(ALLOWED_RPC_METHODS),
        "sections": [
            {
                "id": "sbpf-token",
                "title": "Solana Native sBPF Token Transfer (880 B · 95 CU)",
                "target": "sbpf-token",
                "summary": "Pure checked u64 transfer arithmetic compiled directly to native Solana sBPF v3 ELF bytecode.",
                "code": (ROOT / "stdlib" / "token.crust").read_text(encoding="utf-8"),
            },
            {
                "id": "sbpf-hello",
                "title": "Minimal Solana Native sBPF Program",
                "target": "sbpf-hello",
                "summary": "Emits a standalone ~232-byte sBPF v3 ELF logging a static string on Solana.",
                "code": 'fn hello() -> str {\n  "Hello, Crust on Solana!"\n}\n',
            },
            {
                "id": "policy",
                "title": "Declarative Payment Policy & Protection Boundaries",
                "target": "ir-json",
                "summary": "Explicit chain, asset, lamport amount, finality, PQ signature, encryption, and replay binding.",
                "code": (ROOT / "unlock.crust").read_text(encoding="utf-8"),
            },
            {
                "id": "solana-spec",
                "title": "Solana Chain Verification Spec (Lean 4 Obligations)",
                "target": "chain:solana",
                "summary": "Compiles into a deterministic Lean 4 verification package with formal proof obligations.",
                "code": (ROOT / "chains" / "starter" / "spl_transfer.crust").read_text(encoding="utf-8"),
            },
            {
                "id": "bitcoin-spec",
                "title": "Bitcoin UTXO Conservation Spec",
                "target": "chain:bitcoin",
                "summary": "UTXO value conservation and fee policy checked by Lean 4.",
                "code": (ROOT / "chains" / "starter" / "bitcoin_payment.crust").read_text(encoding="utf-8"),
            },
            {
                "id": "ethereum-spec",
                "title": "Ethereum Owned Counter Spec",
                "target": "chain:ethereum",
                "summary": "Owner gate and balance conservation spec for Ethereum.",
                "code": (ROOT / "chains" / "starter" / "eth_owned_counter.crust").read_text(encoding="utf-8"),
            },
            {
                "id": "zcash-spec",
                "title": "Zcash Sapling Note Policy Spec",
                "target": "chain:zcash",
                "summary": "Fee/value arithmetic and spent-note guard for Zcash.",
                "code": (ROOT / "chains" / "starter" / "sapling_policy.crust").read_text(encoding="utf-8"),
            },
        ],
    }

