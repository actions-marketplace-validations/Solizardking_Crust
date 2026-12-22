"""Configurable sBPF input layouts for Crust Verify.

The finance prover historically hardcoded one 48-byte writable account and
80 instruction bytes.  This module describes that shape, and other aligned
Solana ABIs, as data: account count and sizes, instruction length,
discriminator or opcode selection, and the serialized offsets the runtime
builds.  Serialization writes the canonical aligned ABI, including realloc
padding and rent epoch, so a program that reads those fields sees zeros
rather than an unmodelled hole.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import json
import struct
from pathlib import Path

INPUT = 0x4_0000_0000
PROGRAM_ID = bytes([42]) * 32
ACCOUNT_KEY0 = 43
DEFAULT_LAMPORTS = 10_000_000
MAX_PERMITTED_DATA_INCREASE = 10_240
ACCOUNT_HEADER = 88  # bytes from the duplicate byte through data_len, after the count word
SCHEMA = "crust/abi-profile/v1"


class AbiError(ValueError):
    """The ABI profile or layout config is malformed."""


def _align8(n):
    return (n + 7) & ~7


def _as_bytes32(value, label):
    if isinstance(value, bytes):
        raw = value
    elif isinstance(value, str):
        text = value[2:] if value.startswith("0x") else value
        try:
            raw = bytes.fromhex(text)
        except ValueError as exc:
            raise AbiError(f"{label} must be 32 bytes of hex") from exc
    elif isinstance(value, (list, tuple)):
        raw = bytes(value)
    else:
        raise AbiError(f"{label} must be 32 bytes")
    if len(raw) != 32:
        raise AbiError(f"{label} must be 32 bytes")
    return raw


def _u64(value, label):
    if isinstance(value, bool) or not isinstance(value, int):
        raise AbiError(f"{label} must be an integer")
    if value < 0 or value > (1 << 64) - 1:
        raise AbiError(f"{label} is outside u64")
    return value


@dataclass(frozen=True)
class AccountAbi:
    data_len: int
    signer: bool = False
    writable: bool = True
    executable: bool = False
    lamports: int = DEFAULT_LAMPORTS
    owner_is_program: bool = True
    symbolic: bool = True
    key: bytes | None = None

    def __post_init__(self):
        if not isinstance(self.data_len, int) or self.data_len < 0 or self.data_len > 10_485_760:
            raise AbiError("account data_len must be an integer in 0..10485760")
        _u64(self.lamports, "lamports")
        if self.key is not None:
            object.__setattr__(self, "key", _as_bytes32(self.key, "account key"))

    @property
    def word_count(self):
        return _align8(self.data_len) // 8


@dataclass(frozen=True)
class InstructionAbi:
    length: int
    opcode_offset: int | None = 0
    opcode_size: int = 8
    opcode_value: int | None = None
    discriminator_hex: str | None = None
    symbolic: bool = True

    def __post_init__(self):
        if not isinstance(self.length, int) or self.length < 0 or self.length > 1232:
            raise AbiError("instruction length must be an integer in 0..1232")
        if self.opcode_size not in (1, 8):
            raise AbiError("opcode_size must be 1 or 8")
        if self.opcode_offset is not None:
            if not isinstance(self.opcode_offset, int) or self.opcode_offset < 0:
                raise AbiError("opcode_offset must be a non-negative integer")
            if self.opcode_offset + self.opcode_size > self.length:
                raise AbiError("opcode does not fit in the instruction data")
        if self.opcode_value is not None:
            _u64(self.opcode_value, "opcode_value")
        if self.discriminator_hex is not None:
            try:
                raw = bytes.fromhex(self.discriminator_hex)
            except ValueError as exc:
                raise AbiError("discriminator_hex must be hex") from exc
            if not raw or len(raw) > self.length:
                raise AbiError("discriminator does not fit in the instruction data")


@dataclass(frozen=True)
class AbiLayout:
    name: str
    accounts: tuple[AccountAbi, ...] = ()
    instruction: InstructionAbi = field(default_factory=lambda: InstructionAbi(0, opcode_offset=None))
    accept_r0: int = 0
    reject_r0: int = 1
    program_id: bytes = PROGRAM_ID
    realloc_bytes: int = MAX_PERMITTED_DATA_INCREASE
    schema: str = SCHEMA

    def __post_init__(self):
        if not self.name or not isinstance(self.name, str):
            raise AbiError("ABI profile needs a name")
        object.__setattr__(self, "accounts", tuple(self.accounts))
        object.__setattr__(self, "program_id", _as_bytes32(self.program_id, "program_id"))
        if self.realloc_bytes < 0 or self.realloc_bytes > MAX_PERMITTED_DATA_INCREASE:
            raise AbiError("realloc_bytes is outside 0..10240")
        _u64(self.accept_r0, "accept_r0")
        _u64(self.reject_r0, "reject_r0")

    def account_key(self, index):
        acct = self.accounts[index]
        if acct.key is not None:
            return acct.key
        return bytes([ACCOUNT_KEY0 + index]) * 32

    def offsets(self):
        """Return data offsets (from the start of the input) for each account and the instruction."""
        cursor = 8
        data_offsets = []
        for acct in self.accounts:
            data_offsets.append(cursor + ACCOUNT_HEADER)
            cursor += ACCOUNT_HEADER + _align8(acct.data_len) + self.realloc_bytes + 8
        ix_len_offset = cursor
        ix_data_offset = cursor + 8
        program_id_offset = ix_data_offset + self.instruction.length
        return {
            "account_data": data_offsets,
            "instruction_len": ix_len_offset,
            "instruction_data": ix_data_offset,
            "program_id": program_id_offset,
            "end": program_id_offset + 32,
        }

    def to_dict(self):
        offs = self.offsets()
        return {
            "schema": self.schema,
            "name": self.name,
            "accounts": [
                {
                    "data_len": a.data_len,
                    "signer": a.signer,
                    "writable": a.writable,
                    "executable": a.executable,
                    "lamports": a.lamports,
                    "owner_is_program": a.owner_is_program,
                    "symbolic": a.symbolic,
                    "key": a.key.hex() if a.key else None,
                    "word_count": a.word_count,
                    "data_offset": offs["account_data"][i],
                }
                for i, a in enumerate(self.accounts)
            ],
            "instruction": {
                "length": self.instruction.length,
                "opcode_offset": self.instruction.opcode_offset,
                "opcode_size": self.instruction.opcode_size,
                "opcode_value": self.instruction.opcode_value,
                "discriminator_hex": self.instruction.discriminator_hex,
                "symbolic": self.instruction.symbolic,
                "data_offset": offs["instruction_data"],
            },
            "accept_r0": self.accept_r0,
            "reject_r0": self.reject_r0,
            "program_id": self.program_id.hex(),
            "realloc_bytes": self.realloc_bytes,
            "offsets": offs,
        }


def finance_layout(opcode=None):
    """Canonical finance ABI: one 48-byte writable account and 80 instruction bytes."""
    return AbiLayout(
        name="finance",
        accounts=(AccountAbi(data_len=48, signer=False, writable=True, symbolic=True),),
        instruction=InstructionAbi(length=80, opcode_offset=0, opcode_size=8, opcode_value=opcode),
    )


def counter_layout():
    return AbiLayout(
        name="counter",
        accounts=(AccountAbi(data_len=8, signer=True, writable=True, symbolic=True),),
        instruction=InstructionAbi(length=0, opcode_offset=None, symbolic=False),
    )


def checked_debit_layout():
    return AbiLayout(
        name="checked-debit",
        accounts=(),
        instruction=InstructionAbi(length=24, opcode_offset=None, symbolic=True),
    )


def hello_layout():
    return AbiLayout(
        name="hello",
        accounts=(),
        instruction=InstructionAbi(length=0, opcode_offset=None, symbolic=False),
    )


BUILTIN_LAYOUTS = {
    "finance": finance_layout,
    "finance-full": finance_layout,
    "counter": counter_layout,
    "checked-debit": checked_debit_layout,
    "canary": checked_debit_layout,
    "hello": hello_layout,
}


def _account_from_dict(raw, index):
    if not isinstance(raw, dict):
        raise AbiError(f"accounts[{index}] must be an object")
    allowed = {"data_len", "signer", "writable", "executable", "lamports",
               "owner_is_program", "symbolic", "key", "word_count", "data_offset"}
    unknown = set(raw) - allowed
    if unknown:
        raise AbiError(f"accounts[{index}] has unknown fields: {sorted(unknown)}")
    if "data_len" not in raw:
        raise AbiError(f"accounts[{index}] needs data_len")
    key = raw.get("key")
    return AccountAbi(
        data_len=raw["data_len"],
        signer=bool(raw.get("signer", False)),
        writable=bool(raw.get("writable", True)),
        executable=bool(raw.get("executable", False)),
        lamports=raw.get("lamports", DEFAULT_LAMPORTS),
        owner_is_program=bool(raw.get("owner_is_program", True)),
        symbolic=bool(raw.get("symbolic", True)),
        key=None if key in (None, "") else key,
    )


def layout_from_dict(raw):
    if not isinstance(raw, dict):
        raise AbiError("ABI profile must be a JSON object")
    allowed = {"schema", "name", "accounts", "instruction", "accept_r0", "reject_r0",
               "program_id", "realloc_bytes", "offsets", "spec", "returns"}
    unknown = set(raw) - allowed
    if unknown:
        raise AbiError(f"ABI profile has unknown fields: {sorted(unknown)}")
    schema = raw.get("schema", SCHEMA)
    if schema != SCHEMA:
        raise AbiError(f"unsupported ABI schema {schema!r}")
    accounts = tuple(_account_from_dict(a, i) for i, a in enumerate(raw.get("accounts") or []))
    ix_raw = raw.get("instruction") or {}
    if not isinstance(ix_raw, dict):
        raise AbiError("instruction must be an object")
    ix_allowed = {"length", "opcode_offset", "opcode_size", "opcode_value",
                  "discriminator_hex", "symbolic", "data_offset"}
    ix_unknown = set(ix_raw) - ix_allowed
    if ix_unknown:
        raise AbiError(f"instruction has unknown fields: {sorted(ix_unknown)}")
    instruction = InstructionAbi(
        length=ix_raw.get("length", 0),
        opcode_offset=ix_raw.get("opcode_offset", 0 if ix_raw.get("length", 0) else None),
        opcode_size=ix_raw.get("opcode_size", 8),
        opcode_value=ix_raw.get("opcode_value"),
        discriminator_hex=ix_raw.get("discriminator_hex"),
        symbolic=bool(ix_raw.get("symbolic", True)),
    )
    returns = raw.get("returns") or {}
    return AbiLayout(
        name=raw.get("name") or "custom",
        accounts=accounts,
        instruction=instruction,
        accept_r0=returns.get("accept", raw.get("accept_r0", 0)),
        reject_r0=returns.get("reject", raw.get("reject_r0", 1)),
        program_id=raw.get("program_id", PROGRAM_ID),
        realloc_bytes=raw.get("realloc_bytes", MAX_PERMITTED_DATA_INCREASE),
        schema=schema,
    )


def load_layout(source, opcode=None):
    """Load a built-in profile name, a JSON path, or an already-parsed dict."""
    if isinstance(source, AbiLayout):
        layout = source
    elif isinstance(source, dict):
        layout = layout_from_dict(source)
    elif isinstance(source, (str, Path)):
        text = str(source)
        if text in BUILTIN_LAYOUTS:
            layout = BUILTIN_LAYOUTS[text]()
        else:
            path = Path(text)
            if not path.is_file():
                raise AbiError(f"unknown ABI profile {text!r}")
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, UnicodeError, json.JSONDecodeError) as exc:
                raise AbiError(f"cannot read ABI profile {path}: {exc}") from exc
            if isinstance(raw, dict) and raw.get("name") in BUILTIN_LAYOUTS and "accounts" not in raw:
                layout = BUILTIN_LAYOUTS[raw["name"]]()
            else:
                layout = layout_from_dict(raw)
    else:
        raise AbiError("ABI profile must be a name, path, or object")
    if opcode is not None:
        ix = layout.instruction
        layout = AbiLayout(
            name=layout.name,
            accounts=layout.accounts,
            instruction=InstructionAbi(
                length=ix.length,
                opcode_offset=ix.opcode_offset if ix.opcode_offset is not None else 0,
                opcode_size=ix.opcode_size,
                opcode_value=_u64(opcode, "opcode"),
                discriminator_hex=ix.discriminator_hex,
                symbolic=ix.symbolic,
            ),
            accept_r0=layout.accept_r0,
            reject_r0=layout.reject_r0,
            program_id=layout.program_id,
            realloc_bytes=layout.realloc_bytes,
            schema=layout.schema,
        )
    return layout


def _put_bytes(mem, offset, data):
    padded = data + b"\0" * (_align8(len(data)) - len(data))
    for i in range(0, len(padded), 8):
        mem[INPUT + offset + i] = struct.unpack_from("<Q", padded, i)[0]


def serialize_input(layout, account_words=None, instruction=None, opcode=None):
    """Build the aligned ABI memory map for ``layout``.

    ``account_words`` is a sequence of per-account word lists.  ``instruction``
    is raw bytes, a list of u64 words, or ``None`` for zeros.  Symbolic Z3
    words are stored as-is when the corresponding slice is 8-byte aligned.
    """
    account_words = list(account_words or [])
    if len(account_words) != len(layout.accounts):
        raise AbiError("account word list does not match the ABI account count")
    mem = {}
    _put_bytes(mem, 0, struct.pack("<Q", len(layout.accounts)))
    cursor = 8
    pid = layout.program_id
    for i, acct in enumerate(layout.accounts):
        owner = pid if acct.owner_is_program else bytes([1]) * 32
        header = struct.pack(
            "<4B4x32s32sQQ",
            0xFF,
            1 if acct.signer else 0,
            1 if acct.writable else 0,
            1 if acct.executable else 0,
            layout.account_key(i),
            owner,
            acct.lamports,
            acct.data_len,
        )
        _put_bytes(mem, cursor, header)
        data_off = cursor + ACCOUNT_HEADER
        words = list(account_words[i])
        if len(words) != acct.word_count:
            raise AbiError(f"account {i} needs {acct.word_count} data words")
        if acct.data_len % 8 == 0:
            for w, value in enumerate(words):
                mem[INPUT + data_off + 8 * w] = value
        else:
            raw = b"".join(struct.pack("<Q", int(v) if isinstance(v, int) else 0) for v in words)
            _put_bytes(mem, data_off, raw[:acct.data_len])
        cursor = data_off + _align8(acct.data_len)
        if layout.realloc_bytes:
            _put_bytes(mem, cursor, b"\0" * layout.realloc_bytes)
            cursor += layout.realloc_bytes
        _put_bytes(mem, cursor, struct.pack("<Q", 0))  # rent epoch
        cursor += 8
    ix = layout.instruction
    _put_bytes(mem, cursor, struct.pack("<Q", ix.length))
    data_off = cursor + 8
    payload = _instruction_bytes(ix, instruction, opcode)
    if isinstance(payload, (bytes, bytearray)):
        if len(payload) != ix.length:
            raise AbiError("instruction payload length does not match the ABI")
        if ix.length:
            _put_bytes(mem, data_off, bytes(payload))
    else:
        words = list(payload)
        if ix.length % 8 or len(words) != ix.length // 8:
            raise AbiError("symbolic instruction words require a length multiple of 8")
        for w, value in enumerate(words):
            mem[INPUT + data_off + 8 * w] = value
    cursor = data_off + ix.length
    _put_bytes(mem, cursor, pid)
    return mem


def _instruction_bytes(ix, instruction, opcode):
    if instruction is None:
        if ix.length % 8 == 0:
            words = [0] * (ix.length // 8)
            payload = words
        else:
            payload = b"\0" * ix.length
    elif isinstance(instruction, (bytes, bytearray)):
        payload = bytes(instruction)
    else:
        payload = list(instruction)
    opcode_value = ix.opcode_value if opcode is None else opcode
    if ix.discriminator_hex:
        disc = bytes.fromhex(ix.discriminator_hex)
        if isinstance(payload, (bytes, bytearray)):
            payload = disc + payload[len(disc):]
        else:
            words = list(payload)
            if ix.length % 8 == 0 and all(isinstance(word, int) for word in words):
                # Concrete words take a discriminator of any length.
                raw = b"".join(struct.pack("<Q", word) for word in words)
                raw = disc + raw[len(disc):]
                words = [struct.unpack_from("<Q", raw, i)[0] for i in range(0, len(raw), 8)]
            elif len(disc) != 8 or ix.length < 8 or ix.length % 8:
                raise AbiError(
                    "symbolic discriminator overlay requires an 8-byte discriminator"
                )
            else:
                words[0] = int.from_bytes(disc, "little")
            payload = words
    if opcode_value is not None and ix.opcode_offset is not None:
        if isinstance(payload, (bytes, bytearray)):
            buf = bytearray(payload)
            if ix.opcode_size == 8:
                struct.pack_into("<Q", buf, ix.opcode_offset, opcode_value)
            else:
                buf[ix.opcode_offset] = opcode_value & 0xFF
            payload = bytes(buf)
        else:
            if ix.opcode_size != 8 or ix.opcode_offset % 8:
                raise AbiError("symbolic opcode overlay requires an 8-byte aligned opcode")
            payload = list(payload)
            payload[ix.opcode_offset // 8] = opcode_value
    return payload


def elf_text(image):
    """Return the executable sBPF text of an ELF64 image.

    Crust finance ELFs keep a single loadable segment at file offset 120.
    Hello and many Rust toolchains emit a read-only segment first; this
    parser follows program headers instead of assuming that offset.
    """
    if not isinstance(image, (bytes, bytearray)) or len(image) < 64:
        raise AbiError("artifact is too small to be an ELF64 image")
    if image[:4] != b"\x7fELF" or image[4] != 2 or image[5] != 1:
        raise AbiError("artifact is not a little-endian ELF64 image")
    e_phoff, e_phentsize, e_phnum = struct.unpack_from("<Q", image, 32)[0], \
        struct.unpack_from("<H", image, 54)[0], struct.unpack_from("<H", image, 56)[0]
    if e_phentsize < 56 or e_phnum == 0:
        raise AbiError("ELF has no program headers")
    executable = []
    loads = []
    for i in range(e_phnum):
        off = e_phoff + i * e_phentsize
        if off + 56 > len(image):
            raise AbiError("ELF program header is truncated")
        p_type, p_flags, p_offset, p_vaddr, _paddr, p_filesz, _memsz, _align = struct.unpack_from(
            "<IIQQQQQQ", image, off)
        if p_type != 1:  # PT_LOAD
            continue
        if p_offset + p_filesz > len(image):
            raise AbiError("ELF load segment is truncated")
        segment = bytes(image[p_offset:p_offset + p_filesz])
        loads.append((p_vaddr, p_flags, segment, p_offset))
        if p_flags & 1:
            executable.append((p_vaddr, segment, p_offset))
    chosen = None
    for vaddr, segment, offset in executable:
        if vaddr == 1 << 32 or chosen is None:
            chosen = (segment, offset, vaddr)
            if vaddr == 1 << 32:
                break
    if chosen is None:
        for vaddr, _flags, segment, offset in loads:
            if vaddr == 1 << 32:
                chosen = (segment, offset, vaddr)
                break
    if chosen is None and loads:
        chosen = (loads[-1][2], loads[-1][3], loads[-1][0])
    if chosen is None:
        raise AbiError("ELF has no loadable sBPF text")
    text, offset, vaddr = chosen
    if len(text) < 8 or len(text) % 8:
        raise AbiError("sBPF text length is not a positive multiple of 8")
    e_entry = struct.unpack_from("<Q", image, 24)[0]
    if vaddr <= e_entry < vaddr + len(text) and (e_entry - vaddr) % 8 == 0:
        entry_pc = (e_entry - vaddr) // 8
    elif offset <= e_entry < offset + len(text) and (e_entry - offset) % 8 == 0:
        entry_pc = (e_entry - offset) // 8
    else:
        raise AbiError("ELF entry point is outside the executable sBPF text")
    return text, offset, entry_pc


def read_words(mem, offset, count):
    return [mem[INPUT + offset + 8 * i] for i in range(count)]
