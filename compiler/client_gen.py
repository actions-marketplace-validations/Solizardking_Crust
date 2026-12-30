"""Generate typed Rust, TypeScript, and no_std CPI helpers from abi.json.

The generated clients encode the same Anchor discriminators and Borsh
argument layouts recovered by ``crust idl-import``. The CPI module is
``no_std`` and ``solana-program``-compatible: it packs instruction bytes
and account metas without signing, RPC, or a default allocator.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from .abi_manifest import SCHEMA, disc_list, validate_manifest
from .anchor_idl import AnchorIdlError
from .rootbit_abi import is_rootbit_manifest

_PACK = {
    "u8": ("u8", "<B", 1),
    "i8": ("i8", "<b", 1),
    "u16": ("u16", "<H", 2),
    "i16": ("i16", "<h", 2),
    "u32": ("u32", "<I", 4),
    "i32": ("i32", "<i", 4),
    "u64": ("u64", "<Q", 8),
    "i64": ("i64", "<q", 8),
    "bool": ("bool", "<?", 1),
}


def _ident(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_]", "_", name)
    if not cleaned or cleaned[0].isdigit():
        cleaned = f"n_{cleaned}"
    return cleaned


def _camel(name: str) -> str:
    parts = [p for p in name.split("_") if p]
    if not parts:
        return name
    return parts[0] + "".join(p[:1].upper() + p[1:] for p in parts[1:])


def _pascal(name: str) -> str:
    camel = _camel(name)
    return camel[:1].upper() + camel[1:]


def _ts_account(name: str) -> str:
    """A nested account's path, such as ``pool.vault``, as one identifier."""
    return _camel(_ident(name))


def _rust_ty(type_name: str) -> str:
    if type_name in _PACK:
        return _PACK[type_name][0]
    if type_name in ("pubkey", "publicKey"):
        return "[u8; 32]"
    raise AnchorIdlError(
        f"client-gen currently packs fixed scalar types; {type_name!r} is unsupported")


def _ts_ty(type_name: str) -> str:
    if type_name == "bool":
        return "boolean"
    if type_name in ("u8", "i8", "u16", "i16", "u32", "i32"):
        return "number"
    if type_name in ("u64", "i64", "u128", "i128"):
        return "bigint"
    if type_name in ("pubkey", "publicKey"):
        return "Uint8Array"
    raise AnchorIdlError(
        f"client-gen currently packs fixed scalar types; {type_name!r} is unsupported")


def _ts_sample(type_name: str) -> str:
    if type_name == "bool":
        return "false"
    if type_name in ("u64", "i64"):
        return "0n"
    if type_name in ("pubkey", "publicKey"):
        return "new Uint8Array(32)"
    return "0"


def _require_fixed(manifest: dict) -> None:
    for ix in manifest["instructions"]:
        for arg in ix.get("args") or []:
            if arg.get("variable") or arg["type"] not in set(_PACK) | {"pubkey", "publicKey"}:
                raise AnchorIdlError(
                    f"client-gen cannot pack argument {ix['name']}.{arg['name']} "
                    f"of type {arg['type']}")
        if ix.get("bytes") is None:
            raise AnchorIdlError(
                f"instruction {ix['name']} has a variable-length encoding")


def _arg_offset(manifest: dict, ix: dict, arg: dict, fallback: int) -> int:
    if is_rootbit_manifest(manifest) and isinstance(arg.get("offset"), int):
        return arg["offset"]
    return fallback


def _pack_prefix_len(manifest: dict) -> int:
    return 0 if is_rootbit_manifest(manifest) else 8


def emit_cpi_rs(manifest: dict) -> str:
    manifest = validate_manifest(manifest)
    _require_fixed(manifest)
    rootbit = is_rootbit_manifest(manifest)
    disc_len = 0 if rootbit else 8
    origin = "rootbit-abi-1" if rootbit else "crust/anchor-abi/v1"
    lines = [
        f"//! no_std CPI helpers generated from {origin}.",
        "//! Compatible with solana-program / Anchor CPI: pack bytes and metas only.",
        "",
        f'pub const PROGRAM_NAME: &str = "{manifest["program"]}";',
        f"pub const DISCRIMINATOR_LEN: usize = {disc_len};",
        "",
        "#[derive(Clone, Copy, Debug, Eq, PartialEq)]",
        "pub struct AccountMeta {",
        "    pub pubkey: [u8; 32],",
        "    pub is_signer: bool,",
        "    pub is_writable: bool,",
        "}",
        "",
        "#[derive(Clone, Copy, Debug, Eq, PartialEq)]",
        "pub enum CpiError {",
        "    BufferTooSmall,",
        "    AccountCount,",
        "}",
        "",
    ]
    for ix in manifest["instructions"]:
        rust = _ident(ix.get("rustName") or ix["name"])
        disc = disc_list(ix["discriminator"])
        size = ix["bytes"]
        if not rootbit:
            lines.append(
                f"pub const {rust.upper()}_DISCRIMINATOR: [u8; 8] = ["
                + ", ".join(str(b) for b in disc) + "];"
            )
        lines.append(f"pub const {rust.upper()}_IX_LEN: usize = {size};")
        lines.append("")
        args = ix.get("args") or []
        params = ", ".join(f"{_ident(a['name'])}: {_rust_ty(a['type'])}" for a in args)
        if params:
            params = ", " + params
        lines.append(
            f"pub fn pack_{rust}(out: &mut [u8]{params}) -> Result<usize, CpiError> {{"
        )
        lines.append(f"    if out.len() < {rust.upper()}_IX_LEN {{ return Err(CpiError::BufferTooSmall); }}")
        if not rootbit:
            lines.append(f"    out[..8].copy_from_slice(&{rust.upper()}_DISCRIMINATOR);")
        offset = _pack_prefix_len(manifest)
        for arg in args:
            name = _ident(arg["name"])
            ty = arg["type"]
            offset = _arg_offset(manifest, ix, arg, offset)
            if ty == "bool":
                lines.append(f"    out[{offset}] = if {name} {{ 1 }} else {{ 0 }};")
                offset += 1
            elif ty in ("pubkey", "publicKey"):
                lines.append(f"    out[{offset}..{offset + 32}].copy_from_slice(&{name});")
                offset += 32
            else:
                width = _PACK[ty][2]
                lines.append(
                    f"    out[{offset}..{offset + width}].copy_from_slice(&{name}.to_le_bytes());"
                )
                offset += width
        lines.append(f"    Ok({rust.upper()}_IX_LEN)")
        lines.append("}")
        lines.append("")
        accounts = ix.get("accounts") or []
        meta_params = ", ".join(f"{_ident(a['name'])}: [u8; 32]" for a in accounts)
        lines.append(
            f"pub fn {rust}_metas({meta_params}) -> Result<[AccountMeta; {len(accounts)}], CpiError> {{"
        )
        lines.append(f"    Ok([")
        for account in accounts:
            lines.append(
                "        AccountMeta { "
                f"pubkey: {_ident(account['name'])}, "
                f"is_signer: {str(bool(account.get('isSigner'))).lower()}, "
                f"is_writable: {str(bool(account.get('isWritable'))).lower()} "
                "},"
            )
        lines.append("    ])")
        lines.append("}")
        lines.append("")
    if manifest.get("errors"):
        lines.append("pub fn error_name(code: u32) -> Option<&'static str> {")
        lines.append("    match code {")
        for err in manifest["errors"]:
            lines.append(f'        {err["code"]} => Some("{err["name"]}"),')
        lines.append("        _ => None,")
        lines.append("    }")
        lines.append("}")
        lines.append("")
    else:
        lines.append("pub fn error_name(code: u32) -> Option<&'static str> {")
        lines.append("    let _ = code;")
        lines.append("    None")
        lines.append("}")
        lines.append("")
    return "\n".join(lines)


def emit_lib_rs(manifest: dict) -> str:
    manifest = validate_manifest(manifest)
    _require_fixed(manifest)
    origin = "rootbit-abi-1" if is_rootbit_manifest(manifest) else "crust/anchor-abi/v1"
    encoding = (
        "Encoding matches the packed Rootbit input layout."
        if is_rootbit_manifest(manifest)
        else "Encoding matches the Anchor discriminator and Borsh layout."
    )
    lines = [
        f"//! Typed client generated from {origin}.",
        f"//! {encoding}",
        "//! This crate does not sign, talk to RPC, or deploy.",
        "",
        "pub mod cpi;",
        "",
        "pub use cpi::AccountMeta;",
        "",
        f'pub const PROGRAM_NAME: &str = "{manifest["program"]}";',
        "",
        "#[derive(Clone, Debug, Eq, PartialEq)]",
        "pub struct Instruction {",
        "    pub program_id: [u8; 32],",
        "    pub accounts: Vec<AccountMeta>,",
        "    pub data: Vec<u8>,",
        "}",
        "",
        "#[derive(Clone, Copy, Debug, Eq, PartialEq)]",
        "pub enum ClientError {",
        "    AccountCount,",
        "    Encode,",
        "}",
        "",
    ]
    for ix in manifest["instructions"]:
        rust = _ident(ix.get("rustName") or ix["name"])
        pascal = _pascal(rust)
        args = ix.get("args") or []
        accounts = ix.get("accounts") or []
        lines.append("#[derive(Clone, Copy, Debug, Eq, PartialEq)]")
        lines.append(f"pub struct {pascal}Args {{")
        if args:
            for arg in args:
                lines.append(f"    pub {_ident(arg['name'])}: {_rust_ty(arg['type'])},")
        else:
            lines.append("    pub _unused: (),")
        lines.append("}")
        lines.append("")
        arg_param = f"args: &{pascal}Args" if args else f"_args: &{pascal}Args"
        acc_params = ", ".join(f"{_ident(a['name'])}: [u8; 32]" for a in accounts)
        comma = ", " if acc_params else ""
        lines.append(
            f"pub fn {rust}_instruction(program_id: [u8; 32]{comma}{acc_params}, {arg_param}) "
            "-> Result<Instruction, ClientError> {"
        )
        lines.append(f"    let mut data = [0u8; cpi::{rust.upper()}_IX_LEN];")
        pack_args = "".join(f", args.{_ident(a['name'])}" for a in args)
        lines.append(
            f"    cpi::pack_{rust}(&mut data{pack_args}).map_err(|_| ClientError::Encode)?;"
        )
        if accounts:
            meta_args = ", ".join(_ident(a["name"]) for a in accounts)
            lines.append(
                f"    let metas = cpi::{rust}_metas({meta_args}).map_err(|_| ClientError::AccountCount)?;"
            )
            lines.append("    Ok(Instruction { program_id, accounts: metas.to_vec(), data: data.to_vec() })")
        else:
            lines.append("    Ok(Instruction { program_id, accounts: Vec::new(), data: data.to_vec() })")
        lines.append("}")
        lines.append("")
    lines.append("pub fn decode_custom_error(code: u32) -> Option<&'static str> {")
    lines.append("    cpi::error_name(code)")
    lines.append("}")
    lines.append("")
    # tests
    first = manifest["instructions"][0]
    rust = _ident(first.get("rustName") or first["name"])
    lines += [
        "#[cfg(test)]",
        "mod tests {",
        "    use super::*;",
        "",
        "    #[test]",
        "    fn first_instruction_starts_with_discriminator() {",
        f"        let mut data = [0u8; cpi::{rust.upper()}_IX_LEN];",
    ]
    args = first.get("args") or []
    zeros = []
    for arg in args:
        ty = arg["type"]
        if ty == "bool":
            zeros.append("false")
        elif ty in ("pubkey", "publicKey"):
            zeros.append("[0u8; 32]")
        else:
            zeros.append("0")
    pack = "".join(f", {z}" for z in zeros)
    lines.append(f"        cpi::pack_{rust}(&mut data{pack}).unwrap();")
    if is_rootbit_manifest(manifest):
        lines.append(f"        assert_eq!(data.len(), cpi::{rust.upper()}_IX_LEN);")
        lines.append("        assert_eq!(cpi::DISCRIMINATOR_LEN, 0);")
    else:
        lines.append(f"        assert_eq!(&data[..8], &cpi::{rust.upper()}_DISCRIMINATOR);")
        lines.append(f"        assert_eq!(data.len(), cpi::{rust.upper()}_IX_LEN);")
    lines.append("    }")
    lines.append("}")
    lines.append("")
    return "\n".join(lines)


def emit_cpi_crate(manifest: dict) -> str:
    """Standalone no_std crate root for CPI helpers."""
    body = emit_cpi_rs(manifest)
    return "#![no_std]\n#![allow(dead_code)]\n" + body


def emit_ts(manifest: dict) -> str:
    manifest = validate_manifest(manifest)
    _require_fixed(manifest)
    abi_json = json.dumps(manifest, indent=2)
    origin = "rootbit-abi-1" if is_rootbit_manifest(manifest) else "crust/anchor-abi/v1"
    lines = [
        f"// Generated from {origin} by crust client-gen. Do not edit.",
        f"export const ABI = {abi_json} as const;",
        "",
        "export type AccountMeta = {",
        "  address: string;",
        "  isSigner: boolean;",
        "  isWritable: boolean;",
        "};",
        "",
        "export type Instruction = {",
        "  programId: string;",
        "  accounts: AccountMeta[];",
        "  data: Uint8Array;",
        "};",
        "",
        "function writeU64(out: Uint8Array, offset: number, value: bigint): void {",
        "  if (value < 0n || value > 0xffffffffffffffffn) {",
        '    throw new Error("u64 out of range");',
        "  }",
        "  let n = value;",
        "  for (let i = 0; i < 8; i++) {",
        "    out[offset + i] = Number(n & 0xffn);",
        "    n >>= 8n;",
        "  }",
        "}",
        "",
        "function writeUint(out: Uint8Array, offset: number, value: number, bytes: number): void {",
        "  let n = value >>> 0;",
        "  for (let i = 0; i < bytes; i++) {",
        "    out[offset + i] = n & 0xff;",
        "    n >>>= 8;",
        "  }",
        "}",
        "",
        "function writePubkey(out: Uint8Array, offset: number, value: Uint8Array): void {",
        "  if (value.length !== 32) {",
        '    throw new Error("pubkey must be 32 bytes");',
        "  }",
        "  out.set(value, offset);",
        "}",
        "",
    ]
    for ix in manifest["instructions"]:
        rust = ix.get("rustName") or ix["name"]
        camel = _camel(rust)
        pascal = _pascal(rust)
        args = ix.get("args") or []
        accounts = ix.get("accounts") or []
        disc = disc_list(ix["discriminator"])
        size = ix["bytes"]
        lines.append(f"export type {pascal}Args = {{")
        for arg in args:
            lines.append(f"  {_camel(arg['name'])}: {_ts_ty(arg['type'])};")
        lines.append("};")
        lines.append("")
        acc_fields = ", ".join(f"{_ts_account(a['name'])}: string" for a in accounts)
        arg_sig = f"args: {pascal}Args" if args else "args: Record<string, never> = {}"
        lines.append(
            f"export function {camel}Instruction(programId: string"
            + (f", accounts: {{ {acc_fields} }}" if accounts else "")
            + f", {arg_sig}): Instruction {{"
        )
        lines.append(f"  const data = new Uint8Array({size});")
        if not is_rootbit_manifest(manifest):
            lines.append(
                "  data.set([" + ", ".join(str(b) for b in disc) + "], 0);"
            )
        offset = _pack_prefix_len(manifest)
        for arg in args:
            name = _camel(arg["name"])
            ty = arg["type"]
            offset = _arg_offset(manifest, ix, arg, offset)
            if ty == "bool":
                lines.append(f"  data[{offset}] = args.{name} ? 1 : 0;")
                offset += 1
            elif ty in ("u64",):
                lines.append(f"  writeU64(data, {offset}, args.{name});")
                offset += 8
            elif ty in ("i64",):
                lines.append(f"  writeU64(data, {offset}, BigInt.asUintN(64, args.{name}));")
                offset += 8
            elif ty in ("pubkey", "publicKey"):
                lines.append(f"  writePubkey(data, {offset}, args.{name});")
                offset += 32
            elif ty in _PACK:
                width = _PACK[ty][2]
                lines.append(f"  writeUint(data, {offset}, Number(args.{name}), {width});")
                offset += width
            else:
                raise AnchorIdlError(f"TS encoder cannot pack {ty}")
        lines.append("  return {")
        lines.append("    programId,")
        if accounts:
            lines.append("    accounts: [")
            for account in accounts:
                lines.append(
                    "      { "
                    f"address: accounts.{_ts_account(account['name'])}, "
                    f"isSigner: {str(bool(account.get('isSigner'))).lower()}, "
                    f"isWritable: {str(bool(account.get('isWritable'))).lower()} "
                    "},"
                )
            lines.append("    ],")
        else:
            lines.append("    accounts: [],")
        lines.append("    data,")
        lines.append("  };")
        lines.append("}")
        lines.append("")
    if manifest.get("errors"):
        lines.append("export function decodeCustomError(code: number): string | undefined {")
        lines.append("  switch (code) {")
        for err in manifest["errors"]:
            lines.append(f'    case {err["code"]}: return "{err["name"]}";')
        lines.append("    default: return undefined;")
        lines.append("  }")
        lines.append("}")
        lines.append("")
    return "\n".join(lines)


def emit_ts_test(manifest: dict) -> str:
    first = manifest["instructions"][0]
    rust = first.get("rustName") or first["name"]
    camel = _camel(rust)
    pascal = _pascal(rust)
    args = first.get("args") or []
    accounts = first.get("accounts") or []
    arg_obj = ", ".join(
        f"{_camel(a['name'])}: {_ts_sample(a['type'])}" for a in args
    )
    acc_obj = ", ".join(f'{_ts_account(a["name"])}: "11111111111111111111111111111111"' for a in accounts)
    call = f"{camel}Instruction(\"prog\""
    if accounts:
        call += f", {{ {acc_obj} }}"
    if args:
        call += f", {{ {arg_obj} }}"
    call += ")"
    disc = disc_list(first["discriminator"])
    if is_rootbit_manifest(manifest):
        check = f"""if (ix.data.length !== {first["bytes"]}) {{
  throw new Error("instruction length");
}}
"""
        first_arg = (first.get("args") or [None])[0]
        if first_arg and first_arg.get("type") == "u64":
            check += """const view = new DataView(ix.data.buffer, ix.data.byteOffset, ix.data.byteLength);
if (view.getBigUint64(0, true) !== 0n) {
  throw new Error("packed input mismatch");
}
"""
    else:
        check = f"""const disc = [{", ".join(str(b) for b in disc)}];
if (ix.data.length !== {first["bytes"]}) {{
  throw new Error("instruction length");
}}
for (let i = 0; i < 8; i++) {{
  if (ix.data[i] !== disc[i]) throw new Error("discriminator mismatch");
}}
"""
    return f"""// Runtime check for the generated TypeScript client.
import {{ {camel}Instruction }} from "./client.ts";

const ix = {call};
{check}console.log("{manifest["program"]} {pascal} client ok");
"""


def crate_name(program: str) -> str:
    return _ident(program).replace("_", "-").lower() + "-client"


def write_clients(manifest: dict, out_dir: Path, force: bool = False) -> dict[str, Path]:
    manifest = validate_manifest(manifest)
    _require_fixed(manifest)
    out_dir.mkdir(parents=True, exist_ok=True)
    rust_dir = out_dir / "rust"
    ts_dir = out_dir / "ts"
    cpi_dir = out_dir / "cpi"
    files = {
        "abi": out_dir / "abi.json",
        "rust_manifest": rust_dir / "Cargo.toml",
        "rust_lib": rust_dir / "src" / "lib.rs",
        "rust_cpi": rust_dir / "src" / "cpi.rs",
        "cpi_manifest": cpi_dir / "Cargo.toml",
        "cpi_lib": cpi_dir / "src" / "lib.rs",
        "ts_client": ts_dir / "client.ts",
        "ts_test": ts_dir / "client.test.ts",
        "readme": out_dir / "README.md",
    }
    if not force:
        existing = [str(p) for p in files.values() if p.exists()]
        if existing:
            raise AnchorIdlError("refusing to overwrite existing files: " + ", ".join(existing))
    (rust_dir / "src").mkdir(parents=True, exist_ok=True)
    (cpi_dir / "src").mkdir(parents=True, exist_ok=True)
    ts_dir.mkdir(parents=True, exist_ok=True)
    name = crate_name(manifest["program"])
    files["abi"].write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    files["rust_manifest"].write_text(
        f"""[package]
name = "{name}"
version = "0.1.0"
edition = "2021"
publish = false

[lib]
path = "src/lib.rs"
""",
        encoding="utf-8",
    )
    files["rust_lib"].write_text(emit_lib_rs(manifest), encoding="utf-8")
    files["rust_cpi"].write_text(emit_cpi_rs(manifest), encoding="utf-8")
    files["cpi_manifest"].write_text(
        f"""[package]
name = "{name}-cpi"
version = "0.1.0"
edition = "2021"
publish = false

[lib]
path = "src/lib.rs"
crate-type = ["lib"]
""",
        encoding="utf-8",
    )
    files["cpi_lib"].write_text(emit_cpi_crate(manifest), encoding="utf-8")
    files["ts_client"].write_text(emit_ts(manifest), encoding="utf-8")
    files["ts_test"].write_text(emit_ts_test(manifest), encoding="utf-8")
    files["readme"].write_text(
        f"""# `{manifest["program"]}` generated clients

Generated by `crust client-gen` from `{manifest.get("origin") or SCHEMA}`.

| Path | Role |
| --- | --- |
| `abi.json` | Source ABI |
| `rust/` | Typed std client; `cargo test` |
| `cpi/` | `no_std` CPI helper crate; `cargo check` |
| `ts/` | TypeScript encoder using `bigint` for `u64` |

These clients pack instruction bytes and account metas. They do not sign,
talk to RPC, or deploy.
""",
        encoding="utf-8",
    )
    return files
