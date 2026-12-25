"""Offline contributor discovery; no appointment or payment authority."""
import json
from pathlib import Path

LEDGER = Path(__file__).resolve().parents[1] / "bounties" / "ledger.json"


def directory():
    try:
        if LEDGER.stat().st_size > 4_000_000:
            raise ValueError("oversized ledger")
        data = json.loads(LEDGER.read_bytes())
        if data["schema"] != "crust-bounty-ledger/v1":
            raise ValueError("unknown schema")
        slots = data["slots"]
        if not isinstance(slots, list) or len(slots) > 2000:
            raise ValueError("invalid slots")
        seen = set()
        people = {}
        counts = {}
        findings = []
        for slot in slots:
            sid, status = slot["slot_id"], slot["status"]
            if not isinstance(sid, str) or sid in seen or not sid:
                raise ValueError("duplicate or invalid slot")
            seen.add(sid)
            counts[status] = counts.get(status, 0) + 1
            if status == "accepted" and not slot.get("stage", "").startswith("accepted"):
                findings.append({"slot_id": sid, "kind": "accepted_stage_conflict"})
            if status == "active" and slot.get("stage") == "activation_requested":
                findings.append({"slot_id": sid, "kind": "conditional_activation"})
            if slot.get("claim_require_star_and_fork"):
                findings.append({"slot_id": sid, "kind": "claim_policy_review"})
            name = slot.get("contributor")
            if name and status in ("accepted", "active"):
                person = people.setdefault(name, {"github": name, "accepted": 0, "active": 0, "appointment": "not_asserted"})
                person[status] += 1
        return {"schema": "crust/fellowship-directory/v1", "status": "snapshot",
                "counts": counts, "contributors": [people[k] for k in sorted(people)],
                "findings": sorted(findings, key=lambda x: (x["slot_id"], x["kind"])),
                "proof_replayed": False, "payment_verified": False}
    except (OSError, KeyError, TypeError, ValueError, AttributeError):
        return {"status": "unavailable"}
