/** Payments: prove a SOL escrow, then make the transactions that pay in and release.  node examples/payments.ts */
import { App } from "../src/index.ts";
import { example, show, test } from "./shared.ts";

const { idl } = await example("escrow");
const app = new App(idl, await test("escrow"));      // use your deployed program's address here
const deal = await test("deal"), buyer = await test("buyer"), seller = await test("seller");

show("open", app.create("Deal", deal, buyer), await app.instruction("open", { deal, buyer }, { seller, amount: 2_000_000_000n }));
show("release", await app.instruction("release", { deal, buyer, seller }));
console.log(`\nerror 6002 means "${app.explain(6002)}"`);
