// Generated from crust/anchor-abi/v1 by crust client-gen. Do not edit.
export const ABI = {
  "schema": "crust/anchor-abi/v1",
  "program": "x402_settlement",
  "version": "0.1.0",
  "address": "11111111111111111111111111111111",
  "idlSpec": "0.1.0",
  "byteOrder": "little",
  "discriminator": {
    "bytes": 8,
    "instructionPrefix": "global:",
    "accountPrefix": "account:",
    "eventPrefix": "event:"
  },
  "customErrorOffset": 6000,
  "instructions": [
    {
      "name": "initialize",
      "rustName": "initialize",
      "preimage": "global:initialize",
      "discriminator": {
        "bytes": [
          175,
          175,
          109,
          31,
          13,
          152,
          155,
          237
        ],
        "hex": "afaf6d1f0d989bed",
        "u64": 17121445590508351407
      },
      "bytes": 10,
      "accounts": [
        {
          "name": "settlement_state",
          "isSigner": false,
          "isWritable": true
        },
        {
          "name": "authority",
          "isSigner": true,
          "isWritable": true
        },
        {
          "name": "system_program",
          "isSigner": false,
          "isWritable": false
        }
      ],
      "args": [
        {
          "name": "fee_rate",
          "type": "u16",
          "offset": 8,
          "bytes": 2,
          "variable": false
        }
      ],
      "docs": [
        "Create the settlement state. fee_rate is basis points, at most 10_000."
      ]
    },
    {
      "name": "create_escrow",
      "rustName": "create_escrow",
      "preimage": "global:create_escrow",
      "discriminator": {
        "bytes": [
          253,
          215,
          165,
          116,
          36,
          108,
          68,
          80
        ],
        "hex": "fdd7a574246c4450",
        "u64": 5783866725282207741
      },
      "bytes": 160,
      "accounts": [
        {
          "name": "escrow",
          "isSigner": false,
          "isWritable": true
        },
        {
          "name": "sender",
          "isSigner": true,
          "isWritable": true
        },
        {
          "name": "sender_token",
          "isSigner": false,
          "isWritable": true
        },
        {
          "name": "escrow_token",
          "isSigner": false,
          "isWritable": true
        },
        {
          "name": "settlement_state",
          "isSigner": false,
          "isWritable": true
        },
        {
          "name": "token_program",
          "isSigner": false,
          "isWritable": false
        },
        {
          "name": "system_program",
          "isSigner": false,
          "isWritable": false
        }
      ],
      "args": [
        {
          "name": "amount",
          "type": "u64",
          "offset": 8,
          "bytes": 8,
          "variable": false
        },
        {
          "name": "recipient",
          "type": "pubkey",
          "offset": 16,
          "bytes": 32,
          "variable": false
        },
        {
          "name": "mint",
          "type": "pubkey",
          "offset": 48,
          "bytes": 32,
          "variable": false
        },
        {
          "name": "arbiter",
          "type": "pubkey",
          "offset": 80,
          "bytes": 32,
          "variable": false
        },
        {
          "name": "payment_nonce",
          "type": "u64",
          "offset": 112,
          "bytes": 8,
          "variable": false
        },
        {
          "name": "expires_at",
          "type": "u64",
          "offset": 120,
          "bytes": 8,
          "variable": false
        },
        {
          "name": "signature_hash",
          "type": "pubkey",
          "offset": 128,
          "bytes": 32,
          "variable": false
        }
      ],
      "docs": [
        "Lock amount of mint for recipient until release or timeout refund. payment_nonce and signature_hash must be unused."
      ]
    },
    {
      "name": "release_escrow",
      "rustName": "release_escrow",
      "preimage": "global:release_escrow",
      "discriminator": {
        "bytes": [
          146,
          253,
          129,
          233,
          20,
          145,
          181,
          206
        ],
        "hex": "92fd81e91491b5ce",
        "u64": 14894970861600767378
      },
      "bytes": 40,
      "accounts": [
        {
          "name": "escrow",
          "isSigner": false,
          "isWritable": true
        },
        {
          "name": "escrow_token",
          "isSigner": false,
          "isWritable": true
        },
        {
          "name": "recipient_token",
          "isSigner": false,
          "isWritable": true
        },
        {
          "name": "treasury_token",
          "isSigner": false,
          "isWritable": true
        },
        {
          "name": "caller",
          "isSigner": true,
          "isWritable": false
        },
        {
          "name": "settlement_state",
          "isSigner": false,
          "isWritable": false
        },
        {
          "name": "settled_nonce",
          "isSigner": false,
          "isWritable": true
        },
        {
          "name": "token_program",
          "isSigner": false,
          "isWritable": false
        }
      ],
      "args": [
        {
          "name": "signature_hash",
          "type": "pubkey",
          "offset": 8,
          "bytes": 32,
          "variable": false
        }
      ],
      "docs": [
        "Pay recipient_amount and fee_amount. Caller must be escrow.sender or escrow.arbiter. recipient_token.owner must equal escrow.recipient."
      ]
    },
    {
      "name": "refund_escrow",
      "rustName": "refund_escrow",
      "preimage": "global:refund_escrow",
      "discriminator": {
        "bytes": [
          107,
          186,
          89,
          99,
          26,
          194,
          23,
          204
        ],
        "hex": "6bba59631ac217cc",
        "u64": 14706436526793407083
      },
      "bytes": 8,
      "accounts": [
        {
          "name": "escrow",
          "isSigner": false,
          "isWritable": true
        },
        {
          "name": "sender",
          "isSigner": true,
          "isWritable": true
        },
        {
          "name": "sender_token",
          "isSigner": false,
          "isWritable": true
        },
        {
          "name": "escrow_token",
          "isSigner": false,
          "isWritable": true
        },
        {
          "name": "token_program",
          "isSigner": false,
          "isWritable": false
        }
      ],
      "args": [],
      "docs": [
        "Refund the full escrow amount to escrow.sender only when now >= expires_at."
      ]
    },
    {
      "name": "record_payment",
      "rustName": "record_payment",
      "preimage": "global:record_payment",
      "discriminator": {
        "bytes": [
          226,
          154,
          10,
          27,
          9,
          14,
          148,
          137
        ],
        "hex": "e29a0a1b090e9489",
        "u64": 9913564112020478690
      },
      "bytes": 192,
      "accounts": [
        {
          "name": "payment_record",
          "isSigner": false,
          "isWritable": true
        },
        {
          "name": "settled_nonce",
          "isSigner": false,
          "isWritable": true
        },
        {
          "name": "payer",
          "isSigner": true,
          "isWritable": true
        },
        {
          "name": "settlement_state",
          "isSigner": false,
          "isWritable": true
        },
        {
          "name": "system_program",
          "isSigner": false,
          "isWritable": false
        }
      ],
      "args": [
        {
          "name": "from_agent",
          "type": "pubkey",
          "offset": 8,
          "bytes": 32,
          "variable": false
        },
        {
          "name": "to_agent",
          "type": "pubkey",
          "offset": 40,
          "bytes": 32,
          "variable": false
        },
        {
          "name": "mint",
          "type": "pubkey",
          "offset": 72,
          "bytes": 32,
          "variable": false
        },
        {
          "name": "pay_to",
          "type": "pubkey",
          "offset": 104,
          "bytes": 32,
          "variable": false
        },
        {
          "name": "amount",
          "type": "u64",
          "offset": 136,
          "bytes": 8,
          "variable": false
        },
        {
          "name": "required_amount",
          "type": "u64",
          "offset": 144,
          "bytes": 8,
          "variable": false
        },
        {
          "name": "payment_nonce",
          "type": "u64",
          "offset": 152,
          "bytes": 8,
          "variable": false
        },
        {
          "name": "signature_hash",
          "type": "pubkey",
          "offset": 160,
          "bytes": 32,
          "variable": false
        }
      ],
      "docs": [
        "Record an exact payment: paid amount equals required amount, bound to mint and pay_to, consuming payment_nonce and signature_hash."
      ]
    }
  ],
  "accounts": [
    {
      "name": "SettlementState",
      "kind": "struct",
      "bytes": 58,
      "variable": false,
      "fields": [
        {
          "name": "authority",
          "type": "pubkey",
          "offset": 8,
          "bytes": 32,
          "variable": false
        },
        {
          "name": "total_escrows",
          "type": "u64",
          "offset": 40,
          "bytes": 8,
          "variable": false
        },
        {
          "name": "total_volume",
          "type": "u64",
          "offset": 48,
          "bytes": 8,
          "variable": false
        },
        {
          "name": "fee_rate",
          "type": "u16",
          "offset": 56,
          "bytes": 2,
          "variable": false
        }
      ],
      "discriminator": {
        "bytes": [
          32,
          107,
          224,
          72,
          68,
          162,
          247,
          192
        ],
        "hex": "206be04844a2f7c0",
        "u64": 13904760788693838624
      }
    },
    {
      "name": "Escrow",
      "kind": "struct",
      "bytes": 211,
      "variable": false,
      "fields": [
        {
          "name": "sender",
          "type": "pubkey",
          "offset": 8,
          "bytes": 32,
          "variable": false
        },
        {
          "name": "recipient",
          "type": "pubkey",
          "offset": 40,
          "bytes": 32,
          "variable": false
        },
        {
          "name": "arbiter",
          "type": "pubkey",
          "offset": 72,
          "bytes": 32,
          "variable": false
        },
        {
          "name": "mint",
          "type": "pubkey",
          "offset": 104,
          "bytes": 32,
          "variable": false
        },
        {
          "name": "amount",
          "type": "u64",
          "offset": 136,
          "bytes": 8,
          "variable": false
        },
        {
          "name": "fee_bps",
          "type": "u16",
          "offset": 144,
          "bytes": 2,
          "variable": false
        },
        {
          "name": "payment_nonce",
          "type": "u64",
          "offset": 146,
          "bytes": 8,
          "variable": false
        },
        {
          "name": "signature_hash",
          "type": "pubkey",
          "offset": 154,
          "bytes": 32,
          "variable": false
        },
        {
          "name": "status",
          "type": "u8",
          "offset": 186,
          "bytes": 1,
          "variable": false
        },
        {
          "name": "created_at",
          "type": "u64",
          "offset": 187,
          "bytes": 8,
          "variable": false
        },
        {
          "name": "expires_at",
          "type": "u64",
          "offset": 195,
          "bytes": 8,
          "variable": false
        },
        {
          "name": "released_at",
          "type": "u64",
          "offset": 203,
          "bytes": 8,
          "variable": false
        }
      ],
      "discriminator": {
        "bytes": [
          31,
          213,
          123,
          187,
          186,
          22,
          218,
          155
        ],
        "hex": "1fd57bbbba16da9b",
        "u64": 11230313612066936095
      }
    },
    {
      "name": "PaymentRecord",
      "kind": "struct",
      "bytes": 192,
      "variable": false,
      "fields": [
        {
          "name": "from_agent",
          "type": "pubkey",
          "offset": 8,
          "bytes": 32,
          "variable": false
        },
        {
          "name": "to_agent",
          "type": "pubkey",
          "offset": 40,
          "bytes": 32,
          "variable": false
        },
        {
          "name": "mint",
          "type": "pubkey",
          "offset": 72,
          "bytes": 32,
          "variable": false
        },
        {
          "name": "pay_to",
          "type": "pubkey",
          "offset": 104,
          "bytes": 32,
          "variable": false
        },
        {
          "name": "amount",
          "type": "u64",
          "offset": 136,
          "bytes": 8,
          "variable": false
        },
        {
          "name": "payment_nonce",
          "type": "u64",
          "offset": 144,
          "bytes": 8,
          "variable": false
        },
        {
          "name": "signature_hash",
          "type": "pubkey",
          "offset": 152,
          "bytes": 32,
          "variable": false
        },
        {
          "name": "timestamp",
          "type": "u64",
          "offset": 184,
          "bytes": 8,
          "variable": false
        }
      ],
      "discriminator": {
        "bytes": [
          202,
          168,
          56,
          249,
          127,
          226,
          86,
          226
        ],
        "hex": "caa838f97fe256e2",
        "u64": 16309472139838793930
      }
    },
    {
      "name": "SettledNonce",
      "kind": "struct",
      "bytes": 49,
      "variable": false,
      "fields": [
        {
          "name": "payment_nonce",
          "type": "u64",
          "offset": 8,
          "bytes": 8,
          "variable": false
        },
        {
          "name": "signature_hash",
          "type": "pubkey",
          "offset": 16,
          "bytes": 32,
          "variable": false
        },
        {
          "name": "used",
          "type": "bool",
          "offset": 48,
          "bytes": 1,
          "variable": false
        }
      ],
      "discriminator": {
        "bytes": [
          31,
          9,
          31,
          131,
          42,
          171,
          58,
          30
        ],
        "hex": "1f091f832aab3a1e",
        "u64": 2178241568863881503
      }
    }
  ],
  "types": [],
  "events": [],
  "errors": [
    {
      "code": 6000,
      "name": "EscrowAlreadyProcessed",
      "msg": "escrow has already been processed"
    },
    {
      "code": 6001,
      "name": "UnauthorizedRelease",
      "msg": "only escrow.sender or escrow.arbiter can release"
    },
    {
      "code": 6002,
      "name": "RecipientOwnerMismatch",
      "msg": "recipient_token_account.owner must equal escrow.recipient"
    },
    {
      "code": 6003,
      "name": "NonceAlreadySettled",
      "msg": "payment_nonce or signature_hash already settled"
    },
    {
      "code": 6004,
      "name": "RefundTooEarly",
      "msg": "refund requires now >= expires_at"
    },
    {
      "code": 6005,
      "name": "RefundDestinationMismatch",
      "msg": "refund destination must be escrow.sender"
    },
    {
      "code": 6006,
      "name": "AmountMismatch",
      "msg": "paid amount must equal required amount"
    },
    {
      "code": 6007,
      "name": "MintMismatch",
      "msg": "payment mint must equal required mint"
    },
    {
      "code": 6008,
      "name": "PayToMismatch",
      "msg": "payment pay_to must equal required pay_to"
    },
    {
      "code": 6009,
      "name": "ZeroAmount",
      "msg": "amount must be greater than zero"
    },
    {
      "code": 6010,
      "name": "FeeOverflow",
      "msg": "fee arithmetic overflowed"
    },
    {
      "code": 6011,
      "name": "ExpiredEscrow",
      "msg": "release is refused at or after expires_at"
    }
  ]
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

export type InitializeArgs = {
  feeRate: number;
};

export function initializeInstruction(programId: string, accounts: { settlementState: string, authority: string, systemProgram: string }, args: InitializeArgs): Instruction {
  const data = new Uint8Array(10);
  data.set([175, 175, 109, 31, 13, 152, 155, 237], 0);
  writeUint(data, 8, Number(args.feeRate), 2);
  return {
    programId,
    accounts: [
      { address: accounts.settlementState, isSigner: false, isWritable: true },
      { address: accounts.authority, isSigner: true, isWritable: true },
      { address: accounts.systemProgram, isSigner: false, isWritable: false },
    ],
    data,
  };
}

export type CreateEscrowArgs = {
  amount: bigint;
  recipient: Uint8Array;
  mint: Uint8Array;
  arbiter: Uint8Array;
  paymentNonce: bigint;
  expiresAt: bigint;
  signatureHash: Uint8Array;
};

export function createEscrowInstruction(programId: string, accounts: { escrow: string, sender: string, senderToken: string, escrowToken: string, settlementState: string, tokenProgram: string, systemProgram: string }, args: CreateEscrowArgs): Instruction {
  const data = new Uint8Array(160);
  data.set([253, 215, 165, 116, 36, 108, 68, 80], 0);
  writeU64(data, 8, args.amount);
  writePubkey(data, 16, args.recipient);
  writePubkey(data, 48, args.mint);
  writePubkey(data, 80, args.arbiter);
  writeU64(data, 112, args.paymentNonce);
  writeU64(data, 120, args.expiresAt);
  writePubkey(data, 128, args.signatureHash);
  return {
    programId,
    accounts: [
      { address: accounts.escrow, isSigner: false, isWritable: true },
      { address: accounts.sender, isSigner: true, isWritable: true },
      { address: accounts.senderToken, isSigner: false, isWritable: true },
      { address: accounts.escrowToken, isSigner: false, isWritable: true },
      { address: accounts.settlementState, isSigner: false, isWritable: true },
      { address: accounts.tokenProgram, isSigner: false, isWritable: false },
      { address: accounts.systemProgram, isSigner: false, isWritable: false },
    ],
    data,
  };
}

export type ReleaseEscrowArgs = {
  signatureHash: Uint8Array;
};

export function releaseEscrowInstruction(programId: string, accounts: { escrow: string, escrowToken: string, recipientToken: string, treasuryToken: string, caller: string, settlementState: string, settledNonce: string, tokenProgram: string }, args: ReleaseEscrowArgs): Instruction {
  const data = new Uint8Array(40);
  data.set([146, 253, 129, 233, 20, 145, 181, 206], 0);
  writePubkey(data, 8, args.signatureHash);
  return {
    programId,
    accounts: [
      { address: accounts.escrow, isSigner: false, isWritable: true },
      { address: accounts.escrowToken, isSigner: false, isWritable: true },
      { address: accounts.recipientToken, isSigner: false, isWritable: true },
      { address: accounts.treasuryToken, isSigner: false, isWritable: true },
      { address: accounts.caller, isSigner: true, isWritable: false },
      { address: accounts.settlementState, isSigner: false, isWritable: false },
      { address: accounts.settledNonce, isSigner: false, isWritable: true },
      { address: accounts.tokenProgram, isSigner: false, isWritable: false },
    ],
    data,
  };
}

export type RefundEscrowArgs = {
};

export function refundEscrowInstruction(programId: string, accounts: { escrow: string, sender: string, senderToken: string, escrowToken: string, tokenProgram: string }, args: Record<string, never> = {}): Instruction {
  const data = new Uint8Array(8);
  data.set([107, 186, 89, 99, 26, 194, 23, 204], 0);
  return {
    programId,
    accounts: [
      { address: accounts.escrow, isSigner: false, isWritable: true },
      { address: accounts.sender, isSigner: true, isWritable: true },
      { address: accounts.senderToken, isSigner: false, isWritable: true },
      { address: accounts.escrowToken, isSigner: false, isWritable: true },
      { address: accounts.tokenProgram, isSigner: false, isWritable: false },
    ],
    data,
  };
}

export type RecordPaymentArgs = {
  fromAgent: Uint8Array;
  toAgent: Uint8Array;
  mint: Uint8Array;
  payTo: Uint8Array;
  amount: bigint;
  requiredAmount: bigint;
  paymentNonce: bigint;
  signatureHash: Uint8Array;
};

export function recordPaymentInstruction(programId: string, accounts: { paymentRecord: string, settledNonce: string, payer: string, settlementState: string, systemProgram: string }, args: RecordPaymentArgs): Instruction {
  const data = new Uint8Array(192);
  data.set([226, 154, 10, 27, 9, 14, 148, 137], 0);
  writePubkey(data, 8, args.fromAgent);
  writePubkey(data, 40, args.toAgent);
  writePubkey(data, 72, args.mint);
  writePubkey(data, 104, args.payTo);
  writeU64(data, 136, args.amount);
  writeU64(data, 144, args.requiredAmount);
  writeU64(data, 152, args.paymentNonce);
  writePubkey(data, 160, args.signatureHash);
  return {
    programId,
    accounts: [
      { address: accounts.paymentRecord, isSigner: false, isWritable: true },
      { address: accounts.settledNonce, isSigner: false, isWritable: true },
      { address: accounts.payer, isSigner: true, isWritable: true },
      { address: accounts.settlementState, isSigner: false, isWritable: true },
      { address: accounts.systemProgram, isSigner: false, isWritable: false },
    ],
    data,
  };
}

export function decodeCustomError(code: number): string | undefined {
  switch (code) {
    case 6000: return "EscrowAlreadyProcessed";
    case 6001: return "UnauthorizedRelease";
    case 6002: return "RecipientOwnerMismatch";
    case 6003: return "NonceAlreadySettled";
    case 6004: return "RefundTooEarly";
    case 6005: return "RefundDestinationMismatch";
    case 6006: return "AmountMismatch";
    case 6007: return "MintMismatch";
    case 6008: return "PayToMismatch";
    case 6009: return "ZeroAmount";
    case 6010: return "FeeOverflow";
    case 6011: return "ExpiredEscrow";
    default: return undefined;
  }
}
