// Encode a peer's input-only cases with the generated TypeScript client.
//
//     node --experimental-strip-types peer-replay.ts peer-inputs.json > receipt.json
//
// Prints a receipt in the shape Rootbit's PEER-REPLAY.md asks for. Bytes,
// accounts, flags and error names all come from the generated client.
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { decodeCustomError, vaultInstruction } from "../../clients/ts/client.ts";

if (process.argv.length !== 3) throw Error("usage: peer-replay.ts peer-inputs.json");
const input = JSON.parse(readFileSync(process.argv[2], "utf8"));
const manifestBytes = readFileSync(new URL("../../manifest.rootbit-abi-1.json", import.meta.url));
const manifest = JSON.parse(manifestBytes.toString("utf8"));
if (createHash("sha256").update(manifestBytes).digest("hex") !== input.manifest) throw Error("a different manifest");

const accounts = Object.fromEntries(input.accounts.map((a: { name: string; key: string }) => [a.name, a.key]));
const cases = input.cases.map((args: { amount: string; bump: number; owner: string }) => {
  const built = vaultInstruction("00".repeat(32), accounts as any, { amount: BigInt(args.amount), bump: args.bump, owner: Buffer.from(args.owner, "hex") });
  if (built.accounts.length !== input.accounts.length) throw Error("account count");
  const metas = built.accounts.map((m, i) => [input.accounts[i].name, m.address, m.isSigner, m.isWritable]);
  return { args, wire: Buffer.from(built.data).toString("hex"), metas };
});
// Ask the client for each code's name; the manifest supplies the codes.
const errors = Object.fromEntries(Object.values(manifest.errors).map((code) => [decodeCustomError(Number(code)), code]));

console.log(JSON.stringify({ profile: input.profile, manifest: input.manifest, errors, cases }, null, 2));
