/**
 * Three separate measurements for the Crust typed-codec layer beside @solana/web3.js@4.0.0-experimental:
 *   1. size: raw, minified and gzip bytes of the codec layer and of the web3.js runtime it sits beside
 *   2. speed: instruction encoding and v2 wire reading, ns per operation
 *   3. on-chain compute: LiteSVM CU of the proved Crust program, via the local v2 lane
 * Writes receipts/web3-experimental-measurements.json. Local only; no network.
 */
import { spawnSync } from "node:child_process";
import { createHash } from "node:crypto";
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { gzipSync } from "node:zlib";
import { build } from "esbuild";
import {
  ComputeBudgetProgram, Connection, Keypair, Transaction, TransactionInstruction, TransactionMessage,
  TransactionV2, VersionedTransaction,
} from "@solana/web3.js";
import { App, address, digest } from "../../typescript/src/index.ts";
import { open } from "../../typescript/src/node.ts";
import { readV2Transaction, toTransactionInstruction } from "../src/index.ts";
import { LocalRpc } from "../harness/localrpc.ts";

const here = fileURLToPath(new URL("../", import.meta.url));
const root = fileURLToPath(new URL("../../../", import.meta.url));
process.env.CRUST ??= join(root, "crust");
const sha = (b: Uint8Array | string) => createHash("sha256").update(b).digest("hex");
const seed = (n: number) => Keypair.fromSeed(new Uint8Array(32).fill(n));
async function testAddress(name: string): Promise<string> {
  const h = await digest(new TextEncoder().encode("crust local test " + name));
  return address(Uint8Array.from(h.match(/../g)!, (b) => parseInt(b, 16)));
}
const median = (xs: number[]) => { const s = [...xs].sort((a, b) => a - b); return s[Math.floor(s.length / 2)] ?? 0; };
const p95 = (xs: number[]) => { const s = [...xs].sort((a, b) => a - b); return s[Math.min(s.length - 1, Math.floor(s.length * 0.95))] ?? 0; };

async function bundle(entry: string, external: string[]) {
  const common = { entryPoints: [entry], bundle: true, write: false, format: "esm" as const, platform: "browser" as const, external, logLevel: "silent" as const };
  const raw = (await build({ ...common, minify: false })).outputFiles?.[0]?.contents ?? new Uint8Array();
  const min = (await build({ ...common, minify: true })).outputFiles?.[0]?.contents ?? new Uint8Array();
  return { raw: raw.length, minified: min.length, minifiedGzip: gzipSync(min, { level: 9 }).length };
}

function time(label: string, rounds: number, iterations: number, fn: () => unknown) {
  for (let i = 0; i < iterations; i++) fn(); // warm up
  const samples: number[] = [];
  for (let r = 0; r < rounds; r++) {
    const t = process.hrtime.bigint();
    for (let i = 0; i < iterations; i++) fn();
    samples.push(Number(process.hrtime.bigint() - t) / iterations);
  }
  return { label, rounds, iterations, medianNs: Math.round(median(samples)), p95Ns: Math.round(p95(samples)) };
}
async function timeAsync(label: string, rounds: number, iterations: number, fn: () => Promise<unknown>) {
  for (let i = 0; i < iterations; i++) await fn();
  const samples: number[] = [];
  for (let r = 0; r < rounds; r++) {
    const t = process.hrtime.bigint();
    for (let i = 0; i < iterations; i++) await fn();
    samples.push(Number(process.hrtime.bigint() - t) / iterations);
  }
  return { label, rounds, iterations, medianNs: Math.round(median(samples)), p95Ns: Math.round(p95(samples)) };
}

const folder = mkdtempSync(join(tmpdir(), "crust-v2-bench-"));
const rpc = await LocalRpc.start();
try {
  const run = spawnSync(process.env.CRUST!, ["program", join(root, "examples/programs/agent_budget.crust"), "--out-dir", folder], { encoding: "utf8" });
  if (run.status !== 0) throw new Error(run.stdout + run.stderr);
  const buildOut = await open(folder, join(root, "examples/programs/agent_budget.crust"));
  const programId = await testAddress("agent_budget");
  const app = new App(buildOut.idl, programId);
  const owner = await seed(1), agent = await seed(2), budget = await seed(3);
  const k = (x: Keypair) => x.publicKey.toString();

  // ---- 1. size
  const web3Entry = fileURLToPath(import.meta.resolve("@solana/web3.js"));
  const size = {
    method: "esbuild bundle of one entry, browser platform, @solana/web3.js external for the adapter entry, so the adapter figure includes the Crust TypeScript SDK it imports; the web3.js runtime figure bundles all of its dependencies; raw = unminified bundle, minified = esbuild minify, gzip = level 9",
    crustTypescriptSdk: await bundle(join(root, "sdk/typescript/src/index.ts"), []),
    crustV2Adapter: await bundle(join(here, "src/index.ts"), ["@solana/web3.js"]),
    web3ExperimentalRuntime: await bundle(web3Entry, []),
    web3ExperimentalPackage: {
      version: JSON.parse(readFileSync(join(here, "node_modules/@solana/web3.js/package.json"), "utf8")).version,
      esmBytes: readFileSync(join(here, "node_modules/@solana/web3.js/lib/index.esm.js")).length,
      esmGzip: gzipSync(readFileSync(join(here, "node_modules/@solana/web3.js/lib/index.esm.js")), { level: 9 }).length,
    },
  };

  // ---- set up the lane
  await rpc.lane.call({ op: "load", programs: { [programId]: join(folder, "agent_budget.so") } });
  await rpc.lane.call({ op: "fund", accounts: [{ address: k(owner), lamports: 10_000_000_000 }, { address: k(agent), lamports: 10_000_000_000 }] });
  const connection = new Connection(rpc.url, "confirmed");
  {
    const { blockhash } = await connection.getLatestBlockhash();
    const tx = new TransactionV2({ feePayer: owner.publicKey, recentBlockhash: blockhash })
      .add(toTransactionInstruction(app.create("Budget", k(budget), k(owner))))
      .add(toTransactionInstruction(await app.instruction("open", { budget: k(budget), owner: k(owner) }, { agent: k(agent), limit: 1_000_000n })));
    await tx.estimateAndSetResourceLimits(connection);
    await tx.sign(owner, budget);
    await connection.sendTransaction(tx);
  }

  // ---- 2. speed
  const accounts = { budget: k(budget), agent: k(agent) };
  const ix = await app.instruction("spend", accounts, { amount: 1n });
  const { blockhash } = await connection.getLatestBlockhash();
  const signed = new TransactionV2({ feePayer: agent.publicKey, recentBlockhash: blockhash }).add(toTransactionInstruction(ix));
  signed.setComputeUnitLimit(1000); signed.setLoadedAccountsDataSizeLimit(1000);
  await signed.sign(agent);
  const wire = signed.serialize();
  const speed = [
    await timeAsync("Crust SDK app.instruction('spend') -> Instruction", 9, 2000, () => app.instruction("spend", accounts, { amount: 1n })),
    time("toTransactionInstruction(ix) -> web3.js TransactionInstruction", 9, 20000, () => toTransactionInstruction(ix)),
    time("readV2Transaction(wire) of the signed spend", 9, 20000, () => readV2Transaction(wire)),
    time("TransactionV2.serialize() of the signed spend", 9, 5000, () => signed.serialize()),
  ];

  // ---- 3. on-chain compute and wire size
  const lastExec = (method: string) => rpc.log.filter((l) => l.method === method).at(-1)!.answer!;
  const programCu = (logs: unknown) => {
    const line = (logs as string[]).find((l) => l.startsWith(`Program ${programId} consumed`));
    return line ? Number(line.split(" consumed ")[1]!.split(" ")[0]) : null;
  };

  // v2 with estimated limits and a 5,000 lamport priority fee, exactly the screenshot flow
  const v2 = new TransactionV2({ feePayer: agent.publicKey, recentBlockhash: blockhash }).add(toTransactionInstruction(ix));
  await v2.estimateAndSetResourceLimits(connection);
  v2.setPriorityFeeLamports(5_000n);
  await v2.sign(agent);
  await connection.sendTransaction(v2);
  const v2Sent = lastExec("sendTransaction");

  // the same spend as a legacy transaction with the three ComputeBudget instructions a legacy client adds
  const legacyIx = toTransactionInstruction(ix);
  const legacy = new Transaction({ feePayer: agent.publicKey, recentBlockhash: blockhash })
    .add(ComputeBudgetProgram.setComputeUnitLimit({ units: v2.message.transactionConfig!.computeUnitLimit! }))
    .add(ComputeBudgetProgram.setComputeUnitPrice({ microLamports: 1n }))
    .add(legacyIx);
  await legacy.sign(agent);
  const legacyBytes = await legacy.serialize();

  // plain legacy with only the spend, for the program's own CU
  const plain = new Transaction({ feePayer: agent.publicKey, recentBlockhash: blockhash }).add(legacyIx);
  await plain.sign(agent);

  // run legacy frames directly in the lane's VM to read CU
  const legacyRun = spawnSync(process.env.CRUST_PYTHON ?? "python3", [join(here, "bench/legacy_cu.py")], {
    encoding: "utf8",
    input: JSON.stringify({
      programId, elf: join(folder, "agent_budget.so"), budget: k(budget), agent: k(agent),
      budgetAccount: await rpc.lane.call({ op: "account", address: k(budget) }),
      plain: Buffer.from(await plain.serialize()).toString("base64"),
      withComputeBudget: Buffer.from(legacyBytes).toString("base64"),
    }),
  });
  if (legacyRun.status !== 0) throw new Error(legacyRun.stderr);
  const legacyCu = JSON.parse(legacyRun.stdout);

  const v2Wire = v2.serialize();
  const v2Decoded = readV2Transaction(v2Wire);
  const compute = {
    vm: "LiteSVM via solders, legacy re-framing of v2 messages (see harness/vmlane.py)",
    program: { name: buildOut.name, elfBytes: buildOut.elf.length, elfSha256: sha(buildOut.elf), rulesProved: buildOut.receipt.rules.length },
    spendInstructionDataBytes: ix.data.length,
    v2: {
      wireBytes: v2Wire.length,
      messageBytes: v2Decoded.message.length,
      signatureBytes: v2Wire.length - v2Decoded.message.length,
      config: JSON.parse(JSON.stringify(v2Decoded.config, (_, v) => typeof v === "bigint" ? v.toString() : v)),
      computeBudgetInstructions: 0,
      laneTotalCu: v2Sent.unitsConsumed,
      programCu: programCu(v2Sent.logs),
    },
    legacyWithComputeBudget: {
      wireBytes: legacyBytes.length,
      computeBudgetInstructions: legacyCu.withComputeBudget.logs.filter((l: string) => l.startsWith("Program ComputeBudget")).length / 2,
      ...legacyCu.withComputeBudget,
    },
    legacyPlain: { wireBytes: (await plain.serialize()).length, ...legacyCu.plain },
  };

  const receipt = {
    schema: "crust/web3-experimental-measurements/v1",
    web3js: size.web3ExperimentalPackage.version,
    node: process.version,
    host: `${process.platform}-${process.arch}`,
    size, speed, compute,
    limits: [
      "Local measurements on one host. Not a network, fee or throughput result.",
      "The lane executes v2 messages re-framed as legacy transactions in LiteSVM; LiteSVM here does not implement v2 natively.",
      "Lane total CU includes the ComputeBudget instruction the lane adds to carry the v2 compute unit limit; program CU is read from the program's own log line.",
      "SDK size changes do not change on-chain CU.",
    ],
  };
  writeFileSync(join(here, "receipts/web3-experimental-measurements.json"), JSON.stringify(receipt, null, 2) + "\n");
  console.log(JSON.stringify(receipt, null, 2));
} finally {
  await rpc.close();
  rmSync(folder, { recursive: true, force: true });
}
