"""Cardano execution model: an extended-UTXO (eUTXO) spend transition
with a validity interval, validator scripts and exact value conservation
(inputs = outputs + fee).

Abstracts away: Plutus script evaluation (each spent input's validator
over its datum, redeemer and script context is reduced to one predicate
result), multi-asset values, collateral, reference inputs, minting,
signatures and execution budgets.
"""

NAME = "cardano"
DISPLAY = "Cardano"
NAMESPACE = "Crust.Cardano"
ABSTRACTS = ("Plutus validators are abstracted to a boolean predicate "
             "result over datum, redeemer and context; multi-asset "
             "values, collateral, reference inputs, minting, signatures "
             "and execution budgets are not modeled")

MODEL_LEAN = r"""namespace Crust.Cardano

/-- An extended UTXO reduced to an id, a value in lovelace and a datum
    hash. The validator script is abstracted to the `validatorsOk`
    predicate result over every spent input's datum and redeemer. -/
structure Utxo where
  id : Nat
  value : Nat
  datum : Nat
deriving DecidableEq, Repr

def present (utxos : List Utxo) (id : Nat) : Bool :=
  utxos.any (fun u => u.id == id)

def valueOf (utxos : List Utxo) (id : Nat) : Nat :=
  match utxos.find? (fun u => u.id == id) with
  | some u => u.value
  | none => 0

def removeId (utxos : List Utxo) (id : Nat) : List Utxo :=
  utxos.filter (fun u => !(u.id == id))

/-- Input IDs are unique: a UTXO cannot be spent twice in one transition. -/
def uniqueIds (inputs : List Nat) : Bool :=
  match inputs with
  | [] => true
  | x :: rest => !(rest.contains x) && uniqueIds rest

/-- The validity interval [lo, hi) contains the current slot. -/
def inWindow (lo hi slot : Nat) : Bool :=
  Nat.ble lo slot && Nat.blt slot hi

/-- One spend transition: consume `inputs`, create `outputs`, pay `fee`.
    Fails unless the slot is inside the validity interval, every spent
    validator accepted, every input ID is unique and present, and input
    value exactly covers outputs plus fee (no creation, no loss). -/
def spend (utxos : List Utxo) (inputs : List Nat) (outputs : List Utxo)
    (fee : Nat) (validatorsOk : Bool) (lo hi slot : Nat) : Option (List Utxo) :=
  if inWindow lo hi slot = true then
    if validatorsOk = true then
      if uniqueIds inputs = true then
        if inputs.all (present utxos) then
          if (inputs.map (valueOf utxos)).sum = (outputs.map Utxo.value).sum + fee then
            some (inputs.foldl removeId utxos ++ outputs)
          else none
        else none
      else none
    else none
  else none

theorem spend_none_of_validator_false (utxos : List Utxo) (inputs : List Nat)
    (outputs : List Utxo) (fee lo hi slot : Nat) :
    spend utxos inputs outputs fee false lo hi slot = none := by
  simp [spend]

theorem spend_none_outside_window (utxos : List Utxo) (inputs : List Nat)
    (outputs : List Utxo) (fee : Nat) (ok : Bool) (lo hi slot : Nat)
    (h : inWindow lo hi slot = false) :
    spend utxos inputs outputs fee ok lo hi slot = none := by
  simp [spend, h]

theorem spend_none_of_missing_input (utxos : List Utxo) (inputs : List Nat)
    (outputs : List Utxo) (fee : Nat) (ok : Bool) (lo hi slot : Nat)
    (h : inputs.all (present utxos) = false) :
    spend utxos inputs outputs fee ok lo hi slot = none := by
  simp [spend, h]

theorem spend_none_of_duplicate_input (utxos : List Utxo) (inputs : List Nat)
    (outputs : List Utxo) (fee : Nat) (ok : Bool) (lo hi slot : Nat)
    (h : uniqueIds inputs = false) :
    spend utxos inputs outputs fee ok lo hi slot = none := by
  simp [spend, h]

end Crust.Cardano
"""

SIMP_DEFS = ["spend", "present", "valueOf", "removeId", "inWindow", "uniqueIds"]


def spend(utxos, inputs, outputs, fee, validators_ok, lo, hi, slot):
    """Python mirror of the Lean `spend`. utxos/outputs: lists of
    (id, value, datum); inputs: list of ids. Returns the new UTXO list
    or None."""
    utxos = [tuple(u) for u in utxos]
    outputs = [tuple(o) for o in outputs]
    if not (lo <= slot < hi):
        return None
    if validators_ok is not True:
        return None
    by_id = {}
    for uid, value, _ in utxos:
        by_id.setdefault(uid, value)
    if len(inputs) != len(set(inputs)):
        return None
    if any(i not in by_id for i in inputs):
        return None
    if sum(by_id[i] for i in inputs) != sum(o[1] for o in outputs) + fee:
        return None
    remaining = list(utxos)
    for i in inputs:
        remaining = [u for u in remaining if u[0] != i]
    return remaining + outputs
