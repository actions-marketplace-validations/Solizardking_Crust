"""Talk to a compiled program through its IDL: make instructions, read accounts, explain errors.

Standard library only. Addresses are base58 strings, u64 values are ints.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import struct

_ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
SYSTEM_PROGRAM = "1" * 32
TOKEN_PROGRAM = "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"
_SIZE = {"u64": 8, "pubkey": 32}
_RUNTIME = {1: "an account is wrong: owner, type, signature, not writable, or a different token",
            2: "arithmetic failed, or trap or assert stopped it",
            3: "no instruction matches the accounts and data sent, or one account was given twice", 4: "not enough SOL or tokens to send"}


def address(raw: bytes) -> str:
    """32 bytes as base58."""
    if len(raw) != 32:
        raise ValueError(f"an address has 32 bytes, not {len(raw)}")
    number, out = int.from_bytes(raw, "big"), ""
    while number:
        number, digit = divmod(number, 58)
        out = _ALPHABET[digit] + out
    return "1" * (len(raw) - len(raw.lstrip(b"\0"))) + out


def address_bytes(text: str) -> bytes:
    """A base58 address as 32 bytes. Refuses anything that is not one."""
    if not isinstance(text, str) or not 32 <= len(text) <= 44 or any(c not in _ALPHABET for c in text):
        raise ValueError(f"not a Solana address: {text!r}")
    number = 0
    for c in text:
        number = number * 58 + _ALPHABET.index(c)
    if number >> 256:
        raise ValueError(f"not a Solana address: {text!r}")
    raw = number.to_bytes(32, "big")
    if address(raw) != text:
        raise ValueError(f"not a Solana address: {text!r}")
    return raw


@dataclass(frozen=True)
class AccountMeta:
    address: str
    signer: bool
    writable: bool


@dataclass(frozen=True)
class Instruction:
    """Unsigned. Hand it to your wallet or client library."""
    program_id: str
    accounts: tuple[AccountMeta, ...]
    data: bytes


class App:
    """One program at one address."""

    def __init__(self, idl: dict, program_id: str):
        address_bytes(program_id)
        self.idl, self.program_id = idl, program_id
        self._instructions = {i["name"]: i for i in idl["instructions"]}
        self._tags = {a["name"]: bytes(a["discriminator"]) for a in idl["accounts"]}
        self._fields = {t["name"]: [(f["name"], f["type"]) for f in t["type"]["fields"]] for t in idl["types"]}

    def instruction(self, name: str, accounts: dict[str, str], args: dict | None = None) -> Instruction:
        """Fixed programs and the vault authority are filled in. Everything else must be given, and nothing extra."""
        ins, args, given = _find(self._instructions, name, "instruction"), args or {}, dict(accounts)
        metas, own = [], []
        for a in ins["accounts"]:
            if "address" in a:
                key = given.pop(a["name"], a["address"])
                if key != a["address"]:
                    raise ValueError(f"{name}: {a['name']} is always {a['address']}")
            elif "pda" in a:
                holder = a["pda"]["seeds"][0]["path"]
                if holder not in accounts:
                    raise ValueError(f"{name}: missing account {holder}")
                own.append(a["name"])
                key = self.authority(accounts[holder])
                if given.pop(a["name"], key) != key:
                    raise ValueError(f"{name}: {a['name']} must be {key}")
            elif a["name"] in given:
                key = given.pop(a["name"])
                address_bytes(key)
            else:
                raise ValueError(f"{name}: missing account {a['name']}")
            metas.append(AccountMeta(key, a.get("signer", False), a.get("writable", False)))
        if given:
            raise ValueError(f"{name}: unknown account {', '.join(given)}")
        extra = set(args) - {a["name"] for a in ins["args"]}
        if extra:
            raise ValueError(f"{name}: unknown value {', '.join(sorted(extra))}")
        data = bytes(ins["discriminator"])
        for a in ins["args"]:
            if a["name"] not in args:
                raise ValueError(f"{name}: missing value {a['name']}")
            data += _encode(a["name"], a["type"], args[a["name"]])
        return Instruction(self.program_id, tuple(metas), data)

    def space(self, account: str) -> int:
        """Bytes to allocate for a new account of this type."""
        return len(self._tags[account]) + sum(_SIZE[t] for _, t in _find(self._fields, account, "account type"))

    def reserve(self, account: str) -> int:
        """Lamports a program account always keeps, so Solana does not delete it."""
        return (128 + self.space(account)) * 6960

    def create(self, account: str, new: str, payer: str) -> Instruction:
        """Solana's create-account instruction. Send it in the same transaction as the ``new`` instruction."""
        data = struct.pack("<IQQ", 0, self.reserve(account), self.space(account)) + address_bytes(self.program_id)
        return Instruction(SYSTEM_PROGRAM, (AccountMeta(payer, True, True), AccountMeta(new, True, True)), data)

    def authority(self, holder: str) -> str:
        """The address that owns the token vaults of ``holder``. Only the program can approve its transfers."""
        p = 2**255 - 19
        d = -121665 * pow(121666, -1, p) % p
        for bump in range(255, -1, -1):
            raw = hashlib.sha256(address_bytes(holder) + bytes([bump]) + address_bytes(self.program_id)
                                 + b"ProgramDerivedAddress").digest()
            y = int.from_bytes(raw, "little") & (1 << 255) - 1
            square = (y * y - 1) * pow(d * y * y + 1, -1, p) % p
            if square and pow(square, (p - 1) // 2, p) != 1:     # not a point on the curve, so nobody has its key
                return address(raw)
        raise ValueError("no derived address")

    def decode(self, account: str, data: bytes) -> dict:
        """Read an account's fields. Check that the account belongs to ``program_id`` before you trust them."""
        fields = _find(self._fields, account, "account type")
        tag = self._tags[account]
        if len(data) != self.space(account) or bytes(data[:len(tag)]) != tag:
            raise ValueError(f"these bytes are not a {account} account")
        out, at = {}, len(tag)
        for name, typ in fields:
            raw = bytes(data[at:at + _SIZE[typ]])
            out[name], at = int.from_bytes(raw, "little") if typ == "u64" else address(raw), at + _SIZE[typ]
        return out

    def explain(self, code: int) -> str:
        """What an error code from this program means."""
        for e in self.idl["errors"]:
            if e["code"] == code:
                return e["msg"]
        return _RUNTIME.get(code, f"unknown error {code}")


def _find(table, name, what):
    if name not in table:
        raise ValueError(f"unknown {what} {name!r}. There is: {', '.join(table)}")
    return table[name]


def _encode(name, typ, value) -> bytes:
    if typ == "u64":
        if type(value) is not int or not 0 <= value < 1 << 64:
            raise ValueError(f"{name} must be a whole number from 0 to 2^64 - 1")
        return value.to_bytes(8, "little")
    if typ == "pubkey":
        return address_bytes(value)
    raise ValueError(f"{name}: unsupported type {typ}")
