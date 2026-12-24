import LeanSVM.Compiler.Proofs

/-!
# Crust Core: the verified intermediate language

Crust source elaborates to `Core.Program`. Core is the language the compiler theorem is about:
it has its own semantics (`Program.run`), stated directly over the serialized Solana input
region, and nothing in this file mentions the compiler.

* Every value is a `u64`. Arithmetic is **checked**: overflow, underflow and division by zero
  abort the instruction with `errArith`. Nothing wraps.
* Account memory is a grid of 8-byte **cells** `(account, word)`. Word `w` of account `a` is the
  little-endian `u64` at `base a + 8 * w`: words 1-4 are the key, 5-8 the owner, 9 the lamports,
  10 the data length, and 11 onwards the account data.
* The pseudo-account after the last real one is the instruction-data region. Its word 0 is the
  length, word 1 the discriminator, then the arguments, then the four program-id words.
* Duplicate accounts are rejected by the entry walk, so two account names never alias.
-/

namespace CrustSVM.Core

open LeanSVM.SBPF (MemSize)
open LeanSVM.Compiler.Proofs (loadBytes)

/-- Checked arithmetic. -/
inductive ArithOp where
  | add | sub | mul | div | mod
  deriving Repr, BEq, DecidableEq, Inhabited

/-- Unsigned comparisons. -/
inductive RelOp where
  | eq | ne | lt | le | gt | ge
  deriving Repr, BEq, DecidableEq, Inhabited

/-- Core expressions. Booleans are `0` / nonzero; `and`, `or` and `ite` are short-circuiting. -/
inductive Expr where
  | lit   (v : UInt64)
  | var   (x : Nat)
  | cell  (acc word : Nat)
  /-- Header byte `k < 8` of an account: 1 = is_signer, 2 = is_writable, 3 = executable. -/
  | flag  (acc k : Nat)
  | arith (op : ArithOp) (a b : Expr)
  | rel   (op : RelOp) (a b : Expr)
  | not   (a : Expr)
  | and   (a b : Expr)
  | or    (a b : Expr)
  | ite   (c a b : Expr)
  deriving Repr, BEq, Inhabited

/-- Core statements. -/
inductive Stmt where
  | set     (x : Nat) (e : Expr)
  | store   (acc word : Nat) (e : Expr)
  | require (e : Expr) (code : UInt64)
  | ite     (c : Expr) (t e : List Stmt)
  deriving Repr, Inhabited

/-- One instruction of a program. -/
structure Handler where
  name  : String
  /-- First eight bytes of instruction data, little-endian. -/
  disc  : UInt64
  nAccs : Nat
  nArgs : Nat
  nVars : Nat
  body  : List Stmt
  deriving Repr, Inhabited

structure Program where
  name     : String
  handlers : List Handler
  deriving Repr, Inhabited

/-! ## Constants of the Solana input ABI -/

/-- `ProgramError` codes raised by the entry walk and by checked arithmetic. -/
def errArith    : UInt64 := 0x1800000000
def errKeys     : UInt64 := 0xb00000000
def errDup      : UInt64 := 0xc00000000
def errData     : UInt64 := 0x400000000
def errIx       : UInt64 := 0x300000000

/-- Bytes per account excluding its (rounded) data: header 88, realloc padding 10240, rent epoch 8. -/
def stride : Nat := 10336
/-- Cells that are inside `stride`. -/
def maxWords : Nat := 1292
/-- Runtime limit on account data (10 MiB). -/
def maxDataLen : UInt64 := 10485760
/-- Most accounts an instruction can declare. -/
def maxAccounts : Nat := 16

/-! ## Expression and statement semantics -/

/-- Local variables, account cells, and the read-only header flags. -/
structure State where
  vars  : Nat → UInt64
  cells : Nat → Nat → UInt64
  flags : Nat → Nat → UInt64

def State.setVar (st : State) (x : Nat) (v : UInt64) : State :=
  { st with vars := fun y => if y = x then v else st.vars y }

def State.setCell (st : State) (a w : Nat) (v : UInt64) : State :=
  { st with cells := fun a' w' => if a' = a ∧ w' = w then v else st.cells a' w' }

def ArithOp.eval : ArithOp → UInt64 → UInt64 → Except UInt64 UInt64
  | .add, a, b => if a.toNat + b.toNat < 2 ^ 64 then .ok (a + b) else .error errArith
  | .sub, a, b => if b.toNat ≤ a.toNat then .ok (a - b) else .error errArith
  | .mul, a, b => if a.toNat * b.toNat < 2 ^ 64 then .ok (a * b) else .error errArith
  | .div, a, b => if b = 0 then .error errArith else .ok (a / b)
  | .mod, a, b => if b = 0 then .error errArith else .ok (a % b)

def RelOp.holds : RelOp → UInt64 → UInt64 → Bool
  | .eq, a, b => a == b
  | .ne, a, b => a != b
  | .lt, a, b => a < b
  | .le, a, b => a ≤ b
  | .gt, a, b => b < a
  | .ge, a, b => b ≤ a

def ofBool (b : Bool) : UInt64 := if b then 1 else 0

def Expr.eval (st : State) : Expr → Except UInt64 UInt64
  | .lit v => .ok v
  | .var x => .ok (st.vars x)
  | .cell a w => .ok (st.cells a w)
  | .flag a k => .ok (st.flags a k)
  | .arith op a b =>
    match a.eval st with
    | .error c => .error c
    | .ok x => match b.eval st with
      | .error c => .error c
      | .ok y => op.eval x y
  | .rel op a b =>
    match a.eval st with
    | .error c => .error c
    | .ok x => match b.eval st with
      | .error c => .error c
      | .ok y => .ok (ofBool (op.holds x y))
  | .not a =>
    match a.eval st with
    | .error c => .error c
    | .ok x => .ok (ofBool (x == 0))
  | .and a b =>
    match a.eval st with
    | .error c => .error c
    | .ok x => if x = 0 then .ok 0 else b.eval st
  | .or a b =>
    match a.eval st with
    | .error c => .error c
    | .ok x => if x = 0 then b.eval st else .ok 1
  | .ite c a b =>
    match c.eval st with
    | .error c => .error c
    | .ok x => if x = 0 then b.eval st else a.eval st

mutual
def Stmt.exec (st : State) : Stmt → Except UInt64 State
  | .set x e =>
    match e.eval st with
    | .error c => .error c
    | .ok v => .ok (st.setVar x v)
  | .store a w e =>
    match e.eval st with
    | .error c => .error c
    | .ok v => .ok (st.setCell a w v)
  | .require e code =>
    match e.eval st with
    | .error c => .error c
    | .ok v => if v = 0 then .error code else .ok st
  | .ite c t e =>
    match c.eval st with
    | .error c => .error c
    | .ok v => if v = 0 then execList st e else execList st t

def execList (st : State) : List Stmt → Except UInt64 State
  | [] => .ok st
  | s :: rest =>
    match s.exec st with
    | .error c => .error c
    | .ok st' => execList st' rest
end

/-! ## Entry semantics: walking the serialized accounts and dispatching -/

abbrev Mem := UInt64 → UInt8

/-- Address of byte `k` past `b`. -/
def addr (b : UInt64) (k : Nat) : UInt64 := b + UInt64.ofNat k

def load64 (m : Mem) (a : UInt64) : UInt64 := loadBytes m a .b8
def load8 (m : Mem) (a : UInt64) : UInt64 := loadBytes m a .b1

/-- Serialized size of an account with `len` data bytes, rounded up to 8. -/
def accSize (len : UInt64) : UInt64 := (len + 10343) - (len + 10343) % 8

/-- Visit account slot `i` of `n` at cursor `cur`; slots past `n` are empty. -/
def walkStep (m : Mem) (n : UInt64) (i : Nat) (cur : UInt64) : Except UInt64 UInt64 :=
  if UInt64.ofNat i < n then
    if load8 m (addr cur 0) = 255 then
      if load64 m (addr cur 80) ≤ maxDataLen then
        .ok (cur + accSize (load64 m (addr cur 80)))
      else .error errData
    else .error errDup
  else .ok cur

/-- Base address of every account slot, then of the instruction data. -/
def walk (m : Mem) (n : UInt64) : Nat → Nat → UInt64 → (Nat → UInt64) → Except UInt64 (Nat → UInt64)
  | 0, i, cur, bs => .ok (fun j => if j = i then cur else bs j)
  | k + 1, i, cur, bs =>
    match walkStep m n i cur with
    | .error c => .error c
    | .ok cur' => walk m n k (i + 1) cur' (fun j => if j = i then cur else bs j)

/-- The state an instruction starts in: zeroed locals, cells and flags read from memory. -/
def State.ofMem (m : Mem) (bases : Nat → UInt64) : State where
  vars _ := 0
  cells a w := load64 m (addr (bases a) (8 * w))
  flags a k := load8 m (addr (bases a) k)

/-- A successful run: which handler ran, where its accounts were, and the state before and after. -/
structure Success where
  handler : Handler
  bases   : Nat → UInt64
  pre     : State
  post    : State

def Program.slots (p : Program) : Nat := p.handlers.foldl (fun k h => max k h.nAccs) 0

/-- Expected instruction-data length. -/
def Handler.ixLen (h : Handler) : UInt64 := UInt64.ofNat (8 + 8 * h.nArgs)

def Handler.run (h : Handler) (m : Mem) (n ix : UInt64) (bases : Nat → UInt64) :
    Except UInt64 Success :=
  if n = UInt64.ofNat h.nAccs then
    if load64 m (addr ix 0) = h.ixLen then
      match execList (State.ofMem m bases) h.body with
      | .error c => .error c
      | .ok post => .ok ⟨h, bases, State.ofMem m bases, post⟩
    else .error errIx
  else .error errKeys

/-- Dispatch on the instruction discriminator. -/
def dispatch (hs : List Handler) (m : Mem) (n ix : UInt64) (bases : Nat → UInt64) :
    Except UInt64 Success :=
  match hs with
  | [] => .error errIx
  | h :: rest =>
    if load64 m (addr ix 8) = h.disc then h.run m n ix bases else dispatch rest m n ix bases

/-- **Source semantics of a whole program** on input memory `m` at `ptr`. -/
def Program.run (p : Program) (m : Mem) (ptr : UInt64) : Except UInt64 Success :=
  let n := load64 m (addr ptr 0)
  if n ≤ UInt64.ofNat p.slots then
    match walk m n p.slots 0 (addr ptr 8) (fun _ => 0) with
    | .error c => .error c
    | .ok bases => dispatch p.handlers m n (bases p.slots) bases
  else .error errKeys

/-! ## Static well-formedness, checked on every build -/

/-- Cells and flags an expression may read; `n` real accounts plus the instruction-data region. -/
def Expr.wf (n nv : Nat) : Expr → Bool
  | .lit _ => true
  | .var x => x < nv
  | .cell a w => a ≤ n && w < maxWords
  | .flag a k => a < n && k < 8
  | .arith _ a b | .rel _ a b | .and a b | .or a b => a.wf n nv && b.wf n nv
  | .not a => a.wf n nv
  | .ite c a b => c.wf n nv && a.wf n nv && b.wf n nv

mutual
/-- Stores only hit real accounts, never the header word. Error codes are never `0`. -/
def Stmt.wf (n nv : Nat) : Stmt → Bool
  | .set x e => x < nv && e.wf n nv
  | .store a w e => a < n && 0 < w && w < maxWords && e.wf n nv
  | .require e code => e.wf n nv && code != 0
  | .ite c t e => c.wf n nv && wfList n nv t && wfList n nv e

def wfList (n nv : Nat) : List Stmt → Bool
  | [] => true
  | s :: rest => s.wf n nv && wfList n nv rest
end

def Handler.wf (h : Handler) : Bool :=
  h.nAccs ≤ maxAccounts && h.nArgs ≤ 64 && wfList h.nAccs h.nVars h.body

def Program.wf (p : Program) : Bool :=
  p.slots ≤ maxAccounts && p.handlers.all Handler.wf

end CrustSVM.Core
