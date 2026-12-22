"""Adapt Rootbit ``rootbit-abi-1`` JSON into the Crust ABI manifest.

Rootbit emits a packed layout: instruction bytes are the declared inputs
at their offsets, and account data is the declared fields with no Anchor
discriminator. This module validates that layout and converts it into
``crust/anchor-abi/v1`` so ``crust idl-export`` and ``crust client-gen``
can consume the file directly. Native Rootbit packing is preserved on
the converted manifest (``wire.instructionDiscriminator`` is false).
"""
from __future__ import annotations

from typing import Any

from .anchor_idl import (
    DISCRIMINATOR_LEN,
    AnchorIdlError,
    account_discriminator,
    instruction_discriminator,
)

ROOTBIT_ABI_FORMAT = "rootbit-abi-1"

_TYPE_SIZES = {
    "bool": 1,
    "u8": 1, "i8": 1,
    "u16": 2, "i16": 2,
    "u32": 4, "i32": 4,
    "u64": 8, "i64": 8,
    "u128": 16, "i128": 16,
    "pubkey": 32, "publicKey": 32,
}


def looks_like_rootbit_abi(data: dict) -> bool:
    return isinstance(data, dict) and data.get("format") == ROOTBIT_ABI_FORMAT


def _require_ident(name: Any, what: str) -> str:
    if not isinstance(name, str) or not name:
        raise AnchorIdlError(f"{what} must be a non-empty string")
    if not name.replace("_", "").isalnum() or name[0].isdigit():
        raise AnchorIdlError(f"{what} {name!r} is not an identifier")
    return name


def _type_size(type_name: Any, what: str) -> int:
    if not isinstance(type_name, str) or type_name not in _TYPE_SIZES:
        raise AnchorIdlError(f"{what} has unsupported type {type_name!r}")
    return _TYPE_SIZES[type_name]


def _disc_entry(raw: bytes) -> dict:
    return {
        "bytes": list(raw),
        "hex": raw.hex(),
        "u64": int.from_bytes(raw, "little"),
    }


def _layout_fields(fields: Any, size: int | None, what: str) -> list[dict]:
    if fields is None:
        fields = []
    if not isinstance(fields, list):
        raise AnchorIdlError(f"{what} fields must be a list")
    out = []
    seen = set()
    for index, field in enumerate(fields):
        if not isinstance(field, dict):
            raise AnchorIdlError(f"{what} field {index} must be an object")
        name = _require_ident(field.get("name"), f"{what} field")
        if name in seen:
            raise AnchorIdlError(f"{what} repeats field {name!r}")
        seen.add(name)
        type_name = field.get("type")
        width = _type_size(type_name, f"{what}.{name}")
        offset = field.get("offset")
        if not isinstance(offset, int) or offset < 0:
            raise AnchorIdlError(f"{what}.{name} needs a non-negative offset")
        if size is not None and offset + width > size:
            raise AnchorIdlError(
                f"{what}.{name} at offset {offset} exceeds size {size}")
        out.append({
            "name": name,
            "type": "pubkey" if type_name == "publicKey" else type_name,
            "offset": offset,
            "bytes": width,
            "variable": False,
        })
    out.sort(key=lambda item: (item["offset"], item["name"]))
    return out


def validate_rootbit_abi(data: dict) -> dict:
    if not looks_like_rootbit_abi(data):
        raise AnchorIdlError(f"ABI format must be {ROOTBIT_ABI_FORMAT}")
    program = _require_ident(data.get("program"), "program")
    accounts = data.get("accounts")
    inputs = data.get("inputs")
    if not isinstance(accounts, list) or not accounts:
        raise AnchorIdlError("rootbit-abi-1 must declare a non-empty accounts array")
    if not isinstance(inputs, list):
        raise AnchorIdlError("rootbit-abi-1 must declare an inputs array")
    parsed_accounts = []
    seen_accounts = set()
    for index, account in enumerate(accounts):
        if not isinstance(account, dict):
            raise AnchorIdlError(f"account {index} must be an object")
        name = _require_ident(account.get("name"), "account")
        if name in seen_accounts:
            raise AnchorIdlError(f"duplicate account {name!r}")
        seen_accounts.add(name)
        size = account.get("size")
        if size is not None and (not isinstance(size, int) or size < 0):
            raise AnchorIdlError(f"account {name} size must be a non-negative integer")
        flags = account.get("flags") or []
        if not isinstance(flags, list) or not all(isinstance(flag, str) for flag in flags):
            raise AnchorIdlError(f"account {name} flags must be a list of strings")
        signer = bool(account.get("signer", "signer" in flags))
        writable = bool(account.get("writable", "mut" in flags or "writable" in flags))
        parsed_accounts.append({
            "name": name,
            "signer": signer,
            "writable": writable,
            "flags": list(flags),
            "address": account.get("address"),
            "size": size,
            "fields": _layout_fields(account.get("fields"), size, f"account {name}"),
        })
    parsed_inputs = _layout_fields(inputs, data.get("instructionBytes"), "inputs")
    instruction_bytes = data.get("instructionBytes")
    if instruction_bytes is None:
        if parsed_inputs:
            last = parsed_inputs[-1]
            instruction_bytes = last["offset"] + last["bytes"]
        else:
            instruction_bytes = 0
    if not isinstance(instruction_bytes, int) or instruction_bytes < 0:
        raise AnchorIdlError("instructionBytes must be a non-negative integer")
    for item in parsed_inputs:
        if item["offset"] + item["bytes"] > instruction_bytes:
            raise AnchorIdlError(
                f"input {item['name']} exceeds instructionBytes {instruction_bytes}")
    return {
        "format": ROOTBIT_ABI_FORMAT,
        "program": program,
        "accounts": parsed_accounts,
        "inputs": parsed_inputs,
        "instructionBytes": instruction_bytes,
        "pdas": data.get("pdas") or [],
        "errors": data.get("errors") or {},
    }


def rootbit_abi_to_manifest(data: dict) -> dict:
    """Convert a validated ``rootbit-abi-1`` object into ``crust/anchor-abi/v1``."""
    abi = validate_rootbit_abi(data)
    program = abi["program"]
    ix_name = program
    ix_disc = instruction_discriminator(ix_name)
    accounts = []
    ix_accounts = []
    for account in abi["accounts"]:
        acc_disc = account_discriminator(account["name"])
        accounts.append({
            "name": account["name"],
            "kind": "struct",
            "bytes": account["size"],
            "variable": False,
            "discriminator": _disc_entry(acc_disc),
            "fields": account["fields"],
            "signer": account["signer"],
            "writable": account["writable"],
            "flags": account["flags"],
            "rootbitSize": account["size"],
        })
        ix_accounts.append({
            "name": account["name"],
            "isSigner": account["signer"],
            "isWritable": account["writable"],
            **({"address": account["address"]} if account.get("address") else {}),
        })
    args = []
    for item in abi["inputs"]:
        args.append({
            "name": item["name"],
            "type": item["type"],
            "offset": item["offset"],
            "bytes": item["bytes"],
            "variable": False,
        })
    errors = []
    raw_errors = abi.get("errors") or {}
    if isinstance(raw_errors, dict):
        for name, code in raw_errors.items():
            if isinstance(code, int):
                errors.append({"name": str(name), "code": code, "msg": str(name)})
    elif isinstance(raw_errors, list):
        for index, item in enumerate(raw_errors):
            if isinstance(item, dict) and "name" in item:
                errors.append({
                    "name": item["name"],
                    "code": item.get("code", index),
                    "msg": item.get("msg") or item["name"],
                })
    return {
        "schema": "crust/anchor-abi/v1",
        "origin": ROOTBIT_ABI_FORMAT,
        "program": program,
        "version": "0.1.0",
        "address": None,
        "idlSpec": "rootbit-abi-1",
        "byteOrder": "little",
        "wire": {
            "instructionDiscriminator": False,
            "accountDiscriminator": False,
            "instructionBytes": abi["instructionBytes"],
        },
        "discriminator": {
            "bytes": DISCRIMINATOR_LEN,
            "instructionPrefix": "global:",
            "accountPrefix": "account:",
            "eventPrefix": "event:",
            "note": (
                "Anchor/Codama mapping only. Native Rootbit instruction data "
                "is packed inputs with no leading discriminator."
            ),
        },
        "customErrorOffset": 0,
        "instructions": [
            {
                "name": ix_name,
                "rustName": ix_name,
                "preimage": f"global:{ix_name}",
                "discriminator": _disc_entry(ix_disc),
                "bytes": abi["instructionBytes"],
                "accounts": ix_accounts,
                "args": args,
                "docs": [
                    "Mapped from rootbit-abi-1. Native Rootbit instruction "
                    "bytes are the packed inputs; there is no leading "
                    "Anchor discriminator.",
                ],
            }
        ],
        "accounts": accounts,
        "types": [],
        "events": [],
        "errors": errors,
        "pdas": abi.get("pdas") or [],
        "rootbit": abi,
    }


def is_rootbit_manifest(manifest: dict) -> bool:
    return (
        isinstance(manifest, dict)
        and (
            manifest.get("origin") == ROOTBIT_ABI_FORMAT
            or manifest.get("idlSpec") == ROOTBIT_ABI_FORMAT
            or (isinstance(manifest.get("wire"), dict)
                and manifest["wire"].get("instructionDiscriminator") is False)
        )
    )
