# float: floating point in machine code

float lists the functions of a build that compute in floating point, whose time can depend on the operands. It reads ELF files for x86-64 and AArch64. As it runs nothing, it covers every path of the build.

    python3 float.py FILE... [--data REGEX] [--accept FILE]

Arithmetic, comparisons, conversions and x87 loads count, as do calls of the mathematical libraries, the compiler's software routines, and instructions that binutils cannot decode (*unknown*). Moves, shuffles, selections, bitwise operations, changes of sign on AArch64 and the clearing of registers do not count, nor does a number that is only handed to a function like `printf`.

All executable sections are read. `--data` names the tables in them. Code among tables is found by following direct branches. `CC` names the compiler whose binutils and libraries are used.

The file of `--accept` holds one regular expression per line, searched in `function: instructions`, for functions that see only public values. That they do is the note's claim, and the taint tools test it on the paths they run.

`selftest.sh` reads [plants.S](plants.S).
