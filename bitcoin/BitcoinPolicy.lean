/-!
# Spending policies and the Bitcoin scripts they compile to

A policy is a list of ways to spend. Each way needs some number of signatures from a list of keys, and can
also need the coin to have a certain age in blocks. `compile` turns a policy into a script. The theorems hold
for every policy, every signature check and every witness:

* `exact`: the script accepts exactly the witnesses that `allowed` describes.
* `safe`: if a spend is accepted, then one of the ways to spend was really met.
* `live`: if one of the ways to spend is met, then some witness is accepted.

For one compiled script, `decode` reads the actual bytes and Lean checks that they are `compile` of the policy.

What this trusts: that `run` and `step` treat these opcodes as Bitcoin's consensus rules run them in a version 0
witness script, that `chk` stands for Bitcoin's signature check, and that BIP 68 makes nodes enforce the age
that `nSequence` claims. The tests compare the model with Bitcoin Core.
-/
namespace Crust.BitcoinPolicy

/-- A byte string. Every entry is below 256 in what `decode` gives. -/
abbrev Bytes := List Nat

/-! ## The script machine -/

inductive Op where
  | push (b : Bytes)
  | opIf | opElse | opEndif
  | drop
  | checkSig | checkMultiSig
  | csv
deriving DecidableEq, Repr

/-- What the script can see of the transaction that spends the coin. -/
structure Spend where
  /-- Is this a valid signature by this key for this spend? -/
  chk : Bytes → Bytes → Bool
  version : Nat
  sequence : Nat

/-- Bitcoin's reading of bytes as a condition: false when all are zero, where the last may also be 128 (minus zero). -/
def truthy : Bytes → Bool
  | [] => false
  | [b] => b != 0 && b != 128
  | b :: c :: rest => b != 0 || truthy (c :: rest)

/-- Bitcoin's reading of up to five bytes as a number: little-endian, with a sign bit. Negative numbers give `none`. -/
def number (b : Bytes) : Option Nat :=
  if b.length > 5 then none else go b
where
  go : Bytes → Option Nat
    | [] => some 0
    | [x] => if x < 128 then some x else none
    | x :: y :: rest => (go (y :: rest)).map (x + 256 * ·)

/-- BIP 112: `CHECKSEQUENCEVERIFY` with this operand lets the script go on. -/
def csvOk (t : Spend) (n : Nat) : Bool :=
  if n / 2 ^ 31 % 2 = 1 then true else
    decide (2 ≤ t.version) && decide (t.sequence / 2 ^ 31 % 2 = 0) &&
    decide (t.sequence / 2 ^ 22 % 2 = n / 2 ^ 22 % 2) && decide (n % 65536 ≤ t.sequence % 65536)

/-- `CHECKMULTISIG` goes through the keys once, so signatures must be in the order of the keys. -/
def multi (t : Spend) : List Bytes → List Bytes → Bool
  | [], _ => true
  | _ :: _, [] => false
  | s :: ss, k :: ks => if t.chk s k then multi t ss ks else multi t (s :: ss) ks

def bool (b : Bool) : Bytes := if b then [1] else []

/-- The first `n` items of the stack and the rest, if there are that many. -/
def pop (n : Nat) (s : List Bytes) : Option (List Bytes × List Bytes) :=
  if n ≤ s.length then some (s.take n, s.drop n) else none

/-- One opcode that is not a condition. The top of the stack comes first. `none` ends the spend. -/
def step (t : Spend) : Op → List Bytes → Option (List Bytes)
  | .push b, s => some (b :: s)
  | .drop, _ :: s => some s
  | .checkSig, key :: sig :: s => some (bool (t.chk sig key) :: s)
  | .csv, n :: s => (number n).bind fun v => if csvOk t v then some (n :: s) else none
  | .checkMultiSig, n :: s => (number n).bind fun n => (pop n s).bind fun (keys, s) => match s with
      | [] => none
      | k :: s => (number k).bind fun k => if k > n then none else (pop k s).bind fun (sigs, s) => match s with
          -- one more item is popped, and since BIP 147 it must be empty
          | [] :: s => some (bool (multi t sigs keys) :: s)
          | _ => none
  | _, _ => none

/-- Runs a script. `c` holds the open conditions, the innermost first. -/
def run (t : Spend) : List Op → List Bool → List Bytes → Option (List Bytes)
  | [], c, s => if c = [] then some s else none
  | .opIf :: ops, c, s =>
      if c.all id then match s with
        | [] => none
        | b :: s => run t ops (truthy b :: c) s
      else run t ops (false :: c) s
  | .opElse :: ops, c, s => match c with
      | [] => none
      | b :: c => run t ops ((!b) :: c) s
  | .opEndif :: ops, c, s => match c with
      | [] => none
      | _ :: c => run t ops c s
  | op :: ops, c, s => if c.all id then (step t op s).bind (run t ops c) else run t ops c s

/-- A witness script accepts if it leaves exactly one item, and that item is true. The top of the witness comes first. -/
def accepts (t : Spend) (script : List Op) (witness : List Bytes) : Bool :=
  match run t script [] witness with
  | some [b] => truthy b
  | _ => false

/-! ## Policies -/

/-- One way to spend: `need` signatures from `keys`, once the coin is `age` blocks old. -/
structure Way where
  keys : List Bytes
  need : Nat
  age : Nat
deriving DecidableEq, Repr

/-- The limits that the compiler keeps to. -/
def Way.Good (w : Way) : Prop := 1 ≤ w.need ∧ w.need ≤ w.keys.length ∧ w.keys.length ≤ 15 ∧ w.age < 65536
instance (w : Way) : Decidable w.Good := by unfold Way.Good; infer_instance

/-- A number as Bitcoin writes it, below 65536. -/
def encode (n : Nat) : Bytes :=
  if n < 128 then [n] else if n < 256 then [n, 0]
  else if n < 32768 then [n % 256, n / 256] else [n % 256, n / 256, 0]

def Way.check (w : Way) : List Op :=
  if w.keys.length = 1 then w.keys.map .push ++ [.checkSig]
  else .push (encode w.need) :: w.keys.map .push ++ [.push (encode w.keys.length), .checkMultiSig]

def Way.code (w : Way) : List Op :=
  (if w.age = 0 then [] else [.push (encode w.age), .csv, .drop]) ++ w.check

/-- Each way but the last is one branch of a condition, and the others are in its `ELSE`. -/
def compile : List Way → List Op
  | [] => []
  | [w] => w.code
  | w :: v :: rest => .opIf :: w.code ++ .opElse :: compile (v :: rest) ++ [.opEndif]

/-- The coin is old enough, as far as the transaction claims. -/
def Way.ripe (w : Way) (t : Spend) : Bool := w.age = 0 || csvOk t w.age

/-- What this way to spend takes as a witness, top first. -/
def Way.allowed (w : Way) (t : Spend) (s : List Bytes) : Bool :=
  w.ripe t &&
    if w.keys.length = 1 then match s, w.keys with
      | [sig], [key] => t.chk sig key
      | _, _ => false
    else decide (s.length = w.need + 1) && decide (s.drop w.need = [[]]) && multi t (s.take w.need) w.keys.reverse

/-- What a policy takes as a witness: a true item picks a way, a false one passes to the next. -/
def allowed (t : Spend) : List Way → List Bytes → Bool
  | [], _ => false
  | [w], s => w.allowed t s
  | w :: v :: rest, s => match s with
      | [] => false
      | b :: s => if truthy b then w.allowed t s else allowed t (v :: rest) s

/-! ## Numbers -/

theorem number_encode {n : Nat} (h : n < 65536) : number (encode n) = some n := by
  unfold encode
  split
  · simp [number, number.go, *]
  split
  · simp [number, number.go]
  split
  · have : n / 256 < 128 := by omega
    simp [number, number.go, this]; omega
  · simp [number, number.go]; omega

theorem truthy_bool (b : Bool) : truthy (bool b) = b := by cases b <;> decide

/-! ## Running compiled code -/

def Op.plain : Op → Bool
  | .opIf | .opElse | .opEndif => false
  | _ => true

/-- A run of opcodes without conditions. -/
def steps (t : Spend) : List Op → List Bytes → Option (List Bytes)
  | [], s => some s
  | op :: ops, s => (step t op s).bind (steps t ops)

theorem steps_append (t : Spend) (a b : List Op) (s : List Bytes) :
    steps t (a ++ b) s = (steps t a s).bind (steps t b) := by
  induction a generalizing s with
  | nil => rfl
  | cons op a ih =>
    simp only [List.cons_append, steps]
    cases step t op s <;> simp [ih]

theorem run_plain (t : Spend) {code : List Op} (h : code.all Op.plain) (rest : List Op) (c : List Bool) (s : List Bytes) :
    run t (code ++ rest) c s = if c.all id then (steps t code s).bind (run t rest c) else run t rest c s := by
  induction code generalizing s with
  | nil => simp [steps]
  | cons op code ih =>
    simp only [List.all_cons, Bool.and_eq_true] at h
    have ih := fun s => ih h.2 s
    cases hc : c.all id <;> cases op <;> simp_all [run, steps, Op.plain] <;> cases step t _ s <;> simp_all

theorem code_plain (w : Way) : w.code.all Op.plain := by
  unfold Way.code Way.check
  split <;> split <;> simp [Op.plain]

/-- The outcome of a compiled policy, following the way that the witness picks. -/
def pick (t : Spend) : List Way → List Bytes → Option (List Bytes)
  | [], s => some s
  | [w], s => steps t w.code s
  | w :: v :: rest, s => match s with
      | [] => none
      | b :: s => if truthy b then steps t w.code s else pick t (v :: rest) s

theorem run_compile (t : Spend) (p : List Way) (rest : List Op) (c : List Bool) (s : List Bytes) :
    run t (compile p ++ rest) c s = if c.all id then (pick t p s).bind (run t rest c) else run t rest c s := by
  induction p generalizing rest c s with
  | nil => simp [compile, pick]
  | cons w p ih =>
    cases p with
    | nil => simp only [compile, pick]; exact run_plain t (code_plain w) rest c s
    | cons v p =>
      have hw := code_plain w
      have hp := ih
      simp only [compile, List.cons_append, List.append_assoc, List.nil_append]
      cases hc : c.all id with
      | false => simp [run, hc, run_plain t hw, hp]
      | true =>
        cases s with
        | nil => simp [run, hc, pick]
        | cons b s =>
          simp only [run, hc, ite_true, pick]
          cases truthy b with
          | true =>
            simp only [run_plain t hw, List.all_cons, hc, id, Bool.and_self, ite_true]
            cases steps t w.code s <;> simp [run, hp]
          | false =>
            simp only [run_plain t hw, List.all_cons, id, Bool.false_and, Bool.false_eq_true, ite_false, run, Bool.not_false, hp,
              hc, Bool.and_self, ite_true]

/-! ## One way to spend -/

theorem steps_push (t : Spend) (keys : List Bytes) (s : List Bytes) :
    steps t (keys.map .push) s = some (keys.reverse ++ s) := by
  induction keys generalizing s with
  | nil => rfl
  | cons k keys ih => simp [steps, step, ih]

/-- The verdict on what a script leaves. -/
def verdict : Option (List Bytes) → Bool
  | some [b] => truthy b
  | _ => false

theorem check_exact (t : Spend) (w : Way) (g : w.Good) (s : List Bytes) :
    verdict (steps t w.check s) =
      if w.keys.length = 1 then match s, w.keys with
        | [sig], [key] => t.chk sig key
        | _, _ => false
      else decide (s.length = w.need + 1) && decide (s.drop w.need = [[]]) && multi t (s.take w.need) w.keys.reverse := by
  obtain ⟨h1, h2, h3, -⟩ := g
  unfold Way.check
  split
  · rename_i hl
    match hk : w.keys, hl with
    | [key], _ =>
      match s with
      | [] => simp [steps, step, verdict]
      | [sig] => simp [steps, step, verdict, truthy_bool]
      | sig :: a :: s => simp [steps, step, verdict]
  · have hn : number (encode w.keys.length) = some w.keys.length := number_encode (by omega)
    have hk : number (encode w.need) = some w.need := number_encode (by omega)
    have hp : pop w.keys.length (w.keys.reverse ++ encode w.need :: s) = some (w.keys.reverse, encode w.need :: s) := by
      simp [pop]
    have hle : ¬ w.need > w.keys.length := by omega
    simp only [List.cons_append, steps, step, Option.bind_some, steps_append, steps_push, hn, hp, hk, hle, ite_false]
    by_cases hs : w.need ≤ s.length
    · simp only [pop, hs, ite_true, Option.bind_some]
      have hd : (s.drop w.need).length = s.length - w.need := List.length_drop
      match hd' : s.drop w.need with
      | [] => simp [verdict]
      | [[]] =>
        have : s.length = w.need + 1 := by rw [hd'] at hd; simp at hd; omega
        simp [verdict, truthy_bool, this]
      | [] :: a :: r => simp [verdict]
      | (x :: xs) :: r => simp [verdict]
    · have : ¬ s.length = w.need + 1 := by omega
      simp [pop, hs, verdict, this]

theorem code_exact (t : Spend) (w : Way) (g : w.Good) (s : List Bytes) : verdict (steps t w.code s) = w.allowed t s := by
  unfold Way.code Way.allowed Way.ripe
  by_cases h : w.age = 0
  · simp only [h, ite_true, List.nil_append, decide_true, Bool.true_or, Bool.true_and]
    exact check_exact t w g s
  · have hn : number (encode w.age) = some w.age := number_encode g.2.2.2
    simp only [h, ite_false, steps_append, steps, step, Option.bind_some, hn, decide_false, Bool.false_or]
    cases csvOk t w.age
    · simp [verdict]
    · simp only [ite_true, Option.bind_some, Bool.true_and]
      exact check_exact t w g s

/-! ## The theorems about every policy -/

/-- **The compiled script accepts exactly the witnesses that the policy allows.** -/
theorem exact (t : Spend) (p : List Way) (hp : p ≠ []) (g : ∀ w ∈ p, w.Good) (s : List Bytes) :
    accepts t (compile p) s = allowed t p s := by
  have h := run_compile t p [] [] s
  simp only [List.append_nil, List.all_nil, ite_true] at h
  have e : accepts t (compile p) s = verdict (pick t p s) := by
    unfold accepts verdict
    rw [h]
    cases pick t p s <;> simp [run]
  rw [e]
  clear h e
  induction p generalizing s with
  | nil => exact absurd rfl hp
  | cons w p ih =>
    cases p with
    | nil => exact code_exact t w (g w (by simp)) s
    | cons v p =>
      cases s with
      | nil => simp [pick, allowed, verdict]
      | cons b s =>
        simp only [pick, allowed]
        cases truthy b
        · simpa using ih (by simp) (fun w h => g w (by simp [h])) s
        · simpa using code_exact t w (g w (by simp)) s

/-- `keys` has `n` keys, at different places and in order, that each made one of the signatures. -/
def Signed (t : Spend) (n : Nat) (keys : List Bytes) : Prop :=
  ∃ by_ : List Bytes, by_.Sublist keys ∧ by_.length = n ∧ ∀ k ∈ by_, ∃ sig, t.chk sig k = true

/-- BIP 68 makes nodes refuse a spend whose coin is younger than `nSequence` claims. `age` is the real age. -/
def Enforced (t : Spend) (age : Nat) : Prop :=
  2 ≤ t.version → t.sequence / 2 ^ 31 % 2 = 0 → t.sequence / 2 ^ 22 % 2 = 0 → t.sequence % 65536 ≤ age

theorem multi_sound (t : Spend) (sigs keys : List Bytes) (h : multi t sigs keys = true) : Signed t sigs.length keys := by
  induction keys generalizing sigs with
  | nil => cases sigs with
    | nil => exact ⟨[], by simp, rfl, by simp⟩
    | cons s ss => simp [multi] at h
  | cons k ks ih => cases sigs with
    | nil => exact ⟨[], by simp, rfl, by simp⟩
    | cons s ss =>
      simp only [multi] at h
      split at h
      · obtain ⟨b, h1, h2, h3⟩ := ih ss h
        exact ⟨k :: b, h1.cons_cons k, by simp [h2], by simpa using ⟨⟨s, by assumption⟩, h3⟩⟩
      · obtain ⟨b, h1, h2, h3⟩ := ih (s :: ss) h
        exact ⟨b, h1.cons k, h2, h3⟩

theorem Signed.reverse {t : Spend} {n : Nat} {keys : List Bytes} (h : Signed t n keys) : Signed t n keys.reverse := by
  obtain ⟨b, h1, h2, h3⟩ := h
  exact ⟨b.reverse, List.reverse_sublist.mpr h1, by simpa using h2, by simpa using h3⟩

theorem multi_nil (t : Spend) (keys : List Bytes) : multi t [] keys = true := by cases keys <;> rfl

/-- Dropping signatures that are no longer needed, or adding a key, never hurts. -/
theorem multi_mono (t : Spend) (keys : List Bytes) :
    (∀ sigs k, multi t sigs keys = true → multi t sigs (k :: keys) = true) ∧
    (∀ sig sigs, multi t (sig :: sigs) keys = true → multi t sigs keys = true) := by
  induction keys with
  | nil =>
    refine ⟨fun sigs k h => ?_, fun sig sigs h => ?_⟩
    · cases sigs with
      | nil => rfl
      | cons s ss => simp [multi] at h
    · simp [multi] at h
  | cons j js ih =>
    have second : ∀ sig sigs, multi t (sig :: sigs) (j :: js) = true → multi t sigs (j :: js) = true := by
      intro sig sigs h
      simp only [multi] at h
      split at h
      · exact ih.1 _ _ h
      · exact ih.1 _ _ (ih.2 _ _ h)
    refine ⟨fun sigs k h => ?_, second⟩
    cases sigs with
    | nil => rfl
    | cons s ss =>
      simp only [multi.eq_3 t s ss k]
      split
      · exact second s ss h
      · exact h

theorem multi_complete (t : Spend) (n : Nat) (keys : List Bytes) (h : Signed t n keys) :
    ∃ sigs, sigs.length = n ∧ multi t sigs keys = true := by
  obtain ⟨b, h1, h2, h3⟩ := h
  induction h1 generalizing n with
  | slnil => exact ⟨[], h2, rfl⟩
  | cons k _ ih =>
    obtain ⟨sigs, e, hm⟩ := ih n h2 h3
    exact ⟨sigs, e, (multi_mono t _).1 _ _ hm⟩
  | cons_cons k _ ih =>
    simp only [List.length_cons] at h2
    obtain ⟨sigs, e, hm⟩ := ih (n - 1) (by omega) fun k hk => h3 k (by simp [hk])
    obtain ⟨sig, hs⟩ := h3 k (by simp)
    exact ⟨sig :: sigs, by simp only [List.length_cons]; omega, by simp [multi, hs, hm]⟩

/-- This way to spend is met: enough of its keys signed, and the coin is old enough. -/
def Way.Met (w : Way) (t : Spend) (age : Nat) : Prop := Signed t w.need w.keys ∧ w.age ≤ age

theorem ripe_sound {t : Spend} {w : Way} (g : w.Good) {age : Nat} (he : Enforced t age) (h : w.ripe t = true) : w.age ≤ age := by
  have := g.2.2.2
  unfold Way.ripe csvOk at h
  have e1 : w.age / 2 ^ 31 % 2 = 0 := by omega
  have e2 : w.age / 2 ^ 22 % 2 = 0 := by omega
  simp only [e1, e2, Bool.or_eq_true, decide_eq_true_eq, Bool.and_eq_true, Nat.zero_ne_one, ite_false] at h
  rcases h with h | ⟨⟨⟨h1, h2⟩, h3⟩, h4⟩
  · omega
  · have := he h1 h2 h3; omega

theorem way_sound {t : Spend} {w : Way} (g : w.Good) {age : Nat} (he : Enforced t age) {s : List Bytes}
    (h : w.allowed t s = true) : w.Met t age := by
  unfold Way.allowed at h
  simp only [Bool.and_eq_true] at h
  refine ⟨?_, ripe_sound g he h.1⟩
  have h := h.2
  split at h
  · rename_i hl
    obtain ⟨key, hk⟩ := List.length_eq_one_iff.mp hl
    have hn : w.need = 1 := by have := g.1; have := g.2.1; omega
    rw [hk] at h
    match s, h with
    | [sig], h => rw [hn, hk]; exact ⟨[key], by simp, rfl, by simpa using ⟨sig, h⟩⟩
  · simp only [Bool.and_eq_true, decide_eq_true_eq] at h
    have := (multi_sound t _ _ h.2).reverse
    simpa [h.1.1] using this

/-- **If a spend is accepted, one of the ways to spend was met.** Nobody else can take the coin, or take it early. -/
theorem safe (t : Spend) (p : List Way) (hp : p ≠ []) (g : ∀ w ∈ p, w.Good) (age : Nat) (he : Enforced t age)
    (s : List Bytes) (h : accepts t (compile p) s = true) : ∃ w ∈ p, w.Met t age := by
  rw [exact t p hp g] at h
  clear hp
  induction p generalizing s with
  | nil => simp [allowed] at h
  | cons w p ih =>
    cases p with
    | nil => exact ⟨w, by simp, way_sound (g w (by simp)) he h⟩
    | cons v p =>
      cases s with
      | nil => simp [allowed] at h
      | cons b s =>
        simp only [allowed] at h
        split at h
        · exact ⟨w, by simp, way_sound (g w (by simp)) he h⟩
        · obtain ⟨w', hw, hm⟩ := ih (fun w h => g w (by simp [h])) s h
          exact ⟨w', by simp [hw], hm⟩

theorem way_live {t : Spend} {w : Way} (g : w.Good) (hr : w.ripe t = true) (hs : Signed t w.need w.keys) :
    ∃ s, w.allowed t s = true := by
  unfold Way.allowed
  simp only [hr, Bool.true_and]
  split
  · rename_i hl
    have hn : w.need = 1 := by have := g.1; have := g.2.1; omega
    obtain ⟨b, h1, h2, h3⟩ := hs
    obtain ⟨key, hk⟩ := List.length_eq_one_iff.mp hl
    rw [hk] at h1 ⊢
    have : b = [key] := h1.eq_of_length (by simpa [hn] using h2)
    obtain ⟨sig, h⟩ := h3 key (by simp [this])
    exact ⟨[sig], h⟩
  · obtain ⟨sigs, e, h⟩ := multi_complete t _ _ hs.reverse
    exact ⟨sigs ++ [[]], by simp [← e, h]⟩

/-- **If one of the ways to spend is met, some witness spends the coin.** `ripe` is about the transaction: its version
must be 2 or more and its `nSequence` must claim the age. -/
theorem live (t : Spend) (p : List Way) (g : ∀ w ∈ p, w.Good) (w : Way) (hw : w ∈ p) (hr : w.ripe t = true)
    (hs : Signed t w.need w.keys) : ∃ s, accepts t (compile p) s = true := by
  have hp : p ≠ [] := fun h => by simp [h] at hw
  simp only [exact t p hp g]
  clear hp
  induction p with
  | nil => simp at hw
  | cons v p ih =>
    cases p with
    | nil =>
      simp only [List.mem_singleton] at hw
      subst hw
      exact way_live (g w (by simp)) hr hs
    | cons u p =>
      by_cases h : w = v
      · subst h
        obtain ⟨s, h⟩ := way_live (g w (by simp)) hr hs
        exact ⟨[1] :: s, by simpa [allowed, truthy] using h⟩
      · obtain ⟨s, h⟩ := ih (fun w h => g w (by simp [h])) (by simpa [h] using hw)
        exact ⟨[] :: s, by simpa [allowed, truthy] using h⟩

/-! ## Bytes -/

/-- Reads script bytes. Anything that the compiler does not write gives `none`. -/
def decode (fuel : Nat) (b : Bytes) : Option (List Op) :=
  match fuel, b with
  | _, [] => some []
  | 0, _ => none
  | fuel + 1, x :: rest =>
      let op (o : Op) := (decode fuel rest).map (o :: ·)
      if 1 ≤ x ∧ x ≤ 75 then
        if x ≤ rest.length then (decode fuel (rest.drop x)).map (.push (rest.take x) :: ·) else none
      else if 81 ≤ x ∧ x ≤ 96 then op (.push [x - 80])
      else match x with
        | 99 => op .opIf
        | 103 => op .opElse
        | 104 => op .opEndif
        | 117 => op .drop
        | 172 => op .checkSig
        | 174 => op .checkMultiSig
        | 178 => op .csv
        | _ => none

/-- Consensus counts opcodes above `OP_16`, and the keys of each `CHECKMULTISIG`. This counts every branch. -/
def opCount (p : List Way) : Nat :=
  ((compile p).filter fun o => match o with | .push _ => false | _ => true).length + (p.map fun w => w.keys.length).sum

/-- What Lean checks for one compiled script. -/
structure Compiled (p : List Way) (bytes : Bytes) : Prop where
  code : decode bytes.length bytes = some (compile p)
  some_way : p ≠ []
  good : ∀ w ∈ p, w.Good
  /-- Every key is a compressed one. Whether it is a point on the curve is not checked. -/
  keys : ∀ w ∈ p, ∀ k ∈ w.keys, k.length = 33 ∧ (k.head? = some 2 ∨ k.head? = some 3)
  /-- Within the size that nodes relay, and the number of opcodes that consensus allows. -/
  size : bytes.length ≤ 3600
  ops : opCount p ≤ 201

/-- The verdict of actual script bytes. -/
def acceptsBytes (t : Spend) (bytes : Bytes) (witness : List Bytes) : Bool :=
  match decode bytes.length bytes with
  | some ops => accepts t ops witness
  | none => false

theorem Compiled.exact {p : List Way} {bytes : Bytes} (h : Compiled p bytes) (t : Spend) (s : List Bytes) :
    acceptsBytes t bytes s = allowed t p s := by
  simp only [acceptsBytes, h.code]; exact BitcoinPolicy.exact t p h.some_way h.good s

theorem Compiled.safe {p : List Way} {bytes : Bytes} (h : Compiled p bytes) (t : Spend) (age : Nat) (he : Enforced t age)
    (s : List Bytes) (ha : acceptsBytes t bytes s = true) : ∃ w ∈ p, w.Met t age := by
  simp only [acceptsBytes, h.code] at ha; exact BitcoinPolicy.safe t p h.some_way h.good age he s ha

theorem Compiled.live {p : List Way} {bytes : Bytes} (h : Compiled p bytes) (t : Spend) (w : Way) (hw : w ∈ p)
    (hr : w.ripe t = true) (hs : Signed t w.need w.keys) : ∃ s, acceptsBytes t bytes s = true := by
  simp only [acceptsBytes, h.code]; exact BitcoinPolicy.live t p h.good w hw hr hs

end Crust.BitcoinPolicy
