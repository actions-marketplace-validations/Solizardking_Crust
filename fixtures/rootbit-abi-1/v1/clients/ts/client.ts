// Generated from rootbit-abi-1 by crust client-gen. Do not edit.
export const ABI = {
  "schema": "crust/anchor-abi/v1",
  "origin": "rootbit-abi-1",
  "program": "vault",
  "version": "0.1.0",
  "address": null,
  "idlSpec": "rootbit-abi-1",
  "byteOrder": "little",
  "wire": {
    "instructionDiscriminator": false,
    "accountDiscriminator": false,
    "instructionBytes": 41
  },
  "discriminator": {
    "bytes": 8,
    "instructionPrefix": "global:",
    "accountPrefix": "account:",
    "eventPrefix": "event:",
    "note": "Anchor/Codama mapping only. Native Rootbit instruction data is packed inputs with no leading discriminator."
  },
  "customErrorOffset": 0,
  "instructions": [
    {
      "name": "vault",
      "rustName": "vault",
      "preimage": "global:vault",
      "discriminator": {
        "bytes": [
          3,
          235,
          215,
          215,
          66,
          231,
          178,
          223
        ],
        "hex": "03ebd7d742e7b2df",
        "u64": 16119200290587536131
      },
      "bytes": 41,
      "accounts": [
        {
          "name": "authority",
          "isSigner": true,
          "isWritable": true
        },
        {
          "name": "delegate",
          "isSigner": true,
          "isWritable": false
        },
        {
          "name": "vault",
          "isSigner": false,
          "isWritable": true
        },
        {
          "name": "mint",
          "isSigner": false,
          "isWritable": false
        }
      ],
      "args": [
        {
          "name": "amount",
          "type": "u64",
          "offset": 0,
          "bytes": 8,
          "variable": false
        },
        {
          "name": "bump",
          "type": "u8",
          "offset": 8,
          "bytes": 1,
          "variable": false
        },
        {
          "name": "owner",
          "type": "pubkey",
          "offset": 9,
          "bytes": 32,
          "variable": false
        }
      ],
      "docs": [
        "Mapped from rootbit-abi-1. Native Rootbit instruction bytes are the packed inputs; there is no leading Anchor discriminator."
      ]
    }
  ],
  "accounts": [
    {
      "name": "authority",
      "kind": "struct",
      "bytes": 0,
      "variable": false,
      "discriminator": {
        "bytes": [
          243,
          186,
          99,
          253,
          247,
          7,
          43,
          115
        ],
        "hex": "f3ba63fdf7072b73",
        "u64": 8298735500049758963
      },
      "fields": [],
      "signer": true,
      "writable": true,
      "flags": [
        "signer",
        "mut"
      ],
      "rootbitSize": 0
    },
    {
      "name": "delegate",
      "kind": "struct",
      "bytes": 0,
      "variable": false,
      "discriminator": {
        "bytes": [
          237,
          209,
          220,
          217,
          7,
          37,
          5,
          39
        ],
        "hex": "edd1dcd907250527",
        "u64": 2811694258012869101
      },
      "fields": [],
      "signer": true,
      "writable": false,
      "flags": [
        "signer"
      ],
      "rootbitSize": 0
    },
    {
      "name": "vault",
      "kind": "struct",
      "bytes": 41,
      "variable": false,
      "discriminator": {
        "bytes": [
          222,
          213,
          79,
          124,
          216,
          238,
          238,
          131
        ],
        "hex": "ded54f7cd8eeee83",
        "u64": 9506798476991649246
      },
      "fields": [
        {
          "name": "balance",
          "type": "u64",
          "offset": 0,
          "bytes": 8,
          "variable": false
        },
        {
          "name": "bump",
          "type": "u8",
          "offset": 8,
          "bytes": 1,
          "variable": false
        },
        {
          "name": "owner",
          "type": "pubkey",
          "offset": 9,
          "bytes": 32,
          "variable": false
        }
      ],
      "signer": false,
      "writable": true,
      "flags": [
        "mut",
        "owned"
      ],
      "rootbitSize": 41
    },
    {
      "name": "mint",
      "kind": "struct",
      "bytes": 0,
      "variable": false,
      "discriminator": {
        "bytes": [
          106,
          94,
          221,
          83,
          192,
          10,
          74,
          74
        ],
        "hex": "6a5edd53c00a4a4a",
        "u64": 5353102928240270954
      },
      "fields": [],
      "signer": false,
      "writable": false,
      "flags": [],
      "rootbitSize": 0
    }
  ],
  "types": [],
  "events": [],
  "errors": [
    {
      "name": "unauthorized",
      "code": 1,
      "msg": "authority did not sign"
    },
    {
      "name": "insufficient_funds",
      "code": 2,
      "msg": "vault balance is below the requested amount"
    },
    {
      "name": "invalid_amount",
      "code": 3,
      "msg": "amount must be non-zero"
    }
  ],
  "pdas": [],
  "rootbit": {
    "format": "rootbit-abi-1",
    "program": "vault",
    "accounts": [
      {
        "name": "authority",
        "signer": true,
        "writable": true,
        "flags": [
          "signer",
          "mut"
        ],
        "address": null,
        "size": 0,
        "fields": []
      },
      {
        "name": "delegate",
        "signer": true,
        "writable": false,
        "flags": [
          "signer"
        ],
        "address": null,
        "size": 0,
        "fields": []
      },
      {
        "name": "vault",
        "signer": false,
        "writable": true,
        "flags": [
          "mut",
          "owned"
        ],
        "address": null,
        "size": 41,
        "fields": [
          {
            "name": "balance",
            "type": "u64",
            "offset": 0,
            "bytes": 8,
            "variable": false
          },
          {
            "name": "bump",
            "type": "u8",
            "offset": 8,
            "bytes": 1,
            "variable": false
          },
          {
            "name": "owner",
            "type": "pubkey",
            "offset": 9,
            "bytes": 32,
            "variable": false
          }
        ]
      },
      {
        "name": "mint",
        "signer": false,
        "writable": false,
        "flags": [],
        "address": null,
        "size": 0,
        "fields": []
      }
    ],
    "inputs": [
      {
        "name": "amount",
        "type": "u64",
        "offset": 0,
        "bytes": 8,
        "variable": false
      },
      {
        "name": "bump",
        "type": "u8",
        "offset": 8,
        "bytes": 1,
        "variable": false
      },
      {
        "name": "owner",
        "type": "pubkey",
        "offset": 9,
        "bytes": 32,
        "variable": false
      }
    ],
    "instructionBytes": 41,
    "pdas": [],
    "errors": [
      {
        "name": "unauthorized",
        "code": 1,
        "msg": "authority did not sign"
      },
      {
        "name": "insufficient_funds",
        "code": 2,
        "msg": "vault balance is below the requested amount"
      },
      {
        "name": "invalid_amount",
        "code": 3,
        "msg": "amount must be non-zero"
      }
    ]
  }
} as const;

export type AccountMeta = {
  address: string;
  isSigner: boolean;
  isWritable: boolean;
};

export type Instruction = {
  programId: string;
  accounts: AccountMeta[];
  data: Uint8Array;
};

function writeU64(out: Uint8Array, offset: number, value: bigint): void {
  if (value < 0n || value > 0xffffffffffffffffn) {
    throw new Error("u64 out of range");
  }
  let n = value;
  for (let i = 0; i < 8; i++) {
    out[offset + i] = Number(n & 0xffn);
    n >>= 8n;
  }
}

function writeUint(out: Uint8Array, offset: number, value: number, bytes: number): void {
  let n = value >>> 0;
  for (let i = 0; i < bytes; i++) {
    out[offset + i] = n & 0xff;
    n >>>= 8;
  }
}

function writePubkey(out: Uint8Array, offset: number, value: Uint8Array): void {
  if (value.length !== 32) {
    throw new Error("pubkey must be 32 bytes");
  }
  out.set(value, offset);
}

export type VaultArgs = {
  amount: bigint;
  bump: number;
  owner: Uint8Array;
};

export function vaultInstruction(programId: string, accounts: { authority: string, delegate: string, vault: string, mint: string }, args: VaultArgs): Instruction {
  const data = new Uint8Array(41);
  writeU64(data, 0, args.amount);
  writeUint(data, 8, Number(args.bump), 1);
  writePubkey(data, 9, args.owner);
  return {
    programId,
    accounts: [
      { address: accounts.authority, isSigner: true, isWritable: true },
      { address: accounts.delegate, isSigner: true, isWritable: false },
      { address: accounts.vault, isSigner: false, isWritable: true },
      { address: accounts.mint, isSigner: false, isWritable: false },
    ],
    data,
  };
}

export function decodeCustomError(code: number): string | undefined {
  switch (code) {
    case 1: return "unauthorized";
    case 2: return "insufficient_funds";
    case 3: return "invalid_amount";
    default: return undefined;
  }
}
