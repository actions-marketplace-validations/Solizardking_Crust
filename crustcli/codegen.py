"""Code-generation templates for Solana native sBPF and multi-chain Crust specs."""
from __future__ import annotations

from pathlib import Path
import re
import sys

ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))

TEMPLATES: dict[str, dict] = {
    "solana-program": {
        "id": "solana-program",
        "title": "Your Own Proved Solana Program",
        "chain": "solana",
        "kind": "sbpf",
        "target": "sbpf-program",
        "filename": "agent_budget.crust",
        "description": "Accounts, instructions and rules you write. Compile and prove with `crust program`.",
        "source_path": "examples/programs/agent_budget.crust",
        "params": [],
    },
    "solana-token": {
        "id": "solana-token",
        "title": "Solana Native CTC1 Token Transfer",
        "chain": "solana",
        "kind": "sbpf",
        "target": "sbpf-token",
        "filename": "token.crust",
        "description": "880-byte native Solana sBPF v3 token transfer (95 CU, checked u64 arithmetic, nonce guard).",
        "source_path": "stdlib/token.crust",
        "params": [],
    },
    "solana-supply": {
        "id": "solana-supply",
        "title": "Solana Native CTC1 Mint & Burn Supply",
        "chain": "solana",
        "kind": "sbpf",
        "target": "sbpf-token-supply",
        "filename": "token_supply.crust",
        "description": "Native sBPF v3 checked mint/burn supply program (97/95 CU, supply cap invariants).",
        "source_path": "stdlib/token_supply.crust",
        "params": [],
    },
    "solana-lifecycle": {
        "id": "solana-lifecycle",
        "title": "Solana Native Full Token Lifecycle",
        "chain": "solana",
        "kind": "sbpf",
        "target": "sbpf-lifecycle",
        "filename": "token_lifecycle.crust",
        "description": "Composed native sBPF v3 program with mint init, cell init, mint, transfer, and burn.",
        "source_path": "stdlib/token.crust",
        "params": [],
    },
    "solana-hello": {
        "id": "solana-hello",
        "title": "Solana Native Hello Program",
        "chain": "solana",
        "kind": "sbpf",
        "target": "sbpf-hello",
        "filename": "hello.crust",
        "description": "Minimal native Solana sBPF v3 program that logs a custom greeting string.",
        "default_source": 'fn hello() -> str {\n  "Hello, Crust on Solana!"\n}\n',
        "params": [{"name": "greeting", "label": "Greeting message", "default": "Hello, Crust on Solana!"}],
    },
    "solana-counter": {
        "id": "solana-counter",
        "title": "Solana Native Checked Counter",
        "chain": "solana",
        "kind": "sbpf",
        "target": "sbpf-counter",
        "filename": "counter.crust",
        "description": "Native Solana sBPF v3 account counter with checked u64 increment.",
        "source_path": "native/examples/counter.crust",
        "params": [],
    },
    "solana-vault": {
        "id": "solana-vault",
        "title": "Solana Native PDA Payout Vault",
        "chain": "solana",
        "kind": "sbpf",
        "target": "sbpf-ctc1-vault",
        "filename": "token_vault.crust",
        "description": "Native sBPF v3 PDA-signed CPI payout vault calling the CTC1 token program.",
        "source_path": "native/examples/token_vault.crust",
        "params": [{"name": "seed", "label": "PDA seed", "default": "ctc1-vault"}],
    },
    "solana-pda-cpi": {
        "id": "solana-pda-cpi",
        "title": "Solana Native PDA + CPI Caller",
        "chain": "solana",
        "kind": "sbpf",
        "target": "sbpf-pda-cpi",
        "filename": "pda_cpi.crust",
        "description": "1,208-byte native sBPF v3 caller that derives a canonical PDA and invokes CPI.",
        "source_path": "native/examples/pda_cpi.crust",
        "params": [],
    },
    "solana-finance": {
        "id": "solana-finance",
        "title": "Solana Native Institutional Finance Suite (6-op)",
        "chain": "solana",
        "kind": "sbpf",
        "target": "sbpf-finance",
        "filename": "finance.crust",
        "description": "Six native sBPF v3 institutional finance ops (vesting, vault, rent, compute budget, priority, block fit).",
        "source_path": "native/examples/finance.crust",
        "params": [],
    },
    "solana-finance-full": {
        "id": "solana-finance-full",
        "title": "Solana Native Full 14-Op Finance ELF",
        "chain": "solana",
        "kind": "sbpf",
        "target": "sbpf-finance-full",
        "filename": "finance_amm.crust",
        "description": "All 14 Rootbit finance operations in one 9,952-byte sBPF v3 ELF (mean 110.40 CU vs 237.24 on 140,000-case corpus).",
        "source_path": "native/examples/finance_amm.crust",
        "params": [],
    },
    "solana-anton": {
        "id": "solana-anton",
        "title": "Solana Native Anton AMM Trade",
        "chain": "solana",
        "kind": "sbpf",
        "target": "sbpf-anton",
        "filename": "anton_trade.crust",
        "description": "Native sBPF v3 constant-product AMM trade invariant program.",
        "source_path": "native/examples/anton_trade.crust",
        "params": [],
    },
    "solana-policy": {
        "id": "solana-policy",
        "title": "Solana EdgeNet Payment Policy",
        "chain": "solana",
        "kind": "policy",
        "target": "ir-json",
        "filename": "unlock.crust",
        "description": "Declarative Crust payment policy targeting Solana EdgeNet with replay refusal and Lean obligations.",
        "source_path": "unlock.crust",
        "params": [
            {"name": "policy_name", "label": "Policy name", "default": "unlock"},
            {"name": "amount", "label": "Amount (lamports)", "default": "1000000"},
        ],
    },
    "solana-spec": {
        "id": "solana-spec",
        "title": "Solana Chain Verification Spec",
        "chain": "solana",
        "kind": "spec",
        "target": "chain:solana",
        "filename": "spl_transfer.crust",
        "description": "Solana chain spec compiling to Lean 4 proof obligations and verification package.",
        "source_path": "chains/starter/spl_transfer.crust",
        "params": [],
    },
    "bitcoin-payment": {
        "id": "bitcoin-payment",
        "title": "Bitcoin UTXO Payment Spec",
        "chain": "bitcoin",
        "kind": "spec",
        "target": "chain:bitcoin",
        "filename": "bitcoin_payment.crust",
        "description": "Bitcoin UTXO conservation and fee policy spec compiling to Lean 4 obligations.",
        "source_path": "chains/starter/bitcoin_payment.crust",
        "params": [],
    },
    "ethereum-counter": {
        "id": "ethereum-counter",
        "title": "Ethereum Owned Counter Spec",
        "chain": "ethereum",
        "kind": "spec",
        "target": "chain:ethereum",
        "filename": "eth_owned_counter.crust",
        "description": "Ethereum owner-gate and balance conservation spec compiling to Lean 4 obligations.",
        "source_path": "chains/starter/eth_owned_counter.crust",
        "params": [],
    },
    "zcash-sapling": {
        "id": "zcash-sapling",
        "title": "Zcash Sapling Policy Spec",
        "chain": "zcash",
        "kind": "spec",
        "target": "chain:zcash",
        "filename": "sapling_policy.crust",
        "description": "Zcash Sapling fee/value arithmetic and spent-note gate spec compiling to Lean 4 obligations.",
        "source_path": "chains/starter/sapling_policy.crust",
        "params": [],
    },
    "omnichain-bridge": {
        "id": "omnichain-bridge",
        "title": "Omnichain Solana + Ethereum Spec",
        "chain": "omni",
        "kind": "omni",
        "target": "omni",
        "filename": "bridge_message.crust",
        "description": "Cross-chain Solana + Ethereum message conservation spec compiled with `crust omni`.",
        "source_path": "chains/omni/examples/transfer_message.crust",
        "fallback_source": (
            "omni bridge_transfer {\n"
            "  chains solana, ethereum;\n"
            "  state {\n"
            "    locked: u64;\n"
            "    minted: u64;\n"
            "    nonce: u64;\n"
            "  }\n"
            "  obligation conservation {\n"
            "    statement: \"∀ (locked minted : Nat), locked = minted -> locked = minted\";\n"
            "  }\n"
            "}\n"
        ),
        "params": [],
    },
}


def _read_template_source(meta: dict) -> str:
    if "source_path" in meta:
        path = ROOT / meta["source_path"]
        if path.is_file():
            return path.read_text(encoding="utf-8")
    if "default_source" in meta:
        return meta["default_source"]
    if "fallback_source" in meta:
        return meta["fallback_source"]
    raise ValueError(f"Template source unavailable for {meta['id']}")


def list_templates() -> list[dict]:
    items = []
    for tid, meta in TEMPLATES.items():
        items.append({
            "id": tid,
            "title": meta["title"],
            "chain": meta["chain"],
            "kind": meta["kind"],
            "target": meta["target"],
            "filename": meta["filename"],
            "description": meta["description"],
            "params": meta.get("params", []),
        })
    return items


def generate_code(template_id: str, params: dict | None = None) -> dict:
    if template_id not in TEMPLATES:
        raise ValueError(f"Unknown template '{template_id}'. Valid: {', '.join(TEMPLATES)}")
    meta = TEMPLATES[template_id]
    params = params or {}
    source = _read_template_source(meta)

    if template_id == "solana-hello" and params.get("greeting"):
        greeting = str(params["greeting"]).replace("\\", "").replace('"', "").strip()
        if not 1 <= len(greeting) <= 64:
            raise ValueError("Greeting must be 1–64 printable characters.")
        source = f'fn hello() -> str {{\n  "{greeting}"\n}}\n'
    elif template_id == "solana-vault" and params.get("seed"):
        seed = str(params["seed"]).strip()
        if not re.fullmatch(r"[A-Za-z0-9._-]{1,32}", seed):
            raise ValueError("Vault seed must match [A-Za-z0-9._-]{1,32}.")
        source = (
            "// A local CTC1 payout: canonical source PDA; fixed token program and fixture controller.\n"
            f'fn vault_seed() -> str {{ "{seed}" }}\n'
        )
    elif template_id == "solana-policy":
        name = str(params.get("policy_name", "unlock")).strip() or "unlock"
        if not re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_]{0,31}", name):
            raise ValueError("Policy name must be a valid identifier.")
        amount_raw = str(params.get("amount", "1000000")).strip() or "1000000"
        if not amount_raw.isdigit() or not (1 <= int(amount_raw) <= 2**64 - 1):
            raise ValueError("Amount must be a positive u64 integer.")
        source = (
            f"policy {name} {{\n"
            "  chain solana.edgenet;\n"
            "  asset sol;\n"
            f"  amount {amount_raw} lamports;\n"
            "  recipient quote;\n"
            "  finality finalized;\n"
            "  pq_signature none;\n"
            "  encryption none;\n"
            "  boundary public_fixture;\n"
            "  bind request;\n"
            "}\n"
        )

    return {
        "template_id": template_id,
        "title": meta["title"],
        "chain": meta["chain"],
        "kind": meta["kind"],
        "target": meta["target"],
        "filename": meta["filename"],
        "description": meta["description"],
        "source": source,
    }
