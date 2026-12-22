"""Export a Crust ABI manifest as Anchor IDL JSON or a Codama root node.

The importer in ``compiler.anchor_idl`` recovers ``crust/anchor-abi/v1``.
This module closes the round-trip: the same discriminators, account
layouts, instruction arguments, and 6000+ error codes are written back
as Anchor 0.30+ IDL and as a Codama ``rootNode`` that Codama clients can
consume.
"""
from __future__ import annotations

import json
import re
from typing import Any

from .abi_manifest import SCHEMA, disc_list, validate_manifest
from .anchor_idl import ANCHOR_CUSTOM_ERROR_OFFSET, AnchorIdlError
from .rootbit_abi import is_rootbit_manifest

CODAMA_VERSION = "1.3.0"
_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_ARRAY = re.compile(r"^\[(.+); (\d+)\]$")
_GENERIC = re.compile(r"^(option|coption|vec)<(.+)>$")

_PRIMITIVES = {
    "bool", "u8", "i8", "u16", "i16", "u32", "i32", "f32",
    "u64", "i64", "f64", "u128", "i128", "u256", "i256",
    "pubkey", "bytes", "string",
}


def _camel(name: str) -> str:
    parts = [p for p in re.split(r"[^A-Za-z0-9]+", name) if p]
    if not parts:
        return name
    head, *tail = parts
    if head[:1].isupper() and "_" not in name:
        return name[0].lower() + name[1:] if name[0].isupper() and name[1:2].islower() else name
    return head[:1].lower() + head[1:] + "".join(p[:1].upper() + p[1:] for p in tail)


def _pascal(name: str) -> str:
    camel = _camel(name)
    return camel[:1].upper() + camel[1:] if camel else name


def anchor_type(type_name: str) -> Any:
    """Turn a recovered ABI type string back into an Anchor IDL type."""
    if not isinstance(type_name, str) or not type_name:
        raise AnchorIdlError(f"unsupported ABI type {type_name!r}")
    if type_name in _PRIMITIVES:
        return "pubkey" if type_name == "publicKey" else type_name
    array = _ARRAY.match(type_name)
    if array:
        return {"array": [anchor_type(array.group(1)), int(array.group(2))]}
    generic = _GENERIC.match(type_name)
    if generic:
        return {generic.group(1): anchor_type(generic.group(2))}
    if _IDENT.match(type_name):
        return {"defined": {"name": type_name}}
    raise AnchorIdlError(f"cannot export ABI type {type_name!r}")


def _instruction_account(account: dict) -> dict:
    entry = {
        "name": account["name"],
        "writable": bool(account.get("isWritable", account.get("writable", False))),
        "signer": bool(account.get("isSigner", account.get("signer", False))),
    }
    if account.get("optional"):
        entry["optional"] = True
    if account.get("address"):
        entry["address"] = account["address"]
    if account.get("pda"):
        entry["pda"] = account["pda"]
    return entry


def _require_structs(manifest: dict) -> None:
    """The manifest keeps only struct layouts, so other kinds cannot be exported."""
    for layout in manifest.get("types") or []:
        kind = layout.get("kind") or "struct"
        if kind != "struct":
            raise AnchorIdlError(
                f"cannot export {kind} type {layout['name']!r}: the ABI manifest "
                "does not record its definition")


def _fields(layout: dict) -> list[dict]:
    fields = []
    for field in layout.get("fields") or []:
        fields.append({
            "name": field["name"],
            "type": anchor_type(field["type"]),
        })
    return fields


def manifest_to_anchor_idl(manifest: dict) -> dict:
    """Emit a modern Anchor 0.30+ IDL from ``crust/anchor-abi/v1``."""
    manifest = validate_manifest(manifest)
    _require_structs(manifest)
    types = []
    accounts = []
    for account in manifest.get("accounts") or []:
        accounts.append({
            "name": account["name"],
            "discriminator": disc_list(account["discriminator"]),
        })
        types.append({
            "name": account["name"],
            "type": {"kind": "struct", "fields": _fields(account)},
        })
    account_names = {a["name"] for a in manifest.get("accounts") or []}
    for layout in manifest.get("types") or []:
        if layout["name"] in account_names:
            continue
        kind = layout.get("kind") or "struct"
        body: dict[str, Any] = {"kind": kind}
        if kind == "struct":
            body["fields"] = _fields(layout)
        types.append({"name": layout["name"], "type": body})

    instructions = []
    for ix in manifest["instructions"]:
        item = {
            "name": ix.get("rustName") or ix["name"],
            "discriminator": disc_list(ix["discriminator"]),
            "accounts": [_instruction_account(a) for a in ix.get("accounts") or []],
            "args": [
                {"name": arg["name"], "type": anchor_type(arg["type"])}
                for arg in ix.get("args") or []
            ],
        }
        if ix.get("docs"):
            item["docs"] = list(ix["docs"])
        instructions.append(item)

    errors = []
    for index, err in enumerate(manifest.get("errors") or []):
        errors.append({
            "code": err.get("code", ANCHOR_CUSTOM_ERROR_OFFSET + index),
            "name": err["name"],
            "msg": err.get("msg") or err["name"],
        })

    rootbit = is_rootbit_manifest(manifest)
    description = (
        f"Anchor IDL exported from {SCHEMA} for Crust program "
        f"{manifest['program']}."
    )
    if rootbit:
        description = (
            f"Anchor IDL mapped from rootbit-abi-1 for Rootbit program "
            f"{manifest['program']}. Native Rootbit instruction data is "
            "packed inputs with no leading discriminator; account data is "
            "the declared fields with no Anchor account discriminator. "
            "The discriminator arrays below are an Anchor mapping only."
        )
    idl = {
        "address": manifest.get("address") or "11111111111111111111111111111111",
        "metadata": {
            "name": manifest["program"],
            "version": manifest.get("version") or "0.1.0",
            "spec": "0.1.0",
            "description": description,
        },
        "instructions": instructions,
        "accounts": accounts,
        "types": types,
        "errors": errors,
    }
    events = []
    for event in manifest.get("events") or []:
        events.append({
            "name": event["name"],
            "discriminator": disc_list(event["discriminator"]),
        })
    if events:
        idl["events"] = events
    if rootbit:
        idl["metadata"]["origin"] = "rootbit-abi-1"
        idl["rootbit"] = {
            "instructionBytes": (manifest.get("wire") or {}).get("instructionBytes"),
            "instructionDiscriminator": False,
            "accountDiscriminator": False,
        }
    return idl


def _number_type(fmt: str) -> dict:
    return {"kind": "numberTypeNode", "format": fmt, "endian": "le"}


def _codama_type(type_name: str) -> dict:
    if type_name in ("bool",):
        return {"kind": "booleanTypeNode", "size": _number_type("u8")}
    if type_name in ("pubkey", "publicKey"):
        return {"kind": "publicKeyTypeNode"}
    if type_name == "string":
        return {
            "kind": "sizePrefixTypeNode",
            "type": {"kind": "stringTypeNode", "encoding": "utf8"},
            "prefix": _number_type("u32"),
        }
    if type_name == "bytes":
        return {
            "kind": "sizePrefixTypeNode",
            "type": {"kind": "bytesTypeNode"},
            "prefix": _number_type("u32"),
        }
    if type_name in _PRIMITIVES:
        return _number_type(type_name)
    array = _ARRAY.match(type_name)
    if array:
        return {
            "kind": "arrayTypeNode",
            "item": _codama_type(array.group(1)),
            "count": {"kind": "fixedCountNode", "value": int(array.group(2))},
        }
    generic = _GENERIC.match(type_name)
    if generic:
        kind, inner = generic.group(1), generic.group(2)
        if kind == "vec":
            return {
                "kind": "arrayTypeNode",
                "item": _codama_type(inner),
                "count": {"kind": "prefixedCountNode", "prefix": _number_type("u32")},
            }
        prefix = "u8" if kind == "option" else "u32"
        return {
            "kind": "optionTypeNode",
            "item": _codama_type(inner),
            "prefix": _number_type(prefix),
            "fixed": kind == "coption",
        }
    if _IDENT.match(type_name):
        return {"kind": "definedTypeLinkNode", "name": _camel(type_name)}
    raise AnchorIdlError(f"cannot export Codama type {type_name!r}")


def _disc_value(raw: list[int]) -> dict:
    return {
        "kind": "bytesValueNode",
        "data": bytes(raw).hex(),
        "encoding": "base16",
    }


def _struct_fields(layout: dict) -> list[dict]:
    fields = []
    for field in layout.get("fields") or []:
        fields.append({
            "kind": "structFieldTypeNode",
            "name": _camel(field["name"]),
            "docs": [],
            "type": _codama_type(field["type"]),
        })
    return fields


def manifest_to_codama(manifest: dict) -> dict:
    """Emit a Codama root/program node from ``crust/anchor-abi/v1``."""
    manifest = validate_manifest(manifest)
    _require_structs(manifest)
    rootbit = is_rootbit_manifest(manifest)
    accounts = []
    for account in manifest.get("accounts") or []:
        if rootbit:
            fields = _struct_fields(account)
            discriminators = []
            if account.get("bytes") is not None:
                discriminators.append({
                    "kind": "sizeDiscriminatorNode",
                    "size": account["bytes"],
                })
        else:
            disc = disc_list(account["discriminator"])
            fields = [{
                "kind": "structFieldTypeNode",
                "name": "discriminator",
                "docs": [],
                "type": {
                    "kind": "fixedSizeTypeNode",
                    "size": 8,
                    "type": {"kind": "bytesTypeNode"},
                },
                "defaultValue": _disc_value(disc),
                "defaultValueStrategy": "omitted",
            }]
            fields.extend(_struct_fields(account))
            discriminators = [{
                "kind": "fieldDiscriminatorNode",
                "name": "discriminator",
                "offset": 0,
            }]
        accounts.append({
            "kind": "accountNode",
            "name": _camel(account["name"]),
            "docs": [],
            "data": {"kind": "structTypeNode", "fields": fields},
            "discriminators": discriminators,
        })

    account_names = {a["name"] for a in manifest.get("accounts") or []}
    defined = []
    for layout in manifest.get("types") or []:
        if layout["name"] in account_names:
            continue
        defined.append({
            "kind": "definedTypeNode",
            "name": _camel(layout["name"]),
            "docs": [],
            "type": {
                "kind": "structTypeNode",
                "fields": _struct_fields(layout),
            } if (layout.get("kind") or "struct") == "struct" else _codama_type(layout["name"]),
        })

    instructions = []
    for ix in manifest["instructions"]:
        arguments = []
        discriminators = []
        if rootbit:
            if ix.get("bytes") is not None:
                discriminators.append({
                    "kind": "sizeDiscriminatorNode",
                    "size": ix["bytes"],
                })
        else:
            disc = disc_list(ix["discriminator"])
            arguments.append({
                "kind": "instructionArgumentNode",
                "name": "discriminator",
                "docs": [],
                "type": {
                    "kind": "fixedSizeTypeNode",
                    "size": 8,
                    "type": {"kind": "bytesTypeNode"},
                },
                "defaultValue": _disc_value(disc),
                "defaultValueStrategy": "omitted",
            })
            discriminators.append({
                "kind": "fieldDiscriminatorNode",
                "name": "discriminator",
                "offset": 0,
            })
        for arg in ix.get("args") or []:
            arguments.append({
                "kind": "instructionArgumentNode",
                "name": _camel(arg["name"]),
                "docs": [],
                "type": _codama_type(arg["type"]),
            })
        ix_accounts = []
        for account in ix.get("accounts") or []:
            node = {
                "kind": "instructionAccountNode",
                "name": _camel(account["name"]),
                "isWritable": bool(account.get("isWritable", False)),
                "isSigner": bool(account.get("isSigner", False)),
                "isOptional": bool(account.get("optional", False)),
                "docs": [],
            }
            if account.get("address"):
                node["defaultValue"] = {
                    "kind": "publicKeyValueNode",
                    "publicKey": account["address"],
                }
            ix_accounts.append(node)
        instructions.append({
            "kind": "instructionNode",
            "name": _camel(ix.get("rustName") or ix["name"]),
            "docs": list(ix.get("docs") or []),
            "optionalAccountStrategy": "programId",
            "accounts": ix_accounts,
            "arguments": arguments,
            "discriminators": discriminators,
        })

    errors = []
    for index, err in enumerate(manifest.get("errors") or []):
        msg = err.get("msg") or err["name"]
        errors.append({
            "kind": "errorNode",
            "name": _camel(err["name"]),
            "code": err.get("code", ANCHOR_CUSTOM_ERROR_OFFSET + index),
            "message": msg,
            "docs": [f"{err['name']}: {msg}"],
        })

    events = []
    for event in manifest.get("events") or []:
        disc = disc_list(event["discriminator"])
        constant = {
            "kind": "constantValueNode",
            "type": {
                "kind": "fixedSizeTypeNode",
                "size": 8,
                "type": {"kind": "bytesTypeNode"},
            },
            "value": _disc_value(disc),
        }
        events.append({
            "kind": "eventNode",
            "name": _camel(event["name"]),
            "docs": [],
            "data": {
                "kind": "hiddenPrefixTypeNode",
                "type": {"kind": "structTypeNode", "fields": []},
                "prefix": [constant],
            },
            "discriminators": [{
                "kind": "constantDiscriminatorNode",
                "offset": 0,
                "constant": constant,
            }],
        })

    program = {
        "kind": "programNode",
        "name": _camel(manifest["program"]),
        "publicKey": manifest.get("address") or "11111111111111111111111111111111",
        "version": manifest.get("version") or "0.1.0",
        "origin": "rootbit" if rootbit else "crust",
        "docs": [],
        "accounts": accounts,
        "instructions": instructions,
        "definedTypes": defined,
        "pdas": [],
        "events": events,
        "errors": errors,
    }
    return {
        "kind": "rootNode",
        "standard": "codama",
        "version": CODAMA_VERSION,
        "program": program,
        "additionalPrograms": [],
    }


def dumps(obj: dict) -> str:
    return json.dumps(obj, indent=2, ensure_ascii=True) + "\n"


def export_idl(manifest: dict, fmt: str) -> dict:
    if fmt == "anchor":
        return manifest_to_anchor_idl(manifest)
    if fmt == "codama":
        return manifest_to_codama(manifest)
    raise AnchorIdlError(f"unknown export format {fmt!r}; use anchor or codama")
