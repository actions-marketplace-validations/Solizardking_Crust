#!/usr/bin/env python3
"""Independent integer reference for BUILD-03 task status machine.
Imports no Crust code. Written from the documented transition table.
States: 0 draft, 1 open, 2 in_progress, 3 in_review, 4 done, 5 cancelled.
"""
import json, pathlib, sys

ALLOWED = {
    ("publish", 0): 1,
    ("start", 1): 2,
    ("submit", 2): 3,
    ("approve", 3): 4,
    ("request_changes", 3): 2,
    ("cancel", 0): 5, ("cancel", 1): 5, ("cancel", 2): 5, ("cancel", 3): 5,
}
ACTIONS = ["publish", "start", "submit", "approve", "request_changes", "cancel"]

def transition(state, action):
    """Return (accepted, new_state). Refusal leaves state unchanged."""
    if state not in range(6) or action not in ACTIONS:
        return (False, state)
    nxt = ALLOWED.get((action, state))
    return (True, nxt) if nxt is not None else (False, state)

def create_task(task_count):
    return (True, task_count + 1) if task_count < 16 else (False, task_count)

def sweep():
    rows = []
    for state in list(range(6)) + [6, 999]:
        for action in ACTIONS + ["unknown_action"]:
            ok, nxt = transition(state, action)
            rows.append({"state": state, "action": action, "accepted": ok, "new_state": nxt})
    for count in [0, 1, 15, 16, 17]:
        ok, nxt = create_task(count)
        rows.append({"create_task_count": count, "accepted": ok, "new_count": nxt})
    # Named sequences
    seqs = {
        "happy_path": ["publish", "start", "submit", "approve"],
        "changes_loop": ["publish", "start", "submit", "request_changes", "submit", "approve"],
        "cancel_from_draft": ["cancel"],
        "terminal_done_refuses": ["publish", "start", "submit", "approve", "cancel", "publish"],
        "skip_review_refused": ["publish", "approve"],
    }
    for name, actions in seqs.items():
        state, log = 0, []
        for a in actions:
            ok, state = transition(state, a)
            log.append({"action": a, "accepted": ok, "state": state})
        rows.append({"sequence": name, "log": log, "final_state": state})
    return rows

if __name__ == "__main__":
    expected = json.loads((pathlib.Path(__file__).parent / "expected.json").read_text())
    got = sweep()
    if got != expected:
        print("MISMATCH"); sys.exit(1)
    accepted = sum(1 for r in got if r.get("accepted"))
    print(f"reference sweep: {len(got)} rows, {accepted} accepted, all match expected.json")
