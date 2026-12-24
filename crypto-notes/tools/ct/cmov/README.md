# cmov: conditional moves from memory

A `cmov` whose source is in memory may skip the load when its condition is false, as the architecture does not promise the load on all processors. If the condition is secret, caches and time can depend on it. Loading into a register first prevents this. cmov lists every such instruction in ELF files for x86-64. As it runs nothing, it covers every path of the build, but it does not know which conditions are secret; [steptaint](../steptaint/README.md) and [valgrind](../valgrind/README.md) report those on the paths they run.

    python3 cmov.py FILE... [--data REGEX] [--accept FILE]

Instructions that binutils cannot decode also count. Files and `--data` are read as by [float](../float/README.md). The file of `--accept` holds one regular expression per line, searched in the function's name, for functions whose conditions are public.

`selftest.sh` reads [plants.S](plants.S).
