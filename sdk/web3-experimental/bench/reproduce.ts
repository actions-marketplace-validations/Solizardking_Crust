/**
 * One-command reproduction of the Crust + @solana/web3.js@4.0.0-experimental measurements.
 *
 *   npm run reproduce
 *
 * Runs, in order: the proof of examples/programs/agent_budget.crust, the adapter tests, the
 * TypeScript SDK tests, the typecheck, and the benchmark. Then writes three separate tables,
 * as Markdown and JSON, to receipts/reproduce/:
 *   1. wire size and SDK size
 *   2. encoding speed
 *   3. program CU (LiteSVM, local lane)
 * plus environment info (Node, OS, CPU, Crust commit, exact web3.js version).
 * Local only: no keys, no funds, no public network.
 */
import { spawnSync } from "node:child_process";
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { cpus, tmpdir, release, type as osType } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const here = fileURLToPath(new URL("../", import.meta.url));
const root = fileURLToPath(new URL("../../../", import.meta.url));
const out = join(here, "receipts/reproduce");
const python = process.env.CRUST_PYTHON ?? "python3";
const env = { ...process.env, CRUST: process.env.CRUST ?? join(root, "crust"), CRUST_PYTHON: python };

interface Step { name: string; command: string; ok: boolean; detail: string }
const steps: Step[] = [];
function run(name: string, cmd: string, args: string[], cwd: string) {
  const r = spawnSync(cmd, args, { cwd, env, encoding: "utf8", maxBuffer: 64 << 20 });
  const ok = r.status === 0;
  const text = (r.stdout ?? "") + (r.stderr ?? "");
  const counts = /tests (\d+)[\s\S]*?pass (\d+)[\s\S]*?fail (\d+)/.exec(text);
  const detail = counts ? `${counts[2]} of ${counts[1]} passed, ${counts[3]} failed` : ok ? "ok" : text.trim().split("\n").slice(-3).join(" | ");
  steps.push({ name, command: [cmd.startsWith(root) ? cmd.slice(root.length) : cmd, ...args].join(" "), ok, detail });
  console.log(`${ok ? "ok  " : "FAIL"} ${name}: ${detail}`);
  return { ok, stdout: r.stdout ?? "", stderr: r.stderr ?? "" };
}

// 1. proof
const proofDir = mkdtempSync(join(tmpdir(), "crust-reproduce-"));
let proof: Record<string, unknown> = {};
try {
  const p = run("proof: crust program agent_budget.crust", env.CRUST!, ["program", join(root, "examples/programs/agent_budget.crust"), "--out-dir", proofDir], root);
  if (p.ok) {
    const r = JSON.parse(readFileSync(join(proofDir, "agent_budget.proof.json"), "utf8"));
    const proved = r.rules.filter((x: { status: string }) => x.status === "proved").length;
    proof = { status: r.status, rules: r.rules.length, rulesProved: proved, elfBytes: r.elf_bytes, elfSha256: r.elf_sha256 };
    steps.at(-1)!.detail = `${r.status}: ${proved} of ${r.rules.length} rules, ${r.elf_bytes}-byte ELF`;
    console.log(`     ${steps.at(-1)!.detail}`);
  }
} finally { rmSync(proofDir, { recursive: true, force: true }); }

// 2. tests and typecheck
run("adapter tests: sdk/web3-experimental", process.execPath, ["--test", "test/*.test.ts"], here);
run("SDK tests: sdk/typescript", process.execPath, ["--test", "test/sdk.test.ts"], join(root, "sdk/typescript"));
run("typecheck: tsc --noEmit", join(here, "node_modules/.bin/tsc"), ["--noEmit"], here);

// 3. benchmark (writes receipts/web3-experimental-measurements.json)
const bench = run("benchmark: bench/measure.ts", process.execPath, ["bench/measure.ts"], here);
if (!bench.ok) { console.error(bench.stderr); process.exit(1); }
const m = JSON.parse(readFileSync(join(here, "receipts/web3-experimental-measurements.json"), "utf8"));

const git = spawnSync("git", ["rev-parse", "HEAD"], { cwd: root, encoding: "utf8" });
const dirty = spawnSync("git", ["status", "--porcelain"], { cwd: root, encoding: "utf8" });
const web3 = JSON.parse(readFileSync(join(here, "node_modules/@solana/web3.js/package.json"), "utf8")).version;
const cpu = cpus();
const environment = {
  generatedAt: new Date().toISOString(),
  node: process.version,
  os: `${osType()} ${release()} (${process.platform}-${process.arch})`,
  cpu: cpu.length ? `${cpu[0]!.model.trim()} x ${cpu.length}` : "unknown",
  crustCommit: git.status === 0 ? git.stdout.trim() : "unknown (not a git checkout)",
  workingTreeHasChanges: git.status === 0 ? dirty.stdout.trim().length > 0 : null,
  web3js: web3,
  python,
};

const c = m.compute;
const wireSize = [
  { transaction: "v2 spend (TransactionV2, limits and priority fee in the config)", wireBytes: c.v2.wireBytes, computeBudgetInstructions: c.v2.computeBudgetInstructions },
  { transaction: "legacy spend + ComputeBudget instructions", wireBytes: c.legacyWithComputeBudget.wireBytes, computeBudgetInstructions: c.legacyWithComputeBudget.computeBudgetInstructions },
  { transaction: "plain legacy spend", wireBytes: c.legacyPlain.wireBytes, computeBudgetInstructions: 0 },
];
const sdkSize = [
  { bundle: "Crust v2 adapter (with the Crust TypeScript SDK it imports, web3.js external)", ...m.size.crustV2Adapter },
  { bundle: "Crust TypeScript SDK", ...m.size.crustTypescriptSdk },
  { bundle: "web3.js experimental runtime (all dependencies bundled)", ...m.size.web3ExperimentalRuntime },
];
interface Speed { label: string; medianNs: number; p95Ns: number; rounds: number; iterations: number }
const speed: Speed[] = m.speed;
const programCu = [
  { transaction: "v2 spend (re-framed by the local lane)", programCu: c.v2.programCu, totalCu: c.v2.laneTotalCu, note: "lane total includes the ComputeBudget instruction the lane adds to carry the v2 CU limit" },
  { transaction: "legacy spend + ComputeBudget instructions", programCu: c.legacyWithComputeBudget.programCu, totalCu: c.legacyWithComputeBudget.totalCu, note: "" },
  { transaction: "plain legacy spend", programCu: c.legacyPlain.programCu, totalCu: c.legacyPlain.totalCu, note: "" },
];

const n = (x: unknown) => typeof x === "number" ? x.toLocaleString("en-US") : String(x);
const cell = (s: string) => s.replace(/\|/g, "/");
const md = [
  "# Crust + web3.js v4 experimental: reproduction receipt",
  "",
  "Three separate measurements. Compare each table on its own: a smaller SDK does not mean fewer compute units, and wire bytes are not SDK bytes.",
  "",
  "## Environment",
  "",
  "| Item | Value |", "| --- | --- |",
  `| Generated | ${environment.generatedAt} |`,
  `| Node | ${environment.node} |`,
  `| OS | ${environment.os} |`,
  `| CPU | ${environment.cpu} |`,
  `| Crust commit | ${environment.crustCommit}${environment.workingTreeHasChanges ? " (working tree had changes)" : ""} |`,
  `| @solana/web3.js | ${environment.web3js} |`,
  "",
  "## Steps",
  "",
  "| Step | Result | Detail |", "| --- | --- | --- |",
  ...steps.map((s) => `| ${s.name} | ${s.ok ? "ok" : "FAIL"} | ${cell(s.detail)} |`),
  "",
  "## 1. Wire size and SDK size",
  "",
  "### Wire size (signed spend transaction, bytes on the wire)",
  "",
  "| Transaction | Wire bytes | ComputeBudget instructions |", "| --- | --- | --- |",
  ...wireSize.map((w) => `| ${w.transaction} | ${n(w.wireBytes)} | ${w.computeBudgetInstructions} |`),
  "",
  "### SDK size (esbuild bundle, bytes)",
  "",
  "| Bundle | Raw | Minified | Minified + gzip |", "| --- | --- | --- | --- |",
  ...sdkSize.map((s) => `| ${s.bundle} | ${n(s.raw)} | ${n(s.minified)} | ${n(s.minifiedGzip)} |`),
  "",
  "## 2. Encoding speed (nanoseconds per operation)",
  "",
  "| Operation | Median ns | p95 ns | Rounds x iterations |", "| --- | --- | --- | --- |",
  ...speed.map((s) => `| ${cell(s.label)} | ${n(s.medianNs)} | ${n(s.p95Ns)} | ${s.rounds} x ${n(s.iterations)} |`),
  "",
  "Timings depend on the machine and its load. Compare ratios on your own machine rather than exact nanoseconds.",
  "",
  "## 3. Program CU (LiteSVM, local lane)",
  "",
  "| Transaction | Program CU | Total CU | Note |", "| --- | --- | --- | --- |",
  ...programCu.map((p) => `| ${p.transaction} | ${n(p.programCu)} | ${n(p.totalCu)} | ${p.note} |`),
  "",
  `Program: ${c.program.name}, ${c.program.elfBytes}-byte ELF, sha256 ${c.program.elfSha256}, ${c.program.rulesProved} rules proved. VM: ${c.vm}.`,
  "",
  "## Limits",
  "",
  ...m.limits.map((l: string) => `- ${l}`),
  "- The live EdgeNet check is separate and is not run by this command: see receipts/edgenet-v2-check.json.",
  "",
].join("\n");

const allOk = steps.every((s) => s.ok);
mkdirSync(out, { recursive: true });
writeFileSync(join(out, "reproduce-web3-v4.md"), md);
writeFileSync(join(out, "reproduce-web3-v4.json"), JSON.stringify({
  schema: "crust/web3-experimental-reproduce/v1", environment, steps, proof,
  wireSize, sdkSize, encodingSpeed: speed, programCu,
  program: c.program, limits: m.limits, ok: allOk,
}, null, 2) + "\n");
console.log("\n" + md);
console.log(`wrote ${join(out, "reproduce-web3-v4.md")} and reproduce-web3-v4.json`);
process.exit(allOk ? 0 : 1);
