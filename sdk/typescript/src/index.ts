/**
 * Crust SDK for TypeScript: check a build against its receipt, make instructions, read accounts.
 *
 * No dependencies, and it runs in browsers too. Nothing here holds a key, signs, or contacts a
 * network. Addresses are base58 strings and u64 values are bigint. Guide: sdk/README.md.
 */

export type Kind = "u64" | "pubkey";
export type Value = bigint | string;

export interface Idl {
  metadata: { name: string };
  instructions: {
    name: string;
    discriminator: number[];
    accounts: { name: string; signer?: boolean; writable?: boolean; address?: string; pda?: { seeds: { kind: string; path: string }[] } }[];
    args: { name: string; type: string }[];
  }[];
  accounts: { name: string; discriminator: number[] }[];
  types: { name: string; type: { kind: string; fields: { name: string; type: string }[] } }[];
  errors: { code: number; name: string; msg: string }[];
}

export interface AccountMeta { address: string; signer: boolean; writable: boolean }
/** Unsigned. Hand it to your wallet or client library. */
export interface Instruction { programId: string; accounts: AccountMeta[]; data: Uint8Array }

/** What `crust program` writes as `<name>.proof.json`. */
export interface Receipt {
  schema: string;
  program: string;
  network: string;
  source_sha256: string;
  elf_sha256: string;
  elf_bytes: number;
  status: string;
  bytes: { status: string };
  rules: { instruction: string; rule: string; line: number; status: string }[];
  limits: string[];
}

export const SYSTEM_PROGRAM = "11111111111111111111111111111111";
export const TOKEN_PROGRAM = "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA";

const ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz";
const SIZE: Record<Kind, number> = { u64: 8, pubkey: 32 };
const RUNTIME: Record<number, string> = {
  1: "an account is wrong: owner, type, signature, not writable, or a different token",
  2: "arithmetic failed, or trap or assert stopped it",
  3: "no instruction matches the accounts and data sent, or one account was given twice",
  4: "not enough SOL or tokens to send",
};

/** 32 bytes as base58. */
export function address(raw: Uint8Array): string {
  if (raw.length !== 32) throw new Error(`an address has 32 bytes, not ${raw.length}`);
  let number = 0n, out = "", zeros = 0;
  for (const byte of raw) number = number << 8n | BigInt(byte);
  while (number) { out = ALPHABET[Number(number % 58n)] + out; number /= 58n; }
  while (zeros < 32 && raw[zeros] === 0) zeros++;
  return "1".repeat(zeros) + out;
}

/** A base58 address as 32 bytes. Refuses anything that is not one. */
export function addressBytes(text: string): Uint8Array {
  const bad = new Error(`not a Solana address: ${JSON.stringify(text)}`);
  if (typeof text !== "string" || !/^[1-9A-HJ-NP-Za-km-z]{32,44}$/.test(text)) throw bad;
  let number = 0n;
  for (const c of text) number = number * 58n + BigInt(ALPHABET.indexOf(c));
  if (number >> 256n) throw bad;
  const raw = new Uint8Array(32);
  for (let i = 31; i >= 0; i--) { raw[i] = Number(number & 255n); number >>= 8n; }
  if (address(raw) !== text) throw bad;
  return raw;
}

function join(...parts: Uint8Array[]): Uint8Array<ArrayBuffer> {
  const out = new Uint8Array(parts.reduce((n, p) => n + p.length, 0));
  let at = 0;
  for (const p of parts) { out.set(p, at); at += p.length; }
  return out;
}

function u64(name: string, value: unknown): Uint8Array {
  if (typeof value !== "bigint" || value < 0n || value >> 64n) throw new Error(`${name} must be a bigint from 0 to 2^64 - 1`);
  const out = new Uint8Array(8);
  new DataView(out.buffer).setBigUint64(0, value, true);
  return out;
}

async function sha256(data: Uint8Array): Promise<Uint8Array> {
  return new Uint8Array(await crypto.subtle.digest("SHA-256", join(data)));
}

/** SHA-256 as lowercase hex, as written in receipts. */
export async function digest(data: Uint8Array): Promise<string> {
  return Array.from(await sha256(data), (b) => b.toString(16).padStart(2, "0")).join("");
}

/**
 * Does this receipt describe these exact files, and does it say that everything was proved?
 * Returns the problems found; an empty list means none.
 *
 * This compares hashes and verdicts. It does not prove anything again, so it catches a mix-up and
 * not a forged receipt. For that, run `crust program <source> --receipt <receipt>`.
 */
export async function matchReceipt(receipt: Receipt, elf: Uint8Array, source: string): Promise<string[]> {
  if (receipt?.schema !== "crust/program-proof/v1") return ["this is not a crust/program-proof/v1 receipt"];
  const wrong: string[] = [];
  if (receipt.elf_sha256 !== await digest(elf)) wrong.push("the receipt is about a different program");
  if (receipt.source_sha256 !== await digest(new TextEncoder().encode(source))) wrong.push("the receipt is about a different source file");
  if (receipt.status !== "proved" || receipt.bytes?.status !== "proved" || !Array.isArray(receipt.rules)
    || receipt.rules.some((r) => r.status !== "proved")) wrong.push("the receipt does not say that everything was proved");
  else if (!receipt.rules.length) wrong.push("the program has no rules, so none were proved");
  return wrong;
}

/** One program at one address. */
export class App {
  readonly idl: Idl;
  readonly programId: string;

  constructor(idl: Idl, programId: string) {
    addressBytes(programId);
    this.idl = idl;
    this.programId = programId;
  }

  /** Fixed programs and the vault authority are filled in. Everything else must be given, and nothing extra. */
  async instruction(name: string, accounts: Record<string, string>, args: Record<string, Value> = {}): Promise<Instruction> {
    const ins = find(this.idl.instructions, name, "instruction");
    const known = new Set(ins.accounts.map((a) => a.name)), values = new Set(ins.args.map((a) => a.name));
    for (const given of Object.keys(accounts)) if (!known.has(given)) throw new Error(`${name}: unknown account ${given}`);
    for (const given of Object.keys(args)) if (!values.has(given)) throw new Error(`${name}: unknown value ${given}`);
    const own = (key: string) => Object.hasOwn(accounts, key) ? accounts[key] : undefined;
    const metas: AccountMeta[] = [];
    for (const a of ins.accounts) {
      let key = own(a.name);
      if (a.address !== undefined) {
        if ((key ?? a.address) !== a.address) throw new Error(`${name}: ${a.name} is always ${a.address}`);
        key = a.address;
      } else if (a.pda) {
        const path = a.pda.seeds[0]?.path ?? "", holder = own(path);
        if (holder === undefined) throw new Error(`${name}: missing account ${path}`);
        const right = await this.authority(holder);
        if ((key ?? right) !== right) throw new Error(`${name}: ${a.name} must be ${right}`);
        key = right;
      } else if (key === undefined) throw new Error(`${name}: missing account ${a.name}`);
      addressBytes(key);
      metas.push({ address: key, signer: a.signer ?? false, writable: a.writable ?? false });
    }
    const data: Uint8Array[] = [Uint8Array.from(ins.discriminator)];
    for (const a of ins.args) {
      if (!Object.hasOwn(args, a.name)) throw new Error(`${name}: missing value ${a.name}`);
      const value = args[a.name];
      data.push(kind(a) === "u64" ? u64(a.name, value) : addressBytes(value as string));
    }
    return { programId: this.programId, accounts: metas, data: join(...data) };
  }

  private fields(account: string) {
    return find(this.idl.types, account, "account type").type.fields.map((f) => ({ name: f.name, kind: kind(f) }));
  }

  /** Bytes to allocate for a new account of this type. */
  space(account: string): number {
    return this.fields(account).reduce((n, f) => n + SIZE[f.kind], 8);
  }

  /** Lamports a program account always keeps, so Solana does not delete it. */
  reserve(account: string): bigint {
    return BigInt((128 + this.space(account)) * 6960);
  }

  /** Solana's create-account instruction. Send it in the same transaction as the `new` instruction. */
  create(account: string, created: string, payer: string): Instruction {
    addressBytes(created); addressBytes(payer);
    const data = join(new Uint8Array(4), u64("reserve", this.reserve(account)), u64("space", BigInt(this.space(account))), addressBytes(this.programId));
    return { programId: SYSTEM_PROGRAM, data,
      accounts: [{ address: payer, signer: true, writable: true }, { address: created, signer: true, writable: true }] };
  }

  /** The address that owns the token vaults of `holder`. Only the program can approve its transfers. */
  async authority(holder: string): Promise<string> {
    const seed = addressBytes(holder), program = addressBytes(this.programId), end = new TextEncoder().encode("ProgramDerivedAddress");
    for (let bump = 255; bump >= 0; bump--) {
      const raw = await sha256(join(seed, Uint8Array.of(bump), program, end));
      if (!onCurve(raw)) return address(raw);
    }
    throw new Error("no derived address");
  }

  /** Read an account's fields. Check that the account belongs to `programId` before you trust them. */
  decode(account: string, data: Uint8Array): Record<string, Value> {
    const tag = find(this.idl.accounts, account, "account type").discriminator;
    if (data.length !== this.space(account) || tag.some((b, i) => data[i] !== b)) throw new Error(`these bytes are not a ${account} account`);
    const view = new DataView(data.buffer, data.byteOffset, data.byteLength), out: Record<string, Value> = {};
    let at = 8;
    for (const f of this.fields(account)) {
      out[f.name] = f.kind === "u64" ? view.getBigUint64(at, true) : address(data.subarray(at, at + 32));
      at += SIZE[f.kind];
    }
    return out;
  }

  /** What an error code from this program means. */
  explain(code: number): string {
    return this.idl.errors.find((e) => e.code === code)?.msg ?? RUNTIME[code] ?? `unknown error ${code}`;
  }
}

function find<T extends { name: string }>(list: T[], name: string, what: string): T {
  const found = list.find((x) => x.name === name);
  if (!found) throw new Error(`unknown ${what} ${JSON.stringify(name)}. There is: ${list.map((x) => x.name).join(", ")}`);
  return found;
}

function kind(field: { name: string; type: string }): Kind {
  if (field.type !== "u64" && field.type !== "pubkey") throw new Error(`${field.name}: unsupported type ${JSON.stringify(field.type)}`);
  return field.type;
}

const P = 2n ** 255n - 19n;
function power(base: bigint, exponent: bigint): bigint {
  let out = 1n;
  for (base %= P; exponent; exponent >>= 1n, base = base * base % P) if (exponent & 1n) out = out * base % P;
  return out;
}
const D = (P - 121665n) * power(121666n, P - 2n) % P;

/** Is this the y coordinate of an ed25519 point? A derived address is one that is not. */
function onCurve(raw: Uint8Array): boolean {
  let y = 0n;
  for (let i = 31; i >= 0; i--) y = y << 8n | BigInt(i === 31 ? raw[i]! & 127 : raw[i]!);
  const yy = y * y % P, square = (yy + P - 1n) * power(D * yy + 1n, P - 2n) % P;
  return square === 0n || power(square, (P - 1n) / 2n) === 1n;
}
