// Runtime check for the generated TypeScript client.
import { vaultInstruction } from "./client.ts";

const ix = vaultInstruction("prog", { authority: "11111111111111111111111111111111", delegate: "11111111111111111111111111111111", vault: "11111111111111111111111111111111", mint: "11111111111111111111111111111111" }, { amount: 0n, bump: 0, owner: new Uint8Array(32) });
if (ix.data.length !== 41) {
  throw new Error("instruction length");
}
const view = new DataView(ix.data.buffer, ix.data.byteOffset, ix.data.byteLength);
if (view.getBigUint64(0, true) !== 0n) {
  throw new Error("packed input mismatch");
}
console.log("vault Vault client ok");
