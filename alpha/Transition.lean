import Std
namespace Crust.Alpha

def dot (xs ws : List Int) : Int :=
  (xs.zip ws).foldl (fun sum (x,w) => sum + x*w) 0

def step (rate : Int) (xs ws : List Int) (target : Int) : List Int :=
  let residual := dot xs ws - 1024 * target
  (xs.zip ws).map fun (x,w) => w - (rate * residual * x) / 1024

abbrev Row := List Int × Int

def run (rate : Int) (state : List Int) (rows : List Row) : List Int :=
  rows.foldl (fun ws (xs,y) => step rate xs ws y) state

theorem run_append (rate : Int) (state : List Int) (left right : List Row) :
    run rate state (left ++ right) = run rate (run rate state left) right := by
  unfold run
  simp only [List.foldl_append]

def traceOK (rate : Int) (state : List Int) : List Row → List (List Int) → Bool
  | [], [] => true
  | (xs,y) :: rows, next :: rest =>
    next == step rate xs state y && traceOK rate next rows rest
  | _, _ => false

theorem accepted_trace_final (rate : Int) (state : List Int) (rows : List Row)
    (trace : List (List Int)) (h : traceOK rate state rows trace = true) :
    trace.getLast?.getD state = run rate state rows := by
  induction rows generalizing state trace with
  | nil =>
    cases trace with
    | nil => rfl
    | cons _ _ => simp [traceOK] at h
  | cons row rest ih =>
    cases row with
    | mk xs y =>
      cases trace with
      | nil => simp [traceOK] at h
      | cons next tail =>
        simp only [traceOK, Bool.and_eq_true, beq_iff_eq] at h
        obtain ⟨rfl, htail⟩ := h
        have hm := ih (step rate xs state y) tail htail
        cases tail with
        | nil => simpa [run] using hm
        | cons _ _ => simpa [run, List.getLast?_cons] using hm

#print axioms run_append
#print axioms accepted_trace_final
end Crust.Alpha

namespace Crust.Alpha

-- Each column lane receives the next row's product, in row order.
def lanes {n : Nat} (rows : List (Int × (Fin n → Int))) (acc : Fin n → Int) : Fin n → Int :=
  rows.foldl (fun a (x,row) j => a j + x * row j) acc

theorem lanes_scalar {n : Nat} (rows : List (Int × (Fin n → Int))) (acc : Fin n → Int)
    (j : Fin n) :
    lanes rows acc j =
      rows.foldl (fun a (x,row) => a + x * row j) (acc j) := by
  induction rows generalizing acc with
  | nil => rfl
  | cons row rest ih =>
    cases row
    simp only [lanes, List.foldl_cons] at *
    exact ih _

#print axioms lanes_scalar
end Crust.Alpha
