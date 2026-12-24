// Builds sample instructions with the percolator TypeScript client (percolator-cli src/lean/*)
// and prints them as JSON: program, ordered account keys (as little-endian numbers) with their
// signer/writable flags, and the data bytes. Run from a percolator-cli checkout:
//   npx tsx <this file>
import { PublicKey } from "@solana/web3.js";
import { insDeposit, insWithdraw, insRequestWithdraw, insCancelWithdraw, insCloseReceipt } from "./src/lean/insurance-module.ts";
import { pvRequestWithdraw, pvCancelWithdraw, pvSettleMaturedWithdraw } from "./src/lean/percolator-vault.ts";

const k = (n: number) => { const b = Buffer.alloc(32); b.writeUInt32LE(n, 0); return new PublicKey(b); };
const le = (p: PublicKey) => BigInt("0x" + Buffer.from(p.toBytes()).reverse().toString("hex")).toString();
const out = (name: string, ix: any) => ({ name, prog: le(ix.programId), keys: ix.keys.map((m: any) => ({ key: le(m.pubkey), s: m.isSigner, w: m.isWritable })), data: [...ix.data] });

const MOD = k(100), VPROG = k(101), PERC = k(102);
const v = { dex: k(3), mint: k(6), vault: k(7) };
const a = { market: k(4), receipt: k(1), owner: k(2), percolatorProgram: PERC, poolCooldownSlots: 0n, poolWithdrawDelaySlots: 10n };
const pv = { vault: k(20), receipt: k(21), owner: k(22), vaultPortfolio: k(25), percolatorProgram: PERC };
console.log(JSON.stringify([
  out("insDeposit", insDeposit(MOD, v, { ...a, sourceToken: k(5), amount: 5_000_000n, minShares: 4_000n })),
  out("insDepositFresh", insDeposit(MOD, v, { ...a, sourceToken: k(5), amount: 5_000_000n, receiptSigner: true })),
  out("insWithdraw", insWithdraw(MOD, v, { ...a, destToken: k(5), burnShares: 1_234n, minPayout: 7n })),
  out("insWithdrawNoMin", insWithdraw(MOD, v, { ...a, destToken: k(5), burnShares: 1_234n })),
  out("insRequestWithdraw", insRequestWithdraw(MOD, { ...a, shares: 600n })),
  out("insCancelWithdraw", insCancelWithdraw(MOD, { receipt: k(1), owner: k(2) })),
  out("insCloseReceipt", insCloseReceipt(MOD, { receipt: k(1), owner: k(2) })),
  out("pvRequestWithdraw", pvRequestWithdraw(VPROG, { ...pv, shares: 2_500n })),
  out("pvCancelWithdraw", pvCancelWithdraw(VPROG, { vault: k(20), receipt: k(21), owner: k(22) })),
  out("pvSettleMaturedWithdraw", pvSettleMaturedWithdraw(VPROG, { dex: k(24), mint: k(27), vault: k(28) }, { ...pv, destToken: k(23) })),
]));
