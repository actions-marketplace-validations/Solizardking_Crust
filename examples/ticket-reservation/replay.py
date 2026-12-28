"""Replay the named cases against the integer reference in reference/.

Usage:
    python3 replay.py --pin    write expected_results.json from this run
    python3 replay.py --check  replay and compare with the pinned file

What --check actually compares: the Python structures the reference produces
against the parsed contents of expected_results.json. It is a value comparison
of parsed JSON, not a byte-for-byte comparison of serialized output, and no
compiled artifact is involved: the ELF, the proof receipt and the IDL are never
opened here. The pinned file was produced by this same reference in --pin mode,
so the check detects drift and non-determinism; it does not establish that the
numbers are correct. Independent confirmation comes from a separately written
implementation and from the small cases being readable by hand.

Every accepted step must keep the stated rules true, and every refused step
must leave the recorded state exactly as it was.
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "reference"))

import ticket_ref  # noqa: E402


def run_case(case):
    inv = ticket_ref.Event(case["owner"], case["capacity"])
    rows = []
    for index, step in enumerate(case["steps"]):
        before = (inv.capacity, inv.held, inv.confirmed)
        code = ticket_ref.apply_step(inv, step)
        after = (inv.capacity, inv.held, inv.confirmed)
        if code is not None and before != after:
            raise SystemExit("refusal changed state in %s step %d" % (case["name"], index))
        invariants = inv.invariants()
        if not all(invariants.values()):
            raise SystemExit("invariant broken in %s step %d: %r" % (case["name"], index, invariants))
        rows.append({
            "step": index,
            "op": step["op"],
            "status": "refused" if code else "accepted",
            "refusal": code,
            "capacity": inv.capacity,
            "held": inv.held,
            "confirmed": inv.confirmed,
        })
    return {"name": case["name"], "rows": rows}


def sweep():
    """Bounded exhaustive sweep: every 3-step sequence over a small alphabet."""
    ops = [
        {"op": "hold", "count": 2},
        {"op": "release_hold", "count": 1},
        {"op": "confirm", "count": 2},
        {"op": "cancel", "count": 1},
        {"op": "resize", "signer": "alice", "new_capacity": 3},
    ]
    sequences = steps = accepted = refused = 0
    for a in ops:
        for b in ops:
            for c in ops:
                sequences += 1
                inv = ticket_ref.Event("alice", 5)
                for step in (a, b, c):
                    before = (inv.capacity, inv.held, inv.confirmed)
                    code = ticket_ref.apply_step(inv, step)
                    after = (inv.capacity, inv.held, inv.confirmed)
                    steps += 1
                    if code is None:
                        accepted += 1
                    else:
                        refused += 1
                        if before != after:
                            raise SystemExit("refusal changed state: %r" % (step,))
                    if not all(inv.invariants().values()):
                        raise SystemExit("invariant broken by %r after %r" % (step, (a, b, c)))
    return {"sequences": sequences, "steps": steps, "accepted": accepted, "refused": refused}


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "--check"
    cases = json.loads((HERE / "cases.json").read_text())["cases"]
    doc = {
        "schema": "ticket-reservation-expected/v1",
        "about": "Expected results for the fictional ticket reservation ledger, produced by the independent integer reference in reference/ticket_ref.py. No Crust import.",
        "cases": [run_case(c) for c in cases],
        "sweep": sweep(),
    }
    target = HERE / "expected_results.json"
    if mode == "--pin":
        target.write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n")
        print("pinned", target)
        print("sweep:", doc["sweep"])
        return
    pinned = json.loads(target.read_text())
    if pinned != doc:
        print("MISMATCH against", target)
        raise SystemExit(1)
    print("all %d cases and the %d-sequence sweep match the pinned results"
          % (len(doc["cases"]), doc["sweep"]["sequences"]))
    print("sweep:", doc["sweep"])


if __name__ == "__main__":
    main()
