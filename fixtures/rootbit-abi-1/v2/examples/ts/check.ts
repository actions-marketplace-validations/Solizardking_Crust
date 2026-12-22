// Compare the generated TypeScript client to expected-vectors.json.
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";

import { ABI, decodeCustomError, vaultInstruction } from "../../clients/ts/client.ts";

const root = join(dirname(process.argv[1]), "../..");
const vectors = JSON.parse(readFileSync(join(root, "expected-vectors.json"), "utf8"));
const idl = JSON.parse(readFileSync(join(root, "idl.anchor.json"), "utf8"));

function fail(message: string): never {
  throw new Error(message);
}

function hex(bytes: Uint8Array): string {
  return Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
}

function fromBytes(value: number[], what: string): Uint8Array {
  if (!Array.isArray(value) || value.some((byte) => !Number.isInteger(byte) || byte < 0 || byte > 255)) {
    fail(`${what} is not a byte array`);
  }
  return Uint8Array.from(value);
}

function expectHex(bytes: Uint8Array, encoded: string, what: string): void {
  if (hex(bytes) !== encoded) fail(`${what} hex does not match its byte array`);
}

if (vectors.program !== "vault" || vectors.instructionCount !== 1) {
  fail("fixture program must be the single vault instruction");
}
if (vectors.nativeWire.instructionDiscriminator !== false) {
  fail("native wire records an instruction discriminator");
}
if (!Array.isArray(vectors.instructions) || vectors.instructions.length !== 1) {
  fail("expected exactly one instruction");
}
const spec = vectors.instructions[0];
if (spec.name !== "vault") fail("instruction name");

const owner = fromBytes(spec.inputs.owner.bytes, "owner");
expectHex(owner, spec.inputs.owner.hex, "owner");
const program = fromBytes(vectors.programId.bytes, "program id");
expectHex(program, vectors.programId.hex, "program id");
if (vectors.programId.address !== vectors.programId.hex) {
  fail("program id address string is not the hex encoding");
}

const expectedPairs = [
  [true, true],
  [true, false],
  [false, true],
  [false, false],
];
const names = ["authority", "delegate", "vault", "mint"];
if (!Array.isArray(spec.accounts) || spec.accounts.length !== expectedPairs.length) {
  fail("account count");
}
spec.accounts.forEach((account: {
  index: number;
  name: string;
  bytes: number[];
  hex: string;
  address: string;
  is_signer: boolean;
  is_writable: boolean;
}, index: number) => {
  if (account.name !== names[index]) fail(`account ${index} name`);
  if (account.index !== index) fail(`account ${index} index`);
  const key = fromBytes(account.bytes, `account ${index}`);
  expectHex(key, account.hex, `account ${index}`);
  if (account.address !== account.hex) fail(`account ${index} address`);
  if (account.is_signer !== expectedPairs[index][0] || account.is_writable !== expectedPairs[index][1]) {
    fail(`account ${index} flags`);
  }
});

const built = vaultInstruction(vectors.programId.address, {
  authority: spec.accounts[0].address,
  delegate: spec.accounts[1].address,
  vault: spec.accounts[2].address,
  mint: spec.accounts[3].address,
}, {
  amount: BigInt(spec.inputs.amount),
  bump: spec.inputs.bump,
  owner,
});

if (built.programId !== vectors.programId.address) fail("program id");
const wire = fromBytes(spec.wire.bytes, "wire");
expectHex(wire, spec.wire.hex, "wire");
if (spec.wire.length !== wire.length || built.data.length !== wire.length) fail("wire length");
for (let i = 0; i < wire.length; i++) {
  if (built.data[i] !== wire[i]) fail(`instruction byte ${i}`);
}

const disc = fromBytes(spec.wire.discriminator.bytes, "discriminator");
expectHex(disc, spec.wire.discriminator.hex, "discriminator");
if (spec.wire.discriminator.onWire !== false || spec.wire.discriminator.preimage !== "global:vault") {
  fail("discriminator mapping metadata");
}
if (disc.length <= built.data.length && disc.every((byte, i) => built.data[i] === byte)) {
  fail("native instruction bytes start with the Anchor discriminator");
}
const idlDisc = Uint8Array.from(idl.instructions[0].discriminator);
if (idlDisc.length !== disc.length || idlDisc.some((byte, i) => byte !== disc[i])) {
  fail("Anchor IDL discriminator");
}
if (idl.rootbit.instructionDiscriminator !== false) {
  fail("Anchor IDL marks the native discriminator as present");
}

const covered = new Array<boolean>(built.data.length).fill(false);
for (const arg of spec.wire.args) {
  const slice = built.data.slice(arg.offset, arg.offset + arg.length);
  const expected = fromBytes(arg.bytes, arg.name);
  expectHex(expected, arg.hex, arg.name);
  if (slice.length !== expected.length || slice.some((byte, i) => byte !== expected[i])) {
    fail(`${arg.name} bytes`);
  }
  for (let i = arg.offset; i < arg.offset + arg.length; i++) covered[i] = true;
}
if (covered.some((slot) => !slot)) fail("packed args do not cover every instruction byte");

if (built.accounts.length !== spec.accounts.length) fail("account meta count");
built.accounts.forEach((meta, index) => {
  const account = spec.accounts[index];
  if (meta.address !== account.address) fail(`account ${index} address`);
  if (meta.isSigner !== account.is_signer || meta.isWritable !== account.is_writable) {
    fail(`account ${index} flags signer=${meta.isSigner} writable=${meta.isWritable}`);
  }
});

if (!Array.isArray(vectors.errors) || vectors.errors.length < 3) fail("error count");
for (const row of vectors.errors) {
  if (decodeCustomError(row.code) !== row.name) {
    fail(`error ${row.code} decoded as ${decodeCustomError(row.code)}`);
  }
}
if (decodeCustomError(0) !== undefined || decodeCustomError(6000) !== undefined) {
  fail("error decoder applied an Anchor 6000 offset or a zero code");
}

function sameErrors(table: Array<{ code: number; name: string; msg: string }>, label: string): void {
  if (table.length !== vectors.errors.length) fail(`${label} error count`);
  table.forEach((row, index) => {
    const expected = vectors.errors[index];
    if (row.code !== expected.code || row.name !== expected.name || row.msg !== expected.msg) {
      fail(`${label} error ${index}`);
    }
  });
}
sameErrors(idl.errors, "idl");
sameErrors([...ABI.errors], "manifest");

console.log("rootbit-abi-1 v2 vault vectors match");
