"""Deterministic error taxonomy for the Crust SDK sandbox.

Ported unchanged from the standalone Crust Sandbox prototype
(sandbox/errors.py, milestones 1-2; differential-verified against the
reference interpreter). Codes CSB-E001..CSB-E014 are shared with that
prototype and are never reused or renumbered.


Every failure the evaluator can produce is a SandboxError carrying one of a
small closed set of kinds, each with a stable code. The same program, inputs
and limits always produce the same kind and code. Host Python exceptions are
never allowed to leak out of a run: anything unexpected is converted to a
SandboxError at the evaluator boundary.
"""

# Kind -> stable code. Codes never change once published; new kinds get new
# codes, existing codes are never reused.
CODES = {
    "FuelExhausted": "CSB-E001",
    "DepthLimit": "CSB-E002",
    "MemoryLimit": "CSB-E003",
    "TypeMismatch": "CSB-E004",
    "ArithmeticOverflow": "CSB-E005",
    "ArithmeticUnderflow": "CSB-E006",
    "DivByZero": "CSB-E007",
    "UnboundName": "CSB-E008",
    "UnsupportedConstruct": "CSB-E009",
    "MalformedIR": "CSB-E010",
    "Trap": "CSB-E011",
    "AssertionFailed": "CSB-E012",
    "NonExhaustiveMatch": "CSB-E013",
    "CompileError": "CSB-E014",
}

KINDS = tuple(CODES.keys())


class SandboxError(Exception):
    """A deterministic sandbox failure.

    Attributes:
        kind: one of the keys of CODES.
        code: the stable code for the kind.
        message: human-readable detail (deterministic for a given run).
    """

    def __init__(self, kind, message=""):
        if kind not in CODES:
            raise ValueError(f"unknown sandbox error kind: {kind!r}")
        super().__init__(message or kind)
        self.kind = kind
        self.code = CODES[kind]
        self.message = message or kind

    def __repr__(self):
        return f"SandboxError({self.kind!r}, code={self.code!r}, message={self.message!r})"

    def to_outcome(self):
        """The receipt outcome fragment for this error."""
        return {"status": "error", "kind": self.kind, "code": self.code}
