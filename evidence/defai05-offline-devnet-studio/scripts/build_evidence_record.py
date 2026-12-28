"""Build the repository-standard, hash-pinned Crust evidence record."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
REPO = PROJECT.parents[1]
PREFIX = "evidence/defai05-offline-devnet-studio/"
OUTPUT = REPO / "evidence" / "records" / "defai05-offline-devnet-studio.json"


def artifact(relative: str) -> dict:
    path = REPO / relative
    if not path.is_file():
        raise FileNotFoundError(f"evidence artifact does not exist: {relative}")
    return {
        "path": relative.replace("\\", "/"),
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
    }


def group(paths: list[str]) -> list[dict]:
    return [artifact(PREFIX + path) for path in paths]


def main() -> int:
    record = {
        "schema": "solana-evidence/v1",
        "project": "crust",
        "source_commit": "c757835cad1e904a6b2e1c1351da09e95992613b",
        "question": (
            "Can a human-controlled, offline-only Devnet planning UI enforce a pinned cluster reference, "
            "synthetic wallet boundary, action and fee caps, human review and unsigned export, while "
            "a Crust model and local replay check the stated bookkeeping rules?"
        ),
        "evidence": [
            {
                "kind": "bytecode_proof",
                "status": "local_checked",
                "network": "none",
                "scope": (
                    "Crust developer-preview Z3 proof of the exact source and compiled sBPF bytes, "
                    "including the named cluster, wallet-fixture, amount, fee, preview and seal invariants."
                ),
                "command": (
                    ".venv/Scripts/python.exe ./crust program "
                    "./evidence/defai05-offline-devnet-studio/stake_plan.crust --out-dir "
                    "./evidence/defai05-offline-devnet-studio/proof-build"
                ),
                "artifacts": group([
                    "stake_plan.crust",
                    "proof-build/defai05_stake_plan.so",
                    "proof-build/defai05_stake_plan.idl.json",
                    "proof-build/defai05_stake_plan.proof.json",
                    "scripts/replay-proof.py",
                ]),
            },
            {
                "kind": "local_replay",
                "status": "local_checked",
                "network": "local",
                "scope": (
                    "LiteSVM-only replay against a synthetic program-owned account. Rejected calls preserve account bytes. "
                    "Zeroed placeholder signatures are used with signature verification disabled; no keypair, signature, "
                    "RPC, Devnet account or live funds are used."
                ),
                "command": (
                    "PYTHONPATH=sdk/python .venv/Scripts/python.exe "
                    "evidence/defai05-offline-devnet-studio/scripts/replay_litesvm.py"
                ),
                "artifacts": group([
                    "scripts/replay_litesvm.py",
                    "refusal-replay.json",
                    "fixtures/example-plan.json",
                    "proof-build/defai05_stake_plan.proof.json",
                    "proof-build/defai05_stake_plan.so",
                ]),
            },
            {
                "kind": "local_replay",
                "status": "local_checked",
                "network": "none",
                "scope": (
                    "Dependency-free Node test suite covering the lock file and tampering, wallet boundary, "
                    "u64 arithmetic, caps, acknowledgements, sealed-plan behavior, JSON/Base64 export, "
                    "CSP/network restrictions and proof/replay artifact consistency."
                ),
                "command": "node --test evidence/defai05-offline-devnet-studio/test/*.test.cjs",
                "artifacts": group([
                    "index.html", "styles.css", "app.js", "planner.js",
                    "cluster-lock.json", "wallet-fixture.json", "fee-fixture.json",
                    "fixtures/example-plan.json", "fixtures/example-plan.base64.txt",
                    "test/planner.test.cjs", "test/offline-policy.test.cjs",
                    "test/proof-artifacts.test.cjs", "test/example-plan.test.cjs",
                    "test/browser-flow.test.cjs", "test/litesvm-evidence.test.cjs",
                    "test/hash-manifest.test.cjs", "scripts/make-hashes.py",
                    "scripts/validate.ps1", "scripts/build_evidence_record.py",
                    "SHA256SUMS.txt", "TOOLCHAIN.lock.json", "proof-build/ui-preview.png",
                    "AI_DISCLOSURE.md", "LIMITATIONS.md", "SOURCES.md",
                    "SUBMISSION_CHECKLIST.md", "README.md",
                ]),
            },
            {
                "kind": "provenance",
                "status": "reported",
                "network": "none",
                "scope": (
                    "Pinned Devnet hash is an official documentation example, not a live check; Stake Program ID is "
                    "referenced to the official Solana Stake Program repository. Wallet and fee data are synthetic fixtures."
                ),
                "artifacts": group([
                    "cluster-lock.json", "wallet-fixture.json", "fee-fixture.json", "README.md"
                ]),
            },
        ],
        "limitations": [
            "This is an offline planning demonstration, not a wallet, staking client, transaction builder or deployment.",
            "The Devnet genesis hash is a documentation reference, not live-verified; Devnet can reset.",
            "The fee fixture is synthetic and excludes rent, account funding and all other required balances.",
            "The sum of action amounts is not a net stake balance; no stake activation, deactivation, withdrawal epoch, validator or reward semantics are modelled.",
            "LiteSVM uses zeroed placeholder signatures with signature verification disabled; cryptographic signer authentication is not tested.",
            "No RPC, Devnet, testnet, mainnet, wallet, live keys, live funds, signature or external network broadcast is used.",
            "Crust Z3 proof covers only the exact compiled bytes and named model rules; it is not a security audit or deployed-program guarantee.",
            "Independent maintainer review and bounty acceptance remain pending; no payment or deployment is claimed.",
        ],
        "authorization": False,
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"WROTE {OUTPUT.relative_to(REPO)} ({sum(len(item['artifacts']) for item in record['evidence'])} artifact hashes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
