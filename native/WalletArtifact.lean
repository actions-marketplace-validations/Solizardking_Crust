import WalletArithmetic

/- Scoped artifact theorem for Wallet's eight cap instructions (PC 803-810).
   Assumes the full ELF is hash-pinned by check_wallet_artifact.sh,
   and pre-state r3 = max(floor, raised), r4 = bps with bps <= 10000.
   Not a theorem about the loader, dispatch, guard path or output writes. -/
namespace Crust.WalletArtifact
open Crust.WalletArithmetic

inductive Ins where
  | movImm (dst v : Nat)
  | mov (dst src : Nat)
  | mul (dst src : Nat)
  | div (dst src : Nat)
  | mod (dst src : Nat)
  | add (dst src : Nat)
  deriving DecidableEq

def decode (xs : List UInt8) : Option Ins :=
  match xs with
  | [183, 6, 0, 0, 16, 39, 0, 0] => some (.movImm 6 10000)
  | [191, 48, 0, 0, 0, 0, 0, 0] => some (.mov 0 3)
  | [63, 96, 0, 0, 0, 0, 0, 0] => some (.div 0 6)
  | [47, 64, 0, 0, 0, 0, 0, 0] => some (.mul 0 4)
  | [159, 99, 0, 0, 0, 0, 0, 0] => some (.mod 3 6)
  | [47, 67, 0, 0, 0, 0, 0, 0] => some (.mul 3 4)
  | [63, 99, 0, 0, 0, 0, 0, 0] => some (.div 3 6)
  | [15, 48, 0, 0, 0, 0, 0, 0] => some (.add 0 3)
  | _ => none

def bytes : List (List UInt8) := [
  [183, 6, 0, 0, 16, 39, 0, 0], [191, 48, 0, 0, 0, 0, 0, 0],
  [63, 96, 0, 0, 0, 0, 0, 0], [47, 64, 0, 0, 0, 0, 0, 0],
  [159, 99, 0, 0, 0, 0, 0, 0], [47, 67, 0, 0, 0, 0, 0, 0],
  [63, 99, 0, 0, 0, 0, 0, 0], [15, 48, 0, 0, 0, 0, 0, 0]]

def code : List Ins := [.movImm 6 10000, .mov 0 3, .div 0 6, .mul 0 4,
                        .mod 3 6, .mul 3 4, .div 3 6, .add 0 3]

theorem exact_slice : bytes.mapM decode = some code := by decide

def modulus : Nat := 2^64

def put (r : Nat → Nat) (d v : Nat) : Nat → Nat :=
  fun i => if i = d then v else r i

def step (r : Nat → Nat) : Ins → (Nat → Nat)
  | .movImm d v => put r d v
  | .mov d s => put r d (r s)
  | .div d s => put r d (r d / r s)
  | .mod d s => put r d (r d % r s)
  | .mul d s => put r d ((r d * r s) % modulus)
  | .add d s => put r d ((r d + r s) % modulus)

theorem cap_refines (r : Nat → Nat) (hs : r 3 < modulus) (hb : r 4 ≤ denom) :
    (code.foldl step r) 0 = specLimit (r 3) (r 4) := by
  have htotal := splitLimit_bounded (r 3) (r 4) hb
  have hq : r 3 / denom * r 4 < modulus := by
    have h1 : r 3 / denom * r 4 ≤ splitLimit (r 3) (r 4) := Nat.le_add_right _ _
    exact Nat.lt_of_le_of_lt (Nat.le_trans h1 htotal) hs
  have hr : r 3 % denom * r 4 < modulus := by
    have hrem := Nat.mod_lt (r 3) (by decide : 0 < denom)
    have hle : r 3 % denom * r 4 ≤ denom * denom :=
      Nat.mul_le_mul (Nat.le_of_lt hrem) hb
    have hbnd : denom * denom < modulus := by decide
    exact Nat.lt_of_le_of_lt hle hbnd
  have hsplit : splitLimit (r 3) (r 4) < modulus := Nat.lt_of_le_of_lt htotal hs
  have hfold :
      (code.foldl step r) 0 =
        ((r 3 / denom * r 4) % modulus + ((r 3 % denom * r 4) % modulus) / denom) % modulus := by
    rfl
  rw [hfold, Nat.mod_eq_of_lt hq, Nat.mod_eq_of_lt hr]
  change splitLimit (r 3) (r 4) % modulus = _
  rw [Nat.mod_eq_of_lt hsplit, splitLimit_eq_spec]

def main (args : List String) : IO Unit := do
  match args with
  | [path] =>
    let elf ← IO.FS.readBinFile path
    if elf.size != 10184 then throw (IO.userError "not the 10184-byte finance artifact")
    let actual := (List.range 8).map fun i => (List.range 8).map fun j => elf[6544 + i*8 + j]!
    if actual != bytes then throw (IO.userError "Wallet cap opcode slice changed")
    IO.println "Exact Wallet cap slice matched; scoped opcode theorem checked."
  | _ => throw (IO.userError "expected finance ELF path")

#print axioms exact_slice
#print axioms cap_refines
end Crust.WalletArtifact

def main := Crust.WalletArtifact.main
