/** For Node: build with the installed `crust` command, or open a folder it wrote. */
import { spawnSync } from "node:child_process";
import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { matchReceipt, type Idl, type Receipt } from "./index.ts";

export interface Build { name: string; elf: Uint8Array; idl: Idl; receipt: Receipt }

/** Open the folder `crust program --out-dir` wrote. Refuses it unless the receipt matches these exact files. */
export async function open(folder: string, sourcePath: string): Promise<Build> {
  const receipts = readdirSync(folder).filter((f) => f.endsWith(".proof.json"));
  if (receipts.length !== 1) throw new Error(`${folder} must hold one .proof.json file, not ${receipts.length}`);
  const name = receipts[0]!.slice(0, -".proof.json".length);
  const json = (file: string) => JSON.parse(readFileSync(join(folder, file), "utf8"));
  const receipt: Receipt = json(`${name}.proof.json`);
  const failed = (receipt.rules ?? []).filter((r) => r.status !== "proved").map((r) => `${r.instruction}: ${r.rule}`);
  if (failed.length) throw new Error(`not proved: ${failed.join("; ")}`);
  const elf = new Uint8Array(readFileSync(join(folder, `${name}.so`)));
  const wrong = await matchReceipt(receipt, elf, readFileSync(sourcePath, "utf8"));
  if (wrong.length) throw new Error(wrong.join("; "));
  return { name, elf, idl: json(`${name}.idl.json`), receipt };
}

/** Compile and prove `sourcePath` into `folder`. Throws if a rule can be broken. Set CRUST to use another command. */
export async function prove(sourcePath: string, folder: string): Promise<Build> {
  const run = spawnSync(process.env.CRUST ?? "crust", ["program", sourcePath, "--out-dir", folder], { encoding: "utf8" });
  if (run.error) throw new Error(`could not start crust (${run.error.message}). Install it, or set CRUST to its path`);
  if (run.status !== 0) throw new Error((run.stdout + run.stderr).trim() || `crust ended with ${run.status}`);
  return open(folder, sourcePath);
}
