"""Prove one compiled script with Lean: its bytes are the ones that `BitcoinPolicy.lean` proves right."""
import hashlib
from pathlib import Path

from .policy import build

THEORY = Path(__file__).with_name("BitcoinPolicy.lean")
THEOREMS = ("compiled", "only_these_spends", "each_way_works", "exactly_these_witnesses")
LIMITS = [
    "The proof is about a Lean model of the Bitcoin opcodes used here. It trusts that the model matches Bitcoin's consensus rules; "
    "tests compare the two.",
    "Signature checking and SHA-256 are not modelled. 'Signed' means that Bitcoin's own check accepts the signature.",
    "Signature scope is not part of the abstract signing relation; this proof does not establish what a signature commits to. "
    "Historical scope research is recorded in PR #394, not in the pinned executable reference theory.",
    "The wait relies on BIP 68, and on the transaction using version 2 or later and a matching nSequence.",
    "It does not cover fees, key storage, wallets, or what a signer agreed to by signing.",
    "A prototype for test networks. It has not been audited: do not use it with real coins.",
]


def _bytes(data):
    return "[" + ", ".join(map(str, data)) + "]"


def lean_source(policy, keys, code):
    names = {k: f"key_{k}" for k in policy.keys}
    ways = ",\n   ".join(f"⟨[{', '.join(names[k] for k in w.keys)}], {w.need}, {w.blocks}⟩" for w in policy.ways)
    defs = "\n".join(f"def {names[k]} : Bytes := {_bytes(bytes.fromhex(keys[k]))}" for k in policy.keys)
    return f"""import BitcoinPolicy
namespace Crust.BitcoinPolicy.Generated

{defs}

/-- The ways to spend: keys, how many must sign, and the wait in blocks. -/
def policy : List Way :=
  [{ways}]

/-- The compiled witness script. -/
def script : Bytes := {_bytes(code)}

theorem compiled : Compiled policy script where
  code := by decide +kernel
  some_way := by decide
  good := by decide +kernel
  keys := by decide +kernel
  size := by decide +kernel
  ops := by decide +kernel

theorem only_these_spends (t : Spend) (age : Nat) (bip68 : Enforced t age) (witness : List Bytes)
    (accepted : acceptsBytes t script witness = true) : ∃ w ∈ policy, w.Met t age :=
  compiled.safe t age bip68 witness accepted

theorem each_way_works (t : Spend) (w : Way) (hw : w ∈ policy) (ripe : w.ripe t = true)
    (signed : Signed t w.need w.keys) : ∃ witness, acceptsBytes t script witness = true :=
  compiled.live t w hw ripe signed

theorem exactly_these_witnesses (t : Spend) (witness : List Bytes) :
    acceptsBytes t script witness = allowed t policy witness :=
  compiled.exact t witness

end Crust.BitcoinPolicy.Generated
"""


def prove(source, keys, network, lean, code=None):
    """Returns (artifact, receipt). `code` replaces the compiled bytes, to check a script from elsewhere."""
    from prover.engine import lean_version
    from prover.lean_audit import audit
    policy, compiled, artifact = build(source, keys, network)
    theory = THEORY.read_text(encoding="utf-8")
    subject = lean_source(policy, artifact["keys"], compiled if code is None else code)
    full = [f"Crust.BitcoinPolicy.Generated.{t}" for t in THEOREMS]
    result = audit(lean, subject, full, 180, [("BitcoinPolicy", theory)])
    receipt = {
        "schema": "crust/bitcoin-policy-proof/v1", "policy": policy.name, "network": network,
        "source_sha256": artifact["source_sha256"], "keys": artifact["keys"],
        "witness_script_sha256": hashlib.sha256(compiled if code is None else code).hexdigest(),
        "address": artifact["address"], "status": "proved" if result.accepted else "not proved",
        "reason": result.reason,
        "theorems": [{"name": n, "axioms": sorted(result.theorems.get(f, {}).get("axioms", []))} for n, f in zip(THEOREMS, full)]
        if result.accepted else [],
        "lean": lean_version(lean), "theory_sha256": hashlib.sha256(theory.encode()).hexdigest(),
        "generated_lean_sha256": hashlib.sha256(subject.encode()).hexdigest(), "limits": LIMITS}
    return artifact, receipt
