import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { address, digest, type Instruction } from "../src/index.ts";
import { prove, type Build } from "../src/node.ts";

/** Prove one of the example programs with the local crust command. */
export async function example(name: string): Promise<Build> {
  const folder = mkdtempSync(join(tmpdir(), "crust-example-"));
  try {
    const build = await prove(fileURLToPath(new URL(`../../../examples/programs/${name}.crust`, import.meta.url)), folder);
    console.log(`${name}: ${build.receipt.rules.length} rules proved, ${build.elf.length} bytes`);
    return build;
  } finally { rmSync(folder, { recursive: true }); }
}

/** A repeatable test address. Nobody has a key for it, so never send real funds to one. */
export async function test(name: string): Promise<string> {
  const hex = await digest(new TextEncoder().encode("crust local test " + name));
  return address(Uint8Array.from(hex.match(/../g)!, (b) => parseInt(b, 16)));
}

export function show(title: string, ...instructions: Instruction[]): void {
  console.log(`\n${title}: one unsigned transaction with ${instructions.length} instruction${instructions.length === 1 ? "" : "s"}`);
  for (const i of instructions) {
    console.log(`  to ${i.programId}, ${i.data.length} bytes of data`);
    for (const a of i.accounts) console.log(`    ${a.address}${a.signer ? " signs" : ""}${a.writable ? " writable" : ""}`);
  }
}
