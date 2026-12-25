#!/usr/bin/env python3
"""Exhaustive state-space check for ShrincsSignerCopies.lean (PQ-01, #339).

Independent of the Lean proof: this mirrors the same transition rules in
Python, explores every reachable state for a small budget (cap = 3), and
asserts the safety invariants in each one. It also searches each of the
four broken-signer variants for a counter-reuse trace.

This is a finite check for cap = 3 only. The general claim (any cap, any
event sequence) is the Lean proof, not this script.

Run: python3 docs/shrincs-signer-copies-check.py
"""
from collections import deque

CAP = 3
# Phase encoding: ("idle",) ("reserved", i) ("armed", i) ("uncertain",)
IDLE = ("idle",)
UNCERTAIN = ("uncertain",)


def step(state, event, variant="good"):
    saved, phases, emitted, stateless = state
    phases = list(phases)
    kind, c = event[0], event[1]
    phase = phases[c]
    if kind == "reserve":
        if phase == IDLE and saved < CAP:
            phases[c] = ("reserved", saved)
    elif kind == "save":
        if phase[0] == "reserved":
            i = phase[1]
            if variant == "volatile_save":
                phases[c] = ("armed", i)
            elif variant == "save_without_cas" or i == saved:
                phases[c] = ("armed", i)
                saved = i + 1
            else:
                phases[c] = UNCERTAIN
    elif kind == "sign":
        if phase[0] == "armed" or (variant == "sign_before_save" and phase[0] == "reserved"):
            emitted = (phase[1],) + emitted
            phases[c] = IDLE
    elif kind == "crash":
        if phase[0] in ("reserved", "armed"):
            phases[c] = IDLE
    elif kind == "restore":
        if variant == "trusting_restore":
            phases[c] = IDLE
            saved = event[2]
        else:
            phases[c] = UNCERTAIN
    elif kind == "lose":
        phases[c] = UNCERTAIN
    elif kind == "stateless":
        if phase == UNCERTAIN:
            stateless = min(stateless + 1, 2)
    return (saved, tuple(phases), emitted, stateless)


def events():
    for c in (0, 1):
        for kind in ("reserve", "save", "sign", "crash", "lose", "stateless"):
            yield (kind, c)
        for k in (0, 1, 3):
            yield ("restore", c, k)


def check_invariants(state):
    saved, phases, emitted, _ = state
    assert len(set(emitted)) == len(emitted), f"reuse: {state}"
    assert all(e < saved and e < CAP for e in emitted), f"budget: {state}"
    armed = [p[1] for p in phases if p[0] == "armed"]
    for i in armed:
        assert i < saved and i < CAP and i not in emitted, f"armed: {state}"
    assert len(set(armed)) == len(armed), f"both armed same: {state}"
    for p in phases:
        if p[0] == "reserved":
            assert p[1] <= saved and p[1] < CAP, f"reserved: {state}"
    assert saved <= CAP, f"saved over cap: {state}"


def explore(variant="good", stop_on_reuse=False):
    start = (0, (IDLE, IDLE), (), 0)
    seen = {start}
    parent = {start: None}
    queue = deque([start])
    transitions = 0
    while queue:
        state = queue.popleft()
        if variant == "good":
            check_invariants(state)
        for event in events():
            nxt = step(state, event, variant)
            transitions += 1
            if stop_on_reuse and len(set(nxt[2])) != len(nxt[2]):
                trace = [event]
                cur = state
                while parent[cur] is not None:
                    cur, ev = parent[cur]
                    trace.append(ev)
                return len(seen), transitions, list(reversed(trace)), nxt[2]
            if nxt not in seen:
                seen.add(nxt)
                parent[nxt] = (state, event)
                queue.append(nxt)
    return len(seen), transitions, None, None


def fmt(event):
    name = {0: "A", 1: "B"}[event[1]]
    if event[0] == "restore":
        return f"restore{name}({event[2]})"
    return f"{event[0]}{name}"


def main():
    states, transitions, _, _ = explore("good")
    print(f"good model, cap={CAP}: {states} reachable states, "
          f"{transitions} transitions checked, all invariants hold, no reuse")
    for variant in ("sign_before_save", "trusting_restore",
                    "save_without_cas", "volatile_save"):
        _, _, trace, emitted = explore(variant, stop_on_reuse=True)
        assert trace is not None, f"{variant}: no reuse found (unexpected)"
        print(f"broken {variant}: reuse caught, emitted={list(emitted)}, "
              f"shortest trace: {' -> '.join(fmt(e) for e in trace)}")
    print("OK")


if __name__ == "__main__":
    main()
