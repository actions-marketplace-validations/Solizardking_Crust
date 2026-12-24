/**
 * transaction-v2: a proved Crust program called through @solana/web3.js@4.0.0-experimental TransactionV2.
 *
 *   node examples/transaction-v2.ts
 *
 * Mirrors the web3.js flow
 *   const tx = new TransactionV2({ feePayer, recentBlockhash }).add(ix);
 *   await tx.estimateAndSetResourceLimits(connection);
 *   tx.setPriorityFeeLamports(5_000n);
 *   await tx.sign(payer);
 *   await connection.sendTransaction(tx);
 * with instructions built by the Crust typed-codec SDK, against a local RPC lane on 127.0.0.1 that
 * runs the v2 bytes in LiteSVM. No public network, wallet or real key: keys are test seeds.
 */
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { Connection, Keypair, TransactionV2 } from "@solana/web3.js";
import { App, address, digest } from "../../typescript/src/index.ts";
import { prove } from "../../typescript/src/node.ts";
import { readV2Transaction, toTransactionInstruction } from "../src/index.ts";
import { LocalRpc } from "../harness/localrpc.ts";

const root = fileURLToPath(new URL("../../../", import.meta.url));
process.env.CRUST ??= join(root, "crust");
process.env.CRUST_PYTHON ??= "python3";

/** A repeatable test address, as in the Crust SDK examples. Nobody has a key for it. */
async function testAddress(name: string): Promise<string> {
  const hex = await digest(new TextEncoder().encode("crust local test " + name));
  return address(Uint8Array.from(hex.match(/../g)!, (b) => parseInt(b, 16)));
}
const seed = (n: number) => Keypair.fromSeed(new Uint8Array(32).fill(n));

const folder = mkdtempSync(join(tmpdir(), "crust-v2-"));
const rpc = await LocalRpc.start();
try {
  // 1. Compile and prove the Crust program.
  const build = await prove(join(root, "examples/programs/agent_budget.crust"), folder);
  const programId = await testAddress("agent_budget");
  const app = new App(build.idl, programId);
  console.log(`program agent_budget: ${build.receipt.rules.length} rules proved, ${build.elf.length}-byte ELF`);

  // 2. Test identities and the local lane.
  const owner = await seed(1), agent = await seed(2), budget = await seed(3);
  const ownerKey = owner.publicKey.toString(), agentKey = agent.publicKey.toString(), budgetKey = budget.publicKey.toString();
  await rpc.lane.call({ op: "load", programs: { [programId]: join(folder, "agent_budget.so") } });
  await rpc.lane.call({ op: "fund", accounts: [
    { address: ownerKey, lamports: 10_000_000_000 },
    { address: agentKey, lamports: 10_000_000_000 },
  ] });
  const connection = new Connection(rpc.url, "confirmed");

  // 3. Open the budget: create is the `new Budget` account, signed by the budget keypair.
  {
    const { blockhash: recentBlockhash } = await connection.getLatestBlockhash();
    const feePayer = owner.publicKey;
    const create = toTransactionInstruction(app.create("Budget", budgetKey, ownerKey));
    const open = toTransactionInstruction(await app.instruction("open", { budget: budgetKey, owner: ownerKey }, { agent: agentKey, limit: 100n }));
    const tx = new TransactionV2({ feePayer, recentBlockhash }).add(create).add(open);
    await tx.estimateAndSetResourceLimits(connection);
    tx.setPriorityFeeLamports(5_000n);
    await tx.sign(owner, budget);
    const id = await connection.sendTransaction(tx);
    console.log(`open:  sent, id ${id.slice(0, 16)}..., ${tx.serialize().length} wire bytes`);
  }

  // 4. The screenshot flow: the agent records a spend of 60.
  const ix = toTransactionInstruction(await app.instruction("spend", { budget: budgetKey, agent: agentKey }, { amount: 60n }));
  const { blockhash: recentBlockhash } = await connection.getLatestBlockhash();
  const feePayer = agent.publicKey;
  const payer = agent;

  const tx = new TransactionV2({ feePayer, recentBlockhash }).add(ix);

  await tx.estimateAndSetResourceLimits(connection);
  tx.setPriorityFeeLamports(5_000n);

  await tx.sign(payer);
  const transactionId = await connection.sendTransaction(tx);

  const wire = tx.serialize();
  const decoded = readV2Transaction(wire);
  const sim = rpc.log.filter((l) => l.method === "simulateTransaction").at(-1)?.answer;
  const sent = rpc.log.filter((l) => l.method === "sendTransaction").at(-1)?.answer;
  console.log(`spend: sent, id ${String(transactionId).slice(0, 16)}...`);
  console.log(`  instruction data ${ix.data.length} bytes: 8-byte discriminator + u64 amount`);
  console.log(`  v2 message starts with 0x${decoded.message[0]!.toString(16)}, config ${JSON.stringify(decoded.config, (_, v) => typeof v === "bigint" ? v.toString() : v)}`);
  console.log(`  wire transaction ${wire.length} bytes, signatures ${decoded.signatures.map((s) => s.scheme).join(", ")}`);
  console.log(`  simulation used ${sim?.unitsConsumed} CU (with the lane's limit framing), send used ${sent?.unitsConsumed} CU`);

  // 5. Read the account back.
  const stored = await rpc.lane.call({ op: "account", address: budgetKey });
  const fields = app.decode("Budget", Uint8Array.from(Buffer.from(String(stored.data), "hex")));
  console.log(`  budget now: limit ${fields.limit}, spent ${fields.spent}`);
  if (fields.spent !== 60n) throw new Error("spend did not land");
} finally {
  await rpc.close();
  rmSync(folder, { recursive: true, force: true });
}
