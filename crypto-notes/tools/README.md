# tools

These are the checks that the notes share. A note's `check.sh` calls them and keeps only what is specific to that note: the lists of its claims, files and exceptions, and the short descriptions of its code that the leak tests read. Whoever has run one note's checks can run and read them all.

| Folder | What it is for |
|---|---|
| [check](check/) | The common part of every `check.sh`, stored results tied to the files they were made from, and runners for sanitizers, fuzzing and Miri, the interpreter that finds undefined behaviour in Rust. |
| [lean](lean/) | Which axioms and definitions do a note's theorems rest on, have their statements changed, do two other proof checkers (con-leche and nanoda) accept them, and would a wrong definition be noticed? |
| [aeneas](aeneas/) | Aeneas translates Rust into Lean. A script ports its library to the notes' version of Lean, and the definitions are compared before and after. |
| [mutate](mutate/) | Mutation testing: do a note's tests notice small changes to its Rust, C, C++, assembly and Python? Each change that they miss needs a written reason. |
| [ct](ct/) | Constant time: does compiled code leak secrets through its running time, its branches and addresses, or what a call leaves behind? |

The tools are themselves tested. Each folder has a `selftest.sh` that plants faults and fails unless the tools refuse them. The Lean checks show what a theorem depends on but not whether its statement is the right one, and the tests of code cover the inputs, builds and processors that they run on.

The tools need Linux, Git, Bash 4.4 and Python 3.11, plus what each folder's README lists. The timing test also runs on macOS and under Python 3.9.
