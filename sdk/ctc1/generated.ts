// Generated from abi.json by generate.py. Do not edit.
export const ABI = {
  "schema": "crust/solana-abi/v1",
  "program": "ctc1-classical-transfer",
  "byteOrder": "little",
  "accountData": {
    "bytes": 96,
    "magic": "CTC1",
    "mode": {
      "offset": 4,
      "value": 0
    },
    "reserved": {
      "offset": 5,
      "bytes": 3
    },
    "fields": [
      {
        "name": "mint",
        "type": "bytes32",
        "offset": 8
      },
      {
        "name": "authority",
        "type": "bytes32",
        "offset": 40
      },
      {
        "name": "balance",
        "type": "u64",
        "offset": 72
      },
      {
        "name": "nonce",
        "type": "u64",
        "offset": 80
      },
      {
        "name": "epoch",
        "type": "u64",
        "offset": 88
      }
    ]
  },
  "transfer": {
    "bytes": 24,
    "fields": [
      {
        "name": "amount",
        "offset": 0
      },
      {
        "name": "nonce",
        "offset": 8
      },
      {
        "name": "epoch",
        "offset": 16
      }
    ],
    "accounts": [
      {
        "name": "source",
        "isSigner": true,
        "isWritable": true
      },
      {
        "name": "destination",
        "isSigner": false,
        "isWritable": true
      }
    ]
  }
} as const;

type TransferFields = typeof ABI.transfer.fields[number]["name"];
type CellFields = typeof ABI.accountData.fields[number];
export type Transfer = Readonly<Record<TransferFields, bigint>>;
export type Cell = Readonly<{ [F in CellFields as F["name"]]:
  F["type"] extends "bytes32" ? Uint8Array : bigint }>;

const MAX_U64 = (1n << 64n) - 1n;
function view(bytes: Uint8Array): DataView {
  return new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
}

export function encodeTransfer(input: Transfer): Uint8Array {
  const bytes = new Uint8Array(ABI.transfer.bytes);
  const data = view(bytes);
  for (const {name, offset} of ABI.transfer.fields) {
    const value = input[name];
    if (typeof value !== "bigint" || value < 0n || value > MAX_U64)
      throw new RangeError(name + " must be a bigint in u64 range");
    if ((name === "amount" || name === "epoch") && value === 0n)
      throw new RangeError(name + " must be positive");
    data.setBigUint64(offset, value, true);
  }
  return bytes;
}

export function decodeCell(bytes: Uint8Array): Cell {
  const layout = ABI.accountData;
  if (bytes.length !== layout.bytes ||
      [...layout.magic].some((c, i) => bytes[i] !== c.charCodeAt(0)) ||
      bytes[layout.mode.offset] !== layout.mode.value ||
      bytes.subarray(layout.reserved.offset, layout.reserved.offset + layout.reserved.bytes)
        .some(b => b !== 0))
    throw new Error("Invalid classical CTC1 cell");
  const data = view(bytes);
  const cell = Object.fromEntries(layout.fields.map(f => [f.name,
    f.type === "bytes32" ? Uint8Array.from(bytes.subarray(f.offset, f.offset + 32))
      : data.getBigUint64(f.offset, true)])) as Cell;
  if (cell.epoch === 0n) throw new Error("Invalid CTC1 epoch");
  return cell;
}

/** Transport-neutral instruction descriptor. No RPC, signing or deploy. */
export function transferInstruction(programId: string, source: string,
    destination: string, input: Transfer) {
  if (source === destination) throw new Error("CTC1 accounts must differ");
  const keys = {source, destination};
  return {
    programId,
    keys: ABI.transfer.accounts.map(({name, ...flags}) => ({pubkey: keys[name], ...flags})),
    data: encodeTransfer(input),
  };
}

/** Fixed vault profile. The source PDA signs only inside the CPI. */
export function payoutInstruction(programId: string, source: string, destination: string,
    state: string, controller: string, token: string, input: Transfer) {
  const accounts = [source, destination, state, controller, token];
  if (new Set([...accounts, programId]).size !== 6) throw new Error("Duplicate vault account");
  return {
    programId,
    keys: accounts.map((pubkey, i) => ({pubkey, isSigner: i === 3, isWritable: i < 3})),
    data: encodeTransfer(input),
  };
}
