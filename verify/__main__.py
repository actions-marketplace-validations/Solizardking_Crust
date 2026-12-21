"""Run Crust Verify and write a receipt.

    python3 -m verify lanes                       # prove every shipped ML kernel schedule
    python3 -m verify finance OUT.json [OPS...]   # prove finance opcodes of the shipped ELF
"""
import hashlib
import json
import sys


def lanes():
    from ml import build
    rows = []
    for variant, (isa, mode) in build.VARIANTS.items():
        for name, m, k, n, tiles, proof in build.kernels(isa, mode):
            rows.append(dict(variant=variant, kernel=name, **proof))
    print(json.dumps(dict(schema="crust/verify-lanes/v1", proved=len(rows), kernels=rows), indent=2))


def finance(out, ops, timeout_ms=600_000):
    import z3
    from compiler.sbpf_finance_full import full_image
    from verify.finance_spec import SPECS, spec_for
    from verify.sbpf import prove
    image = full_image()
    results = []
    for op in ops:
        r = prove(image, op, spec_for(op), timeout_ms=timeout_ms)
        results.append(dict(name=SPECS[op][0], **r))
        print(SPECS[op][0], r["status"], r.get("reason", ""), f'{r["seconds"]} s', flush=True)
    receipt = dict(
        schema="crust/verify-finance/v1",
        claim="for each opcode marked proved, no instruction input exists on which the ELF text and the "
              "specification disagree (accept or reject, and all six output words on accept)",
        scope="sBPF model in verify/sbpf.py; canonical input shape; compute units not modelled; "
              "'unknown' means not decided within the limit, never proved",
        elf_bytes=len(image), elf_sha256=hashlib.sha256(image).hexdigest(),
        solver=f"z3 {z3.get_version_string()}", timeout_ms=timeout_ms, results=results)
    with open(out, "w") as f:
        f.write(json.dumps(receipt, indent=2) + "\n")
    return 0 if all(r["status"] != "counterexample" for r in results) else 1


if __name__ == "__main__":
    if sys.argv[1:2] == ["lanes"]:
        lanes()
    elif sys.argv[1:2] == ["finance"]:
        ops = [None if x == "unknown" else int(x) for x in sys.argv[3:]] or [9, 10, 11, 12, 13, 14, None]
        sys.exit(finance(sys.argv[2], ops))
    else:
        sys.exit(__doc__)
