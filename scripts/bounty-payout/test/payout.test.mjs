import { test } from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { createRequire } from "node:module";
import { runPayout, PayoutError, isValidPubkey, base58Decode, toBaseUnits, parseBool, ROOT } from "../../bounty_payout.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const require = createRequire(path.join(HERE, "..", "package.json"));
const web3 = require("@solana/web3.js");
const SCRIPT = path.join(ROOT, "scripts", "bounty_payout.mjs");
const LEDGER = path.join(ROOT, "bounties", "ledger.json");

// Public, well-known addresses only. No key material is used anywhere in these tests.
const RECIPIENT = "EVDV9jkJx3E7U2vfsZkKdYjKv7TFBZGUv7ekZQdjnJCe";
const PAYER = "7Kzv9sd4nPDQuRYV9LohTCbrV2ecyJvsn51Cf13nbexg";

// The live ledger changes as bounties are accepted and paid, so each slot used here gets a fixed status.
const ACCEPTED = ["crust-235-1", "crust-235-2", "crust-243-1", "crust-244-1"];
const NOT_ACCEPTED = { "crust-251-1": "open", "crust-108-t1": "active", "crust-243-2": "open" };

function tempLedger(mutate) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "crust-payout-"));
  const ledger = JSON.parse(fs.readFileSync(LEDGER, "utf8"));
  for (const slot of ledger.slots) {
    const status = ACCEPTED.includes(slot.slot_id) ? "accepted" : NOT_ACCEPTED[slot.slot_id];
    if (status) Object.assign(slot, { status, tx_signature: null, paid_at: null });
  }
  if (mutate) mutate(ledger);
  const p = path.join(dir, "ledger.json");
  fs.writeFileSync(p, JSON.stringify(ledger, null, 2));
  return p;
}

// Mock RPC: records calls, never touches the network.
function mockConnection({ lamports = 5_000_000_000, ataExists = true, usdc = 1_000_000_000n } = {}) {
  const calls = [];
  return {
    calls,
    async getBalance() { calls.push("getBalance"); return lamports; },
    async getAccountInfo() { calls.push("getAccountInfo"); return ataExists ? { lamports: 1 } : null; },
    async getTokenAccountBalance() { calls.push("getTokenAccountBalance"); return { value: { amount: usdc.toString() } }; },
    async sendRawTransaction() { throw new Error("sendRawTransaction must never be called in tests"); },
  };
}

async function expectReject(promise, code) {
  await assert.rejects(promise, (err) => {
    assert.ok(err instanceof PayoutError, "expected PayoutError, got " + err);
    assert.equal(err.code, code);
    return true;
  });
}

test("base58 helpers and pubkey validation", () => {
  assert.equal(base58Decode(RECIPIENT).length, 32);
  assert.equal(isValidPubkey(RECIPIENT), true);
  assert.equal(isValidPubkey("not-a-key"), false);
  assert.equal(isValidPubkey("0OIl" + RECIPIENT.slice(4)), false);
  assert.equal(isValidPubkey(RECIPIENT + "1"), false);
  assert.equal(toBaseUnits("0.25", 9), 250_000_000n);
  assert.equal(toBaseUnits("1.5", 6), 1_500_000n);
  assert.equal(parseBool(undefined, true), true);
  assert.equal(parseBool("false", true), false);
});

test("guard: invalid recipient rejected", async () => {
  const ledger = tempLedger();
  for (const bad of ["", "abc", "0xdeadbeef", "not base58 !!!", RECIPIENT.slice(0, 20)]) {
    await expectReject(runPayout({ slot_id: "crust-235-1", recipient: bad, amount: "0.25", asset: "SOL", ledger }, { env: {}, connection: mockConnection() }), "INVALID_RECIPIENT");
  }
});

test("guard: unknown slot rejected", async () => {
  await expectReject(runPayout({ slot_id: "crust-999-1", recipient: RECIPIENT, amount: "0.25", asset: "SOL", ledger: tempLedger() }, { env: {}, connection: mockConnection() }), "UNKNOWN_SLOT");
});

test("guard: non-accepted slots rejected unless --force-status", async () => {
  const ledger = tempLedger();
  for (const slot of Object.keys(NOT_ACCEPTED)) {
    await expectReject(runPayout({ slot_id: slot, recipient: RECIPIENT, amount: "0.25", asset: "SOL", ledger }, { env: {}, connection: mockConnection() }), "NOT_ACCEPTED");
  }
  const forced = await runPayout({ slot_id: "crust-108-t1", recipient: RECIPIENT, amount: "0.25", asset: "SOL", ledger, force_status: "true" }, { env: {}, connection: mockConnection() });
  assert.equal(forced.plan.mode, "dry-run");
  assert.equal(forced.plan.force_status, true);
});

test("guard: already-paid slot rejected (duplicate-payout guard), even with --force-status", async () => {
  const ledger = tempLedger((l) => {
    const s = l.slots.find((x) => x.slot_id === "crust-235-1");
    s.status = "paid"; s.tx_signature = "5".repeat(87); s.paid_at = "2026-12-24T00:00:00Z";
    const s2 = l.slots.find((x) => x.slot_id === "crust-235-2");
    s2.tx_signature = "4".repeat(87); // signature recorded but status not flipped: still blocked
  });
  await expectReject(runPayout({ slot_id: "crust-235-1", recipient: RECIPIENT, amount: "0.25", asset: "SOL", ledger }, { env: {}, connection: mockConnection() }), "ALREADY_PAID");
  await expectReject(runPayout({ slot_id: "crust-235-1", recipient: RECIPIENT, amount: "0.25", asset: "SOL", ledger, force_status: true }, { env: {}, connection: mockConnection() }), "ALREADY_PAID");
  await expectReject(runPayout({ slot_id: "crust-235-2", recipient: RECIPIENT, amount: "0.25", asset: "SOL", ledger }, { env: {}, connection: mockConnection() }), "ALREADY_PAID");
});

test("guard: over-cap and over-reward amounts rejected", async () => {
  const ledger = tempLedger();
  const conn = mockConnection();
  await expectReject(runPayout({ slot_id: "crust-235-1", recipient: RECIPIENT, amount: "0.3", asset: "SOL", ledger }, { env: {}, connection: conn }), "OVER_REWARD");
  await expectReject(runPayout({ slot_id: "crust-235-1", recipient: RECIPIENT, amount: "0.75", asset: "SOL", ledger }, { env: {}, connection: conn }), "OVER_CAP");
  await expectReject(runPayout({ slot_id: "crust-235-1", recipient: RECIPIENT, amount: "101", asset: "USDC", ledger }, { env: {}, connection: conn }), "OVER_CAP");
  await expectReject(runPayout({ slot_id: "crust-235-1", recipient: RECIPIENT, amount: "60", asset: "USDC", ledger }, { env: { MAX_PAYOUT_USDC: "50" }, connection: conn }), "OVER_CAP");
  await expectReject(runPayout({ slot_id: "crust-235-1", recipient: RECIPIENT, amount: "0", asset: "SOL", ledger }, { env: {}, connection: conn }), "BAD_AMOUNT");
  await expectReject(runPayout({ slot_id: "crust-235-1", recipient: RECIPIENT, amount: "-1", asset: "SOL", ledger }, { env: {}, connection: conn }), "BAD_AMOUNT");
  await expectReject(runPayout({ slot_id: "crust-235-1", recipient: RECIPIENT, amount: "0.25", asset: "BTC", ledger }, { env: {}, connection: conn }), "BAD_ASSET");
  const usdcReward = tempLedger((l) => { l.slots.find((x) => x.slot_id === "crust-235-1").reward_usdc = 40; });
  await expectReject(runPayout({ slot_id: "crust-235-1", recipient: RECIPIENT, amount: "41", asset: "USDC", ledger: usdcReward }, { env: {}, connection: conn }), "OVER_REWARD");
});

test("dry-run SOL: builds exact transfer plan, no key needed, nothing signed or broadcast", async () => {
  const ledger = tempLedger();
  const before = fs.readFileSync(ledger, "utf8");
  const conn = mockConnection();
  const res = await runPayout({ slot_id: "crust-235-1", recipient: RECIPIENT, amount: "0.25", asset: "SOL", ledger, payer: PAYER }, { env: {}, connection: conn });
  const p = res.plan;
  assert.equal(p.mode, "dry-run");
  assert.equal(p.signed, false);
  assert.equal(p.broadcast, false);
  assert.equal(p.base_units, "250000000");
  assert.equal(p.checks.payer_has_funds, true);
  const expected = web3.SystemProgram.transfer({ fromPubkey: new web3.PublicKey(PAYER), toPubkey: new web3.PublicKey(RECIPIENT), lamports: 250_000_000n });
  assert.equal(p.instructions.length, 1);
  assert.equal(p.instructions[0].program, expected.programId.toBase58());
  assert.equal(p.instructions[0].data_hex, Buffer.from(expected.data).toString("hex"));
  assert.deepEqual(p.instructions[0].keys.map((k) => k.pubkey), [PAYER, RECIPIENT]);
  assert.equal(fs.readFileSync(ledger, "utf8"), before, "dry-run must not modify the ledger");

  const noPayer = await runPayout({ slot_id: "crust-244-1", recipient: RECIPIENT, amount: "0.25", ledger }, { env: {}, connection: conn });
  assert.equal(noPayer.plan.asset, "SOL");
  assert.equal(noPayer.plan.instructions[0].lamports, "250000000");
});

test("dry-run USDC: plans ATA creation only when recipient ATA is missing", async () => {
  const ledger = tempLedger();
  const missing = await runPayout({ slot_id: "crust-243-1", recipient: RECIPIENT, amount: "40", asset: "USDC", ledger, payer: PAYER }, { env: {}, connection: mockConnection({ ataExists: false }) });
  assert.equal(missing.plan.checks.recipient_ata_exists, false);
  assert.equal(missing.plan.instructions.length, 2);
  assert.equal(missing.plan.base_units, "40000000");
  const present = await runPayout({ slot_id: "crust-243-1", recipient: RECIPIENT, amount: "40", asset: "USDC", ledger, payer: PAYER }, { env: {}, connection: mockConnection({ ataExists: true }) });
  assert.equal(present.plan.instructions.length, 1);
  assert.equal(present.plan.usdc_mint, "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v");
});

test("live mode refuses without a key, and never echoes bad key material", async () => {
  const ledger = tempLedger();
  await expectReject(runPayout({ slot_id: "crust-235-1", recipient: RECIPIENT, amount: "0.25", asset: "SOL", ledger, dry_run: "false" }, { env: {}, connection: mockConnection() }), "NO_KEY");
  const bogus = "THIS_IS_NOT_A_REAL_KEY_zzzz";
  await assert.rejects(
    runPayout({ slot_id: "crust-235-1", recipient: RECIPIENT, amount: "0.25", asset: "SOL", ledger, dry_run: "false" }, { env: { BOUNTY_PAYOUT_KEYPAIR: bogus }, connection: mockConnection() }),
    (err) => err.code === "BAD_KEY" && !err.message.includes(bogus)
  );
});

test("live mode refuses when payer balance is insufficient (before any send)", async () => {
  const ledger = tempLedger();
  // Ephemeral throwaway key generated in memory for this test only; never funded, never written.
  const kp = web3.Keypair.generate();
  const conn = mockConnection({ lamports: 1000 });
  await expectReject(
    runPayout({ slot_id: "crust-235-1", recipient: RECIPIENT, amount: "0.25", asset: "SOL", ledger, dry_run: "false" }, { env: { BOUNTY_PAYOUT_KEYPAIR: JSON.stringify(Array.from(kp.secretKey)) }, connection: conn }),
    "INSUFFICIENT_FUNDS"
  );
});

test("CLI: dry-run is the default and guard failures exit non-zero with JSON error", () => {
  const ledger = tempLedger();
  const ok = spawnSync(process.execPath, [SCRIPT, "--slot-id", "crust-235-1", "--recipient", RECIPIENT, "--amount", "0.25", "--asset", "SOL", "--ledger", ledger, "--rpc-url", "http://127.0.0.1:9"], { encoding: "utf8", env: { PATH: process.env.PATH } });
  assert.equal(ok.status, 0, ok.stderr);
  const plan = JSON.parse(ok.stdout);
  assert.equal(plan.mode, "dry-run");
  assert.equal(plan.signed, false);

  const bad = spawnSync(process.execPath, [SCRIPT, "--slot-id=crust-251-1", "--recipient=" + RECIPIENT, "--amount=0.25", "--ledger=" + ledger], { encoding: "utf8", env: { PATH: process.env.PATH } });
  assert.equal(bad.status, 1);
  assert.equal(JSON.parse(bad.stderr.slice(bad.stderr.indexOf("{"))).code, "NOT_ACCEPTED");

  const badKey = spawnSync(process.execPath, [SCRIPT, "--slot-id", "crust-235-2", "--recipient", "nope", "--amount", "0.25", "--ledger", ledger], { encoding: "utf8", env: { PATH: process.env.PATH } });
  assert.equal(JSON.parse(badKey.stderr.slice(badKey.stderr.indexOf("{"))).code, "INVALID_RECIPIENT");
});
