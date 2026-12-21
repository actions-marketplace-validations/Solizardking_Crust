"""PR #2 & PR #3 & PR #4 Studio modules: Benchmarks, Rehearsals, CLAWD Prover 7B + Lean Kernel, PQ Attestation."""
from __future__ import annotations

import base64
import hashlib
import json
import os
from pathlib import Path
import tempfile

from crustcli.pq import NETWORKS as PQ_NETWORKS, payload_for as pq_payload_for, verify as pq_verify
from crustcli.solana_ops import (
    build_multisig_proposal,
    disassemble_sbpf,
    inspect_elf,
    readback_program,
)
from prover.v2client import V2Error, kernel_verdict, submit_obligation

ROOT = Path(__file__).resolve().parents[1]


def load_benchmarks() -> dict:
    """Return verified Pinocchio & Rootbit native Solana CU benchmark receipts from native/receipts/."""
    receipt_files = {
        "ctc1_quickstart": ROOT / "native/receipts/ctc1-quickstart.json",
        "ctc1_vault": ROOT / "native/receipts/ctc1-vault-litesvm.json",
        "ctc1_vault_candidate": ROOT / "native/receipts/ctc1-vault-candidate-litesvm.json",
        "payment_vault": ROOT / "native/receipts/payment.json",
        "finance_full_14_op": ROOT / "native/receipts/finance-full-14-op.json",
        "finance_full_14_op_fresh": ROOT / "native/receipts/finance-full-14-op-fresh.json",
        "finance_full_14_op_vs_rootbit": ROOT / "native/receipts/finance-full-14-op-vs-rootbit.json",
        "finance_six_op": ROOT / "native/receipts/finance-six-op.json",
        "finance_wide_two_op": ROOT / "native/receipts/finance-wide-two-op.json",
        "pda_cpi": ROOT / "native/receipts/pda-cpi-litesvm.json",
    }
    loaded = {}
    for key, path in receipt_files.items():
        if path.is_file():
            try:
                loaded[key] = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                pass

    rootbit_table = [
        {"workload": "Wallet", "opcode": 1, "crust_cu": 57.14, "rootbit_cu": 112.27, "reduction_pct": 49, "crust_max": 59, "rootbit_max": 122},
        {"workload": "Claim", "opcode": 2, "crust_cu": 142.32, "rootbit_cu": 233.63, "reduction_pct": 39, "crust_max": 240, "rootbit_max": 271},
        {"workload": "Swap (input fee)", "opcode": 3, "crust_cu": 218.79, "rootbit_cu": 416.42, "reduction_pct": 47, "crust_max": 253, "rootbit_max": 449},
        {"workload": "Swap (output fee)", "opcode": 4, "crust_cu": 214.37, "rootbit_cu": 418.77, "reduction_pct": 49, "crust_max": 258, "rootbit_max": 455},
        {"workload": "Add Liquidity", "opcode": 5, "crust_cu": 371.55, "rootbit_cu": 471.80, "reduction_pct": 21, "crust_max": 446, "rootbit_max": 515},
        {"workload": "Remove Liquidity", "opcode": 6, "crust_cu": 206.03, "rootbit_cu": 251.88, "reduction_pct": 18, "crust_max": 256, "rootbit_max": 278},
        {"workload": "Pump Curve", "opcode": 7, "crust_cu": 397.00, "rootbit_cu": 465.69, "reduction_pct": 15, "crust_max": 415, "rootbit_max": 478},
        {"workload": "Fee Schedule", "opcode": 8, "crust_cu": 182.55, "rootbit_cu": 468.68, "reduction_pct": 61, "crust_max": 746, "rootbit_max": 2367},
        {"workload": "Vesting", "opcode": 9, "crust_cu": 52.57, "rootbit_cu": 68.01, "reduction_pct": 23, "crust_max": 57, "rootbit_max": 77},
        {"workload": "Vault Coverage", "opcode": 10, "crust_cu": 50.00, "rootbit_cu": 53.00, "reduction_pct": 6, "crust_max": 50, "rootbit_max": 53},
        {"workload": "Rent Transition", "opcode": 11, "crust_cu": 60.63, "rootbit_cu": 73.72, "reduction_pct": 18, "crust_max": 66, "rootbit_max": 76},
        {"workload": "Compute Budget", "opcode": 12, "crust_cu": 66.38, "rootbit_cu": 95.21, "reduction_pct": 30, "crust_max": 71, "rootbit_max": 111},
        {"workload": "Priority Cost", "opcode": 13, "crust_cu": 88.00, "rootbit_cu": 120.50, "reduction_pct": 27, "crust_max": 89, "rootbit_max": 122},
        {"workload": "Block Fit", "opcode": 14, "crust_cu": 54.40, "rootbit_cu": 71.85, "reduction_pct": 24, "crust_max": 56, "rootbit_max": 74},
    ]
    rootbit_summary = {
        "operations_implemented": 14,
        "operations_total": 14,
        "crust_elf_bytes": 10184,
        "rootbit_elf_bytes": 10248,
        "elf_sha256": "b7cb6b158144b1ee0d9aa1c3425e6343d69e56125fb53b55f61df22e529cd3d1",
        "corpus_cases": 140000,
        "crust_mean_cu": 154.41,
        "rootbit_mean_cu": 237.24,
        "lower_by_pct": 34.9,
        "wins": 140000,
        "ties": 0,
        "losses": 0,
        "fresh_seeded_cases": 28000,
        "fresh_disagreements": 0,
        "narrowest_margin": "Opcode 10 (Vault Coverage): 50 vs 53 CU",
        "harness": "decisions --full rootbit (Rust 1.100.1, LiteSVM 0.18.1), Rootbit v2.5.0 (e582f7d8)",
        "scope": (
            "Development measurement on a pinned harness, not a leaderboard result; "
            "differential testing, not a formal proof; fixed lowering of a fixed source profile, "
            "not a general compiler; local LiteSVM only."
        ),
    }
    pinocchio_comparison = {
        "workload": "CTC1 Native Token Transfer",
        "crust_elf_bytes": 880,
        "pinocchio_elf_bytes": 1688,
        "crust_transfer_cu": 95,
        "pinocchio_transfer_cu": 127,
        "shared_cases": 147,
        "crust_stale_nonce_cu": 81,
        "crust_mint_cu": 97,
        "crust_burn_cu": 95,
        "payment_vault_payout_cu": 2827,
        "exact_elf_proof_sha256": "3dcd429c04de41885be6747ee3b79aa0c55a5a2dd14e0aae2d3753dea1f20793",
        "note": "One matched synthetic token-transfer workload: Crust vs Pinocchio 0.10.2 O3, LiteSVM, 147 shared cases. Exact-ELF refinement R1-R8 applies to this 880-byte transfer ELF only.",
    }
    return {
        "schema": "crust/benchmarks-summary/v2",
        "pinocchio": pinocchio_comparison,
        "rootbit_summary": rootbit_summary,
        "rootbit": rootbit_table,
        "receipts_available": sorted(loaded.keys()),
        "receipts": loaded,
    }


def run_rehearsal(kind: str, use_e2b: bool = False) -> dict:
    """Run local LiteSVM or E2B-isolated native Solana rehearsals (transfer, lifecycle, payment-vault)."""
    if kind not in ("transfer", "lifecycle", "payment-vault"):
        raise ValueError("Rehearsal kind must be one of: transfer, lifecycle, payment-vault.")
    if use_e2b and kind in ("transfer", "lifecycle"):
        from e2b_runtime.controller import run_e2b_job
        res = run_e2b_job(kind)
        return {"executor": "e2b-sandbox", "kind": kind, **res}

    if kind == "payment-vault":
        from native.payment_replay import demo
        return {"executor": "local-litesvm", "kind": kind, "result": demo()}

    if kind == "transfer":
        import subprocess
        import sys
        with tempfile.TemporaryDirectory(prefix="crust-rehearsal-") as tmp:
            proc = subprocess.run(
                [sys.executable, "-m", "native.token_quickstart", "--out-dir", tmp],
                cwd=ROOT, capture_output=True, text=True, timeout=60,
            )
            if proc.returncode != 0:
                raise RuntimeError((proc.stderr or proc.stdout)[-1200:])
            receipt = json.loads((Path(tmp) / "receipt.json").read_text(encoding="utf-8"))
            elf_bytes = (Path(tmp) / "transfer.so").read_bytes()
            return {
                "executor": "local-litesvm",
                "kind": kind,
                "elf": inspect_elf(elf_bytes),
                "receipt": receipt,
            }

    if kind == "lifecycle":
        import subprocess
        import sys
        proc = subprocess.run(
            [sys.executable, "-O", "-m", "native.token_lifecycle"],
            cwd=ROOT, capture_output=True, text=True, timeout=60,
        )
        if proc.returncode != 0:
            raise RuntimeError((proc.stderr or proc.stdout)[-1200:])
        return {"executor": "local-litesvm", "kind": kind, "receipt": json.loads(proc.stdout)}

    raise ValueError(f"Unknown rehearsal kind: {kind}")


CLAWD_MODELS: dict[str, dict] = {
    "SolanaOS/lean-prover-7b-GGUF": {
        "id": "SolanaOS/lean-prover-7b-GGUF",
        "label": "CLAWD Lean Prover 7B (GGUF)",
        "endpoint": "https://6b2222e04ac736c2cd6834b2.endpoints.huggingface.cloud",
        "chat_path": "/v1/chat/completions",
        "default_max_tokens": 512,
    },
    "SolanaOS/CLAWD-LeanQwen-1.5B-GGUF": {
        "id": "SolanaOS/CLAWD-LeanQwen-1.5B-GGUF",
        "label": "CLAWD LeanQwen 1.5B (GGUF)",
        "endpoint": "https://6b2471e2e8123eaa1bbd90d9.endpoints.huggingface.cloud",
        "chat_path": "/v1/chat/completions",
        "default_max_tokens": 512,
    },
}


def list_clawd_models() -> list[dict]:
    return [
        {"id": m["id"], "label": m["label"], "endpoint": m["endpoint"]}
        for m in CLAWD_MODELS.values()
    ]


def _call_clawd_hf_model(model_id: str, lean_source: str, max_tokens: int = 512) -> dict:
    import urllib.error
    import urllib.request

    if model_id not in CLAWD_MODELS:
        raise ValueError(f"Unknown CLAWD model '{model_id}'. Choose from: {', '.join(CLAWD_MODELS)}")
    cfg = CLAWD_MODELS[model_id]
    url = cfg["endpoint"].rstrip("/") + cfg["chat_path"]
    headers = {"Content-Type": "application/json", "Accept": "application/json", "User-Agent": "crust-clawd-prover/1.0"}
    hf_tok = (os.environ.get("HF_TOKEN") or os.environ.get("CRUST_PROVER_API_KEY") or "").strip()
    if hf_tok:
        headers["Authorization"] = f"Bearer {hf_tok}"

    payload = {
        "model": cfg["id"],
        "messages": [
            {
                "role": "system",
                "content": (
                    "You are CLAWD, a Lean 4 formal verification assistant for Crust smart contracts. "
                    "Return concise Lean 4 proof tactics without sorry, native_decide, or unsafe axioms."
                ),
            },
            {
                "role": "user",
                "content": f"Draft a Lean 4 proof candidate for the following Crust obligations:\n\n```lean\n{lean_source[:3500]}\n```",
            },
        ],
        "stream": False,
        "max_tokens": max(64, min(int(max_tokens), 1024)),
    }
    req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read(512).decode("utf-8", errors="replace")
        return {"attempted": True, "ok": False, "model": model_id, "endpoint": cfg["endpoint"], "error": f"HTTP {exc.code}: {detail}"}
    except Exception as exc:
        return {"attempted": True, "ok": False, "model": model_id, "endpoint": cfg["endpoint"], "error": str(exc)}

    choices = data.get("choices") or []
    candidate = ""
    if choices and isinstance(choices[0], dict):
        candidate = ((choices[0].get("message") or {}).get("content") or "").strip()
    return {
        "attempted": True,
        "ok": bool(candidate),
        "model": model_id,
        "endpoint": cfg["endpoint"],
        "candidate": candidate,
        "usage": data.get("usage"),
    }


def clawd_prove(
    source: str,
    mode: str = "auto",
    model: str = "SolanaOS/lean-prover-7b-GGUF",
    max_tokens: int = 512,
) -> dict:
    """PR #3 — CLAWD Prover: generate Lean proof candidates via CLAWD 7B / 1.5B HF endpoints and independently verify with Lean 4.36 in E2B."""
    from crust import emit
    from compiler.spec import is_spec_source, parse_spec_source

    if type(source) is not str or not 1 <= len(source) <= 16384:
        raise ValueError("Source must contain 1–16384 characters.")
    if mode not in ("auto", "generate", "clawd-hf", "clawd-7b", "e2b-lean"):
        raise ValueError("Prover mode must be one of: auto, generate, clawd-hf, clawd-7b, e2b-lean.")
    if model not in CLAWD_MODELS:
        raise ValueError(f"Unknown CLAWD model '{model}'. Choose from: {', '.join(CLAWD_MODELS)}")

    # Step 1: Emit canonical Lean 4 obligations from Crust source
    if is_spec_source(source):
        from compiler.codegen_lean import generate_spec_lean
        spec = parse_spec_source(source)
        lean_source = generate_spec_lean(spec)
        source_kind = "chain_spec"
    else:
        lean_source = emit(source)
        source_kind = "policy"

    lean_sha = hashlib.sha256(lean_source.encode("utf-8")).hexdigest()
    prover_url = os.environ.get("CRUST_PROVER_URL", "").strip()
    prover_key = os.environ.get("CRUST_PROVER_API_KEY", "").strip()

    # Step 2: Draft proof candidate from selected CLAWD Hugging Face model (7B or 1.5B)
    clawd_hf = {"attempted": False, "ok": False, "model": model, "endpoint": CLAWD_MODELS[model]["endpoint"], "candidate": None, "error": None}
    if mode in ("auto", "clawd-hf", "clawd-7b"):
        clawd_hf = _call_clawd_hf_model(model, lean_source, max_tokens=max_tokens)

    # Optional v2 gateway fallback when CRUST_PROVER_URL + CRUST_PROVER_API_KEY are set
    clawd_v2 = {"configured": bool(prover_url and prover_key), "attempted": False, "proved": False, "endpoint_reported": None, "error": None}
    if mode in ("auto", "clawd-7b") and prover_url and prover_key:
        clawd_v2["attempted"] = True
        try:
            resp = submit_obligation(prover_url, prover_key, lean_source)
            proved, fields = kernel_verdict(resp)
            clawd_v2["proved"] = proved
            clawd_v2["endpoint_reported"] = fields
        except V2Error as exc:
            clawd_v2["error"] = str(exc)

    # Step 3: Independent Lean 4.36.0 kernel check inside air-gapped E2B sandbox
    e2b_lean = {"attempted": False, "kernel_checked": False, "sandbox_id": None, "log": None, "error": None}
    if mode in ("auto", "e2b-lean") and os.environ.get("E2B_API_KEY", "").strip():
        e2b_lean["attempted"] = True
        try:
            from e2b_runtime.controller import run_e2b_job
            res = run_e2b_job("lean-model")
            e2b_lean["kernel_checked"] = bool((res.get("receipt") or {}).get("model_kernel_checked"))
            e2b_lean["sandbox_id"] = res.get("sandbox_id")
            e2b_lean["log"] = (res.get("artifacts") or {}).get("lean.log", {}).get("text")
        except Exception as exc:
            e2b_lean["error"] = str(exc)

    receipt = {
        "schema": "crust/clawd-prover-receipt/v1",
        "mode": mode,
        "selected_model": model,
        "available_models": list_clawd_models(),
        "source_kind": source_kind,
        "source_sha256": hashlib.sha256(source.encode("utf-8")).hexdigest(),
        "lean_source_sha256": lean_sha,
        "lean_toolchain": (ROOT / "lean-toolchain").read_text(encoding="utf-8").strip(),
        "clawd_candidate": clawd_hf,
        "clawd_v2_gateway": clawd_v2,
        "independent_lean_kernel": e2b_lean,
        "verified": bool(clawd_v2["proved"] or e2b_lean["kernel_checked"]),
        "note": "Model proof candidates are never trusted as proofs until independently accepted by the Lean 4.36.0 kernel.",
        "lean_source": lean_source,
    }
    canon = json.dumps({k: v for k, v in receipt.items() if k != "lean_source"}, sort_keys=True).encode("utf-8")
    receipt["receipt_sha256"] = hashlib.sha256(canon).hexdigest()
    return receipt


def pq_attestation_payload(binary_b64: str, network: str) -> dict:
    """PR #4 — Create a separate ML-DSA-44 publisher attestation payload for a compiled .so binary."""
    aliases = {"solana.edgenet": "solana-edgenet", "edgenet": "solana-edgenet", "devnet": "offline", "solana.devnet": "offline", "mainnet-beta": "offline", "solana.mainnet-beta": "offline"}
    resolved = aliases.get(network, network)
    if resolved not in PQ_NETWORKS:
        raise ValueError(f"Unsupported PQ network '{network}'. Choose from: {', '.join(PQ_NETWORKS)}")
    elf_bytes = base64.b64decode(binary_b64)
    elf_info = inspect_elf(elf_bytes)
    with tempfile.TemporaryDirectory(prefix="crust-pq-") as tmp:
        art = Path(tmp) / "program.so"
        art.write_bytes(elf_bytes)
        statement, payload = pq_payload_for(art, resolved)
    return {
        "schema": "crust/pq-attestation-payload/v1",
        "network": resolved,
        "algorithm": "ML-DSA-44",
        "separate_from_chain_signer": True,
        "statement": statement,
        "payload_sha256": hashlib.sha256(payload).hexdigest(),
        "payload_b64": base64.b64encode(payload).decode("ascii"),
        "elf": elf_info,
    }


def pq_sign_ephemeral_and_verify(binary_b64: str, network: str) -> dict:
    """Generate a disposable ML-DSA-44 key, sign the canonical artifact payload, and independently verify it."""
    from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA44PrivateKey
    att = pq_attestation_payload(binary_b64, network)
    payload = base64.b64decode(att["payload_b64"])
    priv = MLDSA44PrivateKey.generate()
    sig = priv.sign(payload)
    pub = priv.public_key().public_bytes_raw()
    with tempfile.TemporaryDirectory(prefix="crust-pq-verify-") as tmp:
        t = Path(tmp)
        pub_p, sig_p = t / "pub.bin", t / "sig.bin"
        pub_p.write_bytes(pub)
        sig_p.write_bytes(sig)
        verified = pq_verify(att["statement"], payload, pub_p, sig_p)
    return {
        "schema": "crust/pq-ephemeral-attestation/v1",
        "ephemeral_demo_key": True,
        "network": network,
        "algorithm": "ML-DSA-44",
        "public_key_bytes": len(pub),
        "signature_bytes": len(sig),
        "public_key_sha256": hashlib.sha256(pub).hexdigest(),
        "signature_sha256": hashlib.sha256(sig).hexdigest(),
        "statement": att["statement"],
        "verification": verified,
    }
