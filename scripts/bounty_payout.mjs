#!/usr/bin/env node
// Guarded Crust bounty payout runner.
//
//   node scripts/bounty_payout.mjs --slot-id crust-235-1 --recipient <base58> \
//        --amount 0.25 --asset SOL [--dry-run=true|false] [--rpc-url URL]
//
// Dry-run is the default: every guard runs, the exact transfer instruction is
// built, and a JSON plan is printed. Nothing is signed or broadcast.
//
// The payer key is read ONLY from the BOUNTY_PAYOUT_KEYPAIR environment
// variable (JSON byte array or base58 secret key), and only in live mode.
// Key bytes and secret environment values are never logged or printed.
import fs from "node:fs";
import path from "node:path";
import { spawnSync } from "node:child_process";
import { createRequire } from "node:module";
import { fileURLToPath, pathToFileURL } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));
export const ROOT = path.resolve(HERE, "..");
const require = createRequire(path.join(HERE, "bounty-payout", "package.json"));
const web3 = require("@solana/web3.js");
const spl = require("@solana/spl-token");
const { PublicKey, SystemProgram, Transaction, LAMPORTS_PER_SOL } = web3;

export const MAINNET_USDC_MINT = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v";
export const USDC_DECIMALS = 6;
export const DEFAULT_RPC = "https://api.mainnet-beta.solana.com";
const BASE58_RE = /^[1-9A-HJ-NP-Za-km-z]+$/;
const B58_ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz";

export class PayoutError extends Error {
  constructor(code, message) {
    super(message);
    this.code = code;
  }
}

export function base58Decode(str) {
  if (typeof str !== "string" || !str.length || !BASE58_RE.test(str)) throw new Error("invalid base58");
  let zeros = 0;
  while (zeros < str.length && str[zeros] === "1") zeros++;
  const bytes = [];
  for (const ch of str) {
    let carry = B58_ALPHABET.indexOf(ch);
    for (let j = 0; j < bytes.length; j++) {
      carry += bytes[j] * 58;
      bytes[j] = carry & 0xff;
      carry >>= 8;
    }
    while (carry > 0) {
      bytes.push(carry & 0xff);
      carry >>= 8;
    }
  }
  return Uint8Array.from([...new Array(zeros).fill(0), ...bytes.reverse()]);
}

export function parseBool(v, dflt) {
  if (v === undefined || v === null || v === "") return dflt;
  if (v === true) return true;
  if (v === false) return false;
  const s = String(v).trim().toLowerCase();
  if (["1", "true", "yes", "on"].includes(s)) return true;
  if (["0", "false", "no", "off"].includes(s)) return false;
  throw new PayoutError("BAD_BOOLEAN", "expected true or false, got " + JSON.stringify(v));
}

export function parseArgs(argv) {
  const out = {};
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (!a.startsWith("--")) throw new PayoutError("BAD_ARG", "unexpected argument " + a);
    let [k, v] = a.slice(2).split(/=(.*)/s);
    k = k.replace(/-/g, "_");
    if (v === undefined) {
      if (i + 1 < argv.length && !argv[i + 1].startsWith("--")) v = argv[++i];
      else v = true;
    }
    out[k] = v;
  }
  return out;
}

// Exact decimal string -> integer base units, refusing excess precision.
export function toBaseUnits(amount, decimals) {
  const s = String(amount).trim();
  if (!/^\d+(\.\d+)?$/.test(s)) throw new PayoutError("BAD_AMOUNT", "amount must be a positive decimal number");
  const [whole, frac = ""] = s.split(".");
  if (frac.length > decimals) throw new PayoutError("BAD_AMOUNT", "amount has more than " + decimals + " decimal places");
  const units = BigInt(whole) * 10n ** BigInt(decimals) + BigInt((frac + "0".repeat(decimals)).slice(0, decimals) || "0");
  if (units <= 0n) throw new PayoutError("BAD_AMOUNT", "amount must be greater than zero");
  return units;
}

export function isValidPubkey(addr) {
  if (typeof addr !== "string" || addr.length < 32 || addr.length > 44 || !BASE58_RE.test(addr)) return false;
  try {
    const pk = new PublicKey(addr);
    return PublicKey.isOnCurve(pk.toBytes()) || true ? base58Decode(addr).length === 32 : false;
  } catch {
    return false;
  }
}

export function validateRecipient(addr) {
  if (!isValidPubkey(addr)) throw new PayoutError("INVALID_RECIPIENT", "recipient is not a valid Solana base58 public key");
  const pk = new PublicKey(addr);
  if (pk.equals(SystemProgram.programId)) throw new PayoutError("INVALID_RECIPIENT", "recipient is the System Program");
  return pk;
}

export function findSlot(ledger, slotId) {
  if (!slotId) throw new PayoutError("MISSING_SLOT", "--slot-id is required");
  const slot = (ledger.slots || []).find((s) => s.slot_id === slotId);
  if (!slot) throw new PayoutError("UNKNOWN_SLOT", "unknown slot-id " + slotId);
  return slot;
}

export function checkSlotPayable(slot, { forceStatus = false } = {}) {
  if (slot.status === "paid" || (slot.tx_signature && String(slot.tx_signature).trim() !== "")) {
    throw new PayoutError("ALREADY_PAID", "slot " + slot.slot_id + " is already paid (duplicate-payout guard)");
  }
  if (slot.status !== "accepted" && !forceStatus) {
    throw new PayoutError("NOT_ACCEPTED", "slot " + slot.slot_id + " has status '" + slot.status + "', not 'accepted'");
  }
  return true;
}

export function checkAmount({ asset, amount, slot, maxSol = 0.5, maxUsdc = 100 }) {
  const a = String(asset || "").toUpperCase();
  if (a !== "SOL" && a !== "USDC") throw new PayoutError("BAD_ASSET", "--asset must be SOL or USDC");
  if (amount === undefined || amount === null || amount === "") throw new PayoutError("BAD_AMOUNT", "--amount is required");
  const decimals = a === "SOL" ? 9 : USDC_DECIMALS;
  const units = toBaseUnits(amount, decimals);
  const cap = a === "SOL" ? toBaseUnits(maxSol, 9) : toBaseUnits(maxUsdc, USDC_DECIMALS);
  if (units > cap) {
    throw new PayoutError("OVER_CAP", "amount " + amount + " " + a + " exceeds the per-payout cap of " + (a === "SOL" ? maxSol : maxUsdc) + " " + a);
  }
  const reward = Number(slot.reward_sol);
  if (!(reward > 0)) throw new PayoutError("BAD_LEDGER", "slot " + slot.slot_id + " has no positive reward_sol");
  if (a === "SOL") {
    const rewardUnits = toBaseUnits(reward.toFixed(9).replace(/0+$/, "").replace(/\.$/, ""), 9);
    if (units > rewardUnits) throw new PayoutError("OVER_REWARD", "amount " + amount + " SOL exceeds the slot reward of " + reward + " SOL");
  } else if (slot.reward_usdc !== undefined && slot.reward_usdc !== null) {
    if (units > toBaseUnits(slot.reward_usdc, USDC_DECIMALS)) {
      throw new PayoutError("OVER_REWARD", "amount " + amount + " USDC exceeds the slot reward of " + slot.reward_usdc + " USDC");
    }
  }
  return { asset: a, units, decimals };
}

function loadPayerFromEnv(env) {
  const raw = env.BOUNTY_PAYOUT_KEYPAIR;
  if (!raw || !String(raw).trim()) throw new PayoutError("NO_KEY", "BOUNTY_PAYOUT_KEYPAIR is not set (required for live mode)");
  let bytes;
  const s = String(raw).trim();
  try {
    if (s.startsWith("[")) {
      const arr = JSON.parse(s);
      if (!Array.isArray(arr)) throw new Error("not array");
      bytes = Uint8Array.from(arr);
    } else {
      bytes = base58Decode(s);
    }
    if (bytes.length === 64) return web3.Keypair.fromSecretKey(bytes);
    if (bytes.length === 32) return web3.Keypair.fromSeed(bytes);
    throw new Error("bad length");
  } catch {
    // Never include the value or parsing detail that could echo key material.
    throw new PayoutError("BAD_KEY", "BOUNTY_PAYOUT_KEYPAIR is not a valid JSON byte array or base58 secret key");
  } finally {
    if (bytes) bytes.fill(0);
  }
}

async function safeRpc(fn, label) {
  try {
    return { ok: true, value: await fn() };
  } catch (err) {
    return { ok: false, error: label + " failed: " + String(err && err.message ? err.message : err).slice(0, 200) };
  }
}

export async function runPayout(opts, deps = {}) {
  const env = deps.env || process.env;
  const ledgerPath = opts.ledger || env.LEDGER_PATH || path.join(ROOT, "bounties", "ledger.json");
  const ledger = JSON.parse(fs.readFileSync(ledgerPath, "utf8"));
  const dryRun = parseBool(opts.dry_run, true);
  const forceStatus = parseBool(opts.force_status, false);
  const rpcUrl = opts.rpc_url || env.SOLANA_RPC_URL || DEFAULT_RPC;
  const maxSol = Number(env.MAX_PAYOUT_SOL ?? 0.5);
  const maxUsdc = Number(env.MAX_PAYOUT_USDC ?? 100);
  const usdcMint = new PublicKey(opts.usdc_mint || env.USDC_MINT || MAINNET_USDC_MINT);

  // Guard 1: recipient
  const recipient = validateRecipient(opts.recipient);
  // Guard 2: slot exists, payable, not already paid
  const slot = findSlot(ledger, opts.slot_id);
  checkSlotPayable(slot, { forceStatus });
  // Guard 3: caps and ledger reward
  const { asset, units } = checkAmount({ asset: opts.asset || "SOL", amount: opts.amount, slot, maxSol, maxUsdc });

  const connection = deps.connection || new web3.Connection(rpcUrl, "confirmed");
  const plan = {
    mode: dryRun ? "dry-run" : "live",
    slot_id: slot.slot_id,
    issue: slot.issue,
    contributor: slot.contributor,
    slot_status: slot.status,
    force_status: forceStatus,
    asset,
    amount: String(opts.amount),
    base_units: units.toString(),
    recipient: recipient.toBase58(),
    rpc_url: rpcUrl.replace(/([?&](api[-_]?key|token)=)[^&]+/gi, "$1***"),
    caps: { max_payout_sol: maxSol, max_payout_usdc: maxUsdc },
    slot_reward: slot.reward_label || slot.reward_sol + " SOL",
    instructions: [],
    checks: {},
  };

  let payer = null;
  if (!dryRun) payer = loadPayerFromEnv(env);
  const payerPubkey = payer ? payer.publicKey : opts.payer ? validateRecipient(opts.payer) : null;
  plan.payer = payerPubkey ? payerPubkey.toBase58() : null;

  if (asset === "SOL") {
    if (payerPubkey) {
      const ix = SystemProgram.transfer({ fromPubkey: payerPubkey, toPubkey: recipient, lamports: units });
      plan.instructions.push(describeIx(ix));
      const bal = await safeRpc(() => connection.getBalance(payerPubkey), "getBalance");
      if (bal.ok) {
        plan.checks.payer_lamports = bal.value;
        plan.checks.payer_has_funds = BigInt(bal.value) >= units + 10000n;
      } else plan.checks.balance_error = bal.error;
    } else {
      plan.instructions.push({
        program: "SystemProgram",
        type: "transfer",
        from: "<payer: derived from BOUNTY_PAYOUT_KEYPAIR at execution>",
        to: recipient.toBase58(),
        lamports: units.toString(),
      });
    }
  } else {
    const recipientAta = spl.getAssociatedTokenAddressSync(usdcMint, recipient, true);
    plan.usdc_mint = usdcMint.toBase58();
    plan.recipient_ata = recipientAta.toBase58();
    const recAta = await safeRpc(() => connection.getAccountInfo(recipientAta), "getAccountInfo(recipient ATA)");
    const ataExists = recAta.ok ? recAta.value !== null : null;
    plan.checks.recipient_ata_exists = ataExists;
    if (!recAta.ok) plan.checks.recipient_ata_error = recAta.error;
    if (payerPubkey) {
      const payerAta = spl.getAssociatedTokenAddressSync(usdcMint, payerPubkey, true);
      plan.payer_ata = payerAta.toBase58();
      if (ataExists === false) {
        plan.instructions.push(describeIx(spl.createAssociatedTokenAccountIdempotentInstruction(payerPubkey, recipientAta, recipient, usdcMint)));
      }
      plan.instructions.push(describeIx(spl.createTransferCheckedInstruction(payerAta, usdcMint, recipientAta, payerPubkey, units, USDC_DECIMALS)));
      const bal = await safeRpc(() => connection.getTokenAccountBalance(payerAta), "getTokenAccountBalance(payer ATA)");
      if (bal.ok) {
        plan.checks.payer_usdc_base_units = bal.value.value.amount;
        plan.checks.payer_has_funds = BigInt(bal.value.value.amount) >= units;
      } else plan.checks.balance_error = bal.error;
    } else {
      plan.instructions.push({ program: "SPL Associated Token Account", type: "createIdempotent (only if recipient ATA is missing)", ata: recipientAta.toBase58(), owner: recipient.toBase58(), mint: usdcMint.toBase58() });
      plan.instructions.push({ program: "SPL Token", type: "transferChecked", source: "<payer USDC ATA>", destination: recipientAta.toBase58(), mint: usdcMint.toBase58(), amount: units.toString(), decimals: USDC_DECIMALS });
    }
  }

  if (dryRun) {
    plan.signed = false;
    plan.broadcast = false;
    plan.note = "Dry run: validated guards and built the transfer plan. Nothing was signed or broadcast.";
    return { ok: true, plan };
  }

  // ---- live mode ----
  if (plan.checks.payer_has_funds === false) throw new PayoutError("INSUFFICIENT_FUNDS", "payer balance is below the payout amount");
  if (plan.checks.payer_has_funds === undefined) throw new PayoutError("BALANCE_UNKNOWN", "could not read payer balance; refusing to send");

  // Re-read the ledger right before sending to narrow the duplicate window.
  const fresh = JSON.parse(fs.readFileSync(ledgerPath, "utf8"));
  checkSlotPayable(findSlot(fresh, slot.slot_id), { forceStatus });

  const tx = new Transaction();
  if (asset === "SOL") {
    tx.add(SystemProgram.transfer({ fromPubkey: payer.publicKey, toPubkey: recipient, lamports: units }));
  } else {
    const recipientAta = spl.getAssociatedTokenAddressSync(usdcMint, recipient, true);
    const payerAta = spl.getAssociatedTokenAddressSync(usdcMint, payer.publicKey, true);
    if (plan.checks.recipient_ata_exists === false) tx.add(spl.createAssociatedTokenAccountIdempotentInstruction(payer.publicKey, recipientAta, recipient, usdcMint));
    tx.add(spl.createTransferCheckedInstruction(payerAta, usdcMint, recipientAta, payer.publicKey, units, USDC_DECIMALS));
  }
  const sig = await web3.sendAndConfirmTransaction(connection, tx, [payer], { commitment: "confirmed" });

  const paidAt = new Date().toISOString();
  const latest = JSON.parse(fs.readFileSync(ledgerPath, "utf8"));
  const target = findSlot(latest, slot.slot_id);
  target.status = "paid";
  target.stage = "paid";
  target.tx_signature = sig;
  target.paid_at = paidAt;
  target.paid_asset = asset;
  target.paid_amount = Number(opts.amount);
  latest.updated_at = paidAt;
  fs.writeFileSync(ledgerPath, JSON.stringify(latest, null, 2) + "\n");

  let boardRefreshed = false;
  if (!opts.no_sync) {
    const r = spawnSync("python3", [path.join(ROOT, "scripts", "sync_bounty_board.py"), "--offline"], { cwd: ROOT, encoding: "utf8" });
    boardRefreshed = r.status === 0;
  }
  const receipt = "https://solscan.io/tx/" + sig;
  return { ok: true, plan: { ...plan, signed: true, broadcast: true, tx_signature: sig, paid_at: paidAt, receipt_url: receipt, board_refreshed: boardRefreshed } };
}

function describeIx(ix) {
  return {
    program: ix.programId.toBase58(),
    keys: ix.keys.map((k) => ({ pubkey: k.pubkey.toBase58(), signer: k.isSigner, writable: k.isWritable })),
    data_hex: Buffer.from(ix.data).toString("hex"),
  };
}

async function main() {
  let opts;
  try {
    opts = parseArgs(process.argv.slice(2));
    const res = await runPayout(opts);
    console.log(JSON.stringify(res.plan, null, 2));
    if (res.plan.receipt_url) console.log("Receipt: " + res.plan.receipt_url);
    if (res.plan.tx_signature && process.env.GITHUB_OUTPUT) {
      fs.appendFileSync(process.env.GITHUB_OUTPUT, "tx_signature=" + res.plan.tx_signature + "\nreceipt_url=" + res.plan.receipt_url + "\n");
    }
  } catch (err) {
    const code = err instanceof PayoutError ? err.code : "ERROR";
    console.error(JSON.stringify({ ok: false, code, error: String(err && err.message ? err.message : err) }));
    process.exit(1);
  }
}

const isMain = process.argv[1] && import.meta.url === pathToFileURL(path.resolve(process.argv[1])).href;
if (isMain) main();
