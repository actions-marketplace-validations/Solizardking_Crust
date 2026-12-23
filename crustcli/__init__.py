"""The Crust client: one user-facing CLI over the compiler, the
prover and the receipt verifier.

    crust check   <file.crust>
    crust compile <file.crust> --chain <chain> --out-dir <dir>
    crust compile <file.crust> --target python|ir-json|sbpf-* --out <path>
    crust build   --list-targets
    crust build   <file.crust> --target sbpf --kernel <name> --out <path>
    crust prove   <spec.crust> [--out <receipt.json>]
    crust verify  <receipt.json>
    crust verify-artifact <program.so> --abi <profile|layout.json>
    crust check-c <file.c> [--spec <spec.json>] [--json]
    crust prove-c <file.c> --spec <spec.json> [--out <receipt.json>]
                  [--obligations-out <manifest.json>]
    crust verify-c <receipt.json>
    crust gate
    crust eval    <file.crust> <function> [ARGS] [--fuel N] [--memory N]
                  [--max-depth N] [--value-only]
    crust cu-report <elf> [--compare <other_elf>] [--json] [--asm]
    crust rootbit-compile <file.root|ir.json> --out-dir <dir>
    crust rootbit-audit <elf> [--source <file.root>] [--json]
    crust rootbit-compare --before <a.so> --after <b.so> --profile <name>
    crust rootbit-peep <elf> [--out <opt.so>] [--verify]
    crust rootbit-pack <elf> --out <elf.gz>
    crust rootbit-unpack <elf.gz> --expected-raw-sha256 <hex> --out <elf>
    crust ctc1-preview --out-dir <dir> [--agave] [--lean]
    crust idl-import <idl.json|rootbit-abi-1.json> [--check|--json|--out-dir <dir>]
    crust anchor-skeleton <idl.json> --out-dir <dir>
    crust idl-export <abi.json> --format anchor|codama [--abi-format auto|rootbit-abi-1]
    crust client-gen <abi.json> --out-dir <dir> [--abi-format auto|rootbit-abi-1]
    crust bench draft-amm|schedule-b [--against name=elf]

Exit codes follow the conformance CLI conventions: 0 = ok / proved /
verified; 2 = invalid (compile error, malformed or mismatched
receipt, overclaiming receipt); 3 = unverifiable or failed (open
obligations, missing toolchain, IO errors). `prove` prints the
per-obligation truth and only ever prints VERIFIED when every
obligation was proved.
"""
