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

``MODELS`` holds cross-domain composite models (for example the
Solana-Zcash bridge model routed through Clawd Chain). They are spec
targets for model proofs only: not chain targets, not compiler
backends, and not counted among the five chains.
"""
from . import bitcoin, cardano, ethereum, solana, solana_zcash_bridge, solana_zcash_bridge_v2, zcash

CHAINS = {
    "solana": solana,
    "bitcoin": bitcoin,
    "ethereum": ethereum,
    "zcash": zcash,
    "cardano": cardano,
}

MODELS = {
    "solana_zcash_bridge": solana_zcash_bridge,
    "solana_zcash_bridge_v2": solana_zcash_bridge_v2,
}

FIDELITY_MODEL = "model-level"


def get_chain(name):
    if name in CHAINS:
        return CHAINS[name]
    if name in MODELS:
        return MODELS[name]
    raise KeyError(
        f"unknown chain {name!r} (expected one of {sorted(CHAINS)} "
        f"or model {sorted(MODELS)})")
