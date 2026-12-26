"""Optional compiler phase timing. Disabled unless a collector is installed.

When ``HOOK`` is ``None``, each call site is one global load and a branch.
Compiled bytes do not depend on the collector.
"""
from __future__ import annotations

import time

HOOK = None  # callable(name: str, seconds: float) | None


def set_hook(hook):
    """Install ``hook(name, seconds)`` and return the previous collector."""
    global HOOK
    previous = HOOK
    HOOK = hook
    return previous


class Totals:
    """Accumulate inclusive wall time and call counts by phase name."""

    def __init__(self):
        self.seconds = {}
        self.calls = {}

    def __call__(self, name, seconds):
        self.seconds[name] = self.seconds.get(name, 0.0) + seconds
        self.calls[name] = self.calls.get(name, 0) + 1

    def as_ms(self):
        return {
            name: {"calls": self.calls[name], "total_ms": round(self.seconds[name] * (10 ** 3), 4)}
            for name in sorted(self.seconds)
        }


def start():
    """Return a timestamp when a collector is installed, else ``None``."""
    return time.perf_counter() if HOOK is not None else None


def stop(name, started):
    """Record elapsed time for ``name`` when ``started`` is a timestamp."""
    hook = HOOK
    if started is not None and hook is not None:
        hook(name, time.perf_counter() - started)
