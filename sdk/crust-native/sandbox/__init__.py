"""Crust SDK sandbox: arbitrary-source evaluation under in-process limits.

Research preview. See sandbox-next.md in the parent directory for what
works, the limits model, the error taxonomy, the receipt format, and the
claim ceiling (in-process limits only; NOT production sandbox security,
NOT Python-compatible, no generalized speedup claim).
"""
from .errors import CODES, KINDS, SandboxError
from .sdk import (DEFAULT_FUEL, DEFAULT_MAX_DEPTH, DEFAULT_MEMORY, Result,
                  run)

__all__ = ["run", "Result", "SandboxError", "CODES", "KINDS",
           "DEFAULT_FUEL", "DEFAULT_MEMORY", "DEFAULT_MAX_DEPTH"]
