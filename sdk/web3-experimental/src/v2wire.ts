/**
 * Reader for v2 transaction wire bytes (SIMD-0759) as written by
 * `@solana/web3.js@4.0.0-experimental` `TransactionV2.serialize()`.
 *
 *   1 B  version = 0x82
 *   3 B  num_required_signatures, num_readonly_signed, num_readonly_unsigned
 *   4 B  config mask (u32 LE): 0x3 priority fee (u64), 0x4 CU limit (u32),
 *        0x8 loaded accounts data size limit (u32), 0x10 heap size (u32)
 *  32 B  recent blockhash
 *   1 B  instruction count, 1 B address count
 *  32 B x N addresses (signers first, fee payer at 0)
 *   4 B x K config values, in mask-bit order
 *   4 B x I instruction headers: program index, account count, data length (u16 LE)
 *   ...  instruction payloads: account indices, then data
 *   ...  one typed signature per required signer: 0x00|64 B Ed25519, or
 *        0x01|bump|1,312 B ML-DSA-44 key|2,420 B signature
 *
 * It reads bytes only. It holds no key, verifies no signature and contacts no network.
 */

export interface V2Config {
  priorityFeeLamports?: bigint;
  computeUnitLimit?: number;
  loadedAccountsDataSizeLimit?: number;
  heapSize?: number;
}

export interface V2Instruction {
  programIdIndex: number;
  accountIndexes: number[];
  data: Uint8Array;
}

export interface V2Transaction {
  version: 2;
  header: { numRequiredSignatures: number; numReadonlySignedAccounts: number; numReadonlyUnsignedAccounts: number };
  configMask: number;
  config: V2Config;
  recentBlockhash: Uint8Array;
  addresses: Uint8Array[];
  instructions: V2Instruction[];
  /** Message bytes, which every signer signs. */
  message: Uint8Array;
  signatures: { scheme: "ed25519" | "ml-dsa-44"; missing: boolean; bytes: Uint8Array }[];
}

class Reader {
  at = 0;
  readonly b: Uint8Array;
  constructor(b: Uint8Array) { this.b = b; }
  take(n: number): Uint8Array {
    if (n < 0 || this.at + n > this.b.length) throw new Error(`v2 transaction ends early at byte ${this.at}`);
    const s = this.b.subarray(this.at, this.at + n);
    this.at += n;
    return s;
  }
  u8(): number { return this.take(1)[0]!; }
  u16(): number { const s = this.take(2); return s[0]! | (s[1]! << 8); }
  u32(): number { const s = this.take(4); return (s[0]! | (s[1]! << 8) | (s[2]! << 16) | (s[3]! << 24)) >>> 0; }
  u64(): bigint { let v = 0n; const s = this.take(8); for (let i = 7; i >= 0; i--) v = (v << 8n) | BigInt(s[i]!); return v; }
}

const KNOWN_MASK = 0x3 | 0x4 | 0x8 | 0x10;

export function readV2Transaction(wire: Uint8Array): V2Transaction {
  const r = new Reader(wire);
  const version = r.u8();
  if (version !== 0x82) throw new Error(`not a v2 transaction: first byte 0x${version.toString(16)}`);
  const header = { numRequiredSignatures: r.u8(), numReadonlySignedAccounts: r.u8(), numReadonlyUnsignedAccounts: r.u8() };
  if (header.numRequiredSignatures < 1 || header.numRequiredSignatures > 12) throw new Error("v2 transactions require 1 to 12 signers");
  const configMask = r.u32();
  if ((configMask & ~KNOWN_MASK) !== 0) throw new Error("unknown bits in the v2 config mask");
  const feeBits = configMask & 0x3;
  if (feeBits === 1 || feeBits === 2) throw new Error("invalid priority fee bits in the v2 config mask");
  const recentBlockhash = r.take(32);
  const numInstructions = r.u8(), numAddresses = r.u8();
  if (numInstructions > 64 || numAddresses > 64) throw new Error("v2 transactions hold at most 64 instructions and 64 addresses");
  if (header.numRequiredSignatures > numAddresses) throw new Error("more required signers than addresses");
  const addresses: Uint8Array[] = [];
  const seen = new Set<string>();
  for (let i = 0; i < numAddresses; i++) {
    const a = r.take(32).slice();
    const key = Array.from(a).join(",");
    if (seen.has(key)) throw new Error("an address appears twice");
    seen.add(key);
    addresses.push(a);
  }
  const config: V2Config = {};
  if (feeBits === 0x3) config.priorityFeeLamports = r.u64();
  if (configMask & 0x4) config.computeUnitLimit = r.u32();
  if (configMask & 0x8) config.loadedAccountsDataSizeLimit = r.u32();
  if (configMask & 0x10) config.heapSize = r.u32();
  const heads: { p: number; a: number; d: number }[] = [];
  for (let i = 0; i < numInstructions; i++) heads.push({ p: r.u8(), a: r.u8(), d: r.u16() });
  const instructions: V2Instruction[] = heads.map((h) => {
    if (h.p >= numAddresses) throw new Error("program index out of range");
    const accountIndexes = Array.from(r.take(h.a));
    if (accountIndexes.some((i) => i >= numAddresses)) throw new Error("account index out of range");
    return { programIdIndex: h.p, accountIndexes, data: r.take(h.d).slice() };
  });
  const message = wire.subarray(0, r.at);
  const signatures: V2Transaction["signatures"] = [];
  for (let i = 0; i < header.numRequiredSignatures; i++) {
    const tag = r.u8();
    if (tag === 0x00) {
      const bytes = r.take(64).slice();
      signatures.push({ scheme: "ed25519", missing: bytes.every((b) => b === 0), bytes });
    } else if (tag === 0x01) {
      r.take(1);
      const bytes = r.take(1312 + 2420).slice();
      signatures.push({ scheme: "ml-dsa-44", missing: false, bytes });
    } else throw new Error(`unknown typed signature tag 0x${tag.toString(16)}`);
  }
  if (r.at !== wire.length) throw new Error("trailing bytes after the v2 signatures");
  return { version: 2, header, configMask, config, recentBlockhash: recentBlockhash.slice(), addresses, instructions, message: message.slice(), signatures };
}

/** Size in bytes a v2 transaction would have with these typed signatures. */
export function v2Size(messageBytes: number, ed25519Signers: number, mlDsaSigners: number): number {
  return messageBytes + 65 * ed25519Signers + 3734 * mlDsaSigners;
}
