"""Parse Anchor IDL JSON and recover the wire ABI an unchanged client uses.

Supports the modern Anchor 0.30+ IDL (explicit 8-byte discriminators,
``accounts`` plus ``types``) and the legacy pre-0.30 shape (camelCase
instruction names, inline account structs, no discriminators). Discriminators
are always recomputed as ``sha256(prefix:name)[:8]`` and checked against any
bytes the IDL already carries.

This module does not compile a program. It only names the encoding a
replacement image must keep so existing Anchor clients stay valid.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Any


class AnchorIdlError(ValueError):
    """The IDL is missing, malformed, or disagrees with Anchor encoding."""


ANCHOR_CUSTOM_ERROR_OFFSET = 6000
DISCRIMINATOR_LEN = 8

_PRIMITIVE_SIZES = {
    "bool": 1,
    "u8": 1, "i8": 1,
    "u16": 2, "i16": 2,
    "u32": 4, "i32": 4, "f32": 4,
    "u64": 8, "i64": 8, "f64": 8,
    "u128": 16, "i128": 16,
    "u256": 32, "i256": 32,
    "pubkey": 32, "publicKey": 32,
}

_CAMEL_BOUNDARY = re.compile(r"(?<!^)(?=[A-Z])")
_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def sha256_prefix(preimage: str) -> bytes:
    """First 8 bytes of SHA-256, the Anchor discriminator."""
    return hashlib.sha256(preimage.encode("utf-8")).digest()[:DISCRIMINATOR_LEN]


def discriminator_u64(preimage: str) -> int:
    return int.from_bytes(sha256_prefix(preimage), "little")


def instruction_discriminator(name: str) -> bytes:
    return sha256_prefix(f"global:{anchor_snake(name)}")


def account_discriminator(name: str) -> bytes:
    return sha256_prefix(f"account:{name}")


def event_discriminator(name: str) -> bytes:
    return sha256_prefix(f"event:{name}")


def anchor_snake(name: str) -> str:
    """Anchor hashes the Rust snake_case instruction name.

    Legacy IDLs emit camelCase (``swapXForY``); modern IDLs keep
    ``swap_x_for_y``. Both must recover the same preimage.
    """
    if not isinstance(name, str) or not name:
        raise AnchorIdlError("instruction or type name must be a non-empty string")
    if "_" in name or name.islower() or name.isupper():
        return name
    return _CAMEL_BOUNDARY.sub("_", name).lower()


def _as_bytes(value: Any, what: str) -> bytes:
    if isinstance(value, (bytes, bytearray)):
        raw = bytes(value)
    elif isinstance(value, list) and all(isinstance(b, int) and 0 <= b <= 255 for b in value):
        raw = bytes(value)
    elif isinstance(value, str):
        try:
            raw = bytes.fromhex(value)
        except ValueError as exc:
            raise AnchorIdlError(f"{what} is not valid hex") from exc
    else:
        raise AnchorIdlError(f"{what} must be 8 bytes, a byte array, or hex")
    if len(raw) != DISCRIMINATOR_LEN:
        raise AnchorIdlError(f"{what} must be {DISCRIMINATOR_LEN} bytes, got {len(raw)}")
    return raw


def _require_ident(name: Any, what: str) -> str:
    if not isinstance(name, str) or not _IDENT.match(name):
        raise AnchorIdlError(f"{what} must be an identifier, got {name!r}")
    return name


def _defined_name(spec: Any) -> str | None:
    if not isinstance(spec, dict) or "defined" not in spec:
        return None
    defined = spec["defined"]
    if isinstance(defined, str):
        return defined
    if isinstance(defined, dict) and isinstance(defined.get("name"), str):
        return defined["name"]
    raise AnchorIdlError(f"unsupported defined type {defined!r}")


@dataclass
class FieldLayout:
    name: str
    type_name: str
    offset: int | None
    size: int | None
    variable: bool = False


@dataclass
class TypeLayout:
    name: str
    kind: str
    fields: list[FieldLayout] = field(default_factory=list)
    size: int | None = None
    variable: bool = False
    discriminator: bytes | None = None


@dataclass
class InstructionAbi:
    name: str
    rust_name: str
    discriminator: bytes
    accounts: list[dict]
    args: list[dict]
    data_size: int | None
    docs: list[str] = field(default_factory=list)


@dataclass
class ErrorAbi:
    code: int
    name: str
    msg: str | None = None


@dataclass
class AnchorAbi:
    name: str
    version: str | None
    address: str | None
    spec: str
    instructions: list[InstructionAbi]
    accounts: list[TypeLayout]
    types: list[TypeLayout]
    events: list[dict]
    errors: list[ErrorAbi]
    source_idl: dict

    def to_manifest(self) -> dict:
        def disc_entry(raw: bytes) -> dict:
            return {
                "bytes": list(raw),
                "hex": raw.hex(),
                "u64": int.from_bytes(raw, "little"),
            }

        def type_entry(layout: TypeLayout) -> dict:
            entry = {
                "name": layout.name,
                "kind": layout.kind,
                "bytes": layout.size,
                "variable": layout.variable,
                "fields": [
                    {
                        "name": f.name,
                        "type": f.type_name,
                        "offset": f.offset,
                        "bytes": f.size,
                        "variable": f.variable,
                    }
                    for f in layout.fields
                ],
            }
            if layout.discriminator is not None:
                entry["discriminator"] = disc_entry(layout.discriminator)
            return entry

        return {
            "schema": "crust/anchor-abi/v1",
            "program": self.name,
            "version": self.version,
            "address": self.address,
            "idlSpec": self.spec,
            "byteOrder": "little",
            "discriminator": {
                "bytes": DISCRIMINATOR_LEN,
                "instructionPrefix": "global:",
                "accountPrefix": "account:",
                "eventPrefix": "event:",
            },
            "customErrorOffset": ANCHOR_CUSTOM_ERROR_OFFSET,
            "instructions": [
                {
                    "name": ix.name,
                    "rustName": ix.rust_name,
                    "preimage": f"global:{ix.rust_name}",
                    "discriminator": disc_entry(ix.discriminator),
                    "bytes": ix.data_size,
                    "accounts": ix.accounts,
                    "args": ix.args,
                    "docs": ix.docs,
                }
                for ix in self.instructions
            ],
            "accounts": [type_entry(a) for a in self.accounts],
            "types": [type_entry(t) for t in self.types],
            "events": self.events,
            "errors": [
                {"code": e.code, "name": e.name, "msg": e.msg}
                for e in self.errors
            ],
        }


class _TypeResolver:
    def __init__(self, types: dict[str, dict]):
        self.types = types
        self._sizes: dict[str, tuple[int | None, bool]] = {}
        self._visiting: set[str] = set()

    def type_name(self, spec: Any) -> str:
        if isinstance(spec, str):
            return "pubkey" if spec == "publicKey" else spec
        if isinstance(spec, dict):
            defined = _defined_name(spec)
            if defined:
                return defined
            if "option" in spec:
                return f"option<{self.type_name(spec['option'])}>"
            if "coption" in spec:
                return f"coption<{self.type_name(spec['coption'])}>"
            if "vec" in spec:
                return f"vec<{self.type_name(spec['vec'])}>"
            if "array" in spec:
                inner, length = spec["array"]
                return f"[{self.type_name(inner)}; {length}]"
            if spec.get("kind") in ("struct", "enum", "alias"):
                return spec.get("name") or spec["kind"]
        raise AnchorIdlError(f"unsupported Anchor type {spec!r}")

    def size_of(self, spec: Any) -> tuple[int | None, bool]:
        if isinstance(spec, str):
            key = "pubkey" if spec == "publicKey" else spec
            if key in _PRIMITIVE_SIZES:
                return _PRIMITIVE_SIZES[key], False
            if key in ("bytes", "string"):
                return None, True
            if key in self.types:
                return self.size_of_defined(key)
            raise AnchorIdlError(f"unknown Anchor type {spec!r}")
        if isinstance(spec, dict):
            defined = _defined_name(spec)
            if defined:
                return self.size_of_defined(defined)
            if "option" in spec:
                # Borsh Option is variable: None is one tag byte, Some(T) is
                # the tag plus T. Do not publish a fixed following offset.
                self.size_of(spec["option"])
                return None, True
            if "coption" in spec:
                # COption uses a 4-byte tag, but None still omits the payload.
                self.size_of(spec["coption"])
                return None, True
            if "vec" in spec:
                return None, True
            if "array" in spec:
                inner, length = spec["array"]
                if not isinstance(length, int) or length < 0:
                    raise AnchorIdlError(f"array length must be a non-negative integer, got {length!r}")
                size, variable = self.size_of(inner)
                if variable or size is None:
                    return None, True
                return size * length, False
        raise AnchorIdlError(f"unsupported Anchor type {spec!r}")

    def size_of_defined(self, name: str) -> tuple[int | None, bool]:
        if name in self._sizes:
            return self._sizes[name]
        if name in self._visiting:
            raise AnchorIdlError(f"recursive type {name!r} is not supported")
        spec = self.types.get(name)
        if spec is None:
            raise AnchorIdlError(f"defined type {name!r} is missing from the IDL")
        self._visiting.add(name)
        try:
            kind = spec.get("kind") or spec.get("type", {}).get("kind")
            body = spec.get("type") if "type" in spec and isinstance(spec["type"], dict) else spec
            if kind == "alias" or body.get("kind") == "alias":
                result = self.size_of(body.get("value") or spec.get("value"))
            elif kind == "enum" or body.get("kind") == "enum":
                result = self._enum_size(name, body)
            elif kind == "struct" or body.get("kind") == "struct" or "fields" in body:
                result = self._struct_size(name, body)
            else:
                raise AnchorIdlError(f"type {name!r} has unsupported kind {kind!r}")
        finally:
            self._visiting.remove(name)
        self._sizes[name] = result
        return result

    def _fields(self, body: dict) -> list[dict]:
        fields = body.get("fields") or []
        if not isinstance(fields, list):
            raise AnchorIdlError("struct fields must be a list")
        return fields

    def _struct_size(self, name: str, body: dict) -> tuple[int | None, bool]:
        total = 0
        variable = False
        for item in self._fields(body):
            spec = item["type"] if isinstance(item, dict) and "type" in item else item
            size, is_var = self.size_of(spec)
            if is_var or size is None:
                variable = True
            elif not variable:
                total += size
        return (None if variable else total), variable

    def _enum_size(self, name: str, body: dict) -> tuple[int | None, bool]:
        variants = body.get("variants") or []
        if not isinstance(variants, list) or not variants:
            raise AnchorIdlError(f"enum {name!r} has no variants")
        max_payload = 0
        variable = False
        for variant in variants:
            fields = variant.get("fields") if isinstance(variant, dict) else None
            payload = 0
            if fields:
                if all(isinstance(f, dict) and "name" in f for f in fields):
                    for item in fields:
                        size, is_var = self.size_of(item["type"])
                        if is_var or size is None:
                            variable = True
                        else:
                            payload += size
                else:
                    for spec in fields:
                        size, is_var = self.size_of(spec)
                        if is_var or size is None:
                            variable = True
                        else:
                            payload += size
            max_payload = max(max_payload, payload)
        if variable:
            return None, True
        return 1 + max_payload, False

    def layout_struct(self, name: str, body: dict, discriminator: bytes | None) -> TypeLayout:
        fields: list[FieldLayout] = []
        offset = 0 if discriminator is None else DISCRIMINATOR_LEN
        variable = False
        raw_fields = self._fields(body)
        # Tuple structs in legacy IDLs are a bare type list.
        normalized = []
        for i, item in enumerate(raw_fields):
            if isinstance(item, dict) and "name" in item:
                normalized.append(item)
            else:
                normalized.append({"name": f"field{i}", "type": item if not isinstance(item, dict) or "type" not in item else item["type"]})
        for item in normalized:
            spec = item["type"]
            size, is_var = self.size_of(spec)
            fields.append(FieldLayout(
                name=_require_ident(item["name"], f"{name} field"),
                type_name=self.type_name(spec),
                offset=None if variable or is_var else offset,
                size=size,
                variable=is_var,
            ))
            if is_var or size is None:
                variable = True
            elif not variable:
                offset += size
        payload = None if variable else (offset - (DISCRIMINATOR_LEN if discriminator is not None else 0))
        total = None if variable else offset
        return TypeLayout(
            name=name,
            kind="struct",
            fields=fields,
            size=total,
            variable=variable,
            discriminator=discriminator,
        )


def _flatten_accounts(accounts: Any, prefix: str = "") -> list[dict]:
    if accounts is None:
        return []
    if not isinstance(accounts, list):
        raise AnchorIdlError("instruction accounts must be a list")
    flat = []
    for item in accounts:
        if not isinstance(item, dict):
            raise AnchorIdlError("each instruction account must be an object")
        name = item.get("name")
        if not isinstance(name, str) or not name:
            raise AnchorIdlError("instruction account is missing a name")
        path = f"{prefix}{name}"
        if "accounts" in item:
            flat.extend(_flatten_accounts(item["accounts"], prefix=f"{path}."))
            continue
        writable = bool(item.get("writable", item.get("isMut", False)))
        signer = bool(item.get("signer", item.get("isSigner", False)))
        entry = {
            "name": path,
            "isSigner": signer,
            "isWritable": writable,
        }
        if item.get("optional"):
            entry["optional"] = True
        if item.get("address"):
            entry["address"] = item["address"]
        if item.get("pda"):
            entry["pda"] = item["pda"]
        flat.append(entry)
    return flat


def _normalize_args(args: Any, resolver: _TypeResolver) -> tuple[list[dict], int | None]:
    if args is None:
        return [], DISCRIMINATOR_LEN
    if not isinstance(args, list):
        raise AnchorIdlError("instruction args must be a list")
    out = []
    offset = DISCRIMINATOR_LEN
    variable = False
    for item in args:
        if not isinstance(item, dict) or "name" not in item or "type" not in item:
            raise AnchorIdlError("each instruction arg needs name and type")
        size, is_var = resolver.size_of(item["type"])
        out.append({
            "name": _require_ident(item["name"], "arg"),
            "type": resolver.type_name(item["type"]),
            "offset": None if variable or is_var else offset,
            "bytes": size,
            "variable": is_var,
        })
        if is_var or size is None:
            variable = True
        elif not variable:
            offset += size
    return out, (None if variable else offset)


def _collect_types(idl: dict) -> dict[str, dict]:
    collected: dict[str, dict] = {}
    for item in idl.get("types") or []:
        if not isinstance(item, dict) or "name" not in item:
            raise AnchorIdlError("each types[] entry needs a name")
        collected[item["name"]] = item
    for item in idl.get("accounts") or []:
        if not isinstance(item, dict) or "name" not in item:
            raise AnchorIdlError("each accounts[] entry needs a name")
        # Legacy IDLs inline the struct on the account; modern IDLs keep
        # the layout in types[] and only the discriminator on the account.
        if "type" in item and item["name"] not in collected:
            collected[item["name"]] = {"name": item["name"], "type": item["type"]}
        elif item["name"] not in collected and "fields" not in item:
            # Discriminator-only account: look up types[] later.
            pass
    return collected


def _account_body(name: str, account: dict, types: dict[str, dict]) -> dict:
    if "type" in account and isinstance(account["type"], dict):
        return account["type"]
    defined = types.get(name)
    if defined is None:
        raise AnchorIdlError(f"account {name!r} has no layout in accounts[] or types[]")
    body = defined.get("type") if isinstance(defined.get("type"), dict) else defined
    if not isinstance(body, dict):
        raise AnchorIdlError(f"account {name!r} layout is not an object")
    return body


def _check_discriminator(provided: Any, expected: bytes, what: str) -> bytes:
    if provided is None:
        return expected
    got = _as_bytes(provided, what)
    if got != expected:
        raise AnchorIdlError(
            f"{what} is {got.hex()} but sha256 prefix is {expected.hex()}")
    return expected


def parse_idl(idl: dict) -> AnchorAbi:
    if not isinstance(idl, dict):
        raise AnchorIdlError("IDL must be a JSON object")
    instructions = idl.get("instructions")
    if not isinstance(instructions, list) or not instructions:
        raise AnchorIdlError("IDL must declare a non-empty instructions array")

    metadata = idl.get("metadata") if isinstance(idl.get("metadata"), dict) else {}
    name = metadata.get("name") or idl.get("name")
    if not isinstance(name, str) or not name:
        raise AnchorIdlError("IDL is missing a program name")
    version = metadata.get("version") or idl.get("version")
    address = idl.get("address") or metadata.get("address")
    idl_spec = metadata.get("spec") or ("0.1.0" if "metadata" in idl or "address" in idl else "legacy")

    types = _collect_types(idl)
    resolver = _TypeResolver(types)

    parsed_ix = []
    seen_disc: dict[bytes, str] = {}
    for item in instructions:
        if not isinstance(item, dict) or "name" not in item:
            raise AnchorIdlError("each instruction needs a name")
        raw_name = item["name"]
        rust_name = anchor_snake(raw_name)
        expected = instruction_discriminator(raw_name)
        disc = _check_discriminator(item.get("discriminator"), expected,
                                    f"instruction {raw_name} discriminator")
        if disc in seen_disc:
            raise AnchorIdlError(
                f"instruction {raw_name} collides with {seen_disc[disc]} on discriminator {disc.hex()}")
        seen_disc[disc] = raw_name
        args, data_size = _normalize_args(item.get("args"), resolver)
        docs = item.get("docs") or []
        if isinstance(docs, str):
            docs = [docs]
        parsed_ix.append(InstructionAbi(
            name=raw_name,
            rust_name=rust_name,
            discriminator=disc,
            accounts=_flatten_accounts(item.get("accounts")),
            args=args,
            data_size=data_size,
            docs=list(docs),
        ))

    accounts = []
    for item in idl.get("accounts") or []:
        acc_name = item["name"]
        expected = account_discriminator(acc_name)
        disc = _check_discriminator(item.get("discriminator"), expected,
                                    f"account {acc_name} discriminator")
        body = _account_body(acc_name, item, types)
        kind = body.get("kind", "struct")
        if kind != "struct":
            raise AnchorIdlError(f"account {acc_name!r} must be a struct, got {kind}")
        accounts.append(resolver.layout_struct(acc_name, body, disc))

    type_layouts = []
    account_names = {a.name for a in accounts}
    for type_name, spec in types.items():
        if type_name in account_names:
            continue
        body = spec.get("type") if isinstance(spec.get("type"), dict) else spec
        kind = body.get("kind", "struct")
        if kind == "struct":
            type_layouts.append(resolver.layout_struct(type_name, body, None))
        else:
            size, variable = resolver.size_of_defined(type_name)
            type_layouts.append(TypeLayout(
                name=type_name, kind=kind, size=size, variable=variable))

    events = []
    for item in idl.get("events") or []:
        if not isinstance(item, dict) or "name" not in item:
            raise AnchorIdlError("each event needs a name")
        expected = event_discriminator(item["name"])
        disc = _check_discriminator(item.get("discriminator"), expected,
                                    f"event {item['name']} discriminator")
        events.append({
            "name": item["name"],
            "discriminator": {
                "bytes": list(disc),
                "hex": disc.hex(),
                "u64": int.from_bytes(disc, "little"),
            },
        })

    errors = []
    for index, item in enumerate(idl.get("errors") or []):
        if not isinstance(item, dict) or "name" not in item:
            raise AnchorIdlError("each error needs a name")
        code = item.get("code", ANCHOR_CUSTOM_ERROR_OFFSET + index)
        if not isinstance(code, int) or code < 0:
            raise AnchorIdlError(f"error {item['name']} has invalid code {code!r}")
        errors.append(ErrorAbi(code=code, name=item["name"], msg=item.get("msg")))

    return AnchorAbi(
        name=name,
        version=version if isinstance(version, str) else None,
        address=address if isinstance(address, str) else None,
        spec=str(idl_spec),
        instructions=parsed_ix,
        accounts=accounts,
        types=type_layouts,
        events=events,
        errors=errors,
        source_idl=idl,
    )


def load_idl(path) -> AnchorAbi:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise AnchorIdlError(f"cannot read IDL: {exc}") from exc
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise AnchorIdlError(f"IDL is not valid JSON: {exc}") from exc
    return parse_idl(data)
