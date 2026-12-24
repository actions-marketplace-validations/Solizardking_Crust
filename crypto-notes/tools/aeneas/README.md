# Aeneas's Lean library on Lean 4.34.1

[Aeneas](https://github.com/AeneasVerif/aeneas) translates Rust into Lean, over a library that models Rust's types and standard functions. The notes pin commit 86158eb, whose library is written for Lean 4.31. [port.sh](port.sh) patches it for Lean 4.34.1 and Mathlib d13f23b, and check.sh compares the declarations before and after the patch.

```
bash tools/aeneas/get.sh      # fetches and patches tools/aeneas/library
bash tools/aeneas/check.sh    # about 30 minutes, with Mathlib's cache
```

get.sh needs Git and GNU sed; check.sh also needs elan with Lean 4.31.0 and 4.34.1, Perl and Python 3.11. A note requires the package `aeneas` by the path of `library`, and its [claims.txt](../lean/README.md#claimstxt) names `Aeneas` and `AeneasMeta` under `library`.

## What the patch changes

| Part | Change |
|---|---|
| Pins and build | Lean, Mathlib and its packages; the library is built from source, with no precompiled modules |
| Attributes | eight definitions unfold where Lean compares implicit arguments, two of them in one place only; two more in a test |
| Lemmas | two are renamed and one is dropped, since Lean now has lemmas of these names; two proofs are adapted |
| Tactics | names and types that moved in Lean and Mathlib |
| Trust | the type `Formatter` is opaque and no longer an axiom; the kernel checks the bound on string literals, which `native_decide` did; the tactic `bv_tac` no longer calls `bv_decide`, which adds an axiom: it ends with four lemmas of Lean's library, which prove the 30 lemmas that use it, or fails |
| Compiled code | conversions between `ListN` and lists run in linear time, by definitions that are proved equal |
| Tests | those that need `bv_decide` to succeed on the library's types are left out; three other files are not imported, and check.sh runs them |

port.sh edits the fetched files by the numbers of their lines, and tests them by a sum before and after. Where Aeneas's own port to Lean 4.35.0-rc4 (commit 73b7cf9) makes the same change, port.sh takes the lines from that commit, which get.sh also fetches. The patch does not correct any model. A note needing another model of a Rust function keeps that model next to its translation.

## What check.sh shows

It builds the library twice, unpatched under Lean 4.31.0 and patched under 4.34.1, and [Same.lean](Same.lean) compares every declaration except tactic code, ignoring proofs. Two terms count as the same if they are equal as terms or if Lean's kernel finds them equal by definition. The comparison also covers the Lean and Mathlib definitions that the library's definitions reach. [differences.txt](differences.txt) lists every difference; the type `Formatter` is the only model definition among them. [selftest.sh](selftest.sh) plants 27 changes in two small files, each of which the comparison has to find.

[axioms.txt](axioms.txt) lists the axioms beyond Lean's three, and the uses of `sorry`, that are left in the library; the patch adds none. A note's audit fails if a claim depends on a use of `sorry`, or on an axiom that its basis.txt does not list.

The comparison does not cover tactics, notation, the elaborator for `do` blocks, attributes, kinds of binders, the values of opaque constants, or the definitions of Mathlib that only statements of lemmas name. The kernel checks what tactics output; a note's [lock](../lean/README.md#the-checks) fixes how its statements are read. Whether the models describe Rust is a matter for the tests in each note.
