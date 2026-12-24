/**
 * Controlled live EdgeNet check for TransactionV2 built with @solana/web3.js@4.0.0-experimental
 * and the Crust typed-codec adapter.
 *
 *   node scripts/test-edgenet-v2.ts            simulate only
 *   node scripts/test-edgenet-v2.ts --send     also send one System transfer as v2 (EdgeNet test SOL)
 *
 * What it does, against https://edgenet.solana.com only:
 *   1. getGenesisHash (must be AE5oKD8UMTERYvmqBFaUepp6YFXUHzaeZfsxm4swKqFC, else it stops),
 *      getVersion, getLatestBlockhash, and reads the EdgeNet info.json feature list
 *   2. makes a throwaway keypair in memory and funds it with 1 EdgeNet SOL from the EdgeNet faucet
 *   3. proves examples/programs/agent_budget.crust, builds its spend instruction with the Crust SDK,
 *      adapts it with toTransactionInstruction and signs a TransactionV2
 *   4. simulateTransaction for that v2 transaction and for the same instruction as a legacy
 *      transaction, plus a v2 System transfer, a v2 with version byte 0x83, and a v2 with a
 *      tampered signature
 *   5. with --send: sendTransaction of the v2 System transfer, then getTransaction for its id
 *
 * The Crust program is not deployed on EdgeNet, so its simulation is expected to end in
 * ProgramAccountNotFound. That still shows EdgeNet decoded and checked the v2 transaction.
 * Nothing is deployed, no mainnet RPC is contacted, and the keypair is never written to disk.
 * Writes receipts/edgenet-v2-check.json.
 */
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import {
  Connection, Keypair, LAMPORTS_PER_SOL, SystemProgram, Transaction, TransactionV2,
} from "@solana/web3.js";
import { App, address, digest } from "../../typescript/src/index.ts";
import { prove } from "../../typescript/src/node.ts";
import { readV2Transaction, toTransactionInstruction } from "../src/index.ts";

const RPC = "https://edgenet.solana.com";
const INFO = "https://edgenet.solana.com/info.json";
const EXPECTED_GENESIS = "AE5oKD8UMTERYvmqBFaUepp6YFXUHzaeZfsxm4swKqFC";
const SEND = process.argv.includes("--send");
const here = fileURLToPath(new URL("../", import.meta.url));
const root = fileURLToPath(new URL("../../../", import.meta.url));
process.env.CRUST ??= join(root, "crust");

type Json = Record<string, unknown>;
async function rpc(method: string, params: unknown[] = []): Promise<Json> {
  const res = await fetch(RPC, {
    method: "POST", headers: { "content-type": "application/json" },
    body: JSON.stringify({ jsonrpc: "2.0", id: 1, method, params }),
  });
  return { httpStatus: res.status, ...(await res.json() as Json) };
}
const b64 = (b: Uint8Array) => Buffer.from(b).toString("base64");
const simulate = (wire: Uint8Array, sigVerify: boolean) =>
  rpc("simulateTransaction", [b64(wire), { encoding: "base64", sigVerify }]);
const plain = (v: unknown) => JSON.parse(JSON.stringify(v, (_, x) => typeof x === "bigint" ? x.toString() : x));
const simValue = (r: Json) => (r.result as { value?: Json } | undefined)?.value;
const simErr = (r: Json) => simValue(r)?.err ?? (r.error ? { rpcError: r.error } : null);

const started = new Date();
const receipt: Json = {
  schema: "crust/web3-experimental-edgenet-v2-check/v1",
  endpoint: RPC,
  startedAt: started.toISOString(),
  web3js: JSON.parse(await (await import("node:fs/promises")).readFile(join(here, "node_modules/@solana/web3.js/package.json"), "utf8")).version,
  node: process.version,
  mode: SEND ? "simulate + send" : "simulate only",
};

// 1. Cluster identity
const genesis = await rpc("getGenesisHash");
receipt.getGenesisHash = genesis;
if (genesis.result !== EXPECTED_GENESIS) {
  receipt.stopped = `genesis hash ${String(genesis.result)} is not EdgeNet's ${EXPECTED_GENESIS}; nothing else was sent`;
  writeFileSync(join(here, "receipts/edgenet-v2-check.json"), JSON.stringify(receipt, null, 2) + "\n");
  throw new Error(String(receipt.stopped));
}
receipt.genesisMatches = true;
receipt.getVersion = await rpc("getVersion");
receipt.getLatestBlockhash = await rpc("getLatestBlockhash");
try {
  const info = await (await fetch(INFO)).json() as { name?: string; active_features?: { pubkey: string; name: string }[]; extra_features?: { pubkey: string; name: string }[] };
  const feats = [...(info.active_features ?? []), ...(info.extra_features ?? [])];
  receipt.infoJson = {
    url: INFO, name: info.name,
    v2Feature: feats.find((f) => /V2 transactions/i.test(f.name)) ?? null,
  };
} catch (e) { receipt.infoJson = { url: INFO, error: String(e) }; }

// 2. Throwaway funded keypair (EdgeNet faucet SOL only)
const connection = new Connection(RPC, "confirmed");
const payer = await Keypair.generate(), recipient = await Keypair.generate(), budget = await Keypair.generate();
const airdrop = await rpc("requestAirdrop", [payer.publicKey.toString(), LAMPORTS_PER_SOL]);
let balance = 0n;
for (let i = 0; i < 40 && balance === 0n; i++) {
  balance = await connection.getBalance(payer.publicKey, "confirmed");
  if (balance === 0n) await new Promise((r) => setTimeout(r, 1000));
}
receipt.faucet = { requestAirdrop: airdrop, payer: payer.publicKey.toString(), balanceLamports: balance.toString(), note: "ephemeral keypair, EdgeNet faucet SOL, never written to disk" };
if (balance === 0n) throw new Error("the EdgeNet faucet did not fund the throwaway keypair");

const { blockhash } = await connection.getLatestBlockhash("confirmed");
const folder = mkdtempSync(join(tmpdir(), "crust-edgenet-v2-"));
try {
  // 3. Proved Crust program -> Crust instruction -> TransactionV2
  const build = await prove(join(root, "examples/programs/agent_budget.crust"), folder);
  const h = await digest(new TextEncoder().encode("crust edgenet v2 check: undeployed agent_budget"));
  const programId = address(Uint8Array.from(h.match(/../g)!, (b) => parseInt(b, 16)));
  const app = new App(build.idl, programId);
  const spend = toTransactionInstruction(await app.instruction("spend", { budget: budget.publicKey.toString(), agent: payer.publicKey.toString() }, { amount: 60n }));

  const v2 = new TransactionV2({ feePayer: payer.publicKey, recentBlockhash: blockhash }).add(spend);
  let estimate: unknown;
  try { await v2.estimateAndSetResourceLimits(connection); estimate = "ok"; }
  catch (e) { estimate = "failed: " + String(e); }
  // The program is not deployed, so the estimate simulation fails; set explicit limits instead.
  v2.setComputeUnitLimit(20_000);
  v2.setLoadedAccountsDataSizeLimit(1_000_000);
  v2.setPriorityFeeLamports(5_000n);
  await v2.sign(payer);
  const v2Wire = v2.serialize();
  const decoded = readV2Transaction(v2Wire);

  const legacy = new Transaction({ feePayer: payer.publicKey, recentBlockhash: blockhash }).add(spend);
  await legacy.sign(payer);
  const legacyWire = await legacy.serialize();

  receipt.crustTransaction = {
    program: { name: build.name, rulesProved: build.receipt.rules.length, elfBytes: build.elf.length, deployedOnEdgenet: false, programIdUsed: programId },
    instruction: "spend", instructionDataBytes: spend.data.length,
    estimateAndSetResourceLimits: estimate,
    v2: { wireBytes: v2Wire.length, firstByte: "0x" + v2Wire[0]!.toString(16), config: plain(decoded.config), signatures: decoded.signatures.map((s) => s.scheme), base64: b64(v2Wire) },
    legacySameInstruction: { wireBytes: legacyWire.length, base64: b64(legacyWire) },
  };

  // 4. Simulations
  const v2Sim = await simulate(v2Wire, true);
  const v2SimWeb3 = await connection.simulateTransaction(v2, { sigVerify: true }).then(plain, (e) => ({ threw: String(e) }));
  const legacySim = await simulate(legacyWire, true);

  const limitsUnset = new TransactionV2({ feePayer: payer.publicKey, recentBlockhash: blockhash }).add(spend);
  limitsUnset.setPriorityFeeLamports(5_000n);
  await limitsUnset.sign(payer);
  const limitsUnsetSim = await simulate(limitsUnset.serialize(), true);

  const transfer = new TransactionV2({ feePayer: payer.publicKey, recentBlockhash: blockhash })
    .add(SystemProgram.transfer({ fromPubkey: payer.publicKey, toPubkey: recipient.publicKey, lamports: 10_000_000n }));
  transfer.setComputeUnitLimit(20_000);
  transfer.setLoadedAccountsDataSizeLimit(1_000_000);
  await transfer.sign(payer);
  const transferWire = transfer.serialize();
  const transferSim = await simulate(transferWire, true);

  const badVersion = transferWire.slice(); badVersion[0] = 0x83;
  const badVersionSim = await simulate(badVersion, false);
  const tampered = transferWire.slice(); tampered[tampered.length - 1] = tampered[tampered.length - 1]! ^ 1;
  const tamperedSim = await simulate(tampered, true);

  receipt.simulations = {
    crustSpendV2: v2Sim,
    crustSpendV2ViaWeb3Connection: v2SimWeb3,
    crustSpendLegacySameInstruction: legacySim,
    crustSpendV2WithoutLoadedAccountsDataSizeLimit: { wireBytes: limitsUnset.serialize().length, response: limitsUnsetSim },
    systemTransferV2: { wireBytes: transferWire.length, lamports: 10_000_000, response: transferSim },
    negativeControlVersionByte0x83: badVersionSim,
    negativeControlTamperedSignature: tamperedSim,
  };

  // 5. Optional send of the System transfer as v2
  let sendOk: boolean | null = null;
  if (SEND) {
    const sent = await rpc("sendTransaction", [b64(transferWire), { encoding: "base64" }]);
    const id = typeof sent.result === "string" ? sent.result : null;
    let status: Json | null = null, tx: Json | null = null;
    for (let i = 0; id && i < 40; i++) {
      status = await rpc("getSignatureStatuses", [[id], { searchTransactionHistory: true }]);
      const s = ((status.result as { value?: ({ confirmationStatus?: string } | null)[] } | undefined)?.value ?? [])[0];
      if (s?.confirmationStatus === "confirmed" || s?.confirmationStatus === "finalized") break;
      await new Promise((r) => setTimeout(r, 1000));
    }
    if (id) tx = await rpc("getTransaction", [id, { encoding: "json", maxSupportedTransactionVersion: 2 }]);
    const t = tx?.result as { version?: unknown; slot?: number; meta?: { err?: unknown; fee?: number; computeUnitsConsumed?: number } } | null;
    sendOk = !!t && t.meta?.err === null && t.version === 2;
    receipt.send = {
      transaction: "System transfer of 10,000,000 EdgeNet lamports, TransactionV2",
      sendTransaction: sent, id, getSignatureStatuses: status,
      getTransaction: tx ? { version: t?.version ?? null, slot: t?.slot ?? null, err: t?.meta?.err ?? null, fee: t?.meta?.fee ?? null, computeUnitsConsumed: t?.meta?.computeUnitsConsumed ?? null, raw: tx } : null,
      landed: sendOk,
    };
  }

  const v2Err = simErr(v2Sim), legacyErr = simErr(legacySim), transferErr = simErr(transferSim);
  const decodedByEdgenet = JSON.stringify(v2Err) === JSON.stringify(legacyErr) && !(v2Sim.error);
  const transferExecuted = transferErr === null && (simValue(transferSim)?.logs as string[] | undefined)?.some((l) => l.includes("11111111111111111111111111111111 invoke"));
  receipt.verdict = {
    edgenetDecodesV2: decodedByEdgenet === true && (badVersionSim.error !== undefined),
    crustSpendV2SimulationError: v2Err,
    crustSpendLegacySimulationError: legacyErr,
    sameErrorForV2AndLegacy: JSON.stringify(v2Err) === JSON.stringify(legacyErr),
    systemTransferV2SimulatedOk: transferExecuted === true,
    systemTransferV2SentAndLanded: sendOk,
    summary: "",
  };
  (receipt.verdict as Json).summary =
    `EdgeNet (${String((receipt.getVersion as Json).result && ((receipt.getVersion as { result: Json }).result)["solana-core"])}) ` +
    (decodedByEdgenet ? "decoded the signed Crust TransactionV2" : "did NOT handle the signed Crust TransactionV2 like the legacy one") +
    `: v2 simulation err ${JSON.stringify(v2Err)}, legacy simulation err ${JSON.stringify(legacyErr)}. ` +
    (transferExecuted ? "A v2 System transfer simulated successfully and ran the System program. " : "The v2 System transfer did not simulate successfully. ") +
    (SEND ? (sendOk ? "The v2 System transfer was sent and landed with version 2 and err null." : "The v2 System transfer send did not land.") : "Nothing was sent.");
} finally {
  rmSync(folder, { recursive: true, force: true });
}
receipt.finishedAt = new Date().toISOString();
writeFileSync(join(here, "receipts/edgenet-v2-check.json"), JSON.stringify(receipt, null, 2) + "\n");
console.log(JSON.stringify(receipt.verdict, null, 2));
