/** The TypeScript SDK must agree with the vectors the Python SDK ran in a Solana VM. */
import assert from "node:assert/strict";
import { mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";
import { App, address, addressBytes, digest, matchReceipt, type Receipt, type Value } from "../src/index.ts";
import { open } from "../src/node.ts";

const folder = new URL("../../vectors/", import.meta.url);
const hex = (data: Uint8Array) => Buffer.from(data).toString("hex");
const vectors = readdirSync(folder).filter((f) => f.endsWith(".json"))
  .map((f) => JSON.parse(readFileSync(new URL(f, folder), "utf8")));

test("there is a vector for every example", () => {
  assert.deepEqual(vectors.map((v) => v.example).sort(), ["agent_policy", "payments", "token_accounting"]);
});

for (const v of vectors) {
  const app = new App(v.idl, v.program_id), account = v.account;

  test(`${v.example}: the same instructions as the ones the VM ran`, async () => {
    assert.ok(v.sent.length > 2);
    for (const sent of v.sent) {
      const want = sent.accounts;
      if (sent.name === "create") {
        const made = app.create(account.type, want[1].address, want[0].address);
        assert.deepEqual([made.programId, hex(made.data), made.accounts], [sent.program_id, sent.data, want]);
        continue;
      }
      const ins = app.idl.instructions.find((i) => i.name === sent.name)!;
      // Leave out what the SDK fills in itself.
      const accounts = Object.fromEntries(ins.accounts.map((a, i) => [a, want[i].address] as const)
        .filter(([a]) => !a.address && !a.pda).map(([a, key]) => [a.name, key]));
      const raw = Buffer.from(sent.data, "hex"), args: Record<string, Value> = {};
      let at = 8;
      for (const a of ins.args) {
        args[a.name] = a.type === "u64" ? raw.readBigUInt64LE(at) : address(raw.subarray(at, at + 32));
        at += a.type === "u64" ? 8 : 32;
      }
      const made = await app.instruction(sent.name, accounts, args);
      assert.deepEqual([made.programId, hex(made.data), made.accounts], [sent.program_id, sent.data, want]);
      if (sent.code) assert.equal(app.explain(sent.code), sent.error);
    }
  });

  test(`${v.example}: the same account layout, reserve and vault authority`, async () => {
    assert.equal(app.space(account.type), account.space);
    assert.equal(String(app.reserve(account.type)), account.reserve);
    assert.equal(await app.authority(account.holder), account.authority);
    const fields = Object.entries(app.decode(account.type, Buffer.from(account.data, "hex"))).map(([k, x]) => [k, String(x)]);
    assert.deepEqual(Object.fromEntries(fields), account.fields);
  });
}

test("mistakes are refused instead of guessed", async () => {
  const v = vectors.find((x) => x.example === "agent_policy")!, app = new App(v.idl, v.program_id);
  const budget = v.account.holder, agent = v.account.authority;
  const spend = (accounts: Record<string, string>, args: Record<string, unknown>) => app.instruction("spend", accounts, args as Record<string, Value>);
  await assert.rejects(spend({ budget }, { amount: 1n }), /missing account agent/);
  await assert.rejects(spend({ budget, agent, extra: agent }, { amount: 1n }), /unknown account extra/);
  await assert.rejects(spend({ budget, agent }, {}), /missing value amount/);
  for (const amount of [1, -1n, 1n << 64n, "1"]) await assert.rejects(spend({ budget, agent }, { amount }), /bigint from 0/);
  await assert.rejects(spend({ budget, agent: "nope" }, { amount: 1n }), /not a Solana address/);
  await assert.rejects(app.instruction("toString", {}), /unknown instruction/);
  assert.throws(() => app.decode("Budget", new Uint8Array(88)), /not a Budget account/);
  assert.throws(() => addressBytes("1".repeat(33)), /not a Solana address/);
  assert.throws(() => addressBytes("z".repeat(44)), /not a Solana address/);
});

test("a receipt must be about these files and say that all of it was proved", async () => {
  const elf = Uint8Array.of(1, 2, 3), source = "program t;", rule = { instruction: "go", rule: "ensure x", line: 1, status: "proved" };
  const receipt: Receipt = {
    schema: "crust/program-proof/v1", program: "t", network: "both", elf_bytes: 3, limits: [], status: "proved",
    source_sha256: await digest(new TextEncoder().encode(source)), elf_sha256: await digest(elf), bytes: { status: "proved" }, rules: [rule],
  };
  assert.deepEqual(await matchReceipt(receipt, elf, source), []);
  assert.match((await matchReceipt(receipt, Uint8Array.of(1), source))[0]!, /different program/);
  assert.match((await matchReceipt(receipt, elf, source + " "))[0]!, /different source/);
  assert.match((await matchReceipt({ ...receipt, rules: [{ ...rule, status: "broken" }] }, elf, source))[0]!, /everything was proved/);
  assert.match((await matchReceipt({ ...receipt, rules: [] }, elf, source))[0]!, /no rules/);
  assert.match((await matchReceipt({ ...receipt, schema: "x" }, elf, source))[0]!, /not a crust/);

  const dir = mkdtempSync(join(tmpdir(), "crust-sdk-"));
  try {
    writeFileSync(join(dir, "t.crust"), source); writeFileSync(join(dir, "t.so"), elf); writeFileSync(join(dir, "t.idl.json"), "{}");
    writeFileSync(join(dir, "t.proof.json"), JSON.stringify(receipt));
    assert.equal((await open(dir, join(dir, "t.crust"))).name, "t");
    writeFileSync(join(dir, "t.so"), Uint8Array.of(9));
    await assert.rejects(open(dir, join(dir, "t.crust")), /different program/);
  } finally { rmSync(dir, { recursive: true }); }
});
