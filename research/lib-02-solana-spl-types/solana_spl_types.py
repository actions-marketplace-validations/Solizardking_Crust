"""LIB-02: Solana core and SPL public data types (pure local, offline).

Original educational serializers for documented public layouts only.
No transaction builder, signing, broadcasting, network, or funds.
AI-assisted (Muse), disclosed in the PR; independently checked locally.
"""
from dataclasses import dataclass

LAMPORTS_PER_SOL = 1_000_000_000
PUBKEY_LEN = 32
MINT_LEN = 82
TOKEN_ACCOUNT_LEN = 165
U64_MAX = 2**64 - 1
_B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"

def _check_u64(v, name="value"):
    if not isinstance(v, int) or isinstance(v, bool) or not 0 <= v <= U64_MAX:
        raise ValueError(f"{name} must be u64")
    return v

def base58_encode(data: bytes) -> str:
    if not isinstance(data, (bytes, bytearray)):
        raise ValueError("bytes required")
    data = bytes(data)
    zeros = len(data) - len(data.lstrip(b"\0"))
    n = int.from_bytes(data, "big") if data else 0
    out = ""
    while n:
        n, r = divmod(n, 58); out = _B58[r] + out
    return "1" * zeros + out

def base58_decode(text: str) -> bytes:
    if not isinstance(text, str) or not text:
        raise ValueError("non-empty base58 string required")
    n = 0
    for ch in text:
        if ch not in _B58:
            raise ValueError(f"invalid base58 character: {ch!r}")
        n = n * 58 + _B58.index(ch)
    zeros = len(text) - len(text.lstrip("1"))
    body = n.to_bytes((n.bit_length() + 7) // 8, "big") if n else b""
    return b"\0" * zeros + body

def pubkey_to_base58(pubkey: bytes) -> str:
    if len(pubkey) != PUBKEY_LEN:
        raise ValueError("pubkey must be exactly 32 bytes")
    return base58_encode(bytes(pubkey))

def pubkey_from_base58(text: str) -> bytes:
    raw = base58_decode(text)
    if len(raw) != PUBKEY_LEN:
        raise ValueError("decoded pubkey must be exactly 32 bytes")
    return raw

def lamports_to_sol(lamports: int) -> str:
    _check_u64(lamports, "lamports")
    whole, frac = divmod(lamports, LAMPORTS_PER_SOL)
    return f"{whole}.{frac:09d}".rstrip("0").rstrip(".") if frac else str(whole)

def sol_to_lamports(text: str) -> int:
    return parse_token_amount(text, 9)

def format_token_amount(raw: int, decimals: int) -> str:
    _check_u64(raw, "raw amount")
    if not isinstance(decimals, int) or not 0 <= decimals <= 18:
        raise ValueError("decimals must be 0..18")
    if decimals == 0:
        return str(raw)
    whole, frac = divmod(raw, 10**decimals)
    return f"{whole}.{frac:0{decimals}d}".rstrip("0").rstrip(".") if frac else str(whole)

def parse_token_amount(text: str, decimals: int) -> int:
    if not isinstance(decimals, int) or not 0 <= decimals <= 18:
        raise ValueError("decimals must be 0..18")
    if not isinstance(text, str) or not text or text.count(".") > 1:
        raise ValueError("invalid amount")
    whole, _, frac = text.partition(".")
    if not whole.isdigit() or (frac and not frac.isdigit()) or len(frac) > decimals:
        raise ValueError("invalid amount or too many decimal places")
    value = int(whole) * 10**decimals + int(frac.ljust(decimals, "0") or 0)
    return _check_u64(value, "amount")

def pack_u64_le(v: int) -> bytes:
    return _check_u64(v).to_bytes(8, "little")

def unpack_u64_le(data: bytes) -> int:
    if len(data) != 8:
        raise ValueError("u64 field must be exactly 8 bytes")
    return int.from_bytes(data, "little")

def _pack_coption_pubkey(v):
    if v is None:
        return (0).to_bytes(4, "little") + bytes(32)
    if len(v) != 32:
        raise ValueError("COption pubkey must be 32 bytes")
    return (1).to_bytes(4, "little") + bytes(v)

def _unpack_coption_pubkey(data):
    if len(data) != 36:
        raise ValueError("COption<Pubkey> must be 36 bytes")
    tag = int.from_bytes(data[:4], "little")
    if tag == 0:
        return None
    if tag == 1:
        return bytes(data[4:])
    raise ValueError("invalid COption tag")

@dataclass(frozen=True)
class SplMint:
    mint_authority: bytes | None
    supply: int
    decimals: int
    is_initialized: bool
    freeze_authority: bytes | None
    def pack(self) -> bytes:
        if not 0 <= self.decimals <= 255:
            raise ValueError("decimals must be u8")
        return (_pack_coption_pubkey(self.mint_authority) + pack_u64_le(self.supply)
                + bytes([self.decimals, 1 if self.is_initialized else 0])
                + _pack_coption_pubkey(self.freeze_authority))
    @classmethod
    def unpack(cls, data: bytes):
        if len(data) != MINT_LEN:
            raise ValueError("SPL Mint must be exactly 82 bytes")
        if data[45] not in (0, 1):
            raise ValueError("is_initialized must be 0 or 1")
        return cls(_unpack_coption_pubkey(data[0:36]), unpack_u64_le(data[36:44]),
                   data[44], bool(data[45]), _unpack_coption_pubkey(data[46:82]))

@dataclass(frozen=True)
class SplTokenAccount:
    mint: bytes
    owner: bytes
    amount: int
    delegate: bytes | None = None
    state: int = 1
    is_native: int | None = None
    delegated_amount: int = 0
    close_authority: bytes | None = None
    def pack(self) -> bytes:
        if len(self.mint) != 32 or len(self.owner) != 32:
            raise ValueError("mint/owner must be 32 bytes")
        if self.state not in (0, 1, 2):
            raise ValueError("state must be 0, 1 or 2")
        native = ((0).to_bytes(4, "little") + bytes(8)) if self.is_native is None else \
                 ((1).to_bytes(4, "little") + pack_u64_le(self.is_native))
        return (bytes(self.mint) + bytes(self.owner) + pack_u64_le(self.amount)
                + _pack_coption_pubkey(self.delegate) + bytes([self.state]) + native
                + pack_u64_le(self.delegated_amount) + _pack_coption_pubkey(self.close_authority))
    @classmethod
    def unpack(cls, data: bytes):
        if len(data) != TOKEN_ACCOUNT_LEN:
            raise ValueError("SPL Token Account must be exactly 165 bytes")
        tag = int.from_bytes(data[109:113], "little")
        if tag == 0:
            native = None
        elif tag == 1:
            native = unpack_u64_le(data[113:121])
        else:
            raise ValueError("invalid COption tag")
        return cls(bytes(data[0:32]), bytes(data[32:64]), unpack_u64_le(data[64:72]),
                   _unpack_coption_pubkey(data[72:108]), data[108], native,
                   unpack_u64_le(data[121:129]), _unpack_coption_pubkey(data[129:165]))
