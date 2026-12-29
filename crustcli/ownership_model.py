"""Executable single-owner transition model mirrored by Correspondence.lean."""
from dataclasses import dataclass, replace


@dataclass(frozen=True)
class State:
    live: bool = True
    readers: int = 0
    writer: bool = False


def next_state(s: State, op: str):
    if op == "shared" and s.live and not s.writer:
        return replace(s, readers=s.readers + 1)
    if op == "exclusive" and s.live and not s.writer and s.readers == 0:
        return replace(s, writer=True)
    if op == "endShared" and s.readers > 0:
        return replace(s, readers=s.readers - 1)
    if op == "endExclusive" and s.writer:
        return replace(s, writer=False)
    if op == "consume" and s.live and s.readers == 0 and not s.writer:
        return replace(s, live=False)
    return None
