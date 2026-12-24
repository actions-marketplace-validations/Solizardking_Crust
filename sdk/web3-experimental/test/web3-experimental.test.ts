/**
 * Release gates for the Crust typed-codec adapter to @solana/web3.js@4.0.0-experimental.
 *
 *   compatibility gate: the Crust codec, the v2 wire reader and TransactionV2 agree byte for byte
 *   security gate: malformed instructions, wire bytes and program inputs are rejected
 *
 * Everything runs locally: a loopback RPC lane that executes v2 bytes in LiteSVM. Test keys only.
 */
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { after, before, test } from "node:test";
import { fileURLToPath } from "node:url";
import { Connection, Keypair, TransactionInstruction, TransactionV2, PublicKey } from "@solana/web3.js";
import { App, address, digest, type Instruction } from "../../typescript/src/index.ts";
import { open, type Build } from "../../typescript/src/node.ts";
import { readV2Transaction, toTransactionInstruction } from "../src/index.ts";
import { LocalRpc } from "../harness/localrpc.ts";

const root = fileURLToPath(new URL("../../../", import.meta.url));
process.env.CRUST ??= join(root, "crust");
const source = join(root, "examples/programs/agent_budget.crust");
const hex = (b: Uint8Array) => Buffer.from(b).toString("hex");
const seed = (n: number) => Keypair.fromSeed(new Uint8Array(32).fill(n));
async function testAddress(name: string): Promise<string> {
  const h = await digest(new TextEncoder().encode("crust local test " + name));
  return address(Uint8Array.from(h.match(/../g)!, (b) => parseInt(b, 16)));
}

let folder: string, build: Build, programId: string, app: App, rpc: LocalRpc, connection: Connection;
let owner: Keypair, agent: Keypair, budget: Keypair;
const k = (x: Keypair) => x.publicKey.toString();

async function freshLane(): Promise<void> {
  await rpc.lane.call({ op: "load", programs: { [programId]: join(folder, "agent_budget.so") } });
  await rpc.lane.call({ op: "fund", accounts: [
    { address: k(owner), lamports: 10_000_000_000 }, { address: k(agent), lamports: 10_000_000_000 }] });
}

async function openBudget(): Promise<void> {
  const { blockhash } = await connection.getLatestBlockhash();
  const tx = new TransactionV2({ feePayer: owner.publicKey, recentBlockhash: blockhash })
    .add(toTransactionInstruction(app.create("Budget", k(budget), k(owner))))
    .add(toTransactionInstruction(await app.instruction("open", { budget: k(budget), owner: k(owner) }, { agent: k(agent), limit: 100n })));
  await tx.estimateAndSetResourceLimits(connection);
  await tx.sign(owner, budget);
  await connection.sendTransaction(tx);
}

async function budgetFields(): Promise<Record<string, unknown>> {
  const stored = await rpc.lane.call({ op: "account", address: k(budget) });
  return app.decode("Budget", Uint8Array.from(Buffer.from(String(stored.data), "hex")));
}

async function spendTx(amount: bigint, signer = agent): Promise<TransactionV2> {
  const ix = toTransactionInstruction(await app.instruction("spend", { budget: k(budget), agent: k(signer) }, { amount }));
  const { blockhash } = await connection.getLatestBlockhash();
  const tx = new TransactionV2({ feePayer: signer.publicKey, recentBlockhash: blockhash }).add(ix);
  await tx.estimateAndSetResourceLimits(connection);
  tx.setPriorityFeeLamports(5_000n);
  await tx.sign(signer);
  return tx;
}

before(async () => {
  folder = mkdtempSync(join(tmpdir(), "crust-v2-test-"));
  const run = spawnSync(process.env.CRUST!, ["program", source, "--out-dir", folder], { encoding: "utf8" });
  assert.equal(run.status, 0, run.stdout + run.stderr);
  build = await open(folder, source);
  programId = await testAddress("agent_budget");
  app = new App(build.idl, programId);
  owner = await seed(1); agent = await seed(2); budget = await seed(3);
  rpc = await LocalRpc.start();
  connection = new Connection(rpc.url, "confirmed");
  await freshLane();
  await openBudget();
});

after(async () => { await rpc.close(); rmSync(folder, { recursive: true, force: true }); });

// ---------------------------------------------------------------- compatibility gate

test("compatibility: the program is proved and the receipt matches the ELF and source", () => {
  assert.equal(build.receipt.status, "proved");
  assert.equal(build.receipt.rules.length, 9);
  assert.ok(build.receipt.rules.every((r) => r.status === "proved"));
});

test("compatibility: Crust codec bytes are fixed width: 8-byte discriminator + u64 LE", async () => {
  const ix = await app.instruction("spend", { budget: k(budget), agent: k(agent) }, { amount: 60n });
  const spend = build.idl.instructions.find((i) => i.name === "spend")!;
  assert.equal(ix.data.length, 16);
  assert.equal(hex(ix.data.subarray(0, 8)), hex(Uint8Array.from(spend.discriminator)));
  assert.equal(hex(ix.data.subarray(8)), "3c00000000000000");
  assert.deepEqual(ix.accounts.map((a) => [a.address, a.signer, a.writable]),
    [[k(budget), false, true], [k(agent), true, false]]);
});

test("compatibility: toTransactionInstruction keeps program, metas and data exactly", async () => {
  const ix = await app.instruction("spend", { budget: k(budget), agent: k(agent) }, { amount: 7n });
  const w = toTransactionInstruction(ix);
  assert.equal(w.programId.toString(), ix.programId);
  assert.equal(hex(w.data), hex(ix.data));
  assert.deepEqual(w.keys.map((a) => [a.pubkey.toString(), a.isSigner, a.isWritable]), ix.accounts.map((a) => [a.address, a.signer, a.writable]));
});

test("compatibility: the v2 wire reader agrees with TransactionV2 on the signed bytes", async () => {
  const tx = await spendTx(60n);
  const wire = tx.serialize();
  const d = readV2Transaction(wire);
  assert.equal(d.message[0], 0x82);
  assert.equal(hex(d.message), hex(tx.serializeMessage()));
  assert.deepEqual(d.config, { ...tx.message.transactionConfig, priorityFeeLamports: 5000n });
  assert.equal(d.config.priorityFeeLamports, 5000n);
  assert.equal(d.header.numRequiredSignatures, tx.message.header.numRequiredSignatures);
  assert.equal(d.addresses.length, tx.message.staticAccountKeys.length);
  d.addresses.forEach((a, i) => assert.equal(new PublicKey(a).toString(), tx.message.staticAccountKeys[i]!.toString()));
  assert.equal(d.instructions.length, 1);
  const ix = await app.instruction("spend", { budget: k(budget), agent: k(agent) }, { amount: 60n });
  assert.equal(hex(d.instructions[0]!.data), hex(ix.data));
  assert.equal(new PublicKey(d.addresses[d.instructions[0]!.programIdIndex]!).toString(), programId);
  assert.deepEqual(d.signatures.map((s) => [s.scheme, s.missing]), [["ed25519", false]]);
  // TransactionV2.from reads the same bytes back and re-serializes identically.
  const back = await TransactionV2.from(wire);
  assert.equal(hex(back.serialize()), hex(wire));
  assert.equal(await back.verifySignatures(), true);
});

test("compatibility: the screenshot flow runs end to end and the spend lands", async () => {
  const before = (await budgetFields()).spent;
  const ix = toTransactionInstruction(await app.instruction("spend", { budget: k(budget), agent: k(agent) }, { amount: 10n }));
  const { blockhash: recentBlockhash } = await connection.getLatestBlockhash();
  const feePayer = agent.publicKey;
  const payer = agent;
  const tx = new TransactionV2({ feePayer, recentBlockhash }).add(ix);
  await tx.estimateAndSetResourceLimits(connection);
  tx.setPriorityFeeLamports(5_000n);
  await tx.sign(payer);
  const id = await connection.sendTransaction(tx);
  assert.match(String(id), /^[0-9a-f]{64}$/);
  const cfg = tx.message.transactionConfig!;
  assert.equal(cfg.priorityFeeLamports, 5000n);
  assert.ok(cfg.computeUnitLimit! > 0 && cfg.computeUnitLimit! < 1_400_000);
  assert.equal((await budgetFields()).spent, (before as bigint) + 10n);
});

test("compatibility: an ML-DSA-44 typed signature is read as 3,734 bytes", async () => {
  const { MlDsa44Keypair } = await import("@solana/web3.js");
  const pq = await MlDsa44Keypair.fromSeed(new Uint8Array(32).fill(4));
  const { blockhash } = await connection.getLatestBlockhash();
  const tx = new TransactionV2({ feePayer: pq.signerAddress, recentBlockhash: blockhash })
    .add(toTransactionInstruction(await app.instruction("spend", { budget: k(budget), agent: pq.signerAddress.toString() }, { amount: 1n })));
  tx.setComputeUnitLimit(1000);
  await tx.sign(pq);
  const d = readV2Transaction(tx.serialize());
  assert.deepEqual(d.signatures.map((s) => s.scheme), ["ml-dsa-44"]);
  assert.equal(tx.serialize().length - d.message.length, 3734);
});

// ---------------------------------------------------------------- security gate

test("security: the codec refuses bad arguments before any bytes exist", async () => {
  const acc = { budget: k(budget), agent: k(agent) };
  await assert.rejects(app.instruction("spend", acc, { amount: -1n }));
  await assert.rejects(app.instruction("spend", acc, { amount: 1n << 64n }));
  await assert.rejects(app.instruction("spend", acc, { amount: 5 as unknown as bigint }));
  await assert.rejects(app.instruction("spend", acc, {}));
  await assert.rejects(app.instruction("spend", acc, { amount: 1n, extra: 1n }));
  await assert.rejects(app.instruction("spend", { budget: k(budget) }, { amount: 1n }));
  await assert.rejects(app.instruction("spend", { ...acc, owner: k(owner) }, { amount: 1n }));
  await assert.rejects(app.instruction("spend", { budget: "not-an-address", agent: k(agent) }, { amount: 1n }));
  await assert.rejects(app.instruction("nope", acc, {}));
});

test("security: the adapter refuses short data and non-boolean flags", async () => {
  const good = await app.instruction("spend", { budget: k(budget), agent: k(agent) }, { amount: 1n });
  assert.throws(() => toTransactionInstruction({ ...good, data: good.data.subarray(0, 7) }));
  assert.throws(() => toTransactionInstruction({ ...good, accounts: [{ address: k(budget), signer: 1 as unknown as boolean, writable: true }] }));
  assert.throws(() => toTransactionInstruction({ ...good, programId: "zz" }));
});

test("security: the v2 wire reader rejects malformed transactions", async () => {
  const wire = (await spendTx(1n)).serialize();
  const flip = (i: number, v: number) => { const c = wire.slice(); c[i] = v; return c; };
  assert.throws(() => readV2Transaction(flip(0, 0x81)), /not a v2/);
  assert.throws(() => readV2Transaction(flip(0, 0x80)), /not a v2/);
  assert.throws(() => readV2Transaction(wire.subarray(0, wire.length - 1)), /early|trailing/);
  assert.throws(() => readV2Transaction(new Uint8Array([...wire, 0])), /trailing/);
  assert.throws(() => readV2Transaction(flip(1, 0)), /1 to 12/);
  assert.throws(() => readV2Transaction(flip(1, 13)), /1 to 12|more required/);
  assert.throws(() => readV2Transaction(flip(4, 0x20)), /unknown bits/);
  assert.throws(() => readV2Transaction(flip(4, 0x01)), /priority fee bits/);
  assert.throws(() => readV2Transaction(new Uint8Array(0)), /early/);
  const legacy = new Uint8Array(200); // a legacy-looking blob never starts with 0x82
  assert.throws(() => readV2Transaction(legacy), /not a v2/);
});

async function sendRaw(bytes: Uint8Array): Promise<{ error?: { message: string } }> {
  const res = await fetch(rpc.url, { method: "POST", headers: { "content-type": "application/json" },
    body: JSON.stringify({ jsonrpc: "2.0", id: 1, method: "sendTransaction", params: [Buffer.from(bytes).toString("base64"), { encoding: "base64" }] }) });
  return res.json() as Promise<{ error?: { message: string } }>;
}

test("security: tampered, unsigned or wrongly signed v2 transactions are refused and change nothing", async () => {
  const before = (await budgetFields()).spent;
  const tx = await spendTx(5n);
  const wire = tx.serialize();
  const msgLen = readV2Transaction(wire).message.length;
  // change the amount after signing
  const tampered = wire.slice(); tampered[msgLen - 1] = tampered[msgLen - 1]! ^ 1;
  assert.ok((await sendRaw(tampered)).error, "tampered message must be refused");
  // missing signature: 64 zero bytes
  const unsigned = wire.slice(); unsigned.fill(0, msgLen + 1, msgLen + 65);
  assert.ok((await sendRaw(unsigned)).error, "unsigned transaction must be refused");
  // a signature made by another key over the same message bytes
  const forged = wire.slice();
  const wrongSig = new Uint8Array(await owner.signBytes!(readV2Transaction(wire).message));
  forged.set(wrongSig, msgLen + 1);
  assert.ok((await sendRaw(forged)).error, "foreign signature must be refused");
  assert.equal((await budgetFields()).spent, before);
});

async function runRaw(data: Uint8Array, metas: { address: string; signer: boolean; writable: boolean }[], signers: Keypair[]): Promise<boolean> {
  const { blockhash } = await connection.getLatestBlockhash();
  const tx = new TransactionV2({ feePayer: signers[0]!.publicKey, recentBlockhash: blockhash }).add(new TransactionInstruction({
    programId: new PublicKey(programId), data,
    keys: metas.map((m) => ({ pubkey: new PublicKey(m.address), isSigner: m.signer, isWritable: m.writable })),
  }));
  tx.setComputeUnitLimit(50_000); tx.setLoadedAccountsDataSizeLimit(1_000_000);
  await tx.sign(...signers);
  try { await connection.sendTransaction(tx); return true; } catch { return false; }
}

test("security: the program rejects malformed instruction data and account roles", async () => {
  const spend = build.idl.instructions.find((i) => i.name === "spend")!;
  const disc = Uint8Array.from(spend.discriminator);
  const amount = (n: bigint) => { const b = new Uint8Array(8); new DataView(b.buffer).setBigUint64(0, n, true); return b; };
  const join = (...p: Uint8Array[]) => { const o = new Uint8Array(p.reduce((n, x) => n + x.length, 0)); let at = 0; for (const x of p) { o.set(x, at); at += x.length; } return o; };
  const metas = [{ address: k(budget), signer: false, writable: true }, { address: k(agent), signer: true, writable: false }];
  const before = (await budgetFields()).spent as bigint;

  const cases: [string, Uint8Array, typeof metas, Keypair[]][] = [
    ["empty data", new Uint8Array(0), metas, [agent]],
    ["discriminator only", disc, metas, [agent]],
    ["amount truncated to 7 bytes", join(disc, amount(1n).subarray(0, 7)), metas, [agent]],
    ["one trailing byte", join(disc, amount(1n), Uint8Array.of(0)), metas, [agent]],
    ["unknown discriminator", join(new Uint8Array(8).fill(0xaa), amount(1n)), metas, [agent]],
    ["amount 0", join(disc, amount(0n)), metas, [agent]],
    ["amount over the limit", join(disc, amount(1000n)), metas, [agent]],
    ["amount u64 max", join(disc, amount((1n << 64n) - 1n)), metas, [agent]],
    ["budget read-only", join(disc, amount(1n)), [{ ...metas[0]!, writable: false }, metas[1]!], [agent]],
    ["agent did not sign", join(disc, amount(1n)), [metas[0]!, { ...metas[1]!, signer: false }], [owner]],
    ["owner signs instead of the agent", join(disc, amount(1n)), [metas[0]!, { address: k(owner), signer: true, writable: false }], [owner]],
    ["accounts swapped", join(disc, amount(1n)), [metas[1]!, metas[0]!], [agent]],
    ["budget account missing", join(disc, amount(1n)), [metas[1]!], [agent]],
  ];
  for (const [name, data, m, signers] of cases) {
    assert.equal(await runRaw(data, m, signers), false, `${name} must be rejected`);
    assert.equal((await budgetFields()).spent, before, `${name} must not change the budget`);
  }
  // and a well-formed spend still works afterwards
  assert.equal(await runRaw(join(disc, amount(1n)), metas, [agent]), true);
  assert.equal((await budgetFields()).spent, before + 1n);
});

test("security: the lane refuses a budget account owned by another program", async () => {
  const stored = await rpc.lane.call({ op: "account", address: k(budget) });
  await rpc.lane.call({ op: "fund", accounts: [{ address: k(budget), lamports: stored.lamports, data: stored.data, owner: k(owner) }] });
  const before = String(stored.data);
  const tx = await spendTx(1n).catch(() => null);
  if (tx) await assert.rejects(connection.sendTransaction(tx));
  const now = await rpc.lane.call({ op: "account", address: k(budget) });
  assert.equal(String(now.data), before);
  await rpc.lane.call({ op: "fund", accounts: [{ address: k(budget), lamports: stored.lamports, data: stored.data, owner: programId }] });
});
