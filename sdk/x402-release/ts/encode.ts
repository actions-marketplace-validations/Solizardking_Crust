// Build release_escrow with the generated TypeScript client and print it as JSON.
// The Rust app compares every field with the generated Rust client.
import { readFileSync } from "node:fs";
import { releaseEscrowInstruction } from "../../x402-settlement/clients/ts/client.ts";

const request = JSON.parse(readFileSync(process.argv[2], "utf8"));
const built = releaseEscrowInstruction(request.programId, request.accounts, {
  signatureHash: Uint8Array.from(request.signatureHash),
});
console.log(JSON.stringify({
  programId: built.programId,
  accounts: built.accounts,
  data: Array.from(built.data),
}));
