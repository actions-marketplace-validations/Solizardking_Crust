"""Chain execution models for the Crust toolchain.

One Crust spec language, five chain targets. Each chain module carries:

- ``MODEL_LEAN``: a self-contained Lean 4 model of the chain's
  execution semantics (state, one transition, guard lemmas). The model
  is deliberately small and its abstractions are listed in
  ``ABSTRACTS``; a kernel check over the model is a statement about
  the MODEL, never about deployed bytecode.
- a Python mirror of the same transition (``step``/``spend``), used
  for differential spot-checks against the Lean model's worked
  examples. Mirror agreement is reported as agreement, never as proof.
- ``SIMP_DEFS``: the model definitions the prover's automation ladder
  may unfold.

Fidelity of everything produced from these models is ``model-level``.
"""
from . import bitcoin, cardano, ethereum, solana, zcash

CHAINS = {
    "solana": solana,
    "bitcoin": bitcoin,
    "ethereum": ethereum,
    "zcash": zcash,
    "cardano": cardano,
}

FIDELITY_MODEL = "model-level"


def get_chain(name):
    try:
        return CHAINS[name]
    except KeyError:
        raise KeyError(
            f"unknown chain {name!r} (expected one of {sorted(CHAINS)})") from None
