// Runtime check for the generated TypeScript client.
import { initializeInstruction } from "./client.ts";

const ix = initializeInstruction("prog", { settlementState: "11111111111111111111111111111111", authority: "11111111111111111111111111111111", systemProgram: "11111111111111111111111111111111" }, { feeRate: 0 });
const disc = [175, 175, 109, 31, 13, 152, 155, 237];
if (ix.data.length !== 10) {
  throw new Error("instruction length");
}
for (let i = 0; i < 8; i++) {
  if (ix.data[i] !== disc[i]) throw new Error("discriminator mismatch");
}
console.log("x402_settlement Initialize client ok");
