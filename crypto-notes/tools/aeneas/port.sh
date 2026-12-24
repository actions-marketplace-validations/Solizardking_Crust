#!/bin/bash
# port.sh FOLDER LATER: ports Aeneas's library in FOLDER to Lean 4.34.1 and Mathlib d13f23b. LATER holds the library as Aeneas ported it to Lean 4.35.0-rc4.
# get.sh names both commits. The edits go by the numbers of lines, and all files are tested by a sum before and after.
# To read them as a diff, lay the library in two folders with get.sh, with and without UNPATCHED, and compare them.
set -euo pipefail; later=$(realpath "$2"); cd "$1"
sum() { [ "$(find . -path ./.lake -prune -o -type f -print0 | LC_ALL=C sort -z | xargs -0 sha256sum | sha256sum | cut -c1-64)" = $1 ] || { echo "port.sh: $2"; exit 1; }; }
edit() { sed -i -f /dev/stdin "$1"; }
# add FILE N LINES puts these lines of the later file after line N, and take FILE N LINES in place of line N or of lines M,N.
add() { sed -n "$3p" "$later/$1" | sed -i "$2r /dev/stdin" "$1"; }
take() { sed -n "$3p" "$later/$1" | sed -i -e "${2#*,}r /dev/stdin" -e "$2d" "$1"; }
sum 24317903f239d8546bca1b7ee2863be556c3fc185c9b1a7d778749bc740a3cb5 "not the library that the edits are for"

# Pins and build
mathlib=d13f23b723b8a846827a245b89c10fc7d3f11612
edit lean-toolchain <<< '1s/4\.31\.0/4.34.1/'
edit lakefile.lean << END
6s/\.git" @ .*/" @ "$mathlib"/
8s/ where//
9,10d
14,16d
17s/$/}/
18,20d
END
{ echo '4s/\.git"/"/'
  printf '%ss/: ".*"/: "%s"/\n' 8 $mathlib 11 $mathlib 18 118aa17ee84656b8bd727fef7c458ee8c833385c 28 ddf04cf3949fa556442341e87d47f9f6e6074707 \
    38 e928b72544873815af278d38681b31c0293588e3 48 106ff4fafc74ef4ac99d81dbf3ab399118f497a5 58 355695d523e41d0554926416cba2a2b3544fbbc9 \
    68 6a489d9af5d0c47e5b259e2e8bcdfc1811b5a259 78 f2effa3d803fda822b1f97b806c47cf2adfbcbc2 88 e92c9f15fdfacc8536f31cfb3b7ad26c3c8cd204 91 v4.34.0
} | edit lake-manifest.json

# Attributes
add Aeneas/Data/Coinductive/CoInd.lean 84 86
add Aeneas/Std/Primitives.lean 82 70; add Aeneas/Std/Primitives.lean 72 59; add Aeneas/Std/Primitives.lean 68 54
add Aeneas/Std/SliceDef.lean 40 44
edit Aeneas/Std/WP.lean <<< '15,18s/^def/@[implicit_reducible] &/'
add Aeneas/Tactic/Step/Tests/Coin.lean 19 22; add Aeneas/Tactic/Step/Tests/Coin.lean 14 16

# Lemmas
take Aeneas/Data/Array.lean 111,117 113
take Aeneas/Data/Vector.lean 112 114; take Aeneas/Data/Vector.lean 131 133
take Aeneas/Std/Slice.lean 701 704
edit Aeneas/Tactic/Solver/Arith/Lemmas.lean <<< '285s/AddLeftCancelMonoid\.//'

# Tactics
take Aeneas/Tactic/Simproc/ReduceZMod/ReduceZMod.lean 83,85 86,88
take Aeneas/Tactic/Solver/BvTac/BvTac.lean 10 13
add Aeneas/Tactic/Step/Step.lean 1088 857
take Aeneas/Tactic/Step/StepArraySpec.lean 110 113
take Aeneas/Tactic/Step/StepStar.lean 458 468
take AeneasMeta/Simp/Simp.lean 116 118; take AeneasMeta/Simp/Simp.lean 127 129
take AeneasMeta/BvEnumToBitVec.lean 47 49; take AeneasMeta/BvEnumToBitVec.lean 72,76 76,77
edit AeneasMeta/BvEnumToBitVec.lean <<< '6s/Elab/Meta/; 6s/Frontend\.//; 72s/\(enumToBitVec\)Suffix/"\1"/'

# Trust
edit Aeneas/Std/Core/Fmt.lean <<< '12s/]$/ (body := .opaque)]/; 13s/axiom/opaque/'
edit Aeneas/Std/String.lean << 'END'
27c\
/-- The kernel checks the bound on a literal, so a call adds no axiom. A literal of several thousand\
characters may need a larger `maxRecDepth`. -/
28s/decide +native/rw [Aeneas.Std.U32.max_eq]; decide +kernel/
28s/ (h/\n  (h/
END
edit Aeneas/Tactic/Solver/BvTac/BvTac.lean << 'END'
82s/ [^ ]*//
118,123c\
  -- This port does not call `bv_decide`. Four lemmas of Lean's library close the goals of BvTac/Lemmas.lean.\
  evalTactic (← `(tactic| first\
    | exact BitVec.and_allOnes | exact BitVec.allOnes_and | exact BitVec.umod_zero | exact BitVec.xor_eq_zero_iff\
    | fail "bv_tac: this port does not call bv_decide"))
124a /- These tests need `bv_decide`.
259a -/
END

# Tests
edit Aeneas/Tactic/Conv/Bvify/Bvify.lean << 'END'
404a /- On these tests `bv_decide` fails under Lean 4.34.
466a -/
503a /- Likewise.
505a -/
END
edit Aeneas/Do.lean <<< 3d
edit Aeneas/Tactic/Step/Tests.lean <<< '2d; 8d'
edit Aeneas/Tactic/Tests.lean <<< 3d

# Compiled code
sed -i '68r /dev/stdin' Aeneas/Data/ListN.lean << 'END'
/-!
## Linear versions for compiled code
-/

def ListN.toListLoop {α n} : ListN α n → List α → List α
  | .nil, acc => acc.reverse
  | .cons x l, acc => l.toListLoop (x :: acc)

theorem ListN.toListLoop_eq {α n} (l : ListN α n) (acc : List α) :
    l.toListLoop acc = acc.reverse ++ l.toList := by
  induction l generalizing acc <;> simp [toListLoop, toList, *]

def ListN.toListImpl {α n} (l : ListN α n) : List α := l.toListLoop []

@[csimp] theorem ListN.toList_eq_toListImpl : @ListN.toList = @ListN.toListImpl := by
  funext α n l; simp [toListImpl, toListLoop_eq]

def ListN.fromListLoop {α m} : (rev : List α) → {n : Nat} → ListN α n → rev.length + n = m → ListN α m
  | [], _, acc, h => cast (congrArg _ (by simpa using h)) acc
  | x :: rev, _, acc, h => fromListLoop rev (.cons x acc) (by simp at h; omega)

theorem ListN.toList_fromListLoop {α m n} (rev : List α) (acc : ListN α n) (h : rev.length + n = m) :
    (fromListLoop rev acc h).toList = rev.reverse ++ acc.toList := by
  induction rev generalizing n with
  | nil => simp at h; subst h; simp [fromListLoop]
  | cons x rev ih => simp [fromListLoop, ih, toList]

def ListN.fromListImpl {α} (l : @& List α) : ListN α l.length := fromListLoop l.reverse .nil (by simp)

@[csimp] theorem ListN.fromList_eq_fromListImpl : @ListN.fromList = @ListN.fromListImpl := by
  funext α l; apply toList_inj; simp [fromListImpl, toList_fromListLoop, from_to_inverse, toList]

END

sum 6e54ffd5e94c8c62c76fbab55638b18b2b91563c232a01b5f3d2cea3342bf9c0 "the edits did not give the ported library"
