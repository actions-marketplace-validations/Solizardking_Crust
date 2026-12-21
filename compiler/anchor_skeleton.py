"""Emit a Crust skeleton, ABI manifest, and Anchor-client replay stub.

The generated `.crust` file is a typed starting point: instruction
discriminators, account layouts, and custom error codes are filled in,
and each instruction gets a stub kernel the author replaces. It is not a
compiled program and it is not accepted by the fixed `sbpf-draft-amm`
target until the kernels match that target's audited shape.
"""
from __future__ import annotations

import json
from pathlib import Path

from .anchor_idl import ANCHOR_CUSTOM_ERROR_OFFSET, AnchorAbi, AnchorIdlError
from .parser import parse_source
from .typecheck import check_module


def _crust_ident(name: str) -> str:
    cleaned = "".join(ch if ch.isalnum() or ch == "_" else "_" for ch in name)
    if not cleaned or cleaned[0].isdigit():
        cleaned = f"n_{cleaned}"
    return cleaned


def _u64_const(name: str, value: int) -> str:
    return f"fn {_crust_ident(name)}() -> u64 {{ {value} }}"


def emit_crust(abi: AnchorAbi) -> str:
    lines = [
        f"// Crust target skeleton generated from Anchor IDL `{abi.name}`.",
        "// Ready to edit: keep the discriminators, account bytes, and custom",
        "// error codes so existing Anchor clients stay unchanged. Replace each",
        "// stub kernel with the checked logic for that instruction.",
        "// This file is not a compiled program and is not a proof.",
        f"// IDL spec: {abi.spec}.",
    ]
    if abi.address:
        lines.append(f"// Program address from the IDL: {abi.address}.")
    lines.append("")
    lines.append("// Instruction discriminators: sha256(\"global:<snake_name>\")[:8] as LE u64.")
    for ix in abi.instructions:
        ident = f"disc_{ix.rust_name}"
        value = int.from_bytes(ix.discriminator, "little")
        lines.append(f"// {ix.name}  {ix.discriminator.hex()}  {value}")
        lines.append(_u64_const(ident, value))
    lines.append("")
    if abi.accounts:
        lines.append("// Account discriminators: sha256(\"account:<Name>\")[:8] as LE u64.")
        for account in abi.accounts:
            value = int.from_bytes(account.discriminator, "little")
            size = "variable" if account.variable else f"{account.size} bytes"
            lines.append(f"// {account.name}  {account.discriminator.hex()}  {value}  ({size})")
            lines.append(_u64_const(f"account_{account.name}", value))
            offset_note = []
            for field in account.fields:
                if field.offset is None:
                    offset_note.append(f"{field.name}:{field.type_name}")
                else:
                    offset_note.append(f"{field.name}:{field.type_name}@{field.offset}")
            if offset_note:
                lines.append(f"//   fields {', '.join(offset_note)}")
        lines.append("")
    if abi.errors:
        lines.append(f"// Custom errors start at {ANCHOR_CUSTOM_ERROR_OFFSET} unless the IDL overrides a code.")
        for err in abi.errors:
            msg = f"  // {err.msg}" if err.msg else ""
            lines.append(_u64_const(f"err_{err.name}", err.code) + msg)
        lines.append("")
    lines.append("// Stub kernels. Arguments are widened to u64; recover the original")
    lines.append("// Anchor types from abi.json before lowering.")
    for ix in abi.instructions:
        params = []
        for arg in ix.args:
            params.append(f"{_crust_ident(arg['name'])}: u64")
        if not params:
            params = ["_unused: u64"]
        rust = _crust_ident(ix.rust_name)
        lines.append(f"fn {rust}_guard({', '.join(params)}) -> u64 {{ 0 }}")
        lines.append(f"fn {rust}_apply({', '.join(params)}) -> u64 {{ {ix.args[0]['name'] if ix.args else 0} }}")
    lines.append("")
    source = "\n".join(lines)
    module = parse_source(source)
    check_module(module)
    return source


def emit_harness(abi: AnchorAbi) -> str:
    return f'''"""Generated Anchor-client replay stub for `{abi.name}`.

Instruction tags are derived from the original Anchor names. This stub
never reads a replacement program's IDL. Fill in `--elf` with a candidate
sBPF image; without solders it still prints the encoded instruction bytes.

Generated from crust/anchor-abi/v1. Local fixture only. Do not deploy.
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ABI = json.loads((ROOT / "abi.json").read_text(encoding="utf-8"))


def encode(name, args):
    import hashlib
    import struct
    ix = next(item for item in ABI["instructions"]
              if item["name"] == name or item.get("rustName") == name)
    preimage = "global:" + ix["rustName"]
    data = hashlib.sha256(preimage.encode("utf-8")).digest()[:8]
    declared = bytes(ix["discriminator"]["bytes"])
    if data != declared:
        raise ValueError("ABI discriminator does not match " + preimage)
    pack = {{"u8": "<B", "u16": "<H", "u32": "<I", "u64": "<Q",
            "i8": "<b", "i16": "<h", "i32": "<i", "i64": "<q"}}
    for field in ix["args"]:
        if field.get("variable"):
            raise ValueError("variable-length argument " + field["name"])
        kind = field["type"]
        if kind == "bool":
            data += b"\\x01" if args[field["name"]] else b"\\x00"
        elif kind in pack:
            data += struct.pack(pack[kind], int(args[field["name"]]))
        else:
            raise ValueError("stub encoder does not pack " + kind)
    return data


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--elf", type=Path, help="candidate sBPF ELF")
    parser.add_argument("--print-abi", action="store_true")
    args = parser.parse_args(argv)
    if args.print_abi:
        json.dump(ABI, sys.stdout, indent=2)
        sys.stdout.write("\\n")
        return 0
    print(f"program {{ABI['program']}}: {{len(ABI['instructions'])}} instructions")
    for ix in ABI["instructions"]:
        zeros = {{field["name"]: 0 for field in ix["args"] if not field.get("variable")}}
        try:
            data = encode(ix["name"], zeros)
        except Exception as exc:
            print(f"  {{ix['name']}}: cannot encode zero args ({{exc}})")
            continue
        print(f"  {{ix['name']}} discriminator={{ix['discriminator']['hex']}} data={{data.hex()}}")
    if args.elf:
        print("Load the ELF in LiteSVM with native.anchor_client; this stub does not deploy.")
        print(f"candidate elf: {{args.elf}}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
'''


def emit_readme(abi: AnchorAbi) -> str:
    return f"""# `{abi.name}` Crust skeleton

Generated from an Anchor IDL so a hot instruction can be rewritten in Crust
while existing Anchor clients keep the same discriminators, account bytes,
and custom error codes.

| File | Role |
| --- | --- |
| `{abi.name}.crust` | Editable Crust stubs. Discriminators and error codes are constants. |
| `abi.json` | `crust/anchor-abi/v1` manifest: layouts, tags, errors. |
| `replay.py` | Encodes instructions from the original names. Does not deploy. |

This skeleton is not a compiled program. Lowering a filled-in kernel to
sBPF is a separate, target-specific step.

```sh
python3 replay.py --print-abi
```
"""


def write_skeleton(abi: AnchorAbi, out_dir: Path, force: bool = False) -> dict[str, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    files = {
        "crust": out_dir / f"{abi.name}.crust",
        "abi": out_dir / "abi.json",
        "replay": out_dir / "replay.py",
        "readme": out_dir / "README.md",
    }
    if not force:
        existing = [str(path) for path in files.values() if path.exists()]
        if existing:
            raise AnchorIdlError(
                "refusing to overwrite existing files: " + ", ".join(existing))
    files["crust"].write_text(emit_crust(abi), encoding="utf-8")
    files["abi"].write_text(json.dumps(abi.to_manifest(), indent=2) + "\n", encoding="utf-8")
    files["replay"].write_text(emit_harness(abi), encoding="utf-8")
    files["readme"].write_text(emit_readme(abi), encoding="utf-8")
    return files
