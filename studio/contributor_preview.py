"""Public, read-only contributor discovery. Never accepts addresses or credentials."""
from __future__ import annotations

import json
from pathlib import Path

LEDGER = Path(__file__).resolve().parents[1] / "bounties" / "ledger.json"
WAVE = Path(__file__).resolve().parents[1] / "svm-notes" / "research-wave.json"
BOARD = "https://bounty.crust.trade"
MCP = "https://crust.trade/mcp"


def catalog() -> dict:
    try:
        ledger = json.loads(LEDGER.read_text(encoding="utf-8"))
        if ledger.get("schema") != "crust-bounty-ledger/v1":
            raise ValueError("Unexpected ledger schema")
        rows = ledger["slots"]
        if not isinstance(rows, list) or len(rows) > 1000:
            raise ValueError("Invalid ledger")
        # A conditional activation is not an unclaimed slot, even if the ledger has not caught up.
        wave = research_wave()
        if wave["status"] != "snapshot":
            return {"status": "unavailable", "board": BOARD, "note": "Check the board and live issues directly."}
        reserved = {item["slot_id"] for item in wave["slots"]}
        slots = [
            {key: row[key] for key in ("slot_id", "title", "status", "reward_sol", "deadline", "issue_url")}
            for row in rows if row["status"] == "open" and row["slot_id"] not in reserved
        ]
    except (OSError, ValueError, KeyError, TypeError):
        return {"status": "unavailable", "board": BOARD, "note": "Check the board directly."}
    return {"status": "snapshot", "updated_at": ledger.get("updated_at"),
            "synced_at": ledger.get("synced_at"), "open_slots": slots,
            "board": BOARD, "note": "Bundled snapshot; check the live issue and obtain explicit maintainer activation before work. No slot is reserved or payout promised by this tool."}


def onboarding() -> dict:
    return {
        "mcp": MCP,
        "skill": "https://crust.trade/SKILL.md",
        "source": "https://github.com/Solizardking/Crust",
        "board": BOARD,
        "wallet_standard": "https://openwallet.sh/",
        "wallet_documentation": "https://docs.openwallet.sh/",
        "wallet_setup": "Optional, performed by the human contributor in their own trusted local wallet environment. A public Solana receiving address is enough for payout coordination after acceptance.",
        "claim": BOARD + "/claim",
        "review_required": True,
        "note": "Never send seed phrases, private keys, wallet credentials or payout addresses to this MCP. No wallets are created or accessed here; no actions, signing, or payments are performed. Use the official private claim flow after maintainer acceptance."
    }


def research_wave() -> dict:
    """Return dated public assignment references, not proof or payment verdicts."""
    try:
        data = json.loads(WAVE.read_text(encoding="utf-8"))
        if data["schema"] != "crust-svm-research-wave/v1":
            raise ValueError("Unexpected research wave schema")
        if not isinstance(data["slots"], list) or len(data["slots"]) != 5:
            raise ValueError("Unexpected slots")
        slots = []
        fields = ("slot_id", "title", "issue", "issue_url", "contributor",
                  "activation_url", "activation_status", "review_status",
                  "reward_sol", "receipt_status")
        for row in data["slots"]:
            item = {key: row[key] for key in fields}
            if "acceptance_url" in row:
                item["acceptance_url"] = row["acceptance_url"]
            slots.append(item)
        if len({row["slot_id"] for row in slots}) != 5:
            raise ValueError("Duplicate slot")
    except (OSError, ValueError, KeyError, TypeError):
        return {"status": "unavailable", "board": BOARD}
    return { "status": "snapshot", "wave": data["wave"],
             "deadline": data["deadline"], "slots": slots,
             "research_index": data["source"], "board": BOARD,
             "note": data["note"], "verified_proofs": False,
             "live_status": False, "next_step": "Check the linked issue for updated status; independently review submitted evidence before acceptance." }
