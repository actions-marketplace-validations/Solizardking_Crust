"""Adapt Rootbit ``rootbit-abi-1`` JSON into the Crust ABI manifest.

Rootbit emits a packed layout: instruction bytes are the declared inputs
at their offsets, and account data is the declared fields with no Anchor
discriminator. This module validates that layout and converts it into
``crust/anchor-abi/v1`` so ``crust idl-export`` and ``crust client-gen``
can consume the file directly. Native Rootbit packing is preserved on
the converted manifest (``wire.instructionDiscriminator`` is false).
"""
from __future__ import annotations

import re
from typing import Any

from .anchor_idl import (
    DISCRIMINATOR_LEN,
    AnchorIdlError,
    account_discriminator,
    instruction_discriminator,
)

ROOTBIT_ABI_FORMAT = "rootbit-abi-1"
ROOTBIT_ABI_PROFILES = ("compat", "abi-1.0")

_ABI10_IDENT_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")
_ABI10_TOP_KEYS = frozenset({
    "format", "program", "instructionBytes", "pdas", "errors", "inputs", "accounts",
})
_ABI10_TOP_REQUIRED = frozenset({
    "format", "program", "instructionBytes", "inputs", "accounts",
})
_ABI10_ENTRY_KEYS = frozenset({"name", "offset", "type"})
_ABI10_ACCOUNT_KEYS = frozenset({
    "name", "signer", "writable", "address", "fields", "size", "flags",
})
_ABI10_ACCOUNT_REQUIRED = frozenset({"name", "signer", "writable"})
_ABI10_FLAGS = frozenset({"signer", "mut", "owned"})
_ABI10_RESERVED_FIELD_NAMES = frozenset({"owner", "key"})
_ABI10_TYPE_SIZES = {"u8": 1, "u64": 8, "pubkey": 32}
_ABI10_MAX_BYTES = 32767
_ABI10_MAX_ACCOUNTS = 32
_ABI10_MIN_ERROR_CODE = 16
_ABI10_MAX_ERROR_CODE = 2147483647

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


def _normalize_profile(profile: str | None) -> str:
    if profile is None:
        return "compat"
    if not isinstance(profile, str):
        raise AnchorIdlError(
            f"unknown rootbit ABI profile {profile!r}; use compat or abi-1.0")
    normalized = profile.strip().lower()
    if normalized not in ROOTBIT_ABI_PROFILES:
        raise AnchorIdlError(
            f"unknown rootbit ABI profile {profile!r}; use compat or abi-1.0")
    return normalized


def _require_abi10_ident(val: Any, what: str) -> str:
    if not isinstance(val, str) or not _ABI10_IDENT_RE.fullmatch(val):
        raise AnchorIdlError(
            f"{what} {val!r} must be an ASCII identifier matching [A-Za-z_][A-Za-z0-9_]*")
    return val


def _require_abi10_int(val: Any, what: str, *, minimum: int = 0, maximum: int | None = None) -> int:
    if type(val) is not int:
        raise AnchorIdlError(f"{what} must be an integer, got {type(val).__name__}")
    if val < minimum:
        raise AnchorIdlError(f"{what} must be >= {minimum}, got {val}")
    if maximum is not None and val > maximum:
        raise AnchorIdlError(f"{what} must be <= {maximum}, got {val}")
    return val


def _validate_abi10_entries(
    raw_entries: Any,
    what: str,
    *,
    limit: int | None,
    reserved_names: frozenset[str] = frozenset(),
) -> tuple[list[dict], int]:
    if not isinstance(raw_entries, list):
        raise AnchorIdlError(f"{what} must be an array")
    entries = []
    seen: set[str] = set()
    for index, item in enumerate(raw_entries):
        label = f"{what}[{index}]"
        if not isinstance(item, dict):
            raise AnchorIdlError(f"{label} must be an object")
        keys = set(item.keys())
        missing = _ABI10_ENTRY_KEYS - keys
        extra = keys - _ABI10_ENTRY_KEYS
        if missing:
            raise AnchorIdlError(f"{label} missing required key(s): {sorted(missing)}")
        if extra:
            raise AnchorIdlError(f"{label} has unexpected key(s): {sorted(extra)}")
        name = _require_abi10_ident(item["name"], f"{label}.name")
        if name in reserved_names:
            raise AnchorIdlError(f"{label}.name {name!r} is reserved")
        if name in seen:
            raise AnchorIdlError(f"{what} repeats name {name!r}")
        seen.add(name)
        type_name = item["type"]
        if not isinstance(type_name, str) or type_name not in _ABI10_TYPE_SIZES:
            raise AnchorIdlError(
                f"{what}.{name} has unsupported abi-1.0 type {type_name!r}; "
                "allowed types are u8, u64, pubkey")
        width = _ABI10_TYPE_SIZES[type_name]
        offset = _require_abi10_int(item["offset"], f"{what}.{name}.offset", minimum=0)
        entries.append({
            "name": name,
            "type": type_name,
            "offset": offset,
            "bytes": width,
            "variable": False,
        })
    entries.sort(key=lambda item: item["offset"])
    end = 0
    for item in entries:
        if item["offset"] < end:
            raise AnchorIdlError(
                f"{what}.{item['name']} at offset {item['offset']} overlaps previous region ending at {end}")
        end = item["offset"] + item["bytes"]
        if limit is not None and end > limit:
            raise AnchorIdlError(
                f"{what}.{item['name']} at offset {item['offset']} (len {item['bytes']}) "
                f"exceeds limit {limit}")
    return entries, end


def validate_rootbit_abi_1_0(data: Any) -> dict:
    """Strictly validate a ``rootbit-abi-1`` native profile 1.0 manifest."""
    if not isinstance(data, dict):
        raise AnchorIdlError("rootbit-abi-1 manifest must be a JSON object")
    keys = set(data.keys())
    missing = _ABI10_TOP_REQUIRED - keys
    extra = keys - _ABI10_TOP_KEYS
    if missing:
        raise AnchorIdlError(
            f"rootbit-abi-1 missing required top-level key(s): {sorted(missing)}")
    if extra:
        raise AnchorIdlError(
            f"rootbit-abi-1 has unexpected top-level key(s): {sorted(extra)}")
    if data["format"] != ROOTBIT_ABI_FORMAT:
        raise AnchorIdlError(
            f"rootbit-abi-1 format must be {ROOTBIT_ABI_FORMAT!r}, got {data['format']!r}")
    program = _require_abi10_ident(data["program"], "program")
    instruction_bytes = _require_abi10_int(
        data["instructionBytes"], "instructionBytes", minimum=0, maximum=_ABI10_MAX_BYTES)

    pdas: list = []
    if "pdas" in data:
        raw_pdas = data["pdas"]
        if not isinstance(raw_pdas, list) or len(raw_pdas) != 0:
            raise AnchorIdlError("rootbit-abi-1 pdas must be an empty array")
        pdas = []

    errors: dict[str, int] = {}
    if "errors" in data:
        raw_errors = data["errors"]
        if not isinstance(raw_errors, dict):
            raise AnchorIdlError("rootbit-abi-1 errors must be an object mapping names to codes")
        seen_codes: set[int] = set()
        for err_name, code in raw_errors.items():
            _require_abi10_ident(err_name, "error name")
            validated_code = _require_abi10_int(
                code,
                f"errors.{err_name}",
                minimum=_ABI10_MIN_ERROR_CODE,
                maximum=_ABI10_MAX_ERROR_CODE,
            )
            if validated_code in seen_codes:
                raise AnchorIdlError(f"rootbit-abi-1 errors repeats code {validated_code}")
            seen_codes.add(validated_code)
            errors[err_name] = validated_code

    parsed_inputs, _ = _validate_abi10_entries(
        data["inputs"], "inputs", limit=instruction_bytes)
    input_names = {item["name"] for item in parsed_inputs}

    raw_accounts = data["accounts"]
    if not isinstance(raw_accounts, list):
        raise AnchorIdlError("rootbit-abi-1 accounts must be an array")
    if len(raw_accounts) > _ABI10_MAX_ACCOUNTS:
        raise AnchorIdlError(
            f"rootbit-abi-1 accounts length {len(raw_accounts)} exceeds maximum {_ABI10_MAX_ACCOUNTS}")
    parsed_accounts = []
    account_names: set[str] = set()
    for index, account in enumerate(raw_accounts):
        label = f"accounts[{index}]"
        if not isinstance(account, dict):
            raise AnchorIdlError(f"{label} must be an object")
        akeys = set(account.keys())
        amissing = _ABI10_ACCOUNT_REQUIRED - akeys
        aextra = akeys - _ABI10_ACCOUNT_KEYS
        if amissing:
            raise AnchorIdlError(f"{label} missing required key(s): {sorted(amissing)}")
        if aextra:
            raise AnchorIdlError(f"{label} has unexpected key(s): {sorted(aextra)}")
        name = _require_abi10_ident(account["name"], f"{label}.name")
        if name in account_names:
            raise AnchorIdlError(f"duplicate account {name!r}")
        account_names.add(name)
        signer = account["signer"]
        if type(signer) is not bool:
            raise AnchorIdlError(f"account {name} signer must be a boolean")
        writable = account["writable"]
        if type(writable) is not bool:
            raise AnchorIdlError(f"account {name} writable must be a boolean")
        if "address" in account and account["address"] is not None:
            raise AnchorIdlError(
                f"account {name} address must be null or absent in abi-1.0, got {account['address']!r}")
        size: int | None = None
        if "size" in account:
            raw_size = account["size"]
            if raw_size is None:
                size = None
            else:
                size = _require_abi10_int(
                    raw_size, f"account {name} size", minimum=0, maximum=_ABI10_MAX_BYTES)
        flags: list[str] = []
        if "flags" in account:
            raw_flags = account["flags"]
            if not isinstance(raw_flags, list):
                raise AnchorIdlError(f"account {name} flags must be an array")
            seen_flags: set[str] = set()
            for flag in raw_flags:
                if not isinstance(flag, str) or flag not in _ABI10_FLAGS:
                    raise AnchorIdlError(
                        f"account {name} has unsupported flag {flag!r}; "
                        "allowed flags are signer, mut, owned")
                if flag in seen_flags:
                    raise AnchorIdlError(f"account {name} repeats flag {flag!r}")
                seen_flags.add(flag)
            if ("mut" in seen_flags) != writable:
                raise AnchorIdlError(
                    f"account {name} flag 'mut' disagrees with writable={writable}")
            if ("signer" in seen_flags) != signer:
                raise AnchorIdlError(
                    f"account {name} flag 'signer' disagrees with signer={signer}")
            flags = list(raw_flags)
        parsed_fields: list[dict] = []
        fields_end = 0
        if "fields" in account:
            parsed_fields, fields_end = _validate_abi10_entries(
                account["fields"],
                f"account {name}.fields",
                limit=None,
                reserved_names=_ABI10_RESERVED_FIELD_NAMES,
            )
        if parsed_fields:
            if type(size) is not int or fields_end > size:
                raise AnchorIdlError(
                    f"account {name} with fields ending at {fields_end} requires integer size >= {fields_end}, "
                    f"got {size!r}")
        elif size not in (None, 0):
            raise AnchorIdlError(
                f"account {name} with no fields requires size to be absent, null, or 0, got {size!r}")
        parsed_accounts.append({
            "name": name,
            "signer": signer,
            "writable": writable,
            "flags": flags,
            "address": None,
            "size": size,
            "fields": parsed_fields,
        })

    overlap = sorted(account_names & input_names)
    if overlap:
        raise AnchorIdlError(
            f"rootbit-abi-1 account and input names must be disjoint, found overlap: {overlap}")

    return {
        "format": ROOTBIT_ABI_FORMAT,
        "program": program,
        "accounts": parsed_accounts,
        "inputs": parsed_inputs,
        "instructionBytes": instruction_bytes,
        "pdas": pdas,
        "errors": errors,
    }


def validate_rootbit_abi(data: dict, profile: str | None = None) -> dict:
    if _normalize_profile(profile) == "abi-1.0":
        return validate_rootbit_abi_1_0(data)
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


def rootbit_abi_to_manifest(data: dict, profile: str | None = None) -> dict:
    """Convert a validated ``rootbit-abi-1`` object into ``crust/anchor-abi/v1``."""
    abi = validate_rootbit_abi(data, profile=profile)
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
