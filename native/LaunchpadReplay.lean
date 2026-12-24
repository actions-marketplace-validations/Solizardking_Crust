-- SPDX-License-Identifier: Apache-2.0
-- Offline numeric protocol for native.launchpad_check. No account material.
import native.Launchpad

open Crust.Launchpad

private def encode (s : State) : List Nat :=
  [s.sol,s.coins,s.target,s.cf,s.pf,s.stage,s.held,s.balance,s.seller,
   s.feeWallet,s.treasury,s.vault,s.poolVault,s.poolBalance,s.crank,s.poolSol,s.poolCoins]

private def dispatch (row : List Nat) : Option (List Nat) := do
  guard (row.all fun x => x ≤ top)
  match row with
  | [0,x,y,d] => return [← muldiv x y d]
  | [1,r,c,n] => return [← buyQuote r c n]
  | [2,r,c,a] => return [← sellQuote r c a]
  | [3,r,c] => return [← poolTokens r c]
  | [4,r,c] => return [if ← canGraduate r c then 1 else 0]
  | [5,n] => return [fee n,creator n]
  | [op,x,y,a,m,r,c,t,f,g,p,h,b,w,u,v,i,j,l,k,d,e] =>
    let s : State := ⟨r,c,t,f,g,p,h,b,w,u,v,i,j,l,k,d,e⟩
    let keys : Keys := ⟨x == 1, y == 1⟩
    let z ← match op with
      | 6 => buy s keys a m
      | 7 => sell s keys a m
      | 8 => claimFees s keys
      | 9 => graduate s keys
      | 10 => step s (.buy keys a m)
      | _ => none
    return encode z
  | _ => none

def main : IO Unit := do
  let input ← IO.getStdin
  repeat
    let line ← input.getLine
    if line.isEmpty then break
    let some row := (line.trimAscii.toString.splitOn " ").mapM String.toNat?
      | throw (IO.userError "invalid numeric fixture")
    match dispatch row with
    | none => IO.println "trap"
    | some out => IO.println (String.intercalate " " (out.map toString))
