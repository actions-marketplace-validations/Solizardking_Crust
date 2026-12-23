/** Token accounting: prove a token escrow, find its vault's owner, pay in and release.  node examples/token-accounting.ts */
import { App } from "../src/index.ts";
import { example, show, test } from "./shared.ts";

const { idl } = await example("token_escrow");
const app = new App(idl, await test("token_escrow"));
const deal = await test("deal"), buyer = await test("buyer"), seller = await test("seller");
const pays = await test("buyer tokens"), vault = await test("vault"), to = await test("seller tokens");

console.log(`create the vault token account with owner ${await app.authority(deal)}`);
show("open", app.create("Deal", deal, buyer),
  await app.instruction("open", { deal, buyer, pays, vault }, { seller, amount: 250_000_000n }));   // 250 USDC, six decimals
show("release", await app.instruction("release", { deal, buyer, seller, vault, to }));
