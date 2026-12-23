/** Agent policy: prove a spending limit, then record a spend and read what is left.  node examples/agent-policy.ts */
import { App, addressBytes } from "../src/index.ts";
import { example, show, test } from "./shared.ts";

const { idl } = await example("agent_budget");
const app = new App(idl, await test("agent_budget"));
const budget = await test("budget"), owner = await test("owner"), agent = await test("agent");

show("open", app.create("Budget", budget, owner), await app.instruction("open", { budget, owner }, { agent, limit: 100n }));
show("spend", await app.instruction("spend", { budget, agent }, { amount: 60n }));

// Before it pays, an app reads the account from its RPC endpoint and refuses what the policy would.
// These bytes stand in for that answer: a budget with 60 of 100 spent.
const numbers = new BigUint64Array([100n, 60n]);        // u64 values are little-endian, as here
const data = Uint8Array.from([...idl.accounts[0]!.discriminator, ...addressBytes(owner), ...addressBytes(agent),
  ...new Uint8Array(numbers.buffer)]);
const { limit, spent } = app.decode("Budget", data) as { limit: bigint; spent: bigint };
console.log(`\n${limit - spent} left, so a payment of 50 is ${50n <= limit - spent ? "allowed" : "refused"}`);
